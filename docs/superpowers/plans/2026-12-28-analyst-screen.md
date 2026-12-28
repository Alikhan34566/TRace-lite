# Экран аналитика Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Экран, на котором аналитик загружает CSV, выбирает счёт, видит след денег и причины оценки.

**Architecture:** FastAPI отдаёт `frontend/index.html` на `/` и файлы на `/static/`. Страница собрана из маленьких JS-модулей без сборки. Роли, шаги и переводы графа считает `backend/trail.py`.

**Tech Stack:** FastAPI, pandas, networkx, чистый JS, Cytoscape.js 3.35.1 (MIT), IBM Plex Sans и IBM Plex Mono (OFL), `unittest`, `node --test`, `playwright-cli`.

**Spec:** `docs/superpowers/specs/2026-12-28-analyst-screen-design.md`

## Global Constraints

- Пороги и пределы бэкенда только в `backend/config.py`, тексты только в `frontend/i18n/`, цвета, размеры и отступы только в `frontend/styles/tokens.css`.
- Данные только через `textContent` и данные Cytoscape. Без `innerHTML`, inline-скриптов и `onclick`.
- Запросы по относительным путям, без CDN. CSP не ослабляем.
- Данные не мельче 14 px, контраст текста не ниже 4.5:1.
- Без worktree и субагентов. Коммит только по просьбе пользователя.
- После шага А и после шага Б: скриншоты и стоп до «да» пользователя.

## Review Focus

- Быстро открыли два счёта подряд: на экране последний, поздний ответ первого отброшен (Task 5).
- Счёт без причин, `main_reason: null`: строка и досье без `undefined` (Task 3).
- Сессия истекла посреди работы: экран загрузки с объяснением, а не пустые панели (Task 5).
- Хаб или дробление с тысячами переводов: ответ ограничен, скрытое посчитано (Task 4).
- Номер счёта из 40 знаков: не ломает строку, граф и досье (Task 3).

---

> После шага Б вид сменили на чёрно-белый и добавили GSAP. Актуальные вид и движение описаны в спецификации.

## Шаг А: внешний вид

### Task 1: Раздача страницы

**Files:** Modify `backend/main.py`, `tests/test_main.py`; Create `frontend/index.html`

**Interfaces:** Produces `GET /` → `frontend/index.html`, `GET /static/{path}` → файлы `frontend/`

Не монтировать на `/`: `GET /api/upload` тогда отвечает 404 вместо 405. Типы `.js` и `.woff2` задать через `mimetypes.add_type`: на Windows их берут из реестра, а с `nosniff` модуль с чужим типом не запустится.

- [x] Тест: `/` 200 `text/html` с CSP; `/static/i18n/ru.json` 200; `/static/../backend/config.py` 404; `GET /api/upload` 405. Expected: FAIL.
- [x] Код. `python -m unittest`. Expected: OK.

### Task 2: Дизайн-система

**Files:** Create `frontend/styles/tokens.css`, `frontend/styles/app.css`, `frontend/fonts/` (IBM Plex Sans и Mono в woff2, лицензии OFL), `frontend/vendor/cytoscape.min.js` с лицензией, `frontend/icons/*.svg` (своя для каждой роли)

- [x] Скачать файлы с GitHub `google/fonts` и из npm `cytoscape@3.35.1`.
- [x] `tokens.css`: `@font-face` и все значения из раздела «Вид» спецификации.
- [x] Проверка: в `app.css` и `js/` нет цветов. `grep -rnE '#[0-9a-fA-F]{3,8}\b' frontend/styles/app.css frontend/js`. Expected: пусто.

### Task 3: Раскладка на фальшивых данных

**Files:** Create `frontend/mock.json`, `frontend/js/{api,i18n,format,upload,list,graph,fold,dossier,main}.js`, `tests/js/format.test.mjs`, `tests/js/fold.test.mjs`; Modify `frontend/index.html`, `frontend/i18n/{ru,kz}.json`

**Interfaces:** Produces
- `api.js`: `get(path)`, `upload(file)`; ошибка: `ApiError {code, details}`, нет связи: `code = "offline"`. В шаге А отвечает из `mock.json`.
- `i18n.js`: `t(key, values)`, `setLang(lang)`; выбор хранится в `localStorage`
- `format.js`: `money(1250000)` → `1 250 000 ₸`; `reasonText(reason)`; `levelAt(card, threshold)`
- `fold.js`: `fold(trail, limit = 15)` → `{nodes, edges}`, свёрнутый узел `{group: role, size}`
- `upload.js`, `list.js`, `graph.js`, `dossier.js`: `show…(данные)`; `main.js` хранит состояние и клавиши

Правила: `levelAt`: оценка ≥ порога → `red`; иначе `level !== "green"` → `yellow`; иначе `green`. Плитка красных = `above`, жёлтых = `max(0, yellow + red - above)`. `fold` всегда оставляет выбранный счёт и счета с шагом кольца, добирает до 12 соседей по сумме, остальных сворачивает по ролям и складывает их стрелки.

- [x] Тесты `format`: `29.5` → `29,5`; группы бонуса словами; `null` → пустая причина; `levelAt` на 69, 70 и при пороге 80 и 30. Expected: FAIL, код, OK.
- [x] Тесты `fold`: 10 счетов без изменений; 31 счёт → не больше 15 узлов; сумма и число переводов сохраняются; кольцо не сворачивается. Expected: FAIL, код, OK. `node --test tests/js/`
- [x] `mock.json`: настоящие ответы API по `demo.csv` для `ACC72141` и `ACC79130`, счёт без причин, счёт из 40 знаков. Данные графа собрать по контракту `/api/trail`.
- [x] Тексты: раздел `ui`, `rule_names`, `roles`, `levels` на двух языках. Тест: наборы ключей `ru.json` и `kz.json` совпадают.
- [x] Экран загрузки, три панели, клавиши, пустые состояния, ошибка с «Повторить».
- [x] `playwright-cli` из временной папки, 1366×768 и 1920×1080: загрузка, кольцо, пустое состояние, ошибка (`route --abort`). `console`: 0 ошибок. `scrollWidth <= innerWidth`, в том числе на 900 px. Все клавиши нажать. Контраст посчитать по цветам готовой страницы.
- [x] Скриншоты, таблица контраста, объяснение решений. **Стоп: ждать «да».**

## Шаг Б: настоящий API

### Task 4: След денег и демо-файл

**Files:** Create `backend/trail.py`, `tests/test_trail.py`; Modify `backend/config.py`, `backend/main.py`, `tests/test_main.py`

**Interfaces:** Produces `trail(table, graph, cards, account) -> dict` по контракту спецификации, `GET /api/trail?account=`, `GET /demo.csv`. `config.py`: `TRAIL_MAX_ACCOUNTS = 200`, `TRAIL_MAX_TRANSFERS = 200`, `TRAIL_NEIGHBORS = 10`

- [x] Тесты на `demo.csv`:
  - `ACC72141`: 10 узлов, шаги 1–5 по порядку `cycle`, `ACC16545` `source`, остальные в кольце `transit`.
  - `ACC79130`: 31 узел, 25 `victim`, сам `transit`, 5 `receiver`; вход шаг 1, выход шаг 2.
  - `ACC69617` `source`; `ACC28017`: 2 узла, 1 стрелка, 9 переводов; у `ACC72648` отправители `victim`.
  - `ACC96277`: не больше 11 узлов, все `normal`, шагов нет.
- [x] Тест предела: 300 отправителей → 200 счетов и `hidden_accounts` 101; 300 переводов одной пары → 200 в `transfers`, `count` 300.
- [x] Тесты API: нет счёта, нет файла, чужая сессия не видна; `/demo.csv` отдаёт `data/demo.csv`. Expected: FAIL, код, OK.

### Task 5: Подключение

**Files:** Modify `frontend/js/api.js`, `frontend/js/main.js`, `frontend/js/upload.js`; Delete `frontend/mock.json`; Modify `docs/progress.md`

- [x] `api.js` через `fetch`. Ответы по счёту нумеруем и поздние отбрасываем. Ползунок ждёт 250 мс.
- [x] `playwright-cli` на живом сервере: демо-файл → кольцо → дроп → стрелка → таблица; порог 30, 70, 95, 100; RU/KZ и перезагрузка; файл без колонок; битые строки > 20%; скачивание `skipped.csv`.
- [x] Сбои: сервер остановлен → «Повторить» работает после запуска; удалённая cookie посреди работы → экран загрузки с текстом; первый ответ задержан, открыт второй счёт → виден второй.
- [x] `<img src=x onerror=alert(1)>` в `tx_id` и названии колонки: виден как текст или не виден, скрипт не запускается.
- [x] `python -m unittest`, `node --test tests/js/`, `grep -rn 'innerHTML\|onclick\|https\?://' frontend/js frontend/index.html`. Expected: OK, OK, пусто.
- [x] `docs/progress.md`: экран, новые адреса, казахские строки, в которых не уверены, как проверить руками. Скриншоты и стоп.
