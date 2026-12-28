"""Новый или спящий счёт: появился или проснулся и сразу крупные деньги."""
from bisect import bisect_left
from math import fsum

import pandas as pd

from backend.config import (
    AGE_FULL_AMOUNT_KZT, AGE_GAP_DAYS, AGE_MIN_AMOUNT_KZT, AGE_NEW_WINDOW_DAYS, AGE_PROOF_SHARE, AGE_SMALL_COUNT,
    AGE_SMALL_KZT, AGE_STRENGTH_AT_MIN, AGE_WAKE_WINDOW_DAYS,
)
from backend.rules.base import data_period, day_text, make_result, millions, operations

# Время здесь в наносекундах, а операции в списках: таблица pandas на каждый счёт занимала сервер на минуту
DAY = pd.Timedelta(days=1).value
GAP = AGE_GAP_DAYS * DAY


def largest(rows, amounts):
    """Самые крупные переводы, которые вместе дают нужную долю суммы: без мелких покупок."""
    enough, taken, kept = AGE_PROOF_SHARE * fsum(amounts[i] for i in rows), 0, []
    for i in sorted(rows, key=lambda i: -amounts[i]):
        if taken >= enough:
            break
        taken += amounts[i]
        kept.append(i)
    return kept


def find_starts(times, amounts, start):
    """Операции, с которых счёт появился или проснулся: (тип, номер операции, пауза, сколько мелких пропустили).

    Одна-две мелкие операции паузу не прерывают: иначе покупка на 100 ₸ прятала бы спящий счёт,
    а пробный перевод — новый. В коротком файле все счета появились недавно, поэтому новому счёту
    нужны данные за AGE_GAP_DAYS до его первой операции.
    """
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
            if amounts[previous] > AGE_SMALL_KZT:
                break


def find_account_age(table):
    """Новые и спящие счета с крупными суммами, самые сильные первыми."""
    if table.empty:
        return []
    ops = operations(table)
    data_start = data_period(table)[0].value
    turnover = ops.groupby("account")["amount_kzt"].sum()  # сначала отсеиваем мелкие счета: их большинство
    ops = ops[ops["account"].isin(turnover[turnover >= AGE_MIN_AMOUNT_KZT].index)].sort_values("account", kind="stable")
    all_times = ops["timestamp"].astype("datetime64[ns]").astype("int64").tolist()
    columns = [all_times, *(ops[name].tolist() for name in ("amount_kzt", "incoming", "other", "tx_id"))]
    results, end = [], 0
    for account, count in ops.groupby("account").size().items():
        begin, end = end, end + count
        times, amounts, incoming, others, tx_ids = (column[begin:end] for column in columns)
        found = []  # (сумма, тип, номер первой операции, пауза, пропущено мелких, номера переводов из суммы)
        for kind, n, gap, skipped in find_starts(times, amounts, data_start):
            days = AGE_NEW_WINDOW_DAYS if kind == "new" else AGE_WAKE_WINDOW_DAYS
            window = range(n, bisect_left(times, times[n] + days * DAY))
            if kind == "new":
                window = [i for i in window if incoming[i]]
            found.append((fsum(amounts[i] for i in window), kind, n, gap, skipped, window))
        if not found:
            continue
        amount, kind, n, gap, skipped, window = max(found, key=lambda option: option[0])
        if amount < AGE_MIN_AMOUNT_KZT:
            continue
        first = pd.Timestamp(times[0])
        progress = min((amount - AGE_MIN_AMOUNT_KZT) / (AGE_FULL_AMOUNT_KZT - AGE_MIN_AMOUNT_KZT), 1)
        results.append(make_result(account, "account_age", AGE_STRENGTH_AT_MIN + progress * (1 - AGE_STRENGTH_AT_MIN), {
            "type": kind,
            "first_seen": str(first.date()),
            "first_seen_text": day_text(first),
            "gap_days": None if gap is None else gap // DAY,
            "small_ops": skipped,
            "senders": len({others[i] for i in window if incoming[i] and amounts[i] > AGE_SMALL_KZT}),
            "amount_kzt": round(amount),
            "days_active": len({when // DAY for when in times[n:]}),
            "amount_million": millions(amount),
        }, [tx_ids[i] for i in sorted(largest(window, amounts), key=times.__getitem__)],
            "dormant_small" if kind == "dormant" and skipped else kind))
    return sorted(results, key=lambda r: r["points"], reverse=True)
