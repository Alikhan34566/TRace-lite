"""След денег для экрана: счета и переводы вокруг выбранного счёта, роли и номера шагов."""
from collections import Counter

from backend.config import EVIDENCE_MAX_TRANSFERS, SCORE_CLEAR_SENDERS, TRAIL_MAX_ACCOUNTS, TRAIL_MAX_TRANSFERS, TRAIL_NEIGHBORS
from backend.rules.base import by_time, dates_only


def biggest_neighbors(graph, account):
    """Соседи, с которыми было больше всего денег: их показываем, если баллов у счёта нет."""
    money = Counter()
    for sender, receiver, total in [*graph.in_edges(account, "total_kzt"), *graph.out_edges(account, "total_kzt")]:
        money[receiver if sender == account else sender] += total
    return [name for name, _ in money.most_common(TRAIL_NEIGHBORS)]


def find_chain(rules):
    """Счета цепочки по порядку. Кольцо и сбор-раздача важнее: тогда нумеруем их шаги."""
    if "ring" in rules or rules.get("fan", {}).get("type") == "gather_scatter":
        return []
    return rules.get("chain", {}).get("accounts", [])


def find_role(name, account, edges, rules, cycle):
    """Роль по первой подошедшей схеме. «Возможная жертва» только при сборе от многих людей."""
    if name in cycle:
        return "source" if name == cycle[0] else "transit"
    if name in (chain := find_chain(rules)):
        return "source" if name == chain[0] else "receiver" if name == chain[-1] else "transit"
    sends, gets = (name, account) in edges, (account, name) in edges
    fan = rules.get("fan", {}).get("type")
    collects = fan in ("fan_in", "gather_scatter") or rules.get("account_age", {}).get("senders", 0) >= SCORE_CLEAR_SENDERS
    if collects:
        if name == account:
            return "transit" if any(sender == account for sender, _ in edges) else "receiver"
        return "victim" if sends else "receiver"
    if fan == "fan_out" or "structuring" in rules:
        incoming = fan != "fan_out" and rules["structuring"].get("direction") == "in"
        if name == account:
            return "receiver" if incoming else "source"
        return "source" if incoming and sends else "receiver" if gets and not incoming else "normal"
    if "transit" in rules:
        return "transit" if name == account else "source" if sends else "receiver"
    return "normal"


def find_step(sender, receiver, account, rules, cycle):
    """Номер шага. Если есть кольцо, нумеруем только его: иначе две единицы означали бы разное."""
    if cycle:
        at = cycle.index(sender) if sender in cycle else None
        return at + 1 if at is not None and cycle[(at + 1) % len(cycle)] == receiver else None
    if chain := find_chain(rules):
        return next((n for n, pair in enumerate(zip(chain, chain[1:]), 1) if pair == (sender, receiver)), None)
    if rules.get("fan", {}).get("type") == "gather_scatter":
        return 1 if receiver == account else 2
    return None


def route_steps(table, tx_ids):
    """Переводы самого кольца или цепочки по порядку. На стрелке графа могут быть и другие переводы между теми же счетами."""
    found = table.set_index("tx_id").loc[tx_ids]  # по времени порядок теряется, если есть только даты
    steps = [{"step": n, "from": row.from_account, "to": row.to_account, "amount_kzt": round(row.amount_kzt)}
             for n, row in enumerate(found.itertuples(), 1)]
    if not dates_only(found):
        times = found["timestamp"].tolist()
        hours = lambda start, end: round((end - start).total_seconds() / 3600, 3)  # экран пишет часы и минуты
        for n in range(1, len(steps)):
            steps[n]["hours"] = hours(times[n - 1], times[n])
        if steps[-1]["to"] == steps[0]["from"]:
            steps[-1]["loop_hours"] = hours(times[0], times[-1])
    return steps


def collect_steps(facts, account):
    """Сбор и раздача: два шага, стрелок в каждом много. hours — обычная пауза между ними."""
    hand_out = {"step": 2, "from": account, "receivers": facts["receivers"], "amount_kzt": facts["amount_out_kzt"]}
    if facts["median_delay_hours"] is not None:
        hand_out["hours"] = facts["median_delay_hours"]
    return [{"step": 1, "senders": facts["senders"], "to": account, "amount_kzt": facts["amount_in_kzt"]}, hand_out]


def find_steps(table, reasons, account):
    """Шаги для подписей «Показать путь». Номера те же, что на стрелках: их ставит find_step."""
    by_rule = {reason["rule"]: reason for reason in reasons}
    if "ring" in by_rule:
        return route_steps(table, by_rule["ring"]["tx_ids"])
    if by_rule.get("fan", {}).get("facts", {}).get("type") == "gather_scatter":
        return collect_steps(by_rule["fan"]["facts"], account)
    if "chain" in by_rule:
        return route_steps(table, by_rule["chain"]["tx_ids"])
    return []


def find_evidence(table, reasons, account):
    """Переводы, на которых стоит объяснение: по шагам, а без шагов по причинам. У надбавок своих переводов нет.

    transfers отдаём здесь, а не берём из графа: он большие схемы обрезает.
    """
    ids = {reason["rule"]: reason["tx_ids"] for reason in reasons}
    found = by_time(table[table["tx_id"].isin({tx_id for tx_ids in ids.values() for tx_id in tx_ids})])
    columns = ("tx_id", "timestamp", "from_account", "to_account", "amount", "currency")
    rows = {tx_id: {"tx_id": tx_id, "timestamp": str(when), "from": sender, "to": receiver, "amount": amount, "currency": currency}
            for tx_id, when, sender, receiver, amount, currency in zip(*(found[c].tolist() for c in columns))}
    chain = find_chain({reason["rule"]: reason["facts"] for reason in reasons})
    if "ring" in ids or chain:  # на шаг ровно один перевод, номера уже по порядку шагов
        groups = [({"step": n}, {tx_id}) for n, tx_id in enumerate(ids["chain" if chain else "ring"], 1)]
    elif find_steps(table, reasons, account):
        incoming = {tx_id for tx_id in ids["fan"] if rows[tx_id]["to"] == account}
        groups = [({"step": 1}, incoming), ({"step": 2}, set(ids["fan"]) - incoming)]
    else:
        groups = [({"rule": rule}, set(tx_ids)) for rule, tx_ids in ids.items()]
    evidence = []
    for name, proofs in groups:
        if own := [row for tx_id, row in rows.items() if tx_id in proofs]:
            evidence.append({**name, "tx_ids": [row["tx_id"] for row in own], "transfers": own[:EVIDENCE_MAX_TRANSFERS]})
    return evidence


def trail(table, graph, cards, account):
    """Переводы, за которые счёт получил баллы. Большой след обрезаем по сумме и говорим, сколько счетов скрыто."""
    reasons = cards[account]["reasons"]
    rules = {reason["rule"]: reason["facts"] for reason in reasons}
    cycle = rules.get("ring", {}).get("cycle", [])
    if proofs := {tx_id for reason in reasons for tx_id in reason["tx_ids"]}:
        found = table[table["tx_id"].isin(proofs)]
    else:
        near = biggest_neighbors(graph, account)
        senders, receivers = table["from_account"], table["to_account"]
        found = table[((senders == account) & receivers.isin(near)) | ((receivers == account) & senders.isin(near))]

    edges, money = {}, Counter()
    columns = ("from_account", "to_account", "amount_kzt", "tx_id", "timestamp", "amount", "currency")
    for sender, receiver, kzt, tx_id, when, amount, currency in zip(*(by_time(found)[c].tolist() for c in columns)):
        edge = edges.setdefault((sender, receiver), {"count": 0, "total_kzt": 0, "transfers": []})
        edge["count"] += 1
        edge["total_kzt"] += kzt
        if len(edge["transfers"]) < TRAIL_MAX_TRANSFERS:
            edge["transfers"].append({"tx_id": tx_id, "timestamp": str(when), "amount": amount, "currency": currency})
        money[sender] += kzt
        money[receiver] += kzt

    first = dict.fromkeys([account, *cycle, *find_chain(rules)])  # выбранный счёт, кольцо и цепочку не скрываем никогда
    names = [*first, *(name for name, _ in money.most_common() if name not in first)]
    shown = set(names[:TRAIL_MAX_ACCOUNTS])
    return {
        "account": account,
        "nodes": [{"account": name, "role": find_role(name, account, edges, rules, cycle), "score": cards[name]["score"]}
                  for name in names[:TRAIL_MAX_ACCOUNTS]],
        "edges": [{"from": sender, "to": receiver, "step": find_step(sender, receiver, account, rules, cycle),
                   **edge, "total_kzt": round(edge["total_kzt"])}
                  for (sender, receiver), edge in edges.items() if sender in shown and receiver in shown],
        "steps": find_steps(table, reasons, account),
        "hidden_accounts": len(names) - len(shown),
    }
