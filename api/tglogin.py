"""Vercel funksiyasi: QR kod orqali saytga yangi Telegram sessiyasi ulash.

    GET  /api/tglogin?key=<LOGIN_KEY>              → QR sahifasi (yangi kirish boshlanadi)
    GET  /api/tglogin?key=<LOGIN_KEY>&step=check   → {"status": "waiting"|"ok"|"password", ...}
    POST /api/tglogin  {"key": ..., "password": ...}  → ikki bosqichli parol

Telefoningizda: Telegram → Sozlamalar → Qurilmalar → "Qurilmani ulash" → QR kodni skanerlang.
Tayyor sessiya Upstash'da ``tg:session`` kalitida saqlanadi va dashboard shundan foydalanadi.
"""

from __future__ import annotations

import asyncio
import hmac
import html
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from telegram_analiz import history, tglogin  # noqa: E402

PENDING_KEY = "tg:login_pending"
SESSION_KEY = history.SESSION_KEY
SHARED_CACHE_KEYS = tuple(f"tg:{history.storage_name(history.CHANNEL)}:{k}" for k in ("admin_raw", "admin_lock"))


def _store():
    base = history.store_from_env()
    return history.JSONStore(base) if base else None


def _authorized(key: str | None) -> bool:
    expected = os.environ.get("LOGIN_KEY") or ""
    return bool(expected) and hmac.compare_digest(str(key or ""), expected)


def _client_run(session: str, action):
    """Telegram'ga qisqa ulanish: action(client) bajariladi, yangilangan sessiya satri ham qaytadi."""
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    api_id, api_hash = int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"]

    async def main():
        client = TelegramClient(StringSession(session or ""), api_id, api_hash,
                                device_model="Junior Telegram dashboard", app_version="1.0")
        await client.connect()
        try:
            result = await action(client, api_id, api_hash)
            return result, client.session.save()
        finally:
            await client.disconnect()

    return asyncio.run(asyncio.wait_for(main(), 25))


def _finish(store, result: dict, session: str) -> dict:
    """Muvaffaqiyatli kirish: sessiyani saqlash, oraliqni o'chirish, eski umumiy keshni tozalash."""
    if result.get("status") == "ok":
        store.set(SESSION_KEY, {"session": session, "user": result.get("user"), "created": int(time.time())})
        store.delete(PENDING_KEY)
        for k in SHARED_CACHE_KEYS:
            store.delete(k)
        print(f"[tglogin] yangi sessiya ulandi: {result.get('user')}", flush=True)
    else:
        store.set(PENDING_KEY, {"session": session, "at": int(time.time())})
    return result


def start() -> tuple[int, dict]:
    store = _store()
    if not store:
        return 503, {"status": "error", "error": "Baza (Upstash) ulanmagan."}
    result, session = _client_run("", tglogin.export_token)
    return 200, _finish(store, result, session)


def check() -> tuple[int, dict]:
    store = _store()
    pending = (store.get(PENDING_KEY) or {}) if store else {}
    if not pending.get("session"):
        return 409, {"status": "error", "error": "Kirish boshlanmagan — sahifani yangilang."}
    result, session = _client_run(pending["session"], tglogin.export_token)
    return 200, _finish(store, result, session)


def password(pw: str) -> tuple[int, dict]:
    store = _store()
    pending = (store.get(PENDING_KEY) or {}) if store else {}
    if not pending.get("session"):
        return 409, {"status": "error", "error": "Kirish boshlanmagan — sahifani yangilang."}
    result, session = _client_run(pending["session"], lambda c, _i, _h: tglogin.check_password(c, pw))
    return 200, _finish(store, result, session)


PAGE = """<!doctype html><html lang="uz"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Telegram'ga ulash</title>
<style>
:root{--bg:#f4f6f9;--card:#fff;--fg:#17202b;--muted:#5e6b7a;--line:#dfe5ec;--accent:#2b7bd6;--good:#1f8a5b;--bad:#c8463b}
@media (prefers-color-scheme:dark){:root{--bg:#11161d;--card:#18202a;--fg:#e6ebf1;--muted:#93a1b1;--line:#28323e;--accent:#5ea4f0;--good:#4cc38a;--bad:#ef7a6f}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}
main{max-width:520px;margin:0 auto;padding:32px 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px}
h1{font-size:22px;margin:0 0 12px}ol{padding-left:20px}#qr{background:#fff;padding:12px;border-radius:8px;width:max-content;margin:16px auto}
#status{font-weight:600}.ok{color:var(--good)}.bad{color:var(--bad)}.muted{color:var(--muted);font-size:14px}
input,button{font:inherit;padding:10px 12px;border-radius:8px;border:1px solid var(--line)}button{background:var(--accent);color:#fff;border:0;cursor:pointer}
</style></head><body><main><div class="card">
<h1>Saytni Telegram'ga ulash</h1>
<ol><li>Telefoningizda Telegram → <b>Sozlamalar</b> → <b>Qurilmalar</b> → <b>Qurilmani ulash</b>.</li>
<li>Pastdagi QR kodni skanerlang (kod har ~30 soniyada yangilanadi).</li>
<li>Ikki bosqichli parol yoqilgan bo'lsa, shu sahifada so'raladi.</li></ol>
<div id="qr"></div>
<p id="status">QR kodni skanerlang…</p>
<form id="pw" hidden><p>Ikki bosqichli parolni kiriting (u faqat Telegram'ga yuboriladi):</p>
<input type="password" id="pwv" autocomplete="current-password" required> <button>Tasdiqlash</button></form>
<p class="muted">Bu sahifa saytga alohida qurilma ("Junior Telegram dashboard") sifatida kirish beradi.
Uni Telegram → Qurilmalar'da istalgan vaqt tugatishingiz mumkin.</p>
</div></main>
<script src="https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js"></script>
<script>
var KEY=__KEY__, url=__URL__, qr=new QRCode(document.getElementById('qr'),{text:url,width:240,height:240});
var st=document.getElementById('status'), form=document.getElementById('pw'), done=false;
function show(d){
  if(d.status==='waiting'){ if(d.url&&d.url!==url){url=d.url;qr.makeCode(url);} }
  else if(d.status==='password'){ form.hidden=false; st.textContent=d.error||'QR skanerlandi. Endi parolni kiriting.'; st.className=d.error?'bad':''; }
  else if(d.status==='ok'){ done=true; form.hidden=true; document.getElementById('qr').hidden=true;
    st.innerHTML='Tayyor ✓ Ulangan akkaunt: '+String(d.user).replace(/[<>&]/g,'')+'. Endi <a href="/?refresh='+Date.now()+'">dashboardni oching</a>.'; st.className='ok'; }
  else { st.textContent=d.error||'Xato. Sahifani yangilang.'; st.className='bad'; }
}
// Navbatdagi so'rov faqat oldingisi tugagach: bitta kalit bir vaqtda ikki joydan ishlatilmasin.
function poll(){ if(done||!form.hidden)return; fetch('/api/tglogin?step=check&key='+encodeURIComponent(KEY),{cache:'no-store'})
  .then(function(r){return r.json();}).then(show).catch(function(){}).then(function(){setTimeout(poll,3000);}); }
setTimeout(poll,3000);
form.addEventListener('submit',function(e){e.preventDefault(); st.textContent='Tekshirilmoqda…';
  fetch('/api/tglogin',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({key:KEY,password:document.getElementById('pwv').value})})
  .then(function(r){return r.json();}).then(show);});
</script></body></html>"""


def page(key: str, url: str) -> str:
    return PAGE.replace("__KEY__", json.dumps(key)).replace("__URL__", json.dumps(url))


def _error_html(msg: str) -> str:
    return (f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
            f"<p style='font:16px system-ui;padding:24px'>{html.escape(msg)}</p>")


class handler(BaseHTTPRequestHandler):  # Vercel shu nomni qidiradi
    def log_request(self, code="-", size="-"):
        # Havoladagi maxfiy kalitlar (key, open) jurnalga tushmasin: faqat yo'l yoziladi.
        self.log_message('"%s %s" %s', self.command, self.path.split("?")[0], str(getattr(code, "value", code)))

    def _send(self, status: int, body: str, ctype: str) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        key = (q.get("key") or [""])[0]
        if not _authorized(key):
            self._send(403, _error_html("Ruxsat yo'q."), "text/html; charset=utf-8")
            return
        try:
            if (q.get("step") or [""])[0] == "check":
                status, res = check()
                self._send(status, json.dumps(res, ensure_ascii=False), "application/json; charset=utf-8")
                return
            status, res = start()
        except Exception as exc:  # noqa: BLE001
            print(f"[tglogin] xato: {type(exc).__name__}: {exc}", flush=True)
            res, status = {"status": "error", "error": f"Telegram bilan bog'lanib bo'lmadi: {type(exc).__name__}"}, 502
            if (q.get("step") or [""])[0] == "check":
                self._send(status, json.dumps(res, ensure_ascii=False), "application/json; charset=utf-8")
                return
        if res.get("status") != "waiting":
            self._send(status, _error_html(res.get("error") or "Kirishni boshlab bo'lmadi."), "text/html; charset=utf-8")
            return
        self._send(200, page(key, res["url"]), "text/html; charset=utf-8")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(min(length, 4096)).decode("utf-8") or "{}")
        except ValueError:
            data = {}
        if not _authorized(data.get("key")):
            self._send(403, json.dumps({"status": "error", "error": "Ruxsat yo'q."}), "application/json; charset=utf-8")
            return
        try:
            status, res = password(str(data.get("password") or ""))
        except Exception as exc:  # noqa: BLE001
            print(f"[tglogin] parol xatosi: {type(exc).__name__}", flush=True)
            status, res = 502, {"status": "error", "error": f"Telegram bilan bog'lanib bo'lmadi: {type(exc).__name__}"}
        self._send(status, json.dumps(res, ensure_ascii=False), "application/json; charset=utf-8")
