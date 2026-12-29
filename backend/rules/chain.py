"""Цепочка: крупная сумма быстро прошла через несколько счетов подряд и почти не уменьшилась."""
from bisect import bisect_right
from collections import defaultdict

import pandas as pd

from backend.config import (
    CHAIN_FULL_TRANSFERS, CHAIN_HOP_HOURS, CHAIN_MAX_CANDIDATES, CHAIN_MAX_GROWTH, CHAIN_MAX_TRANSFERS,
    CHAIN_MIN_AMOUNT_KZT, CHAIN_MIN_RETAINED_SHARE, CHAIN_MIN_TRANSFERS, CHAIN_STRENGTH_AT_MIN,
)
from backend.rules.base import by_time, make_result

HOP = pd.Timedelta(hours=CHAIN_HOP_HOURS).value


def find_paths(times, amounts, senders, receivers):
    """Цепочки номеров переводов. Каждый перевод входит только в одну, поэтому поиск не разрастается."""
    leaving = defaultdict(list)  # счёт -> номера его исходящих по времени
    for i, sender in enumerate(senders):
        leaving[sender].append(i)
    paths, taken = {}, set()
    for i, receiver in enumerate(receivers):
        path = paths.pop(i, [i])
        own, following = leaving.get(receiver, []), None
        first = bisect_right(own, times[i], key=times.__getitem__)
        if len(path) < CHAIN_MAX_TRANSFERS:
            passed = {senders[path[0]], *(receivers[n] for n in path)}
            for j in own[first:first + CHAIN_MAX_CANDIDATES]:
                if times[j] - times[i] > HOP:
                    break
                share = amounts[j] / amounts[i]
                if j not in taken and receivers[j] not in passed and CHAIN_MIN_RETAINED_SHARE <= share <= CHAIN_MAX_GROWTH:
                    following = j
                    break
        if following is not None:
            taken.add(following)
            paths[following] = [*path, following]
        elif len(path) >= CHAIN_MIN_TRANSFERS:
            yield path


def find_chain(table, graph, rings=()):
    """Счета, через которые прошла цепочка, самые сильные первыми.

    Первого отправителя не отмечаем: он может быть пострадавшим. Переводы колец не берём: за них баллы уже есть.
    Если в файле только даты, порядок внутри дня неизвестен и цепочек не будет.
    """
    hubs = [account for account, is_hub in graph.nodes(data="is_hub") if is_hub]
    in_ring = {pair for ring in rings for cycle in [ring["facts"]["cycle"]] for pair in zip(cycle, cycle[1:] + cycle[:1])}
    table = by_time(table[(table["amount_kzt"] >= CHAIN_MIN_AMOUNT_KZT)
                          & ~table["from_account"].isin(hubs) & ~table["to_account"].isin(hubs)])
    if in_ring:
        table = table[[pair not in in_ring for pair in zip(table["from_account"], table["to_account"])]]
    times = table["timestamp"].astype("datetime64[ns]").astype("int64").tolist()
    amounts, senders, receivers, tx_ids = (table[name].tolist() for name in ("amount_kzt", "from_account", "to_account", "tx_id"))

    best = {}
    for path in find_paths(times, amounts, senders, receivers):
        accounts = [senders[path[0]], *(receivers[n] for n in path)]
        share = min(amounts[path[-1]] / amounts[path[0]], 1)
        strength = 1 if len(path) >= CHAIN_FULL_TRANSFERS else CHAIN_STRENGTH_AT_MIN
        facts = {
            "accounts": accounts,
            "length": len(accounts),
            "span_hours": round((times[path[-1]] - times[path[0]]) / 3.6e12, 3),
            "start_kzt": round(amounts[path[0]]),
            "end_kzt": round(amounts[path[-1]]),
            "retained_share": round(share, 3),
            "retained_percent": round(share * 100),
        }
        for account in accounts[1:]:
            order = (strength, facts["start_kzt"])
            if account not in best or order > best[account][0]:
                best[account] = (order, make_result(account, "chain", strength, facts, [tx_ids[n] for n in path]))
    return [result for _, result in sorted(best.values(), key=lambda pair: pair[0], reverse=True)]
