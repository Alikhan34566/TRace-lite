"""Запуск из корня проекта: python -m unittest tests.test_graph"""
import csv
import time
import unittest

import networkx as nx
import pandas as pd

from backend.graph import build_graph, neighborhood
from backend.loader import load_csv
from tests.test_transit import DATA, START, transfers


def hours(count):
    return START + pd.Timedelta(hours=count)


def shop(account, buyers=100):
    """Хаб: столько разных покупателей за один час."""
    return [(0, f"{account}-{n}", account, 100) for n in range(buyers)]


class BuildGraphTest(unittest.TestCase):
    def test_transfers_between_two_accounts_become_one_edge(self):
        # Строки нарочно не по времени.
        graph = build_graph(transfers((5, "A", "B", 200), (1, "A", "B", 100), (9, "A", "B", 300), (2, "B", "A", 50)))
        self.assertEqual(set(graph.edges), {("A", "B"), ("B", "A")})
        self.assertEqual(graph.edges["A", "B"], {
            "total_kzt": 600, "count": 3, "first_ts": hours(1), "last_ts": hours(9), "tx_ids": ["T2", "T1", "T3"]})

    def test_time_filter_includes_start_and_excludes_end(self):
        table = transfers((1, "A", "B", 1), (2, "A", "C", 1), (3, "A", "D", 1), (4, "A", "E", 1))
        self.assertEqual(set(build_graph(table, start=hours(2), end=hours(4))), {"A", "C", "D"})
        self.assertEqual(set(build_graph(table, start=hours(3))), {"A", "D", "E"})
        self.assertEqual(set(build_graph(table, end=hours(2))), {"A", "B"})

    def test_hubs_are_marked_or_excluded(self):
        table = transfers(*shop("SHOP"), (0, "A", "SHOP", 1), (0, "A", "B", 1))
        graph = build_graph(table)
        self.assertEqual([n for n, is_hub in graph.nodes(data="is_hub") if is_hub], ["SHOP"])
        self.assertEqual(set(build_graph(table, exclude_hubs=True)), {"A", "B"})

    def test_hub_stays_hub_in_a_short_period(self):
        table = transfers(*shop("SHOP"), (5, "A", "SHOP", 1), (5, "A", "B", 1))
        self.assertTrue(build_graph(table, start=hours(5)).nodes["SHOP"]["is_hub"])
        self.assertEqual(set(build_graph(table, start=hours(5), exclude_hubs=True)), {"A", "B"})


class NeighborhoodTest(unittest.TestCase):
    def test_steps_go_in_both_directions(self):
        graph = build_graph(transfers((0, "Z", "A", 1), (0, "A", "X", 1), (0, "X", "B", 1), (0, "B", "C", 1)))
        self.assertEqual(set(neighborhood(graph, "X")), {"A", "X", "B"})
        self.assertEqual(set(neighborhood(graph, "X", steps=2)), {"Z", "A", "X", "B", "C"})
        self.assertEqual(neighborhood(graph, "X").edges["A", "X"]["count"], 1)

    def test_hub_is_shown_but_not_passed_through(self):
        graph = build_graph(transfers(*shop("SHOP"), (0, "X", "SHOP", 1), (0, "X", "A", 1), (0, "A", "B", 1)))
        self.assertEqual(set(neighborhood(graph, "X", steps=2)), {"X", "SHOP", "A", "B"})
        self.assertEqual(len(neighborhood(graph, "SHOP")), 102)

    def test_unknown_account_is_an_error(self):
        with self.assertRaises(nx.NetworkXError):
            neighborhood(build_graph(transfers((0, "A", "B", 1))), "NOPE")


class GraphDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            cls.main = {row["scheme"]: row["main_account"] for row in csv.DictReader(f)}

    def test_every_transfer_is_on_an_edge(self):
        graph = build_graph(self.table)
        self.assertEqual(sum(count for *_, count in graph.edges(data="count")), len(self.table))
        ids = [tx_id for *_, tx_ids in graph.edges(data="tx_ids") for tx_id in tx_ids]
        self.assertEqual(sorted(ids), sorted(self.table["tx_id"]))
        self.assertAlmostEqual(sum(kzt for *_, kzt in graph.edges(data="total_kzt")), self.table["amount_kzt"].sum(), 0)

    def test_shop_is_not_in_graph_without_hubs(self):
        graph = build_graph(self.table, exclude_hubs=True)
        self.assertNotIn(self.main["honest_shop"], graph)
        self.assertEqual(len(neighborhood(graph, self.main["drop"])), 1 + 25 + 5)

    def test_speed(self):
        # Пять копий файла со своими счетами: граф растёт, а не складывается в те же стрелки.
        big = pd.concat([self.table.assign(**{c: self.table[c] + f"-{n}" for c in ("tx_id", "from_account", "to_account")})
                         for n in range(5)], ignore_index=True)
        for table in (self.table, big):
            began = time.perf_counter()
            build_graph(table)
            seconds = time.perf_counter() - began
            print(f"\nграф на {len(table)} строк: {seconds:.2f} с")
            self.assertLess(seconds, 10)


if __name__ == "__main__":
    unittest.main()
