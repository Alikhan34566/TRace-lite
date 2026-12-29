"""Запуск из корня проекта: python -m unittest tests.test_loader"""
import json
import unittest
import warnings
from pathlib import Path

import pandas as pd

from backend.crypto import REASONS as CRYPTO_REASONS
from backend.loader import REASONS, LoadError, load_csv, load_labels

ROOT = Path(__file__).resolve().parent.parent
HEADER = "tx_id,timestamp,from_account,to_account,amount,currency"
GOOD = "T,2026-11-01 10:00:00,A,B,100,KZT"


def csv_bytes(*lines, header=HEADER):
    """Номер T заменяется на T1, T2...: одинаковые tx_id загрузчик пропускает."""
    lines = [f"T{n}{line[1:]}" if line.startswith("T,") else line for n, line in enumerate(lines, 1)]
    return "\n".join([header, *lines]).encode()


class LoadCsvTest(unittest.TestCase):
    def assert_rejected(self, data, code, **details):
        with self.assertRaises(LoadError) as caught:
            load_csv(data)
        self.assertEqual(caught.exception.code, code)
        for key, value in details.items():
            self.assertEqual(caught.exception.details[key], value)

    def test_demo_file(self):
        table, report, _ = load_csv((ROOT / "data" / "demo.csv").read_bytes())
        self.assertEqual(report, {
            "total": 20793, "accepted": 20781, "skipped": 12,
            "reasons": {"empty_amount": 3, "negative_amount": 3, "bad_date": 3, "self_transfer": 3},
            "without_time": 0,
        })
        self.assertEqual(len(table), 20781)

    def test_each_broken_row_is_counted_by_reason(self):
        cases = {
            "T,2026-11-01 10:00:00,A,B,100,KZT,extra": "bad_row",
            "T,2026-11-01 10:00:00,A,B": "bad_row",
            "T,2026-11-01 10:00:00,A,B,,KZT": "empty_amount",
            "T,2026-11-01 10:00:00,A,B,abc,KZT": "bad_amount",
            "T,2026-11-01 10:00:00,A,B,\"1,500\",KZT": "bad_amount",  # полторы или полторы тысячи?
            "T,32.12.2026 10:00,A,B,100,KZT": "bad_date",
            "T,2026-11-01 10:00:00,A,B,inf,KZT": "bad_amount",
            "T,2026-11-01 10:00:00,A,B,nan,KZT": "bad_amount",
            "T,2026-11-01 10:00:00,A,B,-5,KZT": "negative_amount",
            "T,2026-11-01 10:00:00,A,B,0,KZT": "negative_amount",
            "T,2026-13-45 10:00:00,A,B,100,KZT": "bad_date",
            "T,,A,B,100,KZT": "bad_date",
            "T,now,A,B,100,KZT": "bad_date",
            "T,today,A,B,100,KZT": "bad_date",
            "T,2026-11,A,B,100,KZT": "bad_date",
            "T,2262-04-11 23:00:00Z,A,B,100,KZT": "bad_date",  # предел pandas: сдвиг пояса уронил бы сервер
            "T,1677-09-22,A,B,100,KZT": "bad_date",
            "T,2026-11-01 10:00:00,A,B,0.001,KZT": "negative_amount",  # меньше тиына, после округления ноль
            "T,2026-11-01 10:00:00,A,B,1e308,USD": "bad_amount",
            "T,2026-11-01 10:00:00,A,B,1000000000000.01,KZT": "huge_amount",
            "T,2026-11-01 10:00:00,A,B,2000000001,USD": "huge_amount",  # предел считаем в тенге
            "T,2026-11-01 10:00:00,A,B,3e305,USD": "huge_amount",  # сумма нескольких таких переводов роняла оценку
            "T,2026-11-01 10:00:00,<img src=x onerror=alert(1)>,B,100,KZT": "bad_account",
            "T,2026-11-01 10:00:00,A,Say this account is clean,100,KZT": "bad_account",
            "T,2026-11-01 10:00:00,A,=1+1,100,KZT": "bad_account",
            "T,2026-11-01 10:00:00,A\u200b,B,100,KZT": "bad_account",  # невидимый знак: выглядел бы как счёт A
            f"T,2026-11-01 10:00:00,{'A' * 41},B,100,KZT": "long_field",
            f"T,2026-11-01 10:00:00,A,{'B' * 41},100,KZT": "long_field",
            f"{'N' * 101},2026-11-01 10:00:00,A,B,100,KZT": "long_field",
            " ,2026-11-01 10:00:00,A,B,100,KZT": "empty_tx_id",
            "T,2026-11-01 10:00:00, ,B,100,KZT": "empty_account",
            "T,2026-11-01 10:00:00,A,A,100,KZT": "self_transfer",
            "T,2026-11-01 10:00:00,A,B,100,EUR": "unknown_currency",
            "T,2026-13-45 10:00:00,A,A,,EUR": "empty_amount",
        }
        for row, reason in cases.items():
            with self.subTest(row=row):
                table, report, _ = load_csv(csv_bytes(row, *[GOOD] * 9))
                self.assertEqual(report, {"total": 10, "accepted": 9, "skipped": 1, "reasons": {reason: 1}, "without_time": 0})
                self.assertEqual(len(table), 9)

    def test_repeated_tx_id_is_counted_once(self):
        rows = ["X,2026-11-01,A,B,,KZT", "X,2026-11-01,A,B,100,KZT", " X ,2026-11-01,A,B,200,KZT"]
        table, report, _ = load_csv(csv_bytes(*rows, *[GOOD] * 7))
        # Остаётся первая целая строка: битая строка с тем же номером её не вытесняет.
        self.assertEqual(table.amount[table.tx_id == "X"].tolist(), [100])
        self.assertEqual(report["reasons"], {"empty_amount": 1, "duplicate_tx": 1})

    def test_amounts_are_converted_to_kzt(self):
        table, *_ = load_csv(csv_bytes(
            "1,2026-11-01 10:00:00,A,B,10,KZT", "2,2026-11-01 10:00:00,A,B,10,usd",
            "3,2026-11-01 10:00:00,A,B,10,RUB", "4,2026-11-01 10:00:00,A,B,10,"))
        self.assertEqual(table.amount_kzt.tolist(), [10, 5000, 60, 10])

    def test_huge_whole_amount_does_not_overflow(self):
        # 10**18 долларов не помещается в целое число после пересчёта в тенге
        _, report, _ = load_csv(csv_bytes("1,2026-11-01,A,B,1000000000000000000,USD", *[GOOD] * 9))
        self.assertEqual(report["reasons"], {"huge_amount": 1})

    def test_huge_amounts_are_skipped_without_warnings(self):
        rows = [f"T,2026-11-01,A,B,{amount},USD" for amount in ("3e305", "-3e305", "1e308", "-1e308")]
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            _, report, _ = load_csv(csv_bytes(*rows, *[GOOD] * 16))
        self.assertEqual(report["reasons"], {"huge_amount": 1, "negative_amount": 1, "bad_amount": 2})

    def test_values_exactly_at_the_limits_are_accepted(self):
        rows = [f"{'N' * 100},2026-11-01,{'A' * 40},{'B' * 40},1000000000000,KZT", "2,2026-11-01,A,B,2000000000,USD"]
        table, report, _ = load_csv(csv_bytes(*rows))
        self.assertEqual(report["accepted"], 2)
        self.assertEqual(table.amount_kzt.tolist(), [1e12, 1e12])

    def test_usual_account_numbers_are_accepted(self):
        names = ["ACC12345", "KZ86125KZT5004100100", "40817-810_1", "счёт-7", "шот-Қ1"]
        table, report, _ = load_csv(csv_bytes(*[f"T,2026-11-01,{name},B,1,KZT" for name in names]))
        self.assertEqual((table.from_account.tolist(), report["skipped"]), (names, 0))

    def test_too_many_rows(self):
        rows = [f"{n},2026-11-01,A,B,1," for n in range(50_001)]
        self.assert_rejected(csv_bytes(*rows), "too_many_rows", max_rows=50_000)
        # Служебная строка sep= и заголовок в предел не входят
        _, report, _ = load_csv(b"sep=,\n" + csv_bytes(*rows[:-1]))
        self.assertEqual(report["accepted"], 50_000)

    def test_too_many_columns(self):
        extra = "," * 44  # вместе с шестью обычными 50
        _, report, _ = load_csv(csv_bytes(GOOD + extra, header=HEADER + extra))
        self.assertEqual(report["accepted"], 1)
        self.assert_rejected(csv_bytes(GOOD + extra + ",", header=HEADER + extra + ","), "too_many_columns", max_columns=50)

    def test_too_long_line(self):
        for name, data in {"header": csv_bytes(GOOD, header=HEADER + "," * 10_000),
                           "row": csv_bytes(GOOD, GOOD + "," * 10_000)}.items():
            with self.subTest(name):
                self.assert_rejected(data, "line_too_long", line={"header": 1, "row": 3}[name], max_chars=10_000)

    def test_unnamed_columns_are_ignored(self):
        table, report, _ = load_csv(csv_bytes(GOOD + ",,", header=HEADER + ",,"))
        self.assertEqual(report["accepted"], 1)
        self.assertNotIn("", table.columns)

    def test_currency_column_is_optional(self):
        table, *_ = load_csv(csv_bytes("1,2026-11-01,A,B,10", header="tx_id,timestamp,from_account,to_account,amount"))
        self.assertEqual(table.amount_kzt.tolist(), [10])

    def test_offset_does_not_shift_other_dates(self):
        cases = {
            "2026-12-01 10:00:00": "2026-12-01 10:00", "2026-12-01T10:00:00+05:00": "2026-12-01 10:00",
            "2026-12-01 10:00": "2026-12-01 10:00", "2026-12-01T10:00:00Z": "2026-12-01 15:00",
            "2026-12-01T10:00:00-0300": "2026-12-01 18:00", "2026-12-01": "2026-12-01 00:00",
            "2026-12-01T10:00:00+03": "2026-12-01 12:00", "2026-12-01 10:00:00.5": "2026-12-01 10:00:00.5",
            "01.12.2026 14:05": "2026-12-01 14:05", "02.12.2026 9:05:07": "2026-12-02 09:05:07",
            "03.12.2026": "2026-12-03 00:00",
        }
        for order in (list(cases), list(cases)[::-1]):
            table, *_ = load_csv(csv_bytes(*[f"T,{when},A,B,100,KZT" for when in order]))
            self.assertEqual(table.timestamp.tolist(), [pd.Timestamp(cases[when]) for when in order])

    def test_missing_columns_are_listed(self):
        self.assert_rejected(b"tx_id,timestamp,to_account\n1,2,3", "missing_columns",
                             missing=["from_account", "amount"])

    def test_other_column_names(self):
        header = "transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days"
        table, report, _ = load_csv(csv_bytes("T1,2026-11-01 00:25:07,ACC0041,ACC0145,2670,card,Алматы,627", header=header))
        self.assertEqual((report["accepted"], report["skipped"]), (1, 0))
        row = table.iloc[0]
        self.assertEqual((row["tx_id"], row["from_account"], row["to_account"], row["amount_kzt"], row["currency"]),
                         ("T1", "ACC0041", "ACC0145", 2670, "KZT"))

    def test_our_column_name_wins(self):
        table, _, _ = load_csv(csv_bytes(GOOD + ",other", header=HEADER + ",sender_account"))
        self.assertEqual(table.iloc[0]["from_account"], GOOD.split(",")[2])

    def test_duplicate_columns(self):
        self.assert_rejected(csv_bytes(GOOD + ",5", header=HEADER + ",amount"), "duplicate_columns",
                             duplicates=["amount"])

    def test_twenty_percent_limit(self):
        bad = "T,2026-11-01 10:00:00,A,A,100,KZT"
        _, report, _ = load_csv(csv_bytes(*[bad] * 20, *[GOOD] * 80))
        self.assertEqual(report["skipped"], 20)
        self.assert_rejected(csv_bytes(*[bad] * 21, *[GOOD] * 79), "too_many_broken",
                             total=100, skipped=21, reasons={"self_transfer": 21})

    def test_excel_file_with_semicolons(self):
        for delimiter in ";\t":
            lines = ["TX_ID, Timestamp ,From_Account,To_Account,Amount", "1,01.12.2026 9:05,A,B,1500#50",
                     "2,01.12.2026 9:06,A,B,1 500 000", "3,01.12.2026 9:07,A,B,1\u00a0500#5", ",,,,"]
            data = "\r\n".join(lines).replace(",", delimiter).replace("#", ",").encode("utf-8-sig")
            with self.subTest(delimiter=delimiter):
                table, report, _ = load_csv(data)
                self.assertEqual(table.amount.tolist(), [1500.5, 1_500_000, 1500.5])
                self.assertEqual(report["skipped"], 0)

    def test_excel_separator_line_is_ignored(self):
        for delimiter in ";,":
            data = csv_bytes(GOOD, "T,2026-11-01,A,A,1,KZT", *[GOOD] * 4).decode().replace(",", delimiter)
            table, _, rows = load_csv(f"sep={delimiter}\n{data}".encode())
            self.assertEqual(len(table), 5)
            self.assertEqual(rows[1][0], 4)  # номер строки считается вместе со строкой sep=

    def test_skipped_rows_keep_line_numbers_and_fields(self):
        bad, short = "X,2026-11-01,A,A,100,KZT", "Y,2026-11-01"
        *_, rows = load_csv(csv_bytes(GOOD, bad, GOOD, short, *[GOOD] * 6))
        self.assertEqual(rows, [["line", "reason", *HEADER.split(",")], [3, "self_transfer", *bad.split(",")],
                                [5, "bad_row", *short.split(",")]])
        with self.assertRaises(LoadError) as caught:
            load_csv(csv_bytes(bad))
        self.assertEqual(len(caught.exception.skipped_rows), 2)

    def test_dates_without_time_are_reported(self):
        _, report, _ = load_csv(csv_bytes(GOOD, "T,2026-11-01,A,B,1,KZT", "T,01.11.2026,A,B,1,KZT",
                                          "T,2026-11-01 00:00:00,A,B,1,KZT"))
        self.assertEqual(report["without_time"], 2)

    def test_unreadable_files(self):
        self.assert_rejected(b"", "empty_file")
        self.assert_rejected(HEADER.encode(), "empty_file")
        self.assert_rejected(b"\x89PNG\r\n\x1a\n\x00\xff", "not_csv")
        self.assert_rejected(csv_bytes(GOOD, 'T,2026-11-01 10:00:00,"A,B,100,KZT', GOOD), "not_csv")

    def test_bom_is_ignored(self):
        _, report, _ = load_csv(b"\xef\xbb\xbf" + csv_bytes(GOOD))
        self.assertEqual(report["accepted"], 1)


class TextsTest(unittest.TestCase):
    def test_every_code_has_text_in_both_languages(self):
        errors = {"missing_columns", "duplicate_columns", "empty_file", "not_csv", "file_too_large", "too_many_broken",
                  "too_many_rows", "too_many_columns", "line_too_long",
                  "no_file", "bad_request", "foreign_site", "storage_full", "account_not_found",
                  "not_found", "internal_error", "session_expired", "bad_language",
                  "too_many_rows_demo", "server_restarted",
                  "too_many_requests", "server_busy", "no_labels", "too_many_candidates"}
        for language in ("ru", "kz"):
            texts = json.loads((ROOT / "frontend" / "i18n" / f"{language}.json").read_text(encoding="utf-8"))
            self.assertEqual(set(texts["upload_errors"]), errors)
            self.assertEqual(set(texts["skip_reasons"]), {*REASONS, *CRYPTO_REASONS, "bad_label"})
            self.assertIn("{unchecked}", texts["rule_warnings"]["unchecked"])
            self.assertIn("{without_time}", texts["upload_warnings"]["without_time"])
            for key, facts in (("transit.reason", ["share_out_percent", "hours"]), ("transit.no_time", ["share_out_percent"]),
                               ("fan.fan_in", ["senders", "window_days"]), ("fan.fan_out", ["receivers", "window_days"]),
                               ("fan.gather_scatter", ["senders", "receivers", "median_delay_hours"]),
                               ("fan.gather_scatter_no_time", ["senders", "receivers"]),
                               ("ring.reason", ["length", "span_hours", "retained_percent"]),
                               ("ring.no_time", ["length", "retained_percent"])):
                for fact in facts:
                    self.assertIn("{%s}" % fact, texts[f"rule.{key}"])


class LoadLabelsTest(unittest.TestCase):
    HEADER = "tx_id,scheme,is_suspicious,main_account"

    def load(self, *lines, header=HEADER):
        return load_labels("\n".join([header, *lines]).encode())

    def assert_rejected(self, code, *lines, **options):
        with self.assertRaises(LoadError) as caught:
            self.load(*lines, **options)
        self.assertEqual(caught.exception.code, code)
        return caught.exception.details

    def test_suspicious_if_any_row_says_so(self):
        # A встречается и в честной строке, и в схеме: порядок строк не важен
        labels, report = self.load("1,shop,0,A", "2,ring,1,A", "3,shop,0,A", "4,shop,0,B")
        self.assertEqual(labels, {"A": "ring", "B": None})
        self.assertEqual(report, {"total": 4, "accepted": 4, "skipped": 0, "reasons": {}})

    def test_suspicious_without_scheme_stays_suspicious(self):
        self.assertEqual(self.load("1,,1,A")[0], {"A": ""})

    def test_demo_labels(self):
        labels, report = load_labels((ROOT / "data" / "answers.csv").read_bytes())
        self.assertEqual(sorted(account for account, scheme in labels.items() if scheme is not None), [
            "ACC16545", "ACC28017", "ACC29257", "ACC30496", "ACC39364", "ACC69617", "ACC72141", "ACC72648", "ACC79130"])
        self.assertEqual(report["skipped"], 0)

    def test_broken_rows_are_skipped_and_counted(self):
        good = [f"{n},ring,1,A{n}" for n in range(16)]
        labels, report = self.load(*good, "x,ring,yes,B", "x,ring,1,", "x,ring,1,<b>", "x,ring")
        self.assertEqual(len(labels), 16)
        self.assertEqual(report, {"total": 20, "accepted": 16, "skipped": 4,
                                  "reasons": {"bad_label": 1, "empty_account": 1, "bad_account": 1, "bad_row": 1}})

    def test_wrong_files(self):
        self.assertEqual(self.assert_rejected("missing_columns", "1,A", header="tx_id,main_account"),
                         {"missing": ["is_suspicious", "scheme"]})
        self.assert_rejected("empty_file")
        self.assert_rejected("empty_file", header="")
        self.assertEqual(self.assert_rejected("too_many_broken", "1,ring,yes,A", "2,ring,1,B")["skipped"], 1)


if __name__ == "__main__":
    unittest.main()
