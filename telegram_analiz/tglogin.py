"""Saytning o'zida QR kod orqali yangi Telegram sessiyasi ochish (alohida qurilma sifatida).

Har bir bosqich alohida qisqa so'rov (Vercel funksiyasi uzoq kuta olmaydi):
  start    — yangi auth kalit bilan ExportLoginToken → QR uchun tg://login?token=... havola;
  check    — xuddi shu kalit bilan qayta ExportLoginToken: hali skanerlanmagan bo'lsa yangi QR,
             skanerlangan bo'lsa LoginTokenSuccess (yoki boshqa DC: ImportLoginToken),
             ikki bosqichli parol yoqilgan bo'lsa SessionPasswordNeeded;
  password — ikki bosqichli parolni tekshirish.
Oraliq (hali tasdiqlanmagan) sessiya bazada saqlanadi, tayyor sessiya ``tg:session`` ga yoziladi.
"""

from __future__ import annotations

import base64
from typing import Any


def token_url(token: bytes) -> str:
    return "tg://login?token=" + base64.urlsafe_b64encode(token).decode().rstrip("=")


def user_label(user: Any) -> str:
    name = " ".join(x for x in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if x)
    uname = getattr(user, "username", None)
    return (name or "Telegram akkaunt") + (f" (@{uname})" if uname else "")


async def export_token(client, api_id: int, api_hash: str) -> dict[str, Any]:
    """QR holatini qaytaradi: {"status": "waiting", "url"} | {"status": "ok", "user"} | {"status": "password"}."""
    from telethon import errors, functions, types

    try:
        resp = await client(functions.auth.ExportLoginTokenRequest(api_id=api_id, api_hash=api_hash, except_ids=[]))
        if isinstance(resp, types.auth.LoginTokenMigrateTo):
            await client._switch_dc(resp.dc_id)
            resp = await client(functions.auth.ImportLoginTokenRequest(token=resp.token))
    except errors.SessionPasswordNeededError:
        return {"status": "password"}
    if isinstance(resp, types.auth.LoginToken):
        return {"status": "waiting", "url": token_url(resp.token)}
    if isinstance(resp, types.auth.LoginTokenSuccess):
        return {"status": "ok", "user": user_label(resp.authorization.user)}
    raise TypeError(f"Kutilmagan javob: {type(resp).__name__}")


async def check_password(client, password: str) -> dict[str, Any]:
    from telethon import errors

    try:
        user = await client.sign_in(password=password)
    except errors.PasswordHashInvalidError:
        return {"status": "password", "error": "Parol noto'g'ri."}
    return {"status": "ok", "user": user_label(user)}
