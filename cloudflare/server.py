"""Doim ishlab turadigan server (Cloudflare Containers): sayt, Telegram'ga jonli ulanish va vaqtli ishlar.

Sahifalar Vercel'dagi bilan bir xil ``api/*.py`` dan chiqadi.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api import analyze, bot, plan, report, tglogin  # noqa: E402
from api import door as door_api  # noqa: E402
from telegram_analiz import daily, door, history, live  # noqa: E402

ROUTES = {"/": analyze, "/api/analyze": analyze, "/api/door": door_api, "/api/plan": plan, "/api/report": report,
          "/api/bot": bot, "/api/tglogin": tglogin}
TASHKENT = timezone(timedelta(hours=5))
REPORT_HOUR = 9


def health() -> tuple[int, dict]:
    link = analyze.LIVE
    return 200, {"ok": True, "live": bool(link and link.ready),
                 "polled": int(time.time() - link.polled_at) if link and link.polled_at else None}


class Router(BaseHTTPRequestHandler):
    server_version, sys_version = "web", ""

    def _route(self, method: str) -> None:
        path = urlparse(self.path).path
        if path == "/healthz":
            status, payload = health()
            return self._plain(status, json.dumps(payload), "application/json")
        if path == "/robots.txt":
            return self._plain(200, (ROOT / "public" / "robots.txt").read_text(), "text/plain")
        module = ROUTES.get(path)
        if module is None or not hasattr(module.handler, method):
            return self._plain(404, "Topilmadi", "text/plain")
        self.__class__ = module.handler  # ulanish bitta so'rovlik (HTTP/1.0), shuning uchun qaytarish shart emas
        getattr(self, method)()

    def _plain(self, status: int, body: str, ctype: str) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._route("do_GET")

    def do_POST(self):
        self._route("do_POST")

    def log_request(self, *args):
        pass


# So'rov manzilida kalit bo'lishi mumkin: hech qaysi sahifa uni jurnalga yozmasin.
for _module in set(ROUTES.values()):
    _module.handler.log_request = Router.log_request


def local_report_data() -> dict:
    status, _, body, _ = analyze.run({"preset": ["yesterday"], "format": ["json"], "v": [str(int(time.time()))]})
    if status != 200:
        raise RuntimeError(f"hisobot ma'lumoti: {status}")
    return json.loads(body)


def make_link() -> live.LiveLink | None:
    store = history.store_from_env()
    if not store or not analyze.admin_configured():
        print("[server] Telegram kalitlari yoki baza sozlanmagan: jonli ulanish o'chiq", flush=True)
        return None
    channel = history.CHANNEL
    private = analyze.private_channel_ref(channel)
    return live.LiveLink(store, f"tg:{history.storage_name(channel)}:admin_lock", channel, private or "@" + channel,
                         bool(private), int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"], analyze.telegram_session)


def scheduler(stopped: threading.Event) -> None:
    """Har 20 daqiqada ma'lumotni oldindan yig'adi va 09:00 da hisobot yuboradi (Vercel bilan ikki marta ketmaydi)."""
    warmed, sent_day, next_try = 0.0, "", 0.0
    while not stopped.wait(5):
        now = time.time()
        link = analyze.LIVE
        slot = analyze.slot_start(now)
        if slot != warmed and (link is None or link.ready or link.error):
            warmed = slot
            try:
                analyze.run({})
            except Exception as exc:  # noqa: BLE001
                print(f"[server] yig'ishda xato: {type(exc).__name__}", flush=True)
        local = datetime.now(TASHKENT)
        today = local.date().isoformat()
        if local.hour == REPORT_HOUR and sent_day != today and now >= next_try:
            next_try = now + 600
            try:
                base = history.store_from_env()
                result = daily.send_report(history.JSONStore(base), fetch=local_report_data, once=True) if base else {}
                print("[report]", json.dumps(result, ensure_ascii=False), flush=True)
                if result.get("sent") or result.get("reason"):
                    sent_day = today
            except Exception as exc:  # noqa: BLE001 — 10 daqiqadan keyin qayta uriniladi
                print(f"[report] xato: {type(exc).__name__}", flush=True)


def main() -> None:
    stopped = threading.Event()
    link = make_link()
    if link:
        analyze.LIVE = link
        door.LIVE = link.scene
        link.start()
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT") or 8080)), Router)
    server.daemon_threads = True
    threading.Thread(target=scheduler, args=(stopped,), daemon=True).start()

    def finish(*_):
        stopped.set()
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, finish)
    signal.signal(signal.SIGINT, finish)
    print("[server] tayyor", flush=True)
    server.serve_forever()
    if link:
        link.stop()
    print("[server] to'xtadi", flush=True)


if __name__ == "__main__":
    main()
