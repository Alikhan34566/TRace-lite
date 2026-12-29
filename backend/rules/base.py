"""Общее для всех правил: формат результата, подготовка таблицы, сопоставление денег."""
from collections import deque

import pandas as pd

from backend.config import AGE_COLUMN, AGE_YOUNG_DAYS, DATA_STRAY_SHARE, WEIGHTS


def make_result(account, rule, strength, facts, tx_ids, kind="reason"):
    """strength от 0 до 1. facts — цифры для причины и LLM, tx_ids — переводы-доказательства.

    kind выбирает текст причины, если у правила их несколько.
    """
    strength = round(min(strength, 1), 3)
    return {
        "account": account,
        "rule": rule,
        "points": round(WEIGHTS[rule] * strength, 1),
        "max_points": WEIGHTS[rule],
        "strength": strength,
        "reason_key": f"rule.{rule}.{kind}",
        "facts": facts,
        "tx_ids": tx_ids,
    }


def by_time(table):
    return table.sort_values("timestamp", kind="stable")


def data_period(table):
    """Начало и конец данных. Одиночные строки с опечаткой в годе не учитываем: они сдвинули бы оценки всех счетов."""
    times = table["timestamp"].sort_values()
    stray = int(len(times) * DATA_STRAY_SHARE)
    return times.iloc[stray], times.iloc[-1 - stray]


def known_ages(table):
    """Возраст отправителей в днях, самый большой за файл: счёт -> число. Пусто, если такой колонки нет."""
    if AGE_COLUMN not in table:
        return {}
    return table.groupby("from_account")[AGE_COLUMN].max().dropna().to_dict()


def young_accounts(table):
    """Счета, про которые точно известно, что они новые."""
    return {account: age for account, age in known_ages(table).items() if age <= AGE_YOUNG_DAYS}


def operations(table):
    """По строке на каждого участника перевода: счёт, второй участник, время, сумма, входящий ли. По времени."""
    columns = ["tx_id", "timestamp", "amount_kzt"]
    sides = [table[[mine, other, *columns]].set_axis(["account", "other", *columns], axis=1).assign(incoming=mine == "to_account")
             for mine, other in (("from_account", "to_account"), ("to_account", "from_account"))]
    return by_time(pd.concat(sides, ignore_index=True))


def decimal_text(number):
    """8.0 -> «8», 2.7 -> «2,7»: запятая нужна и в русском, и в казахском тексте."""
    return f"{number:.1f}".removesuffix(".0").replace(".", ",")


def millions(kzt):
    return decimal_text(kzt / 1_000_000)


def day_text(when):
    return f"{when:%d.%m.%Y}"


def split_by(table, column, accounts):
    """Словарь счёт -> его переводы. Лишние счета отсеиваются сразу: группировка pandas медленная."""
    return dict(list(table[table[column].isin(accounts)].groupby(column)))


def evidence(*parts):
    """Номера переводов-доказательств по времени."""
    return list(by_time(pd.concat(parts))["tx_id"])


def dates_only(*parts):
    """В датах нет времени: все переводы стоят ровно на полуночи."""
    return all((part["timestamp"] == part["timestamp"].dt.normalize()).all() for part in parts)


def match_money(incoming, outgoing, window):
    """FIFO: исходящий перевод тратит самые старые деньги, пришедшие не раньше окна.

    Каждый тенге учитывается один раз, поэтому зарплата фирмы из накоплений не похожа на транзит.
    Возвращает список (номер входящего, номер исходящего, сумма); оба списка идут по времени.
    """
    # Целые числа вместо Timestamp: на больших файлах так заметно быстрее
    came_at, left_at = (side["timestamp"].astype("datetime64[ns]").astype("int64").tolist() for side in (incoming, outgoing))
    window = window.value
    waiting = deque(enumerate(zip(came_at, incoming["amount_kzt"].tolist())))
    arrived, matches = deque(), []
    for j, (when, left) in enumerate(zip(left_at, outgoing["amount_kzt"].tolist())):
        while waiting and waiting[0][1][0] <= when:
            i, (came, amount) = waiting.popleft()
            arrived.append((i, came, amount))
        while arrived and when - arrived[0][1] > window:
            arrived.popleft()
        while arrived and left > 0:
            i, came, amount = arrived.popleft()
            used = min(left, amount)
            matches.append((i, j, used))
            left -= used
            if amount > used:
                arrived.appendleft((i, came, amount - used))
    return matches
