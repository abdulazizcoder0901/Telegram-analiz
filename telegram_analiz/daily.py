"""Kunlik hisobot: kechagi kun natijalari bot orqali admin(lar)ga yuboriladi.

Bot va qabul qiluvchilar bazada: ``tg:report_bot`` = {"token", "username", "code", "chats": [id, ...]}.
Qabul qiluvchi bo'lish uchun botni maxfiy ``?start=<code>`` havolasi orqali ochish kerak.
"""

from __future__ import annotations

import hmac
import html
import json
import os
import secrets
import time
import urllib.request
from datetime import date
from typing import Any, Callable

from . import bot, plan
from .filters import MONTHS_FULL
from .history import CHANNEL

SITE = "https://telegram-analiz-ten.vercel.app"
# Cloudflare Worker ishlasa, LIVE_URL uning manzili: Telegram xabari u orqali o'tadi va sahifalarga darhol signal ketadi.
PUBLIC = (os.environ.get("LIVE_URL") or SITE).rstrip("/")
WEBHOOK_URL = PUBLIC + "/api/bot"
CONFIG_KEY = "tg:report_bot"
SENT_KEY = "tg:report_sent:{day}"


class ReportError(RuntimeError):
    pass


def _n(value: Any) -> str:
    return "—" if value is None else f"{round(value):,}".replace(",", " ")


def _signed(value: Any) -> str:
    return "—" if value is None else ("+" if value > 0 else "−" if value < 0 else "") + _n(abs(value))


def fetch_data(opener: Callable | None = None) -> dict[str, Any]:
    """Saytning o'zidan kechagi kun ma'lumoti (yangi yig'ilgan)."""
    url = f"{SITE}/api/analyze?preset=yesterday&format=json&v={int(time.time())}"
    with (opener or urllib.request.urlopen)(url, timeout=50) as response:
        return json.loads(response.read().decode("utf-8"))


def _plan_lines(items: list[dict], ctx: dict[str, Any]) -> list[str]:
    left_days = ctx["days_total"] - ctx["days_elapsed"]
    lines = []
    for item in items:
        target = item.get("plan")
        if not target:
            continue
        meta = plan.METRICS.get(item.get("metric")) or plan.METRICS["custom"]
        custom = item.get("metric") == "custom"
        fact = item.get("actual") if custom else ctx["actuals"].get(item["metric"])
        label = html.escape((item.get("name") if custom else "") or meta["label"], quote=False)
        line = f"• {label}: <b>{_n(fact)}</b> / {_n(target)}"
        if fact is not None and meta["dir"] == "up":
            line += f" ({max(0, round(100 * fact / target))}%)"
            need = target - fact
            if need > 0 and left_days > 0 and meta["kind"] == "sum":
                line += f", kuniga yana {_n(-(-need // left_days))} kerak"
        lines.append(line)
    return lines


def build_text(data: dict[str, Any], items: list[dict]) -> str:
    day = date.fromisoformat(data["filters"]["from"])
    month = MONTHS_FULL[day.month].capitalize()
    row = next((r for r in (data.get("followers") or {}).get("days") or [] if r["date"] == day.isoformat()), None)
    out = [f"📊 <b>Junior IT: {day.day}-{month.lower()} hisoboti</b>", ""]
    if row and row.get("joined") is not None:
        net = row.get("net")
        out += [f"➕ Qo'shildi: <b>{_n(row['joined'])}</b>", f"➖ Chiqib ketdi: <b>{_n(row.get('left'))}</b>",
                f"{'📉' if (net or 0) < 0 else '📈'} Sof o'zgarish: <b>{_signed(net)}</b>",
                f"👥 Kun oxirida: <b>{_n(row.get('total'))}</b> obunachi"]
    else:
        out += [f"👥 Obunachilar: <b>{_n(data['chat'].get('subscribers'))}</b>",
                "⚠️ Qo'shilgan va chiqib ketganlar soni bu kun uchun olinmadi."]
    totals, channel = data.get("totals") or {}, data.get("channel") or {}
    posts = totals.get("messages") or 0
    out.append("")
    out.append(f"📝 Postlar: <b>{posts}</b>" + (f" · 👁 {_n(channel.get('total_views'))} ko'rish · "
                                               f"❤️ {_n(totals.get('reactions'))} reaksiya" if posts else " (post chiqmagan)"))
    leads = data.get("leads")
    if leads and not leads.get("partial"):
        waiting = leads.get("waiting") or 0
        out.append(f"🙋 Lidlar (\"+\" yozganlar): <b>{_n(leads['total'])}</b>"
                   + (f" · javobsiz {_n(waiting)}" if waiting else ""))
    ctx = data["plan_context"]
    act = ctx["actuals"]
    out += ["", f"🗓 <b>{month} boshidan</b>",
            f"Qo'shildi {_n(act.get('joined'))} · chiqdi {_n(act.get('left'))} · sof {_signed(act.get('net'))}",
            f"Postlar {_n(act.get('posts'))} · o'rtacha ko'rish {_n(act.get('avg_views'))}"
            + (f" · lidlar {_n(act['leads'])}" if act.get("leads") is not None else "")]
    lines = _plan_lines(items, ctx)
    out += ["", "🎯 <b>Plan</b>", *(lines or [f"{month} uchun plan kiritilmagan (saytda Plan bo'limi)."])]
    for warning in data.get("warnings") or []:
        out += ["", "⚠️ " + html.escape(warning, quote=False)]
    out += ["", f'<a href="{PUBLIC}">Dashboardni ochish</a>']
    return "\n".join(out)


def send_report(store: Any, api_factory: Callable = bot.make_api, fetch: Callable[[], dict] = fetch_data,
                chats: list[int] | None = None, once: bool = False) -> dict[str, Any]:
    """Hisobotni yuboradi. ``once`` — shu kun uchun allaqachon yuborilgan bo'lsa qaytarmaydi (cron)."""
    cfg = store.get(CONFIG_KEY) or {}
    chats = chats if chats is not None else cfg.get("chats") or []
    if not cfg.get("token") or not chats:
        return {"sent": 0, "reason": "bot yoki qabul qiluvchi ulanmagan"}
    data = fetch()
    day = data["filters"]["from"]
    key = SENT_KEY.format(day=day)
    if once and not store.set_once(key, int(time.time())):
        return {"sent": 0, "day": day, "reason": "allaqachon yuborilgan"}
    sent, errors = 0, []
    try:
        text = build_text(data, store.get(plan.storage_key(CHANNEL, data["plan_context"]["month"])) or [])
        api_call = api_factory(cfg["token"])
        for chat in chats:
            try:
                res = api_call("sendMessage", {"chat_id": chat, "text": text, "parse_mode": "HTML",
                                               "disable_web_page_preview": True})
            except Exception as exc:  # noqa: BLE001 — bitta qabul qiluvchi qolganlarni to'xtatmasin
                res = {"ok": False, "description": type(exc).__name__}
            if res.get("ok"):
                sent += 1
            else:
                errors.append(res.get("description"))
    finally:
        if once and not sent:
            store.delete(key)  # keyingi urinish yuborishi mumkin
    return {"sent": sent, "day": day, "errors": errors}


def connect(store: Any, token: str, api_factory: Callable = bot.make_api) -> dict[str, Any]:
    """Bot tokenini tekshirib saqlaydi, webhook'ni ulaydi va qabul qiluvchi uchun havola qaytaradi."""
    token = token.strip()
    api_call = api_factory(token)
    me = api_call("getMe", {})
    username = (me.get("result") or {}).get("username") if me.get("ok") else None
    if not username:
        raise ReportError("Token noto'g'ri. @BotFather bergan tokenni to'liq nusxalang.")
    current = ((api_call("getWebhookInfo", {}) or {}).get("result") or {}).get("url")
    if current and current != WEBHOOK_URL:
        raise ReportError("Bu bot boshqa xizmatga ulangan. Uni buzmaslik uchun @BotFather'da yangi bot oching.")
    old = store.get(CONFIG_KEY) or {}
    same = old.get("username") == username
    cfg = {"token": token, "username": username, "code": old["code"] if same else secrets.token_urlsafe(12),
           "chats": old.get("chats") or [] if same else []}
    store.set(CONFIG_KEY, cfg)
    res = bot.setup_webhook(api_call, token, WEBHOOK_URL)["setWebhook"]
    if not res.get("ok"):
        raise ReportError(f"Botni ulab bo'lmadi: {res.get('description')}")
    return status(store)


def refresh_hook(store: Any, api_factory: Callable = bot.make_api) -> dict[str, Any]:
    """Webhook sozlamasini yangilaydi (yangi hodisa turlari) va bot kanalda adminmi, shuni tekshiradi."""
    token = (store.get(CONFIG_KEY) or {}).get("token")
    if not token:
        return {"bot": None}
    api_call = api_factory(token)
    res = bot.setup_webhook(api_call, token, WEBHOOK_URL)
    member = api_call("getChatMember", {"chat_id": "@" + CHANNEL, "user_id": int(token.split(":")[0])})
    return {"bot": res.get("bot"), "ok": bool(res["setWebhook"].get("ok")),
            "updates": (res.get("webhook") or {}).get("allowed_updates"),
            "url": (res.get("webhook") or {}).get("url"), "pending": (res.get("webhook") or {}).get("pending_update_count"),
            "last_error": (res.get("webhook") or {}).get("last_error_message"),
            "admin": (member.get("result") or {}).get("status") == "administrator"}


def status(store: Any) -> dict[str, Any]:
    cfg = store.get(CONFIG_KEY) or {}
    if not cfg.get("token"):
        return {"bot": None, "chats": 0}
    return {"bot": cfg["username"], "chats": len(cfg.get("chats") or []),
            "link": f"https://t.me/{cfg['username']}?start={cfg['code']}"}


def handle_message(message: dict, store: Any, api_factory: Callable = bot.make_api,
                   fetch: Callable[[], dict] = fetch_data) -> dict[str, Any]:
    """Botga kelgan xabar: maxfiy havola orqali /start — qabul qiluvchini qo'shadi va birinchi hisobotni yuboradi."""
    cfg = store.get(CONFIG_KEY) or {}
    chat = message.get("chat") or {}
    parts = str(message.get("text") or "").split()
    if chat.get("type") != "private" or len(parts) != 2 or parts[0] != "/start" or not cfg.get("code"):
        return {"action": "ignored"}
    if not hmac.compare_digest(parts[1].encode(), cfg["code"].encode()):
        return {"action": "ignored"}
    if chat["id"] in (cfg.get("chats") or []):
        return {"action": "already_connected"}
    cfg["chats"] = (cfg.get("chats") or []) + [chat["id"]]
    store.set(CONFIG_KEY, cfg)
    api_factory(cfg["token"])("sendMessage", {
        "chat_id": chat["id"], "text": "Ulandi ✓ Hisobot har kuni ertalab soat 9 bilan 10 orasida keladi. "
                                       "Hozir kechagi kun hisobotini tayyorlayapman."})
    result = send_report(store, api_factory, fetch, chats=[chat["id"]])
    return {"action": "connected", "sent": result["sent"], "errors": result.get("errors")}
