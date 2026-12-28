"""Ochiq sahifa (t.me/s) turini ko'rsatmagan postlar: asl turi va matni kanal egasining ulanishidan olinadi.

Sayt shunday postlar ID'sini ``post_need`` ga yozadi. Keyingi 5 daqiqalik ulanish (``admin_data``) shu ulanishning
o'zida ularni bir marta so'raydi va natija ``post_media`` da doimiy qoladi. Alohida ulanish ochilmaydi.
"""

from __future__ import annotations

from typing import Any

from .history import storage_name

UNKNOWN = "unsupported"
LIMIT = 100  # Telegram bitta so'rovda shuncha postni beradi


def _keys(channel: str) -> tuple[str, str]:
    name = storage_name(channel)
    return f"tg:{name}:post_media", f"tg:{name}:post_need"


def load(js: Any, channel: str) -> dict[str, dict[str, Any]]:
    return js.get(_keys(channel)[0]) or {}


def wanted(js: Any, channel: str) -> list[int]:
    """Telegram'dan so'raladigan postlar. Ro'yxat bo'sh bo'lsa, saqlangan turlar o'qilmaydi."""
    ids = js.get(_keys(channel)[1]) or []
    known = load(js, channel) if ids else {}
    return [i for i in ids if str(i) not in known][:LIMIT]


def save(js: Any, channel: str, found: dict[str, dict[str, Any]]) -> None:
    if found:
        js.set(_keys(channel)[0], load(js, channel) | found)


def apply(js: Any, channel: str, posts: dict[int, Any]) -> int:
    """Turi ma'lum bo'lgan postlarni to'g'rilaydi, qolganini navbatga qo'yadi. Nechta post to'g'rilanganini qaytaradi."""
    unknown = [i for i, m in posts.items() if m.media_type == UNKNOWN]
    if not unknown:
        return 0
    known, missing, done = load(js, channel), [], 0
    for i in sorted(unknown, reverse=True):
        row = known.get(str(i))
        if row is None:
            missing.append(i)
            continue
        posts[i].text = posts[i].text or row.get("text") or ""
        # Matni ham, turi ham yo'q: Telegram'ning bizga noma'lum yangi formati, "Matn" deb bo'lmaydi.
        posts[i].media_type = row.get("media") or (None if posts[i].text else "other")
        done += 1
    missing = missing[:LIMIT]
    if missing and missing != js.get(_keys(channel)[1]):
        js.set(_keys(channel)[1], missing)
    return done
