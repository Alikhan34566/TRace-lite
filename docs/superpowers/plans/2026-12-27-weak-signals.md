# Правила «новый или спящий счёт» и «рост оборота» Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Добавить два слабых признака и две схемы в генератор.

**Architecture:** `find_account_age(table)` и `find_spike(table)` возвращают результаты `make_result`, сильные первыми. Функция `millions` переезжает из `structuring.py` в `base.py`, потому что нужна трём правилам.

**Tech Stack:** pandas, numpy, FastAPI, unittest.

**Spec:** `docs/superpowers/specs/2026-12-27-weak-signals-design.md`

## Global Constraints

- Пороги и веса только в `backend/config.py`, тексты только в `frontend/i18n/`.
- Первые 20 780 строк `demo.csv` и строки старых схем в `answers.csv` не меняются.
- Без новых библиотек, worktree и субагентов. Коммит только по просьбе пользователя.

## Review Focus

- Файл короче двух недель: «новых» счетов нет.
- В датах нет времени: оба правила работают.
- Две паузы у счёта: берётся та, после которой оборот больше.
- Строки не по времени: результат тот же.
- Пустая таблица: пустой список.

---

### Task 1: Генератор

**Files:** Modify `generator/generate.py`, `data/*.csv`, `tests/test_loader.py`

- [x] Сохранить копию старых CSV. Добавить `new_account` и `car_sale`, обновить `assert` со списком схем.
- [x] Запустить дважды. Expected: файлы одинаковые; старый `demo.csv` совпадает с началом нового; старый `answers.csv` тоже.
- [x] Обновить числа строк в `test_loader.py`: 20 793 всего, 20 781 принято. Старые тесты: OK.

### Task 2: Новый или спящий счёт

**Files:** Create `backend/rules/account_age.py`, `tests/test_account_age.py`; Modify `backend/config.py`, `backend/rules/base.py`, `backend/rules/structuring.py`

**Interfaces:** Produces `find_account_age(table) -> list[dict]`; `reason_key`: `rule.account_age.new`, `rule.account_age.dormant`; `millions(kzt) -> str` в `base.py`

Новое в `config.py`: `AGE_NEW_DAYS = 7`, `AGE_NEW_WINDOW_DAYS = 3`, `AGE_GAP_DAYS = 14`, `AGE_WAKE_WINDOW_DAYS = 7`, `AGE_MIN_AMOUNT_KZT = 1_000_000`, `AGE_FULL_AMOUNT_KZT = 5_000_000`, `AGE_STRENGTH_AT_MIN = 0.5`, `AGE_PROOF_SHARE = 0.8`, `WEIGHTS["account_age"] = 10`.

- [x] Тесты: формат; 1,5 млн за 2 дня → `new`, 200 тыс. → нет, ровно 1 млн → да; первая операция за 7 суток до конца → нет; деньги на 4-й день не считаются; отправленные новым счётом не считаются; пауза 13 дней → нет, 14 → `dormant`; сила 1 млн → 0,5, 3 млн → 0,75, 5 и 9 млн → 1,0; доказательства без мелочи; USD через `load_csv`; строки из Review Focus. Expected: FAIL, нет модуля.
- [x] Правило. Expected: OK.

### Task 3: Рост оборота

**Files:** Create `backend/rules/spike.py`, `tests/test_spike.py`; Modify `backend/config.py`

**Interfaces:** Produces `find_spike(table) -> list[dict]`; `reason_key`: `rule.spike.reason`

Новое в `config.py`: `SPIKE_WEEK_DAYS = 7`, `SPIKE_MIN_RATIO = 5`, `SPIKE_FULL_RATIO = 20`, `SPIKE_STRENGTH_AT_MIN = 0.5`, `SPIKE_MIN_TURNOVER_KZT = 500_000`, `SPIKE_MIN_PAST_WEEKS = 2`, `WEIGHTS["spike"] = 15`.

- [x] Тесты: формат; 4 раза → нет, 5 → да; с 10 000 до 100 000 ₸ → нет; одна прошлая неделя → нет; пустая неделя не входит в среднее; вход и выход складываются; сила 5 → 0,5, 12,5 → 0,75, 20 и 50 → 1,0; из двух недель берётся сильнейшая; USD; строки из Review Focus. Expected: FAIL.
- [x] Правило. Expected: OK.

### Task 4: Эндпоинты и тексты

**Files:** Modify `backend/main.py`, `frontend/i18n/ru.json`, `frontend/i18n/kz.json`, `tests/test_main.py`

**Interfaces:** Produces `GET /api/rules/account_age`, `GET /api/rules/spike`, до 20 счетов

Тексты `ru.json`:
- `new`: «Новый счёт: первая операция в данных {first_seen}, за первые дни получил {amount_million} млн ₸»
- `dormant`: «Спящий счёт: перерыв без операций (дней: {gap_days}), после него оборот за неделю {amount_million} млн ₸»
- `spike`: «Рост оборота: за неделю с {week} в {ratio_text} раза больше обычного, {turnover_million} млн ₸ вместо {baseline_text} ₸»

- [x] Тесты эндпоинтов и заполнения текстов на двух языках, затем код. Expected: OK.

### Task 5: Проверка и отчёт

**Files:** Modify `docs/progress.md`

- [x] Тест на `demo.csv`: новый счёт и дроп в `account_age`; продавец машины только в `spike`; фирма и магазин молчат в обоих правилах.
- [x] Время на `demo.csv` и 100 000 строк, меньше 10 с.
- [x] Все тесты проекта; живой сервер; топ-10 и сводка по шести правилам; `docs/progress.md`.
