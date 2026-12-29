"""Запуск из корня проекта: python -m unittest tests.test_evaluate"""
import unittest
from unittest import mock

from backend import main
from backend.sessions import Session
from tools.evaluate import DATA, THRESHOLDS, evaluate, main as run, percent


class EvaluateTest(unittest.TestCase):
    def test_same_numbers_as_the_api(self):
        cards, labels, rows = evaluate((DATA / "demo.csv").read_bytes(), (DATA / "answers.csv").read_bytes())
        session = Session(table=[1], cards=cards, labels=labels)
        self.assertEqual(rows, [main.metrics(session, threshold) for threshold in THRESHOLDS])
        at_70 = next(row for row in rows if row["threshold"] == 70)
        self.assertEqual((at_70["tp"], at_70["fp"], at_70["fn"]), (5, 0, 4))

    def test_percent_is_the_same_as_on_the_screen(self):
        # Те же числа в tests/js/format.test.mjs
        self.assertEqual([percent(value) for value in (None, 0, 1 / 16, 5 / 9, 299 / 300, 4999 / 5000, 1)],
                         ["—", "0%", "6,3%", "55,6%", "99,7%", "99,9%", "100%"])

    def test_wrong_files_give_a_short_message(self):
        for path, words in ((DATA / "answers.csv", "missing_columns"), (DATA / "no_such_file.csv", "no_such_file.csv")):
            with mock.patch("sys.argv", ["evaluate.py", str(path), str(DATA / "answers.csv")]):
                with self.assertRaises(SystemExit) as caught:
                    run()
            self.assertIn(words, str(caught.exception.code))


if __name__ == "__main__":
    unittest.main()
