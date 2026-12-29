"""Боевой запуск из корня проекта: python -m backend. Один процесс: файлы посетителей лежат в его памяти."""
import logging
import os
import traceback
from pathlib import Path

import uvicorn

from backend.config import PRODUCTION

ROOT = str(Path(__file__).resolve().parent.parent)


def without_data(record):
    """В тексте ошибки могут быть значения из файла посетителя. Оставляем её тип и строки нашего кода."""
    if record.exc_info:
        kind, _, trace = record.exc_info
        places = [f"{Path(frame.filename).name}:{frame.lineno}" for frame in traceback.extract_tb(trace) if frame.filename.startswith(ROOT)]
        record.msg, record.args, record.exc_info = f"{kind.__name__}: {', '.join(places)}", (), None
    return True


if PRODUCTION:
    logging.getLogger("uvicorn.error").addFilter(without_data)
# proxy_headers=False: иначе через X-Forwarded-For любой выдал бы себя за другой адрес и обошёл лимиты
# access_log: в адресах запросов есть номера счетов, на открытом сервере их не пишем
uvicorn.run("backend.main:app", host="0.0.0.0" if os.environ.get("RENDER") else "127.0.0.1",
            port=int(os.environ.get("PORT", 8000)), proxy_headers=False, server_header=False, access_log=not PRODUCTION)
