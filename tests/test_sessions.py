"""Запуск из корня проекта: python -m unittest tests.test_sessions"""
import unittest
from unittest import mock

from backend import sessions
from backend.sessions import Session


def with_rows(count, address=""):
    return Session(table=range(count), address=address)  # хранилищу важна только длина таблицы


class SessionsTest(unittest.TestCase):
    def setUp(self):
        sessions.stored.clear()
        self.addCleanup(sessions.stored.clear)

    def test_file_is_found_by_its_own_id(self):
        first, second = with_rows(1), with_rows(2)
        ids = [sessions.save(None, first), sessions.save(None, second)]
        self.assertEqual([sessions.find(i) for i in ids], [first, second])
        self.assertIsNone(sessions.find(None))
        self.assertIsNone(sessions.find("made-up"))
        mine = sessions.save(None, with_rows(1))
        self.assertFalse(sessions.from_last_run(mine))
        self.assertTrue(sessions.from_last_run("0" * 8 + mine[8:]))  # такой id выдал прошлый запуск сервера
        for name in (None, "", "made-up"):
            self.assertFalse(sessions.from_last_run(name), name)

    def test_new_file_keeps_the_known_id_and_replaces_an_unknown_one(self):
        known, new = sessions.save(None, with_rows(1)), with_rows(2)
        self.assertEqual(sessions.save(known, new), known)
        self.assertIs(sessions.find(known), new)
        self.assertNotEqual(sessions.save("made-up", with_rows(1)), "made-up")

    def test_unused_file_is_deleted_after_30_minutes(self):
        with mock.patch("backend.sessions.monotonic") as now:
            now.return_value = 0
            idle, active = sessions.save(None, with_rows(1)), sessions.save(None, with_rows(1))
            now.return_value = 20 * 60
            self.assertIsNotNone(sessions.find(active))  # запрос продлевает срок
            now.return_value = 30 * 60 + 1
            self.assertIsNone(sessions.find(idle))
            self.assertIsNotNone(sessions.find(active))

    def test_least_recently_used_file_goes_first(self):
        ids = [sessions.save(None, with_rows(1)) for _ in range(20)]
        sessions.find(ids[0])
        sessions.save(None, with_rows(1))
        self.assertEqual([n for n, i in enumerate(ids) if i not in sessions.stored], [1])

    def test_total_size_is_limited(self):
        old, middle = sessions.save(None, with_rows(100_000)), sessions.save(None, with_rows(90_000))
        # Счета и пропущенные строки тоже занимают память
        new = sessions.save(None, Session(table=range(5_000), cards=range(5_000), skipped_rows=range(5_000)))
        self.assertEqual(list(sessions.stored), [middle, new])
        self.assertNotIn(old, sessions.stored)

    def test_one_address_pushes_out_only_its_own_files(self):
        victim = sessions.save(None, with_rows(40_000, "victim"))
        for _ in range(10):
            newest = sessions.save(None, with_rows(40_000, "attacker"))
        self.assertIn(victim, sessions.stored)
        self.assertIn(newest, sessions.stored)

    def test_many_tiny_files_do_not_push_out_a_big_one_of_another_address(self):
        victim = sessions.save(None, with_rows(40_000, "victim"))
        for _ in range(30):
            sessions.save(None, with_rows(1, "attacker"))
        self.assertIn(victim, sessions.stored)
        self.assertEqual(len(sessions.stored), 20)

    def test_equal_addresses_give_way_to_a_newcomer(self):
        ids = [sessions.save(None, with_rows(40_000, f"visitor {n}")) for n in range(6)]
        self.assertEqual(list(sessions.stored), ids[1:])

    def test_file_heavier_than_everyone_is_refused_and_nothing_is_lost(self):
        ids = [sessions.save(None, with_rows(20_000, f"visitor {n}")) for n in range(9)]
        self.assertIsNone(sessions.save(None, with_rows(150_000, "heavy")))
        self.assertEqual(list(sessions.stored), ids)
        # Прошлый файл того же посетителя тоже остаётся
        old = sessions.find(ids[0])
        self.assertIsNone(sessions.save(ids[0], with_rows(150_000, "visitor 0")))
        self.assertIs(sessions.find(ids[0]), old)

    def test_newest_file_stays_even_if_it_is_too_big(self):
        sessions.save(None, with_rows(1))
        big = sessions.save(None, with_rows(300_000))
        self.assertEqual(list(sessions.stored), [big])

    def test_refused_file_changes_only_skipped_rows(self):
        file = with_rows(5)
        own, other = sessions.save(None, file), sessions.save(None, with_rows(1))
        self.assertEqual(sessions.save_skipped(own, ["rows"]), own)
        self.assertEqual((sessions.find(own).table, sessions.find(own).skipped_rows), (range(5), ["rows"]))
        self.assertIsNone(sessions.find(other).skipped_rows)
        # Много пропущенных строк тоже вытесняет старые файлы, иначе предел легко обойти
        sessions.save_skipped(own, range(200_000))
        self.assertEqual(list(sessions.stored), [own])

    def test_refused_first_file_is_remembered_only_with_skipped_rows(self):
        self.assertIsNone(sessions.save_skipped(None, None))
        self.assertEqual(len(sessions.stored), 0)
        self.assertEqual(sessions.find(sessions.save_skipped(None, ["rows"])).skipped_rows, ["rows"])


if __name__ == "__main__":
    unittest.main()
