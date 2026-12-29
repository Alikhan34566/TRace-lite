"""Читает CSV с переводами и с разметкой: проверяет колонки, отсеивает битые строки, считает amount_kzt."""
import csv
import io
import re
from collections import Counter
from itertools import islice

import numpy as np
import pandas as pd

from backend.config import (
    AGE_COLUMN, LOCAL_UTC_OFFSET_HOURS, MAX_ACCOUNT_CHARS, MAX_AMOUNT_KZT, MAX_BROKEN_SHARE, MAX_COLUMNS, MAX_LINE_CHARS, MAX_ROWS,
    MAX_TX_ID_CHARS, PRODUCTION, RATES,
)

REQUIRED = ["tx_id", "timestamp", "from_account", "to_account", "amount"]
# Другие названия тех же колонок: так они называются в файле организаторов
ALIASES = {"transaction_id": "tx_id", "sender_account": "from_account", "receiver_account": "to_account"}
LABEL_COLUMNS = ["main_account", "is_suspicious", "scheme"]
REASONS = ("bad_row", "duplicate_tx", "empty_amount", "bad_amount", "negative_amount", "huge_amount", "bad_date",
           "empty_tx_id", "empty_account", "long_field", "bad_account", "self_transfer", "unknown_currency")


class LoadError(Exception):
    """Файл нельзя принять. Текст для пользователя лежит в frontend/i18n по ключу code."""

    def __init__(self, code, skipped_rows=None, **details):
        super().__init__(code)
        self.code = code
        self.skipped_rows = skipped_rows  # для выгрузки, в ответ API не попадает
        self.details = details


def short_lines(text):
    """Строки файла по одной. Слишком длинную не отдаём: в ней могут быть миллионы полей."""
    for n, line in enumerate(io.StringIO(text, newline=""), 1):
        if len(line.rstrip("\r\n")) > MAX_LINE_CHARS:
            raise LoadError("line_too_long", line=n, max_chars=MAX_LINE_CHARS)
        yield line


def read_rows(data, required=REQUIRED):
    """Возвращает заголовок и строки вида (номер строки в файле, поля)."""
    try:
        text = data.decode("utf-8-sig")
        # Excel в русской версии Windows ставит между колонками точку с запятой
        first_line = text.lstrip().partition("\n")[0]
        delimiter = max(",;\t", key=first_line.count)
        # strict: незакрытая кавычка даёт ошибку, а не проглатывает остаток файла
        reader = csv.reader(short_lines(text), delimiter=delimiter, strict=True)
        filled = ((reader.line_num, row) for row in reader if any(field.strip() for field in row))
        rows = list(islice(filled, MAX_ROWS + 3))  # sep=, заголовок и одна лишняя: дальше читать незачем
    except (UnicodeDecodeError, csv.Error):
        raise LoadError("not_csv")
    if rows and rows[0][1][0].lower() == "sep=":  # служебная строка Excel с разделителем
        rows = rows[1:]
    if not rows:
        raise LoadError("empty_file")
    if len(rows) - 1 > MAX_ROWS:
        raise LoadError("too_many_rows_demo" if PRODUCTION else "too_many_rows", max_rows=MAX_ROWS)
    if len(rows[0][1]) > MAX_COLUMNS:
        raise LoadError("too_many_columns", max_columns=MAX_COLUMNS)

    header = [name.strip().lower() for name in rows[0][1]]
    # Если есть и наше название, и другое, берём наше, а вторую колонку не трогаем
    header = [ALIASES[name] if name in ALIASES and ALIASES[name] not in header else name for name in header]
    missing = [name for name in required if name not in header]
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
    # clip: огромные суммы отклоним ниже, но при округлении они переполнились бы
    amount_kzt = (amount * table["currency"].map(RATES)).clip(-1, 2 * MAX_AMOUNT_KZT).round(2)

    # Берётся первая подходящая причина, поэтому сумма причин равна числу пропущенных строк.
    reason = np.select([
        table["amount"] == "",
        ~np.isfinite(amount * max(RATES.values())),
        (amount <= 0) | (amount_kzt == 0),
        amount_kzt > MAX_AMOUNT_KZT,
        when.isna(),
        table["tx_id"] == "",
        (table["from_account"] == "") | (table["to_account"] == ""),
        (table["tx_id"].str.len() > MAX_TX_ID_CHARS) | (table["from_account"].str.len() > MAX_ACCOUNT_CHARS)
        | (table["to_account"].str.len() > MAX_ACCOUNT_CHARS),
        # Номер попадёт на страницу и в запрос к LLM, поэтому ни разметки, ни фраз в нём быть не должно
        ~(table["from_account"].str.fullmatch(r"[\w-]+") & table["to_account"].str.fullmatch(r"[\w-]+")),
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
    if AGE_COLUMN in table:  # необязательная подсказка: непонятное значение не повод пропускать перевод
        age = pd.to_numeric(table[AGE_COLUMN], errors="coerce")
        table[AGE_COLUMN] = age.where(age >= 0)
    return table[good].reset_index(drop=True), report, skipped_rows


def load_labels(data):
    """Байты разметки -> (счёт -> схема, а у обычного None; отчёт). Подозрителен main_account строки с is_suspicious=1.

    Отправителей и получателей денег разметка подозрительными не называет: это могут быть жертвы.
    """
    header, rows = read_rows(data, LABEL_COLUMNS)
    columns = [header.index(name) for name in LABEL_COLUMNS]
    labels, reasons = {}, Counter()
    for _, row in rows:
        if len(row) != len(header):
            reasons["bad_row"] += 1
            continue
        account, suspicious, scheme = (row[n].strip() for n in columns)
        if not account:
            reasons["empty_account"] += 1
        elif len(account) > MAX_ACCOUNT_CHARS:
            reasons["long_field"] += 1
        elif not re.fullmatch(r"[\w-]+", account):
            reasons["bad_account"] += 1
        elif suspicious not in ("0", "1"):
            reasons["bad_label"] += 1
        elif suspicious == "1":
            labels[account] = scheme
        else:
            labels.setdefault(account, None)
    total, skipped = len(rows), reasons.total()
    report = {"total": total, "accepted": total - skipped, "skipped": skipped, "reasons": dict(reasons)}
    if skipped / total > MAX_BROKEN_SHARE:
        raise LoadError("too_many_broken", **report)
    return labels, report
