"""Запуск из корня проекта: python -m unittest tests.test_metrics"""
import unittest

from backend.metrics import measure


def cards(**scores):
    """Каждый счёт с оценкой выше нуля поймало правило fan, а бонус правилом не считается."""
    return {account: {"account": account, "score": score,
                      "reasons": [{"rule": "fan"}, {"rule": "bonus"}] if score else []} for account, score in scores.items()}


class MeasureTest(unittest.TestCase):
    def test_example_counted_by_hand(self):
        # Помечены A, B, X, Y. Подозрительные A, B, C: два нашли, одного пропустили, двух пометили зря.
        found = measure(cards(A=90, B=80, X=75, Y=70, C=40, Z=0),
                        {"A": "ring", "B": "ring", "C": "drop", "X": None, "Z": None}, 70)
        self.assertEqual(found, {
            "threshold": 70, "tp": 2, "fp": 2, "fn": 1, "precision": 0.5, "recall": 2 / 3, "not_in_data": 0,
            "false_alarms": [{"account": "X", "score": 75, "rules": ["fan"]}, {"account": "Y", "score": 70, "rules": ["fan"]}],
            "missed": [{"account": "C", "score": 40, "rules": ["fan"], "scheme": "drop"}],
        })

    def test_score_equal_to_the_threshold_is_caught(self):
        self.assertEqual(measure(cards(A=70), {"A": "ring"}, 70)["tp"], 1)
        self.assertEqual(measure(cards(A=69), {"A": "ring"}, 70)["fn"], 1)

    def test_nobody_is_flagged(self):
        found = measure(cards(A=50), {"A": "ring"}, 70)
        self.assertEqual((found["precision"], found["recall"]), (None, 0))

    def test_nobody_is_suspicious(self):
        found = measure(cards(A=80), {"A": None}, 70)
        self.assertEqual((found["precision"], found["recall"], found["fp"]), (0, None, 1))

    def test_accounts_not_in_data_are_only_counted(self):
        found = measure(cards(A=80), {"A": "ring", "GHOST": "drop", "OTHER": None}, 70)
        self.assertEqual((found["tp"], found["fn"], found["recall"], found["not_in_data"]), (1, 0, 1, 2))
        self.assertEqual(found["missed"], [])


if __name__ == "__main__":
    unittest.main()
