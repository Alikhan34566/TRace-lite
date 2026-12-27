"""Транзит: деньги пришли на счёт и почти сразу ушли дальше."""
from collections import deque

import pandas as pd

from backend.config import (
    TRANSIT_FAST_BONUS, TRANSIT_FAST_HOURS, TRANSIT_MIN_AMOUNT_KZT, TRANSIT_MIN_INCOMING,
    TRANSIT_MIN_SHARE, TRANSIT_STRENGTH_AT_MIN_SHARE, TRANSIT_WINDOW_HOURS,
)
from backend.rules.base import make_result


def match_money(incoming, outgoing):
    """FIFO: исходящий перевод тратит самые старые деньги, пришедшие не раньше окна.

    Каждый тенге учитывается один раз, поэтому зарплата фирмы из накоплений не похожа на транзит.
    Возвращает сумму ушедшего, среднее время на счёте в часах и номера совпавших переводов по времени.
    """
    window = pd.Timedelta(hours=TRANSIT_WINDOW_HOURS)
    waiting = deque(zip(incoming["timestamp"], incoming["amount_kzt"], incoming["tx_id"]))
    arrived, gone, money_hours, tx_ids = deque(), 0, 0, {}
    for when, left, out_id in zip(outgoing["timestamp"], outgoing["amount_kzt"], outgoing["tx_id"]):
        while waiting and waiting[0][0] <= when:
            arrived.append(waiting.popleft())
        while arrived and when - arrived[0][0] > window:
            arrived.popleft()
        while arrived and left > 0:
            came, amount, in_id = arrived.popleft()
            used = min(left, amount)
            gone += used
            money_hours += used * (when - came).total_seconds() / 3600
            left -= used
            tx_ids[in_id], tx_ids[out_id] = came, when
            if amount > used:
                arrived.appendleft((came, amount - used, in_id))
    return gone, money_hours / gone if gone else 0, sorted(tx_ids, key=tx_ids.get)


def find_transit(table):
    """Счета с транзитом, самые сильные первыми."""
    table = table.sort_values("timestamp", kind="stable")
    outgoing = dict(list(table.groupby("from_account")))
    results = []
    for account, incoming in table.groupby("to_account"):
        total = incoming["amount_kzt"].sum()
        if account not in outgoing or len(incoming) < TRANSIT_MIN_INCOMING or total < TRANSIT_MIN_AMOUNT_KZT:
            continue
        gone, hours, tx_ids = match_money(incoming, outgoing[account])
        share = min(float(gone / total), 1)
        if share < TRANSIT_MIN_SHARE:
            continue
        progress = (share - TRANSIT_MIN_SHARE) / (1 - TRANSIT_MIN_SHARE)
        strength = TRANSIT_STRENGTH_AT_MIN_SHARE + progress * (1 - TRANSIT_STRENGTH_AT_MIN_SHARE)
        if hours < TRANSIT_FAST_HOURS:
            strength += TRANSIT_FAST_BONUS
        results.append(make_result(account, "transit", strength, {
            "share_out": round(share, 3),
            "hours": round(hours, 1),
            "amount_in_kzt": round(float(total)),
            "senders": incoming["from_account"].nunique(),
        }, tx_ids))
    return sorted(results, key=lambda r: r["points"], reverse=True)
