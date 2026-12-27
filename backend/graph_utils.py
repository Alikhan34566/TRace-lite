"""Связи между счетами."""
from collections import Counter

import pandas as pd

from backend.config import HUB_MIN_COUNTERPARTIES, HUB_WINDOW_DAYS


def widest_window(transfers, column, window):
    """Переводы того окна, где больше всего разных счетов в column. Переводы уже идут по времени."""
    times, accounts = list(transfers["timestamp"]), list(transfers[column])
    inside, end, best, best_slice = Counter(), 0, 0, slice(0, 0)
    for start, account in enumerate(accounts):
        while end < len(times) and times[end] - times[start] < window:
            inside[accounts[end]] += 1
            end += 1
        if len(inside) > best:
            best, best_slice = len(inside), slice(start, end)
        inside[account] -= 1
        if not inside[account]:
            del inside[account]
    return transfers.iloc[best_slice]


def find_hubs(table):
    """Счета с большим числом разных контрагентов за месяц: вероятно, это магазины или банкоматы."""
    sides = [table[["timestamp", mine, other]].set_axis(["timestamp", "account", "other"], axis=1)
             for mine, other in (("from_account", "to_account"), ("to_account", "from_account"))]
    links = pd.concat(sides).sort_values("timestamp", kind="stable")
    total = links.groupby("account")["other"].nunique()
    links = links[links["account"].isin(total[total >= HUB_MIN_COUNTERPARTIES].index)]
    window = pd.Timedelta(days=HUB_WINDOW_DAYS)
    return [account for account, own in links.groupby("account")
            if widest_window(own, "other", window)["other"].nunique() >= HUB_MIN_COUNTERPARTIES]
