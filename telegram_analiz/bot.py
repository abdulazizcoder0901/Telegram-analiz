"""Yopiq kanalga qo'shilish so'rovlarini darhol tasdiqlovchi bot (Telegram Bot API, kutubxonasiz).

Telegram so'rov kelganda webhook'ga `chat_join_request` yuboradi; bot uni shartsiz
`approveChatJoinRequest` bilan tasdiqlaydi va kunlik hisobni Upstash'da oshiradi.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.request
from datetime import date
from typing import Any, Callable

API = "https://api.telegram.org/bot{token}/{method}"
COUNT_KEY = "tg:junior_academy:bot_approved"
CHAT_KEY = "tg:bot:chat_id"


def webhook_secret(token: str) -> str:
    """Webhook sarlavhasi uchun maxfiy qiymat: tokendan hosil qilinadi (A-Z, a-z, 0-9)."""
    return hmac.new(token.encode(), b"telegram-webhook", hashlib.sha256).hexdigest()


def secret_ok(token: str, header: str | None) -> bool:
    return bool(token) and hmac.compare_digest(webhook_secret(token), header or "")


def make_api(token: str, opener: Callable | None = None) -> Callable[[str, dict], dict]:
    opener = opener or urllib.request.urlopen

    def call(method: str, params: dict) -> dict:
        request = urllib.request.Request(
            API.format(token=token, method=method),
            data=json.dumps(params).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with opener(request, timeout=8) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:  # Telegram xato tafsilotini tanada qaytaradi
            try:
                return json.loads(exc.read().decode("utf-8"))
            except ValueError:
                return {"ok": False, "description": f"HTTP {exc.code}"}

    return call


def _allowed_chat(chat_id: int, store: Any, channel_id: str | None) -> bool:
    """TG_CHANNEL_ID berilgan bo'lsa shu kanal; aks holda birinchi kelgan kanal eslab qolinadi."""
    if channel_id:
        return str(chat_id) == str(channel_id).strip()
    if store is None:
        return True
    try:
        store.set_once(CHAT_KEY, chat_id)
        return str(store.get(CHAT_KEY)) == str(chat_id)
    except Exception:
        return True


def handle_update(update: dict, api_call: Callable[[str, dict], dict], store: Any = None,
                  today: date | None = None, channel_id: str | None = None) -> dict:
    """Bitta update'ni qayta ishlaydi va nima qilinganini qaytaradi (log uchun)."""
    req = update.get("chat_join_request") if isinstance(update, dict) else None
    if not req:
        return {"action": "ignored"}
    chat_id = (req.get("chat") or {}).get("id")
    user_id = (req.get("from") or {}).get("id")
    if chat_id is None or user_id is None:
        return {"action": "ignored"}
    if not _allowed_chat(chat_id, store, channel_id):
        return {"action": "foreign_chat", "chat_id": chat_id}
    try:
        result = api_call("approveChatJoinRequest", {"chat_id": chat_id, "user_id": user_id})
    except Exception as exc:
        return {"action": "error", "user_id": user_id, "error": str(exc)}
    if not result.get("ok"):
        return {"action": "error", "user_id": user_id, "error": result.get("description")}
    if store is not None:
        try:
            store.store._command("HINCRBY", COUNT_KEY, (today or date.today()).isoformat(), "1")
        except Exception:
            pass
    return {"action": "approved", "user_id": user_id, "chat_id": chat_id}


def setup_webhook(api_call: Callable[[str, dict], dict], token: str, url: str) -> dict:
    """Webhook'ni ulaydi va Telegram'dagi holatini qaytaradi."""
    result = api_call("setWebhook", {
        "url": url,
        "secret_token": webhook_secret(token),
        "allowed_updates": ["chat_join_request", "message"],
        "drop_pending_updates": False,
    })
    info = api_call("getWebhookInfo", {})
    me = (api_call("getMe", {}) or {}).get("result")
    username = me.get("username") if isinstance(me, dict) else None
    return {"setWebhook": result, "webhook": info.get("result"), "bot": username}
