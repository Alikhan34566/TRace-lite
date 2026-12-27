"""Дробление: крупную сумму делят на несколько переводов чуть ниже порога контроля."""
from collections import defaultdict

import numpy as np

from backend.config import (
    FAN_REGULAR_SHARE, FAN_REGULAR_TOLERANCE, STRUCT_ABOVE_SHARE, STRUCT_BAND_MIN_SHARE, STRUCT_FULL_COUNT,
    STRUCT_MIN_COUNT, STRUCT_MIN_SENDERS, STRUCT_PAYDAY_MIN_KZT, STRUCT_PAYROLL_MIN_GAP_DAYS, STRUCT_SAME_DAY_BONUS,
    STRUCT_STRENGTH_AT_MIN, STRUCT_THRESHOLD_KZT, STRUCT_WINDOW_DAYS,
)
from backend.rules.base import by_time, dates_only, make_result, millions, split_by


def payments(transfers):
    """Список (номер, получатель, дата, сумма). По датам, а не по часам: зарплата вечером и через неделю утром."""
    days = transfers["timestamp"].to_numpy().astype("datetime64[D]").astype(int)
    return list(zip(transfers["tx_id"], transfers["to_account"], days.tolist(), transfers["amount_kzt"].tolist()))


def is_payday(window, paid):
    """В те же дни платили и многим другим, а суммы разные: чуть ниже порога меньше половины переводов.

    Так видно зарплату, даже если она в файле одна. Мелкие покупки не считаем: ими легко прикрыть схему.
    """
    days = {day for _, _, day, _ in payments(window)}
    receivers = [receiver for own in paid.values() for _, receiver, day, kzt in own
                 if day in days and kzt >= STRUCT_PAYDAY_MIN_KZT]
    return 2 * len(window) < len(receivers) and len(set(receivers)) >= FAN_REGULAR_SHARE * len(receivers)


def is_payroll(window, paid):
    """Каждому по одному переводу, и это день зарплаты или похожую сумму платили ещё, но не чаще раза в неделю."""
    if not window["to_account"].is_unique:
        return False
    if is_payday(window, paid):
        return True
    regular = 0
    for tx_id, receiver, day, kzt in payments(window):
        gaps = [abs(day - other_day) for other_id, _, other_day, other in paid[receiver]
                if other_id != tx_id and abs(kzt - other) <= FAN_REGULAR_TOLERANCE * max(kzt, other)]
        regular += bool(gaps) and min(gaps) >= STRUCT_PAYROLL_MIN_GAP_DAYS
    return regular >= FAN_REGULAR_SHARE * len(window)


def find_episodes(transfers, min_senders, all_sent=None):
    """Окна дробления, которые не пересекаются, самые сильные первыми.

    Сначала больше переводов, затем всё в один день, затем большая сумма. Окна с зарплатой пропускаем.
    """
    if transfers["from_account"].nunique() < min_senders:
        return []  # иначе у пары счетов с тысячами переводов перебрали бы все окна зря
    times = transfers["timestamp"].to_numpy()
    starts = np.arange(len(times))
    ends = times.searchsorted(times + np.timedelta64(STRUCT_WINDOW_DAYS, "D"))
    counts = ends - starts
    total = np.concatenate([[0], np.cumsum(transfers["amount_kzt"].to_numpy())])
    sums = total[ends] - total[starts]
    dates = times.astype("datetime64[D]")
    one_day = dates[ends - 1] == dates
    fits = np.flatnonzero((counts >= STRUCT_MIN_COUNT) & (sums > STRUCT_THRESHOLD_KZT))
    taken, episodes = np.zeros(len(times), bool), []
    paid = defaultdict(list)
    for payment in payments(all_sent) if all_sent is not None and len(fits) else ():
        paid[payment[1]].append(payment)
    for n in sorted(fits, key=lambda n: (counts[n], one_day[n], sums[n]), reverse=True):
        if taken[n:ends[n]].any():
            continue
        window = transfers.iloc[n:ends[n]]
        if window["from_account"].nunique() < min_senders:
            continue
        taken[n:ends[n]] = True
        if all_sent is None or not is_payroll(window, paid):
            episodes.append(window)
    return episodes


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
    above = table["to_account"][amount >= STRUCT_THRESHOLD_KZT].value_counts()
    results = []
    for account in sorted(sent.keys() | received.keys()):
        found = []  # (направление, окна); out первым: при полном равенстве берём его
        if account in sent:
            found.append(("out", find_episodes(sent[account], 1, all_sent[account])))
        # Дробят, чтобы не дойти до порога. Кому часто платят и выше него, тот просто ведёт дела.
        if account in received and above.get(account, 0) < STRUCT_ABOVE_SHARE * len(received[account]):
            found.append(("in", find_episodes(received[account], STRUCT_MIN_SENDERS)))
        found = [option for option in found if option[1]]
        if not found:
            continue
        direction, episodes = max(found, key=lambda option: (window_strength(option[1][0]), len(option[1][0])))
        window = episodes[0]
        times, amounts = window["timestamp"], window["amount_kzt"]
        hours = (times.iloc[-1] - times.iloc[0]).total_seconds() / 3600
        # Вниз до тысячи: иначе 999 999 показалось бы как 1000, то есть сам порог
        low, high = int(amounts.min() // 1000), int(amounts.max() // 1000)
        results.append(make_result(account, "structuring", window_strength(window), {
            "direction": direction,
            "count": len(window),
            "window_hours": None if dates_only(window) else round(hours, 1),
            "amounts_kzt": [round(kzt) for kzt in amounts],
            "total_kzt": round(float(amounts.sum())),
            "threshold_kzt": STRUCT_THRESHOLD_KZT,
            "days": times.dt.date.nunique(),
            "range_thousand": str(low) if low == high else f"{low}–{high}",
            "total_million": millions(amounts.sum()),
            "episodes": len(episodes),
            "episodes_million": millions(sum(episode["amount_kzt"].sum() for episode in episodes)),
        }, list(window["tx_id"]), direction))
    return sorted(results, key=lambda r: r["points"], reverse=True)
