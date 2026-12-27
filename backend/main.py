"""Запуск из корня проекта: python -m uvicorn backend.main:app --reload"""
from fastapi import FastAPI, UploadFile
from fastapi.responses import JSONResponse

from backend.config import MAX_FILE_MB
from backend.loader import LoadError, load_csv
from backend.rules.transit import find_transit

app = FastAPI(title="TRACE Lite")
# shortcut: одна таблица на весь сервер, разделить по сессиям, если аналитиков станет несколько
app.state.table = None


@app.exception_handler(LoadError)
def show_load_error(request, error):
    return JSONResponse({"code": error.code, **error.details}, status_code=400)


@app.post("/api/upload")
def upload(file: UploadFile):
    if file.size > MAX_FILE_MB * 1024 * 1024:
        raise LoadError("file_too_large", max_mb=MAX_FILE_MB)
    app.state.table, report = load_csv(file.file.read())
    return report


@app.get("/api/rules/transit")
def transit():
    """Для отладки: 20 счетов с самым сильным транзитом."""
    if app.state.table is None:
        raise LoadError("no_file")
    return find_transit(app.state.table)[:20]
