"""Новый или спящий счёт: появился или проснулся и сразу крупные деньги."""
import pandas as pd

from backend.config import (
    AGE_FULL_AMOUNT_KZT, AGE_GAP_DAYS, AGE_MIN_AMOUNT_KZT, AGE_NEW_WINDOW_DAYS, AGE_PROOF_SHARE, AGE_SMALL_COUNT,
    AGE_SMALL_KZT, AGE_STRENGTH_AT_MIN, AGE_WAKE_WINDOW_DAYS,
)
from backend.rules.base import data_period, day_text, evidence, make_result, millions, operations, split_by

GAP = pd.Timedelta(days=AGE_GAP_DAYS)


def largest(window):
    """Самые крупные переводы, которые вместе дают нужную долю суммы: без мелких покупок."""
    window = window.sort_values("amount_kzt", ascending=False, kind="stable")
    before = window["amount_kzt"].cumsum() - window["amount_kzt"]
    return window[before < AGE_PROOF_SHARE * window["amount_kzt"].sum()]


def find_starts(own, start):
    """Операции, с которых счёт появился или проснулся: (тип, номер операции, пауза, сколько мелких пропустили).

    Одна-две мелкие операции паузу не прерывают: иначе покупка на 100 ₸ прятала бы спящий счёт,
    а пробный перевод — новый. В коротком файле все счета появились недавно, поэтому новому счёту
    нужны данные за AGE_GAP_DAYS до его первой операции.
    """
    times, small = own["timestamp"].tolist(), (own["amount_kzt"] <= AGE_SMALL_KZT).tolist()
    is_new = times[0] - start >= GAP
    for n, when in enumerate(times):
        for skipped in range(AGE_SMALL_COUNT + 1):
            previous = n - skipped - 1
            if previous < 0:
                if is_new:
                    yield "new", n, None, skipped
                break
            if when - times[previous] >= GAP:
                yield "dormant", n, when - times[previous], skipped
                break
            if not small[previous]:
                break


def find_account_age(table):
    """Новые и спящие счета с крупными суммами, самые сильные первыми."""
    if table.empty:
        return []
    ops = operations(table)
    data_start, _ = data_period(table)
    turnover = ops.groupby("account")["amount_kzt"].sum()  # сначала отсеиваем мелкие счета: их большинство
    results = []
    for account, own in split_by(ops, "account", turnover[turnover >= AGE_MIN_AMOUNT_KZT].index).items():
        found = []  # (сумма, тип, пауза, пропущено мелких, операции после начала, переводы из суммы)
        for kind, n, gap, skipped in find_starts(own, data_start):
            after = own.iloc[n:]
            days = AGE_NEW_WINDOW_DAYS if kind == "new" else AGE_WAKE_WINDOW_DAYS
            window = after[after["timestamp"] < after["timestamp"].iloc[0] + pd.Timedelta(days=days)]
            if kind == "new":
                window = window[window["incoming"]]
            found.append((float(window["amount_kzt"].sum()), kind, gap, skipped, after, window))
        if not found:
            continue
        amount, kind, gap, skipped, after, window = max(found, key=lambda option: option[0])
        if amount < AGE_MIN_AMOUNT_KZT:
            continue
        first = own["timestamp"].iloc[0]
        progress = min((amount - AGE_MIN_AMOUNT_KZT) / (AGE_FULL_AMOUNT_KZT - AGE_MIN_AMOUNT_KZT), 1)
        results.append(make_result(account, "account_age", AGE_STRENGTH_AT_MIN + progress * (1 - AGE_STRENGTH_AT_MIN), {
            "type": kind,
            "first_seen": str(first.date()),
            "first_seen_text": day_text(first),
            "gap_days": None if gap is None else gap.days,
            "small_ops": skipped,
            "senders": window["other"][window["incoming"] & (window["amount_kzt"] > AGE_SMALL_KZT)].nunique(),
            "amount_kzt": round(amount),
            "days_active": after["timestamp"].dt.date.nunique(),
            "amount_million": millions(amount),
        }, evidence(largest(window)), "dormant_small" if kind == "dormant" and skipped else kind))
    return sorted(results, key=lambda r: r["points"], reverse=True)
