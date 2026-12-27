"""Дробление: крупную сумму делят на несколько переводов чуть ниже порога контроля."""
import numpy as np

from backend.config import (
    STRUCT_BAND_MIN_SHARE, STRUCT_FULL_COUNT, STRUCT_MIN_COUNT, STRUCT_MIN_SENDERS,
    STRUCT_PAYROLL_MIN_GAP_DAYS, STRUCT_SAME_DAY_BONUS, STRUCT_STRENGTH_AT_MIN, STRUCT_THRESHOLD_KZT, STRUCT_WINDOW_DAYS,
)
from backend.rules.base import by_time, dates_only, make_result, split_by
from backend.rules.fan import is_regular


def best_window(transfers, min_senders):
    """Окно с наибольшим числом переводов или None. Из равных: всё в один день, затем большая сумма."""
    if transfers["from_account"].nunique() < min_senders:
        return None  # иначе у пары счетов с тысячами переводов перебрали бы все окна зря
    times = transfers["timestamp"].to_numpy()
    starts = np.arange(len(times))
    ends = times.searchsorted(times + np.timedelta64(STRUCT_WINDOW_DAYS, "D"))
    counts = ends - starts
    total = np.concatenate([[0], np.cumsum(transfers["amount_kzt"].to_numpy())])
    sums = total[ends] - total[starts]
    dates = times.astype("datetime64[D]")
    one_day = dates[ends - 1] == dates
    fits = np.flatnonzero((counts >= STRUCT_MIN_COUNT) & (sums > STRUCT_THRESHOLD_KZT))
    for n in sorted(fits, key=lambda n: (counts[n], one_day[n], sums[n]), reverse=True):
        window = transfers.iloc[n:ends[n]]
        if window["from_account"].nunique() >= min_senders:
            return window
    return None


def is_payroll(window, outgoing):
    """Каждому по одному переводу, и похожую сумму платили и в другое время, но не чаще раза в неделю."""
    return window["to_account"].is_unique and is_regular(window, outgoing, STRUCT_PAYROLL_MIN_GAP_DAYS)


def window_strength(window):
    progress = min((len(window) - STRUCT_MIN_COUNT) / (STRUCT_FULL_COUNT - STRUCT_MIN_COUNT), 1)
    strength = STRUCT_STRENGTH_AT_MIN + progress * (1 - STRUCT_STRENGTH_AT_MIN)
    return min(strength + STRUCT_SAME_DAY_BONUS * (window["timestamp"].dt.date.nunique() == 1), 1)


def find_structuring(table):
    """Счета с дроблением, самые сильные первыми."""
    table = by_time(table)
    amount = table["amount_kzt"]
    band = table[(amount >= STRUCT_BAND_MIN_SHARE * STRUCT_THRESHOLD_KZT) & (amount < STRUCT_THRESHOLD_KZT)]

    def candidates(column):
        count = band[column].value_counts()
        return split_by(band, column, count[count >= STRUCT_MIN_COUNT].index)

    sent, received = candidates("from_account"), candidates("to_account")
    all_sent = split_by(table, "from_account", sent)
    results = []
    for account in sorted(sent.keys() | received.keys()):
        found = []  # (направление, окно); out первым: при полном равенстве берём его
        if account in sent:
            window = best_window(sent[account], 1)
            if window is not None and not is_payroll(window, all_sent[account]):
                found.append(("out", window))
        if account in received:
            window = best_window(received[account], STRUCT_MIN_SENDERS)
            if window is not None:
                found.append(("in", window))
        if not found:
            continue
        direction, window = max(found, key=lambda option: (window_strength(option[1]), len(option[1])))
        times, amounts = window["timestamp"], window["amount_kzt"]
        hours = (times.iloc[-1] - times.iloc[0]).total_seconds() / 3600
        results.append(make_result(account, "structuring", window_strength(window), {
            "direction": direction,
            "count": len(window),
            "window_hours": None if dates_only(window) else round(hours, 1),
            "amounts_kzt": [round(kzt) for kzt in amounts],
            "total_kzt": round(float(amounts.sum())),
            "threshold_kzt": STRUCT_THRESHOLD_KZT,
            "days": times.dt.date.nunique(),
            # Вниз до тысячи: иначе 999 999 показалось бы как 1000, то есть сам порог
            "min_thousand": int(amounts.min() // 1000),
            "max_thousand": int(amounts.max() // 1000),
            "total_million": round(float(amounts.sum()) / 1_000_000, 1),
        }, list(window["tx_id"]), direction))
    return sorted(results, key=lambda r: r["points"], reverse=True)
