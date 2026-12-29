"""Возможные связи счетов и криптокошельков по сумме и времени. Это подсказка, а не доказательство."""
from collections import Counter

import numpy as np
import pandas as pd

from backend.config import (
    CRYPTO_MAX_CANDIDATES, CRYPTO_MAX_ROWS, CRYPTO_MIN_MATCHES, CRYPTO_TOLERANCE_PERCENT, CRYPTO_WINDOW_MINUTES,
    MAX_AMOUNT_KZT, MAX_BROKEN_SHARE, MAX_TX_ID_CHARS, USDT_KZT_RATE,
)
from backend.loader import LoadError, parse_amounts, parse_dates, read_rows

CRYPTO_COLUMNS = ["tx_id", "timestamp", "from_wallet", "to_wallet", "amount", "currency"]
REASONS = ("empty_amount", "bad_amount", "negative_amount", "huge_amount", "bad_date", "empty_tx_id", "empty_wallet",
           "long_wallet", "self_transfer", "not_usdt")


def load_crypto(data):
    """Байты файла -> (таблица, отчёт). Кошелёк остаётся любым текстом: на странице выводить через textContent."""
    header, rows = read_rows(data, CRYPTO_COLUMNS)
    if len(rows) > CRYPTO_MAX_ROWS:
        raise LoadError("too_many_rows", max_rows=CRYPTO_MAX_ROWS)
    table = pd.DataFrame([row for _, row in rows if len(row) == len(header)], columns=header, dtype=str)
    table = table[CRYPTO_COLUMNS].apply(lambda column: column.str.strip())
    amount, when = parse_amounts(table["amount"]), parse_dates(table["timestamp"])

    # Берётся первая подходящая причина, поэтому сумма причин равна числу пропущенных строк
    reason = np.select([
        table["amount"] == "",
        ~np.isfinite(amount),
        amount <= 0,
        amount > MAX_AMOUNT_KZT / USDT_KZT_RATE,
        when.isna(),
        table["tx_id"] == "",
        (table["from_wallet"] == "") | (table["to_wallet"] == ""),
        (table[["tx_id", "from_wallet", "to_wallet"]].apply(lambda column: column.str.len()) > MAX_TX_ID_CHARS).any(axis=1),
        table["from_wallet"] == table["to_wallet"],
        table["currency"] != "USDT",
    ], REASONS, default="")
    # Повторы ищем только среди целых строк: битая строка не должна вытеснить исправленную с тем же номером
    repeated = table["tx_id"].where(reason == "").duplicated() & (reason == "")
    reason = np.where(repeated, "duplicate_tx", reason)

    good = reason == ""
    reasons = Counter(reason[~good].tolist())
    if short := len(rows) - len(table):
        reasons["bad_row"] = short
    skipped = reasons.total()
    report = {"total": len(rows), "accepted": len(rows) - skipped, "skipped": skipped, "reasons": dict(reasons)}
    if skipped / len(rows) > MAX_BROKEN_SHARE:
        raise LoadError("too_many_broken", **report)
    table["timestamp"], table["amount"] = when, amount
    return table.loc[good, ["tx_id", "timestamp", "to_wallet", "amount"]].reset_index(drop=True), report


def nanoseconds(times):
    return times.dt.as_unit("ns").astype("int64").to_numpy()


def find_links(table, coins, accounts):
    """Пары «счёт и кошелёк»: вскоре после исходящих переводов счёта на кошелёк приходили похожие суммы."""
    bank = table[table["from_account"].isin(accounts)].reset_index(drop=True)
    coins = coins.sort_values(["timestamp", "tx_id"]).reset_index(drop=True)
    bank_ns, coin_ns = nanoseconds(bank["timestamp"]), nanoseconds(coins["timestamp"])
    bank_kzt, coin_kzt = bank["amount_kzt"].to_numpy(), coins["amount"].to_numpy() * USDT_KZT_RATE

    first = np.searchsorted(coin_ns, bank_ns, side="left")
    last = np.searchsorted(coin_ns, bank_ns + round(CRYPTO_WINDOW_MINUTES * 60e9), side="right")
    bank_index, coin_index, diffs, total = [], [], [], 0
    for i in np.flatnonzero(first < last):
        # Округление убирает погрешность float: ровно 2 % не превращаются в 2.0000000000000018
        diff = np.round((coin_kzt[first[i]:last[i]] - bank_kzt[i]) / bank_kzt[i] * 100, 9)
        near = np.flatnonzero(np.abs(diff) <= CRYPTO_TOLERANCE_PERCENT)
        total += len(near)
        if total > CRYPTO_MAX_CANDIDATES:
            raise LoadError("too_many_candidates")
        bank_index.append(np.full(len(near), i))
        coin_index.append(near + first[i])
        diffs.append(diff[near])
    if not total:
        return []

    pairs = pd.DataFrame({"b": np.concatenate(bank_index), "c": np.concatenate(coin_index), "diff": np.concatenate(diffs)})
    pairs["account"] = bank["from_account"].to_numpy()[pairs["b"]]
    pairs["wallet"] = coins["to_wallet"].to_numpy()[pairs["c"]]
    groups = pairs.groupby(["account", "wallet"])
    pairs = pairs[(groups["b"].transform("nunique") >= CRYPTO_MIN_MATCHES) & (groups["c"].transform("nunique") >= CRYPTO_MIN_MATCHES)]
    pairs = pairs.assign(
        delay=coin_ns[pairs["c"]] - bank_ns[pairs["b"]], size=pairs["diff"].abs(),
        bank_tx_id=bank["tx_id"].to_numpy()[pairs["b"]], crypto_tx_id=coins["tx_id"].to_numpy()[pairs["c"]],
    ).sort_values(["delay", "size", "bank_tx_id", "crypto_tx_id"])

    # Каждый перевод считаем один раз: его получает ближайшая по времени пара
    used_bank, used_coins, found = set(), set(), {}
    for pair in pairs.itertuples(index=False):
        if pair.b in used_bank or pair.c in used_coins:
            continue
        used_bank.add(pair.b)
        used_coins.add(pair.c)
        found.setdefault((pair.account, pair.wallet), []).append(pair)

    links = []
    for (account, wallet), chosen in found.items():
        if len(chosen) < CRYPTO_MIN_MATCHES:
            continue
        chosen.sort(key=lambda p: (bank_ns[p.b], coin_ns[p.c], p.bank_tx_id))
        links.append({
            "account": account, "wallet": wallet, "match_count": len(chosen),
            "total_kzt": round(float(sum(bank_kzt[p.b] for p in chosen)), 2),
            "matches": [{
                "bank_tx_id": p.bank_tx_id, "crypto_tx_id": p.crypto_tx_id,
                "bank_time": str(bank["timestamp"][p.b]), "crypto_time": str(coins["timestamp"][p.c]),
                "bank_kzt": float(bank_kzt[p.b]), "crypto_usdt": float(coins["amount"][p.c]),
                "crypto_kzt": round(float(coin_kzt[p.c]), 2), "diff_percent": float(p.diff), "delay_minutes": p.delay / 60e9,
            } for p in chosen]})
    return sorted(links, key=lambda link: (-link["match_count"], -link["total_kzt"], link["account"], link["wallet"]))
