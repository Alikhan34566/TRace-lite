"""Запуск из корня проекта: python -m unittest tests.test_scoring"""
import csv
import json
import time
import unittest
from unittest import mock

import pandas as pd

from backend.graph import build_graph
from backend.loader import load_csv
from backend.scoring import level, run_rules, score_accounts
from tests.test_transit import DATA, transfers


def cards(points, *rows, hubs=(), facts=None):
    """points: счёт -> {правило: баллы}. Правила не запускаем, проверяем только сложение."""
    table = transfers(*(rows or [(0, account, "OTHER", 1_000) for account in points]))
    graph = build_graph(table)
    for account in hubs:
        graph.nodes[account]["is_hub"] = True
    results = {}
    for account, rules in points.items():
        for rule, value in rules.items():
            results.setdefault(rule, []).append({"account": account, "rule": rule, "points": value,
                                                 "reason_key": f"rule.{rule}.reason", "facts": facts or {}, "tx_ids": ["T1"]})
    return score_accounts(table, graph, results)


class SumTest(unittest.TestCase):
    def score(self, **rules):
        return cards({"X": rules})["X"]["score"]

    def bonus(self, **rules):
        return [(r["points"], r["facts"]["groups"]) for r in cards({"X": rules})["X"]["reasons"] if r["rule"] == "bonus"]

    def test_points_are_added_and_cut_at_100(self):
        self.assertEqual(self.score(transit=20, fan=11), 31)
        self.assertEqual(self.score(transit=30, fan=20, ring=35, structuring=25, spike=15, account_age=10), 100)

    def test_bonus_is_for_groups_not_rules(self):
        self.assertEqual(self.bonus(transit=20), [])
        self.assertEqual(self.bonus(transit=20, fan=10), [])
        self.assertEqual(self.bonus(ring=35, transit=20), [(20, ["movement", "structure"])])
        self.assertEqual(self.bonus(ring=5, transit=5, fan=5), [(20, ["movement", "structure"])])
        self.assertEqual(self.bonus(ring=5, transit=5, structuring=5), [(40, ["movement", "structure", "amounts"])])

    def test_weak_signals_alone_give_no_bonus(self):
        self.assertEqual(self.bonus(account_age=10, spike=15), [])
        self.assertEqual(self.score(account_age=10, spike=15), 25)

    def test_clear_structuring_alone_is_yellow(self):
        card = cards({"X": {"structuring": 25}})["X"]
        self.assertEqual((card["score"], card["level"]), (40, "yellow"))
        self.assertEqual(card["reasons"][1], {"rule": "floor", "points": 15, "reason_key": "rule.floor.structuring",
                                              "facts": {"min_score": 40, "senders": None}, "tx_ids": []})
        self.assertEqual(self.score(structuring=24.9), 25)  # меньше 6 переводов: ещё не явное

    def test_new_account_with_many_senders_is_yellow(self):
        def found(senders):
            return cards({"X": {"account_age": 6.6}}, facts={"senders": senders})["X"]
        self.assertEqual((found(9)["score"], len(found(9)["reasons"])), (7, 1))
        self.assertEqual((found(10)["score"], found(10)["reasons"][0]["points"]), (40, 33.4))
        self.assertEqual(found(10)["reasons"][0]["reason_key"], "rule.floor.account_age")

    def test_clear_drop_is_red_without_other_signals(self):
        def found(kind="gather_scatter", **rules):
            return cards({"X": rules}, facts={"type": kind, "senders": 25, "receivers": 5})["X"]
        card = found(transit=29.2, fan=11.7)
        self.assertEqual((card["score"], card["level"]), (70, "red"))
        self.assertEqual(card["reasons"][1], {
            "rule": "floor", "points": 29.1, "reason_key": "rule.floor.drop",
            "facts": {"min_score": 70, "senders": 25, "receivers": 5}, "tx_ids": []})
        # Транзит от 22,5 балла сильный: ушло 90% и больше
        self.assertEqual(found(transit=22.5, fan=10)["score"], 70)
        self.assertEqual(found(transit=22.4, fan=10)["score"], 32)
        self.assertEqual(found(kind="fan_in", transit=30, fan=10)["score"], 40)
        self.assertEqual(found(transit=30)["score"], 30)
        # Явный дроп важнее границы 40 за дробление и не портит оценку выше 70
        self.assertEqual(found(transit=25, fan=10, structuring=25)["score"], 80)
        self.assertNotIn("floor", [r["rule"] for r in found(transit=25, fan=10, structuring=25)["reasons"]])

    def test_floor_is_not_added_to_a_high_score(self):
        card = cards({"X": {"structuring": 25, "ring": 21}})["X"]
        self.assertEqual((card["score"], [r["rule"] for r in card["reasons"]]), (66, ["structuring", "ring", "bonus"]))

    def test_levels(self):
        self.assertEqual([level(n) for n in (0, 39, 40, 69, 70, 100)], ["green", "green", "yellow", "yellow", "red", "red"])

    def test_score_is_rounded_before_the_level(self):
        for points, score, name in ((39.4, 39, "green"), (39.5, 40, "yellow"), (69.4, 69, "yellow"), (69.5, 70, "red"), (70.5, 71, "red")):
            with self.subTest(points=points):
                card = cards({"X": {"transit": points}})["X"]
                self.assertEqual((card["score"], card["level"]), (score, name))

    def test_card(self):
        card = cards({"X": {"transit": 12.5, "ring": 31}}, (1, "A", "X", 5_000), (30, "X", "B", 3_000), (31, "X", "A", 1_000))["X"]
        self.assertEqual(card, {
            "account": "X", "score": 64, "level": "yellow",
            "reasons": [
                {"rule": "ring", "points": 31, "reason_key": "rule.ring.reason", "facts": {}, "tx_ids": ["T1"]},
                {"rule": "bonus", "points": 20, "reason_key": "rule.bonus.reason",
                 "facts": {"groups": ["movement", "structure"]}, "tx_ids": []},
                {"rule": "transit", "points": 12.5, "reason_key": "rule.transit.reason", "facts": {}, "tx_ids": ["T1"]},
            ],
            "summary": {"in_kzt": 5_000, "out_kzt": 4_000, "counterparties": 2, "first_seen": "2026-11-01",
                        "last_seen": "2026-11-02", "tx_count": 3},
        })
        json.dumps(card)

    def test_highest_scores_go_first(self):
        found = cards({"A": {"transit": 10}, "B": {"transit": 30}, "C": {"transit": 30}})
        self.assertEqual(list(found), ["B", "C", "A", "OTHER"])

    def test_account_without_reasons_has_a_card(self):
        card = cards({"X": {"ring": 35}})["OTHER"]
        self.assertEqual((card["score"], card["level"], card["reasons"]), (0, "green", []))


class PropagationTest(unittest.TestCase):
    def passed(self, share, source=80, own=None, hubs=()):
        """Источник S дал счёту X долю share всех входящих."""
        points = {"S": {"transit": source}, **({"X": own} if own else {})}
        return cards(points, (0, "V", "S", 1_000), (1, "S", "X", share * 1_000), (2, "Z", "X", (1 - share) * 1_000),
                     (3, "X", "Y", 1_000), hubs=hubs)

    def test_receiver_gets_risk_by_share(self):
        self.assertEqual(self.passed(0.3)["X"]["score"], 0)
        self.assertEqual(self.passed(0.49)["X"]["score"], 0)
        self.assertEqual(self.passed(0.5)["X"]["score"], 8)
        result = self.passed(0.6)["X"]
        self.assertEqual(result["score"], 9)
        self.assertEqual(result["reasons"], [
            {"rule": "propagation", "points": 9.0, "reason_key": "rule.propagation.reason",
             "facts": {"source": "S", "share_in": 0.6, "source_score": 80, "share_percent": 60}, "tx_ids": ["T2"]}])

    def test_sender_gets_nothing(self):
        self.assertEqual(self.passed(0.9)["V"]["reasons"], [])

    def test_only_one_step(self):
        # X получает деньги от S, а Y только от X. X тоже становится красным, но дальше риск не идёт.
        found = self.passed(0.9, own={"ring": 65})
        self.assertEqual((found["X"]["level"], found["Y"]["reasons"]), ("red", []))

    def test_source_must_be_red_before_passing(self):
        self.assertEqual(self.passed(0.9, source=69)["X"]["reasons"], [])
        self.assertNotEqual(self.passed(0.9, source=70)["X"]["reasons"], [])

    def test_hubs_neither_give_nor_get(self):
        self.assertEqual(self.passed(0.9, hubs=["S"])["X"]["reasons"], [])
        self.assertEqual(self.passed(0.9, hubs=["X"])["X"]["reasons"], [])

    def test_risk_does_not_make_a_green_account_red(self):
        self.assertEqual(self.passed(1, own={"transit": 20})["X"]["score"], 35)
        # При нынешних весах до 69 не дойти, поэтому проверяем с большим
        with mock.patch.dict("backend.rules.base.WEIGHTS", propagation=90):
            self.assertEqual(self.passed(1, own={"transit": 20})["X"]["score"], 69)
            self.assertEqual(self.passed(1, own={"transit": 40})["X"]["score"], 100)

    def test_larger_share_wins(self):
        with mock.patch("backend.scoring.PROPAGATION_MIN_SHARE", 0.3):
            for order in ((("S", 600), ("R", 400)), (("R", 400), ("S", 600))):
                found = cards({"S": {"transit": 80}, "R": {"transit": 90}}, *[(n, src, "X", kzt) for n, (src, kzt) in enumerate(order)])
                self.assertEqual([r["facts"]["source"] for r in found["X"]["reasons"]], ["S"])

    def test_two_sources_give_one_reason(self):
        points = {"S": {"transit": 80}, "R": {"transit": 90}}
        reasons = cards(points, (0, "S", "X", 500), (1, "R", "X", 500))["X"]["reasons"]
        self.assertEqual([(r["rule"], r["facts"]["source"]) for r in reasons], [("propagation", "R")])

    def test_red_accounts_strengthen_each_other_up_to_100(self):
        found = cards({"S": {"transit": 80}, "X": {"transit": 95}}, (0, "S", "X", 500), (1, "X", "S", 500))
        self.assertEqual((found["S"]["score"], found["X"]["score"]), (95, 100))

    def test_reason_shows_the_same_source_score_as_its_card(self):
        # S сам получил риск от X: 80 до передачи, 95 после. Баллы X от этого не меняются.
        found = cards({"S": {"transit": 80}, "X": {"transit": 70}}, (0, "S", "X", 500), (1, "X", "S", 500))
        reason = next(r for r in found["X"]["reasons"] if r["rule"] == "propagation")
        self.assertEqual((reason["facts"]["source_score"], reason["points"]), (found["S"]["score"], 15.0))
        self.assertEqual(found["S"]["score"], 95)


class ScoringDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        graph = build_graph(cls.table)
        cls.cards = score_accounts(cls.table, graph, run_rules(cls.table, graph))
        cls.main = {}
        with open(DATA / "answers.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                cls.main.setdefault(row["scheme"], []).append(row["main_account"])

    def test_drop_and_ring_are_red(self):
        self.assertEqual(self.cards[self.main["drop"][0]]["level"], "red")
        # Первый счёт кольца сработал только в одном правиле, поэтому жёлтый
        self.assertEqual([self.cards[account]["level"] for account in self.main["ring"]], ["yellow"] + ["red"] * 4)

    def test_drop_stays_red_when_the_file_starts_during_its_pause(self):
        table = self.table[self.table["timestamp"] >= "2026-11-11"].reset_index(drop=True)
        graph = build_graph(table)
        found = score_accounts(table, graph, run_rules(table, graph))
        self.assertEqual({account for account, card in found.items() if card["level"] == "red"},
                         {self.main["drop"][0], *self.main["ring"][1:]})

    def test_honest_accounts_are_not_red(self):
        red = {account for account, card in self.cards.items() if card["level"] == "red"}
        self.assertEqual(red, {self.main["drop"][0], *self.main["ring"][1:]})
        for scheme in ("structuring", "new_account", "fan_out"):
            self.assertEqual(self.cards[self.main[scheme][0]]["level"], "yellow")
        for scheme in ("honest_shop", "honest_salary", "honest_car_sale"):
            self.assertEqual(self.cards[self.main[scheme][0]]["level"], "green")

    def test_firms_with_one_big_payday_are_not_red(self):
        # Одна зарплата в файле, 225 тыс. - 1 млн: веер, рост и дробление видели в ней сразу три признака
        table = self.table
        salary = table["channel"] == "salary"
        table = table.assign(amount_kzt=table["amount_kzt"].where(~salary, table["amount_kzt"] * 3))
        table = table[~salary | (table["timestamp"] > "2026-11-20")].reset_index(drop=True)
        graph = build_graph(table)
        found = score_accounts(table, graph, run_rules(table, graph))
        firms = set(table[table["channel"] == "salary"]["from_account"])
        self.assertEqual(len(firms), 11)
        self.assertEqual([account for account in firms if found[account]["level"] == "red"], [])
        self.assertEqual(found[self.main["drop"][0]]["level"], "red")

    def test_one_wrong_year_does_not_change_scores(self):
        # Опечатка в годе у двух строк: раньше вся остальная таблица становилась «новой», а недели сдвигались
        def scores(table):
            graph = build_graph(table)
            return {account: card["score"] for account, card in score_accounts(table, graph, run_rules(table, graph)).items()}
        extra = pd.DataFrame([{**self.table.iloc[0], "tx_id": f"E{year}", "from_account": "Q1", "to_account": "Q2",
                               "timestamp": pd.Timestamp(f"{year}-11-01 12:00")} for year in (2016, 2036)])
        found = scores(pd.concat([self.table, extra], ignore_index=True))
        self.assertEqual({a: s for a, s in found.items() if a not in ("Q1", "Q2")},
                         {account: card["score"] for account, card in self.cards.items()})

    def test_every_account_has_a_card(self):
        self.assertEqual(set(self.cards), {*self.table["from_account"], *self.table["to_account"]})

    def test_speed_of_the_whole_run(self):
        text = (DATA / "demo.csv").read_text(encoding="utf-8")
        header, *lines = text.splitlines()
        copies = [",".join([f"{c[0]}-{n}", c[1], f"{c[2]}-{n}", f"{c[3]}-{n}", *c[4:]])
                  for n in range(5) for c in (line.split(",") for line in lines)]
        for count in (len(lines), 50_000):  # больше 50 000 строк не принимаем
            data = "\n".join([header, *copies[:count]]).encode()
            began = time.perf_counter()
            table, *_ = load_csv(data)
            graph = build_graph(table)
            score_accounts(table, graph, run_rules(table, graph))
            seconds = time.perf_counter() - began
            print(f"\nполный прогон, {count} строк: {seconds:.2f} с")
            self.assertLess(seconds, 10)


if __name__ == "__main__":
    unittest.main()
