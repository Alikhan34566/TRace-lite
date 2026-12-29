"""Запуск из корня проекта: python -m unittest tests.test_evaluate"""
import unittest

from backend import main
from backend.sessions import Session
from tools.evaluate import DATA, THRESHOLDS, evaluate


class EvaluateTest(unittest.TestCase):
    def test_same_numbers_as_the_api(self):
        cards, labels, rows = evaluate((DATA / "demo.csv").read_bytes(), (DATA / "answers.csv").read_bytes())
        session = Session(table=[1], cards=cards, labels=labels)
        self.assertEqual(rows, [main.metrics(session, threshold) for threshold in THRESHOLDS])
        at_70 = next(row for row in rows if row["threshold"] == 70)
        self.assertEqual((at_70["tp"], at_70["fp"], at_70["fn"]), (5, 0, 4))


if __name__ == "__main__":
    unittest.main()
