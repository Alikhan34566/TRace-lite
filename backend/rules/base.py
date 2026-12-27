"""Общий формат: правило получает таблицу переводов и возвращает список таких результатов."""
from backend.config import WEIGHTS


def make_result(account, rule, strength, facts, tx_ids):
    """strength от 0 до 1. facts — цифры для причины и LLM, tx_ids — переводы-доказательства."""
    strength = round(min(strength, 1), 3)
    return {
        "account": account,
        "rule": rule,
        "points": round(WEIGHTS[rule] * strength, 1),
        "max_points": WEIGHTS[rule],
        "strength": strength,
        "reason_key": f"rule.{rule}.reason",
        "facts": facts,
        "tx_ids": tx_ids,
    }
