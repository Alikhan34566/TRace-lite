"""Запуск из корня проекта: python -m unittest tests.test_trail"""
import json
import unittest
from unittest import mock
from collections import Counter
from pathlib import Path

from backend.graph import build_graph
from backend.loader import load_csv
from backend.scoring import run_rules, score_accounts
from backend.trail import find_evidence, trail

DEMO = Path(__file__).resolve().parent.parent / "data" / "demo.csv"
HEADER = "tx_id,timestamp,from_account,to_account,amount"


def scored(data):
    table, _, _ = load_csv(data)
    graph = build_graph(table)
    return table, graph, score_accounts(table, graph, run_rules(table, graph))


def rows(*lines):
    return "\n".join([HEADER, *lines]).encode()


def fake_card(rule, tx_ids, **facts):
    return {"reasons": [{"rule": rule, "facts": facts, "tx_ids": tx_ids}], "score": 50}


class DemoTrailTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = scored(DEMO.read_bytes())

    def trail(self, account):
        found = trail(*self.data, account)
        self.assertEqual(found["nodes"][0]["account"], account)
        self.roles = {node["account"]: node["role"] for node in found["nodes"]}
        json.dumps(found)  # числа numpy в ответ сервера не проходят
        return found

    def test_ring_is_numbered_in_order(self):
        found = self.trail("ACC72141")
        steps = {edge["step"]: (edge["from"], edge["to"]) for edge in found["edges"] if edge["step"]}
        ring = ["ACC16545", "ACC30496", "ACC39364", "ACC72141", "ACC29257"]
        self.assertEqual(steps, {n + 1: (ring[n], ring[(n + 1) % 5]) for n in range(5)})
        self.assertEqual([self.roles[name] for name in ring], ["source"] + ["transit"] * 4)
        self.assertEqual((len(found["nodes"]), found["hidden_accounts"]), (10, 0))
        self.assertEqual({node["account"]: node["score"] for node in found["nodes"]}["ACC72141"], 94)

    def test_drop_collects_then_hands_out(self):
        found = self.trail("ACC79130")
        self.assertEqual(Counter(self.roles.values()), {"victim": 25, "transit": 1, "receiver": 5})
        self.assertEqual(self.roles["ACC79130"], "transit")
        for edge in found["edges"]:
            self.assertEqual(edge["step"], 1 if edge["to"] == "ACC79130" else 2)
        self.assertEqual(sum(edge["count"] for edge in found["edges"]), 34)

    def test_ring_steps_for_the_caption(self):
        steps = self.trail("ACC72141")["steps"]
        ring = ["ACC16545", "ACC30496", "ACC39364", "ACC72141", "ACC29257"]
        self.assertEqual([(one["step"], one["from"], one["to"]) for one in steps], [(n + 1, ring[n], ring[(n + 1) % 5]) for n in range(5)])
        self.assertEqual([one["amount_kzt"] for one in steps], [3000000, 2950600, 2878043, 2848983, 2772265])
        self.assertEqual([one.get("hours") for one in steps], [None, 7.8, 7.067, 6.017, 8.65])
        self.assertEqual([one.get("loop_hours") for one in steps], [None] * 4 + [29.533])

    def test_drop_steps_for_the_caption(self):
        self.assertEqual(self.trail("ACC79130")["steps"], [
            {"step": 1, "senders": 25, "to": "ACC79130", "amount_kzt": 2618000},
            {"step": 2, "from": "ACC79130", "receivers": 5, "amount_kzt": 2487100, "hours": 1.721}])

    def test_no_steps_without_numbers_on_arrows(self):
        for account in [*list(self.data[2])[:60], "ACC96277"]:
            found = self.trail(account)
            self.assertEqual({one["step"] for one in found["steps"]}, {edge["step"] for edge in found["edges"]} - {None}, account)
        self.assertEqual(self.trail("ACC28017")["steps"], [])

    def test_one_way_schemes(self):
        self.trail("ACC69617")
        self.assertEqual(self.roles["ACC69617"], "source")
        self.assertIn("receiver", self.roles.values())
        found = self.trail("ACC28017")
        self.assertEqual(self.roles, {"ACC28017": "source", "ACC23087": "receiver"})
        [edge] = found["edges"]
        self.assertEqual((edge["count"], edge["total_kzt"], len(edge["transfers"]), edge["step"]), (9, 8_020_000, 9, None))
        self.assertEqual(set(edge["transfers"][0]), {"tx_id", "timestamp", "amount", "currency"})
        self.assertEqual(edge["transfers"], sorted(edge["transfers"], key=lambda one: one["timestamp"]))
        self.trail("ACC72648")
        self.assertEqual(self.roles.pop("ACC72648"), "receiver")
        self.assertEqual(set(self.roles.values()), {"victim"})

    def test_quiet_account_shows_biggest_neighbors(self):
        found = self.trail("ACC96277")
        self.assertEqual(set(self.roles.values()), {"normal"})
        self.assertEqual(len(found["nodes"]), 11)
        self.assertTrue(all(edge["step"] is None and "ACC96277" in (edge["from"], edge["to"]) for edge in found["edges"]))

    def test_every_account_has_a_trail(self):
        for account in list(self.data[2])[:60]:
            self.trail(account)


class SmallTrailTest(unittest.TestCase):
    def trail(self, data, account, card):
        table, graph, cards = scored(data)
        return trail(table, graph, {**cards, account: {**cards[account], **card}}, account)

    def test_incoming_structuring(self):
        data = rows("1,2026-11-01,A,B,900000", "2,2026-11-01,C,B,900000")
        found = self.trail(data, "B", fake_card("structuring", ["1", "2"], direction="in"))
        self.assertEqual({node["account"]: node["role"] for node in found["nodes"]}, {"A": "source", "B": "receiver", "C": "source"})

    def test_ring_numbers_are_not_mixed_with_collecting(self):
        data = rows("1,2026-11-01,A,B,9", "2,2026-11-02,B,C,9", "3,2026-11-03,C,A,9", "4,2026-11-03,X,B,9")
        card = {"score": 50, "reasons": [*fake_card("ring", ["1", "2", "3"], cycle=["A", "B", "C"])["reasons"],
                                         *fake_card("fan", ["4"], type="gather_scatter")["reasons"]]}
        steps = {(edge["from"], edge["to"]): edge["step"] for edge in self.trail(data, "B", card)["edges"]}
        self.assertEqual(steps, {("A", "B"): 1, ("B", "C"): 2, ("C", "A"): 3, ("X", "B"): None})

    def test_fast_ring_keeps_its_minutes(self):
        # Экран пишет часы и минуты, поэтому округлять до 0,1 ч нельзя: две минуты стали бы нулём
        data = rows("1,2026-11-01 10:00:00,A,B,900000", "2,2026-11-01 10:02:00,B,C,900000", "3,2026-11-01 10:04:00,C,A,900000")
        steps = self.trail(data, "A", fake_card("ring", ["1", "2", "3"], cycle=["A", "B", "C"]))["steps"]
        self.assertEqual(([one.get("hours") for one in steps], steps[-1]["loop_hours"]), ([None, 0.033, 0.033], 0.067))

    def test_dates_only_have_no_hours(self):
        data = rows("1,2026-11-01,A,B,900000", "2,2026-11-02,B,C,900000", "3,2026-11-03,C,A,900000")
        table, graph, cards = scored(data)
        steps = trail(table, graph, cards, "B")["steps"]
        self.assertEqual(len(steps), 3)
        self.assertNotIn("hours", json.dumps(steps))

    def test_huge_trail_is_cut_and_counted(self):
        ids = [str(n) for n in range(300)]
        data = rows(*(f"{n},2026-11-01 10:00:00,S{n},A,{n + 1}" for n in ids for n in [int(n)]))
        found = self.trail(data, "A", fake_card("fan", ids, type="fan_in"))
        self.assertEqual((len(found["nodes"]), found["hidden_accounts"], len(found["edges"])), (200, 101, 199))
        self.assertIn("S299", [node["account"] for node in found["nodes"]])  # остаются самые крупные
        self.assertNotIn("S0", [node["account"] for node in found["nodes"]])
        data = rows(*(f"{n},2026-11-01 10:00:00,B,A,10" for n in ids))
        [edge] = self.trail(data, "A", fake_card("structuring", ids, direction="in"))["edges"]
        self.assertEqual((len(edge["transfers"]), edge["count"], edge["total_kzt"]), (200, 300, 3000))

    def test_money_is_shown_in_its_currency(self):
        data = b"tx_id,timestamp,from_account,to_account,amount,currency\n1,2026-11-01 10:00:00,A,B,10.5,USD"
        [edge] = trail(*scored(data), "A")["edges"]
        self.assertEqual(edge["total_kzt"], 5250)
        self.assertEqual(edge["transfers"], [{"tx_id": "1", "timestamp": "2026-11-01 10:00:00", "amount": 10.5, "currency": "USD"}])


class EvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, cls.graph, cls.cards = scored(DEMO.read_bytes())
        cls.by_id = cls.table.set_index("tx_id")

    def evidence(self, account):
        found = find_evidence(self.table, self.cards[account]["reasons"], account)
        json.dumps(found)
        for one in found:
            self.assertEqual(len(one["tx_ids"]), len(set(one["tx_ids"])))
            self.assertEqual([transfer["tx_id"] for transfer in one["transfers"]], one["tx_ids"])
            self.assertTrue(self.by_id.loc[one["tx_ids"], "timestamp"].is_monotonic_increasing)
        return found

    def test_steps_have_their_own_transfers(self):
        for account in ("ACC72141", "ACC16545", "ACC79130"):
            steps, found = trail(self.table, self.graph, self.cards, account)["steps"], self.evidence(account)
            self.assertEqual([one["step"] for one in found], [step["step"] for step in steps])
            for step, one in zip(steps, found):
                rows_of = self.by_id.loc[one["tx_ids"]]
                self.assertEqual(round(rows_of["amount_kzt"].sum()), step["amount_kzt"])
                for side, many in (("from", "senders"), ("to", "receivers")):
                    names = set(rows_of[f"{side}_account"])
                    if side in step:
                        self.assertEqual(names, {step[side]})
                    else:
                        self.assertEqual(len(names), step[many])

    def test_no_steps_means_transfers_of_the_reasons(self):
        # У ACC28017 есть ещё нижняя граница, у ACC69617 бонус: переводов у них нет, строк тоже
        self.assertEqual([(one["rule"], len(one["tx_ids"])) for one in self.evidence("ACC28017")], [("structuring", 9)])
        self.assertEqual({one["rule"] for one in self.evidence("ACC69617")}, {"spike", "fan"})
        self.assertEqual([one["rule"] for one in self.evidence("ACC71483")], ["propagation"])
        self.assertEqual(self.evidence("ACC96277"), [])

    def test_order_repeats_and_strange_numbers(self):
        table, *_ = load_csv(rows("late,2026-11-03 10:00:00,A,B,10", "early,2026-11-01 10:00:00,A,B,10"))
        reasons = fake_card("spike", ["late", "early", "late", "nothing"])["reasons"]
        found, = find_evidence(table, reasons, "A")
        self.assertEqual((found["rule"], found["tx_ids"], [one["tx_id"] for one in found["transfers"]]), ("spike", ["early", "late"], ["early", "late"]))

    def test_big_steps_come_whole(self):
        # Граф показывает до 200 переводов на стрелку, а «Основание» все; предел только от огромных ответов
        table, *_ = load_csv(rows(*(f"T{n},2026-11-01 10:{n // 60:02}:{n % 60:02},A,B,10" for n in range(300))))
        reasons = fake_card("spike", list(table["tx_id"]))["reasons"]
        self.assertEqual(len(find_evidence(table, reasons, "A")[0]["transfers"]), 300)
        with mock.patch("backend.trail.EVIDENCE_MAX_TRANSFERS", 5):
            found, = find_evidence(table, reasons, "A")
        self.assertEqual((len(found["tx_ids"]), len(found["transfers"])), (300, 5))


if __name__ == "__main__":
    unittest.main()
