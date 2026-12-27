"""Синтетические переводы для TRACE Lite. Запуск: python generator/generate.py"""
import csv
import random
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # чтобы `python generator/generate.py` видел backend/
from backend.config import RATES, STRUCT_THRESHOLD_KZT

SEED = 42
START = datetime(2026, 11, 1)
DAYS = 30
PEOPLE, FIRMS, SHOPS = 1000, 10, 60
PURCHASES, FAMILY_TRANSFERS = 16_100, 2_000
FIRM_STAFF, SHOP_BUYERS = 60, 150  # честные подделки
CLIENTS_PER_FIRM = 3
PAYDAYS = (10, 25)
DATA = ROOT / "data"
DEMO_COLUMNS = ["tx_id", "timestamp", "from_account", "to_account", "amount", "currency", "channel"]
ANSWER_COLUMNS = ["tx_id", "scheme", "is_suspicious", "main_account", "from_role", "to_role"]

rng = random.Random(SEED)
rows = []


def at(day, hour_from, hour_to):
    """Случайный момент в день месяца `day` между двумя часами."""
    return START + timedelta(days=day - 1, seconds=rng.randrange(hour_from * 3600, hour_to * 3600))


def add(when, src, dst, kzt, channel="transfer", currency="KZT", scheme="", suspicious=0, main="",
        roles=("", "")):
    rows.append({
        "timestamp": when, "from_account": src, "to_account": dst,
        "amount": round(kzt / RATES[currency], 2), "currency": currency, "channel": channel,
        "scheme": scheme, "is_suspicious": suspicious, "main_account": main,
        "from_role": roles[0], "to_role": roles[1],
    })


def pay_salaries(firm, staff, **label):
    for person in staff:
        half = rng.randrange(75_000, 350_000, 1000)
        for day in PAYDAYS:
            add(at(day, 9, 18), firm, person, half, "salary", **label)


def firm_income(firms, clients):
    """Клиенты платят фирмам с 1 ноября, поэтому фирма не похожа на новый счёт."""
    for i, firm in enumerate(firms):
        for day in range(1, DAYS + 1):
            # В день зарплаты и накануне платежей нет, иначе зарплата выглядела бы как транзит.
            if day in PAYDAYS or day + 1 in PAYDAYS:
                continue
            client = clients[i * CLIENTS_PER_FIRM + day % CLIENTS_PER_FIRM]
            # 700 тыс. - 1,5 млн: часть честных платежей попадает чуть ниже порога, правило дробления должно молчать
            add(at(day, 9, 18), client, firm, 700_000 + rng.randrange(0, 1_000_000, 1000) * 8 // 10 // 1000 * 1000)


def background(people, firms, shops):
    staff = people[:-FIRM_STAFF]  # остальным платит честная фирма из decoys()
    for i, firm in enumerate(firms):
        pay_salaries(firm, staff[i::len(firms)])
    for _ in range(PURCHASES):
        add(at(rng.randint(1, DAYS), 8, 23), rng.choice(people), rng.choice(shops),
            rng.randrange(1_000, 25_000, 10), "purchase")
    # Родственники идут постоянными парами, поэтому случайных колец из 3+ счетов в фоне нет.
    for _ in range(FAMILY_TRANSFERS):
        i = rng.randrange(0, len(people), 2)
        src, dst = rng.sample(people[i:i + 2], 2)
        add(at(rng.randint(1, DAYS), 8, 23), src, dst, rng.randrange(5_000, 60_000, 500))


def drop(account, senders, receivers, shops):
    """Тихий студент, пауза две недели, затем три волны: собрал от многих и сразу раздал."""
    for day in (1, 2, 2, 3):
        add(at(day, 10, 20), account, rng.choice(shops), rng.randrange(1_000, 5_000, 10), "purchase")
    label = dict(scheme="drop", suspicious=1, main=account)
    for wave, day in enumerate((18, 19, 20)):
        total = 0
        for sender in senders[wave::3]:
            kzt = rng.randrange(40_000, 180_000, 1000)
            total += kzt
            add(at(day, 19, 20), sender, account, kzt, roles=("sender", "drop"), **label)
        for n in range(3):
            add(at(day, 21, 22), account, receivers[(wave * 3 + n) % len(receivers)],
                total * 0.95 / 3, roles=("drop", "receiver"), **label)


def ring(members):
    """Деньги возвращаются к первому счёту, по пути меняя валюту и теряя 1-3%."""
    when, kzt = at(12, 9, 12), 3_000_000
    for i, src in enumerate(members):
        add(when, src, members[(i + 1) % len(members)], kzt,
            currency=("KZT", "USD", "RUB")[i % 3], scheme="ring", suspicious=1, main=src,
            roles=("member", "member"))
        when += timedelta(minutes=rng.randint(300, 660))
        kzt *= rng.uniform(0.97, 0.99)


def structuring(src, dst):
    for i in range(9):
        kzt = rng.randrange(int(STRUCT_THRESHOLD_KZT * 0.82), int(STRUCT_THRESHOLD_KZT * 0.98), 1000)
        add(at(14 + i % 3, 9, 20), src, dst, kzt, scheme="structuring", suspicious=1, main=src,
            roles=("source", "receiver"))


def fan_out(src, receivers):
    for i, dst in enumerate(receivers):
        add(at(23 + i % 2, 10, 20), src, dst, rng.randrange(50_000, 150_000, 1000),
            scheme="fan_out", suspicious=1, main=src, roles=("source", "receiver"))


def decoys(shop, firm, people):
    """Похожи на веера, но честные."""
    for buyer in rng.sample(people, SHOP_BUYERS):
        for _ in range(2):
            add(at(rng.randint(1, DAYS), 8, 23), buyer, shop, rng.randrange(2_000, 40_000, 10),
                "purchase", scheme="honest_shop", main=shop, roles=("buyer", "shop"))
    pay_salaries(firm, people[-FIRM_STAFF:], scheme="honest_salary", main=firm,
                 roles=("firm", "employee"))


def new_account(account, senders):
    """Счёт, которого раньше не было, за два дня собирает деньги от многих."""
    for i, sender in enumerate(senders):
        add(at(26 + i % 2, 10, 20), sender, account, rng.randrange(150_000, 250_000, 1000),
            scheme="new_account", suspicious=1, main=account, roles=("sender", "drop"))


def car_sale(buyer, seller):
    """Честный случай: один крупный перевод обычному человеку."""
    add(at(24, 10, 20), buyer, seller, 4_000_000, scheme="honest_car_sale", main=seller, roles=("buyer", "seller"))


def broken(people):
    """По 3 строки каждого вида. Возвращает их отдельно: неверную дату нельзя отсортировать."""
    result = []
    for kind in ("empty_amount", "negative_amount", "bad_date", "self_transfer"):
        for _ in range(3):
            src, dst = rng.sample(people, 2)
            add(at(rng.randint(1, DAYS), 8, 23), src, dst, rng.randrange(5_000, 60_000, 500),
                scheme=f"broken_{kind}", main=src)
            row = rows.pop()
            if kind == "empty_amount":
                row["amount"] = ""
            elif kind == "negative_amount":
                row["amount"] = -row["amount"]
            elif kind == "bad_date":
                row["timestamp"] = "2026-13-45 10:00:00"
            else:
                row["to_account"] = src
            result.append(row)
    return result


def write(name, columns, data):
    with open(DATA / name, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(data)


def main():
    # Номера перемешаны, чтобы по номеру счёта нельзя было угадать его роль.
    clients_count = (FIRMS + 1) * CLIENTS_PER_FIRM
    count = PEOPLE + FIRMS + SHOPS + clients_count + 3
    ids = [f"ACC{n:05d}" for n in rng.sample(range(1, 100_000), count)]
    used = set(ids)
    people, ids = ids[:PEOPLE], ids[PEOPLE:]
    firms, ids = ids[:FIRMS], ids[FIRMS:]
    shops, ids = ids[:SHOPS], ids[SHOPS:]
    clients, (big_shop, honest_firm, student) = ids[:clients_count], ids[clients_count:]

    background(people, firms, shops)
    firm_income(firms + [honest_firm], clients)
    # По одному из каждой пары родственников: роли схем не пересекаются.
    cast = rng.sample(people[::2], 68)
    drop(student, cast[:25], cast[25:30], shops)
    ring(cast[30:35])
    structuring(cast[35], cast[36])
    fan_out(cast[37], cast[38:68])
    decoys(big_shop, honest_firm, people)
    bad = broken(people)

    rows.sort(key=lambda r: r["timestamp"])
    for row in bad:
        rows.insert(rng.randrange(len(rows)), row)
    # Новые схемы создаём после старых: старые строки и их tx_id не меняются.
    old = len(rows)
    newcomer = rng.choice([acc for n in range(1, 100_000) if (acc := f"ACC{n:05d}") not in used])
    ordinary = rng.sample(people[1::2], 14)  # в старых схемах участвуют только people[::2]
    new_account(newcomer, ordinary[:12])
    car_sale(*ordinary[12:])
    rows[old:] = sorted(rows[old:], key=lambda r: r["timestamp"])
    for n, row in enumerate(rows, 1):
        row["tx_id"] = f"TX{n:06d}"
    # В файл ставим по времени, иначе спрятанное лежало бы в самом конце. Битые строки стоят где попало, их пропускаем.
    added, rows[old:] = rows[old:], []
    for row in added:
        rows.insert(1 + max(n for n, r in enumerate(rows) if not r["scheme"].startswith("broken_")
                            and r["timestamp"] <= row["timestamp"]), row)

    answers = [r for r in rows if r["scheme"]]
    counts = Counter(r["scheme"] for r in answers)
    assert {r["scheme"] for r in answers if r["is_suspicious"]} == {"drop", "ring", "structuring", "fan_out", "new_account"}
    assert {r["currency"] for r in answers if r["scheme"] == "ring"} == set(RATES)
    assert 10 <= len(bad) <= 15
    assert all(r["from_role"] and r["to_role"] for r in answers if not r["scheme"].startswith("broken_"))
    day_one = {r["to_account"] for r in rows if str(r["timestamp"]).startswith("2026-11-01")}
    assert {*firms, honest_firm} <= day_one
    assert 19_000 <= len(rows) - len(answers) <= 21_000

    DATA.mkdir(exist_ok=True)
    write("demo.csv", DEMO_COLUMNS, rows)
    write("answers.csv", ANSWER_COLUMNS, answers)
    print(f"demo.csv: {len(rows)} строк, answers.csv: {len(answers)} строк")
    for scheme, n in counts.items():
        print(f"  {scheme}: {n}")


if __name__ == "__main__":
    main()
