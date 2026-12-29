"""Вееры: счёт собирает деньги от многих, раздаёт многим или делает и то и другое."""
import numpy as np
import pandas as pd

from backend.config import (
    FAN_FULL_COUNTERPARTIES, FAN_MIN_COUNTERPARTIES, FAN_REGULAR_SHARE, FAN_REGULAR_TOLERANCE,
    FAN_SCATTER_MAX_DELAY_HOURS, FAN_SCATTER_MIN_RECEIVERS, FAN_SCATTER_MIN_SHARE, FAN_SINGLE_MAX_STRENGTH,
    FAN_STEADY_SHARE, FAN_STRENGTH_AT_MIN, FAN_WINDOW_DAYS, FAN_YOUNG_MIN_SENDERS,
)
from backend.graph_utils import find_hubs, widest_window
from backend.rules.base import by_time, data_period, dates_only, evidence, make_result, match_money, split_by, young_accounts

WINDOW = pd.Timedelta(days=FAN_WINDOW_DAYS)
SCATTER_DELAY = pd.Timedelta(hours=FAN_SCATTER_MAX_DELAY_HOURS)


def between(transfers, start, end):
    return transfers[(transfers["timestamp"] >= start) & (transfers["timestamp"] < end)]


def median_delay(incoming, outgoing):
    """Медиана часов от последнего прихода до каждого ухода. None, если до ухода ничего не приходило."""
    came, left = incoming["timestamp"].to_numpy(), outgoing["timestamp"].to_numpy()
    last = came.searchsorted(left, side="right") - 1
    delays = (left[last >= 0] - came[last[last >= 0]]) / np.timedelta64(1, "h")
    return float(np.median(delays)) if len(delays) else None


def paid_similar(week, other):
    """Получатели из week, которым похожую сумму платили и среди переводов other.

    Для каждой суммы ищем одну ближайшую, а не сравниваем все со всеми: иначе тысячи переводов
    одному получателю заняли бы минуты. На логарифмах «отличие до 30%» становится обычным расстоянием.
    """
    now, before = (side[["to_account"]].assign(size=np.log(side["amount_kzt"])).sort_values("size") for side in (week, other))
    pairs = pd.merge_asof(now, before.assign(found=True), on="size", by="to_account", direction="nearest",
                          tolerance=-np.log(1 - FAN_REGULAR_TOLERANCE) + 1e-9)
    return set(pairs["to_account"][pairs["found"].notna()])


def is_regular(week, outgoing):
    """Большинству получателей похожую сумму платили и в другие недели: так выглядят зарплаты."""
    regular = paid_similar(week, outgoing.drop(week.index))
    return len(regular) >= FAN_REGULAR_SHARE * week["to_account"].nunique()


def is_steady(week, incoming):
    """В остальное время отправителей тоже много: так живёт магазин, а не разовый сбор."""
    other = incoming.drop(week.index)["from_account"].nunique()
    return other >= FAN_STEADY_SHARE * week["from_account"].nunique()


def scatter_after(came, all_out):
    """Переводы, которыми раздали собранное, или None, если это не раздача.

    Деньги сопоставляются по FIFO, поэтому раздача до сбора и мелкие платежи не считаются.
    """
    start, end = came["timestamp"].iloc[0], came["timestamp"].iloc[-1] + SCATTER_DELAY
    later = between(all_out, start, end)
    matches = match_money(came, later, end - start)
    left = later.iloc[sorted({j for _, j, _ in matches})]
    gone = sum(used for _, _, used in matches)
    if (left["to_account"].nunique() < FAN_SCATTER_MIN_RECEIVERS
            or gone < FAN_SCATTER_MIN_SHARE * came["amount_kzt"].sum()
            or median_delay(came, left) >= FAN_SCATTER_MAX_DELAY_HOURS):
        return None
    return left


def fan_strength(count):
    progress = max(0, min((count - FAN_MIN_COUNTERPARTIES) / (FAN_FULL_COUNTERPARTIES - FAN_MIN_COUNTERPARTIES), 1))
    return FAN_STRENGTH_AT_MIN + progress * (1 - FAN_STRENGTH_AT_MIN)


def find_fan(table):
    """Счета с веером или сбором-раздачей, самые сильные первыми."""
    table = by_time(table)
    if table.empty:
        return []
    # За две недели и меньше постоянство не проверить, поэтому там хабы считаем магазинами.
    data_start, data_end = data_period(table)
    short_file = data_end - data_start < 2 * WINDOW
    honest_hubs = set(find_hubs(table)) if short_file else set()
    young, accounts = young_accounts(table), set()
    for mine, other in (("to_account", "from_account"), ("from_account", "to_account")):
        partners = table.groupby(mine)[other].nunique()
        accounts |= set(partners[partners >= FAN_MIN_COUNTERPARTIES].index)
        if mine == "to_account":
            accounts |= set(partners[partners >= FAN_YOUNG_MIN_SENDERS].index) & young.keys()
    incoming, outgoing = (split_by(table, side, accounts) for side in ("to_account", "from_account"))
    nothing = table.iloc[:0]

    results = []
    for account in sorted(accounts):
        all_in, all_out = incoming.get(account, nothing), outgoing.get(account, nothing)
        found = []  # (сила, тип, входящие, исходящие, доказательства)

        came = widest_window(all_in, "from_account", WINDOW)
        senders = came["from_account"].nunique()
        if senders >= (FAN_YOUNG_MIN_SENDERS if account in young else FAN_MIN_COUNTERPARTIES):
            left = scatter_after(came, all_out)
            if left is not None:
                found.append((fan_strength(senders), "gather_scatter", came, left, (came, left)))
            elif account not in honest_hubs and not is_steady(came, all_in):
                start = came["timestamp"].iloc[0]
                found.append((fan_strength(senders) * FAN_SINGLE_MAX_STRENGTH, "fan_in",
                              came, between(all_out, start, start + WINDOW), (came,)))

        left = widest_window(all_out, "to_account", WINDOW)
        receivers = left["to_account"].nunique()
        if receivers >= FAN_MIN_COUNTERPARTIES and not is_regular(left, all_out):
            start = left["timestamp"].iloc[0]
            found.append((fan_strength(receivers) * FAN_SINGLE_MAX_STRENGTH, "fan_out",
                          between(all_in, start, start + WINDOW), left, (left,)))
        if not found:
            continue

        strength, kind, came, left, proof = max(found, key=lambda option: option[0])
        delay = median_delay(all_in, left)
        no_time = dates_only(came, left)
        results.append(make_result(account, "fan", strength, {
            "type": kind,
            "window_days": FAN_WINDOW_DAYS,
            "senders": came["from_account"].nunique(),
            "receivers": left["to_account"].nunique(),
            "median_delay_hours": None if delay is None or no_time else round(delay, 3),
            "amount_in_kzt": round(float(came["amount_kzt"].sum())),
            "amount_out_kzt": round(float(left["amount_kzt"].sum())),
        }, evidence(*proof), "gather_scatter_no_time" if kind == "gather_scatter" and no_time else kind))
    return sorted(results, key=lambda r: r["points"], reverse=True)
