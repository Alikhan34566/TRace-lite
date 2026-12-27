"""Читает CSV с переводами: проверяет колонки, отсеивает битые строки, считает amount_kzt."""
import csv
import io
from collections import Counter

import numpy as np
import pandas as pd

from backend.config import LOCAL_UTC_OFFSET_HOURS, MAX_BROKEN_SHARE, RATES

REQUIRED = ["tx_id", "timestamp", "from_account", "to_account", "amount"]
REASONS = ("bad_row", "duplicate_tx", "empty_amount", "bad_amount", "negative_amount", "bad_date",
           "empty_tx_id", "empty_account", "self_transfer", "unknown_currency")


class LoadError(Exception):
    """Файл нельзя принять. Текст для пользователя лежит в frontend/i18n по ключу code."""

    def __init__(self, code, skipped_rows=None, **details):
        super().__init__(code)
        self.code = code
        self.skipped_rows = skipped_rows  # для выгрузки, в ответ API не попадает
        self.details = details


def read_rows(data):
    """Возвращает заголовок и строки вида (номер строки в файле, поля)."""
    try:
        text = data.decode("utf-8-sig")
        # Excel в русской версии Windows ставит между колонками точку с запятой
        first_line = text.lstrip().partition("\n")[0]
        delimiter = max(",;\t", key=first_line.count)
        # strict: незакрытая кавычка даёт ошибку, а не проглатывает остаток файла
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        rows = [(reader.line_num, row) for row in reader if any(field.strip() for field in row)]
    except (UnicodeDecodeError, csv.Error):
        raise LoadError("not_csv")
    if rows and rows[0][1][0].lower() == "sep=":  # служебная строка Excel с разделителем
        rows = rows[1:]
    if not rows:
        raise LoadError("empty_file")

    header = [name.strip().lower() for name in rows[0][1]]
    missing = [name for name in REQUIRED if name not in header]
    if missing:
        raise LoadError("missing_columns", missing=missing)
    duplicates = [name for name, n in Counter(header).items() if name and n > 1]
    if duplicates:
        raise LoadError("duplicate_columns", duplicates=duplicates)
    if len(rows) == 1:
        raise LoadError("empty_file")
    return header, rows[1:]


def parse_amounts(text):
    """Понимает 1500.50, 1500,50 и 1 500 000. Неоднозначное 1,500 числом не считаем."""
    text = text.str.replace(r"(?<=\d)\s(?=\d{3}(?!\d))", "", regex=True)
    text = text.str.replace(r"^([+-]?\d+),(\d{1,2})$", r"\1.\2", regex=True)
    return pd.to_numeric(text, errors="coerce").astype(float)  # целые переполнились бы при пересчёте


def parse_dates(text):
    """Понимает 2026-12-01 14:05 и 01.12.2026 14:05. Время со смещением переводит в местное."""
    text = text.str.replace(r"^(\d{2})\.(\d{2})\.(\d{4})(?!\d)", r"\3-\2-\1", regex=True)
    # Без маски pandas примет "now" и "2026" и подставит выдуманное время.
    # Годы 1900-2099: дальше pandas переполняется при сдвиге пояса.
    full_date = text.where(text.str.match(r"(?:19|20)\d{2}-\d{2}-\d{2}"))
    # Даты со смещением и без него разбираем отдельно: в общей колонке pandas переносит смещение на соседние строки.
    has_offset = text.str.contains(r"[T ].*(?:Z|[+-][\d:]+)$")
    with_offset, local = (
        pd.to_datetime(full_date.where(mask), format="ISO8601", errors="coerce", utc=True).dt.tz_localize(None)
        for mask in (has_offset, ~has_offset))
    return (with_offset + pd.Timedelta(hours=LOCAL_UTC_OFFSET_HOURS)).fillna(local)


def load_csv(data):
    """Байты файла -> (чистая таблица, отчёт, пропущенные строки). Бросает LoadError, если файл не подходит.

    Пропущенные строки: список [номер строки в файле, код причины, *поля].
    """
    header, rows = read_rows(data)
    body = [(line, row) for line, row in rows if len(row) == len(header)]
    skipped_rows = [[line, "bad_row", *row] for line, row in rows if len(row) != len(header)]

    table = pd.DataFrame([row for _, row in body], columns=header, dtype=str).apply(lambda column: column.str.strip())
    table = table.loc[:, [name != "" for name in header]]  # Excel дописывает пустые колонки в конец
    if "currency" not in table:
        table["currency"] = ""
    table["currency"] = table["currency"].str.upper().replace("", "KZT")
    amount, when = parse_amounts(table["amount"]), parse_dates(table["timestamp"])
    amount_kzt = (amount * table["currency"].map(RATES)).round(2)

    # Берётся первая подходящая причина, поэтому сумма причин равна числу пропущенных строк.
    reason = np.select([
        table["amount"] == "",
        ~np.isfinite(amount * max(RATES.values())),
        (amount <= 0) | (amount_kzt == 0),
        when.isna(),
        table["tx_id"] == "",
        (table["from_account"] == "") | (table["to_account"] == ""),
        table["from_account"] == table["to_account"],
        ~table["currency"].isin(list(RATES)),
    ], REASONS[2:], default="")
    # Повторы ищем только среди целых строк: битая строка не должна вытеснить исправленную с тем же номером.
    repeated = table["tx_id"].where(reason == "").duplicated() & (reason == "")
    reason = np.where(repeated, "duplicate_tx", reason)

    skipped_rows += [[line, str(why), *row] for (line, row), why in zip(body, reason) if why]
    skipped_rows.sort(key=lambda row: row[0])
    total, skipped = len(rows), len(skipped_rows)
    good = reason == ""
    report = {
        "total": total, "accepted": total - skipped, "skipped": skipped,
        "reasons": dict(Counter(row[1] for row in skipped_rows)),
        # Без времени нельзя узнать, как быстро ушли деньги: об этом надо предупредить аналитика
        "without_time": int((good & ~table["timestamp"].str.contains(":")).sum()),
    }
    skipped_rows.insert(0, ["line", "reason", *header])
    if skipped / total > MAX_BROKEN_SHARE:
        raise LoadError("too_many_broken", skipped_rows, **report)

    table["timestamp"], table["amount"], table["amount_kzt"] = when, amount, amount_kzt
    return table[good].reset_index(drop=True), report, skipped_rows
