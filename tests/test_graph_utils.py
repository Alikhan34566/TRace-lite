"""Запуск из корня проекта: python -m unittest tests.test_graph_utils"""
import csv
import unittest

from backend.graph_utils import find_hubs
from backend.loader import load_csv
from tests.test_transit import DATA, transfers


def senders(account, count):
    return [(0, f"S{n}", account, 100) for n in range(count)]


class FindHubsTest(unittest.TestCase):
    def test_threshold_and_order(self):
        rows = senders("Y", 100) + senders("X", 99)
        self.assertEqual(find_hubs(transfers(*rows)), ["Y"])
        rows += [(0, "X", "D", 100)]  # сотый контрагент X: получатель
        self.assertEqual(find_hubs(transfers(*rows)), ["X", "Y"])

    def test_both_directions_count_once(self):
        self.assertEqual(find_hubs(transfers(*senders("X", 99), (1, "X", "S0", 100))), [])

    def test_many_transfers_count_once(self):
        self.assertEqual(find_hubs(transfers(*senders("X", 99), *senders("X", 99))), [])

    def test_counterparties_are_counted_within_30_days(self):
        def spread(days):
            return transfers(*[(n * days * 24 / 99, f"S{n}", "X", 100) for n in range(100)])
        self.assertEqual(find_hubs(spread(29)), ["X"])
        self.assertEqual(find_hubs(spread(60)), [])

    def test_demo_shop_is_a_hub_and_drop_is_not(self):
        table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            main = {row["scheme"]: row["main_account"] for row in csv.DictReader(f)}
        hubs = find_hubs(table)
        self.assertIn(main["honest_shop"], hubs)
        self.assertNotIn(main["drop"], hubs)


if __name__ == "__main__":
    unittest.main()
