"""Telegram webhook: qo'shilish so'rovlarini tasdiqlaydi va hisobot qabul qiluvchisini (/start) ulaydi.

Muhit o'zgaruvchilari:
  TG_BOT_TOKEN   — @BotFather bergan token (bot kanalda "Foydalanuvchilarni qo'shish" huquqli admin)
  BOT_SETUP_KEY  — /api/bot?setup=1&key=... orqali webhook'ni ulash uchun kalit
  TG_CHANNEL_ID  — ixtiyoriy: faqat shu kanal so'rovlari tasdiqlanadi
"""

from __future__ import annotations

import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from telegram_analiz import bot, daily, door, history  # noqa: E402

WEBHOOK_URL = "https://telegram-analiz-ten.vercel.app/api/bot"


def _store():
    base = history.store_from_env()
    return history.JSONStore(base) if base else None


def handle_post(headers, body: bytes, env=None, api_factory=None, store=None):
    env = os.environ if env is None else env
    header = headers.get("X-Telegram-Bot-Api-Secret-Token")
    token = env.get("TG_BOT_TOKEN", "")
    if not bot.secret_ok(token, header):  # hisobot boti (tokeni bazada)
        token = ((store.get(daily.CONFIG_KEY) if store else None) or {}).get("token", "")
    if not bot.secret_ok(token, header):
        return 403, {"ok": False}
    try:
        update = json.loads(body.decode("utf-8") or "{}")
    except ValueError:
        return 200, {"ok": True, "action": "bad_json"}
    factory = api_factory or bot.make_api
    if store and isinstance(update, dict) and (update.get("chat_member") or update.get("my_chat_member")):
        event = bot.member_event(update, history.CHANNEL)
        if event:
            door.push(store, history.CHANNEL, event)  # xato bo'lsa 500 qaytadi va Telegram qayta yuboradi
        outcome = {"action": event["t"] if event else "ignored"}
    elif store and isinstance(update, dict) and update.get("message"):
        try:
            outcome = daily.handle_message(update["message"], store, factory)
        except Exception as exc:  # noqa: BLE001 — 200 qaytmasa Telegram xabarni qayta-qayta yuboradi
            outcome = {"action": "error", "error": type(exc).__name__}
    else:
        outcome = bot.handle_update(update, factory(token), store, channel_id=env.get("TG_CHANNEL_ID"))
    print("bot:", json.dumps(outcome))
    return 200, {"ok": True, **outcome}


def handle_get(query, env=None, api_factory=None):
    env = os.environ if env is None else env
    token = env.get("TG_BOT_TOKEN", "")
    key = env.get("BOT_SETUP_KEY", "")
    given = (query.get("key") or [""])[0]
    if not key or not hmac.compare_digest(key, given):
        return 403, {"ok": False, "error": "forbidden"}
    if not token:
        return 200, {"ok": False, "error": "TG_BOT_TOKEN Vercel'ga qo'shilmagan"}
    api_call = (api_factory or bot.make_api)(token)
    if (query.get("setup") or [""])[0] == "1":
        return 200, {"ok": True, **bot.setup_webhook(api_call, token, WEBHOOK_URL)}
    info = api_call("getWebhookInfo", {})
    return 200, {"ok": True, "webhook": info.get("result")}


class handler(BaseHTTPRequestHandler):  # Vercel shu nomni qidiradi
    def log_request(self, code="-", size="-"):
        # Havoladagi maxfiy kalitlar (key, open) jurnalga tushmasin: faqat yo'l yoziladi.
        self.log_message('"%s %s" %s', self.command, self.path.split("?")[0], str(getattr(code, "value", code)))

    def _reply(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        store = None
        try:
            store = _store()
        except Exception:
            pass
        self._reply(*handle_post(self.headers, body, store=store))

    def do_GET(self):
        self._reply(*handle_get(parse_qs(urlparse(self.path).query)))
