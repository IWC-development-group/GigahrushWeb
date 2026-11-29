"""Flask TCP-прокси для текстовой MUD-игры «Гигахрущ».

Браузер не умеет работать с чистым TCP, поэтому этот модуль держит одно
TCP-соединение на каждую сессию браузера и отдаёт события сервера через SSE.
Сообщения сервера пересылаются без изменения (сырой JSON), чтобы клиент
мог сам форматировать лог, чат и ASCII-карту.
"""

from __future__ import annotations

import codecs
import json
import os
import queue
import socket
import threading
import time
import uuid
from typing import Any

from flask import Flask, Response, g, jsonify, request, send_from_directory, stream_with_context

DEFAULT_HOST = "26.70.26.159"
DEFAULT_PORT = 15001
COOKIE_NAME = "gigahrush_sid"
MAX_NICK_LENGTH = 64
MAX_COMMAND_LENGTH = 4096
# Session.cpp читает команду в буфер 256 байт за один read_some: более
# длинная запись разбирается сервером как две команды (вторая — unknown).
SERVER_COMMAND_LIMIT = 220
MAX_PENDING_EVENTS = 512
MAX_BUFFER_LENGTH = 1024 * 1024
COMMAND_INTERVAL = 0.15
RECV_SIZE = 65536

app = Flask(__name__, static_folder="static", static_url_path="/static")


class JsonStreamParser:
    """Разбирает последовательность JSON-объектов без разделителей.

    Сервер пишет в сокет `.dump()` каждого сообщения подряд, а TCP не
    сохраняет границы записей: один recv может вернуть полтора объекта,
    а следующий — окончание второго.
    """

    def __init__(self) -> None:
        self._utf8 = codecs.getincrementaldecoder("utf-8")("replace")
        self._json = json.JSONDecoder()
        self._buffer = ""

    def feed(self, data: bytes) -> list[dict[str, Any]]:
        self._buffer += self._utf8.decode(data)
        objects: list[dict[str, Any]] = []

        while True:
            stripped = self._buffer.lstrip()
            if not stripped:
                self._buffer = ""
                break

            start = len(self._buffer) - len(stripped)
            try:
                obj, end = self._json.raw_decode(self._buffer, start)
            except json.JSONDecodeError:
                # Мусор в начале потока выкидываем, незавершённый JSON ждём.
                if stripped[0] not in "{[":
                    self._buffer = self._buffer[start + 1 :]
                    continue
                break

            if isinstance(obj, dict):
                objects.append(obj)
            self._buffer = self._buffer[start + end :]

        if len(self._buffer) > MAX_BUFFER_LENGTH:
            self._buffer = ""
        return objects


class GameSession:
    """Одно TCP-подключение игрока и очередь событий для SSE."""

    def __init__(self) -> None:
        self.socket: socket.socket | None = None
        self.queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=MAX_PENDING_EVENTS)
        self.nick = ""
        self.alive = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._send_lock = threading.Lock()
        self._last_send = 0.0
        self._last_map: str | None = None

    def connect(self, host: str, port: int, nick: str) -> None:
        sock = socket.create_connection((host, port), timeout=5)
        sock.settimeout(None)
        self.socket = sock
        self.nick = nick
        self.alive = True
        # Нативный клиент отправляет ник и команды точной строкой, без \n.
        sock.sendall(nick.encode("utf-8"))
        self._thread = threading.Thread(
            target=self._read_loop, daemon=True, name=f"mud-reader-{nick}"
        )
        self._thread.start()

    def send(self, command: str) -> None:
        if self.socket is None or not self.alive:
            raise OSError("Нет активного соединения с игровым сервером")
        with self._send_lock:
            # Сервер читает команды через read_some: две записи подряд могут
            # склеиться в один буфер и быть разобраны как одна команда.
            delay = COMMAND_INTERVAL - (time.monotonic() - self._last_send)
            if delay > 0:
                time.sleep(delay)
            self.socket.sendall(command.encode("utf-8"))
            self._last_send = time.monotonic()

    def close(self) -> None:
        self._stop.set()
        self.alive = False
        sock = self.socket
        self.socket = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            if threading.current_thread() is not self._thread:
                self._thread.join(timeout=1)
        self._emit(
            {
                "type": "STATUS",
                "content": {"state": "disconnected", "text": "Отключено от сервера"},
            }
        )

    def _emit(self, event: dict[str, Any]) -> None:
        try:
            self.queue.put_nowait(event)
        except queue.Full:
            # Карта приходит дважды в секунду и быстро теснит лог — её и выбрасываем.
            try:
                oldest = self.queue.get_nowait()
            except queue.Empty:
                return
            if oldest.get("type") == "MAP":
                self.queue.put_nowait(event)
            else:
                self.queue.put_nowait(oldest)
                self.queue.put_nowait(event)

    def _read_loop(self) -> None:
        parser = JsonStreamParser()
        try:
            while not self._stop.is_set() and self.socket is not None:
                try:
                    data = self.socket.recv(RECV_SIZE)
                except OSError:
                    break
                if not data:
                    break
                for event in parser.feed(data):
                    self._handle(event)
        finally:
            self.alive = False
            if not self._stop.is_set():
                self._emit(
                    {
                        "type": "STATUS",
                        "content": {
                            "state": "disconnected",
                            "text": "Соединение с игровым сервером закрыто",
                        },
                    }
                )

    def _handle(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        # В сервере есть опечатка 'ASNWER' в ответе на команду say.
        if kind == "ASNWER":
            return
        if kind == "MAP":
            text = event.get("content")
            if not isinstance(text, str) or text == self._last_map:
                return
            self._last_map = text
        elif kind not in ("ANSWER", "SERVER"):
            return
        self._emit(event)


_sessions: dict[str, GameSession] = {}
_sessions_lock = threading.RLock()


def _current_session() -> GameSession | None:
    with _sessions_lock:
        return _sessions.get(g.sid)


def split_long_command(text: str, limit: int = SERVER_COMMAND_LIMIT) -> list[str]:
    """Разбить длинный `say` на несколько сообщений, помещающихся в буфер сервера.

    Другие команды разбивать нельзя: сервер потеряет смысл команды.
    """
    if len(text.encode("utf-8")) <= limit:
        return [text]
    prefix = "say "
    if not text.startswith(prefix):
        return [text]
    prefix_size = len(prefix.encode("utf-8"))
    parts: list[str] = []
    current = prefix
    current_size = prefix_size
    for char in text[len(prefix) :]:
        char_size = len(char.encode("utf-8"))
        if current_size + char_size > limit and len(current) > len(prefix):
            parts.append(current)
            current = prefix
            current_size = prefix_size
        current += char
        current_size += char_size
    if len(current) > len(prefix):
        parts.append(current)
    return parts


def _validate_connection(data: dict[str, Any]) -> tuple[str, int, str]:
    host = str(data.get("host") or DEFAULT_HOST).strip()
    nick = str(data.get("nick") or "").strip()
    try:
        port = int(data.get("port") or DEFAULT_PORT)
    except (TypeError, ValueError) as exc:
        raise ValueError("Некорректный порт") from exc

    if not host or len(host) > 255:
        raise ValueError("Некорректный адрес сервера")
    if not 1 <= port <= 65535:
        raise ValueError("Порт вне диапазона 1-65535")
    if not nick or len(nick) > MAX_NICK_LENGTH:
        raise ValueError("Ник должен быть от 1 до 64 символов")
    if any(ch in nick for ch in "\r\n\0"):
        raise ValueError("Ник не может содержать переводы строк")
    return host, port, nick


@app.before_request
def _ensure_session_id() -> None:
    g.sid = request.cookies.get(COOKIE_NAME) or uuid.uuid4().hex


@app.after_request
def _set_session_cookie(response: Response) -> Response:
    if not request.cookies.get(COOKIE_NAME):
        response.set_cookie(
            COOKIE_NAME, g.sid, httponly=True, samesite="Lax", max_age=86400
        )
    return response


@app.get("/")
def index() -> Response:
    return send_from_directory(app.static_folder, "index.html")


@app.post("/api/connect")
def connect() -> tuple[Response, int] | Response:
    data = request.get_json(silent=True) or {}
    try:
        host, port, nick = _validate_connection(data)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400

    with _sessions_lock:
        previous = _sessions.pop(g.sid, None)
    if previous is not None:
        previous.close()

    session = GameSession()
    try:
        session.connect(host, port, nick)
    except OSError as exc:
        return jsonify(ok=False, error=f"Не удалось подключиться: {exc}"), 502

    with _sessions_lock:
        _sessions[g.sid] = session
    return jsonify(ok=True)


@app.post("/api/command")
def command() -> tuple[Response, int] | Response:
    data = request.get_json(silent=True) or {}
    text = str(data.get("command") or "").strip("\r\n")
    if not text.strip():
        return jsonify(ok=False, error="Пустая команда"), 400
    if len(text.encode("utf-8")) > MAX_COMMAND_LENGTH:
        return jsonify(ok=False, error="Команда слишком длинная"), 400

    parts = split_long_command(text)
    if any(len(part.encode("utf-8")) > SERVER_COMMAND_LIMIT for part in parts):
        return jsonify(ok=False, error="Команда слишком длинная для сервера"), 400

    session = _current_session()
    if session is None:
        return jsonify(ok=False, error="Сначала подключитесь"), 409
    try:
        for part in parts:
            session.send(part)
    except OSError as exc:
        return jsonify(ok=False, error=str(exc)), 502
    return jsonify(ok=True)


@app.post("/api/disconnect")
def disconnect() -> Response:
    with _sessions_lock:
        session = _sessions.pop(g.sid, None)
    if session is not None:
        session.close()
    return jsonify(ok=True)


@app.get("/api/events")
def events() -> Response:
    def stream():
        while True:
            session = _current_session()
            if session is None:
                yield ": waiting\n\n"
                time.sleep(0.5)
                continue
            try:
                event = session.queue.get(timeout=1.0)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"

    return Response(
        stream_with_context(stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), threaded=True)
