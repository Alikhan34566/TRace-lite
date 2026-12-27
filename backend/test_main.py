"""Запуск из корня проекта: python -m unittest backend.test_main"""
import io
import unittest

from fastapi import UploadFile

from backend.loader import LoadError
from backend.main import app, upload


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


if __name__ == "__main__":
    unittest.main()
