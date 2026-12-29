"""Пишет results.csv в корень проекта: оценка каждого перевода из CSV. Запуск: python tools/make_result.py transactions.csv"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # чтобы запуск файлом видел backend/
from backend.config import LEVEL_YELLOW
from backend.graph import build_graph
from backend.loader import load_csv
from backend.scoring import run_rules, score_accounts

COLUMNS = ["transaction_id", "risk_score"]


def result_rows(data):
    """Переводы в порядке файла. Перевод, который служит основанием оценки, получает самую высокую оценку такого счёта, остальные 0."""
    table, *_ = load_csv(data)
    graph = build_graph(table)
    scores = dict.fromkeys(table["tx_id"], 0)
    for card in score_accounts(table, graph, run_rules(table, graph)).values():
        for tx_id in {tx_id for reason in card["reasons"] for tx_id in reason["tx_ids"]}:
            scores[tx_id] = max(scores[tx_id], card["score"])
    return list(scores.items())


if __name__ == "__main__":
    rows = result_rows(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "transactions.csv").read_bytes())
    with open(ROOT / "results.csv", "w", newline="", encoding="utf-8") as file:
        csv.writer(file, lineterminator="\n").writerows([COLUMNS, *rows])
    print(f"results.csv: переводов {len(rows)}, с оценкой от {LEVEL_YELLOW}: {sum(score >= LEVEL_YELLOW for _, score in rows)}")
