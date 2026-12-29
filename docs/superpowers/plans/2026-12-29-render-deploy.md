# Деплой на Render Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Проект готов к запуску на бесплатном Render: укладывается в 512 МБ и 0.1 CPU, понятно ведёт себя после перезапуска, описан в `render.yaml` и `README.md`.

**Architecture:** Один процесс `python -m backend` отдаёт и страницу, и API. Режим включает `APP_ENV=production`: в `config.py` он меняет пределы, найденные замером. Без `APP_ENV` всё как раньше.

**Tech Stack:** Python 3.13, FastAPI, uvicorn, Docker только для замеров, `pip-audit` только для проверки.

**Spec:** задача 12 из чата, решения ниже. Отдельного дизайн-документа нет.

## Условия Render, проверено 29.12.2026

- [512 МБ, 0.1 CPU](https://render.com/docs/blueprint-spec). [Сон через 15 минут, пробуждение около минуты, перезапуск в любой момент, файлы временные, 750 часов в месяц](https://render.com/docs/free).
- [Проверка здоровья](https://render.com/docs/health-checks): ответ за 5 с. 15 с неудач — запросы не идут, 60 с — сервер перезапускают.
- [Python](https://render.com/docs/python-version): файл `.python-version`, `3.13` подходит.
- [`FORWARDED_ALLOW_IPS=*`](https://render.com/docs/environment-variables) Render ставит сам.

## Решения

| Вопрос | Решение | Почему |
|---|---|---|
| Команда запуска | `python -m backend` | команда `uvicorn …` на Render поверила бы поддельному `X-Forwarded-For`, и лимиты можно было бы обойти |
| CORS, `ALLOWED_ORIGIN` | не добавляем | страница и API на одном адресе; выключенный CORS строже |
| `answers.csv` | остаётся в репозитории | нужен 9 файлам тестов; сервер его не отдаёт |
| `docs/demo/` | убираем из git и в `.gitignore` | в истории 2,5 МБ останутся, историю не переписываем |
| `versions/` | остаётся | архив утверждённого дизайна, сервер его не отдаёт |
| Журнал запросов | выключен в production | в адресах есть номера счетов из файла |

## Global Constraints

- Ключи не читать, не выводить и не просить. В файлах только названия переменных.
- Без `APP_ENV` поведение не меняется.
- Пределы только в `backend/config.py`, тексты только в `frontend/i18n/`, на ru и kz.
- Новых библиотек серверу не добавлять. «Пингователей» не делать.
- Без worktree и субагентов. Коммит в конце, без push.

## Review Focus

- Проверка здоровья во время тяжёлого анализа: ответ быстрее 5 с, иначе Render перезапустит сервер (Task 2).
- Двое загрузили файл одновременно: второй ждёт очереди, а не получает «сервер занят» через 5 с (Task 3).
- Сервер перезапустился, а страница открыта: любое действие ведёт на экран загрузки с причиной (Task 4).
- Сервер просыпается и вместо JSON приходит страница Render: понятное сообщение, а не пустой экран (Task 4).
- Ошибка внутри pandas содержит значение из файла: в журнал оно не попадает (Task 3).

---

### Task 1: Запуск и зависимости

**Files:** Create `requirements-dev.txt`, `render.yaml`; Modify `requirements.txt`, `backend/main.py`, `tests/test_main.py`, `tests/test_run.py`

**Interfaces:** Produces `GET /api/health` → `{"status": "ok"}`, `async def`, без cookie и сессии.

- [x] **Тесты.** Expected: FAIL.
  - `test_health_says_only_ok`: 200, тело ровно `{"status": "ok"}`, cookie не ставится.
  - `test_health_answers_while_all_threads_are_busy`: держим `upload_lock`, 45 загрузок ждут, ответ быстрее 1 с.
  - `test_render_file`: `render.yaml` содержит `plan: free`, `startCommand: python -m backend`, `healthCheckPath: /api/health`; у `GEMINI_API_KEY` и `GROQ_API_KEY` стоит `sync: false` и нет значений.
- [x] **Зависимости.** В чистом окружении Python 3.13 на Linux поставить нынешний `requirements.txt` и записать все версии, вместе с косвенными. `requirements-dev.txt`: `-r requirements.txt` и `pip-audit` с версией.
- [x] `pip-audit -r requirements.txt`. Expected: уязвимостей нет. Нашлись: показать пользователю, обновить только затронутое, прогнать все тесты.
- [x] **`render.yaml`:** web, python, free, `pip install -r requirements.txt`, `APP_ENV=production`, ключи с `sync: false`.
- [x] `python -m unittest`. Expected: OK.

### Task 2: Замеры

**Files:** временные скрипты вне репозитория; числа в `docs/progress.md`

- [x] Собрать контейнер `python:3.13-slim` с проектом, запустить с `--memory 512m --memory-swap 512m --cpus 0.1`, `APP_ENV=production`, пустыми ключами.
- [x] **Память**, `memory.current` и `memory.peak`: пустой, после `demo.csv`, после 3 сессий, на 25 000 и 30 000 строк. Отдельно тяжёлые файлы: почти у каждой строки свои счета, много цепочек для поиска колец.
- [x] **Время** анализа `demo.csv` на 0.1 CPU. Рядом то же на полном CPU и ×10.
- [x] **`/api/health`** каждые 2 с во время анализа: самый долгий ответ. Нужно меньше 5 с.
- [x] **Пробуждение:** секунды от запуска контейнера до первого ответа.
- [x] Пик памяти не выше 400 МБ: 100 МБ запаса, потому что настоящий сервер может отличаться.
- [x] **Стоп**, если анализ дольше 60 с, `/api/health` дольше 5 с или память выше 400 МБ: показать таблицу и варианты. Первый вариант: результат `demo.csv` считать один раз и отдавать всем, кто загрузил тот же файл.

Docker недоступен: замер процесса на Windows, время ×10, и прямо написать, что `/api/health` на 0.1 CPU не проверен.

### Task 3: Режим production

**Files:** Modify `backend/config.py`, `backend/loader.py`, `backend/main.py`, `backend/__main__.py`, `frontend/i18n/{ru,kz}.json`, `tests/test_loader.py`, `tests/test_main.py`, `tests/test_run.py`

**Interfaces:** Produces `config.PRODUCTION: bool`. Пределы из Task 2: `MAX_ROWS`, `MAX_SESSIONS`, `MAX_STORED_ITEMS`, `SESSION_MINUTES`, `UPLOAD_WAIT_SECONDS`.

- [x] **Тесты**, режим проверяем отдельным процессом с `APP_ENV`. Expected: FAIL.
  - Без `APP_ENV` все пределы прежние: `50_000`, `20`, `200_000`, `30`, `5`.
  - Лишняя строка в production: код `too_many_rows_demo`, текст «На демо-сервере лимит {max_rows} строк, полную версию можно запустить локально», ru и kz.
  - `/docs`, `/redoc`, `/openapi.json` → 404 и при `APP_ENV=production`, и при `RENDER`.
  - Журнал: загрузить файл со счётом `ACC99999`, вызвать `/api/trail` и ошибку с этим номером в тексте. В выводе сервера нет `ACC99999`, но есть тип ошибки, файл и строка.
- [x] **Код.** В production `access_log=False`, а у журнала ошибок фильтр, который оставляет тип и место без текста. `UPLOAD_WAIT_SECONDS` не меньше времени анализа из Task 2.
- [x] `python -m unittest`. Expected: OK.

### Task 4: Сообщения о перезапуске и ожидании

**Files:** Modify `backend/sessions.py`, `backend/main.py`, `frontend/js/{main,upload}.js`, `frontend/i18n/{ru,kz}.json`, `tests/test_sessions.py`, `tests/test_main.py`, `tests/test_loader.py`, `tools/browser/failures.js`

**Interfaces:** id сессии — `<метка запуска>.<случайная часть>`, метка новая при каждом старте сервера. Настоящий с виду id с чужой меткой → код `server_restarted`, иначе прежний `session_expired`.

- [x] **Тесты.** Expected: FAIL.
  - id от прошлого запуска → `server_restarted`; выдуманный `made-up` и истёкший → `session_expired`.
  - Браузер: сервер остановили и запустили снова, открыли счёт → экран загрузки, «Сервер перезапустился, загрузите файл ещё раз», кнопки «Выбрать файл» и «Загрузить демо-файл» видны. То же после обновления страницы, на ru и kz.
  - Браузер: ответ 503 с HTML → «Сервер не отвечает» и «Повторить».
  - Ожидание: на чужом адресе «Анализируем 20 793 строки, на демо-сервере это может занять до минуты», на своём компьютере прежний текст.
- [x] **Код.** Свой компьютер узнаём по `location.hostname`: `localhost` или `127.0.0.1`. Полоса ожидания уже движется, новую анимацию не добавляем.
- [x] `bash tools/browser/run.sh`, `node --test "tests/js/*.test.mjs"`. Expected: всё зелёное.

### Task 5: Репозиторий, README, итог

**Files:** Create `README.md`; Modify `.gitignore`, `docs/progress.md`; из git убрать `docs/demo/`

- [x] `.gitignore`: `docs/demo/`, `docs/docs ref/`, `tests/tmp/`, `*.zip`. `git rm --cached` для `docs/demo/`, сам файл на диске остаётся.
- [x] `git ls-files`: нет `.env`, видео, архивов, `tests/tmp/`. Поиск ключей по истории: по формату и командой из задания. Expected: значений нет.
- [x] `demo.csv` не больше `MAX_ROWS`, `python tools/evaluate.py` находит все 5 схем при пороге 40. Если лимит меньше файла: `demo-server.csv` с теми же схемами.
- [x] `README.md`: что это, запуск у себя, деплой, названия переменных, ограничения, данные синтетические.
- [x] `docs/progress.md`: режим, пределы, таблица замеров, что не проверено.
- [x] Все тесты, набор за набором. Затем коммит без push.
- [x] Инструкция пользователю: Blueprint из `render.yaml`, где вписать ключи, где журнал, как понять, что деплой прошёл.
