"""Запуск из корня проекта: python -m unittest tests.test_transit"""
import csv
import json
import unittest
from pathlib import Path

import pandas as pd

from backend.loader import load_csv
from backend.rules.transit import find_transit

DATA = Path(__file__).resolve().parent.parent / "data"
START = pd.Timestamp("2026-11-01")


def transfers(*rows):
    """Строки (час, откуда, куда, тенге) -> таблица, как после load_csv."""
    return pd.DataFrame([
        {"tx_id": f"T{n}", "timestamp": START + pd.Timedelta(hours=hour),
         "from_account": src, "to_account": dst, "amount_kzt": float(kzt)}
        for n, (hour, src, dst, kzt) in enumerate(rows, 1)
    ])


def received(kzt=100_000):
    """Счёт X получил три перевода в час 0."""
    return [(0, sender, "X", kzt) for sender in "ABC"]


class TransitMathTest(unittest.TestCase):
    def strength(self, *rows):
        found = find_transit(transfers(*rows))
        return found[0]["strength"] if found else None

    def test_result_format(self):
        found = find_transit(transfers(*received(), (2, "X", "D", 200_000), (4, "X", "E", 85_000), (90, "X", "F", 5_000)))
        self.assertEqual(found, [{
            "account": "X", "rule": "transit", "points": 29.2, "max_points": 30, "strength": 0.975,
            "reason_key": "rule.transit.reason",
            "facts": {"share_out": 0.95, "hours": 2.6, "amount_in_kzt": 300_000, "senders": 3},
            "tx_ids": ["T1", "T2", "T3", "T4", "T5"],
        }])
        json.dumps(found)

    def test_strength_grows_with_share(self):
        self.assertIsNone(self.strength(*received(), (10, "X", "D", 239_000)))
        self.assertEqual(self.strength(*received(), (10, "X", "D", 240_000)), 0.5)
        self.assertEqual(self.strength(*received(), (10, "X", "D", 270_000)), 0.75)
        self.assertEqual(self.strength(*received(), (10, "X", "D", 300_000)), 1.0)

    def test_fast_exit_adds_strength_up_to_one(self):
        self.assertEqual(self.strength(*received(), (5, "X", "D", 240_000)), 0.6)
        self.assertEqual(self.strength(*received(), (6, "X", "D", 240_000)), 0.5)
        self.assertEqual(self.strength(*received(), (5, "X", "D", 300_000)), 1.0)

    def test_window_is_24_hours_after_income(self):
        self.assertEqual(self.strength(*received(), (24, "X", "D", 300_000)), 1.0)
        self.assertIsNone(self.strength(*received(), (24.02, "X", "D", 300_000)))
        self.assertIsNone(self.strength((0, "X", "D", 300_000), *[(1, s, "X", 100_000) for s in "ABC"]))

    def test_small_accounts_are_not_checked(self):
        self.assertIsNone(self.strength((0, "A", "X", 500_000), (0, "B", "X", 500_000), (1, "X", "D", 1_000_000)))
        self.assertIsNone(self.strength(*received(60_000), (1, "X", "D", 180_000)))

    def test_each_tenge_is_counted_once(self):
        # Крупный исходящий перевод съедает только деньги последних суток, а не накопленное раньше.
        rows = [(0, "A", "X", 100_000), (100, "B", "X", 100_000), (200, "C", "X", 100_000)]
        self.assertIsNone(self.strength(*rows, (201, "X", "D", 9_000_000)))


class TransitDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, _ = load_csv((DATA / "demo.csv").read_bytes())
        cls.found = {r["account"]: r for r in find_transit(cls.table)}
        cls.main = {}
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                cls.main.setdefault(row["scheme"], set()).add(row["main_account"])

    def test_drop_is_first_and_strong(self):
        (drop,) = self.main["drop"]
        self.assertEqual(next(iter(self.found)), drop)
        result = self.found[drop]
        self.assertGreaterEqual(result["strength"], 0.9)
        self.assertEqual(result["facts"]["senders"], 25)
        self.assertEqual(len(result["tx_ids"]), 34)

    def test_honest_shop_and_firm_are_silent(self):
        firms = set(self.table[self.table["channel"] == "salary"]["from_account"])
        self.assertEqual(len(firms), 11)
        self.assertFalse(self.found.keys() & (firms | self.main["honest_shop"]))

    def test_firm_paid_on_payday_is_silent(self):
        # В demo.csv клиенты не платят накануне зарплаты, здесь проверяем и такой случай.
        (firm,) = self.main["honest_salary"]
        late = self.table[self.table["to_account"] == firm].head(4).copy()
        late["timestamp"] = pd.to_datetime(["2026-11-09 17:00", "2026-11-10 09:00", "2026-11-24 17:00", "2026-11-25 09:00"])
        found = find_transit(pd.concat([self.table, late], ignore_index=True))
        self.assertNotIn(firm, [r["account"] for r in found])

    def test_only_hidden_schemes_are_found(self):
        self.assertEqual(len(self.found), 5)
        self.assertLessEqual(self.found.keys(), self.main["drop"] | self.main["ring"])


if __name__ == "__main__":
    unittest.main()
