"""Запуск из корня проекта: python -m unittest tests.test_main"""
import contextlib
import csv
import functools
import io
import json
import socket
import threading
import time
import unittest
from http.client import HTTPConnection
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPCookieProcessor, Request, build_opener

import uvicorn
from fastapi import Request as HttpRequest, UploadFile

from backend import main, sessions
from backend.config import SCORE_GROUPS
from backend.llm import NoAnswer
from backend.loader import LoadError
from backend.main import COOKIE, I18N, app
from backend.rules.account_age import find_account_age
from backend.scoring import run_rules


browser = {}  # cookie одного браузера для прямых вызовов


def as_browser():
    cookies = "; ".join(f"{name}={value}" for name, value in browser.items())
    return HttpRequest({"type": "http", "client": ("127.0.0.1", 1), "headers": [(b"cookie", cookies.encode())]})


def send(text):
    data, request = text.encode(), as_browser()
    report = main.upload(UploadFile(io.BytesIO(data), size=len(data)), request)
    browser[COOKIE] = request.state.session_id
    return report


def mine():
    return main.loaded_session(main.own_session(as_browser()))


def by_browser(endpoint):
    """Адрес, который вызывает этот браузер: сессию находим так же, как сервер."""
    return functools.wraps(endpoint)(lambda *args, **options: endpoint(mine(), *args, **options))


account, account_age, accounts, fan, graph_stats, ring, spike, structuring, summary, transit = map(by_browser, (
    main.account, main.account_age, main.accounts, main.fan, main.graph_stats, main.ring, main.spike, main.structuring,
    main.summary, main.transit))


class UploadTest(unittest.TestCase):
    def test_table_stays_in_memory_for_rules(self):
        send("tx_id,timestamp,from_account,to_account,amount,currency\n1,2026-11-01,A,B,10,USD")
        self.assertEqual(mine().table.amount_kzt.tolist(), [5000])
        table, graph = mine().table, mine().graph
        self.assertEqual(list(graph.edges), [("A", "B")])
        # Отклонённый файл не стирает прошлую загрузку
        with self.assertRaises(LoadError):
            send("tx_id\n1")
        self.assertIs(mine().table, table)
        self.assertIs(mine().graph, graph)
        # Граф не построился: таблица без своего графа не сохраняется
        with mock.patch("backend.main.build_graph", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            send("tx_id,timestamp,from_account,to_account,amount\n2,2026-11-01,C,D,10")
        self.assertIs(mine().table, table)
        self.assertIs(mine().graph, graph)

    def test_rules_need_a_file_first(self):
        browser.clear()
        for endpoint in (transit, fan, ring, structuring, account_age, spike, graph_stats, accounts, summary):
            with self.subTest(endpoint=endpoint.__name__), self.assertRaises(LoadError) as caught:
                endpoint()
            self.assertEqual(caught.exception.code, "no_file")

    def test_transit_returns_top_accounts(self):
        rows = [f"{x}{s},2026-11-01 10:00:00,{s},X{x},100000" for x in range(25) for s in "ABC"]
        rows += [f"{x}out,2026-11-01 12:00:00,X{x},D,300000" for x in range(25)]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        self.assertEqual([r["points"] for r in transit()], [30] * 20)

    def test_fan_returns_top_accounts(self):
        rows = [f"{x}-{s},2026-11-01 10:00:00,S{s},X{x},100" for x in range(25) for s in range(20)]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        self.assertEqual([r["rule"] for r in fan()], ["fan"] * 20)

    def test_structuring_returns_top_accounts(self):
        rows = [f"{x}-{n},2026-11-01 1{n}:00:00,X{x},R{x},900000" for x in range(25) for n in range(3)]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        self.assertEqual([r["rule"] for r in structuring()], ["structuring"] * 20)

    def test_weak_signals_return_top_accounts_with_texts(self):
        rows = ["p,2026-11-01,P,Q,1", "q,2026-11-30,P,Q,1"]
        rows += [f"n{x},2026-11-27,A{x},NEW{x},2000000" for x in range(25)]
        rows += [f"d{x}-{day},2026-11-{day},B{x},OLD{x},{kzt}" for x in range(25) for day, kzt in (("01", 10), ("16", 3_000_000))]
        rows += ["w1,2026-11-01,E,W,50000", "w2,2026-11-08,E,W,100", "w3,2026-11-18,E,W,3000000"]
        rows += [f"s{x}-{day},2026-11-{day},C{x},UP{x},{kzt}"
                 for x in range(25) for day, kzt in (("01", 1_000_000), ("08", 1_000_000), ("15", 9_000_000))]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        self.assertEqual([r["rule"] for r in account_age()], ["account_age"] * 20)
        self.assertEqual([r["rule"] for r in spike()], ["spike"] * 20)
        examples = {r["reason_key"]: r["facts"] for r in find_account_age(mine().table) + spike()}
        self.assertEqual(set(examples), {"rule.account_age.new", "rule.account_age.dormant", "rule.account_age.dormant_small", "rule.spike.reason"})
        for language in ("ru", "kz"):
            texts = json.loads((I18N / f"{language}.json").read_text(encoding="utf-8"))
            for key, facts in examples.items():
                with self.subTest(language=language, key=key):
                    text = texts[key].format(**facts)
                    self.assertIn("×9" if key == "rule.spike.reason" else facts["amount_million"], text)

    def send_ring(self):
        """Кольцо A-B-C по 35 баллов и обычный перевод."""
        rows = ["1,2026-11-01 10:00:00,A,B,200000", "2,2026-11-01 11:00:00,B,C,200000",
                "3,2026-11-01 12:00:00,C,A,200000", "4,2026-11-01 13:00:00,Y,Z,100"]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))

    def test_accounts_are_sorted_and_filtered(self):
        self.send_ring()
        ring_reason = accounts()[0]["main_reason"]
        self.assertEqual((ring_reason["rule"], ring_reason["points"]), ("ring", 35))
        self.assertEqual([(a["account"], a["score"], a["level"]) for a in accounts()],
                         [("A", 35, "green"), ("B", 35, "green"), ("C", 35, "green"), ("Y", 0, "green"), ("Z", 0, "green")])
        self.assertIsNone(accounts()[-1]["main_reason"])
        self.assertEqual([a["account"] for a in accounts(min_score=35)], ["A", "B", "C"])
        self.assertEqual(accounts(min_score=36), [])
        self.assertEqual([a["account"] for a in accounts(limit=2)], ["A", "B"])

    def test_bonus_is_never_the_main_reason(self):
        self.send_ring()
        bonus, weak = ({"rule": rule, "points": points} for rule, points in (("bonus", 20), ("fan", 7)))
        floor = {"rule": "floor", "points": 33.4}
        mine().cards["A"]["reasons"] = [floor, bonus, weak]
        self.assertEqual(accounts(limit=1)[0]["main_reason"], weak)

    def test_account_card(self):
        self.send_ring()
        card = account("A")
        self.assertEqual((card["score"], card["reasons"][0]["tx_ids"], card["summary"]["tx_count"]), (35, ["1", "2", "3"], 2))
        with self.assertRaises(LoadError) as caught:
            account("NOBODY")
        self.assertEqual(caught.exception.code, "account_not_found")

    def test_summary_counts_levels(self):
        self.send_ring()
        self.assertEqual(summary(), {"green": 5, "yellow": 0, "red": 0, "threshold": 70, "above": 0, "unchecked": 0,
                                     "has_labels": False})
        self.assertEqual(summary(threshold=35)["above"], 3)

    def test_summary_warns_about_unchecked_rings(self):
        with mock.patch("backend.rules.ring.RING_MAX_STEPS", 1), self.assertLogs("backend.rules.ring", "WARNING"):
            self.send_ring()
        self.assertGreater(summary()["unchecked"], 0)

    def test_old_file_is_whole_until_the_new_one_is_ready(self):
        self.send_ring()
        old = (mine().table, mine().cards, mine().skipped_rows)

        def check(*args):
            self.assertTrue(all(now is before for now, before in zip((mine().table, mine().cards, mine().skipped_rows), old)))
            return run_rules(*args)
        with mock.patch("backend.main.run_rules", side_effect=check) as spy:
            self.send_ring()
        self.assertEqual(spy.call_count, 1)
        self.assertIsNot(mine().skipped_rows, old[2])

    def test_uploads_do_not_mix(self):
        # Второй файл ждёт, пока посчитается первый: иначе таблица могла бы остаться от одного, а пропуски от другого
        running, most = [], []

        def slow(*args):
            running.append(1)
            most.append(len(running))
            time.sleep(0.05)
            running.pop()
            return run_rules(*args)
        with mock.patch("backend.main.run_rules", side_effect=slow):
            threads = [threading.Thread(target=self.send_ring) for _ in range(3)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(most, [1, 1, 1])

    def test_rules_run_once_per_upload(self):
        with mock.patch("backend.main.run_rules", wraps=run_rules) as spy:
            self.send_ring()
            accounts(), account("A"), summary(), ring(), transit()
        self.assertEqual(spy.call_count, 1)

    def test_rejected_file_keeps_old_scores(self):
        self.send_ring()
        cards = mine().cards
        with self.assertRaises(LoadError):
            send("tx_id\n1")
        self.assertIs(mine().cards, cards)

    def test_score_texts_in_both_languages(self):
        for language in ("ru", "kz"):
            texts = json.loads((I18N / f"{language}.json").read_text(encoding="utf-8"))
            self.assertEqual(set(texts["rule_groups"]), set(SCORE_GROUPS))
            self.assertIn("X, Y", texts["rule.bonus.reason"].format(groups="X, Y"))
            self.assertIn("40", texts["rule.floor.structuring"].format(min_score=40, senders=None))
            self.assertIn("12", texts["rule.floor.account_age"].format(min_score=40, senders=12))
            text = texts["rule.floor.drop"].format(min_score=70, senders=25, receivers=5)
            for part in ("70", "25", "5)"):
                self.assertIn(part, text)
            text = texts["rule.propagation.reason"].format(source="ACC1", share_in=0.6, source_score=80, share_percent=60)
            for part in ("ACC1", "60%", "80"):
                self.assertIn(part, text)

    def test_ring_returns_each_ring_once(self):
        rows = ["1,2026-11-01 10:00:00,A,B,200000", "2,2026-11-01 11:00:00,B,C,200000", "3,2026-11-01 12:00:00,C,A,200000"]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        answer = ring()
        self.assertEqual([r["facts"]["cycle"] for r in answer["rings"]], [["A", "B", "C"]])
        self.assertEqual((answer["rings_total"], answer["unchecked"]), (1, 0))
        self.assertEqual([(r["account"], r["rule"], r["points"]) for r in answer["accounts"]],
                         [("A", "ring", 35), ("B", "ring", 35), ("C", "ring", 35)])
        with mock.patch("backend.rules.ring.RING_MAX_STEPS", 1), self.assertLogs("backend.rules.ring", "WARNING"):
            send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        self.assertGreater(ring()["unchecked"], 0)

    def test_ring_answer_is_short_even_with_many_rings(self):
        rows = [f"{x}{a}{b},2026-11-01 1{n}:00:00,{a}{x},{b}{x},200000"
                for x in range(25) for n, (a, b) in enumerate(["AB", "BC", "CA"])]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        answer = ring()
        self.assertEqual((len(answer["accounts"]), len(answer["rings"]), answer["rings_total"]), (20, 20, 25))

    def test_graph_stats_counts_hubs(self):
        rows = [f"{s},2026-11-01 10:00:00,S{s},SHOP,100" for s in range(100)]
        rows += [f"ab{i},2026-11-01 10:00:00,A,B,100" for i in range(2)]
        send("\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        self.assertEqual(graph_stats(), {"nodes": 103, "edges": 101, "hubs": 1})


class HttpTest(unittest.TestCase):
    """Настоящий сервер: статусы и тело ответа, которые увидит браузер."""

    @classmethod
    def setUpClass(cls):
        cls.server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.monotonic() + 10
        while not cls.server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        port = cls.server.servers[0].sockets[0].getsockname()[1]
        cls.url = f"http://127.0.0.1:{port}/api/"

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(10)

    def setUp(self):
        self.browser = build_opener(HTTPCookieProcessor())  # у каждого браузера свои cookie
        main.hits.clear()  # иначе загрузки прошлых тестов съели бы лимит

    def ask(self, path, text=None, field="file", browser=None, cookie=None, address=None, headers=()):
        body = None if text is None else (
            f'--X\r\nContent-Disposition: form-data; name="{field}"; filename="a.csv"\r\n\r\n{text}\r\n--X--\r\n').encode()
        all_headers = {**({"Content-Type": "multipart/form-data; boundary=X"} if body else {}), **dict(headers)}
        if cookie:
            all_headers["Cookie"] = cookie
        if address:
            all_headers["CF-Connecting-IP"] = address
        try:
            with (browser or self.browser).open(Request(self.url + path, body, all_headers), timeout=10) as response:
                return response.status, response.read()
        except HTTPError as error:
            with error:
                return error.code, error.read()

    def assert_error(self, answer, code):
        self.assertEqual((answer[0], json.loads(answer[1])["code"]), (400, code))

    def test_errors_have_status_and_code(self):
        self.assert_error(self.ask("rules/fan"), "no_file")
        self.assert_error(self.ask("rules/ring"), "no_file")
        self.assert_error(self.ask("graph/stats"), "no_file")
        self.assert_error(self.ask("skipped"), "no_file")
        self.assert_error(self.ask("upload", "x", field="wrong"), "bad_request")
        self.assert_error(self.ask("upload", "tx_id\n1"), "missing_columns")
        with mock.patch("backend.main.MAX_FILE_MB", 0.0001):  # около 105 байт
            self.assert_error(self.ask("upload", "x" * 200), "file_too_large")

    def test_everyone_sees_only_own_file(self):
        header, other = "tx_id,timestamp,from_account,to_account,amount", build_opener(HTTPCookieProcessor())
        self.ask("upload", f"{header}\n1,2026-11-01,A,B,10")
        self.ask("upload", f"{header}\n1,2026-11-01,C,D,10", browser=other)
        for browser, names in ((self.browser, ["A", "B"]), (other, ["C", "D"])):
            self.assertEqual([a["account"] for a in json.loads(self.ask("accounts", browser=browser)[1])], names)
        self.assert_error(self.ask("accounts/A", browser=other), "account_not_found")

    def test_refusal_does_not_touch_other_people(self):
        header, other = "tx_id,timestamp,from_account,to_account,amount", build_opener(HTTPCookieProcessor())
        self.ask("upload", "\n".join([header, *(f"{n},2026-11-01,A,B,10" for n in range(9)), "bad,2026-11-01,A,A,10"]))
        before = [self.ask(path) for path in ("skipped", "accounts")]
        self.assertEqual([status for status, _ in before], [200, 200])
        for text in ("tx_id\n1", f"{header}\n1,2026-11-01,C,C,10"):
            self.assertEqual(self.ask("upload", text, browser=other)[0], 400)
        self.assertEqual([self.ask(path) for path in ("skipped", "accounts")], before)

    def test_stranger_without_a_valid_cookie_sees_nothing(self):
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10")
        for path in ("accounts", "accounts/A", "summary", "skipped", "graph/stats", "rules/fan", "rules/ring"):
            with self.subTest(path=path):
                self.assert_error(self.ask(path, browser=build_opener()), "no_file")
                self.assert_error(self.ask(path, browser=build_opener(), cookie="trace_session=made-up"), "session_expired")

    def test_restarted_server_says_so(self):
        for path in ("accounts", "summary", "trail?account=A"):
            old = f"trace_session=00000000.{'x' * 43}"  # id прошлого запуска: данные были в его памяти
            self.assert_error(self.ask(path, browser=build_opener(), cookie=old), "server_restarted")

    def test_server_does_not_accept_an_invented_session_id(self):
        # Иначе можно подсунуть человеку известный id и потом читать его данные
        text = "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10"
        self.ask("upload", text, browser=build_opener(), cookie="trace_session=made-up")
        self.assert_error(self.ask("accounts", browser=build_opener(), cookie="trace_session=made-up"), "session_expired")

    def test_uploads_from_one_address_are_limited(self):
        text = "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10"
        with mock.patch("backend.main.monotonic", return_value=0) as now:
            self.assertEqual([self.ask("upload", text)[0] for _ in range(10)], [200] * 10)
            status, body = self.ask("upload", text, browser=build_opener())  # новый браузер лимит не обходит
            self.assertEqual((status, json.loads(body)), (429, {"code": "too_many_requests"}))
            self.assertEqual(self.ask("accounts")[0], 200)  # смотреть уже загруженное можно
            now.return_value = 60
            self.assertEqual(self.ask("upload", text)[0], 200)

    def test_minute_boundary_does_not_double_the_limit(self):
        # Раньше счётчик обнулялся со сменой минуты: 3 запроса в конце минуты и 3 в начале следующей проходили
        with mock.patch("backend.main.monotonic", return_value=59) as now, mock.patch("backend.main.REQUESTS_PER_MINUTE", 3):
            self.assertEqual([self.ask("summary")[0] for _ in range(3)], [400] * 3)
            now.return_value = 61
            self.assertEqual(self.ask("summary")[0], 429)
            now.return_value = 119  # через 60 секунд первые три вышли из окна
            self.assertEqual(self.ask("summary")[0], 400)

    def test_other_requests_are_limited_too(self):
        with mock.patch("backend.main.monotonic", return_value=0), mock.patch("backend.main.REQUESTS_PER_MINUTE", 3):
            self.assertEqual([self.ask("summary")[0] for _ in range(4)], [400, 400, 400, 429])

    def test_address_header_is_trusted_only_on_render(self):
        with mock.patch("backend.main.monotonic", return_value=0), mock.patch("backend.main.REQUESTS_PER_MINUTE", 1):
            # Без Render заголовок может прислать кто угодно, и каждый запрос выглядел бы новым посетителем
            self.assertEqual([self.ask("summary", address=ip)[0] for ip in ("1.1.1.1", "2.2.2.2")], [400, 429])
            main.hits.clear()
            with mock.patch.dict("os.environ", RENDER="true"):
                self.assertEqual([self.ask("summary", address=ip)[0] for ip in ("1.1.1.1", "2.2.2.2", "1.1.1.1")], [400, 400, 429])

    def test_other_sites_cannot_replace_the_file(self):
        def text(account):
            return f"tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,{account},B,10"
        own = "http://" + self.url.split("/")[2]
        for headers in ({}, {"Origin": own}, {"Origin": "https://proxy.example", "Sec-Fetch-Site": "same-origin"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.ask("upload", text("MINE"), headers=headers)[0], 200)
        for headers in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": own + "0"},
                        {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site", "Origin": own}):
            with self.subTest(headers=headers):
                status, answer = self.ask("upload", text("EVIL"), headers=headers)
                self.assertEqual((status, json.loads(answer)["code"]), (403, "foreign_site"))
        self.assertIn(b"MINE", self.ask("accounts")[1])

    def test_no_room_for_the_file_keeps_the_old_one(self):
        header = "tx_id,timestamp,from_account,to_account,amount"
        self.ask("upload", f"{header}\n1,2026-11-01,OLD,B,10")
        with mock.patch("backend.main.sessions.save", return_value=None):
            status, answer = self.ask("upload", f"{header}\n1,2026-11-01,NEW,B,10")
        self.assertEqual((status, json.loads(answer)["code"]), (503, "storage_full"))
        self.assertIn(b"OLD", self.ask("accounts")[1])

    def test_files_remember_the_address(self):
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10")
        self.assertEqual([session.address for session in main.sessions.stored.values()][-1:], ["127.0.0.1"])

    def test_busy_server_refuses_instead_of_waiting(self):
        header = "tx_id,timestamp,from_account,to_account,amount"
        self.ask("upload", "\n".join([header, *(f"{n},2026-11-01,A,B,10" for n in range(9)), "bad,2026-11-01,A,A,10"]))
        before = [self.ask(path) for path in ("skipped", "accounts")]
        with main.upload_lock, mock.patch("backend.main.UPLOAD_WAIT_SECONDS", 0.05):
            status, body = self.ask("upload", f"{header}\n1,2026-11-01,C,D,10")
        self.assertEqual((status, json.loads(body)), (503, {"code": "server_busy"}))
        self.assertEqual([self.ask(path) for path in ("skipped", "accounts")], before)

    def test_waiting_uploads_do_not_slow_down_other_requests(self):
        # Каждая ждущая загрузка занимает поток сервера, а их 40: простые запросы ждали вместе с загрузками
        answers = []
        def send_file():
            answers.append(self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10")[0])
        threads = [threading.Thread(target=send_file) for _ in range(45)]
        with (mock.patch("backend.main.UPLOADS_PER_MINUTE", 100), mock.patch("backend.main.UPLOAD_WAIT_SECONDS", 3),
              main.upload_lock):
            for thread in threads:
                thread.start()
            time.sleep(1)
            began = time.monotonic()
            self.ask("summary")
            seconds = time.monotonic() - began
            refused = len(answers)
        for thread in threads:
            thread.join(10)
        self.assertLess(seconds, 1)
        self.assertEqual(refused, 39)  # ждут только 6, остальным отказали сразу
        self.assertEqual(answers[:39], [503] * 39)
        main.hits.clear()
        self.assertEqual(self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10")[0], 200)

    def send_slowly(self, length, start=b""):
        """Объявляет тело, присылает только его начало и ждёт. Возвращает ответ сервера и секунды."""
        host, port = self.url.split("/")[2].split(":")
        began = time.monotonic()
        with contextlib.closing(socket.create_connection((host, int(port)), 5)) as connection:
            connection.sendall(b"POST /api/upload HTTP/1.1\r\nHost: x\r\nContent-Type: multipart/form-data; boundary=X\r\n"
                               b"Content-Length: " + length + b"\r\n\r\n" + start)
            answer = b""
            while part := connection.recv(1000):  # пустой ответ: сервер закрыл соединение
                answer += part
        return answer, time.monotonic() - began

    def test_server_does_not_read_a_refused_body_forever(self):
        with mock.patch("backend.main.REFUSE_SECONDS", 0.3):
            answer, seconds = self.send_slowly(b"1000000000000", b"x" * 1000)
        self.assertIn(b"file_too_large", answer)
        self.assertLess(seconds, 3)

    def test_silent_upload_is_closed(self):
        with mock.patch("backend.deadline.BODY_SECONDS", 0.3):
            answer, seconds = self.send_slowly(b"5000", b"--X\r\n")
        self.assertIn(b"400 Bad Request", answer)
        self.assertLess(seconds, 3)

    def test_private_data_is_not_cached(self):
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10")
        for path in ("accounts", "accounts/A", "skipped", "nope"):
            with self.subTest(path=path):
                try:
                    headers = self.browser.open(self.url + path, timeout=10).headers
                except HTTPError as error:
                    headers = error.headers
                    error.close()
                self.assertEqual(headers["Cache-Control"], "no-store")

    def test_huge_body_is_refused_before_it_reaches_the_disk(self):
        header = "tx_id,timestamp,from_account,to_account,amount"
        self.ask("upload", f"{header}\n1,2026-11-01,A,B,10")
        with mock.patch("starlette.formparsers.MultiPartParser.parse", side_effect=AssertionError("файл начали разбирать")):
            status, body = self.ask("upload", "x" * 12 * 1024 * 1024)
        self.assertEqual((status, json.loads(body)), (400, {"code": "file_too_large", "max_mb": 10}))
        self.assertEqual(self.ask("accounts")[0], 200)
        self.assert_error(self.ask("skipped"), "no_file")  # как и при других отказах, прошлый список не показываем

    def test_body_of_unknown_size_is_refused(self):
        # Без Content-Length размер заранее не узнать, браузеры его присылают всегда
        address = self.url.split("/")[2]
        with contextlib.closing(HTTPConnection(address, timeout=10)) as connection:
            connection.request("POST", "/api/upload", iter([b"x"]), {"Content-Type": "multipart/form-data; boundary=X"},
                               encode_chunked=True)
            response = connection.getresponse()
            self.assertEqual((response.status, json.loads(response.read())), (411, {"code": "bad_request"}))

    def test_security_headers(self):
        root = self.url.removesuffix("api/")
        for path in ("api/summary", "docs"):
            try:
                headers = build_opener().open(root + path, timeout=10).headers
            except HTTPError as error:
                headers = error.headers
                error.close()
            with self.subTest(path=path):
                self.assertEqual((headers["X-Content-Type-Options"], headers["X-Frame-Options"]), ("nosniff", "DENY"))
                # Страница /docs берёт скрипты с чужого сайта, строгие правила её сломали бы
                self.assertEqual("default-src 'self'" in (headers["Content-Security-Policy"] or ""), path != "docs")

    def test_health_says_only_ok(self):
        with self.browser.open(self.url + "health", timeout=10) as response:
            self.assertEqual((response.status, json.loads(response.read())), (200, {"status": "ok"}))
            self.assertIsNone(response.headers["Set-Cookie"])

    def test_health_answers_while_all_threads_are_busy(self):
        # Render ждёт ответа 5 секунд, а после минуты неудач перезапускает сервер вместе со всеми данными
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10")
        release = threading.Event()
        threads = [threading.Thread(target=self.ask, args=("trail?account=A",)) for _ in range(45)]  # потоков у сервера 40
        with mock.patch("backend.main.trail", side_effect=lambda *_: release.wait(9) and {}):
            for thread in threads:
                thread.start()
            time.sleep(1)
            began = time.monotonic()
            status, _ = self.ask("health")
            seconds = time.monotonic() - began
            release.set()
            for thread in threads:
                thread.join(10)
        self.assertEqual(status, 200)
        self.assertLess(seconds, 1)

    def test_render_file(self):
        text = (main.FRONTEND.parent / "render.yaml").read_text(encoding="utf-8")
        for line in ("plan: free", "startCommand: python -m backend", "healthCheckPath: /api/health", "value: production"):
            self.assertIn(line, text)
        for key in ("GEMINI_API_KEY", "GROQ_API_KEY"):
            self.assertRegex(text, rf"- key: {key}\n\s+sync: false")  # значение вводят в панели Render, в файле его нет

    def test_page_and_its_files(self):
        root = "http://" + self.url.split("/")[2]
        for path, kind in (("/", "text/html"), ("/static/i18n/ru.json", "application/json"),
                           ("/static/js/main.js", "text/javascript"), ("/static/fonts/Exo2-cyrillic-ext.woff2", "font/woff2")):
            with self.subTest(path=path), build_opener().open(root + path, timeout=10) as response:
                self.assertEqual(response.headers.get_content_type(), kind)
                self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])
        with mock.patch.object(self, "url", root):  # код сервера и данные через /static не достать
            for path in ("/static/%2e%2e/backend/config.py", "/static/nothing.js"):
                self.assertEqual(self.ask(path)[0], 404)

    def test_trail_of_own_file_only(self):
        header, other = "tx_id,timestamp,from_account,to_account,amount", build_opener(HTTPCookieProcessor())
        self.assert_error(self.ask("trail?account=A"), "no_file")
        self.ask("upload", f"{header}\n1,2026-11-01,A,B,10")
        self.ask("upload", f"{header}\n1,2026-11-01,C,D,10", browser=other)
        status, body = self.ask("trail?account=A")
        self.assertEqual((status, [node["account"] for node in json.loads(body)["nodes"]]), (200, ["A", "B"]))
        self.assert_error(self.ask("trail?account=C"), "account_not_found")
        self.assert_error(self.ask("trail"), "bad_request")

    def test_demo_file(self):
        with mock.patch.object(self, "url", self.url.removesuffix("api/")):
            status, body = self.ask("demo.csv")
        self.assertEqual((status, body), (200, (main.FRONTEND.parent / "data" / "demo.csv").read_bytes()))

    def test_texts_exist_in_both_languages(self):
        def keys(texts, start=""):
            return {name for key, value in texts.items()
                    for name in (keys(value, f"{start}{key}/") if isinstance(value, dict) else [start + key])}
        ru, kz = (keys(json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))) for lang in ("ru", "kz"))
        self.assertEqual(ru ^ kz, set())

    def test_only_one_api_page_is_open(self):
        with mock.patch.object(self, "url", self.url.removesuffix("api/")):
            self.assertEqual([self.ask(path)[0] for path in ("docs", "redoc")], [200, 404])

    def test_cookie_is_hidden_from_scripts(self):
        body = b'--X\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n' \
               b'tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10\r\n--X--\r\n'
        for proto, secure in (("http", False), ("https", True)):
            headers = {"Content-Type": "multipart/form-data; boundary=X", "X-Forwarded-Proto": proto}
            with build_opener().open(Request(self.url + "upload", body, headers), timeout=10) as response:
                cookie = response.headers["Set-Cookie"] or ""
            self.assertIn("httponly", cookie.lower())
            self.assertIn("samesite=lax", cookie.lower())
            self.assertEqual("secure" in cookie.lower(), secure)

    def test_every_error_has_a_code(self):
        for path, status, code in (("nothing", 404, "not_found"), ("upload", 405, "bad_request")):
            answer = self.ask(path)
            self.assertEqual((answer[0], json.loads(answer[1])["code"]), (status, code))
        with mock.patch("backend.main.load_csv", side_effect=RuntimeError("секрет")), self.assertLogs("uvicorn.error", "ERROR"):
            status, body = self.ask("upload", "x")
        self.assertEqual((status, json.loads(body)), (500, {"code": "internal_error"}))  # подробности только в логе

    def test_scoring_requests_with_wrong_values(self):
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10")
        for path in ("accounts?limit=0", "accounts?limit=501", "accounts?min_score=abc", "accounts?min_score=101", "summary?threshold=-1"):
            with self.subTest(path=path):
                self.assert_error(self.ask(path), "bad_request")
        self.assert_error(self.ask("accounts/NOBODY"), "account_not_found")

    RING = "\n".join(["tx_id,timestamp,from_account,to_account,amount",
                      *(f"{n},2026-11-0{n + 1} 10:00:00,ACC1000{n},ACC1000{(n + 1) % 3},900000" for n in range(3))])

    LABELS = "main_account,is_suspicious,scheme\nACC10000,1,ring\nACC10001,0,honest\nGHOST,1,drop"

    def test_metrics_need_a_file_and_labels(self):
        self.assert_error(self.ask("metrics"), "no_file")
        self.assert_error(self.ask("labels", self.LABELS), "no_file")
        self.ask("upload", self.RING)
        self.assert_error(self.ask("metrics"), "no_labels")
        self.assertEqual(self.ask("labels", self.LABELS)[0], 200)
        self.assert_error(self.ask("metrics?threshold=101"), "bad_request")

    def test_metrics_of_own_file(self):
        self.ask("upload", self.RING)
        self.ask("labels", self.LABELS)
        scores = {card["account"]: card["score"] for card in json.loads(self.ask("accounts")[1])}
        found = json.loads(self.ask(f"metrics?threshold={scores['ACC10000']}")[1])  # ровно на пороге
        self.assertEqual((found["tp"], found["fn"], found["not_in_data"]), (1, 0, 1))
        found = json.loads(self.ask("metrics?threshold=100")[1])
        self.assertEqual((found["precision"], found["recall"]), (None, 0))
        self.assertEqual([row["account"] for row in found["missed"]], ["ACC10000"])

    def test_labels_change_nothing_else(self):
        self.ask("upload", self.RING)
        pages = ("accounts", "accounts/ACC10000", "summary", "trail?account=ACC10000", "skipped", "accounts/ACC10000/explain")
        before = [self.ask(path) for path in pages]
        self.assertEqual({status for status, _ in before}, {200})
        self.assertEqual(self.ask("labels", self.LABELS)[0], 200)
        after = [self.ask(path) for path in pages]
        self.assertEqual(json.loads(after[2][1]), {**json.loads(before[2][1]), "has_labels": True})  # только сам признак
        self.assertEqual(after[:2] + after[3:], before[:2] + before[3:])

    def test_new_file_resets_labels(self):
        self.ask("upload", self.RING)
        self.ask("labels", self.LABELS)
        self.assertEqual(self.ask("upload", "tx_id\n1")[0], 400)  # файл не приняли: прошлый и его разметка на месте
        self.assertEqual(self.ask("metrics")[0], 200)
        self.ask("upload", self.RING)
        self.assert_error(self.ask("metrics"), "no_labels")

    def test_labels_belong_to_one_browser(self):
        other = build_opener(HTTPCookieProcessor())
        self.ask("upload", self.RING)
        self.ask("upload", self.RING, browser=other)
        self.ask("labels", self.LABELS)
        self.assert_error(self.ask("metrics", browser=other), "no_labels")

    def test_wrong_labels_keep_the_old_ones(self):
        self.ask("upload", self.RING)
        self.ask("labels", self.LABELS)
        before = [self.ask(path) for path in ("metrics", "skipped")]
        self.assertEqual({status for status, _ in before}, {200})
        self.assert_error(self.ask("labels", "main_account\nA"), "missing_columns")
        self.assert_error(self.ask("labels", "main_account,is_suspicious,scheme"), "empty_file")
        with mock.patch("backend.main.MAX_FILE_MB", 0.0001):
            self.assert_error(self.ask("labels", "x" * 200), "file_too_large")
        self.assert_error(self.ask("labels", "x" * 11 * 1024 * 1024), "file_too_large")
        with mock.patch("backend.main.sessions.save", return_value=None):
            self.assertEqual(json.loads(self.ask("labels", self.LABELS)[1])["code"], "storage_full")
        self.assertEqual([self.ask(path) for path in ("metrics", "skipped")], before)

    def test_labels_share_the_upload_limit(self):
        self.ask("upload", self.RING)
        self.assertEqual([self.ask("labels", self.LABELS)[0] for _ in range(10)], [200] * 9 + [429])

    def test_long_lists_are_cut(self):
        self.ask("upload", self.RING)
        self.ask("labels", self.LABELS)
        with mock.patch("backend.main.MAX_ACCOUNTS_IN_ANSWER", 1):
            found = json.loads(self.ask("metrics?threshold=0")[1])
        self.assertEqual((found["fp"], len(found["false_alarms"])), (2, 1))

    def test_demo_labels(self):
        with mock.patch.object(self, "url", self.url.removesuffix("api/")):
            status, body = self.ask("demo_labels.csv")
        self.assertEqual((status, body), (200, (main.FRONTEND.parent / "data" / "answers.csv").read_bytes()))

    # Дробление, оценка от 40: шесть переводов по 900 000 ₸ за три дня
    BANK = "\n".join(["tx_id,timestamp,from_account,to_account,amount",
                      *(f"{n},2026-11-0{n // 2 + 1} {10 + n % 2 * 4}:00:00,ACC10000,ACC10001,900000" for n in range(6))])
    # Каждый день через 10 минут после первого перевода на кошелёк приходит столько же по курсу 500
    CRYPTO = "\n".join(["tx_id,timestamp,from_wallet,to_wallet,amount,currency",
                        *(f"C{n},2026-11-0{n + 1} 10:10:00,S,<img src=x>,1800,USDT" for n in range(3))])

    def crypto(self, path="crypto", **options):
        status, body = self.ask(path, **options)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_crypto_links_of_risky_accounts(self):
        self.ask("upload", self.BANK)
        self.assertEqual([self.crypto(), self.crypto("accounts/ACC10000/crypto")], [None, None])  # ещё не загружали
        status, body = self.ask("crypto", self.CRYPTO)
        self.assertEqual((status, json.loads(body)), (200, {"total": 3, "accepted": 3, "skipped": 0, "reasons": {}}))
        short = {"account": "ACC10000", "wallet": "<img src=x>", "match_count": 3, "total_kzt": 2_700_000}
        self.assertEqual(self.crypto(), [short])
        [link] = self.crypto("accounts/acc10000/crypto")
        self.assertEqual({name: link[name] for name in short}, short)
        self.assertEqual([(m["bank_tx_id"], m["crypto_tx_id"]) for m in link["matches"]], [("0", "C0"), ("2", "C1"), ("4", "C2")])
        self.assertEqual(self.crypto("accounts/ACC10001/crypto"), [])
        self.assert_error(self.ask("accounts/NOBODY/crypto"), "account_not_found")

    def test_accounts_with_low_score_are_not_checked(self):
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01 10:00,A,B,900000\n2,2026-11-02 10:00,A,B,900000")
        self.assertEqual(self.ask("crypto", self.CRYPTO)[0], 200)
        self.assertEqual(self.crypto(), [])

    def test_crypto_needs_a_bank_file(self):
        for answer in (self.ask("crypto", self.CRYPTO), self.ask("crypto"), self.ask("accounts/ACC10000/crypto")):
            self.assert_error(answer, "no_file")

    def test_crypto_changes_nothing_else(self):
        self.ask("upload", self.BANK)
        self.ask("labels", self.LABELS)
        pages = ("accounts", "accounts/ACC10000", "summary", "trail?account=ACC10000", "skipped", "accounts/ACC10000/explain",
                 "accounts/ACC10000/report.csv", "metrics")
        before = [self.ask(path) for path in pages]
        self.assertEqual({status for status, _ in before}, {200})
        self.assertEqual(self.ask("crypto", self.CRYPTO)[0], 200)
        self.assertEqual([self.ask(path) for path in pages], before)

    def test_only_a_new_bank_file_resets_crypto(self):
        self.ask("upload", self.BANK)
        self.ask("crypto", self.CRYPTO)
        before = self.crypto()
        self.assertTrue(before)
        self.assertEqual(self.ask("upload", "tx_id\n1")[0], 400)  # файл не приняли: прошлый и его связи на месте
        self.assertEqual(self.ask("labels", self.LABELS)[0], 200)
        self.assertEqual(self.crypto(), before)
        self.ask("upload", self.BANK)
        self.assertIsNone(self.crypto())

    def test_crypto_belongs_to_one_browser(self):
        other = build_opener(HTTPCookieProcessor())
        self.ask("upload", self.BANK)
        self.ask("upload", self.BANK, browser=other)
        self.ask("crypto", self.CRYPTO)
        self.assertIsNone(self.crypto(browser=other))
        self.assertIsNone(self.crypto("accounts/ACC10000/crypto", browser=other))

    def test_wrong_crypto_file_keeps_the_old_links(self):
        self.ask("upload", self.BANK)
        self.ask("crypto", self.CRYPTO)
        before = [self.ask(path) for path in ("crypto", "skipped")]
        self.assert_error(self.ask("crypto", "tx_id\n1"), "missing_columns")
        self.assert_error(self.ask("crypto", self.CRYPTO.replace("USDT", "BTC")), "too_many_broken")
        self.assert_error(self.ask("crypto", "x" * 11 * 1024 * 1024), "file_too_large")
        with mock.patch("backend.main.MAX_FILE_MB", 0.0001):
            self.assert_error(self.ask("crypto", self.CRYPTO), "file_too_large")
        with mock.patch("backend.crypto.CRYPTO_MAX_CANDIDATES", 1):
            self.assert_error(self.ask("crypto", self.CRYPTO), "too_many_candidates")
        with mock.patch("backend.main.sessions.save", return_value=None):
            self.assertEqual(json.loads(self.ask("crypto", self.CRYPTO)[1])["code"], "storage_full")
        self.assertEqual([self.ask(path) for path in ("crypto", "skipped")], before)

    def test_crypto_shares_the_upload_limit(self):
        self.ask("upload", self.BANK)
        for _ in range(10):
            self.crypto()  # чтение списка загрузкой не считается
        self.assertEqual([self.ask("crypto", self.CRYPTO)[0] for _ in range(10)], [200] * 9 + [429])

    def test_demo_crypto(self):
        with mock.patch.object(self, "url", self.url.removesuffix("api/")):
            status, body = self.ask("demo_crypto.csv")
            self.assertEqual(self.ask("demo_crypto_labels.csv")[0], 404)  # ответы наружу не отдаём
        self.assertEqual((status, body), (200, (main.FRONTEND.parent / "data" / "demo_crypto.csv").read_bytes()))

    def explain(self, account="ACC10000", lang="ru"):
        status, body = self.ask(f"accounts/{account}/explain?lang={lang}")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_explanation_without_keys_is_a_template(self):
        self.ask("upload", self.RING)
        for lang, word in (("ru", "Похоже на кольцо"), ("kz", "тұйық тізбекке ұқсайды")):
            answer = self.explain(lang=lang)
            self.assertEqual((set(answer), answer["source"], answer["steps_used"]), ({"text", "steps_used", "source", "evidence"}, "template", [1, 2, 3]))
            self.assertIn(word, answer["text"])
        self.assertEqual(json.loads(self.ask("accounts/ACC10000/explain")[1]), self.explain())  # язык по умолчанию

    EVIDENCE = [{"step": n + 1, "tx_ids": [str(n)], "transfers": [
        {"tx_id": str(n), "timestamp": f"2026-11-0{n + 1} 10:00:00", "from": f"ACC1000{n}", "to": f"ACC1000{(n + 1) % 3}",
         "amount": 900000.0, "currency": "KZT"}]} for n in range(3)]

    def test_evidence_does_not_depend_on_who_explains(self):
        good = "Деньги прошли по кругу из 3 счетов. Счёт ACC10000 требует проверки."
        for silent, source in (((), "gemini"), (("gemini",), "groq"), (("gemini", "groq"), "template")):
            def ask(provider, messages):
                if provider in silent:
                    raise NoAnswer("timeout")
                return good
            with self.subTest(source), mock.patch("backend.explain.ask", side_effect=ask) as spy:
                self.ask("upload", self.RING)
                fresh, cached = self.explain(), self.explain()
                self.assertEqual((fresh["source"], fresh["evidence"]), (source, self.EVIDENCE))
                self.assertEqual((cached, spy.call_count), (fresh, len(silent) + (source != "template")))

    def test_evidence_belongs_to_own_file(self):
        other = build_opener(HTTPCookieProcessor())
        self.ask("upload", self.RING)
        self.assertEqual(self.explain()["evidence"], self.EVIDENCE)
        self.ask("upload", self.RING.replace("2026-11-0", "2026-12-0").replace("\n0,", "\nX0,"), browser=other)
        self.assertEqual(self.explain()["evidence"], self.EVIDENCE)  # чужая загрузка ничего не меняет
        self.assertEqual(json.loads(self.ask("accounts/ACC10000/explain", browser=other)[1])["evidence"][0]["tx_ids"], ["X0"])
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n9,2026-11-01,ACC10000,B,10")
        self.assertEqual(self.explain()["evidence"], [])  # новый файл: тот же счёт, старых ссылок нет

    def test_explanation_errors(self):
        self.assert_error(self.ask("accounts/ACC10000/explain"), "no_file")
        self.ask("upload", self.RING)
        self.assert_error(self.ask("accounts/ACC10000/explain?lang=en"), "bad_language")
        self.assert_error(self.ask("accounts/NOBODY/explain"), "account_not_found")
        self.assert_error(self.ask("accounts/ACC10000/explain", browser=build_opener()), "no_file")

    def test_explanation_cache_belongs_to_the_file(self):
        good = "Деньги прошли по кругу из 3 счетов. Счёт ACC10000 требует проверки."
        with mock.patch("backend.explain.ask", return_value=good) as ask:
            self.ask("upload", self.RING)
            self.assertEqual([self.explain(name)["source"] for name in ("ACC10000", "acc10000")], ["gemini"] * 2)
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(self.ask("upload", "tx_id\n1")[0], 400)  # файл не приняли, прошлые данные на месте
            self.explain()
            self.assertEqual(ask.call_count, 1)
            self.ask("upload", self.RING)
            self.explain()
            self.assertEqual(ask.call_count, 2)

    def test_late_answer_does_not_get_into_the_new_file(self):
        def slow(*_):
            asked.set()
            loaded.wait(10)
            return "Деньги прошли по кругу из 3 счетов. Счёт ACC10000 требует проверки."
        asked, loaded, late = threading.Event(), threading.Event(), []
        self.ask("upload", self.RING)
        with mock.patch("backend.explain.ask", slow):
            thread = threading.Thread(target=lambda: late.append(self.explain()))
            thread.start()
            self.assertTrue(asked.wait(10))
            self.ask("upload", self.RING.replace("900000", "800000"))
            loaded.set()
            thread.join(10)
        self.assertEqual(late[0]["source"], "gemini")
        self.assertEqual(self.explain()["source"], "template")  # новый файл: ключей нет, старого ответа тоже

    def test_explanations_have_their_own_limit(self):
        self.ask("upload", self.RING)
        with mock.patch("backend.main.monotonic", return_value=0), mock.patch("backend.main.EXPLAINS_PER_MINUTE", 2):
            main.hits.clear()
            self.assertEqual([self.ask("accounts/ACC10000/explain")[0] for _ in range(3)], [200, 200, 429])
            self.assertEqual(self.ask("accounts")[0], 200)

    def test_account_number_in_other_case(self):
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,Acc1,B,10\n2,2026-11-01,b,Acc1,10")
        self.assertEqual(json.loads(self.ask("accounts/aCC1")[1])["account"], "Acc1")
        self.assertIn("Acc1", [node["account"] for node in json.loads(self.ask("trail?account=ACC1")[1])["nodes"]])
        for name in ("B", "b"):  # разные счета: точное совпадение важнее
            self.assertEqual(json.loads(self.ask(f"accounts/{name}")[1])["account"], name)

    def report(self, account, lang="ru", browser=None):
        with (browser or self.browser).open(f"{self.url}accounts/{quote(account)}/report.csv?lang={lang}", timeout=10) as response:
            text = response.read().decode("utf-8-sig")
            return list(csv.reader(io.StringIO(text, newline=""), delimiter=";")), response.headers

    def test_report_has_every_transfer_of_the_account(self):
        self.ask("upload", (main.FRONTEND.parent / "data" / "demo.csv").read_text(encoding="utf-8"))
        number = lambda text: float(text.replace(",", "."))
        for account in ("ACC72141", "ACC79130", "ACC28017", "ACC69617", "ACC96277"):
            with self.subTest(account):
                card = json.loads(self.ask(f"accounts/{account}")[1])["summary"]
                (header, *rows), headers = self.report(account)
                self.assertEqual(header, ["tx_id", "Дата", "Откуда", "Куда", "Сумма", "Валюта", "Сумма в тенге", "Шаг или правило"])
                self.assertEqual(headers["Content-Disposition"], f'attachment; filename="trace_{account}.csv"')
                self.assertEqual(len(rows), card["tx_count"])
                self.assertEqual([row[1] for row in rows], sorted(row[1] for row in rows))
                for side, name in ((3, "in_kzt"), (2, "out_kzt")):
                    self.assertAlmostEqual(sum(number(row[6]) for row in rows if row[side] == account), card[name], delta=1)
                # Шаги и правила те же, что в «Основании». Переводы кольца между чужими счетами сюда не входят
                texts = json.loads((I18N / "ru.json").read_text(encoding="utf-8"))
                marks = {}
                for one in self.explain(account)["evidence"]:
                    for tx_id in one["tx_ids"]:
                        marks.setdefault(tx_id, []).append(f"Шаг {one['step']}" if "step" in one else texts["rule_names"][one["rule"]])
                self.assertEqual([row[7] for row in rows], [", ".join(marks.get(row[0], [])) for row in rows])
        self.assertEqual(self.report("ACC72141", "kz")[0][0][1:4], ["Күні", "Қайдан", "Қайда"])
        ring = {row[0]: row for row in self.report("ACC29257")[0]}
        self.assertEqual(ring["TX008843"][4:], ["5544,53", "USD", "2772265", "Шаг 5"])  # запятая: русский Excel видит число

    def test_report_is_safe_to_open(self):
        rows = ["=1+1,2026-11-01,Счёт_1,B,10", '"x,=1+1",2026-11-02 10:30,Счёт_1,B,10.5']
        self.ask("upload", "\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        (_, first, second), headers = self.report("Счёт_1")
        self.assertEqual(first, ["'=1+1", "2026-11-01", "Счёт_1", "B", "10", "KZT", "10", ""])
        self.assertEqual((second[0], second[1], second[4]), ("x,'=1+1", "2026-11-02 10:30:00", "10,5"))
        self.assertEqual(headers["Content-Disposition"], 'attachment; filename="trace______1.csv"')

    def test_report_errors(self):
        self.assert_error(self.ask("accounts/A/report.csv"), "no_file")
        self.ask("upload", self.RING)
        self.assert_error(self.ask("accounts/NOBODY/report.csv"), "account_not_found")
        self.assert_error(self.ask("accounts/..%2F..%2FACC10000/report.csv"), "account_not_found")
        self.assert_error(self.ask("accounts/ACC10000/report.csv?lang=en"), "bad_request")
        self.assert_error(self.ask("accounts/ACC10000/report.csv", browser=build_opener()), "no_file")
        other = build_opener(HTTPCookieProcessor())
        self.ask("upload", "tx_id,timestamp,from_account,to_account,amount\n1,2026-11-01,A,B,10", browser=other)
        self.assert_error(self.ask("accounts/ACC10000/report.csv", browser=other), "account_not_found")

    def test_skipped_file_does_not_run_formulas(self):
        # Excel выполняет ячейку, которая начинается с =, +, - или @. Числа при этом портить нельзя.
        rows = ["1,2026-11-01,=HYPERLINK(1),=HYPERLINK(1),5", "2,2026-11-01,@a,B,-500", "3,2026-11-01,A,B,+5+1"]
        self.ask("upload", "\n".join(["tx_id,timestamp,from_account,to_account,amount", *rows]))
        lines = self.ask("skipped")[1].decode("utf-8-sig").splitlines()[1:]
        self.assertEqual([line.split(";")[2:] for line in lines], [
            ["1", "2026-11-01", "'=HYPERLINK(1)", "'=HYPERLINK(1)", "5"], ["2", "2026-11-01", "'@a", "B", "-500"],
            ["3", "2026-11-01", "A", "B", "'+5+1"]])

    def test_formula_inside_a_cell_does_not_run_either(self):
        # Excel в другой стране делит строку по запятой или табуляции, и середина поля становится началом ячейки
        fields = ["x,=1+1", "x,=cmd|' /C calc'!A0", "x\t=1+1", "x\n=1+1", "x, =1+1", 'x,"=1+1"', "x,@SUM(1)", "x;=1+1", " =1+1",
                  "\uff1d1+1", "x,\uff0b1+1", "\uff201", "\u200b=1+1"]
        out = io.StringIO()
        csv.writer(out).writerows([["tx_id", "timestamp", "from_account", "to_account", "amount"],
                                   *([n, "2026-11-01", "A", field, "-1,50"] for n, field in enumerate(fields))])
        self.ask("upload", out.getvalue())
        text = self.ask("skipped")[1].decode("utf-8-sig")
        for delimiter in ";,\t":
            cells = [cell for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) for cell in row]
            with self.subTest(delimiter=delimiter):
                self.assertEqual([cell for cell in cells if cell.strip(" \t\n\u200b")[:1] in tuple("=+@\uff1d\uff0b\uff20")], [])
        self.assertEqual(text.count(";-1,50"), len(fields))  # отрицательную сумму не портим

    def test_skipped_rows_can_be_downloaded_even_after_refusal(self):
        header = "tx_id,timestamp,from_account,to_account,amount"
        status, body = self.ask("upload", f"{header}\n1,2026-11-01 10:00,A,A,5")
        self.assertEqual((status, json.loads(body)["code"]), (400, "too_many_broken"))
        self.assertNotIn("skipped_rows", json.loads(body))
        status, body = self.ask("skipped?lang=ru")
        self.assertEqual(status, 200)
        self.assertEqual(body.decode("utf-8-sig").splitlines(), [
            "line;reason;tx_id;timestamp;from_account;to_account;amount",
            "2;Перевод самому себе;1;2026-11-01 10:00;A;A;5"])


if __name__ == "__main__":
    unittest.main()
