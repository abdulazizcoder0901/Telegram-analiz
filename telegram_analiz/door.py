""""Kanal jonli" bloki: kim kanalga kirgani va kim chiqib ketgani (Telegram jurnali, oxirgi 24 soat).

Uch sahna bor: eshik (shu fayl), daraxt va xona (``scenes.py``).

Sayt hammaga ochiq, shuning uchun obunachilar ismi faqat egasining brauzerida ko'rinadi: u maxsus havolani bir
marta ochadi (``/api/door?open=<kalit>``) va brauzer eslab qoladi. Qolganlar "Yangi obunachi" ko'radi.
Ismlar bazada alohida kalitda 48 soat turadi va umumiy ma'lumotga qo'shilmaydi.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from . import scenes
from .history import storage_name

COOKIE = "jr_names"
KEEP = 200  # ro'yxatga yuboriladigan oxirgi hodisalar (sutkada odatda 140 ga yaqin)
TTL = 48 * 3600
HOURS = 24  # sahnalar shu oraliqni ko'rsatadi
WINDOWS = (24, 12, 1)  # ro'yxat va hisob uchun tanlov, soatda


def storage_key(channel: str) -> str:
    return f"tg:{storage_name(channel)}:door"


def names_token(login_key: str) -> str:
    """Ism ko'rish kaliti. LOGIN_KEY'dan yasaladi, lekin undan LOGIN_KEY'ni bilib bo'lmaydi."""
    return hmac.new(login_key.encode(), b"door-names-v1", hashlib.sha256).hexdigest()[:40] if login_key else ""


def allowed(given: str | None, login_key: str | None) -> bool:
    token = names_token(login_key or "")
    return bool(token) and hmac.compare_digest((given or "").encode(), token.encode())


def pop_names(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Jurnal hodisalaridan ismlarni ajratib oladi: ``raw`` da faqat xeshlar qoladi."""
    events = []
    for e in (raw or {}).get("member_events") or []:
        events.append({"t": e["t"], "at": e["at"], "n": e.pop("n", None)})
    events.sort(key=lambda e: e["at"], reverse=True)
    return {"until": datetime.now(timezone.utc).isoformat(timespec="seconds"), "events": events}


def save(store: Any, channel: str, data: dict[str, Any]) -> None:
    store.store._command("SET", storage_key(channel), json.dumps(data, ensure_ascii=False), "EX", str(TTL))


def feed_key(channel: str) -> str:
    return f"tg:{storage_name(channel)}:door_feed"


def push(store: Any, channel: str, event: dict[str, Any]) -> None:
    """Botdan kelgan hodisa: {"t": join|leave, "at", "n"} yoki bot admin bo'lgani/olingani {"t": on|off, "at"}."""
    key = feed_key(channel)
    store.store._command("LPUSH", key, json.dumps(event, ensure_ascii=False))
    store.store._command("LTRIM", key, "0", "499")


def load_feed(store: Any, channel: str) -> tuple[list[dict[str, Any]], bool]:
    """Bot yuborgan hodisalar va botning kanalda ishlab turgani."""
    items = [json.loads(x) for x in store.store._command("LRANGE", feed_key(channel), "0", "-1") or []]
    state = next((e["t"] for e in items if e["t"] in ("on", "off")), None)
    events = [e for e in items if e["t"] in ("join", "leave")]
    return events, state == "on" or (state is None and bool(events))


def public_view(data: dict[str, Any] | None, with_names: bool, feed: list[dict[str, Any]] | None = None,
                live: bool = False, now: datetime | None = None) -> dict[str, Any]:
    """Oxirgi 24 soat. Jurnal o'qilgan vaqtgacha jurnal, undan keyin bot yuborgan hodisalar olinadi."""
    now = now or datetime.now(timezone.utc)

    def ago(hours: int) -> str:
        return (now - timedelta(hours=hours)).isoformat(timespec="seconds")

    since = ago(HOURS)
    until = (data or {}).get("until") or max((e["at"] for e in (data or {}).get("events") or []), default="")
    events = list((data or {}).get("events") or []) + [e for e in feed or [] if e["at"] > until]
    events = sorted((e for e in events if e["at"] >= since), key=lambda e: e["at"], reverse=True)
    return {"live": live, "ready": bool(data or feed), "names": with_names,
            "joined": sum(e["t"] == "join" for e in events), "left": sum(e["t"] == "leave" for e in events),
            "windows": {str(h): [sum(e["t"] == t and e["at"] >= ago(h) for e in events) for t in ("join", "leave")]
                        for h in WINDOWS},
            "events": [{"t": e["t"], "at": e["at"], "n": e.get("n") if with_names else None} for e in events[:KEEP]]}


def _person() -> str:
    """Yuradigan odamcha. Kiyim va soch rangi CSS o'zgaruvchilaridan keladi."""
    return """<svg class="ps" viewBox="0 0 80 140" width="80" height="140" aria-hidden="true">
<ellipse cx="40" cy="136" rx="22" ry="3.5" fill="#000" opacity=".28"/>
<g class="ps-up"><g class="ps-l ps-l1"><path d="M36 88L34 128" stroke="var(--pt)" stroke-width="11" stroke-linecap="round"/><path d="M33 131h10" stroke="var(--sh)" stroke-width="8" stroke-linecap="round"/></g>
<g class="ps-l ps-l2"><path d="M44 88L46 128" stroke="var(--pt)" stroke-width="11" stroke-linecap="round"/><path d="M45 131h10" stroke="var(--sh)" stroke-width="8" stroke-linecap="round"/></g>
<g class="ps-a ps-a1"><path d="M29 56L24 84" stroke="var(--s2)" stroke-width="9" stroke-linecap="round"/><circle cx="23.5" cy="88" r="4.8" fill="var(--sk)"/></g>
<rect x="25" y="47" width="30" height="46" rx="13" fill="var(--s1)"/><path d="M40 47v16" stroke="var(--s2)" stroke-width="2" stroke-linecap="round"/>
<g class="ps-a ps-a2"><path d="M51 56L56 84" stroke="var(--s2)" stroke-width="9" stroke-linecap="round"/><circle cx="56.5" cy="88" r="4.8" fill="var(--sk)"/>
<g class="ps-bag"><path d="M52 92v-4h9v4" fill="none" stroke="#6b4a2b" stroke-width="2.5"/><rect x="44" y="92" width="25" height="19" rx="4" fill="#a8713c"/><path d="M44 100h25" stroke="#7d5128" stroke-width="2"/></g></g>
<rect x="36" y="38" width="8" height="12" rx="4" fill="var(--sk)"/><circle cx="40" cy="26" r="16" fill="var(--sk)"/>
<path class="ps-h1" d="M23 27C21 9 32 5 41 6c12 0 18 9 16 20-4-2-6-6-7-10-7 5-17 6-22 5-2 2-3 4-5 6Z" fill="var(--hr)"/>
<path class="ps-h2" d="M22 44C18 20 25 6 40 6s22 14 18 38c-3 2-6 2-8 0 3-9 3-18 0-26-7 5-14 6-20 5-2 7-2 14 0 21-2 2-5 2-8 0Z" fill="var(--hr)"/>
<circle cx="37" cy="28" r="1.9" fill="#2a1c14"/><circle cx="47" cy="28" r="1.9" fill="#2a1c14"/>
<path class="ps-m1" d="M37 34q5 5 10 0" fill="none" stroke="#2a1c14" stroke-width="2" stroke-linecap="round"/><path class="ps-m2" d="M38 36q4-3.500 8 0" fill="none" stroke="#2a1c14" stroke-width="2" stroke-linecap="round"/></g></svg>"""


TABS = (("door", "Eshik", "M3.5 14V2.5h8V14M2 14h12M9 8.2v.1"), ("tree", "Daraxt", "M8 14V8M8 2.2a3.9 3.9 0 0 1 2.6 6.6H5.4A3.9 3.9 0 0 1 8 2.2zM5 14h6"),
        ("room", "Xona", "M2 3h12v4.5H2zM5 10.5v2.5M8 10.5V14M11 10.5v2.5"))


def render(base: dict[str, Any] | None = None) -> str:
    """Sahnalar bloki. Hodisalar brauzerda /api/door dan olinadi (sahifa keshiga ismlar tushmaydi).

    ``base`` — {"net", "goal", "at", "posts"}: oy boshidan sof o'sish, "to'liq daraxt" uchun kerak bo'lgan o'sish,
    shu son olingan vaqt va 3–10 kunlik postlar ko'rilishining oldingi 30 kunga nisbati.
    """
    base = base or {}
    data = "".join(f" data-{k}='{'' if base.get(k) is None else base[k]}'" for k in ("net", "goal", "at", "posts"))
    tabs = "".join(
        f"<button type='button' data-m='{k}' aria-pressed='{'true' if k == 'door' else 'false'}'><svg viewBox='0 0 16 16' width='15' height='15' "
        f"fill='none' stroke='currentColor' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
        f"<path d='{d}'/></svg>{label}</button>" for k, label, d in TABS)
    wins = "".join(f"<button type='button' data-h='{h}' aria-pressed='{'true' if h == HOURS else 'false'}'>{h} soat</button>"
                   for h in WINDOWS)
    return (f"<div class='card door' id='door'{data}><div class='cx-h'><h2>Kim kirdi, kim chiqdi</h2>"
            f"<div class='seg dr-tabs' role='group' aria-label='Animatsiya turi'>{tabs}</div>"
            f"<div class='dr-side'><div class='dr-sum' aria-live='off'></div>"
            f"<div class='seg dr-win' role='group' aria-label=\"Qancha vaqt ko'rsatilsin\">{wins}</div></div></div><div class='dr-body'><div>"
            "<div class='dr-scene' role='img' aria-label='Obunachilar kirib-chiqayotgan sahna'>"
            "<div class='dr-sign'>Junior IT</div><div class='dr-lamp'></div>"
            "<div class='dr-frame'><div class='dr-out'></div><div class='dr-leaf'><i></i><b></b></div></div>"
            "<div class='dr-light'></div><div class='dr-rug'></div>"
            "<div class='dr-plant'><svg viewBox='0 0 60 90' width='60' height='90' aria-hidden='true'>"
            "<path d='M30 62C28 40 14 34 8 20c14 2 21 14 23 28C32 30 38 14 50 8c2 18-10 30-17 54Z' fill='var(--dr-leafc)'/>"
            "<path d='M17 60h27l-4 26H21Z' fill='var(--dr-pot)'/></svg></div>"
            f"<div class='dr-p' hidden><div class='dr-tag'><b></b><span></span></div>{_person()}</div>"
            f"{scenes.tree()}{scenes.room()}<div class='sc-chip'><b></b><span></span></div></div>"
            "<p class='dr-msg'>Yuklanmoqda…</p></div>"
            "<ol class='dr-list' aria-label=\"So'nggi harakatlar\"></ol></div>"
            "<p class='muted note dr-note'></p></div>" + scenes.SCRIPT + SCRIPT)


CSS = """
.dr-live{display:inline-flex;align-items:center;gap:6px;margin-right:12px;color:var(--fg);font-weight:600}
.dr-live::before{content:"";width:8px;height:8px;border-radius:50%;background:#2fbf7f;animation:dr-pulse 2s infinite}
@keyframes dr-pulse{0%{box-shadow:0 0 0 0 #2fbf7f88}70%,100%{box-shadow:0 0 0 8px #2fbf7f00}}
@media (prefers-reduced-motion:reduce){.dr-live::before{animation:none}}
.dr-list[hidden]{display:none}
.dr-side{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap}.dr-none{padding:10px 9px;color:var(--muted);font-size:14px}
.door{--dr-w1:#dfe9f6;--dr-w2:#c6d6ea;--dr-f1:#b58d63;--dr-f2:#9a744d;--dr-leafc:#3f9a68;--dr-pot:#d9773a;--dr-wood:#8a5a34;--dr-wood2:#74492a;--dr-trim:#fff}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .door{--dr-w1:#1c2b45;--dr-w2:#142036;--dr-f1:#3b2c26;--dr-f2:#2a1f1c;--dr-leafc:#2f7d57;--dr-pot:#c2632c;--dr-wood:#8f5b33;--dr-wood2:#6d4325;--dr-trim:#35496b}}
:root[data-theme="dark"] .door{--dr-w1:#1c2b45;--dr-w2:#142036;--dr-f1:#3b2c26;--dr-f2:#2a1f1c;--dr-leafc:#2f7d57;--dr-pot:#c2632c;--dr-wood:#8f5b33;--dr-wood2:#6d4325;--dr-trim:#35496b}
.dr-body{display:grid;grid-template-columns:minmax(0,1.75fr) minmax(230px,1fr);gap:18px}
.dr-sum{font-size:14px;color:var(--muted)}.dr-sum b{font-family:var(--font-num);color:var(--fg);font-weight:600}.dr-sum b.up{color:var(--good)}.dr-sum b.down{color:var(--bad)}
.dr-scene{position:relative;height:290px;border-radius:14px;overflow:hidden;background:linear-gradient(var(--dr-w1),var(--dr-w2) 76%,var(--dr-f1) 76%,var(--dr-f2));isolation:isolate}
.dr-scene::before{content:"";position:absolute;inset:auto 0 24%;height:7px;background:var(--dr-trim);opacity:.55}
.dr-lamp{position:absolute;top:0;left:62%;width:2px;height:34px;background:var(--dr-trim)}
.dr-lamp::before{content:"";position:absolute;top:32px;left:-17px;width:36px;height:18px;border-radius:18px 18px 4px 4px;background:var(--hot)}
.dr-lamp::after{content:"";position:absolute;top:49px;left:-159px;width:320px;height:230px;background:radial-gradient(ellipse 62% 100% at 50% 0,color-mix(in srgb,var(--hot) 36%,transparent),transparent);clip-path:polygon(45% 0,55% 0,100% 100%,0 100%)}
.dr-sign{position:absolute;top:18px;left:calc(20% + 54px);transform:translateX(-50%);z-index:1;font:700 14px var(--font-body);padding:3px 12px;border-radius:8px;border:1.5px solid var(--hot);color:var(--hot-ink);background:color-mix(in srgb,var(--hot) 14%,transparent);white-space:nowrap}
.dr-frame{position:absolute;left:20%;bottom:24%;width:108px;height:172px;border:7px solid var(--dr-trim);border-bottom:0;border-radius:8px 8px 0 0;background:#0a1322}
.dr-out{position:absolute;inset:0;z-index:1;background:linear-gradient(#35558c,#7f86ad 55%,#e9a56a 84%,#5b4a4f 85%);transition:background .4s}
.dr-scene.out .dr-out{background:radial-gradient(circle at 70% 22%,#fff6 0 5px,transparent 6px),linear-gradient(#0d1830,#22345c 84%,#1b2233 85%)}
.dr-leaf{position:absolute;inset:0;z-index:3;transform-origin:0 50%;background:linear-gradient(90deg,var(--dr-wood),var(--dr-wood2));border-radius:2px 2px 0 0;transition:transform .65s cubic-bezier(.35,.05,.25,1)}
.dr-leaf{transform:perspective(620px) rotateY(0)}.dr-scene.open .dr-leaf{transform:perspective(620px) rotateY(-82deg)}
.dr-leaf::before,.dr-leaf::after{content:"";position:absolute;left:15px;right:15px;border:2px solid #0003;border-radius:5px;background:#ffffff12}
.dr-leaf::before{top:14px;height:58px}.dr-leaf::after{bottom:14px;height:62px}
.dr-leaf i{position:absolute;right:7px;top:83px;width:9px;height:9px;border-radius:50%;background:#ffd27a;z-index:1}
.dr-light{position:absolute;left:20%;bottom:0;width:240px;height:24%;transform-origin:0 0;background:linear-gradient(100deg,color-mix(in srgb,#ffc27d 60%,transparent),transparent 75%);clip-path:polygon(3% 0,44% 0,100% 100%,14% 100%);opacity:0;transition:opacity .5s}
.dr-scene.open .dr-light{opacity:.75}.dr-scene.open.out .dr-light{opacity:.18}
.dr-rug{position:absolute;left:52%;right:9%;bottom:5%;height:26px;border-radius:50%;background:color-mix(in srgb,var(--hot) 45%,var(--dr-f2));opacity:.6}
.dr-plant{position:absolute;left:4%;bottom:15%;z-index:1}
.dr-p{position:absolute;left:calc(20% + 54px);bottom:24%;width:80px;height:140px;margin-left:-40px;margin-bottom:-4px;z-index:2;transform-origin:50% 100%}
.dr-p .ps{display:block;overflow:visible}.dr-p.flip .ps{transform:scaleX(-1)}
.ps-bag,.ps-h2,.ps-m2{display:none}.dr-p.leave .ps-bag,.dr-p.long .ps-h2,.dr-p.leave .ps-m2{display:inline}.dr-p.long .ps-h1,.dr-p.leave .ps-m1{display:none}
.ps-l,.ps-a{transform-box:view-box}.ps-l{transform-origin:40px 88px}.ps-a1{transform-origin:29px 56px}.ps-a2{transform-origin:51px 56px}
.walk .ps-l1{animation:ps-w .62s ease-in-out infinite alternate}.walk .ps-l2{animation:ps-w .62s ease-in-out infinite alternate-reverse}
.walk .ps-a1{animation:ps-s .62s ease-in-out infinite alternate-reverse}.dr-p.join.walk .ps-a2{animation:ps-s .62s ease-in-out infinite alternate}
.walk .ps-up{animation:ps-b .31s ease-in-out infinite alternate}.wave .ps-a2{animation:ps-v .36s ease-in-out 5 alternate both}
@keyframes ps-w{from{transform:rotate(21deg)}to{transform:rotate(-21deg)}}@keyframes ps-s{from{transform:rotate(24deg)}to{transform:rotate(-24deg)}}
@keyframes ps-b{to{transform:translateY(-2.5px)}}@keyframes ps-v{from{transform:rotate(-122deg)}to{transform:rotate(-156deg)}}
.dr-tag{position:absolute;bottom:calc(100% + 6px);left:50%;transform:translateX(-50%) scale(.7);opacity:0;transform-origin:50% 100%;display:grid;padding:6px 12px;border-radius:11px;background:var(--pop);border:1px solid var(--line);box-shadow:0 10px 24px -10px #0009;text-align:center;white-space:nowrap;transition:opacity .25s,transform .3s cubic-bezier(.3,1.5,.5,1);font-size:12.5px;line-height:1.3}
.dr-tag b{font-size:15px;max-width:210px;overflow:hidden;text-overflow:ellipsis}.dr-tag span{color:var(--good);font-weight:600}.leave .dr-tag span{color:var(--bad)}
.dr-p.say{z-index:4}.dr-p.say .dr-tag{opacity:1;transform:translateX(-50%)}
.dr-msg{margin:10px 2px 0;min-height:21px;font-size:14px;font-weight:600;line-height:1.5}
.dr-list{list-style:none;margin:0;padding:0;height:320px;overflow-y:auto;scrollbar-width:thin;display:grid;align-content:start;gap:2px}
.dr-list button{display:grid;grid-template-columns:26px minmax(0,1fr) auto;gap:9px;align-items:center;width:100%;min-height:40px;padding:4px 9px;border:0;border-radius:10px;background:none;color:var(--fg);font:500 14px var(--font-body);text-align:left;cursor:pointer}
.dr-list button:hover{background:var(--well)}.dr-list button[aria-current=true]{background:var(--chip)}
.dr-list button:focus-visible{outline:2px solid var(--hot);outline-offset:-2px}
.dr-list i{width:26px;height:26px;border-radius:8px;display:grid;place-items:center;font:700 14px var(--font-num);color:var(--good);background:color-mix(in srgb,var(--good) 16%,transparent)}
.dr-list .leave i{color:var(--bad);background:color-mix(in srgb,var(--bad) 16%,transparent)}
.dr-list span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.dr-list time{font-size:12.5px;color:var(--muted);font-variant-numeric:tabular-nums}
.still .dr-p *{animation-play-state:paused!important}
@media (max-width:560px){.dr-side{width:100%;justify-content:space-between}.dr-win button{padding:0 8px}.dr-live{margin-right:8px}}
@media (max-width:760px){.dr-body{grid-template-columns:minmax(0,1fr)}.dr-list{height:176px}.dr-frame,.dr-light{left:10%}.dr-sign,.dr-p{left:calc(10% + 54px)}.dr-plant{left:auto;right:3%;opacity:.9}.dr-lamp{left:70%}}
@media (prefers-reduced-motion:reduce){.door *{animation:none!important;transition:none!important}}
""" + scenes.CSS

SCRIPT = r"""<script data-once>(function(){
var d=document.getElementById('door');if(!d)return;
var $=function(q){return d.querySelector(q);},scene=$('.dr-scene'),p=$('.dr-p'),list=$('.dr-list'),msg=$('.dr-msg'),
    MS=['yan','fev','mar','apr','may','iyun','iyul','avg','sen','okt','noy','dek'],calm=matchMedia('(prefers-reduced-motion:reduce)').matches,
    ev=[],btns=[],queue=[],timer=0,ready=false,busy=false,run=0,visible=false,anim=null,
    J=0,L=0,span=24,wins=null,mode='door',chip=$('.sc-chip'),sc={};
var LOOK=[['#3b82d6','#2f6bb3','#26364f'],['#e0803a','#bf6728','#2c3a55'],['#2f9e78','#247d5f','#3a3550'],['#8a63c9','#6f4dab','#26364f'],['#d4567a','#b04263','#32415c'],['#e3b23c','#bf9229','#2c3a55']],
    HAIR=['#2b1d16','#4a2f20','#15151c','#6b4327'],SKIN=['#f0c3a0','#e0a982','#c98d66'];
function hash(s){var h=7;for(var i=0;i<s.length;i++)h=(h*31+s.charCodeAt(i))>>>0;return h;}
function two(n){return ('0'+n).slice(-2);}
function when(iso,full){var t=new Date(iso),n=new Date(),h=two(t.getHours())+':'+two(t.getMinutes());
  return t.toDateString()===n.toDateString()&&!full?h:t.getDate()+'-'+MS[t.getMonth()]+' '+h;}
function name(e){return e.n||(e.t==='join'?'Yangi obunachi':'Obunachi');}
function wait(ms,id){return new Promise(function(ok,no){(function tick(left){
  if(id!==run)return no();if(left<=0)return ok();setTimeout(function(){tick(!visible||document.hidden?left:left-100);},Math.min(100,left));})(ms);});}
function go(from,to,ms,id,ease){
  if(calm){p.style.transform=to.transform||'';p.style.opacity=to.opacity==null?1:to.opacity;return Promise.resolve();}
  var a=anim=p.animate([from,to],{duration:ms,easing:ease||'linear',fill:'forwards'});
  if(!visible)a.pause();
  return a.finished.then(function(){if(id!==run)throw 0;});}
function T(x,y,s){return 'translate('+x+'px,'+y+'px) scale('+s+')';}
function seen(v){try{if(v)localStorage.setItem('door-seen',v);return localStorage.getItem('door-seen');}catch(e){return null;}}
function clamp(x){return Math.max(0,Math.min(1,x));}
// Sahnalar uchun hisob: saytdagi oxirgi son + undan keyin kirgan-chiqqanlar.
function state(){
  var q=d.dataset,known=q.net!=='',flow=(J-L)/Math.max(J+L,1),net=known?+q.net:J-L,goal=known?+q.goal:100,posts=q.posts===''?null:+q.posts,f=clamp(.5+flow*1.25);
  if(known)ev.forEach(function(e){if(q.at&&e.at>q.at)net+=e.t==='join'?1:-1;});
  return {known:known,net:net,goal:goal,level:clamp(net/goal),flow:flow,posts:posts,comfort:.65*f+.35*(posts===null?f:clamp(posts-.5))};}
var api={wait:wait,calm:calm,state:state,alive:function(){return visible&&!document.hidden;},
  say:function(e){chip.className='sc-chip on '+e.t;chip.querySelector('b').textContent=name(e);chip.querySelector('span').textContent=(e.t==='join'?'→ kirdi · ':'← chiqib ketdi · ')+when(e.at);},
  hush:function(){chip.classList.remove('on');}};
['tree','room'].forEach(function(k){sc[k]=JRS[k](d.querySelector('[data-s='+k+']'),api);});
sc.door={show:function(){},hide:function(){p.hidden=true;scene.classList.remove('open');},wake:function(){},base:function(){},play:doorPlay,
  text:function(){return 'Yangi odam kirsa yoki chiqsa, shu yerda ko\'rinadi. Oxirgisi: '+when(ev[0].at);}};
function choose(m,save){
  if(!sc[m])m='door';run++;busy=false;api.hush();sc[mode].hide();mode=m;scene.dataset.m=m;
  d.querySelectorAll('.sc').forEach(function(x){x.hidden=x.dataset.s!==m;});
  d.querySelectorAll('.dr-tabs button').forEach(function(b){b.setAttribute('aria-pressed',b.dataset.m===m);});
  if(save)try{localStorage.setItem('door-scene',m);}catch(e){}
  btns.forEach(function(b){b.setAttribute('aria-current','false');});
  sc[m].show();idle();note();sync();}
d.querySelectorAll('.dr-tabs button').forEach(function(b){b.addEventListener('click',function(){if(b.dataset.m!==mode)choose(b.dataset.m,true);});});
// Sahna o'zi aylanmaydi: faqat yangi kirgan va chiqqanlarni ko'rsatadi, keyin tinch turadi.
function next(){if(queue.length)return play(queue.shift());
  busy=false;scene.classList.remove('open');btns.forEach(function(b){b.setAttribute('aria-current','false');});idle();}
function idle(){if(ready)msg.textContent=ev.length||mode!=='door'?sc[mode].text(state()):'Oxirgi 24 soatda harakat qayd etilmagan';}
function play(e){
  busy=true;
  if(!seen()||e.at>seen())seen(e.at);
  var id=++run,i=ev.indexOf(e);
  btns.forEach(function(b,j){b.setAttribute('aria-current',j===i);});
  var b=btns[i];if(b&&!b.parentNode.hidden)list.scrollTo({top:b.offsetTop-list.offsetTop-list.clientHeight/2+20,behavior:calm?'auto':'smooth'});
  sc[mode].play(e,id).then(function(){return wait(400,id);}).then(next).catch(function(){});
}
function doorPlay(e,id){
  var join=e.t==='join',h=hash((e.n||'')+e.at),look=LOOK[h%LOOK.length];
  p.getAnimations().forEach(function(a){a.cancel();});
  ['--s1','--s2','--pt'].forEach(function(k,j){p.style.setProperty(k,look[j]);});
  p.style.setProperty('--hr',HAIR[(h>>>4)%HAIR.length]);p.style.setProperty('--sk',SKIN[(h>>>7)%SKIN.length]);p.style.setProperty('--sh','#1a1f2b');
  p.className='dr-p '+e.t+((h>>>9)%2?' long':'');
  p.querySelector('.dr-tag b').textContent=name(e);p.querySelector('.dr-tag span').textContent=(join?'→ kirdi · ':'← chiqib ketdi · ')+when(e.at);
  scene.classList.remove('open');scene.classList.toggle('out',!join);
  var W=scene.clientWidth;p.hidden=false;
  var door=T(0,0,.86),mid=Math.min(W*.66,W-120)-(p.offsetLeft+40),stage=T(mid,34,1.06),off=T(W-p.offsetLeft+30,34,1.06),
      open=function(v){scene.classList.toggle('open',v);},say=function(v){p.classList.toggle('say',v);},walk=function(v){p.classList.toggle('walk',v);};
  var seq;
  if(calm){open(true);seq=go({}, {transform:stage},0,id).then(function(){say(true);return wait(4500,id);});}
  else if(join){
    p.style.transform=door;p.style.opacity=1;
    seq=wait(350,id).then(function(){open(true);return wait(600,id);})
      .then(function(){walk(true);return go({transform:door},{transform:stage},1700,id);})
      .then(function(){walk(false);say(true);p.classList.add('wave');open(false);return wait(2400,id);})
      .then(function(){say(false);p.classList.remove('wave');walk(true);return go({transform:stage},{transform:off},1100,id);});
  }else{
    p.classList.add('flip');
    seq=(walk(true),go({transform:off},{transform:stage},1100,id))
      .then(function(){walk(false);say(true);return wait(1900,id);})
      .then(function(){open(true);return wait(500,id);})
      .then(function(){walk(true);return go({transform:stage},{transform:door},1700,id);})
      .then(function(){say(false);walk(false);open(false);return wait(750,id);});
  }
  return seq.then(function(){walk(false);p.hidden=true;});
}
function sync(){sc[mode].wake();if(anim&&anim.playState!=='finished'&&anim.playState!=='idle'){if(!visible)anim.pause();else anim.play();}
  if(visible&&!busy&&queue.length)next();}
function still(){d.classList.toggle('still',!api.alive());}
document.addEventListener('visibilitychange',function(){still();sync();});
new IntersectionObserver(function(x){visible=x[0].isIntersecting;still();sync();},{threshold:.2}).observe(scene);
// 24 / 12 / 1 soat: hisob va ro'yxat shu oraliqqa o'tadi. Sahnalar har doim 24 soat bo'yicha ishlaydi.
var SPANS=[].map.call(d.querySelectorAll('.dr-win button'),function(b){return +b.dataset.h;}),shown=0,none=document.createElement('li');none.className='dr-none';
try{var sp=+localStorage.getItem('door-span');if(SPANS.indexOf(sp)>=0)span=sp;}catch(e){}
function windowed(){
  if(!wins)return;
  var from=Date.now()-span*36e5,c=[0,0],s=$('.dr-sum b.up'),l=$('.dr-sum b.down');shown=0;
  ev.forEach(function(e,i){var on=span===24||Date.parse(e.at)>=from;btns[i].parentNode.hidden=!on;if(on){shown++;c[e.t==='join'?0:1]++;}});
  if(ev.length<J+L)c=wins[span]||c;
  s.textContent='+'+c[0];l.textContent='−'+c[1];
  d.querySelectorAll('.dr-win button').forEach(function(b){b.setAttribute('aria-pressed',+b.dataset.h===span);});
  none.textContent='Oxirgi '+span+' soatda hech kim kirmadi va chiqmadi';if(ev.length&&!shown)list.append(none);else none.remove();
  note();}
d.querySelectorAll('.dr-win button').forEach(function(b){b.addEventListener('click',function(){
  span=+b.dataset.h;try{localStorage.setItem('door-span',span);}catch(e){}list.scrollTop=0;windowed();});});
setInterval(function(){if(!document.hidden)windowed();},60000);
var names=false;
function note(){
  var t=mode==='tree'?"Daraxt oy boshidan sof o'sishni ko'rsatadi: odam qo'shilsa kattalashadi, ketsa kichrayadi. ":
    mode==='room'?"Harorat ramziy: oxirgi 24 soatdagi kirish-chiqish va 3–10 kunlik postlar ko'rilishining oldingi oyga nisbatidan chiqadi. ":shown?"Oxirgi "+span+" soatdagi "+shown+" ta harakat, eng yangisidan boshlab. ":'';
  $('.dr-note').textContent=t+(shown?"Ro'yxatdan birini bossangiz, o'sha odam ko'rsatiladi. "+(names?'Ismlar faqat shu brauzerda ko\'rinadi.':"Sayt ochiq bo'lgani uchun ismlar yashirilgan, ularni faqat kanal egasi ko'radi."):'');}
function key(e){return e.at+e.t+(e.n||'');}
// Yangi ro'yxatni ekranga chiqaradi va oldin ko'rilmagan hodisalarni qaytaradi.
function take(j){
  var old={},nu=[],top=list.scrollTop,on=btns.findIndex(function(b){return b.getAttribute('aria-current')==='true';}),cur=ev[on];
  var now={},used=new Set();(j.events||[]).forEach(function(e){now[key(e)]=1;});ev.forEach(function(e){old[key(e)]=e;});
  var gone=ev.filter(function(e){return !now[key(e)];});
  ev=(j.events||[]).map(function(e){var o=old[key(e)]||gone.find(function(x){return x.t===e.t&&!used.has(x)&&Math.abs(Date.parse(x.at)-Date.parse(e.at))<4000;});
    // Bot va jurnal bitta odamni 1–2 soniya farq bilan yozishi mumkin: u ikkinchi marta o'ynatilmaydi.
    if(o&&!used.has(o)){used.add(o);return o;}nu.push(e);return e;});
  var s=$('.dr-sum');s.textContent='';
  if(j.live){var lv=document.createElement('span');lv.className='dr-live';lv.textContent='Jonli';s.append(lv);}
  J=j.joined;L=j.left;wins=j.windows||{};
  [['up','+'+j.joined],['down','−'+j.left]].forEach(function(q,i){var b=document.createElement('b');b.className=q[0];b.textContent=q[1];
    if(i)s.append(' / ');s.append(b);});
  if(nu.length||btns.length!==ev.length){
    list.textContent='';btns=[];
    ev.forEach(function(e){var li=document.createElement('li'),b=document.createElement('button'),ic=document.createElement('i'),n=document.createElement('span'),t=document.createElement('time');
      b.type='button';b.className=e.t;ic.textContent=e.t==='join'?'+':'−';n.textContent=name(e);t.textContent=when(e.at);t.dateTime=e.at;
      b.setAttribute('aria-label',name(e)+(e.t==='join'?' kirdi, ':' chiqib ketdi, ')+when(e.at,true));b.setAttribute('aria-current',e===cur);
      b.append(ic,n,t);b.addEventListener('click',function(){queue=[];play(e);});li.append(b);list.append(li);btns.push(b);});
    list.scrollTop=top;}
  list.hidden=!ev.length;$('.dr-body').style.gridTemplateColumns=ev.length?'':'1fr';
  names=j.names;windowed();
  return nu;
}
function load(){return fetch('/api/door',{cache:'no-store',credentials:'same-origin'}).then(function(r){if(!r.ok)throw 0;socket=r.headers.get('X-Live')==='1';return r.json();});}
function pull(){return load().then(function(j){if(!j.ready)return;ready=true;var had=queue.length;take(j).reverse().forEach(function(e){queue.push(e);});queue=queue.slice(-10);
  if(!busy){sc[mode].base();idle();}if(queue.length>had)sync();if(j.live&&ev.length)JR.need(Date.parse(ev[0].at)/1000);});}
// Bot kanalga ulangan bo'lsa, yangi hodisalar bor-yo'qligi 15 soniyada bir so'raladi (sahifa ko'rinib turganda).
// Sayt Cloudflare Worker orqali ochilgan bo'lsa, so'rash o'rniga undan signal kutiladi; aloqa uzilsa, so'rashga qaytadi.
var socket=false,ws=null;
function later(){
  if(socket&&window.WebSocket&&!ws){var beat;
    ws=new WebSocket(location.origin.replace('http','ws')+'/live');
    ws.onopen=function(){clearTimeout(timer);pull().catch(function(){});beat=setInterval(function(){try{ws.send('ping');}catch(e){}},50000);};
    ws.onmessage=function(m){if(m.data==='new')pull().catch(function(){});};
    ws.onclose=function(){clearInterval(beat);setTimeout(function(){ws=null;later();},20000);};}
  if(ws&&ws.readyState===1)return;
  clearTimeout(timer);timer=setTimeout(function(){if(document.hidden)return later();pull().catch(function(){}).then(later);},15000);}
// "Yangilash" sahifani qayta ochmaydi: blok joyida qoladi, faqat yangi hisobni oladi.
d.addEventListener('base',function(){pull().catch(function(){});});
load().then(function(j){
  ready=j.ready;take(j);if(j.live)later();
  var m='door';try{m=localStorage.getItem('door-scene')||m;}catch(e){}
  // Shu brauzer oxirgi marta ko'rganidan keyingi harakatlar, eskisidan yangisiga (ko'pi bilan 10 ta).
  // Yangisi bo'lmasa, oxirgi 2 tasi: sahna har ochilganda o'zi o'ynaydi.
  var last=seen(),fresh=Math.max(ev.filter(function(e){return last&&e.at>last;}).length,Math.min(2,ev.length));
  queue=ev.slice(0,Math.min(fresh,10)).reverse();choose(m);
  if(!j.ready)msg.textContent="Harakatlar keyingi yangilanishdan keyin chiqadi";
}).catch(function(){msg.textContent="Harakatlarni yuklab bo'lmadi. Sahifani yangilang.";});
})();</script>"""
