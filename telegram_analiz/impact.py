"""Postlar natijasi: har post chiqqandan keyingi 24 soatda nechta odam kirdi, chiqdi va postga nechta lid keldi.

Kirgan-chiqqanlar obunachilar jurnalidan sanaladi. Jurnal ba'zi kunlarni to'liq qamramagan bo'lishi mumkin: shu kun
Telegram'ning kunlik soniga yaqin bo'lmasa, taxmin qilinmaydi, son o'rniga "—" chiqadi. Bu bog'liqlik, sabab isboti emas.
"""

from __future__ import annotations

import html
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any

from .analyzer import MEDIA_LABELS

HOURS = 24
COVERED = 0.85  # jurnal Telegram kunlik sonining kamida shuncha qismini ko'rgan bo'lsin
VISIBLE = 15
PHONE = 6  # telefonda bloklar uzunroq, shuning uchun kamroq
MONTHS = ["", "yan", "fev", "mar", "apr", "may", "iyun", "iyul", "avg", "sen", "okt", "noy", "dek"]


def _times(rows: dict[str, dict[str, Any]], key: str, tz: tzinfo) -> list[datetime]:
    out = []
    for row in rows.values():
        for at in row.get(key) or []:
            when = datetime.fromisoformat(at)
            out.append((when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(tz))
    return sorted(out)


def covered_days(joins: list[datetime], leaves: list[datetime], series: dict[date, dict[str, Any]], today: date) -> set[date]:
    """Jurnal to'liq yozilgan kunlar. Bugun Telegram hali son bermagan bo'lsa, kecha to'liq bo'lgani yetarli."""
    seen: dict[date, int] = {}
    for when in joins + leaves:
        seen[when.date()] = seen.get(when.date(), 0) + 1
    good = set()
    for day in sorted(set(seen) | {today}):
        row = series.get(day) or {}
        if row.get("joined") is None or row.get("left") is None:
            ok = day == today and day - timedelta(days=1) in good
        else:
            ok = seen.get(day, 0) >= COVERED * (row["joined"] + row["left"])
        if ok:
            good.add(day)
    return good


def compute(posts: list[Any], members: dict[str, dict[str, Any]] | None, series: dict[date, dict[str, Any]] | None,
            leads: dict[int, dict[str, Any]] | None, tz: tzinfo, now: datetime) -> list[dict[str, Any]]:
    """posts — loader.Message (sanalar ``tz`` bo'yicha); leads — post ID'si bo'yicha ``leads.summarize`` qatorlari."""
    now = now.astimezone(tz)
    joins, leaves = _times(members or {}, "j", tz), _times(members or {}, "l", tz)
    good = covered_days(joins, leaves, series or {}, now.date()) if members else set()
    out = []
    for m in sorted(posts, key=lambda m: (m.date, m.id), reverse=True):
        start = m.date.replace(tzinfo=tz)
        end = min(start + timedelta(hours=HOURS), now)
        days = {start.date() + timedelta(days=i) for i in range((end.date() - start.date()).days + 1)}
        known = end > start and days <= good

        def count(times: list[datetime]) -> int | None:
            return bisect_right(times, end) - bisect_left(times, start) if known else None

        lead = (leads or {}).get(m.id) or {}
        n = lead.get("leads", 0) if leads is not None else None
        out.append({"id": m.id, "date": m.date.isoformat(timespec="minutes"), "type": MEDIA_LABELS.get(m.media_type, m.media_type),
                    "views": m.views, "joined": count(joins), "left": count(leaves),
                    "partial": known and end < start + timedelta(hours=HOURS), "leads": n,
                    "per_100_views": round(100 * n / m.views, 1) if n is not None and m.views else None,
                    "text": " ".join((m.text or "").split())[:110], "link": m.link})
    return out


def render(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    esc = html.escape

    def num(v: Any) -> str:
        return f"{v:,}".replace(",", " ") if isinstance(v, int) else f"{v:g}"

    def cell(label: str, v: Any, sign: str = "", cls: str = "", tail: str = "") -> str:
        attrs = f"class='n' data-l=\"{label}\""
        if v is None:
            return f"<td {attrs} data-v=''>—</td>"
        shown = f"{sign if v else ''}{num(v)}"
        return f"<td {attrs} data-v='{v}'>" + (f"<b class='{cls}'>{shown}</b>" if cls and v else shown) + f"{tail}</td>"

    heads = [("Sana", "descending"), ("Turi", None), ("Ko'rish", "none"), ("Kirdi", "none"), ("Chiqdi", "none"),
             ("Lid", "none"), ("100 ko'rishga lid", "none"), ("Post", None)]
    head = "".join(f"<th aria-sort='{s}'><button type='button'>{esc(h)}</button></th>" if s else f"<th>{esc(h)}</th>" for h, s in heads)
    body = []
    for i, r in enumerate(rows):
        when = datetime.fromisoformat(r["date"])
        wait = " <small>hozircha</small>" if r["partial"] else ""
        text = esc(r["text"] or "Matnsiz post")
        link = f"<a href='{esc(r['link'], quote=True)}' target='_blank' rel='noopener'>{text}</a>" if r["link"] else text
        body.append(f"<tr{' hidden' if i >= VISIBLE else ''}><td data-v='{when.timestamp():.0f}'>{when.day}-{MONTHS[when.month]} "
                    f"{when:%H:%M}</td><td>{esc(str(r['type']))}</td>{cell("Ko'rish", r['views'])}{cell('Kirdi', r['joined'], '+', 'up', wait)}"
                    f"{cell('Chiqdi', r['left'], '−', 'down', wait)}{cell('Lid', r['leads'])}{cell('100 taga', r['per_100_views'])}<td>{link}</td></tr>")
    more = (f"<button type='button' class='im-more'{' hidden' if len(rows) <= VISIBLE else ''}>Yana {len(rows) - VISIBLE} ta postni ko'rsatish</button>"
            if len(rows) > PHONE else "")
    notes = ["Kirdi va Chiqdi: post chiqqandan keyingi 24 soatda kanalga kirgan va chiqqan odamlar. Bir kunda bir nechta post "
             "chiqsa, ularning 24 soati ustma-ust tushadi. Reklama ham odam olib keladi, shuning uchun bu sonlar faqat post tufayli emas."]
    if any(r["joined"] is None for r in rows):
        notes.append("\"—\" turgan kunlarda kirgan-chiqqanlar jurnali to'liq yozilmagan.")
    return ("<div class='card' id='impact'><h2>Postlar natijasi</h2><p class='muted note im-tip'>Ustun nomini bossangiz, "
            f"jadval shu ustun bo'yicha tartiblanadi.</p><div class='tw'><table><thead><tr>{head}</tr></thead>"
            f"<tbody>{''.join(body)}</tbody></table></div>{more}"
            + "".join(f"<p class='muted note'>{esc(n)}</p>" for n in notes) + "</div>" + SCRIPT)


CSS = """
#impact h2{margin-bottom:0}.im-tip{margin:4px 0 12px!important}#impact td{white-space:nowrap}#impact td:last-child{white-space:normal;min-width:260px}
#impact td b{font-weight:600}#impact td b.up{color:var(--good)}#impact td b.down{color:var(--bad)}#impact small{color:var(--muted)}
#impact th button{font:inherit;color:inherit;background:none;border:0;padding:6px 0;min-height:32px;cursor:pointer;text-align:left;letter-spacing:inherit;text-transform:inherit}
#impact th button::after{content:"↕";margin-left:5px;opacity:.45}#impact th[aria-sort=descending] button::after{content:"↓";opacity:1;color:var(--hot)}#impact th[aria-sort=ascending] button::after{content:"↑";opacity:1;color:var(--hot)}
#impact th button:focus-visible,.im-more:focus-visible{outline:2px solid var(--hot);outline-offset:2px}
#impact th{vertical-align:bottom}#impact th:not([aria-sort]){padding-bottom:16px}
@media (max-width:640px){#impact .tw{overflow:visible}#impact table,#impact tbody{display:block}#impact thead tr{display:flex;flex-wrap:wrap;gap:4px 14px}
#impact th{border:0;padding:0}#impact th:not([aria-sort]){display:none}#impact th button{min-height:36px}
#impact tbody tr{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:4px 8px;padding:14px 0;border-top:1px solid var(--line)}
#impact td{border:0;padding:0}#impact td:nth-child(1){grid-column:1/4;color:var(--muted);font-size:13px}#impact td:nth-child(2){grid-column:4/6;color:var(--muted);font-size:13px;text-align:right;white-space:normal}
#impact td:last-child{grid-column:1/-1;grid-row:2;min-width:0}#impact td.n{grid-row:3;margin-top:4px;font-family:var(--font-num);font-size:14px;white-space:normal}
#impact td.n::before{content:attr(data-l);display:block;font:500 11.5px var(--font-body);color:var(--muted)}#impact small{display:block;font:500 11px var(--font-body)}}
.im-more{font:600 14px var(--font-body);color:var(--fg);background:var(--well);border:1px solid var(--line);border-radius:10px;min-height:40px;padding:0 16px;margin-top:12px;cursor:pointer}.im-more:hover{background:var(--chip)}
"""

SCRIPT = r"""<script>(function(){
var c=document.getElementById('impact');if(!c)return;
// Tanlangan tartib va ochilgan ro'yxat 5 daqiqalik yangilanishdan keyin ham saqlanadi.
var st=window.jrImpact=window.jrImpact||{col:0,desc:true,all:false},tb=c.querySelector('tbody'),ths=[].slice.call(c.querySelectorAll('th')),more=c.querySelector('.im-more'),limit=matchMedia('(max-width:640px)').matches?PHONE:LIMIT;
function draw(){
  var rows=[].slice.call(tb.rows);
  function v(r){var x=r.cells[st.col].dataset.v;return x===''?null:+x;}
  rows.sort(function(a,b){var x=v(a),y=v(b);if(x===null||y===null)return (x===null)-(y===null)||b.cells[0].dataset.v-a.cells[0].dataset.v;
    return (st.desc?y-x:x-y)||b.cells[0].dataset.v-a.cells[0].dataset.v;});
  rows.forEach(function(r,i){r.hidden=!st.all&&i>=limit;tb.append(r);});
  ths.forEach(function(t,i){if(t.hasAttribute('aria-sort'))t.setAttribute('aria-sort',i!==st.col?'none':st.desc?'descending':'ascending');});
  if(more){more.hidden=st.all||rows.length<=limit;more.textContent='Yana '+(rows.length-limit)+" ta postni ko'rsatish";}}
ths.forEach(function(t,i){var b=t.querySelector('button');if(b)b.addEventListener('click',function(){st.desc=st.col===i?!st.desc:true;st.col=i;draw();});});
if(more)more.addEventListener('click',function(){st.all=true;draw();});
draw();
})();</script>""".replace("LIMIT", str(VISIBLE)).replace("PHONE", str(PHONE))
