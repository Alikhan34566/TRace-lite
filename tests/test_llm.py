"""Запуск из корня проекта: python -m unittest tests.test_llm. Настоящих запросов нет: только заглушка и сервер на этом компьютере."""
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import llm
from backend.config import PROVIDERS

KEY = "secret-key-123"
ORDER = [{"role": "system", "content": "правила"}, {"role": "user", "content": "данные"}]


def answer(text="Ответ.", finish="stop"):
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}]}


class LocalServer:
    """Сервер на 127.0.0.1, который отвечает так, как скажет тест, и запоминает запросы."""

    def __init__(self, reply):
        self.seen = seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                seen.append((dict(self.headers), json.loads(body)))
                try:
                    reply(self)
                except OSError:  # наш код уже не ждёт ответа
                    pass

            do_GET = lambda self: seen.append((dict(self.headers), None))
            log_message = lambda *_: None

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def send(status, body=b"", **headers):
    def reply(handler):
        handler.send_response(status)
        for name, value in {"Content-Length": len(body), **headers}.items():
            handler.send_header(name, str(value))
        handler.end_headers()
        handler.wfile.write(body)
    return reply


class LlmTest(unittest.TestCase):
    def setUp(self):
        keys = mock.patch.dict(os.environ, {"GEMINI_API_KEY": KEY, "GROQ_API_KEY": KEY})
        keys.start()
        self.addCleanup(keys.stop)

    def server(self, reply):
        server = LocalServer(reply)
        self.addCleanup(server.close)
        address = mock.patch.dict(PROVIDERS["gemini"], url=server.url)
        address.start()
        self.addCleanup(address.stop)
        return server

    def fails(self, kind):
        with self.assertLogs("backend.llm", "WARNING") as logs, self.assertRaises(llm.NoAnswer) as caught:
            llm.ask("gemini", ORDER)
        self.assertEqual(caught.exception.kind, kind)
        self.assertEqual([record.getMessage() for record in logs.records], [f"gemini: {kind}"])
        return logs

    def test_good_answer(self):
        server = self.server(send(200, json.dumps(answer("Всё ясно.")).encode()))
        self.assertEqual(llm.ask("gemini", ORDER), "Всё ясно.")
        [(headers, body)] = server.seen
        self.assertEqual(headers["Authorization"], f"Bearer {KEY}")
        self.assertNotIn("urllib", headers["User-Agent"])
        self.assertEqual(body["messages"], ORDER)

    def test_missing_key_skips_the_provider(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}), mock.patch("backend.llm.post") as post, \
                self.assertNoLogs("backend.llm"), self.assertRaises(llm.NoAnswer) as caught:
            llm.ask("gemini", ORDER)
        self.assertEqual(caught.exception.kind, "no_key")
        post.assert_not_called()

    def test_each_provider_gets_its_own_parameters(self):
        self.assertEqual(list(PROVIDERS), ["gemini", "groq"])
        with mock.patch("backend.llm.post", return_value=answer()) as post:
            for name in PROVIDERS:
                llm.ask(name, ORDER)
        (gemini_url, _, gemini), (groq_url, _, groq) = (call.args for call in post.call_args_list)
        self.assertEqual(gemini_url, "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
        self.assertEqual({**gemini, "messages": None}, {"model": "gemini-3.5-flash-lite", "reasoning_effort": "minimal", "max_tokens": 1000, "messages": None})
        self.assertEqual(groq_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual({**groq, "messages": None}, {"model": "openai/gpt-oss-120b", "reasoning_effort": "low", "include_reasoning": False,
                                                    "temperature": 0.2, "max_completion_tokens": 1000, "messages": None})

    def test_refusals_are_not_repeated(self):
        for status in (400, 401, 429, 500, 503):
            with self.subTest(status):
                server = self.server(send(status, b'{"error": "quota for secret-key-123"}'))
                logs = self.fails(str(status))
                self.assertEqual(len(server.seen), 1)
                self.assertNotIn(KEY, str(logs.output))
                self.assertNotIn("quota", str(logs.output))

    def test_strange_answers(self):
        cut = json.dumps(answer("Начало", "length")).encode()
        for body, kind in ((b"<html>", "bad_answer"), (b"[]", "bad_answer"), (b'{"choices": []}', "bad_answer"), (cut, "cut"),
                           (json.dumps(answer("  ")).encode(), "bad_answer"), (json.dumps(answer(None)).encode(), "bad_answer"),
                           (json.dumps(answer("Да." + " " * 90_000)).encode(), "bad_answer"),  # такой текст проверялся 10 секунд
                           (b" " * 200_000 + b"{}", "bad_answer")):
            with self.subTest(body[:40]):
                self.server(send(200, body))
                self.fails(kind)

    def test_slow_answer_is_dropped(self):
        def by_drops(handler):  # каждый байт приходит вовремя, а весь ответ нет
            handler.send_response(200)
            handler.end_headers()
            for _ in range(40):
                handler.wfile.write(b" ")
                time.sleep(0.05)
        self.server(by_drops)
        started = time.monotonic()
        with mock.patch("backend.llm.LLM_TIMEOUT_SECONDS", 0.3):
            self.fails("timeout")
        self.assertLess(time.monotonic() - started, 1)

    def test_no_connection(self):
        server = self.server(send(200))
        server.close()
        with mock.patch("backend.llm.LLM_TIMEOUT_SECONDS", 5):
            self.fails("no_connection")

    def test_redirect_does_not_carry_the_key(self):
        other = LocalServer(send(200, json.dumps(answer()).encode()))
        self.addCleanup(other.close)
        self.server(send(302, Location=other.url))
        self.fails("302")
        self.assertEqual(other.seen, [])

    def test_env_file_is_read_and_the_environment_wins(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text('\ufeff# ключи\n\nGEMINI_API_KEY = "from file"\nGROQ_API_KEY=\'abc=1\'\nstrange line\n', encoding="utf-8")
            with mock.patch("backend.llm.ENV_FILE", path):
                self.assertEqual(llm.api_key("GEMINI_API_KEY"), KEY)
                with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
                    self.assertEqual(llm.api_key("GEMINI_API_KEY"), "")
                del os.environ["GEMINI_API_KEY"], os.environ["GROQ_API_KEY"]
                self.assertEqual(llm.api_key("GEMINI_API_KEY"), "from file")
                self.assertEqual(llm.api_key("GROQ_API_KEY"), "abc=1")
                self.assertEqual(llm.api_key("OTHER"), "")
            with mock.patch("backend.llm.ENV_FILE", Path(folder) / "нет файла"):
                self.assertEqual(llm.api_key("GEMINI_API_KEY"), "")

    def test_example_file_has_no_keys(self):
        lines = (Path(llm.__file__).parent.parent / ".env.example").read_text(encoding="utf-8").splitlines()
        self.assertEqual([line for line in lines if not line.startswith("#")], ["GEMINI_API_KEY=", "GROQ_API_KEY="])


if __name__ == "__main__":
    unittest.main()
