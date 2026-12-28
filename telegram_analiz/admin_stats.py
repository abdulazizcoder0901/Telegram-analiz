"""Kanal admin statistikasi: obunachilar soni, qo'shilganlar va chiqib ketganlar.

Bu ma'lumot faqat kanal adminlariga ochiq, shuning uchun Telegram akkauntingiz bilan
kirish kerak (Telethon, MTProto API). Ishlatish:

    pip install telethon
    python -m telegram_analiz.admin_stats @kanal --month 2026-10 --html obunachilar.html

API kalitlarini https://my.telegram.org → "API development tools" dan oling va
TG_API_ID / TG_API_HASH muhit o'zgaruvchilariga yozing (yoki --api-id / --api-hash).
Birinchi ishga tushirishda telefon raqam va Telegram yuborgan kod so'raladi; sessiya
``telegram_analiz.session`` fayliga saqlanadi — bu faylni hech kimga bermang.
"""

from __future__ import annotations

import argparse
import asyncio
import calendar
import html
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import charts
from .loader import ExportError
from .report import _n, _page, _table

GRAPHS = ("growth_graph", "followers_graph", "mute_graph", "new_followers_by_source_graph",
          "views_by_source_graph")


# ---------------------------------------------------------------- yig'ish (Telethon)

def member_hash(user_id: int, key: str | None) -> str:
    """Obunachi ID'sini bazada ochiq saqlamaslik uchun: HMAC-SHA256 (kalit — TG_API_HASH), 16 belgi."""
    import hashlib
    import hmac as _hmac

    secret = (key or "telegram-analiz").encode()
    return _hmac.new(secret, str(user_id).encode(), hashlib.sha256).hexdigest()[:16]


def display_name(user: Any) -> str | None:
    """Eshik sahnasi uchun: @username, bo'lmasa ism-familiya."""
    if user is None or getattr(user, "deleted", False):
        return None
    username = getattr(user, "username", None)
    if not username:  # bir nechta username'li akkauntlar
        username = next((u.username for u in getattr(user, "usernames", None) or [] if getattr(u, "active", False)), None)
    if username:
        return "@" + username
    full = " ".join(x for x in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if x)
    return " ".join(full.split())[:40] or None


def join_source(action: Any) -> str:
    """Qo'shilish qayerdan bo'lgani: taklif havolasi nomi (yoki havolaning o'zi), ochiq havola, admin."""
    invite = getattr(action, "invite", None)
    if invite is not None:
        title = (getattr(invite, "title", None) or "").strip()
        link = (getattr(invite, "link", None) or "").strip()
        name = title or (link.replace("https://", "") if link else "taklif havolasi")
        if type(action).__name__.endswith("JoinByRequest"):
            name += " (so'rov orqali)"
        return f"Taklif havolasi: {name}"[:80]
    if type(action).__name__.endswith("ParticipantInvite"):
        return "Admin qo'shgan"
    return "Ochiq havola / qidiruv (@username)"


async def _member_events(client, entity, hash_key: str | None) -> list[dict[str, str]]:
    """Admin log'dagi qo'shilish/chiqish hodisalari (Telegram oxirgi 48 soatni saqlaydi)."""
    from telethon import types

    join_types = tuple(getattr(types, n) for n in (
        "ChannelAdminLogEventActionParticipantJoin", "ChannelAdminLogEventActionParticipantJoinByInvite",
        "ChannelAdminLogEventActionParticipantJoinByRequest", "ChannelAdminLogEventActionParticipantInvite",
    ) if hasattr(types, n))
    events = []
    async for ev in client.iter_admin_log(entity, join=True, leave=True, invite=True):
        action = ev.original.action
        source = None
        if isinstance(action, types.ChannelAdminLogEventActionParticipantLeave):
            kind = "leave"
        elif isinstance(action, join_types):
            kind = "join"
            source = join_source(action)
        else:
            continue
        when = ev.date if ev.date.tzinfo else ev.date.replace(tzinfo=timezone.utc)
        item = {"u": member_hash(ev.user_id, hash_key), "t": kind,
                "at": when.astimezone(timezone.utc).isoformat(timespec="seconds")}
        if source:
            item["s"] = source
        if not type(action).__name__.endswith("ParticipantInvite"):  # u yerda ev.user — qo'shgan admin
            name = display_name(getattr(ev, "user", None))
            if name:
                item["n"] = name  # umumiy keshga yozilmaydi: door.pop_names ajratib oladi
        events.append(item)
    return events


INVITE_RE = re.compile(r"(?:^\+|(?:t\.me|telegram\.me)/(?:\+|joinchat/))([A-Za-z0-9_-]{8,})")
POSTS_DAYS = 120  # yopiq kanal: shuncha kunlik postlar Telegram API'dan olinadi
POSTS_LIMIT = 1500


def invite_hash(ref: str) -> str | None:
    """'https://t.me/+AbC...' yoki '+AbC...' → 'AbC...'; username bo'lsa None."""
    m = INVITE_RE.search((ref or "").strip())
    return m.group(1) if m else None


async def resolve_channel(client, ref: str):
    """Kanalni topadi: yopiq kanal — taklif havolasi orqali (akkaunt a'zo bo'lishi kerak), ochiq — @username."""
    from telethon import functions, utils

    h = invite_hash(ref)
    if not h:
        return await client.get_input_entity(ref)
    res = await client(functions.messages.CheckChatInviteRequest(hash=h))
    chat = getattr(res, "chat", None)
    if chat is None:
        raise ExportError("Akkaunt bu kanalga a'zo emas: avval taklif havolasi orqali kanalga qo'shiling.")
    return utils.get_input_peer(chat)


def _media_kind(msg: Any) -> str | None:
    media = type(getattr(msg, "media", None)).__name__
    if media == "MessageMediaWebPage":  # havola ko'rinishi: Telethon uning rasmini post rasmi deb beradi
        return None
    for attr, kind in (("poll", "poll"), ("video_note", "video_message"), ("voice", "voice_message"),
                       ("sticker", "sticker"), ("gif", "animation"), ("video", "video_file"),
                       ("audio", "audio_file"), ("photo", "photo"), ("document", "file")):
        if getattr(msg, attr, None):
            return kind
    return "other" if media.startswith("MessageMedia") and media != "MessageMediaEmpty" else None


def _reactions(msg: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for rc in getattr(getattr(msg, "reactions", None), "results", None) or []:
        r = getattr(rc, "reaction", None)
        name = type(r).__name__
        key = getattr(r, "emoticon", None) or ("⭐" if "Paid" in name else "✨ maxsus")
        out[key] = out.get(key, 0) + int(getattr(rc, "count", 0) or 0)
    return out


def post_from_message(msg: Any, channel_id: int | None) -> dict[str, Any]:
    """Telethon xabari → JSON (umumiy keshda saqlash uchun)."""
    when = msg.date if msg.date.tzinfo else msg.date.replace(tzinfo=timezone.utc)
    fwd = getattr(msg, "fwd_from", None)
    return {
        "id": msg.id,
        "at": when.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "text": (getattr(msg, "message", None) or "")[:600],
        "views": getattr(msg, "views", None),
        "reactions": _reactions(msg),
        "media": _media_kind(msg),
        "forwarded": (getattr(fwd, "from_name", None) or "?") if fwd else None,
        "edited": bool(getattr(msg, "edit_date", None)) and not getattr(msg, "edit_hide", False),
        "group": getattr(msg, "grouped_id", None),
        "link": f"https://t.me/c/{channel_id}/{msg.id}" if channel_id else None,
        # Izohlar soni — lidlar "+" izoh orqali keladi.
        "comments": getattr(getattr(msg, "replies", None), "replies", None),
    }


def merge_albums(posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Albom (bir grouped_id dagi bir nechta rasm/video) — bitta post, ochiq sahifadagi kabi."""
    out: list[dict[str, Any]] = []
    groups: dict[Any, dict[str, Any]] = {}
    for p in sorted(posts, key=lambda p: p["id"]):
        g = p.get("group")
        if not g:
            out.append(p)
            continue
        if g not in groups:
            groups[g] = dict(p, media="album", reactions=dict(p["reactions"]))
            out.append(groups[g])
            continue
        a = groups[g]
        a["text"] = a["text"] or p["text"]
        a["views"] = max(a["views"] or 0, p["views"] or 0) or a["views"]
        for k, v in p["reactions"].items():
            a["reactions"][k] = a["reactions"].get(k, 0) + v
        if p.get("comments") is not None:
            a["comments"] = (a.get("comments") or 0) + p["comments"]
    for p in out:
        p.pop("group", None)
    return out


async def _channel_posts(client, entity, channel_id: int | None) -> list[dict[str, Any]]:
    from telethon import types

    since = datetime.now(timezone.utc) - timedelta(days=POSTS_DAYS)
    posts = []
    async for msg in client.iter_messages(entity, limit=POSTS_LIMIT):
        when = msg.date if msg.date.tzinfo else msg.date.replace(tzinfo=timezone.utc)
        if when < since:
            break
        if isinstance(msg, types.MessageService) or getattr(msg, "action", None):
            continue
        posts.append(post_from_message(msg, channel_id))
    return merge_albums(posts)


async def _post_media(client, entity, ids: list[int]) -> dict[str, dict[str, Any]]:
    """Ochiq sahifada turi ko'rinmagan postlar: ID → {"media", "text"}. O'chirilgan post ham yoziladi (qayta so'ralmasin)."""
    out: dict[str, dict[str, Any]] = {}
    for i, msg in zip(ids, await client.get_messages(entity, ids=ids)):
        if msg is None:
            out[str(i)] = {"media": "other", "text": ""}
            continue
        post = post_from_message(msg, None)
        out[str(i)] = {"media": "album" if post["group"] else post["media"], "text": post["text"]}
    return out


async def _similar_channels(client, entity) -> list[dict[str, Any]]:
    """Telegram'ning "o'xshash kanallar" tavsiyasi (kanal sahifasida ko'rinadigan ro'yxat)."""
    from telethon import functions

    res = await client(functions.channels.GetChannelRecommendationsRequest(channel=entity))
    out = []
    for ch in getattr(res, "chats", None) or []:
        out.append({"title": getattr(ch, "title", None), "username": getattr(ch, "username", None),
                    "subscribers": getattr(ch, "participants_count", None)})
    return out


async def _channel_info(client, entity) -> dict[str, Any]:
    from telethon import functions

    full = await client(functions.channels.GetFullChannelRequest(channel=entity))
    chat = (full.chats or [None])[0]
    return {
        "id": getattr(chat, "id", None),
        "title": getattr(chat, "title", None),
        "username": getattr(chat, "username", None),
        "description": getattr(full.full_chat, "about", None),
        "subscribers": getattr(full.full_chat, "participants_count", None),
    }


async def _fetch_async(client, channel: str, hash_key: str | None = None,
                       with_posts: bool = False, media_ids: list[int] | None = None) -> dict[str, Any]:
    from telethon import errors, functions, types

    entity = await resolve_channel(client, channel)
    request = functions.stats.GetBroadcastStatsRequest(channel=entity)
    sender = None
    try:
        try:
            stats = await client(request)
        except errors.StatsMigrateError as exc:
            # Statistika boshqa Telegram serverida (DC) saqlanadi.
            sender = await client._borrow_exported_sender(exc.dc)
            stats = await sender.send(request)

        async def call(req):
            return await (sender.send(req) if sender else client(req))

        graphs: dict[str, Any] = {}
        graph_errors: dict[str, str] = {}
        for name in GRAPHS:
            graph = getattr(stats, name, None)
            if isinstance(graph, types.StatsGraphAsync):
                graph = await call(functions.stats.LoadAsyncGraphRequest(token=graph.token))
            if isinstance(graph, types.StatsGraph):
                graphs[name] = json.loads(graph.json.data)
            elif isinstance(graph, types.StatsGraphError):
                graph_errors[name] = graph.error
    finally:
        if sender is not None:
            await client._return_exported_sender(sender)

    member_events: list = []
    member_error = None
    try:
        member_events = await _member_events(client, entity, hash_key)
    except Exception as exc:  # noqa: BLE001 — jurnal bo'lmasa ham statistika ishlayversin
        member_error = f"{type(exc).__name__}: {exc}"

    extra: dict[str, Any] = {}
    if media_ids:
        try:
            extra["post_media"] = await _post_media(client, entity, media_ids)
        except Exception as exc:  # noqa: BLE001 — tur aniqlanmasa ham statistika ishlayversin
            extra["post_media_error"] = f"{type(exc).__name__}: {exc}"
    if with_posts:
        # Yopiq kanal: postlar va kanal ma'lumoti ham shu ulanishda (ochiq veb-sahifa yo'q).
        try:
            info = await _channel_info(client, entity)
            extra["channel_info"] = info
            extra["posts"] = await _channel_posts(client, entity, info.get("id"))
        except Exception as exc:  # noqa: BLE001
            extra["posts_error"] = f"{type(exc).__name__}: {exc}"
        try:
            extra["similar"] = await _similar_channels(client, entity)
        except Exception as exc:  # noqa: BLE001 — tavsiya bo'lmasa ham qolgani ishlayversin
            extra["similar_error"] = f"{type(exc).__name__}: {exc}"

    def abs_value(v):
        return {"current": v.current, "previous": v.previous} if v is not None else None

    def percent(v):
        return {"part": v.part, "total": v.total} if v is not None else None

    return {
        "channel": channel,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "period": {"min": stats.period.min_date.isoformat(), "max": stats.period.max_date.isoformat()},
        "followers": abs_value(stats.followers),
        "views_per_post": abs_value(stats.views_per_post),
        "shares_per_post": abs_value(getattr(stats, "shares_per_post", None)),
        "reactions_per_post": abs_value(getattr(stats, "reactions_per_post", None)),
        "enabled_notifications": percent(stats.enabled_notifications),
        "graphs": graphs,
        "graph_errors": graph_errors,
        "member_events": member_events,
        "member_events_error": member_error,
        **extra,
    }


def fetch_stats(channel: str, api_id: int, api_hash: str, session: str = "telegram_analiz",
                timeout: float | None = None, with_posts: bool = False,
                media_ids: list[int] | None = None) -> dict[str, Any]:
    """``session`` — sessiya fayli nomi yoki ``make_session`` bergan matnli kalit (StringSession)."""
    try:
        from telethon import TelegramClient, errors
        from telethon.sessions import StringSession
    except ImportError as exc:
        raise ExportError("Telethon o'rnatilmagan. Avval: pip install telethon") from exc

    is_string = len(session) > 80 and "/" not in session and not session.endswith(".session")
    session_obj = StringSession(session) if is_string else session

    async def main():
        client = TelegramClient(session_obj, api_id, api_hash)
        if is_string:
            # Serverda (Vercel) login so'rab bo'lmaydi: sessiya yaroqsiz bo'lsa — aniq xato.
            await client.connect()
            if not await client.is_user_authorized():
                await client.disconnect()
                raise ExportError("Telegram sessiyasi yaroqsiz yoki bekor qilingan. "
                                  "Uni QR kod orqali qayta ulang.")
        else:
            await client.start()  # birinchi marta telefon raqam va kod so'raydi
        async with client:
            try:
                return await _fetch_async(client, channel, api_hash, with_posts=with_posts, media_ids=media_ids)
            except errors.ChatAdminRequiredError as exc:
                raise ExportError(
                    "Statistika yopiq: akkauntingiz bu kanalda admin emas yoki kanalda statistika "
                    "hali ochilmagan (obunachilar kam)."
                ) from exc
            except errors.BroadcastRequiredError as exc:
                raise ExportError("Bu kanal emas (guruh). Hozircha faqat kanallar qo'llab-quvvatlanadi.") from exc

    async def bounded():
        return await (asyncio.wait_for(main(), timeout) if timeout else main())

    try:
        return asyncio.run(bounded())
    except asyncio.TimeoutError as exc:
        raise ExportError("Telegram statistikasi vaqtida javob bermadi.") from exc


# ---------------------------------------------------------------- hisoblash

def _columns(graph: dict[str, Any]) -> tuple[list[date], dict[str, list[float]], dict[str, str]]:
    cols = {c[0]: c[1:] for c in graph.get("columns", []) if c}
    xs = cols.pop("x", [])
    days = [datetime.fromtimestamp(int(x) / 1000, tz=timezone.utc).date() for x in xs]
    names = {k: str(v) for k, v in (graph.get("names") or {}).items()}
    return days, cols, names


def _pick(cols: dict[str, list], names: dict[str, str], words: tuple[str, ...], fallback_index: int) -> list | None:
    for key, name in names.items():
        if any(w in name.lower() for w in words) and key in cols:
            return cols[key]
    keys = sorted(cols)
    return cols[keys[fallback_index]] if len(keys) > fallback_index else None


def daily_series(raw: dict[str, Any]) -> dict[date, dict[str, float | None]]:
    """{kun: {"total": jami obunachi, "joined": qo'shildi, "left": chiqib ketdi}}"""
    series: dict[date, dict[str, float | None]] = {}
    graphs = raw.get("graphs", {})

    growth = graphs.get("growth_graph")
    if growth:
        days, cols, names = _columns(growth)
        totals = _pick(cols, names, ("total", "follower", "subscriber", "member"), 0) or []
        for d, v in zip(days, totals):
            series.setdefault(d, {"total": None, "joined": None, "left": None})["total"] = v

    followers = graphs.get("followers_graph")
    if followers:
        days, cols, names = _columns(followers)
        joined = _pick(cols, names, ("join", "new", "qo'shil"), 0) or []
        left = _pick(cols, names, ("left", "leave", "unsub", "chiq"), 1) or []
        for d, v in zip(days, joined):
            series.setdefault(d, {"total": None, "joined": None, "left": None})["joined"] = v
        for d, v in zip(days, left):
            series.setdefault(d, {"total": None, "joined": None, "left": None})["left"] = v

    return dict(sorted(series.items()))


SOURCE_LABELS = {
    "url": "Havola (t.me)",
    "similar channels": "O'xshash kanallar tavsiyasi",
    "search": "Qidiruv",
    "pm": "Shaxsiy xabar",
    "channels": "Boshqa kanallar",
    "groups": "Guruhlar",
    "ads": "Telegram reklamasi",
    "other": "Boshqa",
}


def source_label(name: str) -> str:
    return SOURCE_LABELS.get(str(name).strip().lower(), str(name))


def source_by_day(raw: dict[str, Any], graph_name: str, start: date | None, end: date | None) -> dict[str, dict[str, float]]:
    """Manba grafigi kunlar bo'yicha: {"2026-11-15": {"Qidiruv": 3, ...}} (nomlar o'zbekcha)."""
    graph = (raw.get("graphs") or {}).get(graph_name)
    if not graph:
        return {}
    days, cols, names = _columns(graph)
    out: dict[str, dict[str, float]] = {}
    for key, values in cols.items():
        label = source_label(names.get(key, key))
        for d, v in zip(days, values):
            if v and (not start or d >= start) and (not end or d <= end):
                row = out.setdefault(d.isoformat(), {})
                row[label] = row.get(label, 0) + v
    return dict(sorted(out.items()))


def source_totals(raw: dict[str, Any], graph_name: str, start: date | None, end: date | None) -> list[tuple[str, float]]:
    """Manba grafigidagi (masalan new_followers_by_source_graph) har bir manba yig'indisi."""
    graph = (raw.get("graphs") or {}).get(graph_name)
    if not graph:
        return []
    days, cols, names = _columns(graph)
    totals = []
    for key, values in cols.items():
        total = sum(v or 0 for d, v in zip(days, values) if (not start or d >= start) and (not end or d <= end))
        if total:
            totals.append((source_label(names.get(key, key)), total))
    return sorted(totals, key=lambda kv: -kv[1])


def series_to_json(series: dict[date, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {d.isoformat(): v for d, v in series.items()}


def series_from_json(data: dict[str, dict[str, Any]]) -> dict[date, dict[str, Any]]:
    out = {}
    for k, v in (data or {}).items():
        try:
            out[date.fromisoformat(k)] = {"total": v.get("total"), "joined": v.get("joined"), "left": v.get("left")}
        except (ValueError, AttributeError):
            continue
    return dict(sorted(out.items()))


def parse_month(value: str | None, today: date | None = None) -> tuple[date, date]:
    """'2026-10' → (2026-10-01, 2026-10-31). Bo'sh bo'lsa — o'tgan oy."""
    today = today or date.today()
    if not value:
        last = today.replace(day=1) - timedelta(days=1)
        year, month = last.year, last.month
    else:
        try:
            year, month = (int(x) for x in value.split("-")[:2])
            date(year, month, 1)
        except (ValueError, TypeError) as exc:
            raise ExportError(f"Oy formati noto'g'ri: {value!r} (masalan 2026-10)") from exc
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def month_summary(series: dict[date, dict[str, Any]], start: date, end: date) -> dict[str, Any]:
    if not series:
        raise ExportError("Statistikada kunlik ma'lumot yo'q.")
    days = [d for d in series if start <= d <= end]
    first_avail, last_avail = min(series), max(series)
    if not days:
        raise ExportError(
            f"{start:%Y-%m} uchun ma'lumot yo'q. Telegram statistikasi {first_avail} — {last_avail} "
            "oralig'ini qaytardi."
        )

    rows = []
    for d in days:
        v = series[d]
        j, lft = v.get("joined"), v.get("left")
        rows.append({
            "date": d.isoformat(),
            "total": v.get("total"),
            "joined": j,
            "left": lft,
            "net": (j - lft) if j is not None and lft is not None else None,
        })

    joined = sum(r["joined"] or 0 for r in rows)
    left = sum(r["left"] or 0 for r in rows)

    # Oy boshidagi son = oldingi oyning oxirgi kunidagi jami. Bo'lmasa, birinchi kundan hisoblaymiz.
    before = [d for d in series if d < start and series[d].get("total") is not None]
    start_estimated = False
    if before and (start - max(before)).days <= 1:
        start_total = series[max(before)]["total"]
    else:
        first = rows[0]
        start_total = None
        if first["total"] is not None:
            start_total = first["total"] - (first["net"] or 0)
            start_estimated = True
    end_rows = [r for r in rows if r["total"] is not None]
    end_total = end_rows[-1]["total"] if end_rows else None

    complete = days[0] == start and days[-1] == end
    expected_end = (start_total + joined - left) if start_total is not None else None
    peak_join = max(rows, key=lambda r: r["joined"] or 0)
    peak_left = max(rows, key=lambda r: r["left"] or 0)

    return {
        "month": f"{start:%Y-%m}",
        "from": days[0].isoformat(),
        "to": days[-1].isoformat(),
        "complete": complete,
        "start_total": start_total,
        "start_estimated": start_estimated,
        "end_total": end_total,
        "joined": joined,
        "left": left,
        "net": joined - left,
        "total_change": (end_total - start_total) if end_total is not None and start_total is not None else None,
        "mismatch": (end_total - expected_end) if end_total is not None and expected_end is not None else None,
        "churn_pct": round(100 * left / start_total, 2) if start_total else None,
        "growth_pct": round(100 * (end_total - start_total) / start_total, 2)
        if start_total and end_total is not None else None,
        "peak_join_day": {"date": peak_join["date"], "joined": peak_join["joined"]},
        "peak_left_day": {"date": peak_left["date"], "left": peak_left["left"]},
        "available": {"from": first_avail.isoformat(), "to": last_avail.isoformat()},
        "days": rows,
    }


def apply_start(summary: dict[str, Any], start_total: float | None, recorded_on: str | None = None,
                manual: bool = False) -> dict[str, Any]:
    """Oy boshidagi sonni qotirilgan qiymat bilan almashtirib, unga bog'liq ko'rsatkichlarni qayta hisoblaydi."""
    if start_total is None:
        return summary
    s = dict(summary)
    end_total, joined, left = s.get("end_total"), s.get("joined") or 0, s.get("left") or 0
    s["start_total"] = start_total
    s["start_estimated"] = False
    s["start_frozen_on"] = recorded_on
    s["start_manual"] = manual
    s["total_change"] = (end_total - start_total) if end_total is not None else None
    s["mismatch"] = (end_total - (start_total + joined - left)) if end_total is not None else None
    s["churn_pct"] = round(100 * left / start_total, 2) if start_total else None
    s["growth_pct"] = round(100 * (end_total - start_total) / start_total, 2) if start_total and end_total is not None else None
    return s


# ---------------------------------------------------------------- hisobot

MONTHS_UZ = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust",
             "sentabr", "oktabr", "noyabr", "dekabr"]


def _signed(v: float | None) -> str:
    if v is None:
        return "—"
    return ("+" if v > 0 else "−" if v < 0 else "") + _n(abs(int(v)))


def follower_charts(rows: list[dict[str, Any]]) -> list[str]:
    """Jami obunachilar va kunlik qo'shilgan/chiqqanlar grafiklari."""
    days = [date.fromisoformat(r["date"]) for r in rows]
    labels, titles = [charts.day_label(d) for d in days], [charts.day_title(d) for d in days]
    net = [_signed(r["net"]) if r["net"] is not None else "" for r in rows]
    out = [
        charts.chart_card("total", "Jami obunachilar", labels, [charts.series("obunachi", [r["total"] for r in rows])],
                          mode="line", titles=titles, extra=[{"n": "shu kuni", "v": net}], from_min=True),
        charts.chart_card("flow", "Har kuni qo'shilgan va chiqib ketgan", labels,
                          [charts.series("Qo'shildi", [r["joined"] for r in rows], "up", "+"),
                           charts.series("Chiqib ketdi", [r["left"] for r in rows], "down", "−", neg=True)],
                          titles=titles, extra=[{"n": "sof", "v": net}]),
    ]
    return [c for c in out if c]


def to_html(raw: dict[str, Any], s: dict[str, Any]) -> str:
    esc = html.escape
    y, m = (int(x) for x in s["month"].split("-"))
    month_name = f"{y}-yil {MONTHS_UZ[m]}"
    title = f"{raw.get('channel', 'Kanal')} obunachilari"
    body = [f"<h1>{esc(raw.get('channel', ''))}: {month_name}</h1>",
            f"<div class='muted'>Obunachilar dinamikasi · Telegram admin statistikasi · "
            f"{s['from']} — {s['to']}</div>"]
    kpis = [
        ("Oy boshida", _n(int(s["start_total"])) if s["start_total"] is not None else "—", ""),
        ("Oy oxirida", _n(int(s["end_total"])) if s["end_total"] is not None else "—", ""),
        ("Qo'shildi", "+" + _n(int(s["joined"])), "up"),
        ("Chiqib ketdi", "−" + _n(int(s["left"])), "down"),
        ("Sof o'zgarish", _signed(s["total_change"] if s["total_change"] is not None else s["net"]),
         "up" if (s["total_change"] or s["net"]) > 0 else "down"),
        ("Chiqib ketish", f"{s['churn_pct']}%" if s["churn_pct"] is not None else "—", ""),
    ]
    body.append("<div class='grid'>" + "".join(
        f"<div class='kpi'><div class='k'>{esc(k)}</div><div class='v {c}'>{esc(v)}</div></div>" for k, v, c in kpis
    ) + "</div>")

    notes = []
    if not s["complete"]:
        notes.append(f"Statistika oyning faqat {s['from']} — {s['to']} kunlarini qamraydi.")
    if s["start_estimated"]:
        notes.append("Oy boshidagi son birinchi kun ma'lumotidan hisoblangan.")
    if s["mismatch"]:
        notes.append(f"Telegram'ning jami soni bilan qo'shilgan−chiqqan yig'indisi orasida {_signed(s['mismatch'])} "
                     "farq bor (o'chirilgan akkauntlar va Telegram yaxlitlashi sabab bo'lishi mumkin).")
    body.append(
        "<div class='card'><h2>Xulosa</h2><ul class='tips-list'>"
        f"<li>Oy boshida <b>{_n(int(s['start_total'])) if s['start_total'] is not None else '—'}</b> obunachi bo'lgan, "
        f"oy oxirida <b>{_n(int(s['end_total'])) if s['end_total'] is not None else '—'}</b>.</li>"
        f"<li>{_n(int(s['joined']))} kishi qo'shildi, {_n(int(s['left']))} kishi chiqib ketdi.</li>"
        f"<li>Eng ko'p qo'shilgan kun: {s['peak_join_day']['date']} (+{_n(int(s['peak_join_day']['joined'] or 0))}). "
        f"Eng ko'p chiqib ketgan kun: {s['peak_left_day']['date']} (−{_n(int(s['peak_left_day']['left'] or 0))}).</li>"
        + "".join(f"<li class='muted'>{esc(n)}</li>" for n in notes) + "</ul></div>"
    )
    body += follower_charts(s["days"])
    body.append("<div class='card'><h2>Kunlar bo'yicha</h2>" + _table(
        ["Sana", "Jami", "Qo'shildi", "Chiqdi", "Sof"],
        [[r["date"], int(r["total"]) if r["total"] is not None else "—",
          int(r["joined"]) if r["joined"] is not None else "—",
          int(r["left"]) if r["left"] is not None else "—",
          _signed(r["net"])] for r in s["days"]]) + "</div>")
    if raw.get("enabled_notifications"):
        en = raw["enabled_notifications"]
        if en.get("total"):
            body.append(f"<p class='muted'>Bildirishnomasi yoqilgan obunachilar: "
                        f"{100 * en['part'] / en['total']:.1f}%.</p>")
    return _page(title, body)


def to_text(raw: dict[str, Any], s: dict[str, Any]) -> str:
    def num(v):
        return _n(int(v)) if v is not None else "—"

    lines = [
        f"{raw.get('channel', '')} — {s['month']} ({s['from']} — {s['to']})",
        f"  Oy boshida:     {num(s['start_total'])}{' (hisoblangan)' if s['start_estimated'] else ''}",
        f"  Oy oxirida:     {num(s['end_total'])}",
        f"  Qo'shildi:      +{num(s['joined'])}",
        f"  Chiqib ketdi:   −{num(s['left'])}",
        f"  Sof o'zgarish:  {_signed(s['total_change'] if s['total_change'] is not None else s['net'])}",
        f"  Chiqib ketish:  {s['churn_pct']}% (oy boshidagi obunachilardan)",
        f"  Eng ko'p qo'shilgan kun: {s['peak_join_day']['date']} (+{num(s['peak_join_day']['joined'])})",
        f"  Eng ko'p chiqqan kun:    {s['peak_left_day']['date']} (−{num(s['peak_left_day']['left'])})",
    ]
    if not s["complete"]:
        lines.append(f"  Diqqat: statistika oyning faqat {s['from']} — {s['to']} kunlarini qamraydi.")
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m telegram_analiz.admin_stats",
        description="Kanal obunachilari: oy boshida/oxirida nechta, qancha qo'shildi va chiqib ketdi (admin uchun).",
    )
    p.add_argument("channel", nargs="?", help="@kanal (siz admin bo'lgan)")
    p.add_argument("--month", help="oy, masalan 2026-10 (standart: o'tgan oy)")
    p.add_argument("--api-id", type=int, default=int(os.environ.get("TG_API_ID", "0") or 0))
    p.add_argument("--api-hash", default=os.environ.get("TG_API_HASH", ""))
    p.add_argument("--session", default="telegram_analiz", help="sessiya fayli nomi")
    p.add_argument("--save-json", metavar="FAYL", help="Telegram'dan olingan xom statistikani saqlash")
    p.add_argument("--from-json", metavar="FAYL", help="avval saqlangan statistikadan (login qilmasdan)")
    p.add_argument("--html", metavar="FAYL", help="HTML hisobot")
    p.add_argument("--json", metavar="FAYL", help="oy xulosasini JSON qilib saqlash")
    args = p.parse_args(argv)

    try:
        if args.from_json:
            raw = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
        else:
            if not args.channel:
                p.error("kanal nomini kiriting yoki --from-json bering")
            if not args.api_id or not args.api_hash:
                p.error("API kalitlari kerak: --api-id va --api-hash (yoki TG_API_ID / TG_API_HASH). "
                        "Ularni https://my.telegram.org dan oling.")
            from .scraper import normalize_channel

            raw = fetch_stats("@" + normalize_channel(args.channel), args.api_id, args.api_hash, args.session)
            if args.save_json:
                Path(args.save_json).write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"Xom statistika: {args.save_json}", file=sys.stderr)
        start, end = parse_month(args.month)
        summary = month_summary(daily_series(raw), start, end)
    except ExportError as exc:
        print(f"Xato: {exc}", file=sys.stderr)
        return 1

    print(to_text(raw, summary))
    if args.html:
        Path(args.html).write_text(to_html(raw, summary), encoding="utf-8")
        print(f"HTML hisobot: {args.html}", file=sys.stderr)
    if args.json:
        Path(args.json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
