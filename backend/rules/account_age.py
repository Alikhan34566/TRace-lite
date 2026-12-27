"""Новый или спящий счёт: появился или проснулся и сразу крупные деньги."""
import pandas as pd

from backend.config import (
    AGE_FULL_AMOUNT_KZT, AGE_GAP_DAYS, AGE_MIN_AMOUNT_KZT, AGE_NEW_DAYS, AGE_NEW_WINDOW_DAYS, AGE_PROOF_SHARE,
    AGE_STRENGTH_AT_MIN, AGE_WAKE_WINDOW_DAYS,
)
from backend.rules.base import evidence, make_result, millions, operations, split_by

GAP = pd.Timedelta(days=AGE_GAP_DAYS)


def largest(window):
    """Самые крупные переводы, которые вместе дают нужную долю суммы: без мелких покупок."""
    window = window.sort_values("amount_kzt", ascending=False, kind="stable")
    before = window["amount_kzt"].cumsum() - window["amount_kzt"]
    return window[before < AGE_PROOF_SHARE * window["amount_kzt"].sum()]


def find_account_age(table):
    """Новые и спящие счета с крупными суммами, самые сильные первыми."""
    if table.empty:
        return []
    ops = operations(table)
    start, end = ops["timestamp"].iloc[0], ops["timestamp"].iloc[-1]
    ops["gap"] = ops.groupby("account")["timestamp"].diff()
    first = ops.groupby("account")["timestamp"].min()
    # В коротком файле все счета появились недавно, поэтому до первой операции нужен запас данных.
    new = set(first[(end - first < pd.Timedelta(days=AGE_NEW_DAYS)) & (first - start >= GAP)].index)
    dormant = set(ops["account"][ops["gap"] >= GAP])

    results = []
    for account, own in split_by(ops, "account", new | dormant).items():
        kind, days = ("new", AGE_NEW_WINDOW_DAYS) if account in new else ("dormant", AGE_WAKE_WINDOW_DAYS)
        starts = [(first[account], None)] if account in new else own.loc[own["gap"] >= GAP, ["timestamp", "gap"]].values
        found = []  # (сумма, пауза, операции после начала, переводы из суммы)
        for since, gap in starts:
            after = own[own["timestamp"] >= since]
            window = after[after["timestamp"] < since + pd.Timedelta(days=days)]
            if account in new:
                window = window[window["incoming"]]
            found.append((float(window["amount_kzt"].sum()), gap, after, window))
        amount, gap, after, window = max(found, key=lambda option: option[0])
        if amount < AGE_MIN_AMOUNT_KZT:
            continue
        progress = min((amount - AGE_MIN_AMOUNT_KZT) / (AGE_FULL_AMOUNT_KZT - AGE_MIN_AMOUNT_KZT), 1)
        results.append(make_result(account, "account_age", AGE_STRENGTH_AT_MIN + progress * (1 - AGE_STRENGTH_AT_MIN), {
            "type": kind,
            "first_seen": str(first[account].date()),
            "gap_days": None if gap is None else pd.Timedelta(gap).days,
            "amount_kzt": round(amount),
            "days_active": after["timestamp"].dt.date.nunique(),
            "amount_million": millions(amount),
        }, evidence(largest(window)), kind))
    return sorted(results, key=lambda r: r["points"], reverse=True)
