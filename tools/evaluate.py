"""Сколько спрятанных схем находит оценка. Запуск: python tools/evaluate.py

Приложение этот файл не использует: ответы из answers.csv оно не видит.
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # чтобы `python tools/evaluate.py` видел backend/
from backend.graph import build_graph
from backend.loader import load_csv
from backend.scoring import run_rules, score_accounts

THRESHOLDS = (40, 55, 70, 85)
HONEST = {"honest_shop": "Магазин", "honest_salary": "Фирма с зарплатами", "honest_car_sale": "Продажа машины"}


def evaluate(cards, deals, thresholds=THRESHOLDS):
    """deals — строки answers.csv вместе с отправителем и получателем перевода.

    Схема найдена, если не ниже порога хотя бы один её главный счёт. Получатели денег схемы не считаются ни находкой,
    ни ложной тревогой. Отправители считаются честными: это могут быть жертвы.
    """
    hidden, receivers = {}, set()
    for deal in deals:
        if deal["is_suspicious"] == "1":
            hidden.setdefault(deal["scheme"], set()).add(deal["main_account"])
            receivers.add(deal["to_account"])
    main = set().union(*hidden.values())
    rows = []
    for threshold in thresholds:
        flagged = {account for account, card in cards.items() if card["score"] >= threshold}
        rows.append({
            "threshold": threshold,
            "found": sorted(scheme for scheme, accounts in hidden.items() if accounts & flagged),
            "missed": sorted(scheme for scheme, accounts in hidden.items() if not accounts & flagged),
            "accounts": len(main & flagged), "hidden": len(main),
            "false": sorted(flagged - main - receivers),
        })
    return rows


def main():
    table, *_ = load_csv((ROOT / "data" / "demo.csv").read_bytes())
    graph = build_graph(table)
    cards = score_accounts(table, graph, run_rules(table, graph))
    sides = table.set_index("tx_id")[["from_account", "to_account"]].to_dict("index")
    with open(ROOT / "data" / "answers.csv", encoding="utf-8") as f:
        deals = [{**row, **sides[row["tx_id"]]} for row in csv.DictReader(f) if row["tx_id"] in sides]

    print(f"{'Порог':<7}{'Спрятали':<10}{'Нашли':<7}{'Пропустили':<12}{'Счетов схем':<13}{'Честных зря':<13}Пропущенные схемы")
    for row in evaluate(cards, deals):
        found, missed = len(row["found"]), len(row["missed"])
        accounts = f"{row['accounts']} из {row['hidden']}"
        print(f"{row['threshold']:<7}{found + missed:<10}{found:<7}{missed:<12}{accounts:<13}{len(row['false']):<13}{', '.join(row['missed'])}")
    print("\nЧестные счета, которые похожи на схемы:")
    for scheme, name in HONEST.items():
        for account in sorted({deal["main_account"] for deal in deals if deal["scheme"] == scheme}):
            print(f"  {name:<20}{account}  оценка {cards[account]['score']:<4}{cards[account]['level']}")


if __name__ == "__main__":
    main()
