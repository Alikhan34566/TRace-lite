"""Запуск из корня проекта: python -m unittest tests.test_make_result"""
import unittest

from tests.test_transit import DATA
from tools.make_result import result_rows


class MakeResultTest(unittest.TestCase):
    def test_both_files(self):
        for path in (DATA.parent / "transactions.csv", DATA / "demo.csv"):
            rows = result_rows(path.read_bytes())
            self.assertEqual(len({row[0] for row in rows}), len(rows))
            self.assertTrue(all(row[0] and row[3] for row in rows))
            self.assertTrue(all((row[1] >= 40) == bool(row[2]) for row in rows))
            self.assertNotRegex(" ".join(row[3] for row in rows), r"[{}]|None")
