"""Запуск из корня проекта: python -m unittest tests.test_fan"""
import csv
import json
import time
import unittest

from backend.loader import load_csv
from backend.rules.fan import find_fan
from tests.test_transit import DATA, transfers

DAY = 24


def gather(count, hours_between=1, kzt=10_000):
    """Счёт X получает по одному переводу от count разных людей."""
    return [(n * hours_between, f"S{n}", "X", kzt) for n in range(count)]


def scatter(count, start=0, kzt=10_000):
    """Счёт X отправляет по одному переводу count разным людям."""
    return [(start + n / 60, "X", f"R{n}", kzt) for n in range(count)]


class FanMathTest(unittest.TestCase):
    def one(self, *rows):
        found = find_fan(transfers(*rows))
        self.assertLessEqual(len(found), 1)
        return found[0] if found else None

    def test_result_format(self):
        result = self.one(*gather(20), (21, "X", "R1", 50_000), (22, "X", "R2", 60_000), (23, "X", "R3", 70_000))
        self.assertEqual(result, {
            "account": "X", "rule": "fan", "points": 10.0, "max_points": 20, "strength": 0.5,
            "reason_key": "rule.fan.gather_scatter",
            "facts": {"type": "gather_scatter", "window_days": 7, "senders": 20, "receivers": 3, "median_delay_hours": 3.0,
                      "amount_in_kzt": 200_000, "amount_out_kzt": 180_000},
            "tx_ids": [f"T{n}" for n in range(1, 24)],
        })
        json.dumps(result)

    def test_threshold_is_20_senders(self):
        self.assertIsNone(self.one(*gather(19)))
        result = self.one(*gather(20))
        self.assertEqual((result["reason_key"], result["strength"]), ("rule.fan.fan_in", 0.25))
        self.assertIsNone(result["facts"]["median_delay_hours"])

    def test_threshold_is_20_receivers(self):
        self.assertIsNone(self.one(*scatter(19)))
        result = self.one(*scatter(20))
        self.assertEqual((result["reason_key"], result["strength"]), ("rule.fan.fan_out", 0.25))

    def test_strength_grows_to_maximum_at_50(self):
        self.assertEqual(self.one(*gather(35))["strength"], 0.375)
        self.assertEqual(self.one(*gather(50))["strength"], 0.5)
        self.assertEqual(self.one(*gather(80))["strength"], 0.5)
        self.assertEqual(self.one(*gather(50), *scatter(3, start=50, kzt=200_000))["strength"], 1.0)

    def test_one_sender_paying_30_times_is_one_sender(self):
        self.assertIsNone(self.one(*[(n, "S", "X", 10_000) for n in range(30)]))

    def test_window_is_7_days(self):
        self.assertIsNone(self.one(*gather(20, hours_between=12)))  # 20 отправителей за 10 дней
        self.assertIsNotNone(self.one(*gather(20, hours_between=8)))
        week = [(n * 7 * DAY / 19, f"S{n}", "X", 1) for n in range(20)]
        self.assertIsNone(self.one(*week))  # между первым и последним ровно 7 дней
        self.assertIsNotNone(self.one(*week[:-1], (7 * DAY - 0.01, "S19", "X", 1)))

    def test_only_transfers_of_the_window_are_proof(self):
        result = self.one((0, "OLD", "X", 10_000), *[(20 * DAY + h, s, d, k) for h, s, d, k in gather(20)])
        self.assertEqual(result["tx_ids"], [f"T{n}" for n in range(2, 22)])

    def test_gather_scatter_needs_3_receivers_and_short_delay(self):
        self.assertEqual(self.one(*gather(20), *scatter(2, start=20, kzt=100_000))["facts"]["type"], "fan_in")
        self.assertEqual(self.one(*gather(20), *scatter(3, start=19 + 47, kzt=60_000))["facts"]["type"], "gather_scatter")
        self.assertEqual(self.one(*gather(20), *scatter(3, start=19 + 48, kzt=60_000))["facts"]["type"], "fan_in")

    def test_similar_amount_is_within_30_percent(self):
        for kzt, silent in ((7_000, True), (6_999, False), (14_285, True), (14_287, False)):
            with self.subTest(kzt=kzt):
                result = self.one(*scatter(30), *scatter(30, start=15 * DAY, kzt=kzt))
                self.assertEqual(result is None, silent)

    def test_many_payments_to_one_account_are_fast(self):
        # Раньше каждый перевод сравнивался с каждым: 5000 на 5000 занимали секунды и гигабайты
        rows = [(n / 1000, "X", "R", 1_000 + n) for n in range(5_000)]
        rows += [(20 * DAY + n / 1000, "X", "R", 1_000 + n) for n in range(5_000)] + scatter(20, start=6)
        began = time.perf_counter()
        self.assertEqual(self.one(*rows)["facts"]["type"], "fan_out")
        self.assertLess(time.perf_counter() - began, 1.5)

    def test_gathered_money_must_be_scattered(self):
        def kind(*scattered):
            return self.one(*gather(20, hours_between=1), *scattered)["facts"]["type"]
        self.assertEqual(kind(*scatter(4, start=20, kzt=25_000)), "gather_scatter")  # ровно половина
        self.assertEqual(kind(*scatter(4, start=20, kzt=24_000)), "fan_in")
        early = [(0.5 + n / 60, "X", f"R{n}", 100_000) for n in range(3)]
        self.assertEqual(kind(*early), "fan_in")  # раздал до сбора, свои деньги

    def test_scatter_after_the_gathering_week(self):
        slow = [(n * 6.9 * DAY / 19, f"S{n}", "X", 10_000) for n in range(20)]
        result = self.one(*slow, *scatter(4, start=7.7 * DAY, kzt=50_000))
        self.assertEqual((result["facts"]["type"], result["facts"]["amount_out_kzt"]), ("gather_scatter", 200_000))

    def test_long_pause_before_scatter(self):
        # Между сбором и раздачей пять дней, поздний мелкий приход этого не меняет.
        rows = [*gather(20), *scatter(3, start=6 * DAY, kzt=60_000), (6 * DAY + 5, "S0", "X", 10)]
        self.assertEqual(self.one(*rows)["facts"]["type"], "fan_in")

    def test_delay_is_a_median(self):
        rows = [*gather(20), *[(19 + h, "X", f"R{h}", 60_000) for h in (1, 2, 30)]]
        self.assertEqual(self.one(*rows)["facts"]["median_delay_hours"], 2.0)

    def test_strongest_fan_wins(self):
        result = self.one(*gather(20), *scatter(60, start=16 * DAY))
        self.assertEqual((result["facts"]["type"], result["facts"]["receivers"]), ("fan_out", 60))
        self.assertEqual(len(result["tx_ids"]), 60)

    def test_fan_out_proof_is_outgoing(self):
        self.assertEqual(self.one((0, "A", "X", 5), *scatter(20, start=1))["tx_ids"], [f"T{n}" for n in range(2, 22)])

    def test_order_of_rows_does_not_matter(self):
        rows = [*gather(20), *scatter(4, start=20, kzt=50_000)]
        self.assertEqual(self.one(*rows)["facts"], self.one(*rows[::-1])["facts"])

    def test_steady_shop_is_silent_but_burst_is_not(self):
        shop = [(n * 6, f"S{n % 40}", "X", 5_000) for n in range(120)]  # 40 покупателей, месяц подряд
        self.assertIsNone(self.one(*shop))
        # Разовый сбор от 150 человек в длинном файле виден, хотя счёт похож на хаб.
        self.assertEqual(self.one(*gather(150), (20 * DAY, "S0", "X", 100))["facts"]["type"], "fan_in")

    def test_wrong_date_does_not_turn_shops_into_fans(self):
        # Файл за неделю: магазин с 120 покупателями молчит, и одна строка с другим годом этого не меняет
        shop = [(n % 160, f"S{n}", "X", 5_000) for n in range(120)]
        other = [(n % 160, f"P{n % 40}", f"Q{n % 40}", 1_000) for n in range(1_500)]
        self.assertIsNone(self.one(*shop, *other))
        self.assertIsNone(self.one((-365 * DAY, "OLD", "OLD2", 1), *shop, *other))

    def test_dates_without_time(self):
        rows = [(0, f"S{n}", "X", 10_000) for n in range(20)] + [(0, "X", f"R{n}", 50_000) for n in range(4)]
        result = self.one(*rows)
        self.assertEqual(result["reason_key"], "rule.fan.gather_scatter_no_time")
        self.assertIsNone(result["facts"]["median_delay_hours"])

    def test_hub_gets_points_only_if_it_scatters(self):
        self.assertIsNotNone(self.one(*gather(99)))
        self.assertIsNone(self.one(*gather(100)))  # 100 контрагентов: вероятно, магазин
        self.assertEqual(self.one(*gather(100), *scatter(3, start=100, kzt=400_000))["facts"]["type"], "gather_scatter")

    def test_regular_payments_are_not_a_fan(self):
        self.assertIsNone(self.one(*scatter(30), *scatter(30, start=15 * DAY)))
        # Те же люди, но суммы другие: это не зарплата.
        self.assertIsNotNone(self.one(*scatter(30), *scatter(30, start=15 * DAY, kzt=20_000)))
        # Премия 20% зарплату веером не делает.
        self.assertIsNone(self.one(*scatter(30), *scatter(30, start=15 * DAY, kzt=12_000)))
        # Регулярно платили 80% получателей: зарплата. 77%: уже веер.
        self.assertIsNone(self.one(*scatter(30), *scatter(24, start=15 * DAY)))
        self.assertIsNotNone(self.one(*scatter(30), *scatter(23, start=15 * DAY)))
        # Двойная отправка в тот же день регулярности не доказывает.
        self.assertIsNotNone(self.one(*scatter(30), *scatter(30, start=2)))


class FanDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        cls.found = {r["account"]: r for r in find_fan(cls.table)}
        cls.main = {}
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                cls.main[row["scheme"]] = row["main_account"]

    def test_drop_is_first_as_gather_scatter(self):
        drop = self.main["drop"]
        self.assertEqual(next(iter(self.found)), drop)
        facts = self.found[drop]["facts"]
        self.assertEqual((facts["type"], facts["senders"], facts["receivers"]), ("gather_scatter", 25, 5))

    def test_hidden_fan_is_found(self):
        self.assertEqual(self.found[self.main["fan_out"]]["facts"]["type"], "fan_out")

    def test_shops_are_silent(self):
        shops = set(self.table[self.table["channel"] == "purchase"]["to_account"])
        self.assertIn(self.main["honest_shop"], shops)
        self.assertFalse(shops & self.found.keys())

    def test_firms_are_silent(self):
        firms = set(self.table[self.table["channel"] == "salary"]["from_account"])
        self.assertIn(self.main["honest_salary"], firms)
        self.assertFalse(firms & self.found.keys())


if __name__ == "__main__":
    unittest.main()
