"""Запуск из корня проекта: python -m uvicorn backend.main:app --reload"""
import csv
import io
import json
import re
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

from fastapi import FastAPI, Query, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from backend.config import LEVEL_RED, MAX_FILE_MB, SCORE_MAX, TOP_ACCOUNTS
from backend.graph import build_graph
from backend.loader import LoadError, load_csv
from backend.scoring import run_rules, score_accounts

I18N = Path(__file__).resolve().parent.parent / "frontend" / "i18n"
Score = Annotated[int, Query(ge=0, le=SCORE_MAX)]

app = FastAPI(title="TRACE Lite")
upload_lock = Lock()  # файлы считаем по одному: иначе данные двух загрузок могли бы перемешаться
# shortcut: одна таблица на весь сервер, разделить по сессиям, если аналитиков станет несколько
app.state.table = None
app.state.graph = None  # строится один раз при загрузке, правила его не перестраивают
app.state.results = None  # ответы правил, считаются один раз при загрузке
app.state.cards = None  # счёт -> карточка с оценкой, самые высокие оценки первыми
app.state.skipped_rows = None  # из последнего файла, даже если его не приняли: так видно, что исправить


@app.exception_handler(LoadError)
def show_load_error(request, error):
    return JSONResponse({"code": error.code, **error.details}, status_code=400)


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
    return JSONResponse({"code": "internal_error"}, status_code=500)


@app.post("/api/upload")
def upload(file: UploadFile):
    if file.size > MAX_FILE_MB * 1024 * 1024:
        app.state.skipped_rows = None
        raise LoadError("file_too_large", max_mb=MAX_FILE_MB)
    with upload_lock:
        try:
            table, report, skipped_rows = load_csv(file.file.read())
        except LoadError as error:
            app.state.skipped_rows = error.skipped_rows
            raise
        graph = build_graph(table)
        results = run_rules(table, graph)
        cards = score_accounts(table, graph, results)
        # Сначала всё считаем, потом пишем разом: до этого на все запросы отвечает прошлый файл целиком
        app.state.table, app.state.graph, app.state.results, app.state.cards = table, graph, results, cards
        app.state.skipped_rows = skipped_rows
    return report


def safe_cell(value):
    """Excel выполняет ячейку, которая начинается с =, +, - или @. Апостроф это отключает, числа не трогаем."""
    if value[:1] in tuple("=+-@\t\r") and not re.fullmatch(r"[+-][\d\s.,]+", value):
        return "'" + value
    return value


@app.get("/api/skipped")
def skipped(lang: Literal["ru", "kz"] = "ru"):
    """CSV с пропущенными строками: номер строки, причина словами и сами поля."""
    if app.state.skipped_rows is None:
        raise LoadError("no_file")
    names = json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))["skip_reasons"]
    header, *rows = app.state.skipped_rows
    out = io.StringIO()
    # utf-8-sig и точка с запятой: так файл сразу открывается в Excel
    csv.writer(out, delimiter=";").writerows(
        [map(safe_cell, header), *([line, names[why], *map(safe_cell, row)] for line, why, *row in rows)])
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="skipped.csv"'})


def loaded_table():
    if app.state.table is None:
        raise LoadError("no_file")
    return app.state.table


def top(rule):
    """Самые сильные результаты правила из посчитанных при загрузке."""
    loaded_table()
    return app.state.results[rule][:TOP_ACCOUNTS]


@app.get("/api/accounts")
def accounts(min_score: Score = 0, limit: Annotated[int, Query(ge=1)] = 50):
    """Счета по убыванию оценки. Бонус и нижняя граница не бывают главной причиной: сами они ничего не объясняют."""
    loaded_table()
    found = [card for card in app.state.cards.values() if card["score"] >= min_score][:limit]
    return [{"account": card["account"], "score": card["score"], "level": card["level"],
             "main_reason": next((reason for reason in card["reasons"] if reason["rule"] not in ("bonus", "floor")), None)}
            for card in found]


@app.get("/api/accounts/{account_id:path}")
def account(account_id: str):
    """Карточка счёта: оценка, уровень, все причины и сводка."""
    loaded_table()
    if account_id not in app.state.cards:
        raise LoadError("account_not_found", account=account_id)
    return app.state.cards[account_id]


@app.get("/api/summary")
def summary(threshold: Score = LEVEL_RED):
    """Сколько счетов каждого уровня и сколько не ниже порога: для ползунка на экране.

    unchecked > 0: показать предупреждение rule_warnings, колец может быть больше.
    """
    loaded_table()
    cards = app.state.cards.values()
    return {**{name: sum(card["level"] == name for card in cards) for name in ("green", "yellow", "red")},
            "threshold": threshold, "above": sum(card["score"] >= threshold for card in cards),
            "unchecked": app.state.results["unchecked"]}


@app.get("/api/rules/transit")
def transit():
    """Для отладки: счета с самым сильным транзитом."""
    return top("transit")


@app.get("/api/rules/fan")
def fan():
    """Для отладки: счета с самым сильным веером."""
    return top("fan")


@app.get("/api/rules/ring")
def ring():
    """Для отладки: самые сильные кольца и их счета. unchecked > 0: показать предупреждение rule_warnings."""
    accounts = top("ring")
    rings = app.state.results["rings"]
    return {"accounts": accounts, "rings": rings[:TOP_ACCOUNTS], "rings_total": len(rings),
            "unchecked": app.state.results["unchecked"]}


@app.get("/api/rules/structuring")
def structuring():
    """Для отладки: счета с самым сильным дроблением."""
    return top("structuring")


@app.get("/api/rules/account_age")
def account_age():
    """Для отладки: новые и спящие счета с самыми крупными суммами."""
    return top("account_age")


@app.get("/api/rules/spike")
def spike():
    """Для отладки: счета с самым сильным ростом оборота."""
    return top("spike")


@app.get("/api/graph/stats")
def graph_stats():
    """Для отладки: размер графа и число хабов."""
    loaded_table()
    graph = app.state.graph
    return {"nodes": graph.number_of_nodes(), "edges": graph.number_of_edges(),
            "hubs": sum(hub for _, hub in graph.nodes(data="is_hub"))}
