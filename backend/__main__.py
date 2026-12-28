"""Боевой запуск из корня проекта: python -m backend. Один процесс: файлы посетителей лежат в его памяти."""
import os

import uvicorn

# proxy_headers=False: иначе через X-Forwarded-For любой выдал бы себя за другой адрес и обошёл лимиты
uvicorn.run("backend.main:app", host="0.0.0.0" if os.environ.get("RENDER") else "127.0.0.1",
            port=int(os.environ.get("PORT", 8000)), proxy_headers=False, server_header=False)
