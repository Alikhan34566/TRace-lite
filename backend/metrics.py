"""Качество оценки: сколько подозрительных счетов из разметки поймано и сколько обычных помечено зря."""
from backend.config import SCORE_GROUPS

RULES = {rule for rules in SCORE_GROUPS.values() for rule in rules}  # бонус, граница и передача риска не правила


def measure(cards, labels, threshold):
    """labels: счёт -> схема, а у обычного None. Счета без разметки тоже обычные."""
    def describe(card):
        return {"account": card["account"], "score": card["score"],
                "rules": [reason["rule"] for reason in card["reasons"] if reason["rule"] in RULES]}

    tp, false_alarms, missed = 0, [], []
    for account, card in cards.items():
        flagged, scheme = card["score"] >= threshold, labels.get(account)
        if flagged and scheme is None:
            false_alarms.append(describe(card))
        elif flagged:
            tp += 1
        elif scheme is not None:
            missed.append({**describe(card), "scheme": scheme})
    fp, fn = len(false_alarms), len(missed)
    return {
        "threshold": threshold, "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None,
        "not_in_data": len(labels.keys() - cards.keys()), "false_alarms": false_alarms, "missed": missed,
    }
