"""Запуск из корня проекта: python -m unittest tests.test_account_age"""
import csv
import json
import time
import unittest

import pandas as pd

from backend.loader import load_csv
from backend.rules.account_age import find_account_age
from tests.test_transit import DATA, transfers

DAY = 24
FILE = [(0, "P", "Q", 1_000), (29 * DAY, "P", "Q", 1_000)]  # данные за 30 дней


class AccountAgeTest(unittest.TestCase):
    def one(self, *rows, file=FILE):
        found = [r for r in find_account_age(transfers(*file, *rows)) if r["account"] == "X"]
        self.assertLessEqual(len(found), 1)
        return found[0] if found else None

    def new(self, *amounts, day=25):
        return self.one(*[(day * DAY + 30 * n, f"S{n}", "X", kzt) for n, kzt in enumerate(amounts)])

    def dormant(self, gap_hours, kzt=1_500_000):
        return self.one((0, "X", "A", 5_000), (gap_hours, "B", "X", kzt))

    def test_new_account_format(self):
        result = self.new(1_000_000, 500_000)
        self.assertEqual(result, {
            "account": "X", "rule": "account_age", "points": 5.6, "max_points": 10, "strength": 0.562,
            "reason_key": "rule.account_age.new",
            "facts": {"type": "new", "first_seen": "2026-11-26", "first_seen_text": "26.11.2026", "gap_days": None,
                      "small_ops": 0, "senders": 2, "amount_kzt": 1_500_000, "days_active": 2, "amount_million": "1,5"},
            "tx_ids": ["T3", "T4"],
        })
        json.dumps(result)

    def test_dormant_account_format(self):
        result = self.one((0, "X", "A", 5_000), (15 * DAY + 2, "B", "X", 2_000_000), (17 * DAY, "X", "C", 1_000_000),
                          (18 * DAY, "X", "A", 5_000))
        self.assertEqual((result["reason_key"], result["strength"]), ("rule.account_age.dormant", 0.751))
        self.assertEqual(result["facts"], {"type": "dormant", "first_seen": "2026-11-01", "first_seen_text": "01.11.2026",
                                           "gap_days": 15, "small_ops": 0, "senders": 1, "amount_kzt": 3_005_000, "days_active": 3, "amount_million": "3"})
        self.assertEqual(result["tx_ids"], ["T4", "T5"])  # без покупки на 5 000

    def test_new_account_needs_a_million(self):
        self.assertIsNone(self.new(200_000))
        self.assertIsNone(self.new(500_000, 499_999))
        self.assertIsNotNone(self.new(500_000, 500_000))

    def test_senders_of_small_change_are_not_counted(self):
        rows = [(25 * DAY + n, f"S{n}", "X", kzt) for n, kzt in enumerate((2_000_000, 10_000, 10_001, 500))]
        self.assertEqual(self.one(*rows)["facts"]["senders"], 2)
        woke = self.one((0, "X", "A", 50_000), (20 * DAY, "B", "X", 900_000), (20 * DAY + 1, "X", "C", 900_000))
        self.assertEqual(woke["facts"]["senders"], 1)  # C деньги получил, а не прислал

    def test_new_needs_14_days_of_data_before_it(self):
        self.assertIsNone(self.new(2_000_000, day=13.9))
        for day in (14, 18, 28):  # и в середине файла, а не только в последнюю неделю
            self.assertEqual(self.new(2_000_000, day=day)["facts"]["type"], "new")

    def test_only_first_3_days_of_income_count(self):
        self.assertIsNone(self.one((23 * DAY, "A", "X", 500_000), (26 * DAY, "B", "X", 900_000)))
        self.assertIsNotNone(self.one((23 * DAY, "A", "X", 500_000), (25.9 * DAY, "B", "X", 900_000)))
        self.assertIsNone(self.one((25 * DAY, "A", "X", 500_000), (26 * DAY, "X", "B", 900_000)))

    def test_short_file_has_no_new_accounts(self):
        for days, fires in ((7, False), (16, False), (20, True)):
            with self.subTest(days=days):
                file = [(0, "P", "Q", 1_000), (days * DAY, "P", "Q", 1_000)]
                self.assertEqual(self.one(((days - 3) * DAY, "A", "X", 2_000_000), file=file) is not None, fires)

    def test_gap_is_14_days(self):
        self.assertIsNone(self.dormant(13 * DAY))
        self.assertIsNone(self.dormant(14 * DAY - 0.1))
        self.assertEqual(self.dormant(14 * DAY)["facts"]["gap_days"], 14)

    def test_dormant_needs_a_million_in_7_days(self):
        self.assertIsNone(self.dormant(15 * DAY, kzt=999_999))
        early = [(0, "X", "A", 5_000), (15 * DAY, "B", "X", 600_000)]
        self.assertIsNone(self.one(*early, (22 * DAY, "X", "C", 600_000)))
        self.assertIsNotNone(self.one(*early, (21.9 * DAY, "X", "C", 600_000)))

    def test_small_operations_do_not_hide_a_pause(self):
        def woke(*small):
            return self.one((0, "X", "A", 50_000), *[(day * DAY, "X", "SHOP", kzt) for day, kzt in small], (20 * DAY, "B", "X", 9_000_000))
        result = woke((8, 100), (12, 10_000))
        self.assertEqual((result["reason_key"], result["facts"]["gap_days"], result["facts"]["small_ops"]),
                         ("rule.account_age.dormant_small", 20, 2))
        self.assertIsNone(woke((8, 100), (12, 10_001)))  # уже не мелочь
        self.assertIsNone(woke((8, 100), (10, 100), (12, 100)))  # три покупки: счётом пользуются
        self.assertEqual(woke((1, 100))["facts"]["small_ops"], 0)  # после покупки прошло 19 дней, пропускать её не нужно

    def test_trial_transfer_does_not_hide_a_new_account(self):
        result = self.one((23 * DAY, "C", "X", 1), (27 * DAY, "B", "X", 5_000_000))
        self.assertEqual((result["facts"]["type"], result["facts"]["first_seen"], result["strength"]), ("new", "2026-11-24", 1.0))
        self.assertIsNone(self.one((20 * DAY, "C", "X", 50_000), (27 * DAY, "B", "X", 5_000_000)))

    def test_strongest_accounts_go_first(self):
        table = transfers(*FILE, (25 * DAY, "A", "N1", 1_000_000), (25 * DAY, "B", "N2", 5_000_000))
        self.assertEqual([r["account"] for r in find_account_age(table)], ["N2", "N1"])

    def test_largest_awakening_is_reported(self):
        file = [(0, "P", "Q", 1_000), (60 * DAY, "P", "Q", 1_000)]
        result = self.one((0, "X", "A", 5_000), (15 * DAY, "B", "X", 1_000_000), (40 * DAY, "B", "X", 3_000_000), file=file)
        self.assertEqual((result["facts"]["amount_kzt"], result["facts"]["gap_days"]), (3_000_000, 25))

    def test_strength(self):
        for kzt, strength in ((1_000_000, 0.5), (3_000_000, 0.75), (5_000_000, 1.0), (9_000_000, 1.0)):
            with self.subTest(kzt=kzt):
                self.assertEqual(self.new(kzt)["strength"], strength)
                self.assertEqual(self.dormant(20 * DAY, kzt)["strength"], strength)

    def test_currency_is_converted(self):
        def found(usd):
            rows = ["1,2026-11-01,P,Q,1,KZT", "2,2026-11-30,P,Q,1,KZT", f"3,2026-11-27,A,X,{usd},USD"]
            table, *_ = load_csv("\n".join(["tx_id,timestamp,from_account,to_account,amount,currency", *rows]).encode())
            return [r["facts"]["amount_kzt"] for r in find_account_age(table)]
        self.assertEqual(found(3_000), [1_500_000])  # даты без времени тоже работают
        self.assertEqual(found(1_900), [])

    def test_order_of_rows_and_empty_table(self):
        table = transfers(*FILE, (0, "X", "A", 5_000), (15 * DAY, "B", "X", 2_000_000), (16 * DAY, "X", "C", 1_000_000))
        self.assertEqual(find_account_age(table.iloc[::-1]), find_account_age(table))
        self.assertEqual(find_account_age(table.iloc[:0]), [])


class AccountAgeDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            cls.main = {row["scheme"]: row["main_account"] for row in csv.DictReader(f)}

    def test_new_account_and_drop_are_found(self):
        # Значит, честные магазин, фирма и продавец машины получают 0 баллов
        found = {r["account"]: r["facts"]["type"] for r in find_account_age(self.table)}
        self.assertEqual(found, {self.main["new_account"]: "new", self.main["drop"]: "dormant"})

    def test_file_where_everyone_wakes_up_does_not_block_the_server(self):
        # Файл на 0,5 МБ считался 11 с, а с 50 000 счетов целую минуту: загрузка у всех остальных была закрыта
        rows = [(when + n / 1000, f"A{n}", f"B{n}", 5_000_000) for when in (0, 19 * DAY) for n in range(5_000)]
        table = transfers(*rows)
        began = time.perf_counter()
        self.assertEqual(len(find_account_age(table)), 10_000)
        self.assertLess(time.perf_counter() - began, 3)

    def test_speed(self):
        big = pd.concat([self.table.assign(**{c: self.table[c] + f"-{n}" for c in ("tx_id", "from_account", "to_account")})
                         for n in range(5)], ignore_index=True)
        # Худший случай: почти все счета замолчали на две недели, а потом проснулись с крупными суммами
        when = self.table["timestamp"]
        crowded = self.table[(when < "2026-11-05") | (when > "2026-11-20")].assign(amount_kzt=9e6)
        # 50 тысяч счетов с редкими мелкими переводами: почти у всех есть пауза, но денег мало
        rare = pd.DataFrame({"tx_id": range(100_000), "from_account": [f"A{n * 7 % 50_000}" for n in range(100_000)],
                             "to_account": [f"B{n * 11 % 50_000}" for n in range(100_000)], "amount_kzt": 30_000.0,
                             "timestamp": pd.Timestamp("2026-11-01") + pd.to_timedelta([n * 7919 % 2_592_000 for n in range(100_000)], unit="s")})
        for name, table in (("демо", self.table), ("большой", big), ("срабатывают все", crowded), ("редкие операции", rare)):
            began = time.perf_counter()
            found = find_account_age(table)
            seconds = time.perf_counter() - began
            print(f"\nновый или спящий, {name}, {len(table)} строк, счетов {len(found)}: {seconds:.2f} с")
            self.assertLess(seconds, 10)


if __name__ == "__main__":
    unittest.main()
