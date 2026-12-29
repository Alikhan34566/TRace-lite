"""Цепочка и возраст счёта. Запуск из корня проекта: python -m unittest tests.test_chain"""
import json
import time
import unittest

from backend.explain import build_facts, template
from backend.graph import build_graph
from backend.loader import load_csv
from backend.rules.account_age import find_account_age
from backend.rules.chain import find_chain
from backend.rules.fan import find_fan
from backend.rules.transit import find_transit
from backend.scoring import run_rules, score_accounts
from backend.trail import find_evidence, trail
from tests.test_transit import DATA, transfers


def line(accounts, kzt=500_000, step=0.5, keep=0.96, start=0):
    """Деньги идут по счетам подряд, на каждом шаге остаётся доля keep."""
    return [(start + n * step, src, dst, kzt * keep ** n) for n, (src, dst) in enumerate(zip(accounts, accounts[1:]))]


def chains(*rows, rings=()):
    table = transfers(*rows)
    return find_chain(table, build_graph(table), rings)


def aged(ages, *rows):
    table = transfers(*rows)
    table["sender_account_age_days"] = table["from_account"].map(ages).astype(float)
    return table


def cards_of(table):
    graph = build_graph(table)
    return graph, score_accounts(table, graph, run_rules(table, graph))


class ChainTest(unittest.TestCase):
    def test_result_format(self):
        found = chains(*line("ABCDE"), (9, "E", "SHOP", 5_000))
        self.assertEqual([r["account"] for r in found], ["B", "C", "D", "E"])  # первый отправитель может быть пострадавшим
        self.assertEqual(found[0], {
            "account": "B", "rule": "chain", "points": 40, "max_points": 40, "strength": 1, "reason_key": "rule.chain.reason",
            "facts": {"accounts": ["A", "B", "C", "D", "E"], "length": 5, "span_hours": 1.5, "start_kzt": 500_000,
                      "end_kzt": 442_368, "retained_share": 0.885, "retained_percent": 88},
            "tx_ids": ["T1", "T2", "T3", "T4"]})
        json.dumps(found)

    def test_borders(self):
        self.assertEqual(chains(*line("ABC")), [])  # два перевода подряд ещё не цепочка
        self.assertEqual(chains(*line("ABCD"))[0]["strength"], 0.75)
        self.assertTrue(chains(*line("ABCD", step=6)))
        self.assertEqual(chains(*line("ABCD", step=6.1)), [])
        self.assertTrue(chains(*line("ABCD", keep=0.86)))
        self.assertEqual(chains(*line("ABCD", keep=0.84)), [])
        self.assertEqual(chains(*line("ABCD", keep=1.1)), [])  # дальше ушло больше, чем пришло
        self.assertEqual(chains(*line("ABCD", kzt=205_000)), [])  # последний перевод меньше 200 000

    def test_other_transfers_do_not_hide_the_chain(self):
        noise = [(0.1, "B", "SHOP", 3_000), (0.2, "B", "X", 250_000), (0.6, "Q", "C", 900_000)]
        self.assertEqual({r["account"] for r in chains(*line("ABCDE"), *noise)}, set("BCDE"))

    def test_ring_is_not_counted_twice(self):
        table = transfers(*line("ABCD"), (2, "D", "A", 430_000))
        results = run_rules(table, build_graph(table))
        self.assertEqual((len(results["ring"]), results["chain"]), (4, []))

    def test_dates_without_time_and_empty_table(self):
        self.assertEqual(chains(*line("ABCDE", step=0)), [])
        self.assertEqual(chains(*line("ABCDE", step=24)), [])
        self.assertEqual(chains((0, "A", "B", 5)), [])

    def test_long_chain_is_cut(self):
        names = [f"N{n}" for n in range(40)]
        self.assertLessEqual(max(r["facts"]["length"] for r in chains(*line(names, kzt=9_000_000, keep=1))), 11)

    def test_heavy_file_is_fast(self):
        rows = [(n / 5000, "S" if n % 2 else "X", "X" if n % 2 else f"R{n % 90}", 300_000 + n) for n in range(30_000)]
        table = transfers(*rows)
        graph = build_graph(table)
        started = time.perf_counter()
        find_chain(table, graph)
        self.assertLess(time.perf_counter() - started, 10)

    def test_demo_has_no_chains(self):
        table, *_ = load_csv((DATA / "demo.csv").read_bytes())
        self.assertEqual(run_rules(table, build_graph(table))["chain"], [])


class AccountAgeColumnTest(unittest.TestCase):
    def test_young_account(self):
        rows = [(0, "A", "X", 600_000), (1, "X", "B", 1_000)]
        found = find_account_age(aged({"A": 900, "X": 12}, *rows))
        self.assertEqual([(r["account"], r["reason_key"], r["strength"]) for r in found], [("X", "rule.account_age.young", 0.75)])
        self.assertEqual(found[0]["facts"], {"type": "young", "age_days": 12, "senders": 1, "amount_kzt": 600_000, "amount_million": "0,6"})
        json.dumps(found)
        self.assertTrue(find_account_age(aged({"X": 30}, *rows)))
        self.assertEqual(find_account_age(aged({"X": 31}, *rows)), [])
        self.assertEqual(find_account_age(aged({"X": 12}, (0, "A", "X", 199_999), (1, "X", "B", 1_000))), [])

    def test_known_old_account_is_not_new(self):
        rows = [(0, "P", "Q", 1_000), (700, "P", "Q", 1_000), (600, "A", "X", 2_000_000), (601, "X", "B", 1_000)]
        self.assertEqual([r["account"] for r in find_account_age(aged({}, *rows))], ["X"])
        self.assertEqual(find_account_age(aged({"X": 900}, *rows)), [])

    def test_young_account_needs_fewer_senders(self):
        rows = [*((n, f"S{n}", "X", 30_000) for n in range(8)), (20, "X", "B", 200_000)]
        self.assertEqual(find_fan(aged({"X": 400}, *rows)), [])
        self.assertEqual(find_fan(aged({"X": 5}, *rows[1:])), [])
        self.assertEqual([r["account"] for r in find_fan(aged({"X": 5}, *rows))], ["X"])
        self.assertGreaterEqual(cards_of(aged({"X": 5}, *rows))[1]["X"]["score"], 40)

    def test_one_incoming_transfer_is_enough_for_young_transit(self):
        rows = [(0, "A", "X", 900_000), (0.2, "X", "B", 400_000), (0.4, "X", "C", 450_000)]
        self.assertEqual(find_transit(aged({"X": 400}, *rows)), [])
        self.assertEqual([r["account"] for r in find_transit(aged({"X": 26}, *rows))], ["X"])

    def test_chain_and_transit_do_not_repeat_each_other(self):
        rules = [r["rule"] for r in cards_of(aged(dict.fromkeys("BCD", 10), *line("ABCDE")))[1]["C"]["reasons"]]
        self.assertEqual(sorted(rules), ["account_age", "bonus", "chain"])

    def test_bad_age_does_not_skip_the_row(self):
        head = b"tx_id,timestamp,from_account,to_account,amount,sender_account_age_days\n"
        table, report, _ = load_csv(head + b"1,2026-11-01,A,B,5,7\n2,2026-11-01,A,B,5,abc\n3,2026-11-01,A,B,5,-4\n4,2026-11-01,A,B,5,\n")
        self.assertEqual((report["accepted"], table["sender_account_age_days"].count()), (4, 1))


class ChainOnScreenTest(unittest.TestCase):
    def setUp(self):
        self.table = transfers(*line([f"ACC1000{n}" for n in range(5)])).assign(currency="KZT")
        self.table["amount"] = self.table["amount_kzt"]
        self.graph, self.cards = cards_of(self.table)

    def test_trail(self):
        found = trail(self.table, self.graph, self.cards, "ACC10002")
        self.assertEqual({n["account"][-1]: n["role"] for n in found["nodes"]},
                         {"0": "source", "1": "transit", "2": "transit", "3": "transit", "4": "receiver"})
        self.assertEqual([(e["from"][-1], e["to"][-1], e["step"]) for e in found["edges"]], [("0", "1", 1), ("1", "2", 2), ("2", "3", 3), ("3", "4", 4)])
        self.assertEqual([s["step"] for s in found["steps"]], [1, 2, 3, 4])
        self.assertNotIn("loop_hours", found["steps"][-1])  # деньги к первому не вернулись
        proofs = find_evidence(self.table, self.cards["ACC10002"]["reasons"], "ACC10002")
        self.assertEqual([(p["step"], p["tx_ids"]) for p in proofs], [(1, ["T1"]), (2, ["T2"]), (3, ["T3"]), (4, ["T4"])])

    def test_template(self):
        class Session:
            table, graph, cards = self.table, self.graph, self.cards
        for lang in ("ru", "kz"):
            text = template(build_facts(Session, "ACC10002", lang), lang)
            for part in ("ACC10002", "①②③④", "88%", "500\u00a0000"):
                self.assertIn(part, text)
            self.assertNotRegex(text, r"[{}]|None")


if __name__ == "__main__":
    unittest.main()
