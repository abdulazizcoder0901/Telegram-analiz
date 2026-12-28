"""Vercel funksiyasi: kunlik hisobot boti.

    GET  /api/report                         → hisobotni yuborish (Vercel cron, Authorization: Bearer <CRON_SECRET>)
    GET  /api/report?key=<LOGIN_KEY>         → botni ulash sahifasi
    GET  /api/report?key=<LOGIN_KEY>&step=status
    GET  /api/report?key=<LOGIN_KEY>&step=hook   → webhook'ni yangilash, bot kanalda adminligini tekshirish
    POST /api/report {"key", "token"}        → bot tokenini saqlash va ulash
    POST /api/report {"key", "action": "send"} → hisobotni hozir yuborish
"""

from __future__ import annotations

import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from telegram_analiz import daily, history  # noqa: E402


def _store():
    base = history.store_from_env()
    return history.JSONStore(base) if base else None


def _secret_ok(name: str, given: str) -> bool:
    expected = os.environ.get(name) or ""
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


PAGE = """<!doctype html><html lang="uz"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Kunlik hisobot boti</title>
<style>
:root{--bg:#f4f6f9;--card:#fff;--fg:#17202b;--muted:#5e6b7a;--line:#dfe5ec;--accent:#2b7bd6;--good:#1f8a5b;--bad:#c8463b}
@media (prefers-color-scheme:dark){:root{--bg:#11161d;--card:#18202a;--fg:#e6ebf1;--muted:#93a1b1;--line:#28323e;--accent:#2b7bd6;--good:#4cc38a;--bad:#ef7a6f}}
[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}
main{max-width:560px;margin:0 auto;padding:32px 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px;margin-bottom:16px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:0 0 8px}ol{padding-left:20px;margin:8px 0 16px}
label{display:block;font-weight:600;margin-bottom:6px}
input{font:inherit;width:100%;box-sizing:border-box;padding:10px 12px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)}
button,.btn{display:inline-block;font:inherit;margin-top:12px;padding:10px 16px;border-radius:8px;border:0;background:var(--accent);color:#fff;cursor:pointer;text-decoration:none}
.muted{color:var(--muted);font-size:14px}.ok{color:var(--good)}.bad{color:var(--bad)}
</style></head><body><main>
<h1>Kunlik hisobot boti</h1><p class="muted">Har kuni ertalab soat 9 bilan 10 orasida kechagi kun natijasi Telegram'ingizga keladi.</p>
<div class="card"><h2>1. Botni ulash</h2>
<ol><li>Telegram'da <a href="https://t.me/BotFather" target="_blank" rel="noopener">@BotFather</a> ni oching va <b>/newbot</b> yozing.</li>
<li>Nom bering, masalan <b>Junior hisobot</b>. Keyin <b>bot</b> bilan tugaydigan username yozing.</li>
<li>BotFather bergan tokenni nusxalab, shu yerga qo'ying.</li></ol>
<form id="f"><label for="t">Bot tokeni</label><input id="t" type="password" autocomplete="off" required>
<button>Ulash</button></form><p id="m1" role="status"></p></div>
<div class="card" id="c2" hidden><h2>2. O'zingizni qabul qiluvchi qiling</h2>
<p>Tugmani bosing, Telegram ochiladi. U yerda <b>Start</b> ni bosing.</p>
<a class="btn" id="l" target="_blank" rel="noopener">Botni ochish</a><p id="m2" role="status"></p>
<button id="s" type="button" hidden>Hisobotni hozir yuborish</button></div>
</main><script>
var KEY=__KEY__,$=function(i){return document.getElementById(i);};
function msg(e,t,c){e.textContent=t;e.className=c||'';}
function post(b){b.key=KEY;return fetch('/api/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})
  .then(function(r){return r.json();});}
function show(d){ if(!d.bot)return; $('c2').hidden=false; $('l').href=d.link; msg($('m1'),'Ulandi: @'+d.bot,'ok');
  if(d.chats){msg($('m2'),'Tayyor ✓ Qabul qiluvchilar: '+d.chats,'ok');$('s').hidden=false;}
  else{msg($('m2'),'Start bosilishini kutyapman…');setTimeout(poll,3000);} }
function poll(){fetch('/api/report?step=status&key='+encodeURIComponent(KEY),{cache:'no-store'})
  .then(function(r){return r.json();}).then(show).catch(function(){setTimeout(poll,5000);});}
$('f').addEventListener('submit',function(e){e.preventDefault();msg($('m1'),'Tekshirilmoqda…');
  post({token:$('t').value}).then(function(d){if(d.error){msg($('m1'),d.error,'bad');}else{$('t').value='';show(d);}})
  .catch(function(){msg($('m1'),"Ulanib bo'lmadi. Qayta urinib ko'ring.",'bad');});});
$('s').addEventListener('click',function(){msg($('m2'),'Yuborilmoqda…');post({action:'send'}).then(function(d){
  if(d.sent)msg($('m2'),'Yuborildi ✓','ok');else msg($('m2'),d.error||d.reason||(d.errors||[]).join(', '),'bad');})
  .catch(function(){msg($('m2'),"Yuborib bo'lmadi. Qayta urinib ko'ring.",'bad');});});
poll();
</script></body></html>"""


def handle_get(query: dict, authorization: str = "") -> tuple[int, dict | str]:
    key = (query.get("key") or [""])[0]
    cron = _secret_ok("CRON_SECRET", authorization.removeprefix("Bearer "))
    step = (query.get("step") or [""])[0]
    if not cron and not _secret_ok("LOGIN_KEY", key):
        return 403, {"error": "Ruxsat yo'q."}
    if not cron and step not in ("status", "hook"):
        return 200, PAGE.replace("__KEY__", json.dumps(key).replace("<", "\\u003c"))
    store = _store()
    if not store:
        return 503, {"error": "Baza (Upstash) ulanmagan."}
    if not cron:
        return 200, daily.refresh_hook(store) if step == "hook" else daily.status(store)
    result = daily.send_report(store, once=True)
    print("[report]", json.dumps(result, ensure_ascii=False), flush=True)
    return (502 if result.get("errors") and not result["sent"] else 200), result


def handle_post(body: bytes) -> tuple[int, dict]:
    try:
        data = json.loads(body.decode("utf-8") or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not _secret_ok("LOGIN_KEY", str(data.get("key") or "")):
        return 403, {"error": "Ruxsat yo'q."}
    store = _store()
    if not store:
        return 503, {"error": "Baza (Upstash) ulanmagan."}
    if data.get("action") == "send":
        return 200, daily.send_report(store)
    try:
        return 200, daily.connect(store, str(data.get("token") or ""))
    except daily.ReportError as exc:
        return 400, {"error": str(exc)}


class handler(BaseHTTPRequestHandler):  # Vercel shu nomni qidiradi
    def log_request(self, code="-", size="-"):
        # Havoladagi maxfiy kalitlar (key, open) jurnalga tushmasin: faqat yo'l yoziladi.
        self.log_message('"%s %s" %s', self.command, self.path.split("?")[0], str(getattr(code, "value", code)))

    def _reply(self, status: int, payload: dict | str) -> None:
        page = isinstance(payload, str)
        data = (payload if page else json.dumps(payload, ensure_ascii=False)).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ("text/html" if page else "application/json") + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _safe(self, call) -> None:
        try:
            self._reply(*call())
        except Exception as exc:  # noqa: BLE001
            print(f"[report] xato: {type(exc).__name__}", flush=True)  # matnda token bo'lishi mumkin
            self._reply(502, {"error": f"Xato: {type(exc).__name__}. Birozdan keyin qayta urinib ko'ring."})

    def do_GET(self):
        self._safe(lambda: handle_get(parse_qs(urlparse(self.path).query), self.headers.get("Authorization") or ""))

    def do_POST(self):
        length = min(int(self.headers.get("Content-Length") or 0), 4096)
        body = self.rfile.read(length)
        self._safe(lambda: handle_post(body))
