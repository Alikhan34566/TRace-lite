# Загрузка CSV Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Принять CSV, отсеять битые строки, вернуть отчёт в JSON.

**Architecture:** `loader.py` превращает байты в чистую таблицу и отчёт и ничего не знает про HTTP. `main.py` только принимает файл и переводит `LoadError` в ответ 400.

**Tech Stack:** Python 3.13, FastAPI, uvicorn, python-multipart, pandas, unittest.

**Spec:** `docs/superpowers/specs/2026-12-27-csv-upload-design.md`

## Global Constraints

- Все пороги и курсы только в `backend/config.py`.
- Тексты интерфейса только в `frontend/i18n/`.
- Без worktree, без субагентов. Коммит только по просьбе пользователя.
- `docs/plan.md` не менять.

## Review Focus

- Строка с лишней запятой: пропустить одну строку, а не отклонить весь файл.
- Незакрытая кавычка: отказ `not_csv`, а не тихая потеря остатка файла.
- BOM в начале файла: первая колонка должна распознаться.
- Сумма `inf` или `nan`: `bad_amount`.
- Две колонки `amount`: `duplicate_columns`, а не ошибка 500.

---

### Task 1: Настройки

**Files:** Create `backend/config.py`, `requirements.txt`, `.gitignore`; Modify `generator/generate.py`

**Interfaces:** Produces `RATES: dict[str, float]`, `STRUCTURING_LIMIT: int`, `MAX_BROKEN_SHARE = 0.20`, `MAX_FILE_MB = 50`

- [x] Перенести курсы и порог в `config.py`, генератор импортирует их.
- [x] Запустить `python generator/generate.py`. Expected: MD5 обоих CSV не изменились.

### Task 2: Чтение и проверка

**Files:** Create `backend/loader.py`; Test `backend/test_loader.py`

**Interfaces:** Produces `load_csv(data: bytes) -> tuple[pd.DataFrame, dict]`, `LoadError(code: str, **details)`, `REASONS: tuple[str, ...]`

- [x] Написать тесты: демо-файл, каждая причина, недостающие колонки, порог 20%, пересчёт валют, все пункты Review Focus.
- [x] `python -m unittest backend.test_loader`. Expected: FAIL, нет модуля `backend.loader`.
- [x] Написать `loader.py`.
- [x] Та же команда. Expected: OK.

### Task 3: Эндпоинт и тексты

**Files:** Create `backend/main.py`, `frontend/i18n/ru.json`, `frontend/i18n/kz.json`; Test `backend/test_loader.py`

**Interfaces:** Consumes `load_csv`, `LoadError`, `REASONS`. Produces `POST /api/upload`

- [x] Тест: в обоих словарях есть текст для каждого кода ошибки и причины. Expected: FAIL, нет файлов.
- [x] Написать `main.py` и словари. Expected: тесты OK.
- [x] Запустить сервер и отправить через `curl`: `demo.csv`, файл без `amount`, картинку. Expected: 200 и `skipped: 12`; 400 `missing_columns`; 400 `not_csv`.
