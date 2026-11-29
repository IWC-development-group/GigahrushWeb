"""Ручной smoke-тест живого сервера через HTTP-прокси.

Пример: python tests/live_probe.py --nick backend_probe --message "привет"
"""

from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.request
from http.cookiejar import CookieJar


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:5000")
    parser.add_argument("--host", default="26.70.26.159")
    parser.add_argument("--port", type=int, default=15001)
    parser.add_argument("--nick", default="backend_probe")
    parser.add_argument("--message", default="Проверка чата от бэкенда")
    parser.add_argument("--duration", type=float, default=4.0)
    parser.add_argument("--repeat", type=float, default=0.0, help="Интервал повторного say в секундах")
    parser.add_argument(
        "--commands",
        nargs="*",
        help="Команды для отправки (по умолчанию: осмотреться, say <message>)",
    )
    args = parser.parse_args()
    commands = args.commands or ["осмотреться", f"say {args.message}"]

    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar())
    )

    def post(path: str, payload: dict) -> dict:
        request = urllib.request.Request(
            args.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(request, timeout=10) as response:
            return json.load(response)

    print("connect:", post("/api/connect", {
        "host": args.host, "port": args.port, "nick": args.nick
    }), flush=True)

    stop = threading.Event()

    def read_events() -> None:
        try:
            with opener.open(args.base + "/api/events", timeout=10) as response:
                while not stop.is_set():
                    line = response.readline()
                    if not line:
                        break
                    if line.startswith(b"data:"):
                        print("event:", line.decode("utf-8", "replace").strip(), flush=True)
        except Exception as exc:  # noqa: BLE001 - ручной диагностический скрипт
            print("events error:", exc, flush=True)

    thread = threading.Thread(target=read_events, daemon=True)
    thread.start()
    time.sleep(0.5)

    # Сервер читает одну команду на read_some: без паузы быстрые команды склеиваются.
    for command in commands:
        print("command", command, "->", post("/api/command", {"command": command}), flush=True)
        time.sleep(0.4)

    start = time.monotonic()
    message_number = 0
    while time.monotonic() - start < args.duration and not stop.is_set():
        if args.repeat <= 0:
            time.sleep(args.duration)
            break
        time.sleep(min(args.repeat, args.duration - (time.monotonic() - start)))
        if stop.is_set():
            break
        message_number += 1
        command = f"say {args.message} #{message_number}"
        print("command", command, "->", post("/api/command", {"command": command}), flush=True)

    stop.set()
    print("disconnect:", post("/api/disconnect", {}), flush=True)


if __name__ == "__main__":
    main()
