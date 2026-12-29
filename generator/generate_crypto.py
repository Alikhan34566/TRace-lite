"""Учебные криптопереводы со спрятанными связями и ловушками. Запуск из корня проекта:
python generator/generate_crypto.py data/demo.csv --accounts ACC72141,ACC69617,ACC28017 --out data/demo_crypto.csv
"""
import argparse
import random
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # чтобы запуск файлом видел backend/
from backend.config import USDT_KZT_RATE
from backend.crypto import CRYPTO_COLUMNS
from backend.loader import load_csv

NOISE_ROWS = 300
NOISE_WALLETS = 60


def random_transfers(bank, rng, wallets):
    """Случайные переводы за период банка: порядок сумм как в банке, время и получатель случайны."""
    start, end = bank["timestamp"].min(), bank["timestamp"].max()
    amounts = bank["amount_kzt"].tolist()
    rows = []
    for _ in range(NOISE_ROWS):
        sender, receiver = rng.sample(wallets, 2)
        time = start + pd.Timedelta(seconds=rng.randint(0, int((end - start).total_seconds())))
        rows.append({"timestamp": time, "from_wallet": sender, "to_wallet": receiver, "kzt": rng.choice(amounts) * rng.uniform(0.5, 1.5)})
    return rows


def hidden_transfers(bank, accounts, rng, wallets):
    """Связи для каждого счёта и ловушки вокруг первого счёта. Кошельки берутся из итератора wallets."""
    def near():
        return rng.randint(5 * 60, 100 * 60)

    def add(kind, transfers, wallet, seconds, ratio):
        for transfer in transfers:
            rows.append({
                "timestamp": transfer.timestamp + pd.Timedelta(seconds=seconds()), "from_wallet": sender,
                "to_wallet": wallet, "kzt": transfer.amount_kzt * ratio(), "bank_tx_id": transfer.tx_id,
                "account": transfer.from_account, "wallet": wallet, "kind": kind})

    rows, sender = [], next(wallets)
    outgoing = {}
    for account in accounts:
        outgoing[account] = list(bank[bank["from_account"] == account].itertuples(index=False))
        if len(outgoing[account]) < 2:
            raise ValueError(f"{account}: исходящих переводов {len(outgoing[account])}, нужно минимум 2")
        chosen = rng.sample(outgoing[account], min(rng.randint(2, 3), len(outgoing[account])))
        add("link", chosen, next(wallets), near, lambda: rng.uniform(0.985, 1.015))

    # Ловушек по два перевода: с одним их отсеял бы уже CRYPTO_MIN_MATCHES, а не проверка времени или суммы
    source = outgoing[accounts[0]]
    add("single", rng.sample(source, 1), next(wallets), near, lambda: 1)
    add("before", rng.sample(source, 2), next(wallets), lambda: -near(), lambda: 1)
    add("late", rng.sample(source, 2), next(wallets), lambda: 180 * 60, lambda: 1)
    add("amount", rng.sample(source, 2), next(wallets), near, lambda: 1.05)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="Учебные криптопереводы со спрятанными связями")
    parser.add_argument("bank", type=Path)
    parser.add_argument("--accounts", required=True, help="счета через запятую")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    accounts = list(dict.fromkeys(name.strip() for name in args.accounts.split(",") if name.strip()))
    if not accounts:
        parser.error("--accounts: не указан ни один счёт")
    bank, _, _ = load_csv(args.bank.read_bytes())
    rng = random.Random(args.seed)
    names = [f"DEMO_WALLET_{i:03}" for i in range(1, len(accounts) + 6 + NOISE_WALLETS)]
    try:
        rows = hidden_transfers(bank, accounts, rng, iter(names))
    except ValueError as error:
        parser.error(str(error))
    df = pd.DataFrame(rows + random_transfers(bank, rng, names[-NOISE_WALLETS:]))
    df = df.sort_values(["timestamp", "to_wallet"], kind="stable").reset_index(drop=True)
    df["tx_id"] = [f"CT{i:06}" for i in range(1, len(df) + 1)]
    df["amount"] = (df["kzt"] / USDT_KZT_RATE).round(6)
    df["currency"] = "USDT"

    # Ответы лежат отдельно и только для проверки: приложение их не читает, в git их нет
    labels = df[df["kind"].notna()].rename(columns={"tx_id": "crypto_tx_id"})
    labels_path = args.out.with_name(args.out.stem + "_labels.csv")
    df[CRYPTO_COLUMNS].to_csv(args.out, index=False, lineterminator="\n", date_format="%Y-%m-%d %H:%M:%S")
    labels[["kind", "account", "wallet", "bank_tx_id", "crypto_tx_id"]].to_csv(labels_path, index=False, lineterminator="\n")
    print(f"{args.out}: {len(df)} переводов; {labels_path}: {len(labels)} ответов")


if __name__ == "__main__":
    main()
