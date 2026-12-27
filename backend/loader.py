"""Читает CSV с переводами: проверяет колонки, отсеивает битые строки, считает amount_kzt."""
import csv
import io
from collections import Counter

import numpy as np
import pandas as pd

from backend.config import MAX_BROKEN_SHARE, RATES

REQUIRED = ["tx_id", "timestamp", "from_account", "to_account", "amount"]
REASONS = ("bad_row", "empty_amount", "bad_amount", "negative_amount", "bad_date",
           "empty_account", "self_transfer", "unknown_currency")


class LoadError(Exception):
    """Файл нельзя принять. Текст для пользователя лежит в frontend/i18n по ключу code."""

    def __init__(self, code, **details):
        super().__init__(code)
        self.code = code
        self.details = details


def read_rows(data):
    """Возвращает заголовок, строки правильной длины и число строк неправильной длины."""
    try:
        text = data.decode("utf-8-sig")
        # strict: незакрытая кавычка даёт ошибку, а не проглатывает остаток файла
        rows = [row for row in csv.reader(io.StringIO(text, newline=""), strict=True) if row]
    except (UnicodeDecodeError, csv.Error):
        raise LoadError("not_csv")
    if not rows:
        raise LoadError("empty_file")

    header = [name.strip() for name in rows[0]]
    missing = [name for name in REQUIRED if name not in header]
    if missing:
        raise LoadError("missing_columns", missing=missing)
    duplicates = [name for name, n in Counter(header).items() if name and n > 1]
    if duplicates:
        raise LoadError("duplicate_columns", duplicates=duplicates)
    if len(rows) == 1:
        raise LoadError("empty_file")

    body = [row for row in rows[1:] if len(row) == len(header)]
    return header, body, len(rows) - 1 - len(body)


def load_csv(data):
    """Байты файла -> (чистая таблица, отчёт). Бросает LoadError, если файл не подходит."""
    header, body, bad_rows = read_rows(data)
    table = pd.DataFrame(body, columns=header, dtype=str).apply(lambda column: column.str.strip())
    table = table.loc[:, [name != "" for name in header]]  # Excel дописывает пустые колонки в конец
    if "currency" not in table:
        table["currency"] = ""
    table["currency"] = table["currency"].str.upper().replace("", "KZT")

    amount = pd.to_numeric(table["amount"], errors="coerce").astype(float)  # целые переполнились бы при пересчёте
    # utc=True: даты со смещением и без него становятся сравнимыми
    # Без маски pandas примет "now" и "2026" и подставит выдуманное время.
    full_date = table["timestamp"].where(table["timestamp"].str.match(r"\d{4}-\d{2}-\d{2}"))
    # Даты со смещением и без него разбираем отдельно: в общей колонке pandas переносит смещение на соседние строки.
    has_offset = table["timestamp"].str.contains(r"[T ].*(?:Z|[+-][\d:]+)$")
    with_offset, without_offset = (
        pd.to_datetime(full_date.where(mask), format="ISO8601", errors="coerce", utc=True)
        for mask in (has_offset, ~has_offset))
    when = with_offset.fillna(without_offset).dt.tz_localize(None)

    # Берётся первая подходящая причина, поэтому сумма причин равна числу пропущенных строк.
    reason = np.select([
        table["amount"] == "",
        ~np.isfinite(amount * max(RATES.values())),
        amount <= 0,
        when.isna(),
        (table["from_account"] == "") | (table["to_account"] == ""),
        table["from_account"] == table["to_account"],
        ~table["currency"].isin(list(RATES)),
    ], REASONS[1:], default="")

    counts = Counter({"bad_row": bad_rows}) + Counter(reason[reason != ""].tolist())
    total, skipped = len(table) + bad_rows, sum(counts.values())
    report = {"total": total, "accepted": total - skipped, "skipped": skipped, "reasons": dict(counts)}
    if skipped / total > MAX_BROKEN_SHARE:
        raise LoadError("too_many_broken", **report)

    table["timestamp"], table["amount"] = when, amount
    table["amount_kzt"] = (amount * table["currency"].map(RATES)).round(2)
    return table[reason == ""].reset_index(drop=True), report
