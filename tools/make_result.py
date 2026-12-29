"""Пишет results.csv в корень проекта: оценка каждого счёта из CSV. Запуск: python tools/make_result.py transactions.csv"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # чтобы запуск файлом видел backend/
from backend.config import LEVEL_YELLOW
from backend.explain import EXTRAS, duration, texts
from backend.graph import build_graph
from backend.loader import load_csv
from backend.scoring import run_rules, score_accounts

COLUMNS = ["account_id", "risk_score", "is_suspicious", "reason"]


def reason_text(card):
    signs = [reason for reason in card["reasons"] if reason["rule"] not in EXTRAS] or card["reasons"]
    if not signs:
        return "Признаков не найдено"
    return "; ".join(texts("ru")[reason["reason_key"]].format(**{
        name: duration(value, "ru") if name.endswith("hours") and value is not None else value
        for name, value in reason["facts"].items()}) for reason in signs).replace("\u00a0", " ")


def result_rows(data):
    """Счета по убыванию оценки. Подозрительный: от жёлтого уровня."""
    table, *_ = load_csv(data)
    graph = build_graph(table)
    cards = score_accounts(table, graph, run_rules(table, graph))
    return [[account, card["score"], int(card["score"] >= LEVEL_YELLOW), reason_text(card)] for account, card in cards.items()]


if __name__ == "__main__":
    rows = result_rows(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "transactions.csv").read_bytes())
    with open(ROOT / "results.csv", "w", newline="", encoding="utf-8") as file:
        csv.writer(file, lineterminator="\n").writerows([COLUMNS, *rows])
    print(f"results.csv: счетов {len(rows)}, подозрительных {sum(row[2] for row in rows)}")
