"""Запуск из корня проекта: python -m unittest tests.test_make_result"""
import csv
import unittest

from tests.test_transit import DATA
from tools.make_result import COLUMNS, result_rows

ROOT = DATA.parent


class MakeResultTest(unittest.TestCase):
    def test_every_transfer_has_one_score(self):
        with open(ROOT / "transactions.csv", encoding="utf-8") as file:
            ids = [row["transaction_id"] for row in csv.DictReader(file)]
        rows = result_rows((ROOT / "transactions.csv").read_bytes())
        self.assertEqual([tx_id for tx_id, _ in rows], ids)
        self.assertTrue(all(0 <= score <= 100 for _, score in rows))
        scores = dict(rows)
        self.assertEqual((scores["T000755"], scores["T000922"], scores["T000001"]), (100, 69, 0))  # кольцо, цепочка, обычная покупка

    def test_saved_file_is_fresh(self):
        with open(ROOT / "results.csv", encoding="utf-8") as file:
            saved = list(csv.reader(file))
        self.assertEqual(saved, [COLUMNS, *([tx_id, str(score)] for tx_id, score in result_rows((ROOT / "transactions.csv").read_bytes()))])
