"""Запуск из корня проекта: python -m unittest tests.test_structuring"""
import csv
import json
import time
import unittest
from unittest import mock

import pandas as pd

from backend.loader import load_csv
from backend.rules.structuring import find_structuring
from tests.test_transit import DATA, transfers

DAY = 24
I18N = DATA.parent / "frontend" / "i18n"


def sent(count, hours_between=11, kzt=900_000, start=0):
    """Счёт X отправляет count переводов счёту R."""
    return [(start + n * hours_between, "X", "R", kzt) for n in range(count)]


def payday(day, kzt=850_000, staff="ABCDEF"):
    """Фирма X платит каждому сотруднику по одному разу."""
    return [(day * DAY + 10 + n / 60, "X", person, kzt) for n, person in enumerate(staff)]


class StructuringMathTest(unittest.TestCase):
    def one(self, *rows):
        found = find_structuring(transfers(*rows))
        self.assertLessEqual(len(found), 1)
        return found[0] if found else None

    def test_result_format(self):
        result = self.one((0, "X", "R", 999_999), (1, "X", "Q", 50_000), (20, "X", "R", 800_000), (47, "X", "R", 900_000))
        self.assertEqual(result, {
            "account": "X", "rule": "structuring", "points": 12.5, "max_points": 25, "strength": 0.5,
            "reason_key": "rule.structuring.out",
            "facts": {"direction": "out", "count": 3, "window_hours": 47.0, "amounts_kzt": [999_999, 800_000, 900_000],
                      "total_kzt": 2_699_999, "threshold_kzt": 1_000_000,
                      "days": 2, "range_thousand": "800–999", "total_million": "2,7", "episodes": 1, "episodes_million": "2,7"},
            "tx_ids": ["T1", "T3", "T4"],
        })
        json.dumps(result)

    def test_needs_3_transfers(self):
        self.assertIsNone(self.one(*sent(2)))
        self.assertIsNotNone(self.one(*sent(3)))

    def test_window_is_3_days(self):
        self.assertIsNone(self.one(*sent(3, hours_between=2 * DAY)))
        self.assertIsNone(self.one(*sent(3, hours_between=36)))  # ровно 72 часа
        self.assertIsNotNone(self.one(*sent(3, hours_between=35.9)))

    def test_band_edges(self):
        for kzt, fires in ((700_000, False), (799_999, False), (800_000, True), (999_999, True), (1_000_000, False)):
            with self.subTest(kzt=kzt):
                self.assertEqual(self.one(*sent(3, kzt=kzt)) is not None, fires)

    def test_strength(self):
        for count, hours, strength in ((3, 13, 0.5), (4, 13, 0.667), (6, 13, 1.0), (9, 8, 1.0), (3, 1, 0.6), (6, 1, 1.0)):
            with self.subTest(count=count, hours=hours):
                self.assertEqual(self.one(*sent(count, hours))["strength"], strength)

    def test_one_day_window_wins_over_equal_count(self):
        result = self.one(*sent(3, 13), *sent(3, 1, start=10 * DAY))
        self.assertEqual((result["strength"], result["tx_ids"]), (0.6, ["T4", "T5", "T6"]))

    def test_total_must_be_over_the_threshold(self):
        # При полосе от 80% сумма трёх переводов не меньше 2,4 порога, поэтому полосу опускаем.
        with mock.patch("backend.rules.structuring.STRUCT_BAND_MIN_SHARE", 0.1):
            self.assertIsNone(self.one(*sent(3, kzt=300_000)))
            self.assertIsNone(self.one(*sent(4, kzt=250_000)))  # ровно порог
            self.assertIsNotNone(self.one(*sent(3, kzt=400_000)))

    def test_currency_is_converted(self):
        def found(usd):
            rows = [f"{n},2026-11-01 1{n}:00:00,X,R,{usd},USD" for n in range(3)]
            table, *_ = load_csv("\n".join(["tx_id,timestamp,from_account,to_account,amount,currency", *rows]).encode())
            return find_structuring(table)
        self.assertEqual(found(1_700)[0]["facts"]["amounts_kzt"], [850_000] * 3)
        self.assertEqual(found(900), [])

    def test_receiver_needs_different_senders(self):
        result = self.one(*[(n, f"S{n}", "X", 900_000) for n in range(3)])
        self.assertEqual((result["account"], result["facts"]["direction"], result["reason_key"]),
                         ("X", "in", "rule.structuring.in"))
        self.assertEqual([r["account"] for r in find_structuring(transfers(*sent(3)))], ["X"])

    def test_two_senders_are_enough(self):
        rows = [(0, "S1", "X", 900_000), (1, "S1", "X", 900_000), (2, "S2", "X", 900_000)]
        self.assertEqual(self.one(*rows)["facts"]["direction"], "in")

    def test_business_that_does_not_avoid_the_threshold_is_silent(self):
        def clients(*amounts):
            return self.one(*[(n * 5, f"S{n}", "X", kzt) for n, kzt in enumerate(amounts)])
        self.assertIsNone(clients(850_000, 900_000, 950_000, 990_000, 1_000_000, 1_400_000))  # половина от числа в полосе
        self.assertIsNotNone(clients(850_000, 900_000, 950_000, 990_000, 1_400_000))
        self.assertIsNotNone(clients(*[900_000] * 5, 1_000_000, 1_400_000))  # два из пяти: ещё мало
        # Долгий сбор ниже порога постоянством не оправдать
        self.assertIsNotNone(clients(*[900_000] * 60))
        # Крупные исходящие ничего не говорят о том, как счёт получает
        self.assertIsNotNone(self.one(*[(n, f"S{n}", "X", 900_000) for n in range(3)], (90, "X", "R", 2_000_000), (91, "X", "R", 2_000_000)))

    def test_all_episodes_are_counted(self):
        facts = self.one(*sent(3), *sent(4, start=10 * DAY), *sent(2, start=20 * DAY))["facts"]
        self.assertEqual((facts["count"], facts["episodes"], facts["episodes_million"]), (4, 2, "6,3"))
        month = self.one(*sent(30, hours_between=DAY))["facts"]
        self.assertEqual((month["count"], month["episodes"], month["episodes_million"]), (3, 10, "27"))

    def test_salary_does_not_hide_structuring_in_another_week(self):
        result = self.one(*payday(0), *payday(15), *sent(3, 1, start=8 * DAY))
        self.assertEqual((result["facts"]["count"], result["facts"]["episodes"]), (3, 1))

    def test_newcomers_do_not_break_a_payday(self):
        # Восьмерым платили и раньше, двое новые. Кусок того же дня из новичков отдельно не проверяем.
        self.assertIsNone(self.one(*payday(0, staff="ABCDEFGH"), *payday(15, staff="ABCDEFGHIJ")))

    def test_larger_total_wins_when_windows_are_equal(self):
        self.assertEqual(self.one(*sent(3), *sent(3, kzt=950_000, start=10 * DAY))["tx_ids"], ["T4", "T5", "T6"])

    def test_strongest_accounts_go_first(self):
        weak, strong = [(n, "A", "R", 900_000) for n in range(3)], [(n, "B", "R2", 900_000) for n in range(6)]
        self.assertEqual([r["account"] for r in find_structuring(transfers(*weak, *strong))], ["B", "A"])

    def test_senders_are_counted_inside_the_window(self):
        rows = [(n, "S", "X", 900_000) for n in range(4)] + [(10 * DAY + n, f"S{n}", "X", 900_000) for n in range(3)]
        found = {r["account"]: r["tx_ids"] for r in find_structuring(transfers(*rows))}
        self.assertEqual(found["X"], ["T5", "T6", "T7"])

    def test_strongest_direction_wins(self):
        came = [(n, f"S{n}", "X", 900_000) for n in range(3)]
        self.assertEqual(self.one(*came, *sent(3, 1, start=5))["facts"]["direction"], "out")
        self.assertEqual(self.one(*came, *sent(3, 13, start=5))["facts"]["direction"], "in")
        # Сила одинаковая, но входящих больше
        many = [(n, f"S{n}", "X", 900_000) for n in range(8)]
        self.assertEqual(self.one(*many, *sent(6, 1, start=10))["facts"]["direction"], "in")

    def test_regular_salaries_are_silent(self):
        self.assertIsNone(self.one(*payday(4), *payday(19)))
        self.assertIsNone(self.one(*payday(4), *payday(19, kzt=990_000)))
        self.assertIsNone(self.one(*payday(4), *payday(19, kzt=1_020_000)))  # премия 20%, выше полосы

    def test_repeats_more_often_than_weekly_are_not_a_salary(self):
        def every(days):
            return [row for n in range(6) for row in payday(n * days, staff="ABC")]
        self.assertIsNotNone(self.one(*every(3)))  # повтор через 9 дней тоже есть, но и через 3 дня
        self.assertIsNotNone(self.one(*every(6)))
        self.assertIsNone(self.one(*every(7)))
        # Повтор мельче полосы, чтобы выдать схему за зарплату
        self.assertIsNotNone(self.one(*payday(0), *payday(4, kzt=700_000), *payday(15)))

    def test_weekly_salary_paid_at_different_hours_is_silent(self):
        evening = [(hour + 7, *rest) for hour, *rest in payday(0)]
        self.assertIsNone(self.one(*evening, *payday(7)))  # 6 дней и 17 часов, но дата через неделю

    def test_one_extra_payment_does_not_break_a_salary(self):
        self.assertIsNone(self.one(*payday(0), (4 * DAY, "X", "A", 850_000), *payday(15)))

    def test_single_payday_in_file_fires(self):
        self.assertEqual(self.one(*payday(4))["strength"], 1.0)

    def test_single_payday_with_different_salaries_is_silent(self):
        def day(band, other, kzt=300_000):
            """В один день band переводов по 850 тыс. и other по kzt, каждому получателю по одному."""
            return self.one(*[(n / 60, "X", f"R{n}", 850_000 if n < band else kzt) for n in range(band + other)])
        self.assertIsNone(day(3, 4))
        self.assertIsNotNone(day(3, 3))  # в полосе половина: на зарплату не похоже
        self.assertIsNone(day(3, 4, kzt=100_000))
        self.assertIsNotNone(day(3, 40, kzt=99_999))  # мелкие покупки схему не прячут
        self.assertIsNone(day(3, 4, kzt=1_200_000))  # зарплаты бывают и выше порога

    def test_one_receiver_is_not_a_payday(self):
        others = [(n / 60, "X", f"E{n}", 300_000) for n in range(10)]
        self.assertIsNotNone(self.one(*sent(3, 1), *others))

    def test_payday_needs_different_receivers(self):
        drops = [(n / 60, "X", f"D{n}", 900_000) for n in range(3)]
        self.assertIsNotNone(self.one(*drops, *[(1 + n / 60, "X", "E", 300_000) for n in range(10)]))  # прикрытие одним счётом

    def test_other_days_do_not_make_a_payday(self):
        drops = [(n, "X", f"D{n}", 900_000) for n in range(4)]
        self.assertIsNotNone(self.one(*drops, *[(5 * DAY + n, "X", f"E{n}", 300_000) for n in range(10)]))

    def test_weekly_structuring_to_one_receiver_is_not_a_salary(self):
        self.assertIsNotNone(self.one(*[row for week in range(4) for row in sent(3, start=week * 7 * DAY)]))

    def test_dates_without_time(self):
        facts = self.one(*sent(3, hours_between=DAY))["facts"]
        self.assertEqual((facts["window_hours"], facts["days"]), (None, 3))

    def test_order_of_rows_does_not_matter(self):
        table = transfers(*sent(4, 10))
        self.assertEqual(find_structuring(table.iloc[[2, 0, 3, 1]]), find_structuring(table))

    def test_empty_band(self):
        self.assertEqual(find_structuring(transfers((0, "A", "B", 5))), [])

    def test_reasons_are_filled_in_both_languages(self):
        found = [self.one(*sent(3)), self.one(*[(n, f"S{n}", "X", 900_000) for n in range(3)])]
        for language in ("ru", "kz"):
            texts = json.loads((I18N / f"{language}.json").read_text(encoding="utf-8"))
            for result in found:
                with self.subTest(language=language, key=result["reason_key"]):
                    text = texts[result["reason_key"]].format(**result["facts"])
                    self.assertIn(" 900 ", text)
                    self.assertIn("2,7", text)


class StructuringDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            cls.hidden = [row for row in csv.DictReader(f) if row["scheme"] == "structuring"]

    def test_demo_has_honest_payments_just_below_the_threshold(self):
        # Без них demo.csv не проверяет ложные тревоги
        honest = self.table[self.table["amount_kzt"].between(800_000, 999_999) & ~self.table["tx_id"].isin(
            [row["tx_id"] for row in self.hidden])]
        self.assertGreater(len(honest), 30)
        with mock.patch("backend.rules.structuring.STRUCT_ABOVE_SHARE", 99):
            self.assertGreater(len(find_structuring(self.table)), 1)

    def test_only_hidden_scheme_is_found(self):
        # Значит, честные магазин и фирма получают 0 баллов
        (result,) = find_structuring(self.table)
        self.assertEqual((result["account"], result["points"]), (self.hidden[0]["main_account"], 25))
        self.assertEqual(result["tx_ids"], [row["tx_id"] for row in self.hidden])

    def test_speed(self):
        big = pd.concat([self.table.assign(**{c: self.table[c] + f"-{n}" for c in ("tx_id", "from_account", "to_account")})
                         for n in range(5)], ignore_index=True)
        # Худшие случаи: все суммы в полосе; все переводы идут между двумя счетами
        crowded = self.table.assign(amount_kzt=900_000.0)
        for name, table, count in (("демо", self.table, 1), ("большой", big, 5), ("всё в полосе", crowded, None),
                                   ("одна пара", crowded.assign(from_account="A", to_account="B"), 1)):
            began = time.perf_counter()
            found = find_structuring(table)
            seconds = time.perf_counter() - began
            if count is not None:
                self.assertEqual(len(found), count)
            print(f"\nдробление, {name}, {len(table)} строк: {seconds:.2f} с")
            self.assertLess(seconds, 10)


class StructuringAttackTest(unittest.TestCase):
    def test_files_built_to_be_slow(self):
        # 8 000–24 000 строк: раньше время росло как квадрат числа строк, и 60 000 строк вешали сервер
        start = 200 * 3 * DAY
        shapes = {
            "много эпизодов, получатели разные": [(k * 3 * DAY + n, "X", f"R{k}-{n}", 900_000) for k in range(4_000) for n in range(3)],
            "много эпизодов, получатели те же": [(k * 3 * DAY + n, "X", f"R{n}", 900_000) for k in range(4_000) for n in range(3)],
            "много мелких переводов тем же людям": [(n / 100, "X", "R0", 5_000 + n) for n in range(6_000)]
            + [(start + k * 3 * DAY + n, "X", f"R{n}", 900_000) for k in range(2_000) for n in range(3)],
            "всё от одного отправителя": [(n / 20_000, "X", "R", 900_000) for n in range(23_999)] + [(start, "Y", "R", 900_000)],
        }
        for name, rows in shapes.items():
            table = transfers(*rows)
            began = time.perf_counter()
            find_structuring(table)
            with self.subTest(name):
                self.assertLess(time.perf_counter() - began, 3)


if __name__ == "__main__":
    unittest.main()
