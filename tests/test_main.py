"""Запуск из корня проекта: python -m unittest tests.test_main"""
import io
import unittest

from fastapi import UploadFile

from backend.loader import LoadError
from backend.main import app, transit, upload


def send(text):
    data = text.encode()
    return upload(UploadFile(io.BytesIO(data), size=len(data)))


class UploadTest(unittest.TestCase):
    def test_table_stays_in_memory_for_rules(self):
        send("tx_id,timestamp,from_account,to_account,amount,currency\n1,2026-11-01,A,B,10,USD")
        self.assertEqual(app.state.table.amount_kzt.tolist(), [5000])
        # Отклонённый файл не стирает прошлую загрузку
        with self.assertRaises(LoadError):
            send("tx_id\n1")
        self.assertEqual(len(app.state.table), 1)

    def test_transit_needs_a_file_first(self):
        app.state.table = None
        with self.assertRaises(LoadError) as caught:
            transit()
        self.assertEqual(caught.exception.code, "no_file")

    def test_transit_returns_top_accounts(self):
        rows = [f"{x}{s},2026-11-01 10:00:00,{s},X{x},100000" for x in range(25) for s in "ABC"]
        rows += [f"{x}out,2026-11-01 12:00:00,X{x},D,300000" for x in range(25)]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        self.assertEqual([r["points"] for r in transit()], [30] * 20)


if __name__ == "__main__":
    unittest.main()
