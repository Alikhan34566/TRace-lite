"""Запрос к LLM: один код для всех провайдеров с форматом OpenAI. Не ответил за отведённое время — сразу NoAnswer, без повторов."""
import json
import logging
import os
import queue
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from backend.config import LLM_TIMEOUT_SECONDS, PROVIDERS

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
MAX_ANSWER_BYTES = 100_000
MAX_TEXT_CHARS = 5_000  # длиннее не бывает при нашем лимите токенов, а проверка огромного текста заняла бы секунды
log = logging.getLogger(__name__)


class NoAnswer(Exception):
    """kind — короткая причина для лога: no_key, timeout, 429. Текста провайдера и ключа в ней нет."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


class NoRedirect(HTTPRedirectHandler):
    """При перенаправлении urllib отправил бы ключ на новый адрес, каким бы он ни был."""

    def redirect_request(self, *_):
        return None


opener = build_opener(NoRedirect)


def api_key(name):
    """Ключ из окружения, даже пустой, а если его там нет, из .env."""
    if name in os.environ:
        return os.environ[name].strip()
    try:
        lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return ""
    for line in lines:
        key, equals, value = line.partition("=")
        if equals and key.strip() == name:
            return value.strip().strip("\"'")
    return ""


def post(url, key, body):
    """Ответ провайдера как словарь. Единственное место, где программа выходит в интернет."""
    # User-Agent меняем: стандартный Python-urllib защита сайтов часто принимает за робота
    request = Request(url, json.dumps(body).encode(), {
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "python-client/1.0"})
    result = queue.Queue(1)

    def work():
        try:
            with opener.open(request, timeout=LLM_TIMEOUT_SECONDS) as response:
                result.put(response.read(MAX_ANSWER_BYTES))
        except HTTPError as error:
            error.close()
            result.put(NoAnswer(str(error.code)))
        except TimeoutError:
            result.put(NoAnswer("timeout"))
        except Exception:  # подробности не пишем: в них может оказаться ключ
            result.put(NoAnswer("no_connection"))

    # Отдельный поток: таймаут urllib действует на каждый кусок ответа, а ждать надо весь ответ
    threading.Thread(target=work, daemon=True).start()
    try:
        answer = result.get(timeout=LLM_TIMEOUT_SECONDS)
    except queue.Empty:
        answer = NoAnswer("timeout")
    if isinstance(answer, NoAnswer):
        raise answer
    try:
        return json.loads(answer)
    except ValueError:
        raise NoAnswer("bad_answer") from None


def text_from(answer):
    try:
        choice = answer["choices"][0]
        text, finish = choice["message"]["content"], choice.get("finish_reason")
    except (KeyError, IndexError, TypeError, AttributeError):
        raise NoAnswer("bad_answer") from None
    if finish == "length":  # лимит кончился: у текста нет конца
        raise NoAnswer("cut")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
        raise NoAnswer("bad_answer")
    return text


def ask(provider, messages):
    """Текст ответа провайдера или NoAnswer."""
    settings = PROVIDERS[provider]
    key = api_key(settings["key_name"])
    if not key:
        raise NoAnswer("no_key")
    try:
        return text_from(post(settings["url"], key, {**settings["body"], "messages": messages}))
    except NoAnswer as error:
        log.warning("%s: %s", provider, error.kind)
        raise
