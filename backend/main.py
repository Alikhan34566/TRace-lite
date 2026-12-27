"""Запуск из корня проекта: python -m uvicorn backend.main:app --reload"""
import csv
import io
import json
import re
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.config import MAX_FILE_MB, TOP_ACCOUNTS
from backend.graph import build_graph
from backend.loader import LoadError, load_csv
from backend.rules.account_age import find_account_age
from backend.rules.fan import find_fan
from backend.rules.ring import find_rings, ring_accounts
from backend.rules.spike import find_spike
from backend.rules.structuring import find_structuring
from backend.rules.transit import find_transit

I18N = Path(__file__).resolve().parent.parent / "frontend" / "i18n"

app = FastAPI(title="TRACE Lite")
# shortcut: одна таблица на весь сервер, разделить по сессиям, если аналитиков станет несколько
app.state.table = None
app.state.graph = None  # строится один раз при загрузке, правила его не перестраивают
app.state.skipped_rows = None  # из последнего файла, даже если его не приняли: так видно, что исправить


@app.exception_handler(LoadError)
def show_load_error(request, error):
    return JSONResponse({"code": error.code, **error.details}, status_code=400)


@app.exception_handler(RequestValidationError)
def show_bad_request(request, error):
    return JSONResponse({"code": "bad_request"}, status_code=400)


@app.post("/api/upload")
def upload(file: UploadFile):
    app.state.skipped_rows = None
    if file.size > MAX_FILE_MB * 1024 * 1024:
        raise LoadError("file_too_large", max_mb=MAX_FILE_MB)
    try:
        table, report, app.state.skipped_rows = load_csv(file.file.read())
    except LoadError as error:
        app.state.skipped_rows = error.skipped_rows
        raise
    # сначала граф, потом обе записи разом: таблица не остаётся без своего графа
    app.state.table, app.state.graph = table, build_graph(table)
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


@app.get("/api/rules/transit")
def transit():
    """Для отладки: счета с самым сильным транзитом."""
    return find_transit(loaded_table())[:TOP_ACCOUNTS]


@app.get("/api/rules/fan")
def fan():
    """Для отладки: счета с самым сильным веером."""
    return find_fan(loaded_table())[:TOP_ACCOUNTS]


@app.get("/api/rules/ring")
def ring():
    """Для отладки: самые сильные кольца и их счета. unchecked > 0: показать предупреждение rule_warnings."""
    rings, unchecked = find_rings(loaded_table(), app.state.graph)
    return {"accounts": ring_accounts(rings)[:TOP_ACCOUNTS], "rings": rings[:TOP_ACCOUNTS],
            "rings_total": len(rings), "unchecked": unchecked}


@app.get("/api/rules/structuring")
def structuring():
    """Для отладки: счета с самым сильным дроблением."""
    return find_structuring(loaded_table())[:TOP_ACCOUNTS]


@app.get("/api/rules/account_age")
def account_age():
    """Для отладки: новые и спящие счета с самыми крупными суммами."""
    return find_account_age(loaded_table())[:TOP_ACCOUNTS]


@app.get("/api/rules/spike")
def spike():
    """Для отладки: счета с самым сильным ростом оборота."""
    return find_spike(loaded_table())[:TOP_ACCOUNTS]


@app.get("/api/graph/stats")
def graph_stats():
    """Для отладки: размер графа и число хабов."""
    loaded_table()
    graph = app.state.graph
    return {"nodes": graph.number_of_nodes(), "edges": graph.number_of_edges(),
            "hubs": sum(hub for _, hub in graph.nodes(data="is_hub"))}
