"""Запуск из корня проекта: python -m unittest tests.test_crypto"""
import contextlib
import io
import json
import random
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from backend import crypto
from backend.config import USDT_KZT_RATE
from backend.loader import LoadError, load_csv
from generator import generate_crypto

ROOT = Path(__file__).resolve().parent.parent
HEADER = "tx_id,timestamp,from_wallet,to_wallet,amount,currency\n"
GOOD = "C1,2026-01-05 10:00:00,W1,W2,10.5,USDT\n"
MORE = "".join(GOOD.replace("C1", f"G{n}") for n in range(9))  # одна битая строка из 11 это меньше 20%


def load(text):
    return crypto.load_crypto(text.encode())


class LoadTest(unittest.TestCase):
    def assert_code(self, text, code, **details):
        with self.assertRaises(LoadError) as caught:
            load(text)
        self.assertEqual((caught.exception.code, {**caught.exception.details, **details}), (code, caught.exception.details))

    def test_good_row(self):
        table, report = load(HEADER + GOOD)
        self.assertEqual(table.to_dict("records"), [
            {"tx_id": "C1", "timestamp": pd.Timestamp("2026-01-05 10:00:00"), "to_wallet": "W2", "amount": 10.5}])
        self.assertEqual(report, {"total": 1, "accepted": 1, "skipped": 0, "reasons": {}})

    def test_bad_row_is_skipped_with_reason(self):
        day = "2026-01-05 10:00:00"
        for row, reason in (
            (f"C2,{day},W1,W2,,USDT", "empty_amount"), (f"C2,{day},W1,W2,abc,USDT", "bad_amount"),
            (f"C2,{day},W1,W2,NaN,USDT", "bad_amount"), (f"C2,{day},W1,W2,inf,USDT", "bad_amount"),
            (f"C2,{day},W1,W2,1e999,USDT", "bad_amount"), (f"C2,{day},W1,W2,0,USDT", "negative_amount"),
            (f"C2,{day},W1,W2,-5,USDT", "negative_amount"), (f"C2,{day},W1,W2,1e300,USDT", "huge_amount"),
            ("C2,,W1,W2,5,USDT", "bad_date"), ("C2,2026-02-30 10:00:00,W1,W2,5,USDT", "bad_date"),
            ("C2,now,W1,W2,5,USDT", "bad_date"), ("C2,2262-04-11 23:47:16-10:00,W1,W2,5,USDT", "bad_date"),
            (f"C2,{day}, ,W2,5,USDT", "empty_wallet"), (f"C2,{day},W1,,5,USDT", "empty_wallet"),
            (f"C2,{day},W1, W1 ,5,USDT", "self_transfer"), (f"C2,{day},W1,W2,5,BTC", "not_usdt"),
            (f"C2,{day},W1,W2,5", "bad_row"), (f" ,{day},W1,W2,5,USDT", "empty_tx_id"),
            (f"C2,{day},W1,{'W' * 101},5,USDT", "long_wallet"), (f" C1 ,{day},W1,W2,5,USDT", "duplicate_tx"),
        ):
            with self.subTest(row=row[:60]):
                table, report = load(HEADER + GOOD + MORE + row)
                self.assertEqual(len(table), 10)
                self.assertEqual(report, {"total": 11, "accepted": 10, "skipped": 1, "reasons": {reason: 1}})

    def test_good_row_survives_a_bad_one_with_the_same_id(self):
        table, report = load(HEADER + GOOD.replace("10.5", "0") + GOOD + MORE)
        self.assertEqual((table.tx_id[0], report["reasons"]), ("C1", {"negative_amount": 1}))

    def test_too_many_broken_rows(self):
        self.assert_code(HEADER + GOOD + GOOD, "too_many_broken", skipped=1, total=2, reasons={"duplicate_tx": 1})

    def test_bom_other_order_extra_columns_and_leading_zeros(self):
        for text in ("\ufeffnote,currency,amount,to_wallet,from_wallet,timestamp,tx_id\nx,USDT, 7 , 002 ,001,2026-01-05T10:00:00, 0001 ",
                     "note;currency;amount;to_wallet;from_wallet;timestamp;tx_id\nx;USDT;7,0;002;001;05.01.2026 10:00;0001"):
            table, _ = load(text)
            self.assertEqual(table.loc[0].tolist(), ["0001", pd.Timestamp("2026-01-05 10:00"), "002", 7.0])

    def test_time_with_offset_becomes_local_like_in_the_bank_file(self):
        table, _ = load(HEADER + GOOD + "C2,2026-01-05T10:00:00Z,W1,W2,1,USDT\n")
        self.assertEqual(table.timestamp.tolist(), [pd.Timestamp("2026-01-05 10:00"), pd.Timestamp("2026-01-05 15:00")])

    def test_file_errors(self):
        self.assert_code("tx_id,timestamp,from_wallet,to_wallet\nC1,2026-01-05,W1,W2\n", "missing_columns", missing=["amount", "currency"])
        self.assert_code("", "empty_file")
        self.assert_code(HEADER, "empty_file")
        self.assert_code(HEADER + '"C1,2026', "not_csv")
        self.assert_code(HEADER.strip() + "," * 9000 + "\n" + GOOD, "too_many_columns")
        with self.assertRaises(LoadError) as caught:
            crypto.load_crypto(b"\xff\xfe\x00\x81")
        self.assertEqual(caught.exception.code, "not_csv")
        with mock.patch("backend.crypto.CRYPTO_MAX_ROWS", 10):
            self.assertEqual(load(HEADER + GOOD + MORE)[1]["accepted"], 10)
            self.assert_code(HEADER + GOOD + MORE + GOOD.replace("C1", "C2"), "too_many_rows", max_rows=10)


T0 = pd.Timestamp("2026-01-05 10:00:00")


def bank(*rows):
    """Строки: (tx_id, минута от T0, счёт-отправитель, сумма в тенге)."""
    return pd.DataFrame([(tx, T0 + pd.Timedelta(minutes=m), acc, "SHOP", kzt) for tx, m, acc, kzt in rows],
                        columns=["tx_id", "timestamp", "from_account", "to_account", "amount_kzt"])


def coins(*rows):
    """Строки: (tx_id, минута от T0, кошелёк-получатель, сумма в USDT)."""
    return pd.DataFrame([(tx, T0 + pd.Timedelta(minutes=m), wallet, usdt) for tx, m, wallet, usdt in rows],
                        columns=["tx_id", "timestamp", "to_wallet", "amount"])


def pairs(links):
    return [(l["account"], l["wallet"], m["bank_tx_id"], m["crypto_tx_id"]) for l in links for m in l["matches"]]


def find(bank_table, coin_table, accounts=("A",)):
    return crypto.find_links(bank_table, coin_table, accounts)


# Один заведомо верный перевод: к нему тесты границ добавляют второй.
B1, C1 = ("B1", 0, "A", 100000), ("C1", 10, "W", 200)


@mock.patch("backend.crypto.USDT_KZT_RATE", 500)  # расчёты в тестах сделаны вручную для этого курса
class LinksTest(unittest.TestCase):
    def test_manual_example(self):
        # Курс 500. B1: 100 000 тг, C1: 202 * 500 = 101 000 тг, разница +1 000 / 100 000 = +1 %, задержка 30 мин.
        # B2: 200 000 тг, C2: 396 * 500 = 198 000 тг, разница -2 000 / 200 000 = -1 %, задержка 1005 - 1000 = 5 мин.
        links = find(bank(B1, ("B2", 1000, "A", 200000)), coins(("C1", 30, "W", 202), ("C2", 1005, "W", 396)))
        self.assertEqual(links, [{
            "account": "A", "wallet": "W", "match_count": 2, "total_kzt": 300000.0,
            "matches": [
                {"bank_tx_id": "B1", "crypto_tx_id": "C1", "bank_time": "2026-01-05 10:00:00", "crypto_time": "2026-01-05 10:30:00",
                 "bank_kzt": 100000.0, "crypto_usdt": 202.0, "crypto_kzt": 101000.0, "diff_percent": 1.0, "delay_minutes": 30.0},
                {"bank_tx_id": "B2", "crypto_tx_id": "C2", "bank_time": "2026-01-06 02:40:00", "crypto_time": "2026-01-06 02:45:00",
                 "bank_kzt": 200000.0, "crypto_usdt": 396.0, "crypto_kzt": 198000.0, "diff_percent": -1.0, "delay_minutes": 5.0}]}])
        self.assertEqual(json.loads(json.dumps(links, allow_nan=False)), links)

    def test_single_match_is_not_a_link(self):
        self.assertEqual(find(bank(B1), coins(C1)), [])

    def test_window_and_amount_bounds(self):
        for delay, usdt, expected in (
            (0, 200, 1), (-1 / 60, 200, 0), (120, 200, 1), (120 + 1 / 60, 200, 0),
            (10, 204, 1), (10, 196, 1),  # 102 000 и 98 000: ровно 2 %
            (10, 204.002, 0), (10, 195.998, 0),  # 2,001 %
        ):
            with self.subTest(delay=delay, usdt=usdt):
                found = find(bank(B1, ("B2", 1000, "A", 100000)), coins(C1, ("C2", 1000 + delay, "W", usdt)))
                self.assertEqual(len(found), expected)

    def test_exact_tolerance_survives_float_error(self):
        self.assertGreater((0.7 * 1.02 - 0.7) / 0.7 * 100, 2)
        with mock.patch("backend.crypto.USDT_KZT_RATE", 1):
            self.assertEqual(len(find(bank(("B1", 0, "A", 0.7), ("B2", 1000, "A", 0.7)),
                                      coins(("C1", 1, "W", 0.7 * 1.02), ("C2", 1001, "W", 0.7 * 1.02)))), 1)

    def test_every_transfer_is_counted_once(self):
        # C1 подходит B1 и B2, ближе по времени B2
        links = find(bank(B1, ("B2", 5, "A", 100000), ("B3", 1000, "A", 100000)), coins(C1, ("C3", 1001, "W", 200)))
        self.assertEqual(pairs(links), [("A", "W", "B2", "C1"), ("A", "W", "B3", "C3")])
        self.assertEqual(find(bank(B1, ("B2", 5, "A", 100000)), coins(C1)), [])
        # Каждый банковский перевод подходит кошелькам W и V, W ближе по времени
        links = find(bank(B1, ("B2", 1000, "A", 100000)),
                     coins(C1, ("C2", 1010, "W", 200), ("D1", 20, "V", 200), ("D2", 1020, "V", 200)))
        self.assertEqual(pairs(links), [("A", "W", "B1", "C1"), ("A", "W", "B2", "C2")])

    def test_lone_near_wallet_does_not_steal_a_transfer(self):
        links = find(bank(B1, ("B2", 1000, "A", 100000)), coins(C1, ("C2", 1010, "W", 200), ("D1", 1, "V", 200)))
        self.assertEqual(pairs(links), [("A", "W", "B1", "C1"), ("A", "W", "B2", "C2")])

    def test_equal_delay_prefers_smaller_difference_then_ids(self):
        links = find(bank(B1, ("B2", 1000, "A", 100000)),
                     coins(("C1", 10, "W", 202), ("C2", 10, "W", 201), ("C4", 1010, "W", 202), ("C3", 1010, "W", 198)))
        self.assertEqual(pairs(links), [("A", "W", "B1", "C2"), ("A", "W", "B2", "C3")])

    def test_incoming_and_unlisted_accounts_are_ignored(self):
        table, coin = bank(("B1", 0, "X", 100000), ("B2", 1000, "X", 100000)), coins(C1, ("C2", 1010, "W", 200))
        table["to_account"] = "A"
        self.assertEqual(find(table, coin), [])
        self.assertEqual([link["account"] for link in find(table, coin, ["X"])], ["X"])

    def test_links_are_ordered_by_count_total_account_wallet(self):
        def block(start, account, wallet, kzt, count):
            return ([(f"B{start + i}", start + i * 300, account, kzt) for i in range(count)],
                    [(f"C{start + i}", start + i * 300 + 1, wallet, kzt / 500) for i in range(count)])
        blocks = [block(0, "B", "W2", 1000, 2), block(10000, "A", "W3", 1000, 2), block(20000, "A", "W1", 1000, 2),
                  block(30000, "C", "W4", 5000, 2), block(40000, "D", "W5", 1000, 3)]
        links = find(bank(*sum((b for b, _ in blocks), [])), coins(*sum((c for _, c in blocks), [])), list("ABCD"))
        self.assertEqual([(l["account"], l["wallet"]) for l in links],
                         [("D", "W5"), ("C", "W4"), ("A", "W1"), ("A", "W3"), ("B", "W2")])

    def test_shuffle_changes_nothing_and_inputs_are_untouched(self):
        b = bank(B1, ("B2", 0, "A", 100000), ("B3", 5, "A", 100500), ("B4", 1000, "A", 100000))
        c = coins(C1, ("C2", 10, "W", 200), ("C3", 10, "V", 200), ("C4", 1010, "V", 201), ("C5", 1010, "W", 201))
        b_copy, c_copy, expected = b.copy(deep=True), c.copy(deep=True), find(b, c)
        self.assertTrue(expected)
        for seed in range(10):
            self.assertEqual(find(b.sample(frac=1, random_state=seed), c.sample(frac=1, random_state=seed)), expected)
        pd.testing.assert_frame_equal(b, b_copy)
        pd.testing.assert_frame_equal(c, c_copy)

    def test_no_suitable_transfers(self):
        self.assertEqual(find(bank(B1), coins(C1), []), [])
        self.assertEqual(find(bank(B1), coins(("C1", 500, "W", 200))), [])

    def test_ids_stay_text(self):
        links = find(bank(("0001", 0, "007", 100000), ("=1+1", 1000, "007", 100000)),
                     coins(("<script>", 10, "=1+1", 200), ("0002", 1010, "=1+1", 200)), ["007"])
        self.assertEqual(pairs(links), [("007", "=1+1", "0001", "<script>"), ("007", "=1+1", "=1+1", "0002")])

    def test_same_as_brute_force_on_100_random_sets(self):
        def brute_force(bank_rows, coin_rows, accounts):
            """Тот же алгоритм полным перебором, без pandas."""
            candidates = []
            for b_id, b_min, account, kzt in bank_rows:
                for c_id, c_min, wallet, usdt in coin_rows:
                    diff = round((usdt * 500 - kzt) / kzt * 100, 9)
                    if account in accounts and 0 <= c_min - b_min <= 120 and abs(diff) <= 2:
                        candidates.append((c_min - b_min, abs(diff), b_id, c_id, account, wallet))

            def enough(rows, owner):
                own = [r for r in rows if r[4:] == owner]
                return len({r[2] for r in own}) >= 2 and len({r[3] for r in own}) >= 2

            taken = []
            for row in sorted(r for r in candidates if enough(candidates, r[4:])):
                if all(row[2] != t[2] and row[3] != t[3] for t in taken):
                    taken.append(row)
            return {(r[4], r[5], r[2], r[3]) for r in taken if enough(taken, r[4:])}

        filled = 0
        for seed in range(100):
            rng = random.Random(seed)
            bank_rows = [(f"B{i}", rng.randrange(0, 400, 10), rng.choice("ABC"), rng.choice([1000, 1010, 1020, 2000]))
                         for i in range(rng.randint(1, 24))]
            coin_rows = [(f"C{i}", rng.randrange(0, 500, 10), rng.choice("UVWXYZ"), rng.choice([2, 2.02, 2.04, 1.96, 4]))
                         for i in range(rng.randint(1, 24))]
            found = pairs(find(bank(*bank_rows), coins(*coin_rows), ["A", "B"]))
            self.assertEqual(sorted(found), sorted(brute_force(bank_rows, coin_rows, {"A", "B"})), f"seed {seed}")
            filled += bool(found)
        self.assertGreaterEqual(filled, 30)  # иначе сравнивались бы в основном пустые ответы

    def test_big_files_are_fast_and_the_worst_one_is_refused(self):
        def tables(bank_time, coin_time, kzt, usdt):
            b = pd.DataFrame({"tx_id": [f"B{i}" for i in range(50000)], "timestamp": T0 + pd.to_timedelta(bank_time, unit="s"),
                              "from_account": [f"A{i % 100}" for i in range(50000)], "amount_kzt": kzt})
            c = pd.DataFrame({"tx_id": [f"C{i}" for i in range(5000)], "timestamp": T0 + pd.to_timedelta(coin_time, unit="s"),
                              "to_wallet": [f"W{i % 100}" for i in range(5000)], "amount": usdt})
            return b, c, [f"A{i}" for i in range(100)]
        rng, month = np.random.default_rng(1), 30 * 24 * 3600
        start = time.perf_counter()
        find(*tables(rng.integers(0, month, 50000), rng.integers(0, month, 5000), rng.uniform(1000, 1000000, 50000), rng.uniform(2, 2000, 5000)))
        with self.assertRaises(LoadError) as caught:
            find(*tables(np.zeros(50000), np.zeros(5000), 1000.0, 2.0))
        self.assertEqual(caught.exception.code, "too_many_candidates")
        self.assertLess(time.perf_counter() - start, 5)


class GeneratorTest(unittest.TestCase):
    ACCOUNTS = "ACC72141,ACC69617,ACC28017"

    def run_generator(self, accounts=ACCOUNTS, seed="42"):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            out = Path(folder) / "c.csv"
            generate_crypto.main([str(ROOT / "data" / "demo.csv"), "--accounts", accounts, "--out", str(out), "--seed", seed])
            return out.read_bytes(), (Path(folder) / "c_labels.csv").read_bytes()

    def test_demo_file_is_what_the_generator_makes_and_all_hidden_links_are_found(self):
        data, labels = self.run_generator()
        self.assertEqual(data, (ROOT / "data" / "demo_crypto.csv").read_bytes().replace(b"\r\n", b"\n"))  # git на Windows меняет концы строк
        self.assertNotEqual(self.run_generator(seed="43")[0], data)
        table, report = crypto.load_crypto(data)
        self.assertEqual(report["skipped"], 0)
        bank_table = load_csv((ROOT / "data" / "demo.csv").read_bytes())[0]
        rows = pd.read_csv(io.BytesIO(labels), dtype=str).merge(bank_table, left_on="bank_tx_id", right_on="tx_id").merge(
            table, left_on="crypto_tx_id", right_on="tx_id", suffixes=("_bank", "_crypto"))
        self.assertTrue((rows.account == rows.from_account).all() and (rows.wallet == rows.to_wallet).all())
        minutes = (rows.timestamp_crypto - rows.timestamp_bank).dt.total_seconds() / 60
        percent = (rows.amount_crypto * USDT_KZT_RATE / rows.amount_kzt - 1) * 100
        link = rows.kind == "link"
        self.assertTrue(minutes[link].between(5, 100).all() and percent[link].abs().max() <= 1.501)
        self.assertTrue((minutes[rows.kind == "before"] < 0).all() and (minutes[rows.kind == "late"] == 180).all())
        self.assertTrue((percent[rows.kind == "amount"].round(2) == 5).all())
        self.assertEqual(rows.kind.value_counts()[["single", "before", "late", "amount"]].tolist(), [1, 2, 2, 2])
        # Ловушки не сработали: найдены ровно спрятанные связи
        self.assertEqual({(l["account"], l["wallet"]) for l in crypto.find_links(bank_table, table, self.ACCOUNTS.split(","))},
                         set(zip(rows.account[link], rows.wallet[link])))

    def test_bad_account_is_named(self):
        for account in ("ACC999", "ACC72648"):  # такого нет; у этого нет исходящих
            error = io.StringIO()
            with contextlib.redirect_stderr(error), self.assertRaises(SystemExit):
                self.run_generator(f"ACC72141,{account}")
            self.assertIn(account, error.getvalue())


if __name__ == "__main__":
    unittest.main()
