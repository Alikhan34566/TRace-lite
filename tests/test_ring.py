"""Запуск из корня проекта: python -m unittest tests.test_ring"""
import csv
import json
import time
import unittest
from unittest import mock

import pandas as pd

from backend.graph import build_graph
from backend.loader import load_csv
from backend.rules.ring import find_ring, find_rings
from tests.test_transit import DATA, transfers

DAY = 24


def rings(*rows):
    table = transfers(*rows)
    return find_rings(table, build_graph(table))[0]


def circle(accounts, step=1, start=0, kzt=1_000_000, back=None):
    """Деньги идут по счетам и возвращаются к первому; back — сколько вернулось."""
    rows = [[start + n * step, src, dst, kzt] for n, (src, dst) in enumerate(zip(accounts, accounts[1:] + accounts[0]))]
    rows[-1][3] = kzt if back is None else back
    return rows


class RingTest(unittest.TestCase):
    def test_result_format(self):
        table = transfers((30, "C", "A", 900_000), (0, "A", "B", 1_000_000), (10, "B", "C", 950_000), (50, "A", "D", 7))
        found = find_ring(table, build_graph(table))
        self.assertEqual([r["account"] for r in found], ["A", "B", "C"])
        self.assertEqual(found[0], {
            "account": "A", "rule": "ring", "points": 35, "max_points": 35, "strength": 1.0,
            "reason_key": "rule.ring.reason",
            "facts": {"cycle": ["A", "B", "C"], "length": 3, "span_hours": 30.0, "start_kzt": 1_000_000,
                      "end_kzt": 900_000, "retained_share": 0.9, "retained_percent": 90},
            "tx_ids": ["T2", "T3", "T1"],
        })
        json.dumps(found)

    def test_strength(self):
        def strength(**how):
            return rings(*circle("ABC", **how))[0]["strength"]
        self.assertEqual(strength(step=48, back=500_000), 0.6)
        self.assertEqual(strength(step=36, back=500_000), 0.8)  # ровно 3 дня
        self.assertEqual(strength(step=48, back=799_999), 0.6)
        self.assertEqual(strength(step=48, back=800_000), 0.8)
        self.assertEqual(strength(step=1), 1.0)

    def test_length_is_from_3_to_6(self):
        self.assertEqual(rings(*circle("AB")), [])
        self.assertEqual(rings(*circle("ABCDEF"))[0]["facts"]["length"], 6)
        self.assertEqual(rings(*circle("ABCDEFG")), [])

    def test_window_is_7_days(self):
        self.assertEqual(len(rings(*circle("ABC", step=3.5 * DAY))), 1)
        self.assertEqual(rings(*circle("ABC", step=3.5 * DAY + 0.01)), [])
        self.assertEqual(rings(*circle("ABC", step=5 * DAY)), [])  # кольцо за 10 дней

    def test_wrong_time_order_is_not_a_ring(self):
        self.assertEqual(rings((0, "C", "A", 200_000), (1, "B", "C", 200_000), (2, "A", "B", 200_000)), [])

    def test_ring_is_found_from_any_first_sender(self):
        # C -> A раньше A -> B: круг начал C, порядок по времени верный.
        found = rings((0, "C", "A", 200_000), (1, "A", "B", 200_000), (2, "B", "C", 200_000))
        self.assertEqual([r["facts"]["cycle"] for r in found], [["C", "A", "B"]])

    def test_half_of_money_must_return(self):
        self.assertEqual(rings(*circle("ABC", back=300_000)), [])
        self.assertEqual(rings(*circle("ABC", back=499_999)), [])
        self.assertEqual(len(rings(*circle("ABC", back=500_000))), 1)

    def test_small_debts_are_not_a_ring(self):
        self.assertEqual(rings(*circle("ABC", kzt=500)), [])  # друзья вернули друг другу долги
        self.assertEqual(rings(*circle("ABC", kzt=199_999)), [])
        self.assertEqual(len(rings(*circle("ABC", kzt=200_000))), 1)
        # Порог для начала круга: дальше сумма может уменьшаться.
        self.assertEqual(len(rings(*circle("ABC", kzt=200_000, back=150_000))), 1)

    def test_money_may_at_most_double(self):
        def grown(kzt):
            return rings((0, "A", "B", 250_000), (1, "B", "C", kzt), (2, "C", "A", 250_000))
        self.assertEqual(len(grown(500_000)), 1)
        self.assertEqual(grown(500_001), [])

    def test_account_is_not_passed_twice(self):
        # A -> B -> C -> B -> A: деньги дважды прошли через B, это не круг.
        there_and_back = [(n, a, b, 500_000) for n, (a, b) in enumerate(["AB", "BC", "CB", "BA"])]
        self.assertEqual(rings(*there_and_back), [])

    def test_transfers_in_the_same_second(self):
        self.assertEqual(len(rings(*circle("ABC", step=0, start=1))), 1)

    def test_every_step_must_carry_similar_money(self):
        self.assertEqual(rings((0, "A", "B", 1_000_000), (1, "B", "C", 200_000), (2, "C", "A", 900_000)), [])
        self.assertEqual(rings((0, "A", "B", 200_000), (1, "B", "C", 500_000), (2, "C", "A", 500_000)), [])

    def test_same_ring_is_found_once_with_its_strongest_pass(self):
        found = rings(*circle("ABC", back=600_000), *circle("BCA", start=10 * DAY))
        self.assertEqual([(r["strength"], r["tx_ids"]) for r in found], [(1.0, ["T4", "T5", "T6"])])

    def test_account_in_two_rings_gets_one_strongest_result(self):
        table = transfers(*circle("ABC", back=600_000), *circle("ADE", start=20 * DAY))
        self.assertEqual(len(find_rings(table, build_graph(table))[0]), 2)
        found = find_ring(table, build_graph(table))
        self.assertEqual(sorted(r["account"] for r in found), ["A", "B", "C", "D", "E"])
        self.assertEqual({r["account"]: r["strength"] for r in found}["A"], 1.0)

    def test_ring_through_a_shop_does_not_count(self):
        buyers = [(0, f"S{n}", "B", 100) for n in range(100)]
        self.assertEqual(rings(*buyers, *circle("ABC")), [])

    def test_dates_without_time(self):
        found = rings(*circle("ABC", step=DAY))[0]
        self.assertEqual((found["kind"], found["facts"]["span_hours"], found["strength"]), ("no_time", None, 0.8))  # без времени нет бонуса за скорость

    def test_search_stops_at_the_limit_with_a_warning(self):
        # Мелкие переводы первыми, но поиск начинает с крупных: кольцо успевает найтись.
        noise = [(n / 100, a, b, 200_000) for n in range(20) for a in "PQRS" for b in "PQRS" if a != b]
        with mock.patch("backend.rules.ring.RING_MAX_STEPS", 50), self.assertLogs("backend.rules.ring", "WARNING"):
            found = rings(*noise, *circle("ABC"))
        self.assertIn(["A", "B", "C"], [ring["facts"]["cycle"] for ring in found])

    def test_busy_firms_do_not_hide_a_small_ring(self):
        # Крупные переводы каждый с каждым дают миллионы цепочек, маленькое кольцо должно получить свою долю поиска.
        firms = [(n / 100, a, b, 1_000_000) for n in range(10) for a in "PQRSTUVW" for b in "PQRSTUVW" if a != b]
        table = transfers(*firms, *circle("ABC"))
        with mock.patch("backend.rules.ring.RING_MAX_STEPS", 20_000), self.assertLogs("backend.rules.ring", "WARNING"):
            found, unchecked = find_rings(table, build_graph(table))
        self.assertIn(["A", "B", "C"], [ring["facts"]["cycle"] for ring in found])
        self.assertTrue(0 < unchecked <= len(firms))

    def test_number_of_rings_is_limited_and_the_rest_is_unchecked(self):
        # S -> 11 -> 11 -> 11 -> 11 -> S: из 385 переводов 11**4 = 14 641 кольцо. Такие файлы занимали всю память.
        layers = [["S"], *[[f"{name}{n}" for n in range(11)] for name in "PQRT"], ["S"]]
        rows = [(hour, a, b, 199_000 if hour else 300_000)
                for hour, (now, after) in enumerate(zip(layers, layers[1:])) for a in now for b in after]
        table = transfers(*rows, *circle("ABC", kzt=200_000))  # суммы меньше, поэтому поиск дойдёт до него последним
        with self.assertLogs("backend.rules.ring", "WARNING"):
            found, unchecked = find_rings(table, build_graph(table))
        self.assertEqual(len(found), 10_000)
        self.assertIn(["A", "B", "C"], [ring["facts"]["cycle"] for ring in found])
        self.assertTrue(0 < unchecked <= 14)  # начал всего 14: 11 от S и 3 в маленьком кольце

    def test_number_of_passes_is_limited_and_the_rest_is_unchecked(self):
        # Три счёта, по 60 переводов на каждом шаге: одно кольцо, но пройти его можно 60**3 = 216 000 раз.
        rows = [(hour, a, b, 199_000 if hour else 300_000)
                for hour, (a, b) in enumerate(["PQ", "QR", "RP"]) for _ in range(60)]
        table = transfers(*rows, *circle("ABC", kzt=200_000))
        with self.assertLogs("backend.rules.ring", "WARNING"):
            found, unchecked = find_rings(table, build_graph(table))
        self.assertEqual(sorted(ring["facts"]["cycle"] for ring in found), [["A", "B", "C"], ["P", "Q", "R"]])
        self.assertTrue(0 < unchecked <= 63)  # начал всего 63: 60 от P и 3 в маленьком кольце

    def test_one_busy_account_does_not_use_up_the_search(self):
        # У Q тысяча переводов подряд: даже один шаг через него длиннее всей доли.
        rows = [(0, f"P{n}", "Q", 1_000_000) for n in range(50)] + [(1 + n / 1000, "Q", "R", 1_000_000) for n in range(1000)]
        table = transfers(*rows, *circle("ABC"))
        with mock.patch("backend.rules.ring.RING_MAX_STEPS", 5_000), self.assertLogs("backend.rules.ring", "WARNING"):
            found, unchecked = find_rings(table, build_graph(table))
        self.assertEqual([ring["facts"]["cycle"] for ring in found], [["A", "B", "C"]])
        self.assertGreater(unchecked, 0)

    def test_paused_search_continues_from_the_same_place(self):
        # Доля в один шаг: поиск много раз прерывается, но итог такой же, как без перерывов.
        rows = [(n, a, b, 200_000) for n, (a, b) in enumerate(["AB", "BC", "BD", "CA", "DC", "CE", "EA", "DA", "AB", "BC", "CA"])]
        table = transfers(*rows)
        graph = build_graph(table)

        def circles():
            found, unchecked = find_rings(table, graph)
            self.assertEqual(unchecked, 0)
            cycles = ["".join(ring["facts"]["cycle"]) for ring in found]
            return sorted(c[c.index("A"):] + c[:c.index("A")] for c in cycles)  # каждый круг пишем с A
        whole = circles()
        self.assertGreater(len(whole), 2)
        with mock.patch("backend.rules.ring.fair_share", return_value=1):
            self.assertEqual(circles(), whole)


class RingDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            cls.hidden = [row for row in csv.DictReader(f) if row["scheme"] == "ring"]

    def test_only_hidden_ring_is_found_with_all_its_accounts(self):
        graph = build_graph(self.table)
        (ring,), unchecked = find_rings(self.table, graph)
        self.assertEqual(unchecked, 0)
        self.assertEqual(ring["tx_ids"], [row["tx_id"] for row in self.hidden])
        self.assertEqual({r["account"] for r in find_ring(self.table, graph)}, {row["main_account"] for row in self.hidden})

    def test_speed(self):
        big = pd.concat([self.table.assign(**{c: self.table[c] + f"-{n}" for c in ("tx_id", "from_account", "to_account")})
                         for n in range(5)], ignore_index=True)
        for table, count in ((self.table, 1), (big, 5)):
            graph = build_graph(table)
            began = time.perf_counter()
            self.assertEqual(len(find_rings(table, graph)[0]), count)
            seconds = time.perf_counter() - began
            print(f"\nкольца на {len(table)} строк: {seconds:.2f} с")
            self.assertLess(seconds, 10)


if __name__ == "__main__":
    unittest.main()
