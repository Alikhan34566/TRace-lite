"""Запуск из корня проекта: python -m unittest tests.test_spike"""
import csv
import json
import time
import unittest

import pandas as pd

from backend.graph import build_graph
from backend.loader import load_csv
from backend.rules.account_age import find_account_age
from backend.rules.fan import find_fan
from backend.rules.ring import find_ring
from backend.rules.spike import find_spike
from backend.rules.structuring import find_structuring
from backend.rules.transit import find_transit
from tests.test_transit import DATA, transfers

WEEK = 7 * 24
FILE = (0, "P", "Q", 1)  # задаёт начало первой недели


class SpikeTest(unittest.TestCase):
    def one(self, *rows):
        found = [r for r in find_spike(transfers(FILE, *rows)) if r["account"] == "X"]
        self.assertLessEqual(len(found), 1)
        return found[0] if found else None

    def weeks(self, *turnovers):
        """Один входящий перевод в неделю, 0 — пустая неделя. Отправители разные, чтобы сработал только X."""
        return self.one(*[(n * WEEK + 10, f"S{n}", "X", kzt) for n, kzt in enumerate(turnovers) if kzt])

    def test_result_format(self):
        result = self.one((1, "A", "X", 1_000_000), (WEEK, "X", "B", 2_000_000),
                          (2 * WEEK, "C", "X", 10_000_000), (3 * WEEK - 1, "X", "D", 8_750_000))
        self.assertEqual(result, {
            "account": "X", "rule": "spike", "points": 11.2, "max_points": 15, "strength": 0.75,
            "reason_key": "rule.spike.reason",
            "facts": {"week": "2026-11-15", "week_text": "15.11.2026", "turnover_kzt": 18_750_000, "baseline_kzt": 1_500_000, "ratio": 12.5,
                      "ratio_text": "12,5", "turnover_million": "18,8", "baseline_text": "1 500 000"},
            "tx_ids": ["T4", "T5"],
        })
        json.dumps(result)

    def test_ratio_is_5(self):
        self.assertIsNone(self.weeks(2_000_000, 2_000_000, 8_000_000))
        self.assertIsNone(self.weeks(2_000_000, 2_000_000, 9_999_999))
        self.assertEqual(self.weeks(2_000_000, 2_000_000, 10_000_000)["strength"], 0.5)

    def test_exactly_5_times_survives_rounding(self):
        # Без округления отношение вышло бы 4.999999999999999
        self.assertEqual(self.weeks(2_859_593.11, 1_893_720.68, 2_875_481.07, 12_714_658.10)["strength"], 0.5)

    def test_small_money_does_not_count(self):
        self.assertIsNone(self.weeks(10_000, 10_000, 100_000))
        self.assertIsNone(self.weeks(10_000, 10_000, 1_999_999))
        self.assertIsNotNone(self.weeks(10_000, 10_000, 2_000_000))

    def test_first_salary_in_the_file_is_not_a_spike(self):
        self.assertIsNone(self.weeks(40_000, 40_000, 700_000))  # раз в месяц: в первых неделях её просто не видно

    def test_text_has_no_extra_zero(self):
        self.assertEqual(self.weeks(1_000_000, 1_000_000, 5_000_000)["facts"]["ratio_text"], "5")

    def test_strongest_accounts_go_first(self):
        rows = [(n * WEEK + 10, f"{x}{n}", x, 1_000_000 if n < 2 else last) for x, last in (("A", 6_000_000), ("B", 9_000_000)) for n in range(3)]
        self.assertEqual([r["account"] for r in find_spike(transfers(FILE, *rows))], ["B", "A"])

    def test_needs_2_active_past_weeks(self):
        self.assertIsNone(self.weeks(100_000, 2_000_000))
        self.assertIsNone(self.weeks(100_000, 0, 2_000_000))
        self.assertIsNotNone(self.weeks(100_000, 0, 100_000, 2_000_000))

    def test_empty_weeks_do_not_lower_the_average(self):
        self.assertIsNone(self.weeks(2_000_000, 0, 2_000_000, 9_000_000))

    def test_strength(self):
        for ratio, strength in ((5, 0.5), (12.5, 0.75), (20, 1.0), (50, 1.0)):
            with self.subTest(ratio=ratio):
                self.assertEqual(self.weeks(1_000_000, 1_000_000, ratio * 1_000_000)["strength"], strength)

    def test_strongest_week_is_reported(self):
        self.assertEqual(self.weeks(1_000_000, 1_000_000, 7_000_000, 60_000_000)["facts"]["ratio"], 20)
        self.assertEqual(self.weeks(100_000, 100_000, 3_000_000, 6_000_000)["facts"]["week"], "2026-11-15")

    def test_weeks_start_at_midnight_of_the_first_day(self):
        table = transfers((15, "P", "Q", 1), (20, "A", "X", 100_000), (WEEK, "B", "X", 100_000), (2 * WEEK, "C", "X", 3_000_000))
        self.assertEqual([r["account"] for r in find_spike(table)], ["X"])

    def test_currency_is_converted(self):
        def found(usd):
            rows = ["1,2026-11-01,A,X,200", "2,2026-11-08,B,X,200", f"3,2026-11-15,C,X,{usd}"]
            table, *_ = load_csv("\n".join(["tx_id,timestamp,from_account,to_account,amount,currency",
                                            *[row + ",USD" for row in rows]]).encode())
            return [r["facts"]["turnover_kzt"] for r in find_spike(table)]
        self.assertEqual(found(4_000), [2_000_000])  # даты без времени тоже работают
        self.assertEqual(found(3_999), [])

    def test_order_of_rows_and_empty_table(self):
        table = transfers((1, "A", "X", 100_000), (WEEK, "X", "B", 200_000), (2 * WEEK, "C", "X", 1_500_000), (2 * WEEK + 1, "D", "X", 1_500_000))
        self.assertEqual(find_spike(table.iloc[::-1]), find_spike(table))
        self.assertEqual(find_spike(table.iloc[:0]), [])


class SpikeDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            cls.main = {row["scheme"]: row["main_account"] for row in csv.DictReader(f)}

    def test_car_seller_fires_only_here(self):
        table, seller = self.table, self.main["honest_car_sale"]
        rules = {"transit": find_transit(table), "fan": find_fan(table), "ring": find_ring(table, build_graph(table)),
                 "structuring": find_structuring(table), "account_age": find_account_age(table), "spike": find_spike(table)}
        self.assertEqual([rule for rule, found in rules.items() if seller in {r["account"] for r in found}], ["spike"])

    def test_honest_shop_and_firm_are_silent(self):
        found = {r["account"] for r in find_spike(self.table)}
        self.assertIn(self.main["fan_out"], found)
        self.assertFalse(found & {self.main["honest_shop"], self.main["honest_salary"]})

    def test_monthly_salaries_do_not_flood_the_list(self):
        # Зарплата одна в месяц и вдвое больше: 150-700 тыс. При пороге 500 тыс. лишних счетов было бы 472.
        table = self.table
        salary = table["channel"] == "salary"
        table = table.assign(amount_kzt=table["amount_kzt"].where(~salary, table["amount_kzt"] * 2))
        table = table[~salary | (table["timestamp"] > "2026-11-20")]
        paid = set(table[table["channel"] == "salary"]["to_account"])
        found = {r["account"] for r in find_spike(table)}
        self.assertGreater(len(paid), 900)
        self.assertLess(len(found), 20)
        self.assertIn(self.main["fan_out"], found)

    def test_speed(self):
        big = pd.concat([self.table.assign(**{c: self.table[c] + f"-{n}" for c in ("tx_id", "from_account", "to_account")})
                         for n in range(5)], ignore_index=True)
        # Худший случай: сработали почти все счета
        crowded = self.table.assign(amount_kzt=self.table["amount_kzt"].where(self.table["timestamp"] < "2026-11-15", 9e6))
        for name, table in (("демо", self.table), ("большой", big), ("срабатывают все", crowded)):
            began = time.perf_counter()
            found = find_spike(table)
            seconds = time.perf_counter() - began
            print(f"\nрост оборота, {name}, {len(table)} строк, счетов {len(found)}: {seconds:.2f} с")
            self.assertLess(seconds, 10)


if __name__ == "__main__":
    unittest.main()
