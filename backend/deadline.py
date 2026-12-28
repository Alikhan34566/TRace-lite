"""Предел времени на приём запроса: молчащий клиент не держит соединение вечно."""
import asyncio

from backend.config import BODY_SECONDS


class BodyDeadline:
    """Если тело запроса не пришло целиком за BODY_SECONDS, программа видит обрыв связи.

    После ответа на недочитанный запрос соединение закрываем: иначе клиент продолжал бы слать тело.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        deadline = asyncio.get_running_loop().time() + BODY_SECONDS
        complete = False

        async def receive_in_time():
            nonlocal complete
            if complete:  # дальше ждут только конца связи, это не тело
                return await receive()
            try:
                async with asyncio.timeout_at(deadline):
                    message = await receive()
            except TimeoutError:
                return {"type": "http.disconnect"}
            complete = not message.get("more_body", False)
            return message

        async def send_and_close(message):
            if message["type"] == "http.response.start" and scope["method"] == "POST" and not complete:
                message = {**message, "headers": [*message["headers"], (b"connection", b"close")]}
            await send(message)

        await self.app(scope, receive_in_time, send_and_close)
