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
- [ ] См. `app.py` в `feat/backend` (по подтверждению на доске: живой сервер проверен).

## Joint testing
- [ ] Подключить frontend nick=`frontend` и backend nick=`backend_tester` к `26.70.26.159:15001`, обменяться `say`, сверить карту и лог.
