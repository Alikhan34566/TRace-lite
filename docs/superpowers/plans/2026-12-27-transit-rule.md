# Правило «транзит» Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Находить счета, где деньги не задерживаются, и отдавать результат в общем формате правил.

**Architecture:** Правило — функция от таблицы переводов. Она отдаёт список результатов, собранных через `make_result`. Эндпоинт только вызывает её на таблице из памяти.

**Tech Stack:** pandas, FastAPI, unittest.

**Spec:** `docs/superpowers/specs/2026-12-27-transit-rule-design.md`

## Global Constraints

- Все пороги и веса только в `backend/config.py`, тексты только в `frontend/i18n/`.
- Без worktree, без субагентов. Коммит только по просьбе пользователя.

## Review Focus

- Перевод ушёл раньше, чем деньги пришли: не считается.
- Ровно 24 часа: считается; минутой позже: нет.
- Отправлено больше, чем получено: доля не раздувается.
- Числа numpy в фактах: результат должен превращаться в JSON.
- Файл ещё не загружен: 400 `no_file`, а не 500.

---

### Task 1: Формат и правило

**Files:** Create `backend/rules/base.py`, `backend/rules/transit.py`, `tests/__init__.py`; Modify `backend/config.py`; Move `backend/test_*.py` → `tests/`; Test `tests/test_transit.py`

**Interfaces:** Produces `make_result(account, rule, strength, facts, tx_ids) -> dict`, `find_transit(table: pd.DataFrame) -> list[dict]` (по убыванию баллов)

- [x] Написать тесты. `python -m unittest`. Expected: FAIL, нет модуля `backend.rules`.
- [x] Написать правило. Та же команда. Expected: тесты транзита OK.

### Task 2: Эндпоинт и тексты

**Files:** Modify `backend/main.py`, `frontend/i18n/ru.json`, `frontend/i18n/kz.json`; Test `tests/test_main.py`, `tests/test_loader.py`

**Interfaces:** Consumes `find_transit`. Produces `GET /api/rules/transit`

- [x] Тесты: `no_file` без файла, результат после загрузки, тексты `no_file` и `rule.transit.reason` в обоих языках. Expected: FAIL.
- [x] Реализовать. `python -m unittest`. Expected: OK.
- [x] Живой сервер: запрос до загрузки → 400; после `demo.csv` → 5 счетов, первый — дроп.
