"""Запуск из корня проекта: python -m unittest tests.test_evaluate"""
import unittest

from tools.evaluate import evaluate


def cards(**scores):
    return {account: {"score": score} for account, score in scores.items()}


def deal(scheme, suspicious, main, src, dst):
    return {"scheme": scheme, "is_suspicious": str(suspicious), "main_account": main, "from_account": src, "to_account": dst}


class EvaluateTest(unittest.TestCase):
    DEALS = [deal("drop", 1, "D", "VICTIM", "D"), deal("drop", 1, "D", "D", "HELPER"),
             deal("ring", 1, "R1", "R1", "R2"), deal("ring", 1, "R2", "R2", "R1"),
             deal("honest_shop", 0, "SHOP", "BUYER", "SHOP")]

    def test_found_missed_and_false_alarms(self):
        scores = cards(D=80, R1=50, R2=72, VICTIM=75, HELPER=90, SHOP=10, BUYER=0)
        at_70, at_85 = evaluate(scores, self.DEALS, (70, 85))
        # Кольцо найдено по одному счёту. HELPER получил деньги схемы, поэтому он не ложная тревога, а VICTIM — ложная.
        self.assertEqual(at_70, {"threshold": 70, "found": ["drop", "ring"], "missed": [], "accounts": 2, "hidden": 3, "false": ["VICTIM"]})
        self.assertEqual(at_85, {"threshold": 85, "found": [], "missed": ["drop", "ring"], "accounts": 0, "hidden": 3, "false": []})


if __name__ == "__main__":
    unittest.main()
