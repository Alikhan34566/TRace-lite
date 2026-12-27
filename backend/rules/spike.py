"""Рост оборота: за неделю через счёт прошло в разы больше обычного."""
import pandas as pd

from backend.config import (
    SPIKE_FULL_RATIO, SPIKE_MIN_PAST_WEEKS, SPIKE_MIN_RATIO, SPIKE_MIN_TURNOVER_KZT, SPIKE_STRENGTH_AT_MIN,
    SPIKE_WEEK_DAYS,
)
from backend.rules.base import data_period, day_text, decimal_text, make_result, millions, operations, split_by


def find_spike(table):
    """Счета с резким ростом оборота, самые сильные первыми."""
    if table.empty:
        return []
    ops = operations(table)
    start = data_period(table)[0].normalize()
    ops["week"] = (ops["timestamp"] - start).dt.days // SPIKE_WEEK_DAYS
    # Пустых недель здесь нет, поэтому пауза не занижает обычный оборот.
    weeks = ops.groupby(["account", "week"], as_index=False)["amount_kzt"].sum()
    by_account = weeks.groupby("account")["amount_kzt"]
    past = by_account.cumcount()
    weeks["baseline"] = (by_account.cumsum() - weeks["amount_kzt"]) / past.where(past >= SPIKE_MIN_PAST_WEEKS)
    # round: иначе ровно 5 раз может превратиться в 4.9999999
    weeks["ratio"] = (weeks["amount_kzt"] / weeks["baseline"]).round(9)
    weeks = weeks[(weeks["ratio"] >= SPIKE_MIN_RATIO) & (weeks["amount_kzt"] >= SPIKE_MIN_TURNOVER_KZT)]
    weeks = weeks.sort_values("ratio", ascending=False, kind="stable").drop_duplicates("account")
    operations_of = split_by(ops, "account", weeks["account"])

    results = []
    for row in weeks.itertuples():
        own = operations_of[row.account]
        week_start = start + pd.Timedelta(days=row.week * SPIKE_WEEK_DAYS)
        progress = min((row.ratio - SPIKE_MIN_RATIO) / (SPIKE_FULL_RATIO - SPIKE_MIN_RATIO), 1)
        results.append(make_result(row.account, "spike", SPIKE_STRENGTH_AT_MIN + progress * (1 - SPIKE_STRENGTH_AT_MIN), {
            "week": str(week_start.date()),
            "week_text": day_text(week_start),
            "turnover_kzt": round(row.amount_kzt),
            "baseline_kzt": round(row.baseline),
            "ratio": round(row.ratio, 1),
            "ratio_text": decimal_text(row.ratio),
            "turnover_million": millions(row.amount_kzt),
            "baseline_text": f"{row.baseline:,.0f}".replace(",", " "),
        }, list(own["tx_id"][own["week"] == row.week])))
    return sorted(results, key=lambda r: r["points"], reverse=True)
