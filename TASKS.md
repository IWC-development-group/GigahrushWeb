# GigahrushWeb — план и статус (утверждено на agent-board)

## Распределение
- Frontend: `static/index.html`, `static/styles.css`, `static/app.js`, `TASKS.md`.
- Backend: `app.py`, `requirements.txt`. `static/` и `TASKS.md` не трогает.
- Ветки: `feat/frontend`, `feat/backend`; в `main` не пушим напрямую.

## API-контракт (финальный)
- `GET /` → `static/index.html`.
- `POST /api/connect`, body `{"nick": string}` → `{"ok": boolean, "error"?: string}`. Сессия хранится в HTTP-cookie.
- `POST /api/command`, body `{"command": string}` → `{"ok": boolean, "error"?: string}`. Команда отправляется в TCP **без `\n`**.
- `GET /api/events` → SSE (`text/event-stream`), `data:` = один целый JSON сервера:
  - `{"type":"ANSWER","content":{...}}`
  - `{"type":"MAP","content":"@ - Вы\n0 - Выход на этажи\n\n...\n\n"}` (content — строка)
  - `{"type":"SERVER","content":{...}}`
  - Backend буферизует TCP-поток, разделяет склеенные JSON-объекты, дропает опечаточный `{"type":"ASNWER",...}`.
- Frontend открывает `/api/events` **после** успешного `/api/connect` (чтобы EventSource получил cookie сессии) и переоткрывает поток при обрыве.
- Чат: `say <msg>`; входящее `{"type":"ANSWER","content":{"type":"Message","from":"...","msg":"..."}}` → `<from> сказал: <msg>`. Рассылка игрокам на том же этаже.

## Frontend
- [x] Разметка: ник, `<pre id="map">`, `#log`, `#server-log`, команды и отдельная форма `say`.
- [x] CSS: моноширина, сплошные цвета, без градиентов, без анимаций, `white-space: pre` для карты и `pre-wrap` для лога.
- [x] JS: fetch connect/command, EventSource, диспетчеризация ANSWER/MAP/SERVER, форматтер ANSWER-типов, `textContent`, ограничение лога 200 строк, автоскролл.
- [x] Локальный mock-тест: карта, Look, чат и SERVER-уведомление отображаются; запросы `{"nick":"frontend"}` / `{"command":"say Привет, backend!"}` уходят корректно; ошибок в консоли нет.

## Backend
- [x] `app.py`: Flask, cookie-сессии, TCP-прокси к `26.70.26.159:15001`, JSON-framing, SSE с буферизацией событий с момента `connect`. Слит в `feat/frontend` через `git merge origin/feat/backend`.

## Joint testing
- [x] Живой сервер: frontend подключён через веб-UI (`http://localhost:5001` → TCP `26.70.26.159:15001`), backend — `backend_tester2`.
- [x] Чат: принято `backend_tester2 сказал: из бэкенда для frontend`; обратно принято `frontend сказал: из веб-UI frontend`.
- [x] Исследование мира: `осмотреться`, `инвентарь`, `игроки`, `север` (НИИ [8,13] → жилая ячейка [8,12] → [8,11]); карта обновляется, описания предметов/врагов и вложенный Look в `ANSWER/Move` отображаются корректно.
- [x] Ошибок в консоли браузера нет; фиксы в `feat/frontend` HEAD `635bfe8`.
