"""Кольцо: деньги прошли по цепочке счетов и вернулись к первому."""
import logging
from bisect import bisect_left
from collections import defaultdict, namedtuple

import pandas as pd

from backend.config import (
    RING_BASE_STRENGTH, RING_BONUS, RING_FAST_DAYS, RING_HIGH_RETAINED_SHARE, RING_MAX_FOUND, RING_MAX_LENGTH,
    RING_MAX_PASSES, RING_MAX_STEPS, RING_MIN_AMOUNT_KZT, RING_MIN_LENGTH, RING_MIN_RETAINED_SHARE, RING_WINDOW_DAYS,
)
from backend.rules.base import by_time, make_result

log = logging.getLogger(__name__)
DAY = pd.Timedelta(days=1).value
Move = namedtuple("Move", "when kzt src dst tx_id")


def fair_share(budget, count):
    """Сколько шагов поиска достаётся каждому из count начальных переводов. Не меньше, чем на одно простое кольцо."""
    return max(RING_MAX_LENGTH, budget // count)


def walk(moves, found, unchecked):
    """Цепочки переводов, которые вернулись к первому счёту.

    От каждого перевода идём только к более поздним переводам получателя, поэтому порядок верный сразу.
    Шаги делятся поровну между начальными переводами: иначе несколько активных фирм заняли бы весь поиск.
    Кому не хватило, продолжает с того же места на оставшихся шагах. Кто не успел, попадает в список unchecked.
    found — разные кольца, которые уже нашёл вызывающий код. Их число ограничено и тоже делится поровну,
    как и число проходов: одно кольцо можно пройти разными переводами много раз.
    """
    window = pd.Timedelta(days=RING_WINDOW_DAYS).value
    outgoing = defaultdict(list)
    for move in moves:
        outgoing[move.src].append(move)
    times = {account: [move.when for move in sent] for account, sent in outgoing.items()}

    def next_after(move):
        return bisect_left(times.get(move.dst, []), move.when)

    budget, passes = RING_MAX_STEPS, RING_MAX_PASSES
    # Крупные суммы первыми: им достанутся и оставшиеся шаги. Место поиска: (цепочка, номер следующего перевода).
    starts = sorted((move for move in moves if move.kzt >= RING_MIN_AMOUNT_KZT), key=lambda move: -move.kzt)
    queue = [[([first], next_after(first))] for first in starts]
    while queue and budget and passes and len(found) < RING_MAX_FOUND:
        share, unfinished = fair_share(budget, len(queue)), []
        passes_share = fair_share(passes, len(queue))
        rings_share = max(1, (RING_MAX_FOUND - len(found)) // len(queue))
        for places in queue:
            steps = min(share, budget)
            passes_left = min(passes_share, passes)
            passes -= passes_left
            enough = min(len(found) + rings_share, RING_MAX_FOUND)
            budget -= steps
            while places and steps and passes_left and len(found) < enough:
                chain, n = places.pop()
                first, sent = chain[0], outgoing.get(chain[-1].dst, [])
                if n == len(sent) or sent[n].when - first.when > window:
                    continue
                move = sent[n]
                places.append((chain, n + 1))
                steps -= 1
                if not RING_MIN_RETAINED_SHARE <= move.kzt / first.kzt <= 1 / RING_MIN_RETAINED_SHARE:
                    continue
                longer = [*chain, move]
                if move.dst == first.src:
                    if len(longer) >= RING_MIN_LENGTH:
                        passes_left -= 1
                        yield longer
                elif len(longer) < RING_MAX_LENGTH and all(move.dst != passed.src for passed in chain):
                    places.append((longer, next_after(move)))
            budget += steps  # неистраченное вернём остальным
            passes += passes_left
            if places:
                unfinished.append(places)
        queue = unfinished
    unchecked.extend(places[0][0][0] for places in queue)


def find_rings(table, graph):
    """Разные кольца, самые сильные первыми, и сколько начальных переводов не успели проверить до конца.

    Граф нужен только для метки хабов.
    """
    hubs = [account for account, is_hub in graph.nodes(data="is_hub") if is_hub]
    table = by_time(table[~table["from_account"].isin(hubs) & ~table["to_account"].isin(hubs)])
    moves = [Move(*row) for row in zip(
        table["timestamp"].astype("datetime64[ns]").astype("int64").tolist(), table["amount_kzt"].tolist(),
        table["from_account"], table["to_account"], table["tx_id"])]

    best, unchecked = {}, []
    for chain in walk(moves, best, unchecked):
        span = pd.Timedelta(chain[-1].when - chain[0].when)
        no_time = all(move.when % DAY == 0 for move in chain)  # все переводы ровно в полночь
        share = min(chain[-1].kzt / chain[0].kzt, 1)
        fast = not no_time and span <= pd.Timedelta(days=RING_FAST_DAYS)
        strength = (RING_BASE_STRENGTH + RING_BONUS * fast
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
    if unchecked:
        log.warning("Поиск колец остановлен на пределе: найдено %s, не проверено до конца переводов: %s", len(best), len(unchecked))
    return [ring for _, ring in sorted(best.values(), key=lambda pair: pair[0], reverse=True)], len(unchecked)


def ring_accounts(rings):
    """Результат для каждого счёта, который прошли деньги. Счёт из нескольких колец получает самое сильное."""
    results = {}
    for ring in rings:
        for account in ring["facts"]["cycle"]:
            if account not in results:
                results[account] = make_result(account, "ring", ring["strength"], ring["facts"], ring["tx_ids"], ring["kind"])
    return list(results.values())


def find_ring(table, graph):
    """Как у остальных правил: список результатов по счетам."""
    return ring_accounts(find_rings(table, graph)[0])
