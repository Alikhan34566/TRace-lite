"""Кольцо: деньги прошли по цепочке счетов и вернулись к первому."""
import logging
from bisect import bisect_left
from collections import defaultdict, namedtuple

import pandas as pd

from backend.config import (
    RING_BASE_STRENGTH, RING_BONUS, RING_FAST_DAYS, RING_HIGH_RETAINED_SHARE, RING_MAX_LENGTH, RING_MAX_STEPS,
    RING_MIN_LENGTH, RING_MIN_RETAINED_SHARE, RING_WINDOW_DAYS,
)
from backend.rules.base import by_time, make_result

log = logging.getLogger(__name__)
DAY = pd.Timedelta(days=1).value
Move = namedtuple("Move", "when kzt src dst tx_id")


def walk(moves):
    """Цепочки переводов, которые вернулись к первому счёту.

    От каждого перевода идём только к более поздним переводам получателя, поэтому порядок верный сразу.
    """
    window = pd.Timedelta(days=RING_WINDOW_DAYS).value
    outgoing = defaultdict(list)
    for move in moves:
        outgoing[move.src].append(move)
    times = {account: [move.when for move in sent] for account, sent in outgoing.items()}
    steps = 0
    # Крупные суммы первыми: если упрёмся в предел, без проверки останутся мелкие.
    for first in sorted(moves, key=lambda move: -move.kzt):
        chains = [[first]]
        while chains:
            chain = chains.pop()
            last = chain[-1]
            sent = outgoing.get(last.dst, [])
            for n in range(bisect_left(times.get(last.dst, []), last.when), len(sent)):
                move = sent[n]
                if move.when - first.when > window:
                    break
                steps += 1
                if steps > RING_MAX_STEPS:
                    log.warning("Поиск колец остановлен после %s шагов: часть мелких переводов не проверена", RING_MAX_STEPS)
                    return
                if not RING_MIN_RETAINED_SHARE <= move.kzt / first.kzt <= 1 / RING_MIN_RETAINED_SHARE:
                    continue
                longer = [*chain, move]
                if move.dst == first.src:
                    if len(longer) >= RING_MIN_LENGTH:
                        yield longer
                elif len(longer) < RING_MAX_LENGTH and all(move.dst != passed.src for passed in chain):
                    chains.append(longer)


def find_rings(table, graph):
    """Разные кольца, самые сильные первыми. Граф нужен только для метки хабов."""
    hubs = [account for account, is_hub in graph.nodes(data="is_hub") if is_hub]
    table = by_time(table[~table["from_account"].isin(hubs) & ~table["to_account"].isin(hubs)])
    moves = [Move(*row) for row in zip(
        table["timestamp"].astype("datetime64[ns]").astype("int64").tolist(), table["amount_kzt"].tolist(),
        table["from_account"], table["to_account"], table["tx_id"])]

    best = {}
    for chain in walk(moves):
        span = pd.Timedelta(chain[-1].when - chain[0].when)
        no_time = all(move.when % DAY == 0 for move in chain)  # все переводы ровно в полночь
        share = min(chain[-1].kzt / chain[0].kzt, 1)
        strength = (RING_BASE_STRENGTH + RING_BONUS * (span <= pd.Timedelta(days=RING_FAST_DAYS))
                    + RING_BONUS * (share >= RING_HIGH_RETAINED_SHARE))
        cycle = [move.src for move in chain]
        ring = {
            "strength": round(strength, 3),
            "kind": "no_time" if no_time else "reason",
            "facts": {
                "cycle": cycle,
                "length": len(cycle),
                "span_hours": None if no_time else round(span / pd.Timedelta(hours=1), 1),
                "start_kzt": round(chain[0].kzt),
                "end_kzt": round(chain[-1].kzt),
                "retained_share": round(share, 3),
                "retained_percent": round(share * 100),
            },
            "tx_ids": [move.tx_id for move in chain],
        }
        # A-B-C и B-C-A — одно кольцо, поэтому ключ всегда начинаем с одного и того же счёта.
        turn = cycle.index(min(cycle))
        key = (*cycle[turn:], *cycle[:turn])
        order = (ring["strength"], share, -span)
        if key not in best or order > best[key][0]:
            best[key] = (order, ring)
    return [ring for _, ring in sorted(best.values(), key=lambda pair: pair[0], reverse=True)]


def find_ring(table, graph):
    """Результат для каждого счёта, который прошли деньги. Счёт из нескольких колец получает самое сильное."""
    results = {}
    for ring in find_rings(table, graph):
        for account in ring["facts"]["cycle"]:
            if account not in results:
                results[account] = make_result(account, "ring", ring["strength"], ring["facts"], ring["tx_ids"], ring["kind"])
    return list(results.values())
