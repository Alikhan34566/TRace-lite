"""Транзит: деньги пришли на счёт и почти сразу ушли дальше."""
import numpy as np
import pandas as pd

from backend.config import (
    TRANSIT_FAST_BONUS, TRANSIT_FAST_HOURS, TRANSIT_MIN_AMOUNT_KZT, TRANSIT_MIN_INCOMING, TRANSIT_MIN_SHARE,
    TRANSIT_PERIOD_DAYS, TRANSIT_PERIOD_MIN_TURNOVER, TRANSIT_STRENGTH_AT_MIN_SHARE, TRANSIT_WINDOW_HOURS,
    TRANSIT_YOUNG_MIN_INCOMING,
)
from backend.rules.base import by_time, dates_only, evidence, make_result, match_money, split_by, young_accounts

HOUR = np.timedelta64(1, "h")


def periods(times):
    """Начала и концы периодов: первым весь файл, потом каждая полная неделя. Обрывки недель не берём, там доля случайна."""
    week = np.timedelta64(TRANSIT_PERIOD_DAYS, "D")
    full = np.flatnonzero(times + week <= times[-1])
    starts = np.concatenate([[0, times.searchsorted(times[-1] - week, side="right")], full])
    ends = np.concatenate([[len(times), len(times)], times.searchsorted(times[full] + week)])
    return starts, ends


def find_transit(table):
    """Счета с транзитом, самые сильные первыми."""
    table = by_time(table)
    came = table.groupby("to_account")["amount_kzt"].agg(["size", "sum"])
    young = young_accounts(table)
    needed = np.where(came.index.isin(list(young)), TRANSIT_YOUNG_MIN_INCOMING, TRANSIT_MIN_INCOMING)
    enough = came[(came["size"] >= needed) & (came["sum"] >= TRANSIT_MIN_AMOUNT_KZT)].index
    enough = enough[enough.isin(table["from_account"])]
    outgoing = split_by(table, "from_account", enough)
    results = []
    for account, incoming in split_by(table, "to_account", enough).items():
        sent = outgoing[account]
        matches = match_money(incoming, sent, pd.Timedelta(hours=TRANSIT_WINDOW_HOURS))
        if not matches:
            continue
        i, j, used = (np.array(part) for part in zip(*matches))
        came_at, left_at = incoming["timestamp"].to_numpy(), sent["timestamp"].to_numpy()
        starts, ends = periods(came_at)

        def period_sum(values):
            total = np.concatenate([[0], np.cumsum(values)])
            return total[ends] - total[starts]

        amount = period_sum(incoming["amount_kzt"].to_numpy())
        gone = period_sum(np.bincount(i, used, len(incoming)))
        money_hours = period_sum(np.bincount(i, used * ((left_at[j] - came_at[i]) / HOUR), len(incoming)))
        # round: иначе ровно 80% может превратиться в 79.9999999%
        share = np.clip(np.round(gone / np.where(amount > 0, amount, 1), 9), 0, 1)
        least = TRANSIT_YOUNG_MIN_INCOMING if account in young else TRANSIT_MIN_INCOMING
        fits = ((ends - starts >= least) & (amount >= TRANSIT_MIN_AMOUNT_KZT)
                & (amount >= TRANSIT_PERIOD_MIN_TURNOVER * amount[0]) & (share >= TRANSIT_MIN_SHARE))
        if not fits.any():
            continue
        hours = money_hours / np.where(gone > 0, gone, 1)
        no_time = dates_only(incoming, sent)
        progress = (share - TRANSIT_MIN_SHARE) / (1 - TRANSIT_MIN_SHARE)
        strength = TRANSIT_STRENGTH_AT_MIN_SHARE + progress * (1 - TRANSIT_STRENGTH_AT_MIN_SHARE)
        if not no_time:
            strength = strength + TRANSIT_FAST_BONUS * (hours < TRANSIT_FAST_HOURS)
        strength = np.round(np.minimum(strength, 1), 3)

        # Самый сильный период, а из равных самый крупный по сумме.
        best = max(np.flatnonzero(fits), key=lambda n: (strength[n], amount[n]))
        start, end = starts[best], ends[best]
        inside = (i >= start) & (i < end)
        results.append(make_result(account, "transit", float(strength[best]), {
            "share_out": round(float(share[best]), 3),
            "share_out_percent": round(float(share[best]) * 100),
            "hours": None if no_time else round(float(hours[best]), 3),
            "amount_in_kzt": round(float(amount[best])),
            "senders": incoming["from_account"].iloc[start:end].nunique(),
        }, evidence(incoming.iloc[np.unique(i[inside])], sent.iloc[np.unique(j[inside])]),
            "no_time" if no_time else "reason"))
    return sorted(results, key=lambda r: r["points"], reverse=True)
