"""Lidlar: post ostida "+" yozgan odamlar (Telegram'ning ochiq izohlar sahifasidan).

Lid — "+" yoki "➕" bilan boshlangan, boshqa izohga javob bo'lmagan izoh. Bir odam davrda bir marta sanaladi,
sanasi birinchi "+" vaqti. Bazaga ism, username yoki izoh matni yozilmaydi: faqat odamning xeshi, vaqt va
izohga javob berilgan-berilmagani.

So'rov ko'payganda Telegram izohlarni mualliflarsiz qaytaradi. Bunday sahifada odam oldingi o'qishdagi izoh
raqamidan tanib olinadi; yangi izoh esa vaqtincha alohida odam sanaladi va post keyingi safar qayta o'qiladi.
"""

from __future__ import annotations

import html
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterable

from .admin_stats import member_hash
from .history import storage_name

LIMIT = 100  # Telegram bitta sahifada shuncha izoh beradi
WORKERS = 10
BUDGET = 8.0  # soniya: sahifa ochilishini ushlab turmaslik uchun
FRESH_DAYS = 7  # shundan yangi postlar har yangilanishda qayta o'qiladi
FINAL_DAYS = 60  # shundan eski postlarga yangi izoh deyarli kelmaydi: bir marta o'qiladi
PLUS_RE = re.compile(r"^[\s\"'“”«»‘’]*[+➕＋]")
_TAG = re.compile(r"<[^>]+>")
_MEMORY: dict[str, dict[str, Any]] = {}  # bazasiz ishlaganda


def storage_key(channel: str) -> str:
    return f"tg:{storage_name(channel)}:leads"


def fetch_comments(channel: str, post_id: int, timeout: float = 8) -> str:
    url = f"https://t.me/{channel}/{post_id}?embed=1&discussion=1&comments_limit={LIMIT}"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        page = response.read().decode("utf-8", "replace")
    if "Telegram Widget" not in page:  # bloklash yoki xato sahifasi "0 izoh" bo'lib qolmasin
        raise OSError("izohlar sahifasi kelmadi")
    return page


def _text(fragment: str) -> str:
    return html.unescape(_TAG.sub("", fragment)).strip()


def _author(block: str) -> str | None:
    """Odamni ajratish uchun kalit: username, u bo'lmasa ism va Telegram bergan rang. Ism berilmasa None."""
    m = re.search(r'<a class="tgme_widget_message_author_name"[^>]*href="https://t\.me/([^"/?]+)', block)
    if m:
        return "u:" + m[1].lower()
    m = re.search(r'message_author_name"[^>]*>\s*<span[^>]*class="name ?(\w*)"[^>]*>(.*?)</span>', block, re.S)
    name, color = (_text(m[2]), m[1]) if m else ("", "")
    if not m:
        m = re.search(r'message_author_name"[^>]*>(.*?)</(?:a|span)>', block, re.S)
        name = _text(m[1]) if m else ""
    return f"n:{name}|{color}" if name else None


def parse_comments(page: str, key: str | None, known: dict[str, Any] | None = None) -> dict[str, Any]:
    """Izohlar sahifasi → {"n": izohlar soni, "more": hammasi ko'rinmaganmi, "anon": ismlar berilmaganmi,
    "l": [[odam xeshi, vaqt, javob berilganmi, izoh raqami]]}. ``known`` — shu postning oldingi yozuvi."""
    rows = []
    for block in page.split("tgme_widget_message_wrap")[1:]:
        cid = re.search(r'data-post-id="(\d+)"', block)
        when = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        if not cid or not when:
            continue
        text = re.search(r'js-message_text"[^>]*>(.*?)</div>', block, re.S)
        reply = re.search(r'data-reply-to="(\d+)"', block)
        at = datetime.fromisoformat(when[1]).astimezone(timezone.utc).isoformat(timespec="seconds")
        rows.append((cid[1], _author(block), at, _text(text[1]) if text else "", reply and reply[1]))
    before = {row[3]: row[0] for row in (known or {}).get("l") or [] if not row[0].startswith("?")}
    answers: dict[str, list] = {}
    for _, who, _, _, reply in rows:
        if reply:
            answers.setdefault(reply, []).append(who)
    leads, anon = [], False
    for cid, who, at, text, reply in rows:
        if reply or not PLUS_RE.match(text):
            continue
        person = member_hash(who, key) if who else before.get(cid)
        if not person:
            person, anon = "?" + cid, True
        answered = any(a is None or who is None or a != who for a in answers.get(cid, []))
        leads.append([person, at, int(answered), cid])
    total = re.search(r"([\d\s,.]+)\s+comments?\b", _TAG.sub(" ", page))
    n = int(re.sub(r"\D", "", total[1]) or 0) if total else len(rows)
    return {"n": max(n, len(rows)), "more": n > len(rows), "anon": anon, "l": leads}


def _due(entry: dict[str, Any] | None, posted: date, today: date, now: float, min_fetched: float) -> bool:
    if not entry:
        return True
    if entry.get("anon"):
        return entry["at"] < min_fetched
    age = (today - posted).days
    if age <= FRESH_DAYS:
        return entry["at"] < min_fetched
    if age > FINAL_DAYS and (datetime.fromtimestamp(entry["at"], timezone.utc).date() - posted).days > FINAL_DAYS:
        return False
    return entry["at"] < now - 86400


def refresh(store: Any, channel: str, posts: Iterable[Any], today: date, min_fetched: float, *, key: str | None = None,
            fetch: Callable[[str, int], str] | None = None, budget: float = BUDGET) -> dict[str, Any]:
    """Kerakli postlar izohlarini parallel o'qiydi. ``store`` — ``history.JSONStore`` yoki None.

    Natija: {"posts": {id: yozuv}, "missing": hali biror marta o'qilmagan post id'lari, "stale": yangilanmagani}.
    """
    fetch = fetch or fetch_comments
    name = storage_key(channel)
    saved = None
    if store:
        try:
            saved = store.get(name)
        except Exception as exc:  # noqa: BLE001 — baza bo'lmasa ham izohlar o'qiladi
            print(f"[leads] bazadan o'qib bo'lmadi: {type(exc).__name__}", flush=True)
    data: dict[str, Any] = dict(saved or _MEMORY.get(name) or {})
    now = time.time()
    due = sorted((p for p in posts if _due(data.get(str(p.id)), p.date.date(), today, now, min_fetched)),
                 key=lambda p: -p.id)
    failed: set[int] = set()
    if due:
        stop = time.monotonic() + budget

        def one(post_id: int) -> dict[str, Any] | None:
            return parse_comments(fetch(channel, post_id), key, data.get(str(post_id))) if time.monotonic() < stop else None

        pool = ThreadPoolExecutor(max_workers=WORKERS)
        jobs = {pool.submit(one, p.id): p.id for p in due}
        done, late = wait(jobs, timeout=budget + 1)
        pool.shutdown(wait=False, cancel_futures=True)
        failed.update(jobs[j] for j in late)
        for job in done:
            result = None if job.cancelled() or job.exception() else job.result()
            if result is None:
                failed.add(jobs[job])
            else:
                data[str(jobs[job])] = {"at": int(now), **result}
        _MEMORY[name] = data
        if store and len(failed) < len(due):
            try:
                store.set(name, data)
            except Exception as exc:  # noqa: BLE001
                print(f"[leads] bazaga yozib bo'lmadi: {type(exc).__name__}", flush=True)
        print(f"[leads] {len(due) - len(failed)} post o'qildi, {len(failed)} tasi o'qilmadi", flush=True)
    return {"posts": data, "missing": {i for i in failed if str(i) not in data},
            "stale": {i for i in failed if str(i) in data}}


def summarize(data: dict[str, Any], start: date | None, end: date | None, tz: Any,
              posts: dict[int, Any] | None = None, only: set[int] | None = None) -> dict[str, Any]:
    """Davr uchun: jami lid, javobsizlar, kunlar va postlar bo'yicha. ``only`` — faqat shu postlar (tur filtri)."""
    rows = []
    for pid, entry in data["posts"].items():
        if only is not None and int(pid) not in only:
            continue
        rows += [(at, int(pid), who, ok) for who, at, ok, _ in entry["l"]]
    first: dict[str, dict[str, Any]] = {}
    for at, pid, who, ok in sorted(rows):
        day = datetime.fromisoformat(at).astimezone(tz).date()
        if (start and day < start) or (end and day > end):
            continue
        lead = first.setdefault(who, {"day": day, "post": pid, "answered": False})
        lead["answered"] = lead["answered"] or bool(ok)
    by_day: dict[str, int] = {}
    by_post: dict[int, dict[str, int]] = {}
    for lead in first.values():
        by_day[lead["day"].isoformat()] = by_day.get(lead["day"].isoformat(), 0) + 1
        row = by_post.setdefault(lead["post"], {"leads": 0, "waiting": 0})
        row["leads"] += 1
        row["waiting"] += not lead["answered"]
    table = []
    for pid, row in sorted(by_post.items(), key=lambda kv: (-kv[1]["leads"], -kv[0])):
        post = (posts or {}).get(pid)
        views = getattr(post, "views", None)
        table.append({"id": pid, "date": post.date.isoformat() if post else None, "views": views,
                      "text": " ".join((post.text or "").split())[:110] if post else "",
                      "link": getattr(post, "link", None), "comments": data["posts"][str(pid)]["n"],
                      "per_100_views": round(100 * row["leads"] / views, 2) if views else None, **row})
    return {"total": len(first), "waiting": sum(not x["answered"] for x in first.values()),
            "by_day": dict(sorted(by_day.items())), "posts": table,
            "unnamed": sum(who.startswith("?") for who in first),
            "at_least": any(data["posts"][str(p["id"])].get("more") for p in table)}


def day_range(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]
