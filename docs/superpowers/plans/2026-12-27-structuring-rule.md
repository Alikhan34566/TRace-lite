# Правило «дробление» Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Находить счета с 3+ переводами чуть ниже 1 000 000 ₸ за 3 дня.

**Architecture:** `find_structuring` оставляет переводы в полосе, для каждого счёта и направления ищет лучшее окно и отдаёт сильнейшее через `make_result`. Зарплаты отсеивает готовая `is_regular` из `backend/rules/fan.py`.

**Tech Stack:** pandas, numpy, FastAPI, unittest.

**Spec:** `docs/superpowers/specs/2026-12-27-structuring-rule-design.md`

## Global Constraints

- Пороги и вес только в `backend/config.py`, тексты только в `frontend/i18n/`.
- `data/demo.csv` и `data/answers.csv` не меняются.
- Без новых библиотек, worktree и субагентов. Коммит только по просьбе пользователя.

## Review Focus

- В датах нет времени: `window_hours` равен `None`, правило работает.
- Зарплата с премией или вычетом до 30%: фирма молчит.
- Дробление одному получателю каждую неделю: это не зарплата, срабатывает.
- Строки в файле не по времени: результат тот же.
- Пустая полоса: пустой список, без ошибки.

---

### Task 1: Правило

**Files:** Create `backend/rules/structuring.py`; Modify `backend/config.py`, `generator/generate.py`; Test `tests/test_structuring.py`

**Interfaces:** Consumes `is_regular(week, outgoing) -> bool`, функции из `base.py`. Produces `find_structuring(table) -> list[dict]` в формате `make_result`, сильные первыми; `reason_key`: `rule.structuring.out` или `rule.structuring.in`

Новое в `config.py`: `STRUCT_THRESHOLD_KZT = 1_000_000`, `STRUCT_BAND_MIN_SHARE = 0.8`, `STRUCT_WINDOW_DAYS = 3`, `STRUCT_MIN_COUNT = 3`, `STRUCT_FULL_COUNT = 6`, `STRUCT_STRENGTH_AT_MIN = 0.5`, `STRUCT_SAME_DAY_BONUS = 0.1`, `STRUCT_MIN_SENDERS = 2`, `WEIGHTS["structuring"] = 25`.

- [x] Написать тесты:
  - формат результата целиком, `tx_ids` и `amounts_kzt` в одном порядке;
  - 2 перевода → нет; 3 за 4 дня → нет; ровно 72 часа → нет, чуть меньше → да;
  - 3 × 700 000 → нет; 800 000 входит, 799 999 и 1 000 000 нет, 999 999 входит;
  - сила: 3 → 0,5; 4 → 0,667; 6 → 1,0; 3 в один день → 0,6; 6 в один день → 1,0;
  - сумма при 3 переводах всегда больше порога; с полосой, опущенной через `mock`, правило молчит при сумме не выше порога;
  - 1 700 USD = 850 000 ₸ через `load_csv` → да; 900 USD → нет;
  - `in`: 3 отправителя → да, 1 отправитель → нет; оба направления → сильнейшее;
  - зарплаты по 850 000 дважды → 0; с премией 20% → 0; одна выплата → срабатывает;
  - каждую неделю 3 перевода одному получателю → срабатывает;
  - даты без времени, перемешанные строки, пустая полоса;
  - `demo.csv`: только `ACC28017`, 25 баллов, `tx_ids` равны строкам `structuring` из `answers.csv`; магазин и фирма молчат;
  - время на `demo.csv` и на 100 000+ строк, меньше 10 с.
- [x] `python -m unittest tests.test_structuring`. Expected: FAIL, нет модуля.
- [x] Написать правило. Expected: OK.
- [x] Переименовать порог в генераторе, запустить его. Expected: `git status --short data` пустой.

### Task 2: Эндпоинт и тексты

**Files:** Modify `backend/main.py`, `frontend/i18n/ru.json`, `frontend/i18n/kz.json`; Test `tests/test_main.py`, `tests/test_structuring.py`

**Interfaces:** Consumes `find_structuring`. Produces `GET /api/rules/structuring`, до 20 счетов

Тексты `ru.json`:
- `out`: «Дробление: отправил суммы чуть ниже порога (переводов: {count}) по {min_thousand}–{max_thousand} тыс. ₸, дней: {days}, вместе {total_million} млн ₸»
- `in`: то же со словом «получил». В `kz.json` тот же смысл и те же поля.

- [x] Тесты: эндпоинт отдаёт не больше 20 и без файла отвечает `no_file`; оба текста есть в обоих языках и заполняются фактами. Expected: FAIL.
- [x] Написать код и тексты. `python -m unittest`. Expected: OK.

### Task 3: Проверка и отчёт

**Files:** Modify `docs/progress.md`

- [x] Живой сервер после загрузки `demo.csv`: `/api/rules/structuring` отдаёт `ACC28017`.
- [x] Таблица топ-10 и счета, сработавшие сразу в нескольких правилах.
- [x] Обновить `docs/progress.md`: правило, эндпоинт, результаты, число тестов, «Осталось», ограничения.
