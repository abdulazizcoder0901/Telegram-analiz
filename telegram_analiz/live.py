"""Telegram'ga doimiy ulanish: yangi kirgan va chiqqanlar bir necha soniyada ko'rinadi.

Faqat doim ishlab turadigan serverda (``cloudflare/server.py``) ishlatiladi. Bitta sessiya bir vaqtda ikki
serverdan ishlatilsa, Telegram uni bekor qiladi. Shuning uchun ulanishdan oldin umumiy qulf
(``tg:<kanal>:admin_lock``) olinadi va ulanib turgan butun vaqtda yangilab boriladi: Vercel shu qulfni ko'rib
Telegram'ga ulanmaydi, bu server o'chsa esa qulf muddati tugab, ishni yana Vercel davom ettiradi.
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from . import admin_stats, door
from .loader import ExportError

LOCK_TTL = 90  # soniya; api/analyze.py dagi ADMIN_LOCK_SECONDS bilan bir xil
RENEW = 30
LOCK_SAFE = 60  # shuncha vaqt yangilab bo'lmasa, qulf tugashidan oldin uzilamiz
POLL = 8
KEEP_HOURS = 48
RETRY = 15

_RENEW_LUA = "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('expire',KEYS[1],ARGV[2]) else return 0 end"
_RELEASE_LUA = "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('del',KEYS[1]) else return 0 end"


class LockLost(Exception):
    pass


class BadSession(Exception):
    pass


class Lock:
    """Bazadagi qulf: faqat egasi yangilaydi va bo'shatadi."""

    def __init__(self, store: Any, key: str, clock: Callable[[], float] = time.monotonic):
        self.store, self.key, self.clock = store, key, clock
        self.owner = f"live:{uuid.uuid4().hex}"
        self.renewed = 0.0

    def acquire(self) -> bool:
        asked = self.clock()
        if self.store._command("SET", self.key, self.owner, "NX", "EX", str(LOCK_TTL)) != "OK":
            return False
        self.renewed = asked
        return True

    def renew(self) -> None:
        """Muddatni uzaytiradi. Qulf boshqaniki bo'lsa yoki baza uzoq javob bermasa — LockLost."""
        asked = self.clock()
        try:
            mine = int(self.store._command("EVAL", _RENEW_LUA, "1", self.key, self.owner, str(LOCK_TTL)) or 0)
        except Exception as exc:  # noqa: BLE001 — baza bir lahza javob bermasligi mumkin
            if self.clock() - self.renewed > LOCK_SAFE:
                raise LockLost("baza javob bermayapti") from exc
            return
        if not mine:
            raise LockLost("qulf boshqa serverga o'tgan")
        self.renewed = asked

    def release(self) -> None:
        self.store._command("EVAL", _RELEASE_LUA, "1", self.key, self.owner)


def default_client(session: str, api_id: int, api_hash: str) -> Any:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    return TelegramClient(StringSession(session), api_id, api_hash)


class LiveLink:
    """Alohida oqimda bitta Telethon ulanishini ushlab turadi."""

    def __init__(self, store: Any, lock_key: str, channel: str, ref: str, with_posts: bool, api_id: int, api_hash: str,
                 get_session: Callable[[], str], make_client: Callable[..., Any] = default_client):
        self.lock = Lock(store, lock_key)
        self.channel, self.ref, self.with_posts = channel, ref, with_posts
        self.api_id, self.api_hash = api_id, api_hash
        self.get_session, self.make_client = get_session, make_client
        self.error: str | None = None
        self.polled_at: float | None = None
        self._events: dict[int, dict] = {}
        self._client: Any = None
        self._bad_session: str | None = None
        self._loop = asyncio.new_event_loop()
        self._task: Any = None
        self._thread = threading.Thread(target=self._main, name="telegram", daemon=True)

    # ---- boshqa oqimlardan chaqiriladi
    @property
    def ready(self) -> bool:
        return self._client is not None

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 8) -> None:
        """Telegram'dan uziladi va qulfni bo'shatadi (keyingi nusxa kutib qolmasin)."""
        def cancel():
            if self._task:
                self._task.cancel()
        self._loop.call_soon_threadsafe(cancel)
        self._thread.join(timeout)

    def fetch(self, timeout: float) -> dict[str, Any]:
        """To'liq admin statistikasi, shu ulanishning o'zi orqali."""
        client = self._client
        if client is None:
            raise ExportError(self.error or "Telegram'ga ulanish tiklanmoqda.")
        coro = admin_stats._fetch_async(client, self.ref, self.api_hash, with_posts=self.with_posts)
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return future.result(timeout)
        except TimeoutError as exc:
            future.cancel()
            raise ExportError("Telegram statistikasi vaqtida javob bermadi.") from exc

    def scene(self) -> dict[str, Any] | None:
        """Eshik sahnasi uchun oxirgi 48 soat; hali birinchi marta o'qilmagan bo'lsa None."""
        if self.polled_at is None:
            return None
        since = (datetime.now(timezone.utc) - timedelta(hours=KEEP_HOURS)).isoformat(timespec="seconds")
        events = [dict(e) for e in list(self._events.values()) if e["at"] >= since]
        return door.pop_names({"member_events": events})

    # ---- ulanish oqimi
    def _main(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._task = self._loop.create_task(self._forever())
        try:
            self._loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass

    async def _forever(self) -> None:
        while True:
            try:
                await self._session()
            except LockLost as exc:
                print(f"[live] uzildi: {exc}", flush=True)
            except BadSession as exc:
                self.error = str(exc)
                print("[live] sessiya yaroqsiz, yangisi kutilmoqda", flush=True)
                await asyncio.sleep(45)
            except Exception as exc:  # noqa: BLE001 — ulanish har qanday xatodan keyin tiklanadi
                self.error = f"Telegram'ga ulanib bo'lmadi: {type(exc).__name__}"
                print(f"[live] xato: {type(exc).__name__}", flush=True)
            await asyncio.sleep(RETRY)

    async def _session(self) -> None:
        call = asyncio.to_thread
        session = await call(self.get_session)
        if session == self._bad_session:
            raise BadSession(self.error or "Telegram sessiyasi yaroqsiz.")
        while not await call(self.lock.acquire):
            await asyncio.sleep(5)
        client = keeper = None
        try:
            session = await call(self.get_session)  # kutayotganda yangi sessiya ulangan bo'lishi mumkin
            client = self.make_client(session, self.api_id, self.api_hash)
            keeper = asyncio.create_task(self._keep_lock())
            work = asyncio.create_task(self._work(client, session))
            try:
                done, _ = await asyncio.wait({keeper, work}, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                self._client = None
                for task in (work, keeper):
                    task.cancel()
                await asyncio.gather(work, keeper, return_exceptions=True)
        finally:
            self._client = None
            if client is not None:
                await client.disconnect()
            try:
                await call(self.lock.release)
            except Exception:  # noqa: BLE001 — bo'shamasa ham muddati tugaydi
                pass

    async def _keep_lock(self) -> None:
        while True:
            await asyncio.sleep(RENEW)
            await asyncio.to_thread(self.lock.renew)

    async def _work(self, client: Any, session: str) -> None:
        from telethon import errors

        try:
            await client.connect()
            if not await client.is_user_authorized():
                raise BadSession("Telegram sessiyasi yaroqsiz yoki bekor qilingan. Uni QR kod orqali qayta ulang.")
            entity = await admin_stats.resolve_channel(client, self.ref)
            print("[live] ulandi", flush=True)
            while True:
                try:
                    await self._poll(client, entity)
                    self.error = None
                    self._client = client
                    await asyncio.sleep(POLL)
                except errors.FloodWaitError as exc:
                    print(f"[live] Telegram {exc.seconds} soniya kutishni so'radi", flush=True)
                    await asyncio.sleep(exc.seconds + 1)
        except (errors.UnauthorizedError, errors.AuthKeyError) as exc:
            self._bad_session = session
            raise BadSession("Telegram sessiyasi bekor qilingan. Uni QR kod orqali qayta ulang.") from exc
        except BadSession:
            self._bad_session = session
            raise

    async def _poll(self, client: Any, entity: Any) -> None:
        last = max(self._events, default=0)
        found = [pair async for pair in admin_stats.iter_member_events(client, entity, self.api_hash, last)]
        self._events.update(found)
        since = (datetime.now(timezone.utc) - timedelta(hours=KEEP_HOURS)).isoformat(timespec="seconds")
        old = sorted(i for i, e in self._events.items() if e["at"] < since)
        for event_id in old:
            if len(self._events) > 1:  # oxirgi raqam qolsin: so'rov har safar butun jurnalni qaytarmasin
                del self._events[event_id]
        self.polled_at = time.time()
        if found and last:
            print(f"[live] {len(found)} ta yangi harakat", flush=True)
