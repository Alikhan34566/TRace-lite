"""Общая оценка счёта 0–100: сумма правил, бонус за разные группы признаков, нижняя граница при явном признаке,
риск от красного соседа.
"""
from collections import defaultdict

from backend.config import (
    FAN_YOUNG_MIN_SENDERS, LEVEL_RED, LEVEL_YELLOW, PROPAGATION_LOW_MAX, PROPAGATION_MIN_SHARE, SCORE_CLEAR_SENDERS, SCORE_DROP_TRANSIT,
    SCORE_GROUP_BONUS, SCORE_GROUPS, SCORE_MAX, WEIGHTS,
)
from backend.rules.account_age import find_account_age
from backend.rules.base import make_result, operations
from backend.rules.chain import find_chain
from backend.rules.fan import find_fan
from backend.rules.ring import find_rings, ring_accounts
from backend.rules.spike import find_spike
from backend.rules.structuring import find_structuring
from backend.rules.transit import find_transit


def run_rules(table, graph):
    """Результаты всех правил по счетам, а также сами кольца и сколько переводов не проверено на кольца."""
    rings, unchecked = find_rings(table, graph)
    chain = find_chain(table, graph, rings)
    chained = {result["account"] for result in chain}
    # Один и тот же перевод пришёл и ушёл: за это уже дала баллы цепочка
    transit = [result for result in find_transit(table) if result["account"] not in chained or result["facts"]["senders"] > 1]
    return {
        "chain": chain, "transit": transit, "fan": find_fan(table), "ring": ring_accounts(rings),
        "structuring": find_structuring(table), "account_age": find_account_age(table), "spike": find_spike(table),
        "rings": rings, "unchecked": unchecked,
    }


def level(score):
    return "red" if score >= LEVEL_RED else "yellow" if score >= LEVEL_YELLOW else "green"


def total(reasons):
    """Целая оценка, половина вверх: иначе 69,5 оказалось бы между жёлтым и красным."""
    return min(int(round(sum(r["points"] for r in reasons), 1) + 0.5), SCORE_MAX)


def as_reason(result):
    return {key: result[key] for key in ("rule", "points", "reason_key", "facts", "tx_ids")}


def is_clear(reason):
    """Признак такой явный, что счёт надо проверить и без других: полное дробление или сбор от многих на новый счёт."""
    if reason["rule"] == "structuring":
        return reason["points"] >= WEIGHTS["structuring"]
    if reason["rule"] != "account_age":
        return False
    enough = FAN_YOUNG_MIN_SENDERS if reason["facts"].get("type") == "young" else SCORE_CLEAR_SENDERS
    return reason["facts"].get("senders", 0) >= enough


def is_drop(fan, transit):
    """Собрал от многих и почти всё быстро раздал."""
    return (fan is not None and transit is not None and fan["facts"].get("type") == "gather_scatter"
            and transit["points"] >= SCORE_DROP_TRANSIT * WEIGHTS["transit"])


def floor_reason(reasons):
    """Сколько не хватает явному дропу до красного, а другому явному признаку до жёлтого, или None."""
    by_rule = {reason["rule"]: reason for reason in reasons}
    if is_drop(by_rule.get("fan"), by_rule.get("transit")):
        name, min_score = "drop", LEVEL_RED
        facts = {key: by_rule["fan"]["facts"].get(key) for key in ("senders", "receivers")}
    elif clear := next(filter(is_clear, reasons), None):
        name, min_score, facts = clear["rule"], LEVEL_YELLOW, {"senders": clear["facts"].get("senders")}
    else:
        return None
    missing = round(min_score - sum(reason["points"] for reason in reasons), 1)
    if missing <= 0:
        return None
    return {"rule": "floor", "points": missing, "reason_key": f"rule.floor.{name}",
            "facts": {"min_score": min_score, **facts}, "tx_ids": []}


def passed_risk(graph, scores):
    """Кому перешёл риск: получатель -> причина. Отправителям ничего: это могут быть жертвы."""
    hubs = {account for account, is_hub in graph.nodes(data="is_hub") if is_hub}
    best = {}
    for source, score in scores.items():
        if score < LEVEL_RED or source in hubs:
            continue
        for _, receiver, edge in graph.out_edges(source, data=True):
            if receiver in hubs:
                continue
            share = round(edge["total_kzt"] / graph.in_degree(receiver, weight="total_kzt"), 9)
            if share >= PROPAGATION_MIN_SHARE and (share, score) > best.get(receiver, (0,))[:2]:
                best[receiver] = (share, score, source, edge["tx_ids"])
    return {receiver: as_reason(make_result(receiver, "propagation", share, {
        "source": source, "share_in": round(share, 3), "source_score": score, "share_percent": round(share * 100),
    }, tx_ids)) for receiver, (share, score, source, tx_ids) in best.items()}


def summaries(table, graph):
    ops = operations(table)
    ops["in_kzt"] = ops["amount_kzt"].where(ops["incoming"], 0)
    ops["out_kzt"] = ops["amount_kzt"].where(~ops["incoming"], 0)
    accounts = ops.groupby("account").agg(in_kzt=("in_kzt", "sum"), out_kzt=("out_kzt", "sum"),
                                          first=("timestamp", "min"), last=("timestamp", "max"), tx_count=("tx_id", "size"))
    return {row.Index: {
        "in_kzt": round(row.in_kzt), "out_kzt": round(row.out_kzt),
        "counterparties": len(graph.pred[row.Index].keys() | graph.succ[row.Index].keys()),
        "first_seen": str(row.first.date()), "last_seen": str(row.last.date()), "tx_count": row.tx_count,
    } for row in accounts.itertuples()}


def score_accounts(table, graph, results):
    """Карточка на каждый счёт из таблицы, самые высокие оценки первыми. results — ответ run_rules."""
    reasons = defaultdict(list)
    for rule in (rule for rules in SCORE_GROUPS.values() for rule in rules):
        for result in results.get(rule, ()):
            reasons[result["account"]].append(as_reason(result))
    for own in reasons.values():
        fired = {reason["rule"] for reason in own}
        groups = [group for group, rules in SCORE_GROUPS.items() if fired & set(rules)]
        if len(groups) > 1:
            own.append({"rule": "bonus", "points": SCORE_GROUP_BONUS * (len(groups) - 1),
                        "reason_key": "rule.bonus.reason", "facts": {"groups": groups}, "tx_ids": []})
        if floor := floor_reason(own):
            own.append(floor)
    # Все оценки до передачи считаем заранее, поэтому риск не идёт дальше одного шага.
    before = {account: total(own) for account, own in reasons.items()}
    for receiver, reason in passed_risk(graph, before).items():
        reasons[receiver].append(reason)

    cards = {}
    for account, summary in summaries(table, graph).items():
        own = sorted(reasons.get(account, ()), key=lambda reason: reason["points"], reverse=True)
        score = total(own)
        if before.get(account, 0) < LEVEL_YELLOW:
            score = min(score, PROPAGATION_LOW_MAX)
        cards[account] = {"account": account, "score": score, "level": level(score), "reasons": own, "summary": summary}
    # Показываем итоговую оценку источника, как в его карточке: сам он мог тоже получить риск
    for card in cards.values():
        for reason in card["reasons"]:
            if reason["rule"] == "propagation":
                reason["facts"]["source_score"] = cards[reason["facts"]["source"]]["score"]
    return dict(sorted(cards.items(), key=lambda pair: (-pair[1]["score"], pair[0])))
