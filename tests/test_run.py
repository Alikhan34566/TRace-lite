"""Боевой запуск: python -m backend. Запуск из корня проекта: python -m unittest tests.test_run"""
import os
import socket
import subprocess
import sys
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class RunTest(unittest.TestCase):
    def test_address_cannot_be_faked_with_a_header(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        env = {**os.environ, "PORT": str(port)}
        env.pop("RENDER", None)
        server = subprocess.Popen([sys.executable, "-m", "backend"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)

        def upload(address):
            connection = HTTPConnection("127.0.0.1", port, timeout=10)
            connection.request("POST", "/api/upload", b"", {"X-Forwarded-For": address})
            response = connection.getresponse()
            response.read()
            connection.close()
            return response
        for _ in range(100):
            try:
                first = upload("9.9.9.9")
                break
            except OSError:
                if server.poll() is not None:
                    self.fail("сервер не запустился")
                time.sleep(0.1)
        else:
            self.fail("сервер не запустился")
        self.assertIsNone(first.headers["Server"])
        # Больше 20: на стыке минут пройдёт двойной лимит
        self.assertIn(429, [upload(f"9.9.9.{n}").status for n in range(21)])

    def test_api_pages_are_closed_on_the_public_server(self):
        show = "from backend.main import app; print(sorted({r.path for r in app.routes} & {'/docs', '/openapi.json'}))"
        for render, pages in (("true", "[]"), ("", "['/docs', '/openapi.json']")):
            with self.subTest(render=render):
                answer = subprocess.run([sys.executable, "-c", show], cwd=ROOT, env={**os.environ, "RENDER": render}, capture_output=True, text=True)
                self.assertEqual(answer.stdout.strip(), pages)


if __name__ == "__main__":
    unittest.main()
