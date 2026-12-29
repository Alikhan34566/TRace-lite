"""Сервер. Для разработки: python -m uvicorn backend.main:app --reload, боевой запуск: python -m backend"""
import asyncio
import csv
import io
import json
import mimetypes
import os
import re
from collections import defaultdict, deque
from contextlib import contextmanager
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from backend import sessions
from backend.config import (
    EXPLAINS_PER_MINUTE, LEVEL_RED, LEVEL_YELLOW, MAX_ACCOUNTS_IN_ANSWER, MAX_FILE_MB, MAX_ROWS, PRODUCTION, REFUSE_SECONDS,
    REQUESTS_PER_MINUTE, SCORE_MAX, TOP_ACCOUNTS, UPLOAD_WAIT_SECONDS, UPLOADS_AT_ONCE, UPLOADS_PER_MINUTE,
)
from backend.crypto import find_links, load_crypto
from backend.deadline import BodyDeadline
from backend.explain import LANGUAGES, explain
from backend.graph import build_graph
from backend.loader import LoadError, load_csv, load_labels
from backend.metrics import measure
from backend.rules.base import by_time
from backend.scoring import run_rules, score_accounts
from backend.sessions import Session
from backend.trail import find_evidence, trail

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
I18N = FRONTEND / "i18n"
COOKIE = "trace_session"
NO_ROOM = ("server_busy", "storage_full")  # виноват не файл: прошлые данные посетителя остаются как были
Score = Annotated[int, Query(ge=0, le=SCORE_MAX)]

MAX_BODY = MAX_FILE_MB * 1024 * 1024 + 10_000  # запас на служебные строки формы вокруг файла
SAFE_HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"}
# Скрипты только свои, поэтому Cytoscape надо положить в проект. Стили в атрибутах нужны ему для графа
PAGE_RULES = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"

# На открытом сервере /docs нет: она берёт скрипты с чужого сайта
app = FastAPI(title="TRACE Lite", redoc_url=None, openapi_url=None if PRODUCTION or os.environ.get("RENDER") else "/openapi.json")
# Windows берёт типы из реестра, там они бывают другими, а с nosniff браузер такой скрипт не запустит
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")
app.mount("/static", StaticFiles(directory=FRONTEND))
upload_lock = Lock()  # файлы считаем по одному: иначе данные двух загрузок могли бы перемешаться
upload_slots = BoundedSemaphore(UPLOADS_AT_ONCE)
hits = defaultdict(deque)  # (адрес, вид запроса) -> время пропущенных запросов за последние 60 секунд
swept_at = 0.0  # когда последний раз выбрасывали адреса, которые давно не заходили


def client_address(request):
    # На Render client.host — это адрес прокси. CF-Connecting-IP ставит Cloudflare, а в других местах его подделает любой.
    return os.environ.get("RENDER") and request.headers.get("cf-connecting-ip") or request.client.host


def from_other_site(request):
    """Прислала ли форму чужая страница: её файл заменил бы в браузере посетителя его собственный."""
    if site := request.headers.get("sec-fetch-site"):  # ставит сам браузер, страница подделать не может
        return site not in ("same-origin", "none")
    origin = request.headers.get("origin")  # старые браузеры; у curl нет ни того, ни другого
    return origin is not None and origin.partition("://")[2] != request.headers.get("host")


def too_many(request):
    """Считает запрос и говорит, исчерпал ли адрес лимит за последние 60 секунд.

    Окно скользящее: на стыке минут двойной лимит не пройдёт.
    """
    global swept_at
    address, now, path = client_address(request), monotonic(), request.url.path
    if request.method == "POST" and path in ("/api/upload", "/api/labels", "/api/crypto"):  # GET /api/crypto только читает
        kind, limit = "upload", UPLOADS_PER_MINUTE
    elif path.startswith("/api/accounts/") and path.endswith("/explain"):
        kind, limit = "explain", EXPLAINS_PER_MINUTE
    else:
        kind, limit = "other", REQUESTS_PER_MINUTE
    if now - swept_at >= 60:  # иначе адреса, которые зашли раз и ушли, копились бы в памяти
        for key in [key for key, times in hits.items() if not times or times[-1] <= now - 60]:
            del hits[key]
        swept_at = now
    times = hits[address, kind]
    while times and times[0] <= now - 60:
        times.popleft()
    if len(times) >= limit:
        return True
    times.append(now)  # отказы не храним: тогда очередь не длиннее лимита, даже если адрес шлёт тысячи запросов
    return False


async def refuse(request, status, code, headers=None, **details):
    """Отказ до разбора файла. Тело читаем и сразу выбрасываем: иначе браузер вместо ответа покажет обрыв связи.

    Но недолго: тело может не кончиться никогда.
    """
    try:
        async with asyncio.timeout(REFUSE_SECONDS):
            async for _ in request.stream():
                pass
    except (ClientDisconnect, TimeoutError):
        pass
    return JSONResponse({"code": code, **details}, status_code=status, headers=headers)


async def answer(request, call_next):
    if too_many(request):
        return await refuse(request, 429, "too_many_requests", {"Retry-After": "60"})
    if request.method == "POST":
        if from_other_site(request):
            return await refuse(request, 403, "foreign_site")
        size = request.headers.get("content-length")
        if size is None:
            return JSONResponse({"code": "bad_request"}, status_code=411)
        if int(size) > MAX_BODY:  # иначе файл любого размера сначала целиком лёг бы на диск
            if request.url.path == "/api/upload":  # разметка прошлый список пропущенных строк не трогает
                sessions.save_skipped(request.cookies.get(COOKIE), None)
            return await refuse(request, 400, "file_too_large", max_mb=MAX_FILE_MB)
    return await call_next(request)


@app.middleware("http")
async def guard(request, call_next):
    """Проверяет запрос до разбора, ставит защитные заголовки и отдаёт браузеру id сессии.

    Id здесь, а не в upload: при отказе в загрузке cookie тоже нужна.
    """
    response = await answer(request, call_next)
    response.headers.update(SAFE_HEADERS)
    if request.url.path.startswith("/api/"):  # данные посетителя не должны оставаться в кэше браузера и прокси
        response.headers["Cache-Control"] = "no-store"
    if request.url.path != "/docs":  # эта страница берёт скрипты с чужого сайта
        response.headers["Content-Security-Policy"] = PAGE_RULES
    if session_id := getattr(request.state, "session_id", None):
        # Render принимает HTTPS сам и передаёт запрос дальше по HTTP, поэтому смотрим и на заголовок
        secure = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
        response.set_cookie(COOKIE, session_id, httponly=True, samesite="lax", secure=secure)
    return response


app.add_middleware(BodyDeadline)  # снаружи guard, поэтому действует на любое чтение тела


def own_session(request: Request):
    """Сессия того браузера, который прислал запрос."""
    session_id = request.cookies.get(COOKIE)
    session = sessions.find(session_id)
    if session is None:
        raise LoadError("server_restarted" if sessions.from_last_run(session_id) else "session_expired" if session_id else "no_file")
    return session


def loaded_session(session: Annotated[Session, Depends(own_session)]):
    if session.table is None:
        raise LoadError("no_file")
    return session


Own = Annotated[Session, Depends(own_session)]
Loaded = Annotated[Session, Depends(loaded_session)]


@app.exception_handler(LoadError)
def show_load_error(request, error):
    return JSONResponse({"code": error.code, **error.details}, status_code=503 if error.code in NO_ROOM else 400)


@app.exception_handler(RequestValidationError)
def show_bad_request(request, error):
    return JSONResponse({"code": "bad_request"}, status_code=400)


@app.exception_handler(HTTPException)
def show_http_error(request, error):
    """Неверный адрес или метод: тоже с code, чтобы экран мог показать текст."""
    code = "not_found" if error.status_code == 404 else "bad_request"
    return JSONResponse({"code": code}, status_code=error.status_code, headers=error.headers)


@app.exception_handler(Exception)
def show_internal_error(request, error):
    """Ошибка в самой программе. Подробности сервер пишет в лог, наружу их не отдаём."""
    return JSONResponse({"code": "internal_error"}, status_code=500, headers=SAFE_HEADERS)


@contextmanager
def upload_turn():
    """Очередь на расчёт. Ждёт недолго и только вместе с несколькими другими, остальным отказ сразу."""
    if not upload_slots.acquire(blocking=False):
        raise LoadError("server_busy")
    try:
        if not upload_lock.acquire(timeout=UPLOAD_WAIT_SECONDS):
            raise LoadError("server_busy")
        try:
            yield
        finally:
            upload_lock.release()
    finally:
        upload_slots.release()


@app.get("/api/health")
async def health():
    """Для Render. async, чтобы отвечать и тогда, когда все потоки заняты: без ответа Render перезапустит сервер."""
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def page():
    """Экрану нужны предел строк и то, что это демо-сервер: там анализ долгий, и об этом предупреждаем."""
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("<body", f'<body data-max-rows="{MAX_ROWS}"{" data-demo" * PRODUCTION}', 1))


@app.get("/demo.csv")
def demo():
    """Синтетический файл для показа и как пример формата."""
    return FileResponse(FRONTEND.parent / "data" / "demo.csv", media_type="text/csv", filename="demo.csv")


@app.get("/demo_labels.csv")
def demo_labels():
    """Разметка к демо-файлу для экрана «Качество»."""
    return FileResponse(FRONTEND.parent / "data" / "answers.csv", media_type="text/csv", filename="demo_labels.csv")


@app.get("/demo_crypto.csv")
def demo_crypto():
    """Криптопереводы к демо-файлу."""
    return FileResponse(FRONTEND.parent / "data" / "demo_crypto.csv", media_type="text/csv", filename="demo_crypto.csv")


@app.post("/api/upload")
def upload(file: UploadFile, request: Request):
    session_id = request.cookies.get(COOKIE)
    try:
        if file.size > MAX_FILE_MB * 1024 * 1024:
            raise LoadError("file_too_large", max_mb=MAX_FILE_MB)
        with upload_turn():
            table, report, skipped_rows = load_csv(file.file.read())
            graph = build_graph(table)
            results = run_rules(table, graph)
            cards = score_accounts(table, graph, results)
            # Сначала всё считаем, потом сохраняем разом: до этого на все запросы отвечает прошлый файл целиком
            session = Session(table, graph, results, cards, skipped_rows, client_address(request))
            request.state.session_id = sessions.save(session_id, session)
            if request.state.session_id is None:
                raise LoadError("storage_full")
    except LoadError as error:
        if error.code in NO_ROOM:
            raise
        request.state.session_id = sessions.save_skipped(session_id, error.skipped_rows, client_address(request))
        raise
    return report


@app.post("/api/labels")
def upload_labels(file: UploadFile, request: Request):
    """Разметка к уже загруженному файлу. На оценки не влияет, при ошибке остаётся прошлая."""
    if file.size > MAX_FILE_MB * 1024 * 1024:
        raise LoadError("file_too_large", max_mb=MAX_FILE_MB)
    with upload_turn():
        session = loaded_session(own_session(request))  # в очереди: иначе вернули бы файл, который за это время заменили
        labels, report = load_labels(file.file.read())
        if sessions.save(request.cookies.get(COOKIE), replace(session, labels=labels)) is None:
            raise LoadError("storage_full")
    return report


@app.post("/api/crypto")
def upload_crypto(file: UploadFile, request: Request):
    """Криптопереводы к уже загруженному файлу. На оценки не влияют, при ошибке остаются прошлые связи."""
    if file.size > MAX_FILE_MB * 1024 * 1024:
        raise LoadError("file_too_large", max_mb=MAX_FILE_MB)
    with upload_turn():
        session = loaded_session(own_session(request))  # в очереди: как и у разметки
        coins, report = load_crypto(file.file.read())
        links = find_links(session.table, coins, [name for name, card in session.cards.items() if card["score"] >= LEVEL_YELLOW])
        if sessions.save(request.cookies.get(COOKIE), replace(session, crypto=links)) is None:
            raise LoadError("storage_full")
    return report


@app.get("/api/crypto")
def crypto_links(session: Loaded):
    """Связи всех счетов без самих переводов. null: крипто-файл не загружали."""
    return session.crypto and [{name: link[name] for name in ("account", "wallet", "match_count", "total_kzt")} for link in session.crypto]


def safe_cell(value):
    """Excel выполняет ячейку, которая начинается с =, +, - или @. Апостроф это отключает, числа не трогаем.

    Ставим его и в середине поля после , ; табуляции и новой строки: Excel с другим разделителем начнёт там новую ячейку.
    """
    if re.fullmatch(r"[+-][\d\s.,]+", value):
        return value
    return re.sub(r'(^|[,;\t\r\n])(?=[\s"\u200b\ufeff]*[=+\-@＝＋－＠])', r"\1'", value)


def csv_file(rows, name):
    out = io.StringIO()
    # utf-8-sig и точка с запятой: так файл сразу открывается в Excel
    csv.writer(out, delimiter=";").writerows(rows)
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/skipped")
def skipped(session: Own, lang: Literal["ru", "kz"] = "ru"):
    """CSV с пропущенными строками: номер строки, причина словами и сами поля."""
    if session.skipped_rows is None:
        raise LoadError("no_file")
    names = json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))["skip_reasons"]
    header, *rows = session.skipped_rows
    return csv_file([map(safe_cell, header), *([line, names[why], *map(safe_cell, row)] for line, why, *row in rows)], "skipped.csv")


def top(session, rule):
    """Самые сильные результаты правила из посчитанных при загрузке."""
    return session.results[rule][:TOP_ACCOUNTS]


@app.get("/api/accounts")
def accounts(session: Loaded, min_score: Score = 0, limit: Annotated[int, Query(ge=1, le=MAX_ACCOUNTS_IN_ANSWER)] = 50):
    """Счета по убыванию оценки. Бонус и нижняя граница не бывают главной причиной: сами они ничего не объясняют."""
    found = [card for card in session.cards.values() if card["score"] >= min_score][:limit]
    return [{"account": card["account"], "score": card["score"], "level": card["level"],
             "main_reason": next((reason for reason in card["reasons"] if reason["rule"] not in ("bonus", "floor")), None)}
            for card in found]


def find_account(session, name):
    """Номер как в файле. Набрали в другом регистре: подходит, если такой счёт один."""
    if name in session.cards:
        return name
    same = [account for account in session.cards if account.casefold() == name.casefold()]
    if len(same) != 1:
        raise LoadError("account_not_found", account=name)
    return same[0]


@app.get("/api/accounts/{account_id:path}/explain")  # выше карточки счёта: её адрес забрал бы и этот
def account_explanation(session: Loaded, account_id: str, lang: str = "ru"):
    """Объяснение словами: текст, номера шагов в нём и кто его написал: gemini, groq или template.

    evidence ставит код, а не LLM: поэтому ссылку на перевод нельзя выдумать.
    """
    if lang not in LANGUAGES:
        raise LoadError("bad_language")
    name = find_account(session, account_id)
    return {**explain(session, name, lang), "evidence": find_evidence(session.table, session.cards[name]["reasons"], name)}


def excel_number(value):
    """Запятая вместо точки: иначе русский Excel примет число за текст или дату."""
    return f"{Decimal(str(value)):f}".removesuffix(".0").replace(".", ",")


@app.get("/api/accounts/{account_id:path}/report.csv")
def account_report(session: Loaded, account_id: str, lang: Literal["ru", "kz"] = "ru"):
    """Все переводы счёта. Шаг или правило те же, что в «Основании»."""
    name, table = find_account(session, account_id), session.table
    words = json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))
    marks = defaultdict(list)
    for one in find_evidence(table, session.cards[name]["reasons"], name):
        mark = words["ui"]["step"].format(step=one["step"]) if "step" in one else words["rule_names"][one["rule"]]
        for tx_id in one["tx_ids"]:
            marks[tx_id].append(mark)
    own = by_time(table[(table["from_account"] == name) | (table["to_account"] == name)])
    header = ["tx_id", *(words["ui"][key] for key in ("date", "from", "to", "amount")),
              *(words["report"][key] for key in ("currency", "amount_kzt", "basis"))]
    rows = ([tx_id, str(when).removesuffix(" 00:00:00"), sender, receiver, excel_number(amount), currency, excel_number(kzt),
             ", ".join(marks[tx_id])] for tx_id, when, sender, receiver, amount, currency, kzt in zip(*(own[column].tolist() for column in (
                 "tx_id", "timestamp", "from_account", "to_account", "amount", "currency", "amount_kzt"))))
    # Буквы не из латиницы в заголовок ответа не помещаются
    return csv_file([header, *(map(safe_cell, row) for row in rows)], f"trace_{re.sub(r'[^A-Za-z0-9_-]', '_', name)}.csv")


@app.get("/api/accounts/{account_id:path}/crypto")
def account_crypto(session: Loaded, account_id: str):
    """Связи счёта с переводами. null: крипто-файл не загружали."""
    name = find_account(session, account_id)
    return session.crypto and [link for link in session.crypto if link["account"] == name]


@app.get("/api/accounts/{account_id:path}")
def account(session: Loaded, account_id: str):
    """Карточка счёта: оценка, уровень, все причины и сводка."""
    return session.cards[find_account(session, account_id)]


@app.get("/api/trail")
def account_trail(session: Loaded, account: str):
    """Граф выбранного счёта: счета с ролями и переводы с номерами шагов."""
    return trail(session.table, session.graph, session.cards, find_account(session, account))


@app.get("/api/summary")
def summary(session: Loaded, threshold: Score = LEVEL_RED):
    """Сколько счетов каждого уровня и сколько не ниже порога: для ползунка на экране.

    unchecked > 0: показать предупреждение rule_warnings, колец может быть больше.
    """
    cards = session.cards.values()
    return {**{name: sum(card["level"] == name for card in cards) for name in ("green", "yellow", "red")},
            "threshold": threshold, "above": sum(card["score"] >= threshold for card in cards),
            "unchecked": session.results["unchecked"],
            "has_labels": session.labels is not None}  # экран «Качество» не спрашивает метрики зря


@app.get("/api/metrics")
def metrics(session: Loaded, threshold: Score = LEVEL_RED):
    """Качество оценки по разметке. Списки обрезаны, полные числа в fp и fn."""
    if session.labels is None:
        raise LoadError("no_labels")
    found = measure(session.cards, session.labels, threshold)
    return {**found, **{name: found[name][:MAX_ACCOUNTS_IN_ANSWER] for name in ("false_alarms", "missed")}}


@app.get("/api/rules/transit")
def transit(session: Loaded):
    """Для отладки: счета с самым сильным транзитом."""
    return top(session, "transit")


@app.get("/api/rules/fan")
def fan(session: Loaded):
    """Для отладки: счета с самым сильным веером."""
    return top(session, "fan")


@app.get("/api/rules/ring")
def ring(session: Loaded):
    """Для отладки: самые сильные кольца и их счета. unchecked > 0: показать предупреждение rule_warnings."""
    accounts = top(session, "ring")
    rings = session.results["rings"]
    return {"accounts": accounts, "rings": rings[:TOP_ACCOUNTS], "rings_total": len(rings),
            "unchecked": session.results["unchecked"]}


@app.get("/api/rules/structuring")
def structuring(session: Loaded):
    """Для отладки: счета с самым сильным дроблением."""
    return top(session, "structuring")


@app.get("/api/rules/account_age")
def account_age(session: Loaded):
    """Для отладки: новые и спящие счета с самыми крупными суммами."""
    return top(session, "account_age")


@app.get("/api/rules/spike")
def spike(session: Loaded):
    """Для отладки: счета с самым сильным ростом оборота."""
    return top(session, "spike")


@app.get("/api/graph/stats")
def graph_stats(session: Loaded):
    """Для отладки: размер графа и число хабов."""
    graph = session.graph
    return {"nodes": graph.number_of_nodes(), "edges": graph.number_of_edges(),
            "hubs": sum(hub for _, hub in graph.nodes(data="is_hub"))}
