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



class ProductionTest(unittest.TestCase):
    """APP_ENV читается при старте, поэтому каждый режим проверяем отдельным процессом."""

    def python(self, code, **env):
        clean = {name: value for name, value in os.environ.items() if name not in ("RENDER", "APP_ENV", "PORT")}
        return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**clean, "PYTHONUTF8": "1", **env}, capture_output=True,
                              encoding="utf-8", timeout=60)

    def test_what_production_changes(self):
        code = """
from backend import config, main
print(config.MAX_ROWS, config.MAX_SESSIONS, config.MAX_STORED_ITEMS, config.SESSION_MINUTES, config.UPLOAD_WAIT_SECONDS)
print(sorted(r.path for r in main.app.routes if r.path in ('/docs', '/redoc', '/openapi.json')))
print(main.page().body.decode().partition('<body')[2].partition(' data-view')[0])"""
        local, opened = "50000 20 200000 30 5", "['/docs', '/openapi.json']"
        for env, want in (({}, [local, opened, ' data-max-rows="50000"']), ({"RENDER": "true"}, [local, "[]", ' data-max-rows="50000"']),
                          ({"APP_ENV": "production"}, ["30000 5 150000 30 60", "[]", ' data-max-rows="30000" data-demo'])):
            self.assertEqual(self.python(code, **env).stdout.rstrip().split("\n"), want)

    def test_log_has_no_data_from_the_file(self):
        code = """
import runpy, threading, time, urllib.request, urllib.error, os
from backend import main
def broken(*_): raise ValueError("не число: ACC99999")
main.trail = broken
def visit():
    base = f"http://127.0.0.1:{os.environ['PORT']}/"
    for _ in range(100):
        try: urllib.request.urlopen(base + "api/health"); break
        except OSError: time.sleep(0.1)
    body = b'--X\\r\\nContent-Disposition: form-data; name="file"; filename="a"\\r\\n\\r\\ntx_id,timestamp,from_account,to_account,amount\\n1,2026-11-01,ACC99999,B,10\\r\\n--X--\\r\\n'
    answer = urllib.request.urlopen(urllib.request.Request(base + "api/upload", body, {"Content-Type": "multipart/form-data; boundary=X"}))
    cookie = answer.headers["Set-Cookie"].split(";")[0]
    try: urllib.request.urlopen(urllib.request.Request(base + "api/trail?account=ACC99999", headers={"Cookie": cookie}))
    except urllib.error.HTTPError as error: print("статус", error.code, flush=True)
    time.sleep(0.5)  # ошибку сервер пишет в журнал уже после ответа
    os._exit(0)
threading.Thread(target=visit).start()
runpy.run_module("backend", run_name="__main__")"""
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = str(probe.getsockname()[1])
        done = self.python(code, APP_ENV="production", PORT=port)
        output = done.stdout + done.stderr
        self.assertIn("статус 500", output)
        self.assertNotIn("ACC99999", output)
        self.assertRegex(output, r"ValueError.+main\.py:\d+")  # тип и место ошибки видны


if __name__ == "__main__":
    unittest.main()
