"""Vercel serverless funksiyasi: @junior_ITacademy dashboardi.

    /api/analyze                      → oxirgi 30 kun
    /api/analyze?preset=this_month    → shu oy (today, yesterday, 7, 14, 30, this_month, last_month, all)
    /api/analyze?month=2026-10        → tanlangan oy
    /api/analyze?from=..&to=..        → aniq sanalar
    &type=photo                       → post turi
    &refresh=1                        → hozir qaytadan yig'ish ("Yangilash"), keyin ?v=<vaqt> ga yo'naltiradi
    &v=<unix vaqt>                    → kamida shu vaqtda olingan ma'lumotni ko'rsatish
    &format=json                      → JSON
    &channel=@boshqa_kanal            → boshqa ochiq kanal
"""

from __future__ import annotations

import html
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlencode, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from telegram_analiz import admin_stats, audience, churn, door, history, impact, leads, plan, post_media  # noqa: E402
from telegram_analiz.analyzer import analyze  # noqa: E402
from telegram_analiz.filters import (  # noqa: E402
    MONTHS_FULL,
    month_bounds,
    coverage_warning,
    filter_range,
    format_range,
    parse_filters,
    type_options,
)
from telegram_analiz.loader import ExportError  # noqa: E402
from telegram_analiz.report import (  # noqa: E402
    CSS,
    render_churn_card,
    render_followers_block,
    render_tg_overview,
    render_leads_block,
    render_plan_panel,
    render_toolbar,
    to_html,
    to_json,
)
from telegram_analiz.scraper import _build_chat, fetch_page, normalize_channel, parse_page, parse_tz  # noqa: E402

DEFAULT_CHANNEL = history.CHANNEL  # sayt ochilganda shu kanal ko'rsatiladi
DEFAULT_PRESET = "this_month"  # sayt "Shu oy" bilan ochiladi
TITLE = "Junior: Telegram"
MAX_POSTS = 2500
TIME_BUDGET = 40  # soniya; Vercel funksiyasi 60 soniyada to'xtatiladi
ADMIN_TIMEOUT = 25  # Telegram admin statistikasi (postlar bilan parallel)
SLOT = 300  # ma'lumot har 5 daqiqada (:00, :05, :10 …) yangilanadi
ACTION = "/api/analyze"

# (kanal, tz) → {"fetched": epoch, "posts": {id: Message}, "info": dict, "complete": bool}
_CACHE: dict[tuple[str, str], dict] = {}
_COLLECT_LOCK = threading.Lock()  # bitta nusxa bir vaqtda bir nechta so'rovni bajarishi mumkin
# kanal → {"fetched": epoch, "raw": dict|None, "series": {date: row}, "error": str|None}
_ADMIN: dict[str, dict] = {}


def admin_configured(env=None) -> bool:
    """API kalitlari bor va sessiya bo'lishi mumkin: QR orqali ulangan (bazada) yoki TG_SESSION."""
    env = os.environ if env is None else env
    return bool(env.get("TG_API_ID") and env.get("TG_API_HASH")
                and (env.get("TG_SESSION") or history.store_from_env(env)))


def telegram_session() -> str:
    """QR orqali ulangan sessiya (bazadagi ``tg:session``), bo'lmasa TG_SESSION.

    Baza xatosi yuqoriga uzatiladi: eski TG_SESSION bilan jimgina ulanib ketmasin.
    """
    base = history.store_from_env()
    saved = (history.JSONStore(base).get(history.SESSION_KEY) or {}) if base else {}
    session = saved.get("session") or os.environ.get("TG_SESSION")
    if not session:
        raise ExportError("Telegram sessiyasi yaroqsiz: sayt hali Telegram'ga ulanmagan.")
    return session


def private_channel_ref(channel: str) -> str | None:
    """Yopiq kanal: TG_CHANNEL (taklif havolasi) sozlangan bo'lsa — postlar ham Telegram API'dan olinadi."""
    ref = (os.environ.get("TG_CHANNEL") or "").strip()
    return ref if ref and channel == DEFAULT_CHANNEL else None


def fetch_admin(channel: str, media_ids: list[int] | None = None) -> dict:
    """Telegram admin statistikasi (TG_API_* kalitlari va ulangan sessiya bilan)."""
    private = private_channel_ref(channel)
    return admin_stats.fetch_stats(private or "@" + channel, int(os.environ["TG_API_ID"]),
                                   os.environ["TG_API_HASH"], telegram_session(),
                                   timeout=ADMIN_TIMEOUT, with_posts=bool(private), media_ids=media_ids)


def posts_entry(raw: dict, tz, fetched: float) -> dict:
    """Admin ma'lumotidagi postlar → collect() natijasi bilan bir xil ko'rinish."""
    from telegram_analiz.loader import Message

    info = raw.get("channel_info") or {}
    posts = {}
    for p in raw.get("posts") or []:
        when = datetime.fromisoformat(p["at"]).astimezone(tz).replace(tzinfo=None)
        posts[p["id"]] = Message(
            id=p["id"], date=when, sender=info.get("title") or DEFAULT_CHANNEL, sender_id=DEFAULT_CHANNEL,
            text=p.get("text") or "", kind="message", media_type=p.get("media"),
            forwarded_from=p.get("forwarded"), edited=bool(p.get("edited")), reactions=p.get("reactions") or {},
            views=p.get("views"), link=p.get("link"),
        )
    return {"fetched": fetched, "posts": posts, "complete": False,
            "info": {"title": info.get("title"), "description": info.get("description"),
                     "subscribers": info.get("subscribers")}}


def media_wanted(js, channel: str) -> list[int]:
    try:
        return post_media.wanted(js, channel) if js else []
    except Exception as exc:  # noqa: BLE001
        print(f"[media] navbatni o'qib bo'lmadi: {type(exc).__name__}", flush=True)
        return []


def remember_media(js, channel: str, raw: dict) -> None:
    found, error = raw.pop("post_media", None) or {}, raw.pop("post_media_error", None)
    try:
        post_media.save(js, channel, found)
    except Exception as exc:  # noqa: BLE001
        error = type(exc).__name__
    print(f"[media] {len(found)} ta post turi aniqlandi" + (f", xato: {error}" if error else ""), flush=True)


def apply_media(channel: str, posts: dict) -> None:
    store = history.store_from_env()
    if not store or not admin_configured():
        return
    try:
        post_media.apply(history.JSONStore(store), channel, posts)
    except Exception as exc:  # noqa: BLE001 — sahifa turi noma'lum postlar bilan ham ochiladi
        print(f"[media] o'qib bo'lmadi: {type(exc).__name__}", flush=True)


ADMIN_LOCK_SECONDS = 90  # shu vaqt ichida Telegram'ga faqat bitta nusxa ulanadi
ADMIN_REST_SECONDS = 45  # muvaffaqiyatli o'qishdan keyin keyingi ulanishgacha kamida shuncha kutiladi


def admin_data(channel: str, min_fetched: float) -> dict | None:
    """Admin statistikasi + saqlangan tarix. Sozlanmagan bo'lsa None.

    Bitta sessiya kaliti bir vaqtda bir nechta serverdan ishlatilsa, Telegram uni bekor qiladi.
    Shuning uchun natija bazada umumiy saqlanadi (``tg:<kanal>:admin_raw``) va Telegram'ga faqat
    qulfni (``tg:<kanal>:admin_lock``) olgan nusxa ulanadi; qolganlari umumiy nusxani ishlatadi.
    Baza ishlamay qulfni olib bo'lmasa, ulanilmaydi — keyingi so'rov qayta urinadi.
    """
    if not admin_configured():
        return None
    entry = _ADMIN.get(channel)
    if entry and entry["fetched"] >= min_fetched:
        return entry
    previous = entry or {}
    store = history.store_from_env()
    js = history.JSONStore(store) if store else None
    name = history.storage_name(channel)
    shared_key, lock_key = f"tg:{name}:admin_raw", f"tg:{name}:admin_lock"
    stored: dict = {}
    store_error = None
    shared: dict = {}
    if store:
        try:
            stored = store.load(channel)
        except Exception as exc:  # noqa: BLE001
            store_error = f"Tarixni o'qib bo'lmadi: {exc}"
        try:
            shared = js.get(shared_key) or {}
        except Exception as exc:  # noqa: BLE001
            print(f"[admin] umumiy keshni o'qib bo'lmadi: {exc}", flush=True)

    now = time.time()
    raw = shared.get("raw") or previous.get("raw")
    data_at = shared.get("fetched") or previous.get("data_at")
    fetch_error = shared.get("error")
    attempted = shared.get("attempt") or 0
    new_events = False

    if attempted < min_fetched:
        locked = True
        if store:
            try:
                locked = store._command("SET", lock_key, str(int(now)), "NX", "EX", str(ADMIN_LOCK_SECONDS)) == "OK"
            except Exception as exc:  # noqa: BLE001 — qulfsiz ulanish sessiyani bekor qildirishi mumkin
                locked = False
                store_error = f"Baza javob bermadi: {exc}"
        if locked:
            attempted = now
            try:
                ids = media_wanted(js, channel)
                raw = fetch_admin(channel, ids) if ids else fetch_admin(channel)
                if ids:
                    remember_media(js, channel, raw)
                scene = door.pop_names(raw)  # ismlar umumiy keshga tushmaydi
                if js and "member_events" in raw and not raw.get("member_events_error"):
                    try:
                        door.save(js, channel, scene)
                    except Exception as exc:  # noqa: BLE001
                        print(f"[door] yozib bo'lmadi: {type(exc).__name__}", flush=True)
                data_at, fetch_error, new_events = now, None, True
                if store:
                    try:  # ulanish yopildi: yangi obunachi kelsa, 90 soniya kutib o'tirilmaydi
                        store._command("SET", lock_key, str(int(now)), "EX", str(ADMIN_REST_SECONDS))
                    except Exception as exc:  # noqa: BLE001
                        print(f"[admin] qulf qisqartirilmadi: {type(exc).__name__}", flush=True)
                fresh = admin_stats.daily_series(raw)
                if store:
                    try:
                        store.save(channel, fresh)
                    except Exception as exc:  # noqa: BLE001
                        store_error = f"Tarixni saqlab bo'lmadi: {exc}"
                print(f"[admin] ok: telegram {len(fresh)} kun, saqlangan {len(stored)} kun, "
                      f"obunachilar {(raw.get('followers') or {}).get('current')}, baza {'bor' if store else 'yoq'}"
                      + (f", baza xatosi: {store_error}" if store_error else ""), flush=True)
            except Exception as exc:  # noqa: BLE001 — statistika xatosi dashboardni to'xtatmasin
                fetch_error = f"Telegram statistikasini olib bo'lmadi: {exc}"
                print(f"[admin] xato: {type(exc).__name__}: {exc}", flush=True)
            if js:
                try:
                    js.set(shared_key, {"attempt": attempted, "fetched": data_at, "raw": raw, "error": fetch_error})
                except Exception as exc:  # noqa: BLE001
                    print(f"[admin] umumiy keshga yozib bo'lmadi: {exc}", flush=True)
        else:
            print("[admin] boshqa nusxa Telegram'ga ulanmoqda — umumiy nusxa ishlatiladi", flush=True)

    fresh = admin_stats.daily_series(raw) if raw else {}
    series = history.merge(history.merge(stored, previous.get("series") or {}), fresh)
    entry = {"fetched": attempted or now, "data_at": data_at, "raw": raw, "series": series,
             "error": fetch_error or store_error, "fetch_error": fetch_error, "stored": bool(store)}
    # Obunachilar jurnali (qo'shilish/chiqish vaqtlari) — yangi/eski auditoriyani ajratish uchun.
    entry.setdefault("members", previous_members(channel))
    if store:
        log = history.MemberLog(store)
        try:
            events = (entry.get("raw") or {}).get("member_events") or []
            if new_events and "member_events" in entry["raw"]:
                log.record(channel, events, datetime.now(timezone.utc).isoformat(timespec="seconds"))
            members, since = log.load(channel)
            entry["members"] = {"rows": members, "since": since}
        except Exception as exc:  # noqa: BLE001
            print(f"[members] xato: {type(exc).__name__}: {exc}", flush=True)
    _ADMIN[channel] = entry
    return entry


def admin_stale_warning(entry: dict | None, today: date) -> str | None:
    """Obunachilar statistikasi yangilanmay qolgan bo'lsa — tepada ko'rinadigan ogohlantirish."""
    if entry is None:
        return None
    days = [d for d, v in (entry.get("series") or {}).items()
            if v.get("joined") is not None or v.get("total") is not None]
    last = max(days, default=None)
    err = entry.get("fetch_error")
    if not err and last is not None and (today - last).days <= 2:
        return None
    since = f"{format_range(last, last, today)} dan beri " if last else ""
    if err and "sessiyasi yaroqsiz" in err:
        reason = "Telegram ulanishi uzilgan — uni QR kod orqali qayta ulash kerak."
    elif err:
        reason = err
    else:
        reason = "Telegram yangi kunlar uchun ma'lumot bermayapti."
    return f"Obunachilar statistikasi {since}yangilanmayapti: {reason}"


def previous_members(channel: str) -> dict:
    return (_ADMIN.get(channel) or {}).get("members") or {"rows": {}, "since": None}




def frozen_month_start(channel: str, year: int, month: int, series: dict, today: date) -> dict | None:
    """Oy boshidagi obunachilar soni: birinchi marta hisoblanganda bazaga yoziladi va keyin o'zgarmaydi.

    Telegram eski kunlardagi jami sonni keyinroq tuzatib turadi, shuning uchun har safar qayta
    hisoblansa "oy boshida" har kuni boshqacha chiqadi.
    """
    mk = plan.month_key(year, month)
    if (year, month) > (today.year, today.month) or not series:
        return None
    base = history.store_from_env()
    store = history.JSONStore(base) if base else None
    db_key = f"tg:{history.storage_name(channel)}:month_start:{mk}"
    if store:
        try:
            saved = store.get(db_key)
            if saved and saved.get("total") is not None:
                return saved  # har safar bazadan: qo'lda tuzatish darhol ko'rinadi
        except Exception as exc:  # noqa: BLE001
            print(f"[frozen] o'qib bo'lmadi: {exc}", flush=True)
    try:
        computed = admin_stats.month_summary(series, *month_bounds(year, month))["start_total"]
    except ExportError:
        return None
    if computed is None:
        return None
    value = {"total": computed, "recorded": today.isoformat()}
    if not store:
        return None  # bazasiz qotirib bo'lmaydi — Telegram'ning joriy hisobi ishlatiladi
    try:
        if not store.set_once(db_key, value):
            value = store.get(db_key) or value  # boshqa so'rov oldinroq yozib ulgurgan
        print(f"[frozen] {channel} {mk}: oy boshida {value['total']}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[frozen] yozib bo'lmadi: {exc}", flush=True)
        return None
    return value


def with_frozen_start(summary: dict | None, channel: str, start: date | None, series: dict, today: date) -> dict | None:
    """Davr oyning 1-kunidan boshlansa, "oy boshida" qotirilgan qiymat bilan almashtiriladi."""
    if summary is None or start is None or start.day != 1:
        return summary
    frozen = frozen_month_start(channel, start.year, start.month, series, today)
    if not frozen:
        return summary
    return admin_stats.apply_start(summary, frozen["total"], frozen.get("recorded"), bool(frozen.get("manual")))


def scene_base(entry: dict, month_start: float | None, posts_ratio: float | None) -> dict:
    """"Daraxt" va "Xona" sahnalari uchun hisob: shu oydagi sof o'sish va postlar ko'rilishi."""
    current = ((entry.get("raw") or {}).get("followers") or {}).get("current")
    base: dict = {"posts": posts_ratio}
    if current is not None and month_start and entry.get("data_at"):
        base.update(net=int(current - month_start), goal=max(50, round(month_start * 0.1 / 10) * 10),  # to'liq daraxt: +10%
                    at=datetime.fromtimestamp(entry["data_at"], timezone.utc).isoformat(timespec="seconds"))
    return base


def views_ratio(posts, today: date) -> float | None:
    """3–10 kunlik postlar o'rtacha ko'rilishining undan oldingi 30 kunga nisbati.

    Post bir necha kun davomida ko'riladi: 1–2 kunlik postlar qo'shilsa, natija doim yomon chiqadi.
    """
    def average(first: int, last: int) -> float | None:
        views = [m.views for m in posts if m.kind == "message" and m.views and first <= (today - m.date.date()).days <= last]
        return sum(views) / len(views) if len(views) >= 2 else None
    recent, before = average(3, 10), average(11, 40)
    return round(recent / before, 2) if recent and before else None


def net_on(series: dict, day: date) -> float | None:
    row = series.get(day) or {}
    return row["joined"] - row["left"] if row.get("joined") is not None and row.get("left") is not None else None


def followers_section(entry: dict | None, start: date | None, end: date | None, tz,
                      channel: str = DEFAULT_CHANNEL, today: date | None = None,
                      posts_ratio: float | None = None) -> tuple[str, dict | None]:
    if entry is None:
        return render_followers_block(summary=None, raw=None, configured=False), None
    series = entry["series"]
    summary = None
    error = entry.get("error")
    scene = None
    if series:
        s, e = start or min(series), end or max(series)
        try:
            summary = admin_stats.month_summary(series, s, e)
        except ExportError as exc:
            error = str(exc)
        today = today or date.today()
        summary = with_frozen_start(summary, channel, s, series, today)
        # "Oy boshida" kartochkasi har doim: davr oxiri tushgan oy (masalan 7 kun tanlansa ham 1-noyabr).
        ms, me = month_bounds(e.year, e.month)
        try:
            telegram_now = admin_stats.month_summary(series, ms, me)["start_total"]
        except ExportError:
            telegram_now = None
        frozen = frozen_month_start(channel, e.year, e.month, series, today)
        month_start = {"channel": channel, "month": plan.month_key(e.year, e.month), "date": ms.isoformat(),
                       "total": (frozen or {}).get("total", telegram_now), "telegram": telegram_now,
                       "recorded": (frozen or {}).get("recorded"), "manual": bool((frozen or {}).get("manual")),
                       "frozen": frozen is not None}
        this = frozen if (e.year, e.month) == (today.year, today.month) else frozen_month_start(
            channel, today.year, today.month, series, today)
        scene = scene_base(entry, (this or {}).get("total"), posts_ratio)
    else:
        month_start = None
    sources = admin_stats.source_totals(entry["raw"] or {}, "new_followers_by_source_graph", start, end)
    source_days = admin_stats.source_by_day(entry["raw"] or {}, "new_followers_by_source_graph", start, end)
    members = entry.get("members") or {}
    aud = None
    if members.get("rows") or members.get("since"):
        period_start = start or (date.fromisoformat(summary["from"]) if summary else None)
        aud = audience.classify(members.get("rows") or {}, period_start, end, members.get("since"), tz)
        aud["log_by_day"] = audience.events_by_day((entry.get("raw") or {}).get("member_events") or [], tz)
        aud["log_error"] = (entry.get("raw") or {}).get("member_events_error")
        if summary is not None:
            summary = dict(summary, audience=aud)
    fetched = (f"olingan {_clock(entry.get('data_at') or entry['fetched'], tz)}" if entry.get("raw") else "")
    fetched += " · tarix saqlanmoqda" if entry.get("stored") and fetched else ""
    block = render_followers_block(summary=summary, raw=entry["raw"], sources=sources, error=error,
                                   fetched_label=fetched, month_start=month_start, source_days=source_days,
                                   scene=scene, today=(today or date.today()).isoformat(),
                                   today_net=net_on(series, today or date.today()))
    return block, summary


LEAD_LOOKBACK = 14  # davrdan shuncha kun oldingi postlarga ham davr ichida "+" yozilishi mumkin


def lead_rows(channel: str, entry: dict, since: date | None, today: date, min_fetched: float) -> dict:
    store = history.store_from_env()
    earliest = since - timedelta(days=LEAD_LOOKBACK) if since else None
    posts = [m for m in entry["posts"].values() if earliest is None or m.date.date() >= earliest]
    return leads.refresh(history.JSONStore(store) if store else None, channel, posts, today, min_fetched,
                         key=os.environ.get("TG_API_HASH"))


def leads_section(data: dict, entry: dict, chat, filters, start: date | None, end: date | None,
                  comp: tuple | None, plan_range: tuple, today: date, tz) -> tuple:
    """(davr, solishtirish davri, plan oyi lidlari, ogohlantirish). Izohlari o'qilmagan post bo'lsa, son "kamida"."""
    posts = entry["posts"]
    only = {m.id for m in filter_range(chat, None, None, filters.types).messages} if filters.types else None

    def gaps(a: date | None, b: date | None, ids: set) -> int:
        return sum(1 for i in ids if i in posts and (not b or posts[i].date.date() <= b)
                   and (not a or posts[i].date.date() >= a - timedelta(days=LEAD_LOOKBACK)))

    def known(a: date | None) -> bool:  # shu davrgacha postlar yig'ilganmi
        oldest = _oldest_date(entry)
        return entry["complete"] or (a is not None and oldest is not None and oldest <= a)

    missing = gaps(start, end, data["missing"])
    stale = gaps(start, end, data["stale"])
    cur = None
    if data["posts"] or not data["missing"]:
        cur = leads.summarize(data, start, end, tz, posts, only) | {"partial": bool(missing)}
    prev = None
    if comp and known(comp[0]) and not gaps(*comp, data["missing"]):
        prev = leads.summarize(data, *comp, tz, posts, only)
    month = None
    if known(plan_range[0]) and not gaps(*plan_range, data["missing"]):
        month = leads.summarize(data, *plan_range, tz, posts)["total"]
    warning = None
    if missing:
        warning = f"{missing} ta postning izohlari hali o'qilmadi, lidlar soni to'liq emas. Birozdan keyin sahifani yangilang."
    elif stale:
        warning = f"{stale} ta postning izohlari yangilanmadi, eng oxirgi lidlar ko'rinmayotgan bo'lishi mumkin."
    return cur, prev, month, warning


def _error_page(message: str, status: int) -> tuple[int, str, str]:
    body = (
        "<!doctype html><html lang='uz'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Xato</title><style>{CSS}</style></head><body><main>"
        f"<div class='card'><h2>Tahlil qilib bo'lmadi</h2><p>{html.escape(message)}</p>"
        "<p><a href='/'>Qaytadan urinish</a></p></div></main></body></html>"
    )
    return status, "text/html; charset=utf-8", body, {"Cache-Control": "no-store"}


def _oldest_date(entry: dict) -> date | None:
    posts = entry["posts"]
    return min(m.date for m in posts.values()).date() if posts else None


def slot_start(ts: float) -> float:
    return ts - ts % SLOT


def collect(channel: str, tz_raw: str, tz, since: date | None, min_fetched: float, deadline: float) -> dict:
    """Postlarni ``since`` sanasigacha yig'adi; keshdagi postlardan davom etadi.

    Kesh ``min_fetched`` dan oldin olingan bo'lsa (yangi 5 daqiqalik oraliq boshlangan yoki
    "Yangilash" bosilgan), hammasi Telegram'dan qaytadan yig'iladi. Parallel so'rovlar navbat bilan
    yig'adi: aks holda biri qo'shgan postlarni ikkinchisi "yangisi yo'q — tarix tugadi" deb tushunadi.
    """
    with _COLLECT_LOCK:
        return _collect(channel, tz_raw, tz, since, min_fetched, deadline)


def _older_page(channel: str, before: int, tz, had_more: bool, deadline: float) -> tuple[list, bool]:
    """(postlar, yana eskisi bormi). t.me vaqtincha bo'sh sahifa qaytarsa qayta so'raydi."""
    for attempt in range(3):
        page = fetch_page(channel, before, timeout=10)
        posts, _ = parse_page(page, channel, tz)
        if posts or not had_more or time.monotonic() > deadline:
            break
        time.sleep(0.5 * (attempt + 1))
    return posts, has_older(page) if posts else had_more


def has_older(page: str) -> bool:
    return 'rel="prev"' in page or "data-before=" in page


def _collect(channel: str, tz_raw: str, tz, since: date | None, min_fetched: float, deadline: float) -> dict:
    key = (channel, tz_raw)
    entry = _CACHE.get(key)
    now = time.time()
    if entry is None or entry["fetched"] < min_fetched:
        page = fetch_page(channel, None, timeout=10)
        posts, info = parse_page(page, channel, tz)
        if not posts and not info.get("title"):
            raise ExportError(f"@{channel} topilmadi yoki ochiq kanal emas.")
        entry = {"fetched": now, "posts": {m.id: m for m in posts}, "info": info, "complete": not posts,
                 "more": has_older(page)}
        _CACHE[key] = entry

    while (
        not entry["complete"]
        and len(entry["posts"]) < MAX_POSTS
        and time.monotonic() < deadline
        and (since is None or (_oldest_date(entry) or date.max) >= since)
    ):
        oldest_id = min(entry["posts"])
        if oldest_id <= 1:
            entry["complete"] = True
            break
        posts, entry["more"] = _older_page(channel, oldest_id, tz, entry["more"], deadline)
        new = [m for m in posts if m.id not in entry["posts"]]
        if not new:
            # Oldingi sahifa "yana bor" degan bo'lsa, bu tugash emas — Telegram javob bermadi: natija chala.
            entry["complete"] = not entry["more"]
            break
        for m in new:
            entry["posts"][m.id] = m
        time.sleep(0.1)
    return entry


def _months(today: date, count: int = 18) -> list[tuple[str, str]]:
    out, y, m = [], today.year, today.month
    for _ in range(count):
        out.append((f"{y}-{m:02d}", f"{y} {MONTHS_FULL[m]}"))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def _clock(ts: float, tz) -> str:
    return datetime.fromtimestamp(ts, tz).strftime("%H:%M")


def run(query: dict[str, list[str]]) -> tuple[int, str, str, dict[str, str]]:
    """(status, content-type, body, qo'shimcha sarlavhalar)."""
    def q(name: str, default: str = "") -> str:
        return (query.get(name) or [default])[0].strip()

    tz_raw = q("tz", "+5") or "+5"
    try:
        channel = history.canonical(normalize_channel(q("channel") or DEFAULT_CHANNEL))
        tz = parse_tz(tz_raw)
    except ExportError as exc:
        return _error_page(str(exc), 400)

    today = datetime.now(tz).date()
    has_range = any(q(k) for k in ("preset", "month", "from", "to"))
    filters = parse_filters(
        period=q("preset") if has_range else DEFAULT_PRESET,
        date_from=q("from"),
        date_to=q("to"),
        types=query.get("type") or [],
        month=q("month"),
    )
    start, end = filters.bounds(today)
    comp = filters.comparison(today)
    # Plan oyi: tanlangan oy, aks holda davr tugagan (yoki joriy) oy.
    if filters.month:
        plan_y, plan_m = filters.month
    else:
        ref = end or today
        plan_y, plan_m = ref.year, ref.month
    plan_start, plan_end = month_bounds(plan_y, plan_m)
    since = min(d for d in (start, comp[0] if comp else None, plan_start) if d) if start else None

    now = time.time()
    refresh = bool(q("refresh"))
    try:
        version = min(float(q("v") or 0), now)  # "Yangilash" bosilgan vaqt (server soatiga cheklangan)
    except ValueError:
        version = 0.0
    min_fetched = now if refresh else max(slot_start(now), version)

    started = time.monotonic()
    lead_data = None
    if private_channel_ref(channel) and admin_configured():
        # Yopiq kanal: ochiq veb-sahifa yo'q — postlar ham admin sessiyasi orqali (bitta ulanishda).
        admin_entry = admin_data(channel, min_fetched)
        raw = (admin_entry or {}).get("raw") or {}
        if raw.get("posts") is None:
            reason = raw.get("posts_error") or (admin_entry or {}).get("fetch_error") or "noma'lum xato"
            return _error_page(f"Kanal yopiq va postlarni Telegram'dan olib bo'lmadi: {reason}", 502)
        entry = posts_entry(raw, tz, (admin_entry or {}).get("fetched") or time.time())
    else:
        with ThreadPoolExecutor(max_workers=1) as pool:
            admin_future = pool.submit(admin_data, channel, min_fetched)  # postlar bilan parallel
            try:
                entry = collect(channel, tz_raw, tz, since, min_fetched, started + TIME_BUDGET)
            except ExportError as exc:
                msg = str(exc)
                if "topilmadi" in msg:
                    msg += (" Kanal yopiq bo'lsa, Vercel'ga TG_CHANNEL (kanalning taklif havolasi) qo'shing — "
                            "postlar admin sessiyasi orqali olinadi.")
                return _error_page(msg, 404 if "topilmadi" in str(exc) else 502)
            # Post ostidagi "+" lar ham Telegram javobini kutish bilan parallel o'qiladi.
            lead_data = lead_rows(channel, entry, since, today, min_fetched)
            admin_entry = admin_future.result()
        apply_media(channel, entry["posts"])

    if refresh:
        # Yangi ma'lumot olindi: shu vaqtni "v" qilib qayta yo'naltiramiz, keyingi barcha
        # havolalar (tugmalar, oy, filtrlar) aynan shu yoki undan yangi ma'lumotni ishlatadi.
        params = {k: v[0] for k, v in query.items() if k not in ("refresh", "v") and v}
        params["v"] = str(int(entry["fetched"]))
        location = f"{ACTION}?{urlencode(params)}"
        return 302, "text/plain; charset=utf-8", "", {"Location": location, "Cache-Control": "no-store"}

    chat = _build_chat(channel, list(entry["posts"].values()), entry["info"])
    # Obunachilar soni hamma joyda bitta: ochiq sahifadagi son Telegram statistikasidan bir oz orqada yuradi.
    chat.subscribers = int((((admin_entry or {}).get("raw") or {}).get("followers") or {}).get("current") or 0) or chat.subscribers
    filtered = filter_range(chat, start, end, filters.types)
    result = analyze(filtered, top_n=10)

    oldest = _oldest_date(entry)
    compare = None
    if comp:
        covered = entry["complete"] or (oldest is not None and oldest <= comp[0])
        compare = analyze(filter_range(chat, comp[0], comp[1], filters.types), top_n=3) if covered else {}
        compare["available"] = covered

    shown = len([m for m in filtered.messages if m.kind == "message"])
    result["filters"] = {
        "preset": filters.preset,
        "month": "-".join(map(str, filters.month)) if filters.month else None,
        "from": str(start or ""),
        "to": str(end or ""),
        "types": filters.types,
        "posts_shown": shown,
        "posts_collected": len(entry["posts"]),
        "compare": {"from": str(comp[0]), "to": str(comp[1]), "available": compare.get("available")} if comp else None,
    }
    fetched = entry["fetched"]
    next_update = slot_start(now) + SLOT
    # CDN sahifani faqat joriy 5 daqiqalik oraliq oxirigacha saqlaydi. Telegram qulfi band bo'lib, so'ralganidan
    # eski nusxa chiqqan bo'lsa, umuman saqlanmaydi: sahifa birozdan keyin qayta so'raydi.
    behind = admin_entry is not None and admin_entry["fetched"] < min_fetched
    cache_headers = {"Cache-Control": "no-store" if behind
                     else f"public, max-age=0, s-maxage={max(1, int(next_update - now))}"}
    result["data"] = {"fetched_at": int(fetched), "next_update": int(next_update)}
    followers_html, followers = followers_section(admin_entry, start, end, tz, channel, today,
                                                 views_ratio(entry["posts"].values(), today))

    # Tavsiyalar: nega obunachilar chiqib ketmoqda (kunlik chiqishlar + postlar + jurnal).
    churn_ins = None
    if followers and followers.get("days"):
        churn_ins = churn.analyze_churn(followers["days"], filtered.messages,
                                        ((admin_entry or {}).get("members") or {}).get("rows"), tz, today)
        result["churn"] = {k: v for k, v in churn_ins.items() if k != "spikes"} | {
            "spikes": [{k: v for k, v in sp.items() if k != "posts"} for sp in churn_ins.get("spikes", [])]}

    # Lidlar: post ostidagi "+" lar. Ochiq izoh sahifasi bo'lmasa (yopiq kanal) bo'lim chiqmaydi.
    leads_html, plan_leads, lead_warning, post_leads = "", None, None, None
    if lead_data is not None:
        cur, lead_prev, plan_leads, lead_warning = leads_section(lead_data, entry, chat, filters, start, end, comp,
                                                                 (plan_start, plan_end), today, tz)
        last = min(end or today, today)
        elapsed = (last - start).days + 1 if start and start <= last else 0
        leads_html = render_leads_block(cur, lead_prev, start, last, elapsed)
        if cur is not None:
            result["leads"] = cur
            post_leads = {row["id"]: row for row in cur["posts"]}
        if lead_warning:
            cache_headers = {"Cache-Control": "no-store"}

    # Postlar natijasi. Davrdan oldin chiqqan, lekin davr ichida lid bergan postlar ham kiradi.
    impact_posts = [m for m in filtered.messages if m.kind == "message"]
    extra_ids = set(post_leads or {}) - {m.id for m in impact_posts}
    impact_posts += [entry["posts"][i] for i in extra_ids if i in entry["posts"]]
    result["impact"] = impact.compute(impact_posts, ((admin_entry or {}).get("members") or {}).get("rows"),
                                      (admin_entry or {}).get("series"), post_leads, tz, datetime.now(tz))

    # Plan bo'limi uchun shu oyning avtomatik faktlari.
    plan_posts = analyze(filter_range(chat, plan_start, plan_end), top_n=1)
    plan_followers = None
    if admin_entry and admin_entry.get("series"):
        try:
            plan_followers = with_frozen_start(
                admin_stats.month_summary(admin_entry["series"], plan_start, plan_end),
                channel, plan_start, admin_entry["series"], today)
        except ExportError:
            plan_followers = None
    plan_ctx = {
        "channel": channel,
        "month": plan.month_key(plan_y, plan_m),
        "month_label": f"{plan_y} {MONTHS_FULL[plan_m]}",
        **plan.month_progress(plan_y, plan_m, today),
        "actuals": plan.actuals_for_month(plan_posts, plan_followers, plan_leads),
        "admin": admin_entry is not None,
        "metrics": plan.METRICS,
        "suggested": plan.SUGGESTED,
    }
    result["plan_context"] = {k: plan_ctx[k] for k in ("month", "days_total", "days_elapsed", "actuals")}
    if followers is not None:
        result["followers"] = followers
    raw_admin = (admin_entry or {}).get("raw") or {}
    if raw_admin.get("similar") is not None or raw_admin.get("similar_error"):
        result["similar_channels"] = raw_admin.get("similar") or []
        if raw_admin.get("similar_error"):
            result["similar_error"] = raw_admin["similar_error"]
    if raw_admin.get("posts"):
        # Eng ko'p izoh ("+" lid) olgan postlar — tanlangan davr bo'yicha.
        in_range = [p for p in raw_admin["posts"] if p.get("comments") is not None
                    and (not start or datetime.fromisoformat(p["at"]).astimezone(tz).date() >= start)
                    and (not end or datetime.fromisoformat(p["at"]).astimezone(tz).date() <= end)]
        result["comments"] = {
            "total": sum(p["comments"] for p in in_range),
            "posts": len(in_range),
            "top_posts": [{"date": datetime.fromisoformat(p["at"]).astimezone(tz).strftime("%Y-%m-%d %H:%M"),
                           "comments": p["comments"], "views": p.get("views"), "media": p.get("media"),
                           "text": (p.get("text") or "")[:160], "link": p.get("link")}
                          for p in sorted(in_range, key=lambda p: -(p["comments"] or 0))[:15]],
        }
    stale = admin_stale_warning(admin_entry, today)
    warnings = [w for w in (coverage_warning(chat, filters, today, complete=entry["complete"]), stale, lead_warning) if w]
    if since and not entry["complete"] and oldest is not None and oldest > since:
        cache_headers = {"Cache-Control": "no-store"}  # chala natija CDN'da qolmasin
    if q("format") == "json":
        result["warnings"] = warnings
        if compare:
            result["compare"] = {k: compare.get(k) for k in ("totals", "channel")}
        return 200, "application/json; charset=utf-8", to_json(result), cache_headers

    meta = [
        f"<b>{html.escape(format_range(start, end, today))}</b>",
        f"ma'lumot <b>{_clock(fetched, tz)} · <span data-ago='{int(fetched)}'>hozirgina</span></b>",
    ]
    if comp:
        meta.append(f"solishtirish <b>{html.escape(format_range(*comp, today))}</b>"
                    + ("" if compare.get("available") else " <span class='tb-warn'>(ma'lumot yetarli emas)</span>"))
    if chat.subscribers:
        meta.append(f"<i class='dot'></i>obunachilar <b>{chat.subscribers:,}</b>".replace(",", " "))
    meta.append(f"postlar <b>{shown}</b>")
    meta.append(f"keyingi yangilanish <b>{_clock(next_update, tz)}</b>")

    base = {"tz": tz_raw}
    if channel != DEFAULT_CHANNEL:
        base["channel"] = channel
    if version:
        base["v"] = str(int(version))
    def month_href(y: int, m: int) -> str:
        return f"{ACTION}?{urlencode(base | {'month': plan.month_key(y, m)})}#plan"

    py, pm = (plan_y - 1, 12) if plan_m == 1 else (plan_y, plan_m - 1)
    ny, nm = (plan_y + 1, 1) if plan_m == 12 else (plan_y, plan_m + 1)
    plan_ctx.update(prev_href=month_href(py, pm), prev_label=MONTHS_FULL[pm],
                    next_href=month_href(ny, nm), next_label=MONTHS_FULL[nm])
    current = dict(base)
    if filters.types:
        current["type"] = filters.types[0]
    if filters.preset:
        current["preset"] = filters.preset
    elif filters.month:
        current["month"] = f"{filters.month[0]}-{filters.month[1]:02d}"
    elif start or end:
        current.update({"from": str(start or ""), "to": str(end or "")})
    toolbar = render_toolbar(
        title=TITLE,
        action=ACTION,
        base=base,
        filters=filters,
        today=today,
        type_options=type_options(chat),
        months=_months(today),
        meta=meta,
        refresh_href=f"{ACTION}?{urlencode({k: v for k, v in current.items() if k != 'v'} | {'refresh': '1'})}",
        warnings=warnings,
        fetched_ts=int(fetched),
        next_ts=int(next_update),
    )
    page = to_html(result, top_html=toolbar, show_header=False, compare=compare, web=True,
                   main_top_html=followers_html + leads_html + "<h2 class='sec'>Postlar</h2>", plan_html=render_plan_panel(plan_ctx),
                   tips_top_html=render_churn_card(churn_ins), posts_html=impact.render(result["impact"]),
                   posts_more_html=render_tg_overview(raw_admin))
    return 200, "text/html; charset=utf-8", page, cache_headers


class handler(BaseHTTPRequestHandler):  # Vercel shu nomni qidiradi
    def log_request(self, code="-", size="-"):
        # Havoladagi maxfiy kalitlar (key, open) jurnalga tushmasin: faqat yo'l yoziladi.
        self.log_message('"%s %s" %s', self.command, self.path.split("?")[0], str(getattr(code, "value", code)))

    def do_GET(self):
        status, content_type, body, headers = run(parse_qs(urlparse(self.path).query))
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)
