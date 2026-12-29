"""Precision и recall при разных порогах, та же функция, что у экрана «Качество».

Запуск: python tools/evaluate.py [переводы.csv разметка.csv], без файлов берёт demo.csv и answers.csv.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # чтобы `python tools/evaluate.py` видел backend/
from backend.graph import build_graph
from backend.loader import LoadError, load_csv, load_labels
from backend.metrics import measure
from backend.scoring import run_rules, score_accounts

DATA = ROOT / "data"
THRESHOLDS = (40, 55, 70, 85)


def evaluate(data, labels_data):
    """Байты двух файлов -> (карточки, разметка, метрики по порогам)."""
    table, *_ = load_csv(data)
    graph = build_graph(table)
    cards = score_accounts(table, graph, run_rules(table, graph))
    labels, _ = load_labels(labels_data)
    return cards, labels, [measure(cards, labels, threshold) for threshold in THRESHOLDS]


def percent(value):
    """Округляет как экран: половину вверх, а 100% только когда ошибок нет совсем."""
    if value is None:
        return "—"
    return "100%" if value == 1 else f"{min(int(value * 1000 + 0.5) / 10, 99.9):g}%".replace(".", ",")


def main():
    if len(sys.argv) not in (1, 3):
        sys.exit("Нужны два файла: python tools/evaluate.py переводы.csv разметка.csv")
    paths = sys.argv[1:] or (DATA / "demo.csv", DATA / "answers.csv")
    try:
        *_, rows = evaluate(*(Path(path).read_bytes() for path in paths))
    except LoadError as error:
        sys.exit(f"Файл не подошёл: {error.code} {error.details}")
    except OSError as error:
        sys.exit(f"Файл не открылся: {error}")
    print(f"{'Порог':<7}{'Precision':<11}{'Recall':<8}{'Найдено':<9}{'Лишние':<8}Пропущено")
    for row in rows:
        print(f"{row['threshold']:<7}{percent(row['precision']):<11}{percent(row['recall']):<8}{row['tp']:<9}{row['fp']:<8}{row['fn']}")
        for name, key in (("лишний", "false_alarms"), ("пропущен", "missed")):
            for card in row[key][:20]:
                print(f"       {name} {card['account']}  оценка {card['score']}  {card.get('scheme', '')} [{', '.join(card['rules'])}]")
    print(f"Счетов из разметки, которых нет в данных: {rows[0]['not_in_data']}")


if __name__ == "__main__":
    main()
