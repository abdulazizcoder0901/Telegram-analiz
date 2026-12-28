"""Vercel funksiyasi: eshik sahnasi uchun oxirgi kirish va chiqishlar.

    GET /api/door                → {"live", "ready", "names": bool, "joined": n, "left": n, "events": [{"t", "at", "n"}]}
    GET /api/door?open=<kalit>   → shu brauzerda ismlarni ko'rsatish (cookie) va dashboardga o'tish
    GET /api/door?close=1        → ismlarni yana yashirish

Ismlar faqat to'g'ri cookie bilan qaytadi; kalit ``door.names_token(LOGIN_KEY)``.
"""

from __future__ import annotations

import json
import os
import sys
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from telegram_analiz import door, history  # noqa: E402

FLAGS = "Path=/; HttpOnly; Secure; SameSite=Lax"


def handle(query: dict[str, list[str]], cookie_header: str) -> tuple[int, dict, dict[str, str]]:
    login_key = os.environ.get("LOGIN_KEY")
    if query.get("close"):
        return 302, {}, {"Location": "/", "Set-Cookie": f"{door.COOKIE}=; Max-Age=0; {FLAGS}"}
    given = (query.get("open") or [""])[0]
    if given:
        if not door.allowed(given, login_key):
            return 403, {"error": "Havola noto'g'ri yoki eskirgan."}, {}
        return 302, {}, {"Location": "/", "Set-Cookie": f"{door.COOKIE}={given}; Max-Age=31536000; {FLAGS}"}
    try:
        morsel = SimpleCookie(cookie_header).get(door.COOKIE)
    except CookieError:
        morsel = None
    base = history.store_from_env()
    data, feed, live = None, [], False
    if base:
        store = history.JSONStore(base)
        data = store.get(door.storage_key(history.CHANNEL))
        feed, live = door.load_feed(store, history.CHANNEL)
    return 200, door.public_view(data, door.allowed(morsel.value if morsel else "", login_key), feed, live), {}


class handler(BaseHTTPRequestHandler):  # Vercel shu nomni qidiradi
    def log_request(self, code="-", size="-"):
        # Havoladagi maxfiy kalitlar (key, open) jurnalga tushmasin: faqat yo'l yoziladi.
        self.log_message('"%s %s" %s', self.command, self.path.split("?")[0], str(getattr(code, "value", code)))

    def do_GET(self):
        try:
            status, payload, headers = handle(parse_qs(urlparse(self.path).query), self.headers.get("Cookie") or "")
        except Exception as exc:  # noqa: BLE001
            print(f"[door] xato: {type(exc).__name__}", flush=True)
            status, payload, headers = 502, {"error": "Ma'lumotni olib bo'lmadi."}, {}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Robots-Tag", "noindex")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)
