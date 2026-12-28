"""Natijani konsol, HTML va JSON ko'rinishida chiqarish."""

from __future__ import annotations

import hashlib
import html
import json
from datetime import datetime
from typing import Any

from . import charts, door, impact, scenes
from .analyzer import WEEKDAYS


def _n(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:,.1f}".replace(",", " ")
    if isinstance(value, int):
        return f"{value:,}".replace(",", " ")
    return str(value)


# ---------------------------------------------------------------- konsol

def _bar(value: float, maximum: float, width: int = 30) -> str:
    if maximum <= 0:
        return ""
    return "█" * max(1 if value else 0, round(width * value / maximum))


def to_text(r: dict[str, Any], top_n: int = 10) -> str:
    out: list[str] = []
    add = out.append
    c, t = r["chat"], r["totals"]
    title = c["name"] + (f" (@{c['username']})" if c.get("username") else "")
    add("=" * 64)
    add(f" TELEGRAM TAHLIL: {title}")
    add("=" * 64)
    if c.get("description"):
        add(f"Tavsif: {c['description'][:300]}")
    if c.get("subscribers"):
        add(f"Obunachilar: {_n(c['subscribers'])}")
    if not t.get("messages"):
        add("Xabarlar topilmadi.")
        return "\n".join(out)

    add("")
    add("UMUMIY")
    add(f"  Xabarlar/postlar:      {_n(t['messages'])}")
    add(f"  Davr:                  {t['first_message'][:10]} — {t['last_message'][:10]} ({t['span_days']} kun)")
    add(f"  Faol kunlar:           {t['active_days']}  (kuniga o'rtacha {t['avg_per_day']})")
    add(f"  Eng faol kun:          {t['busiest_day']['date']} ({t['busiest_day']['messages']} ta)")
    add(f"  Eng uzun ketma-ketlik: {t['longest_streak']['days']} kun")
    add(f"  O'rtacha uzunlik:      {t['avg_length_chars']} belgi")
    add(f"  Havolali / forward:    {t['with_links']} / {t['forwarded']}")
    add(f"  Reaksiyalar jami:      {_n(t['reactions'])}")

    ch = r.get("channel")
    if ch:
        add("")
        add("KANAL KO'RSATKICHLARI")
        add(f"  Ko'rishlar jami:       {_n(ch['total_views'])}")
        add(f"  O'rtacha / mediana:    {_n(ch['avg_views'])} / {_n(ch['median_views'])}")
        add(f"  Maks / min:            {_n(ch['max_views'])} / {_n(ch['min_views'])}")
        if ch["err_pct"] is not None:
            add(f"  ERR (ko'rish/obunachi): {ch['err_pct']}%")
        add(f"  Reaksiya darajasi:     {ch['avg_reaction_rate_pct']}% ko'rishlardan")
        rec = ch.get("recent_30d") or {}
        if rec.get("posts"):
            add(f"  Oxirgi 30 kun:         {rec['posts']} post, o'rtacha {_n(rec['avg_views'])} ko'rish"
                + (f", ERR {rec['err_pct']}%" if rec.get("err_pct") is not None else ""))
        add(f"  Postlar oralig'i:      ~{ch['avg_hours_between_posts']} soat")
        if ch["best_hour"] is not None:
            add(f"  Eng yaxshi soat:       {ch['best_hour']:02d}:00")
        add("")
        add("  Post turi bo'yicha o'rtacha ko'rish:")
        mx = max((x["avg_views"] for x in ch["views_by_type"]), default=0)
        for row in ch["views_by_type"]:
            add(f"    {row['key'][:18]:<18} {row['posts']:>4} ta  {_n(row['avg_views']):>8}  {_bar(row['avg_views'], mx, 20)}")
        add("")
        add(f"  TOP-{min(top_n, len(ch['top_posts']))} post (ko'rish bo'yicha):")
        for p in ch["top_posts"][:top_n]:
            add(f"    {_n(p['views']):>8} 👁  {p['date'][:10]}  {p['text'][:60] or '[' + p['type'] + ']'}")
        if ch["recommendations"]:
            add("")
            add("TAVSIYALAR")
            for tip in ch["recommendations"]:
                add(f"  • {tip}")

    senders = r.get("senders", [])
    if len(senders) > 1:
        add("")
        add("MUALLIFLAR (imzo bo'yicha)" if ch else "ISHTIROKCHILAR")
        mx = senders[0]["messages"]
        for s in senders[:top_n]:
            add(f"  {s['name'][:20]:<20} {s['messages']:>6} ({s['share']:>4}%) {_bar(s['messages'], mx, 24)}")

    a = r["activity"]
    add("")
    add("SOATLAR BO'YICHA FAOLLIK")
    mx = max(a["by_hour"])
    for h, v in enumerate(a["by_hour"]):
        add(f"  {h:02d}:00 {v:>6} {_bar(v, mx)}")
    add("")
    add("HAFTA KUNLARI")
    mx = max(a["by_weekday"].values())
    for day, v in a["by_weekday"].items():
        add(f"  {day:<10} {v:>6} {_bar(v, mx)}")

    cn = r["content"]
    for key, label in [
        ("media", "KONTENT TURLARI"),
        ("top_words", "KO'P ISHLATILGAN SO'ZLAR"),
        ("top_hashtags", "HESHTEGLAR"),
        ("top_mentions", "ESLATMALAR (@)"),
        ("top_domains", "HAVOLA DOMENLARI"),
        ("top_emoji", "EMOJI"),
        ("top_reactions", "REAKSIYALAR"),
    ]:
        items = cn.get(key) or []
        if not items:
            continue
        add("")
        add(label)
        add("  " + ", ".join(f"{k} ({v})" for k, v in items[: top_n * (2 if key == 'top_words' else 1)]))

    rt = r.get("response_times") or {}
    if len(senders) > 1 and rt and not ch:
        add("")
        add("JAVOB TEZLIGI (mediana, daqiqa)")
        for name, v in list(rt.items())[:top_n]:
            add(f"  {name[:20]:<20} {v['median_min']:>7} daq  ({v['samples']} marta)")
    return "\n".join(out)


# ---------------------------------------------------------------- HTML

def _svg_heatmap(grid: list[list[int]]) -> str:
    mx = max(max(row) for row in grid) or 1
    cell, left, top = 22, 84, 18
    w, h = left + 24 * cell, top + 7 * cell + 4
    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart heat" role="img">']
    for hr in range(0, 24, 3):
        parts.append(f'<text x="{left + hr * cell + cell / 2}" y="12" class="lbl">{hr:02d}</text>')
    for d, row in enumerate(grid):
        parts.append(f'<text x="{left - 6}" y="{top + d * cell + 15}" class="lbl end">{WEEKDAYS[d]}</text>')
        for hr, v in enumerate(row):
            op = 0.06 + 0.94 * (v / mx)
            parts.append(
                f'<rect x="{left + hr * cell}" y="{top + d * cell}" width="{cell - 2}" height="{cell - 2}" '
                f'rx="4" data-t="{WEEKDAYS[d]}, {hr:02d}:00|{v}|post" style="fill-opacity:{op:.2f}"/>'
            )
    parts.append("</svg>")
    return "".join(parts)


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{c if str(c).startswith('<a ') else html.escape(_n(c))}</td>" for c in row) + "</tr>"
        for row in rows
    )
    return f'<div class="tw"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _chips(items: list[list[Any]]) -> str:
    return "".join(
        f'<span class="chip">{html.escape(str(k))} <b>{_n(v)}</b></span>' for k, v in items
    ) or '<span class="muted">—</span>'


def _post_rows(posts: list[dict[str, Any]]) -> list[list[Any]]:
    rows = []
    for p in posts:
        text = html.escape(p["text"] or f"[{p['type']}]")
        cell = f'<a href="{html.escape(p["link"])}" target="_blank" rel="noopener">{text}</a>' if p.get("link") else text
        rows.append([p["date"][:16].replace("T", " "), p["views"], p["reactions"], p["type"], cell])
    return rows


CSS = """
/* Layout: bir ustunli hisobot — avval KPI va tavsiyalar, keyin grafiklar, oxirida tafsilotlar. */
:root{--bg:#eef2f8;--card:#ffffff;--fg:#17202b;--muted:#586577;--line:#dae1ea;--accent:#2b7bd6;--on-accent:#ffffff;--chip:#e6eefa;--good:#1f8a5b;--bad:#c8463b;--warn:#96610f;
--hot:#d9691e;--hot-ink:#a84a0d;--on-hot:#ffffff;--hot-grad:linear-gradient(180deg,#c95d17,#b34e0f);--well:#e8edf5;--pop:#ffffff;--r:16px;--glow:radial-gradient(900px 420px at 88% -120px,#ffdcc099,transparent 70%),radial-gradient(900px 480px at 0 -80px,#cfe0fb99,transparent 70%);--lift:0 10px 28px -20px #1f355a66;
--font-body:"IBM Plex Sans",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;--font-num:"IBM Plex Mono",ui-monospace,SFMono-Regular,Menlo,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0a111d;--card:#131c2b;--fg:#e8edf5;--muted:#94a3b8;--line:#243148;--accent:#5ea4f0;--on-accent:#0b1420;--chip:#1c2c46;--good:#4cc38a;--bad:#ef7a6f;--warn:#e0a84a;--hot:#f39149;--hot-ink:#ffb27a;--on-hot:#211003;--hot-grad:linear-gradient(180deg,#f7a262,#e9803a);--well:#0d1522;--pop:#1a2538;--glow:radial-gradient(900px 460px at 90% -140px,#7a3d1a55,transparent 70%),radial-gradient(1000px 520px at 0 -100px,#1d4a8a55,transparent 70%);--lift:0 18px 40px -28px #000;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#0a111d;--card:#131c2b;--fg:#e8edf5;--muted:#94a3b8;--line:#243148;--accent:#5ea4f0;--on-accent:#0b1420;--chip:#1c2c46;--good:#4cc38a;--bad:#ef7a6f;--warn:#e0a84a;--hot:#f39149;--hot-ink:#ffb27a;--on-hot:#211003;--hot-grad:linear-gradient(180deg,#f7a262,#e9803a);--well:#0d1522;--pop:#1a2538;--glow:radial-gradient(900px 460px at 90% -140px,#7a3d1a55,transparent 70%),radial-gradient(1000px 520px at 0 -100px,#1d4a8a55,transparent 70%);--lift:0 18px 40px -28px #000;color-scheme:dark}
*{box-sizing:border-box}[hidden]{display:none!important}body{margin:0;background:var(--glow) no-repeat,var(--bg);color:var(--fg);font:15px/1.55 var(--font-body)}
main{max-width:1080px;margin:0 auto;padding-block:28px 64px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
h1{font-size:28px;line-height:1.2;margin:0 0 4px;text-wrap:balance}h2{font-size:16px;margin:0 0 12px;text-wrap:balance}
.muted{color:var(--muted)}.desc{white-space:pre-line;max-width:65ch}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:20px 0}
.kpi,.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:16px 18px;min-width:0;box-shadow:var(--lift)}
.kpi{transition:transform .18s,border-color .18s}@media (hover:hover){.kpi:hover{transform:translateY(-2px)}}
.kpi.t-up,.kpi.t-down,.kpi.t-lead,.kpi.t-acc{background:linear-gradient(150deg,color-mix(in srgb,var(--t) 20%,var(--card)),var(--card) 78%);border-color:color-mix(in srgb,var(--t) 34%,var(--line))}
.t-up{--t:var(--good)}.t-down{--t:var(--bad)}.t-lead{--t:var(--hot)}.t-acc{--t:var(--accent)}
.card{margin:16px 0}
.kpi .v{font:600 24px/1.2 var(--font-num);font-variant-numeric:tabular-nums;margin-top:4px}.kpi .k{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.chart{width:100%;height:auto;display:block}.chart rect{fill:var(--accent)}.chart .lbl{font-size:10px;fill:var(--muted);text-anchor:middle}
.note{font-size:13px;margin:8px 0 0}.chart .lbl.end{text-anchor:end}.heat{max-width:640px}.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:11px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.05em}
td:nth-child(2),td:nth-child(3){white-space:nowrap}.leads td:first-child{white-space:nowrap}
a{color:var(--accent);text-decoration:none}a:hover,a:focus-visible{text-decoration:underline}a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.chip{display:inline-block;background:var(--chip);border-radius:999px;padding:3px 10px;margin:3px;font-size:13px}.chip b{font-family:var(--font-num);font-weight:600}
.tips{border-color:var(--accent)}ul.tips-list{margin:0;padding-left:20px;max-width:75ch}ul.tips-list li{margin:7px 0}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}.two .card{margin:0}
body::before{content:"";position:fixed;inset:0 0 auto;height:env(safe-area-inset-top,0px);z-index:10;background:var(--bg)}
.tb{display:grid;gap:14px;margin:0 0 22px}
.tb-top{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.tb-top h1{font-size:26px;margin:0}
.btn-ghost{display:inline-flex;align-items:center;gap:6px;font:600 14px var(--font-body);padding:8px 14px;border:1px solid var(--line);border-radius:999px;color:var(--fg);background:var(--card)}
.btn-ghost:hover{border-color:var(--accent);text-decoration:none}
.tb-meta{display:flex;flex-wrap:wrap;gap:6px 22px;font-size:14px;color:var(--muted);margin:0}
.tb-meta b{color:var(--fg);font-weight:600;font-variant-numeric:tabular-nums}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--good);margin-right:6px;vertical-align:1px}
.pills{display:flex;gap:4px;padding:5px;border-radius:var(--r);background:var(--well);border:1px solid var(--line);overflow-x:auto;scrollbar-width:none}.pills::-webkit-scrollbar{display:none}
.pill{flex:1 0 auto;display:flex;align-items:center;justify-content:center;min-height:42px;padding:6px 16px;border-radius:12px;color:var(--muted);font-weight:600;white-space:nowrap;transition:background .18s,color .18s}
.pill:hover{color:var(--fg);background:var(--card);text-decoration:none}
.pill.on,.pill.on:hover{background:var(--hot-grad);color:var(--on-hot);box-shadow:0 6px 18px -8px var(--hot)}
.pill.shift{flex:0 0 auto;margin-left:auto;min-height:58px;border:1px dashed var(--line);border-radius:14px;font-weight:500}.pill.shift:hover{border-color:var(--hot)}
.pill.off{opacity:.45;pointer-events:none}
.tb-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.dp-btn{font:500 15px/1.25 var(--font-body);min-height:58px;padding:8px 12px 8px 9px;border:1px solid var(--line);border-radius:14px;background:var(--card);color:var(--fg);box-shadow:var(--lift)}
.dp-btn:hover{border-color:var(--hot)}
.dp-ic{flex:none;display:grid;place-items:center;width:40px;height:40px;border-radius:11px;color:var(--hot-ink);background:color-mix(in srgb,var(--hot) 16%,transparent)}
.dp-tx{flex:1;min-width:0;display:grid;gap:1px}.dp-tx small{font-size:12px;color:var(--muted)}
.dp-c{flex:none;display:grid;place-items:center;width:28px;height:28px;border-radius:50%;background:var(--well);transition:background .2s}.dp.open .dp-c{background:var(--hot)}.dp.open .dp-caret{border-color:var(--on-hot)}
.tp{flex:0 1 250px}.tp .tp-pop{width:280px;padding:8px}
.tp-pop a{display:grid;grid-template-columns:18px minmax(0,1fr) auto;gap:10px;align-items:center;min-height:44px;padding:6px 12px;border-radius:10px;color:var(--fg);font-weight:500}
.tp-pop a:hover{background:var(--chip);text-decoration:none}.tp-pop a::before{content:""}.tp-pop a[aria-current]{font-weight:600}
.tp-pop a[aria-current]::before{width:7px;height:12px;margin:-3px 0 0 4px;border:solid var(--hot);border-width:0 2.5px 2.5px 0;transform:rotate(45deg)}
.tp-pop a span{font:500 13px var(--font-num);color:var(--muted)}
.dp{position:relative;flex:0 1 320px;min-width:0}
.dp-btn{display:flex;align-items:center;gap:10px;width:100%;cursor:pointer;text-align:left;transition:border-color .15s}
.dp-label{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600}
.dp-btn.on,.dp.open .dp-btn{border-color:var(--hot)}
.dp-caret{width:8px;height:8px;border:solid var(--muted);border-width:0 2px 2px 0;transform:translateY(-2px) rotate(45deg);transition:transform .22s ease}
.dp.open .dp-caret{transform:translateY(2px) rotate(225deg)}
.dp-pop{position:absolute;z-index:20;top:calc(100% + 8px);left:0;width:600px;max-width:calc(100vw - 32px);padding:16px;border:1px solid var(--line);border-radius:18px;background:var(--pop);
box-shadow:0 24px 60px -20px rgba(0,0,0,.45);opacity:0;visibility:hidden;transform:translateY(-8px) scale(.985);transform-origin:20% 0;transition:opacity .18s ease,transform .22s cubic-bezier(.2,.8,.2,1),visibility 0s .22s}
.dp.open .dp-pop{opacity:1;visibility:visible;transform:none;transition-delay:0s}
.dp-cols{display:grid;grid-template-columns:220px minmax(0,1fr);gap:20px}.dp-main{border-left:1px solid var(--line);padding-left:20px;min-width:0}
.dp h3{font-size:12px;font-weight:600;color:var(--muted);margin:0 0 8px}
.dp-pop button{font:500 14px var(--font-body);border:0;background:none;color:var(--fg);cursor:pointer;border-radius:8px;padding:0}
.dp-pop button:disabled{color:var(--muted);opacity:.4;cursor:default}
.dp-nav{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}.dp-nav b{font-size:15px}
.dp-nav button{width:36px;height:36px;font-size:20px;line-height:1}
@media (hover:hover){.dp-nav button:not(:disabled):hover,.dp-months button:not(:disabled):not(.on):hover{background:var(--chip)}
.dp-days button:not(:disabled):not(.s):not(.e):hover b{box-shadow:inset 0 0 0 1px var(--hot)}}
.dp-months{display:grid;grid-template-columns:1fr 1fr;gap:4px}.dp-months button{height:38px;transition:background .15s}
.dp-pop .dp-months .on,.dp-days .s b,.dp-days .e b{background:var(--hot-grad);color:var(--on-hot)}
.dp-week,.dp-days{display:grid;grid-template-columns:repeat(7,1fr);row-gap:2px;text-align:center}
.dp-week{font-size:12px;color:var(--muted);margin-bottom:4px}
.dp-days{min-height:238px;align-content:start}
.dp-pop .dp-days button{height:38px;border-radius:0;font-variant-numeric:tabular-nums}
.dp-days b{display:grid;place-items:center;width:38px;max-width:100%;height:38px;margin:auto;border-radius:10px;font-weight:500;transition:background .12s,color .12s}
.dp-days .now b{font-weight:700;text-decoration:underline;text-underline-offset:4px}
.dp-days .in{background:var(--chip)}.dp-days .s{background:linear-gradient(90deg,transparent 50%,var(--chip) 50%)}
.dp-days .e{background:linear-gradient(90deg,var(--chip) 50%,transparent 50%)}.dp-days .s.e{background:none}
.dp-days.l{animation:dp-l .2s ease}.dp-days.r{animation:dp-r .2s ease}
@keyframes dp-l{from{opacity:0;transform:translateX(-14px)}}@keyframes dp-r{from{opacity:0;transform:translateX(14px)}}
.dp-foot{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:14px;padding-top:14px;border-top:1px solid var(--line)}
.dp-sum{font-size:14px;font-variant-numeric:tabular-nums}
.dp-pop .dp-go{flex:0 0 auto;font-weight:600;font-size:15px;min-height:42px;padding:0 22px;border-radius:11px;background:var(--hot-grad);color:var(--on-hot)}
.jr-busy #tb-refresh .rf{animation:jr-spin .8s linear infinite}.rf{display:inline-block;font-style:normal}@keyframes jr-spin{to{transform:rotate(360deg)}}
#tb-refresh[aria-busy=true]{color:var(--muted);cursor:progress}
.jr-toast{position:fixed;z-index:60;left:50%;bottom:calc(20px + env(safe-area-inset-bottom,0px));transform:translateX(-50%);max-width:calc(100vw - 32px);padding:11px 18px;border-radius:12px;background:var(--pop);border:1px solid var(--line);box-shadow:0 14px 34px -12px #000a;font-weight:600;font-size:14px}
.loading::before{content:"";position:fixed;z-index:30;top:env(safe-area-inset-top,0px);left:0;height:3px;width:40%;background:var(--hot);animation:ld 1.1s ease-in-out infinite}
@keyframes ld{from{transform:translateX(-100%)}to{transform:translateX(250%)}}
main>*:not(.tb){transition:opacity .2s}.loading main>*:not(.tb){opacity:.45;pointer-events:none}
.tb button:focus-visible,.tp-pop a:focus-visible,.pill:focus-visible,.btn-ghost:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.tb-warn{margin:0;font-size:13px;color:var(--warn)}
@media (max-width:760px){.pill{padding:6px 14px}.pill.shift{flex:1 1 100%;margin:0;min-height:46px}.dp{flex:1 1 100%}.dp-pop,.tp .tp-pop{width:100%;max-width:none}.dp-pop{padding:14px}.dp.open{z-index:21}
.dp-cols{grid-template-columns:minmax(0,1fr);gap:10px}.dp-main{border-left:0;padding-left:0;border-top:1px solid var(--line);padding-top:10px}
.dp-months{grid-template-columns:repeat(4,1fr)}.dp-pop .dp-months button{height:36px;font-size:13.5px}.dp h3{margin-bottom:2px}.dp-nav{margin-bottom:4px}
.dp-days{min-height:226px}.dp-pop .dp-days button,.dp-days b{height:36px}.dp-foot{margin-top:8px;padding-top:10px}}
@media (prefers-reduced-motion:reduce){.dp *,.dp-pop,main>*{animation:none!important;transition:none!important}}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--line);margin:0 0 4px}
.tabs [role=tab]{font:600 15px var(--font-body);padding:10px 16px;border:0;border-bottom:2px solid transparent;margin-bottom:-1px;background:none;color:var(--muted);cursor:pointer;display:inline-flex;align-items:center;gap:8px}
.tabs [role=tab]:hover{color:var(--fg)}
.tabs [role=tab][aria-selected=true]{color:var(--fg);border-bottom-color:var(--hot)}
.tabs [role=tab]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.badge{font:600 12px var(--font-num);background:var(--chip);color:var(--fg);border-radius:999px;padding:1px 8px}
.kpi .d{font:500 12px var(--font-num);margin-top:4px;color:var(--muted)}.kpi .d.up{color:var(--good)}.kpi .d.down{color:var(--bad)}
.kpi .kh{font-size:12px;line-height:1.35;color:var(--muted);margin-top:6px}
.kpi .v.up{color:var(--good)}.kpi .v.down{color:var(--bad)}
.sec{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.08em;margin:22px 0 0;font-weight:600}
.followers .grid{margin-top:10px}
.legend{display:flex;gap:16px;font-size:13px;color:var(--muted);margin:0 0 8px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
details.card{padding:0;interpolate-size:allow-keywords}details.card>summary{display:flex;align-items:center;gap:12px;min-height:58px;padding:8px 14px 8px 18px;cursor:pointer;font-weight:600;font-size:16px;list-style:none;border-radius:var(--r)}
details.card>summary::-webkit-details-marker{display:none}details.card>summary::after{content:"";flex:none;width:30px;height:30px;margin-left:auto;border-radius:50%;background:var(--well) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 30 30' fill='none' stroke='%238496ad' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M10 13l5 5 5-5'/%3E%3C/svg%3E");transition:transform .25s}
details.card[open]>summary::after{transform:rotate(180deg)}details.card>summary:hover::after{background-color:var(--chip)}details.card>summary:focus-visible{outline:2px solid var(--hot);outline-offset:-2px}
details.card>:not(summary){margin-inline:18px;margin-bottom:18px}
.fold summary small{display:block;font-size:13px;font-weight:400;color:var(--muted);margin-top:2px}.fold h3{font-size:16px;margin:0 0 12px}
.fold>div{padding-top:10px}.fold .card{padding:0;border:0;box-shadow:none;background:none;margin:0 0 28px}.fold .grid .kpi{box-shadow:none}
details.card::details-content{height:0;overflow:clip;transition:height .28s ease,content-visibility .28s allow-discrete}details.card[open]::details-content{height:auto}
@media (prefers-reduced-motion:reduce){details.card::details-content,details.card>summary::after,.kpi{transition:none}}
.setup{border-style:dashed}
.churn{border-color:var(--bad)}.churn ol.tips-list{padding-left:22px}
.churn-posts{font-size:13px;line-height:1.45;min-width:240px}
.warn-card{border-color:var(--warn);color:var(--warn);font-weight:500;margin:10px 0 0}
.tb-warn{font-weight:500}
.kpi-btn{font:inherit;color:inherit;text-align:left;cursor:pointer;width:100%;display:block}
.kpi-btn:hover{border-color:var(--accent)}
.kpi-btn:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.kpi-more{font-size:12px;color:var(--accent);margin-top:6px}
.aud-modal{width:min(640px,calc(100vw - 32px));max-height:calc(100vh - 48px);overflow:auto;padding:20px 22px;
border:1px solid var(--line);border-radius:14px;background:var(--card);color:var(--fg);box-shadow:0 24px 60px -20px rgba(0,0,0,.55)}
.aud-modal::backdrop{background:rgba(8,12,18,.55)}
.aud-sub{font-size:14px;margin:18px 0 6px}
.aud-modal td:not(:first-child),.aud-modal th:not(:first-child){text-align:right}
.aud-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:6px}
.aud-head h2{margin:0}.aud-head h2 .muted{font-weight:500;font-size:13px;margin-left:6px}
.aud-close{flex:0 0 auto;width:34px;height:34px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);font-size:20px;line-height:1;cursor:pointer}
.aud-close:hover{border-color:var(--accent)}.aud-close:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.aud-row{display:grid;grid-template-columns:minmax(0,1fr) auto 64px minmax(80px,180px);gap:12px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)}
.aud-l{min-width:0}.aud-n{font:600 15px var(--font-num);font-variant-numeric:tabular-nums;text-align:right}
.aud-p{font:500 14px var(--font-num);color:var(--muted);text-align:right}
.aud-bar{height:8px;border-radius:999px;background:var(--chip);position:relative;overflow:hidden}
.aud-bar i{position:absolute;inset:0 auto 0 0;border-radius:999px}.aud-bar.acc i{background:var(--accent)}.aud-bar.up i{background:var(--good)}.aud-bar.down i{background:var(--bad)}
.aud-extra{margin:10px 0 0;font-size:14px}.aud-extra b{font-family:var(--font-num)}
@media (max-width:560px){.aud-row{grid-template-columns:minmax(0,1fr) auto 56px}.aud-bar{grid-column:1/-1}}
.plan-head{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin:18px 0 6px}
.plan-title{font-size:20px;margin:0}.plan-sub{margin:4px 0 0;font-size:14px}
.plan-nav{display:flex;gap:16px;font-size:14px}
.plan-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin:10px 0}
.plan-grid .card{margin:0}.plan-empty h2{margin-bottom:6px}
.pcard{display:grid;gap:10px}.pk{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.pv{font:600 24px/1.2 var(--font-num);font-variant-numeric:tabular-nums;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.pv .muted{font-size:16px;font-weight:500}.ppct{margin-left:auto;font-size:15px;color:var(--fg)}
.pbar{position:relative;height:10px;border-radius:999px;background:var(--chip);overflow:visible}
.pbar i{position:absolute;inset:0 auto 0 0;border-radius:999px;background:var(--accent)}
.pbar.good i{background:var(--good)}.pbar.bad i{background:var(--bad)}
.pbar s{position:absolute;top:-4px;bottom:-4px;width:2px;margin-left:-1px;background:var(--fg);opacity:.55;text-decoration:none}
.pmeta{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;font-size:14px;color:var(--muted)}
.pmeta b{color:var(--fg);font-family:var(--font-num)}
.pstat{font-size:12px;font-weight:600;padding:2px 10px;border-radius:999px;background:var(--chip);color:var(--fg)}
.pstat.ahead,.pstat.ok,.pstat.done{background:color-mix(in srgb,var(--good) 18%,transparent);color:var(--good)}
.pstat.behind,.pstat.missed{background:color-mix(in srgb,var(--bad) 18%,transparent);color:var(--bad)}
.plines{display:grid;grid-template-columns:1fr auto;gap:4px 12px;margin:0;font-size:13px}
.plines dt{color:var(--muted)}.plines dd{margin:0;font-family:var(--font-num);font-variant-numeric:tabular-nums;text-align:right}
.plan-edit{margin-top:16px}
.plan-rows-head,.plan-row{display:grid;grid-template-columns:minmax(200px,2fr) minmax(90px,1fr) minmax(90px,1fr) 36px;gap:8px;align-items:center}
.plan-rows-head{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;margin-bottom:6px}
.plan-row{margin-bottom:8px}.pr-metric{display:grid;gap:6px;min-width:0}
.plan-row select,.plan-row input{font:500 14px var(--font-body);padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);width:100%;min-width:0}
.pr-auto{font-size:13px;font-family:var(--font-num)}
.pr-del{border:1px solid var(--line);background:var(--card);color:var(--muted);border-radius:8px;height:36px;font-size:18px;cursor:pointer}
.pr-del:hover{color:var(--bad);border-color:var(--bad)}
.plan-actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:10px}
.plan-actions input{font:500 14px var(--font-body);padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg)}
#plan-save{font:600 14px var(--font-body);padding:9px 18px;border:0;border-radius:8px;background:var(--accent);color:var(--on-accent);cursor:pointer}
#plan-save[disabled]{opacity:.6;cursor:progress}
.plan-row :focus-visible,#plan-save:focus-visible,.pr-del:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (max-width:640px){.plan-rows-head{display:none}.plan-row{grid-template-columns:1fr 1fr 36px}.pr-metric{grid-column:1/-1}}
"""


_WEEK_SHORT = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]
_CAL_ICON = ("<svg viewBox='0 0 20 20' width='18' height='18' fill='none' stroke='currentColor' stroke-width='1.6' "
             "stroke-linecap='round' aria-hidden='true'><rect x='3' y='4.5' width='14' height='12.5' rx='2.5'/>"
             "<path d='M3 8.5h14M7 2.8v3M13 2.8v3'/></svg>")
_TYPE_ICON = ("<svg viewBox='0 0 20 20' width='18' height='18' fill='none' stroke='currentColor' stroke-width='1.6' "
              "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><rect x='3' y='3' width='6' height='6' rx='1.8'/>"
              "<rect x='11' y='3' width='6' height='6' rx='1.8'/><rect x='3' y='11' width='6' height='6' rx='1.8'/>"
              "<circle cx='14' cy='14' r='3'/></svg>")


def render_toolbar(
    *,
    title: str,
    action: str,
    base: dict[str, str],
    filters: Any,
    today: Any,
    type_options: list[tuple[str, str, int]],
    months: list[tuple[str, str]],
    meta: list[str],
    refresh_href: str,
    warnings: list[str] | None = None,
    fetched_ts: int | None = None,
    next_ts: int | None = None,
) -> str:
    """Yandex Direct dashboardidagi kabi panel: sarlavha, holat qatori, tayyor davrlar, sana/oy/tur."""
    from urllib.parse import urlencode

    from .filters import PRESETS, format_range, shift_month

    esc = html.escape

    def href(**params) -> str:
        q = dict(base)
        if filters.types:
            q["type"] = filters.types[0]
        q.update({k: v for k, v in params.items() if v})
        return f"{action}?{urlencode(q)}"

    start, end = filters.bounds(today)
    pills = [
        f"<a class='pill{' on' if filters.preset == key else ''}' href='{esc(href(preset=key))}'>{esc(label)}</a>"
        for key, label in PRESETS
    ]
    if start and end:
        prev_from, prev_to = shift_month(start), shift_month(end)
        shift = (f"<a class='pill shift' href='{esc(href(**{'from': str(prev_from), 'to': str(prev_to)}))}'>"
                     "← O'tgan oyda shu sana</a>")
    else:
        shift = "<span class='pill shift off'>← O'tgan oyda shu sana</span>"

    current_month = f"{filters.month[0]}-{filters.month[1]:02d}" if filters.month else ""
    period_label = dict(months).get(current_month) or format_range(start, end, today)
    period_label = period_label[:1].upper() + period_label[1:]
    selected_type = filters.types[0] if filters.types else "all"
    current = ({"preset": filters.preset} if filters.preset else {"month": current_month} if current_month
               else {"from": str(filters.date_from or ""), "to": str(filters.date_to or "")})

    def type_href(key: str) -> str:
        q = dict(base) | {k: v for k, v in current.items() if v} | ({"type": key} if key != "all" else {})
        return f"{action}?{urlencode(q)}"

    options = [("all", "Barcha turlar", sum(n for _, _, n in type_options))] + list(type_options)
    type_label = next((label for k, label, _ in options if k == selected_type), options[0][1])
    type_links = "".join(
        f"<a href='{esc(type_href(k))}'{' aria-current=\'true\'' if k == selected_type else ''}>{esc(label)}<span>{n}</span></a>"
        for k, label, n in options)
    hidden = "".join(f"<input type='hidden' name='{esc(k)}' value='{esc(v)}'>" for k, v in base.items())
    # Davr bitta joyda tanlanadi: preset, oy yoki sana oralig'i — faqat faol bittasi yuboriladi.
    period = {"preset": filters.preset or "", "month": current_month,
              "from": filters.date_from or "", "to": filters.date_to or ""}
    hidden += "".join(f"<input type='hidden' id='t-{k}' name='{k}' value='{esc(str(v))}'{'' if v else ' disabled'}>"
                      for k, v in period.items())
    if filters.types:
        hidden += f"<input type='hidden' name='type' value='{esc(filters.types[0])}'>"
    caret = "<span class='dp-c'><i class='dp-caret' aria-hidden='true'></i></span></button>"
    picked = " on" if not filters.preset and filters.active and (start or end) else ""
    form = (
        f"<form id='tb-form' class='tb-row' method='get' action='{esc(action)}'>{hidden}"
        f"<div class='dp' data-today='{today}' data-min='{months[-1][0] if months else ''}' "
        f"data-start='{start or ''}' data-end='{end or ''}' data-month='{current_month}'>"
        f"<button type='button' id='dp-btn' class='dp-btn{picked}' aria-expanded='false' aria-controls='dp-pop'>"
        f"<span class='dp-ic'>{_CAL_ICON}</span><span class='dp-tx'><small>Davr</small>"
        f"<span class='dp-label'>{esc(period_label)}</span></span>{caret}"
        "<div id='dp-pop' class='dp-pop' role='dialog' aria-label='Davrni tanlash' inert>"
        "<div class='dp-cols'><section class='dp-side'><h3>Oyni tanlang</h3>"
        "<div class='dp-nav'><button type='button' data-y='-1' aria-label='Oldingi yil'>‹</button><b class='dp-year'></b>"
        "<button type='button' data-y='1' aria-label='Keyingi yil'>›</button></div><div class='dp-months'></div></section>"
        "<section class='dp-main'><h3>Yoki kunlarni tanlang</h3>"
        "<div class='dp-nav'><button type='button' data-m='-1' aria-label='Oldingi oy'>‹</button>"
        "<b class='dp-title' aria-live='polite'></b>"
        "<button type='button' data-m='1' aria-label='Keyingi oy'>›</button></div>"
        "<div class='dp-week' aria-hidden='true'>" + "".join(f"<span>{d}</span>" for d in _WEEK_SHORT) + "</div>"
        "<div class='dp-days'></div></section></div>"
        "<div class='dp-foot'><span class='dp-sum' aria-live='polite'></span>"
        "<button type='submit' class='dp-go'>Ko'rsatish</button></div></div></div>"
        f"<div class='dp tp'><button type='button' id='tp-btn' class='dp-btn{' on' if filters.types else ''}' "
        "aria-expanded='false' aria-controls='tp-pop'>"
        f"<span class='dp-ic'>{_TYPE_ICON}</span><span class='dp-tx'><small>Post turi</small>"
        f"<span class='dp-label'>{esc(type_label)}</span></span>{caret}"
        f"<div id='tp-pop' class='dp-pop tp-pop' inert>{type_links}</div></div>{shift}</form>"
    )
    warn = "".join(f"<p class='tb-warn'>{esc(w)}</p>" for w in warnings or [])
    script = """<script>(function(){
var f=document.getElementById('tb-form');if(!f)return;
var MF=['Yanvar','Fevral','Mart','Aprel','May','Iyun','Iyul','Avgust','Sentabr','Oktabr','Noyabr','Dekabr'],
    MS=['yan','fev','mar','apr','may','iyun','iyul','avg','sen','okt','noy','dek'];
var $=function(q){return f.querySelector(q);},dp=$('.dp'),btn=$('#dp-btn'),pop=$('#dp-pop'),go=$('.dp-go'),
    days=$('.dp-days'),monthsEl=$('.dp-months'),H={};
['preset','month','from','to'].forEach(function(k){H[k]=$('#t-'+k);});
var today=dp.dataset.today,minD=(dp.dataset.min||'2015-01')+'-01',curM=dp.dataset.month,
    A,B,hover='',vy,vm,yy,open=false,busy=false;
function iso(y,m,d){return y+'-'+('0'+(m+1)).slice(-2)+'-'+('0'+d).slice(-2);}
function last(y,m){return new Date(y,m+1,0).getDate();}
function nice(v){var p=v.split('-');return +p[2]+'-'+MS[p[1]-1]+(p[0]!==today.slice(0,4)?' '+p[0]:'');}
function span(){var x=A,y=B||(A&&hover)||A;return x&&y&&x>y?[y,x]:[x,y];}
function init(){A=dp.dataset.start;B=dp.dataset.end;hover='';var e=(B||today).split('-');vy=+e[0];vm=e[1]-1;yy=vy;}
function drawMonths(){
  $('.dp-year').textContent=yy;var h='';
  for(var i=0;i<12;i++){var k=iso(yy,i,1),off=k>today||k<minD,on=curM===k.slice(0,7);
    h+="<button type='button' data-k='"+k.slice(0,7)+"'"+(off?' disabled':'')+(on?" class='on' aria-pressed='true'":'')+'>'+MF[i]+'</button>';}
  monthsEl.innerHTML=h;
  $('[data-y="-1"]').disabled=yy<=+minD.slice(0,4);$('[data-y="1"]').disabled=yy>=+today.slice(0,4);}
function drawDays(dir){
  $('.dp-title').textContent=MF[vm]+' '+vy;
  var lead=(new Date(vy,vm,1).getDay()+6)%7,n=last(vy,vm),h='';
  for(var i=0;i<lead;i++)h+='<span></span>';
  for(var d=1;d<=n;d++){var k=iso(vy,vm,d);
    h+="<button type='button' data-d='"+k+"' aria-label='"+d+' '+MF[vm]+' '+vy+"'"+(k>today||k<minD?' disabled':'')+'><b>'+d+'</b></button>';}
  days.innerHTML=h;
  if(dir){days.classList.remove('l','r');void days.offsetWidth;days.classList.add(dir>0?'r':'l');}
  $('[data-m="-1"]').disabled=iso(vy,vm,1)<=minD;$('[data-m="1"]').disabled=iso(vy,vm,1).slice(0,7)>=today.slice(0,7);
  paint();}
function paint(){
  var r=span();
  days.querySelectorAll('button').forEach(function(x){var k=x.dataset.d,s=k===r[0],e=k===r[1];
    x.className=(k===today?'now ':'')+(r[0]&&k>=r[0]&&k<=r[1]?'in ':'')+(s?'s ':'')+(e?'e':'');
    x.setAttribute('aria-pressed',s||e?'true':'false');});
  var t='Boshlanish kunini bosing';
  if(A){var len=Math.round((Date.parse(r[1])-Date.parse(r[0]))/864e5)+1;
    t=!B&&!hover?nice(A)+' dan … tugash kunini bosing':(r[0]===r[1]?nice(r[0]):nice(r[0])+' – '+nice(r[1]))+' · '+len+' kun';}
  $('.dp-sum').textContent=t;go.disabled=busy||!A;}
function show(v,back){
  if(v===open)return;open=v;
  if(v){init();drawMonths();drawDays();}
  dp.classList.toggle('open',v);btn.setAttribute('aria-expanded',v);pop.inert=!v;
  if(v&&innerWidth<=760)setTimeout(function(){pop.scrollIntoView({block:'nearest',behavior:'smooth'});},60);
  if(!v&&back)btn.focus();}
function use(o){Object.keys(H).forEach(function(k){H[k].value=o[k]||'';H[k].disabled=!o[k];});}
function step(n){var d=new Date(vy,vm+n,1);vy=d.getFullYear();vm=d.getMonth();drawDays(n);}
btn.addEventListener('click',function(){show(!open);});
JR.on(document,'pointerdown',function(e){if(open&&!dp.contains(e.target))show(false);});
JR.on(document,'keydown',function(e){if(open&&e.key==='Escape')show(false,true);});
f.querySelectorAll('[data-y]').forEach(function(x){x.addEventListener('click',function(){yy+=+x.dataset.y;drawMonths();});});
f.querySelectorAll('[data-m]').forEach(function(x){x.addEventListener('click',function(){step(+x.dataset.m);});});
monthsEl.addEventListener('click',function(e){var x=e.target.closest('button');if(!x||busy)return;
  curM=x.dataset.k;drawMonths();$('.dp-label').textContent=curM.slice(0,4)+' '+x.textContent.toLowerCase();
  use({month:curM});f.requestSubmit();});
days.addEventListener('click',function(e){var x=e.target.closest('button');if(!x)return;var k=x.dataset.d;
  if(!A||B){A=k;B='';hover='';}else{B=k;if(B<A){B=A;A=k;}}paint();});
days.addEventListener('pointerover',function(e){if(e.pointerType!=='mouse'||!A||B)return;
  var x=e.target.closest('button:not([disabled])');if(x){hover=x.dataset.d;paint();}});
days.addEventListener('pointerleave',function(){if(hover){hover='';paint();}});
// Strelkalar bilan kun bo'ylab yurish.
days.addEventListener('keydown',function(e){var n={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7}[e.key],x=e.target.closest('button');
  if(!n||!x)return;e.preventDefault();var p=x.dataset.d.split('-'),d=new Date(+p[0],p[1]-1,+p[2]+n),k=iso(d.getFullYear(),d.getMonth(),d.getDate());
  if(k>today||k<minD)return;if(d.getMonth()!==vm)step(n);var t=days.querySelector('[data-d="'+k+'"]');if(t)t.focus();});
go.addEventListener('click',function(){var r=span();use({from:r[0],to:r[1]});$('.dp-label').textContent=r[0]===r[1]?nice(r[0]):nice(r[0])+' – '+nice(r[1]);});
// "Post turi" ro'yxati.
var tp=$('.tp'),tb1=$('#tp-btn'),tpop=$('#tp-pop');
function tshow(v,back){tp.classList.toggle('open',v);tb1.setAttribute('aria-expanded',v);tpop.inert=!v;if(!v&&back)tb1.focus();}
tb1.addEventListener('click',function(){tshow(!tp.classList.contains('open'));});
JR.on(document,'pointerdown',function(e){if(!tp.contains(e.target))tshow(false);});
JR.on(document,'keydown',function(e){if(e.key==='Escape'&&tp.classList.contains('open'))tshow(false,true);});
var pon=document.querySelector('.pills .on');if(pon)pon.parentNode.scrollLeft=pon.offsetLeft-(pon.parentNode.clientWidth-pon.offsetWidth)/2;
function load(v){busy=v;document.documentElement.classList.toggle('loading',v);}
f.addEventListener('submit',function(e){e.preventDefault();var a=f.getAttribute('action').split('#');
  JR.go(a[0]+'?'+new URLSearchParams(new FormData(f))+(a[1]?'#'+a[1]:''),{push:true});show(false);load(true);});
document.querySelectorAll('.pill,.tp-pop a,.plan-nav a').forEach(function(x){x.addEventListener('click',function(e){
  if(e.metaKey||e.ctrlKey||e.shiftKey||e.button)return;e.preventDefault();tshow(false);load(true);JR.go(x.href,{push:true});});});
load(false);JR.on(window,'pageshow',function(e){load(false);if(e.persisted)location.reload();});
function ago(){document.querySelectorAll('[data-ago]').forEach(function(el){
  var min=Math.floor((Date.now()/1000-+el.dataset.ago)/60);
  el.textContent=min<1?'hozirgina':min<60?min+' daqiqa oldin':Math.floor(min/60)+' soat oldin';});}
ago();JR.every(ago,30000);
var tb=document.querySelector('.tb'),dataTs=+(tb&&tb.dataset.ts||0),nextTs=+(tb&&tb.dataset.next||0);
function getV(){try{return +(localStorage.getItem('tg-v')||0);}catch(e){return 0;}}
function setV(v){try{localStorage.setItem('tg-v',String(v));}catch(e){}}
var url=new URL(location.href),v=+(url.searchParams.get('v')||0);
if(v)setV(v);
// "Yangilash" boshqa sahifada bosilgan bo'lsa, eski (keshdagi) sahifani yangisiga almashtiramiz.
var lastV=getV();
if(!v&&lastV>dataTs&&nextTs&&lastV>=nextTs-300){url.searchParams.set('v',lastV);JR.after(function(){JR.go(url.toString());},0);}
var r=document.getElementById('tb-refresh');
if(r)r.addEventListener('click',function(e){if(e.metaKey||e.ctrlKey||e.shiftKey||e.button)return;e.preventDefault();
  if(r.getAttribute('aria-busy')==='true')return;var u=new URL(r.href,location.href),t=r.lastChild;u.searchParams.set('refresh',Date.now());
  r.setAttribute('aria-busy','true');t.textContent=' Yangilanmoqda…';JR.go(u.toString()).then(function(ok){if(ok===false&&r.isConnected){r.removeAttribute('aria-busy');t.textContent=' Yangilash';}});});
// Har 5 daqiqada (keyingi yangilanish vaqtida) ma'lumotni o'zi, sahifani ochib-yopmasdan yangilaydi.
function reload(){var u=new URL(location.href);u.searchParams.delete('v');u.searchParams.delete('refresh');
  if(JR.busy())return JR.after(reload,30000);
  JR.go(u.toString(),{auto:true}).then(function(ok){if(ok===false)JR.after(reload,60000);});}
if(nextTs){var wait=Math.max(5000,(nextTs+15)*1000-Date.now());
  JR.after(function(){var done=false;if(!document.hidden)return reload();
    JR.on(document,'visibilitychange',function(){if(!document.hidden&&!done){done=true;reload();}});},wait);}
})();</script>"""
    data_attrs = (f" data-ts='{fetched_ts}'" if fetched_ts else "") + (f" data-next='{next_ts}'" if next_ts else "")
    return (
        f"<header class='tb'{data_attrs}>"
        f"<div class='tb-top'><h1>{esc(title)}</h1>"
        f"<a id='tb-refresh' class='btn-ghost' href='{esc(refresh_href)}'><i class='rf' aria-hidden='true'>↻</i> Yangilash</a></div>"
        f"<p class='tb-meta'>{''.join(f'<span>{x}</span>' for x in meta)}</p>"
        f"<nav class='pills' aria-label='Davr'>{''.join(pills)}</nav>"
        f"{form}{warn}</header>{script}"
    )


def render_followers_block(
    *,
    summary: dict[str, Any] | None,
    raw: dict[str, Any] | None,
    sources: list[tuple[str, float]] | None = None,
    error: str | None = None,
    configured: bool = True,
    fetched_label: str = "",
    month_start: dict[str, Any] | None = None,
    source_days: dict[str, dict[str, float]] | None = None,
    scene: dict[str, Any] | None = None,
    today: str = "",
    today_net: float | None = None,
) -> str:
    """Saytdagi "Obunachilar" bo'limi (Telegram admin statistikasi)."""
    from .admin_stats import _signed, follower_charts
    from .filters import format_range

    esc = html.escape
    head = "<section class='followers'><h2 class='sec'>Obunachilar</h2>"
    if not configured:
        return (head + "<div class='card setup'><p>Qo'shilgan va chiqib ketgan obunachilar, oy boshidagi son — "
                "Telegram admin statistikasidan olinadi va hali ulanmagan. Vercel'ga <b>TG_API_ID</b> va "
                "<b>TG_API_HASH</b> qo'shilib, Telegram QR orqali ulangach shu yerda chiqadi (README: "
                "“Obunachilar statistikasi”).</p></div></section>")
    alert = f"<div class='card warn-card' role='alert'>{esc(error)}</div>" if error else ""
    if summary is None:
        if alert:
            return head + alert + "</section>"
        return head + "<div class='card'><p class='muted'>Bu davr uchun Telegram statistikasi yo'q.</p></div></section>"
    head += alert

    def num(v):
        return _n(int(v)) if v is not None else "—"

    raw = raw or {}
    start = summary["from"]
    starts_on_first = start.endswith("-01")
    change = summary["total_change"] if summary["total_change"] is not None else summary["net"]
    ms = month_start or {}
    ms_total = ms.get("total") if ms else summary["start_total"] if starts_on_first else None
    ms_sub = ""
    if ms or starts_on_first:
        d = date_of(ms.get("date") or start)
        ms_sub = f"<div class='d'>{d.day}-{_MONTHS_SHORT[d.month]} holati</div>"
    now_total = (raw.get("followers") or {}).get("current")
    now_sub = "<div class='d'>hozir</div>"
    if today_net is not None:
        cls = "up" if today_net > 0 else "down" if today_net < 0 else ""
        now_sub = f"<div class='d {cls}'>bugun {_signed(today_net)}</div>"
    tiles = [
        ("Obunachilar", num(now_total or summary["end_total"]), "", now_sub),
        ("Oy boshida", num(ms_total), "", ms_sub),
    ]
    if not starts_on_first:
        tiles.append(("Davr boshida", num(summary["start_total"]), "", f"<div class='d'>{esc(start)}</div>"))
    if not (now_total and summary["to"] == today):  # davr bugun tugasa, bu son "Obunachilar"ning o'zi
        tiles.append(("Davr oxirida", num(summary["end_total"]), "", f"<div class='d'>{esc(summary['to'])}</div>"))
    tiles += [
        ("Qo'shildi", "+" + num(summary["joined"]), "up", ""),
        ("Chiqib ketdi", "−" + num(summary["left"]), "down", ""),
        ("Sof o'zgarish", _signed(change), "up" if change and change > 0 else "down" if change and change < 0 else "",
         f"<div class='d'>{summary['growth_pct']:+.2f}% {'oy' if starts_on_first else 'davr'} boshiga nisbatan</div>"
         if summary.get("growth_pct") is not None else ""),
    ]
    en = raw.get("enabled_notifications") or {}
    if en.get("total"):
        tiles.append(("Bildirishnoma yoqilgan", f"{100 * en['part'] / en['total']:.1f}%", "",
                      "<div class='d'>shuncha obunachida ovozi yoniq</div>"))

    aud = summary.get("audience")
    toggles = {"Qo'shildi": "aud-joined", "Chiqib ketdi": "aud-left"} if aud else {}

    def tile_html(k, v, c, d):
        inner = f"<div class='k'>{esc(k)}</div><div class='v {c}'>{esc(v)}</div>{d}"
        if k in toggles:
            return (f"<button type='button' class='kpi kpi-btn t-{c}' aria-haspopup='dialog' aria-controls='{toggles[k]}'>"
                    f"{inner}<div class='kpi-more'>Tafsilot →</div></button>")
        return f"<div class='kpi{' t-acc' if k == 'Obunachilar' else f' t-{c}' if c else ''}'>{inner}</div>"

    parts = [head, "<div class='grid'>" + "".join(tile_html(*t) for t in tiles) + "</div>"]
    if aud:
        parts.append(_audience_panels(aud, summary, sources or [], source_days or {}))

    days = summary["days"]
    parts.append(door.render(scene))
    parts.append("<div class='two'>" + "".join(follower_charts(days)) + "</div>")
    rows = [[d["date"], num(d["total"]), "+" + num(d["joined"]) if d["joined"] is not None else "—",
             "−" + num(d["left"]) if d["left"] is not None else "—", _signed(d["net"])] for d in reversed(days)]
    parts.append("<details class='card' id='more-days'><summary>Kunlar bo'yicha jadval</summary>" +
                 _table(["Sana", "Jami", "Qo'shildi", "Chiqdi", "Sof"], rows) + "</details>")
    if sources:
        total = sum(v for _, v in sources) or 1
        parts.append("<div class='card'><h2>Yangi obunachilar qayerdan keldi</h2>" + _table(
            ["Manba", "Obunachilar", "Ulush"],
            [[name, int(v), f"{100 * v / total:.1f}%"] for name, v in sources]) + "</div>")
    notes = []
    if summary.get("start_frozen_on"):
        notes.append(f"Oy boshidagi son ({summary['from']} holati) {summary['start_frozen_on']} da qayd etilgan va "
                     "boshqa o'zgarmaydi; sof o'zgarish shu songa nisbatan hisoblanadi.")
    if not summary["complete"]:
        notes.append(f"Statistika davrning faqat {format_range(date_of(summary['from']), date_of(summary['to']))} "
                     "qismini qamraydi.")
    if fetched_label:
        notes.append(f"Telegram admin statistikasi · {fetched_label}")
    parts.append("".join(f"<p class='muted note'>{esc(n)}</p>" for n in notes))
    parts.append("</section>")
    return "".join(parts)


def render_tg_overview(raw: dict[str, Any] | None) -> str:
    """Telegram'ning o'z "post boshiga" hisobi: davri saytdagi davrdan boshqa, shuning uchun "Batafsil"da turadi."""
    from .filters import format_range

    raw = raw or {}
    tiles = []
    for label, key in (("Post boshiga ko'rish", "views_per_post"), ("Post boshiga ulashish", "shares_per_post"),
                       ("Post boshiga reaksiya", "reactions_per_post")):
        v = raw.get(key)
        if not v or v.get("current") is None:
            continue
        delta = _delta(v["current"], v["previous"]) if v.get("previous") else ""
        tiles.append(f"<div class='kpi'><div class='k'>{html.escape(label)}</div><div class='v'>{_n(int(v['current']))}</div>{delta}</div>")
    if not tiles:
        return ""
    period = raw.get("period") or {}
    when = f": {format_range(date_of(period['min']), date_of(period['max']))}" if period else ""
    return (f"<h3>Telegram'ning o'z hisobi{html.escape(when)}</h3><div class='grid'>{''.join(tiles)}</div>"
            "<p class='muted note'>Bu sonlar siz tanlagan davr uchun emas, Telegram hisoblagan oxirgi kunlar uchun. "
            "Foizlar undan oldingi shuncha kunga nisbatan.</p>")


def render_leads_block(cur: dict[str, Any] | None, prev: dict[str, Any] | None, start: Any, end: Any,
                       days_elapsed: int) -> str:
    """"Lidlar" bo'limi: post ostida "+" yozganlar soni, kunlar va postlar bo'yicha. Ismlar ko'rsatilmaydi."""
    esc = html.escape
    head = "<section class='leads'><h2 class='sec'>Lidlar</h2>"
    if cur is None:
        return head + "<div class='card warn-card' role='alert'>Post izohlarini o'qib bo'lmadi, lidlar soni noma'lum.</div></section>"
    more = "+" if cur["at_least"] or cur["partial"] else ""
    total = cur["total"]
    avg = total / days_elapsed if days_elapsed else 0
    tiles = [
        ("t-lead", "Lidlar", f"{_n(total)}{more}", _delta(total, prev["total"]) if prev else ""),
        ("", "Kuniga o'rtacha", _n(round(avg, 1)), f"<div class='d'>{_n(days_elapsed)} kunda</div>"),
        ("t-down" if cur["waiting"] else "", "Javobsiz qolgan", _n(cur["waiting"]),
         "<div class='d'>izohiga javob yozilmagan</div>" if cur["waiting"] else "<div class='d'>hammasiga javob berilgan</div>"),
    ]
    if cur["posts"]:
        best = cur["posts"][0]
        when = f"{date_of(best['date'][:10]).day}-{_MONTHS_SHORT[date_of(best['date'][:10]).month]} posti" if best["date"] else ""
        tiles.append(("", "Eng ko'p lid bergan post", _n(best["leads"]), f"<div class='d'>{esc(when)}</div>"))
    parts = [head, "<div class='grid'>" + "".join(
        f"<div class='kpi {c}'><div class='k'>{esc(k)}</div><div class='v'>{esc(str(v))}</div>{d}</div>" for c, k, v, d in tiles) + "</div>"]
    if total and start and end and (end - start).days <= 92:
        from .leads import day_range
        days = day_range(start, end)
        parts.append(charts.chart_card(
            "leads", "Kuniga nechta lid keldi", [charts.day_label(d) for d in days],
            [charts.series("lid", [cur["by_day"].get(d.isoformat(), 0) for d in days], "lead")],
            titles=[charts.day_title(d) for d in days]))
    note = ("Lid — post ostida \"+\" yozgan odam. Bir odam davrda bir marta sanaladi. Qo'ng'iroqdan keyingi sifatli lidlar "
            "bu yerda ko'rinmaydi, ular CRM'da.")
    if cur["unnamed"]:
        note += (f" Telegram {cur['unnamed']} ta izoh muallifini hozircha bermadi: ular qayta yozgan bo'lsa, ikki marta "
                 "sanalgan bo'lishi mumkin. Keyingi yangilanishda aniqlashadi.")
    return "".join(parts) + f"<p class='muted note'>{esc(note)}</p></section>"


def _sources_section(sources: list[tuple[str, float]], source_days: dict[str, dict[str, float]],
                     join_sources: list[dict[str, Any]]) -> str:
    """Qo'shildi oynasidagi "Qayerdan keldi": Telegram manbalari, kunlar bo'yicha va taklif havolalari."""
    esc = html.escape
    if not sources and not join_sources:
        return ""
    total = sum(v for _, v in sources) or 1
    parts = ["<h3 class='aud-sub'>Qayerdan keldi</h3>"]
    for name, v in sources:
        pct = 100 * v / total
        parts.append(f"<div class='aud-row'><span class='aud-l'>{esc(name)}</span><span class='aud-n'>{_n(int(v))}</span>"
                     f"<span class='aud-p'>{pct:.1f}%</span><span class='aud-bar acc'><i style='width:{pct:.1f}%'></i></span></div>")
    if source_days:
        cols = [name for name, _ in sources][:4]
        has_other = any(k not in cols for row in source_days.values() for k in row)
        head = ["Sana"] + cols + (["Boshqa"] if has_other else [])
        rows = []
        for iso in sorted(source_days, reverse=True):
            row = source_days[iso]
            d = date_of(iso)
            cells = [f"{d.day}-{_MONTHS_SHORT[d.month]}"] + [_n(int(row.get(c, 0))) for c in cols]
            if has_other:
                cells.append(_n(int(sum(v for k, v in row.items() if k not in cols))))
            rows.append(cells)
        parts.append("<h3 class='aud-sub'>Manbalar kunlar bo'yicha</h3>" + _table(head, rows))
    if join_sources:
        parts.append("<h3 class='aud-sub'>Taklif havolalari bo'yicha <span class='muted'>(jurnal)</span></h3>")
        for g in join_sources:
            parts.append(f"<div class='aud-row'><span class='aud-l'>{esc(g['label'])}</span><span class='aud-n'>{_n(g['n'])}</span>"
                         f"<span class='aud-p'>{g['pct']:g}%</span><span class='aud-bar acc'><i style='width:{g['pct']}%'></i></span></div>")
        parts.append("<p class='muted note'>Reklama uchun alohida taklif havolasi (nomi bilan) yaratilsa, qaysi reklama "
                     "nechta obunachi olib kelgani shu yerda ko'rinadi.</p>")
    return "".join(parts)


def _audience_panels(aud: dict[str, Any], summary: dict[str, Any], sources: list[tuple[str, float]] | None = None,
                     source_days: dict[str, dict[str, float]] | None = None) -> str:
    """"Qo'shildi" / "Chiqib ketdi" bosilganda ochiladigan panellar: guruhlar soni va foizi."""
    esc = html.escape

    def rows(groups: list[dict[str, Any]], cls: str) -> str:
        return "".join(
            f"<div class='aud-row'><span class='aud-l'>{esc(g['label'])}</span>"
            f"<span class='aud-n'>{_n(g['n'])}</span><span class='aud-p'>{g['pct']:g}%</span>"
            f"<span class='aud-bar {cls}'><i style='width:{min(100, g['pct'])}%'></i></span></div>"
            for g in groups if g["n"] or g["key"] != "unknown"
        )

    since = aud.get("tracking_since")
    since_txt = ""
    if since:
        dt = datetime.fromisoformat(since)
        since_txt = f"{dt.day}-{_MONTHS_SHORT[dt.month]} {dt:%H:%M}"
    j, lf = aud["joined"], aud["left"]
    note = (f"<p class='muted note'>Telegram'ning \"So'nggi harakatlar\" jurnali bo'yicha (kuzatuv {esc(since_txt)} dan; "
            "Telegram jurnalni 48 soat saqlaydi, shuning uchun undan oldingi qo'shilish vaqtlari noma'lum). "
            f"Jurnalda: +{_n(j['total'])} / −{_n(lf['total'])}; grafikda: +{_n(int(summary['joined']))} / "
            f"−{_n(int(summary['left']))}.</p>")
    if not aud.get("complete"):
        note += ("<p class='muted note'>Kuzatuv davr o'rtasida boshlangani uchun bu davr to'liq emas; "
                 "keyingi oydan boshlab ajratish to'liq bo'ladi.</p>")
    then_left = j.get("then_left") or {}
    joined_extra = (f"<p class='aud-extra'>Shulardan keyin chiqib ketgan: <b>{_n(then_left.get('n', 0))}</b> "
                    f"({then_left.get('pct', 0):g}%)</p>") if j["total"] else ""
    # Kunlar bo'yicha jadval: jami — Telegram grafigidan (to'liq), bo'linish — jurnaldan (bor kunlarda).
    by_day = aud.get("by_day") or {}
    days = list(reversed(summary.get("days") or []))

    def day_label(iso: str) -> str:
        d = date_of(iso)
        return f"{d.day}-{_MONTHS_SHORT[d.month]}"

    def cell(row: dict[str, int] | None, key: str) -> str:
        return _n(row[key]) if row else "—"

    joined_rows = [[day_label(r["date"]), "+" + _n(int(r["joined"])) if r["joined"] is not None else "—",
                    cell(by_day.get("joined", {}).get(r["date"]), "new"),
                    cell(by_day.get("joined", {}).get(r["date"]), "returning"),
                    cell(by_day.get("joined", {}).get(r["date"]), "then_left")] for r in days]
    left_rows = [[day_label(r["date"]), "−" + _n(int(r["left"])) if r["left"] is not None else "—",
                  cell(by_day.get("left", {}).get(r["date"]), "in_period"),
                  cell(by_day.get("left", {}).get(r["date"]), "old"),
                  cell(by_day.get("left", {}).get(r["date"]), "unknown")] for r in days]
    table_note = ("<p class='muted note'>Har kunning jami soni — Telegram statistikasidan; qolgan ustunlar — "
                  "jurnal bo'yicha (\"—\" — o'sha kun uchun jurnal yo'q).</p>")
    joined_table = ("<h3 class='aud-sub'>Kunlar bo'yicha</h3>" + _table(
        ["Sana", "Qo'shildi", "Birinchi marta", "Qaytgan", "Keyin chiqib ketgan"], joined_rows) + table_note) if days else ""
    left_table = ("<h3 class='aud-sub'>Kunlar bo'yicha</h3>" + _table(
        ["Sana", "Chiqib ketdi", "Shu davrda qo'shilgan", "Eski", "Noma'lum"], left_rows) + table_note) if days else ""

    def dialog(dlg_id: str, title: str, total: int, body: str) -> str:
        return (
            f"<dialog id='{dlg_id}' class='aud-modal' aria-labelledby='{dlg_id}-t'>"
            f"<div class='aud-head'><h2 id='{dlg_id}-t'>{title} <span class='muted'>jurnal bo'yicha {_n(total)} ta</span></h2>"
            "<button type='button' class='aud-close' aria-label='Yopish'>×</button></div>"
            f"{body}{note}</dialog>"
        )

    return (
        dialog("aud-joined", "Qo'shilganlar: kimlar?", j["total"], rows(j["groups"], "up") + joined_extra
               + _sources_section(sources or [], source_days or {}, aud.get("join_sources") or []) + joined_table)
        + dialog("aud-left", "Chiqib ketganlar: eski yoki yangi?", lf["total"], rows(lf["groups"], "down") + left_table)
        + AUDIENCE_SCRIPT
    )


AUDIENCE_SCRIPT = r"""<script>(function(){
// Kartochka bosilganda tafsilot alohida oynada (modal) ochiladi — sahifadagi bloklar siljimaydi.
document.querySelectorAll('.kpi-btn').forEach(function(b){
  var d=document.getElementById(b.getAttribute('aria-controls'));if(!d)return;
  b.addEventListener('click',function(){
    if(typeof d.showModal==='function'){d.showModal();}else{d.setAttribute('open','');}});
  d.addEventListener('close',function(){b.focus();});
});
document.querySelectorAll('.aud-modal').forEach(function(d){
  function close(){if(typeof d.close==='function'){d.close();}else{d.removeAttribute('open');}}
  d.querySelector('.aud-close').addEventListener('click',close);
  // Oynadan tashqariga (fonga) bosilsa yopiladi.
  d.addEventListener('click',function(e){if(e.target===d)close();});
});
})();</script>"""


_MONTHS_SHORT = ["", "yan", "fev", "mar", "apr", "may", "iyun", "iyul", "avg", "sen", "okt", "noy", "dek"]


def date_of(value: str):
    from datetime import date as _date
    return _date.fromisoformat(value[:10])


def _delta(cur: float | None, prev: float | None, points: bool = False) -> str:
    """KPI ostidagi o'zgarish: ↑ 12% / ↓ 3 foiz punkt."""
    if cur is None or prev is None:
        return "<div class='d'>solishtirish yo'q</div>"
    if points:
        diff = round(cur - prev, 2)
        cls = "up" if diff > 0 else "down" if diff < 0 else ""
        arrow = "↑" if diff > 0 else "↓" if diff < 0 else "≈"
        return f"<div class='d {cls}'>{arrow} {abs(diff):g} foiz punkt</div>"
    if not prev:
        return "<div class='d'>oldin 0</div>" if cur else "<div class='d'>≈ 0%</div>"
    pct = (cur - prev) / prev * 100
    cls = "up" if pct >= 0.5 else "down" if pct <= -0.5 else ""
    arrow = "↑" if pct >= 0.5 else "↓" if pct <= -0.5 else "≈"
    return f"<div class='d {cls}'>{arrow} {abs(pct):.0f}%</div>"


def _legacy_kpis(c: dict[str, Any], t: dict[str, Any], ch: dict[str, Any] | None) -> str:
    """Solishtirishsiz KPI'lar (buyruq qatori hisoboti)."""
    esc = html.escape
    kpis = [("Postlar" if ch else "Xabarlar", t["messages"]),
            ("Davr (kun)", t["span_days"]), ("Kuniga o'rtacha", t["avg_per_day"])]
    if c.get("subscribers"):
        kpis.insert(0, ("Obunachilar", c["subscribers"]))
    if ch:
        kpis += [("O'rtacha ko'rish", ch["avg_views"]), ("Mediana ko'rish", ch["median_views"])]
        if ch["err_pct"] is not None:
            kpis.append(("ERR (butun davr)", f"{ch['err_pct']}%"))
        rec = ch.get("recent_30d") or {}
        if rec.get("posts"):
            kpis.append(("Ko'rish (30 kun)", rec["avg_views"]))
            if rec.get("err_pct") is not None:
                kpis.append(("ERR (30 kun)", f"{rec['err_pct']}%"))
        kpis.append(("Reaksiya darajasi", f"{ch['avg_reaction_rate_pct']}%"))
    else:
        kpis += [("Ishtirokchilar", t["participants"]), ("Reaksiyalar", t["reactions"])]
    return "<div class='grid'>" + "".join(
        f"<div class='kpi'><div class='k'>{esc(k)}</div><div class='v'>{esc(_n(v))}</div></div>" for k, v in kpis
    ) + "</div>"


def to_html(r: dict[str, Any], top_html: str = "", show_header: bool = True,
            compare: dict[str, Any] | None = None, web: bool = False, main_top_html: str = "",
            plan_html: str = "", tips_top_html: str = "", posts_html: str = "", posts_more_html: str = "") -> str:
    """web=True (sayt): "Asosiy"/"Tavsiyalar" bo'limlari va KPI'lar ostida solishtirish davriga
    nisbatan o'zgarish (compare berilgan bo'lsa)."""
    c, t = r["chat"], r["totals"]
    esc = html.escape
    title = c["name"]
    sub = f"@{c['username']}" if c.get("username") else c.get("type", "")
    body: list[str] = [top_html]
    if show_header:
        body.append(f"<h1>{esc(title)}</h1><div class='muted'>{esc(sub)}</div>")
        if c.get("description"):
            body.append(f"<p class='muted desc'>{esc(c['description'])}</p>")
    if not t.get("messages"):
        empty = ("<div class='card'><h2>Postlar topilmadi</h2><p class='muted'>Tanlangan filtrlarga mos post yo'q. "
                 "Davrni kengaytiring yoki boshqa post turini tanlang.</p></div>")
        if web:
            body.append(_tabs_open(0, bool(plan_html)) + main_top_html + empty + "</section>")
            body.append(plan_html)
            body.append("<section id='p-tips' role='tabpanel' aria-labelledby='tab-tips' hidden>" + tips_top_html
                        + "<div class='card'><p class='muted'>Bu davr uchun post bo'yicha tavsiya yo'q.</p></div></section>")
            body.append(TABS_SCRIPT)
        else:
            body.append(main_top_html + empty)
        return _page(title, body)

    ch = r.get("channel")
    tabs = web and bool(ch)  # sayt: "Asosiy", "Plan" va "Tavsiyalar" bo'limlari
    if tabs:
        body.append(_tabs_open(len(ch["recommendations"]), bool(plan_html)) + main_top_html)
    if web and ch:
        pc, pt = (compare or {}).get("channel") or {}, (compare or {}).get("totals") or {}
        have = bool((compare or {}).get("available"))

        def prev(v):
            return v if have else None

        # "Butun davr"da solishtiradigan davr yo'q — o'zgarish qatori ko'rsatilmaydi.
        delta = _delta if compare is not None else (lambda *_a, **_k: "")

        tiles = [
            ("Postlar", _n(t["messages"]), delta(t["messages"], prev(pt.get("messages", 0))), ""),
            ("Ko'rishlar jami", _n(ch["total_views"]), delta(ch["total_views"], prev(pc.get("total_views", 0))), ""),
            ("O'rtacha ko'rish", _n(ch["avg_views"]), delta(ch["avg_views"], prev(pc.get("avg_views"))),
             "bitta postni shuncha odam ko'radi"),
            ("Odatdagi post ko'rishi", _n(ch["median_views"]), delta(ch["median_views"], prev(pc.get("median_views"))),
             "mediana: postlarning yarmi bundan ko'p, yarmi kam"),
            ("Reaksiyalar", _n(t["reactions"]), delta(t["reactions"], prev(pt.get("reactions", 0))), ""),
            ("Reaksiya darajasi", f"{ch['avg_reaction_rate_pct']}%",
             delta(ch["avg_reaction_rate_pct"], prev(pc.get("avg_reaction_rate_pct")), points=True),
             "ko'rganlarning shuncha qismi reaksiya bosadi"),
        ]
        if ch["err_pct"] is not None:
            tiles.append(("Qamrov (ERR)", f"{ch['err_pct']}%", delta(ch["err_pct"], prev(pc.get("err_pct")), points=True),
                          "obunachilarning shuncha qismi postni ko'radi"))
        if c.get("subscribers") and "class='followers'" not in main_top_html:
            tiles.append(("Obunachilar", _n(c["subscribers"]), "<div class='d'>hozir</div>", ""))
        body.append("<div class='grid'>" + "".join(
            f"<div class='kpi'><div class='k'>{esc(k)}</div><div class='v'>{esc(v)}</div>{d}"
            + (f"<div class='kh'>{esc(h)}</div>" if h else "") + "</div>"
            for k, v, d, h in tiles
        ) + "</div>")
        cmp = (r.get("filters") or {}).get("compare")
        if cmp and have:
            from .filters import format_range
            body.append("<p class='muted note'>Lidlar va postlar yonidagi foizlar "
                        f"{esc(format_range(date_of(cmp['from']), date_of(cmp['to'])))} davriga nisbatan.</p>")
    else:
        body.append(_legacy_kpis(c, t, ch))
    body.append(f"<p class='muted'>{t['first_message'][:10]} — {t['last_message'][:10]} · "
                f"eng faol kun {t['busiest_day']['date']} ({t['busiest_day']['messages']} ta)</p>")
    body.append(posts_html)

    if ch:
        if ch["recommendations"] and not tabs:
            body.append("<div class='card tips'><h2>Tavsiyalar</h2><ul class='tips-list'>" +
                        "".join(f"<li>{esc(x)}</li>" for x in ch["recommendations"]) + "</ul></div>")
        if t["span_days"] <= 62 and ch.get("views_by_day"):
            # Qisqa davr: har kuni chiqqan postlarning jami ko'rishlari (postsiz kunlar 0).
            from datetime import date as _date, timedelta as _td
            first = _date.fromisoformat(t["first_message"][:10])
            days = [first + _td(days=i) for i in range(t["span_days"])]
            counts = r["activity"]["by_day"]
            body.append(charts.chart_card(
                "views", "Kunlar bo'yicha ko'rishlar", [charts.day_label(d) for d in days],
                [charts.series("ko'rish", [ch["views_by_day"].get(d.isoformat(), 0) for d in days])],
                titles=[charts.day_title(d) for d in days],
                extra=[{"n": "post", "v": [_n(counts.get(d.isoformat(), 0)) for d in days]}],
                note="Shu kuni chiqqan postlarning jami ko'rishlari."))
        elif ch["views_by_month"]:
            body.append(charts.chart_card("views-m", "Oylar bo'yicha o'rtacha ko'rish", list(ch["views_by_month"]),
                                          [charts.series("o'rtacha ko'rish", list(ch["views_by_month"].values()))]))
        hv = {row["key"]: row for row in ch["views_by_hour"]}
        min_posts = max(3, round(ch["posts_with_views"] * 0.02))
        weak = {h for h in range(24) if hv.get(h, {}).get("posts", 0) < min_posts}
        body.append(charts.chart_card(
            "hours", "Chiqarilgan soat bo'yicha o'rtacha ko'rish", [f"{h:02d}" for h in range(24)],
            [charts.series("o'rtacha ko'rish", [hv.get(h, {}).get("avg_views", 0) for h in range(24)])],
            titles=[f"{h:02d}:00 – {h:02d}:59" for h in range(24)], weak=weak,
            extra=[{"n": "post", "v": [_n(hv.get(h, {}).get("posts", 0)) for h in range(24)]}],
            note=f"Och rangli ustunlar: {min_posts} tadan kam post chiqqan soatlar, ularga ishonib bo'lmaydi."))
        fold_from = len(body)
        body.append("<div class='two'>")
        body.append("<div class='card'><h2>Post turi bo'yicha</h2>" + _table(
            ["Tur", "Postlar", "O'rt. ko'rish", "Odatdagisi"],
            [[x["key"], x["posts"], x["avg_views"], x["median_views"]] for x in ch["views_by_type"]]) + "</div>")
        body.append("<div class='card'><h2>Matn uzunligi bo'yicha</h2>" + _table(
            ["Belgilar", "Postlar", "O'rt. ko'rish", "Odatdagisi"],
            [[x["key"], x["posts"], x["avg_views"], x["median_views"]] for x in ch["views_by_length"]]) + "</div>")
        body.append("</div>")
        body.append("<div class='card'><h2>Eng ko'p ko'rilgan postlar</h2>" + _table(
            ["Sana", "Ko'rish", "Reaksiya", "Tur", "Post"], _post_rows(ch["top_posts"])) + "</div>")
        if ch["top_reacted"]:
            body.append("<div class='card'><h2>Eng ko'p reaksiya olgan postlar</h2>" + _table(
                ["Sana", "Ko'rish", "Reaksiya", "Tur", "Post"], _post_rows(ch["top_reacted"][:10])) + "</div>")
        body.append("<div class='card'><h2>Eng kam ko'rilgan postlar</h2>" + _table(
            ["Sana", "Ko'rish", "Reaksiya", "Tur", "Post"], _post_rows(ch["worst_posts"])) + "</div>")
        if tabs:
            body.append(posts_more_html)
            _fold(body, fold_from, "more-posts", "Postlar bo'yicha batafsil", "turi, uzunligi, eng ko'p va eng kam ko'rilganlari")

    fold_from = len(body)
    a = r["activity"]
    body.append("<div class='card'><h2>Faollik: hafta kuni × soat</h2>" + _svg_heatmap(a["heatmap"]) + "</div>")
    body.append("<div class='two'>")
    body.append(charts.chart_card("act-h", "Soatlar bo'yicha", [f"{h:02d}" for h in range(24)],
                                  [charts.series("post" if ch else "xabar", a["by_hour"])],
                                  titles=[f"{h:02d}:00 – {h:02d}:59" for h in range(24)]))
    body.append(charts.chart_card("act-m", "Oylar bo'yicha", list(a["by_month"]),
                                  [charts.series("post" if ch else "xabar", list(a["by_month"].values()))]))
    body.append("</div>")

    senders = r.get("senders", [])
    if len(senders) > 1:
        rt = {} if ch else r.get("response_times", {})
        label = "Mualliflar (imzo bo'yicha)" if ch else "Ishtirokchilar"
        body.append(f"<div class='card'><h2>{label}</h2>" + _table(
            ["Ism", "Xabarlar", "Ulush %", "So'zlar", "O'rt. so'z", "Media", "Javob (daq)"],
            [[s["name"], s["messages"], s["share"], s["words"], s["avg_words"], s["media"],
              rt.get(s["name"], {}).get("median_min", "—")] for s in senders[:30]]) + "</div>")

    cn = r["content"]
    for key, label in [("media", "Kontent turlari"), ("top_words", "Ko'p ishlatilgan so'zlar"),
                       ("top_hashtags", "Heshteglar"), ("top_mentions", "Eslatmalar"),
                       ("top_domains", "Havola domenlari"), ("top_emoji", "Emoji"),
                       ("top_reactions", "Reaksiyalar")]:
        if cn.get(key):
            body.append(f"<div class='card'><h2>{label}</h2>{_chips(cn[key])}</div>")
    if tabs:
        _fold(body, fold_from, "more-activity", "Faollik va so'zlar", "qaysi soatlarda post chiqadi, so'zlar, havolalar, emoji")
        body.append("</section>")
        body.append(plan_html)
        body.append(_tips_panel(ch, tips_top_html))
        body.append(TABS_SCRIPT)
    body.append("<p class='muted'>telegram-analiz yordamida yaratildi.</p>")
    return _page(title, body)


def _fold(body: list[str], start: int, key: str, title: str, hint: str) -> None:
    """``body`` ning ``start`` dan keyingi qismini yopiq bo'limga yig'adi (bosganda ochiladi)."""
    inner = "".join(body[start:])
    del body[start:]
    body.append(f"<details class='card fold' id='{key}'><summary><span>{html.escape(title)}"
                f"<small>{html.escape(hint)}</small></span></summary><div>{inner}</div></details>")


def _tabs_open(n_tips: int, with_plan: bool) -> str:
    def tab(key: str, label: str, selected: bool = False) -> str:
        return (f"<button type='button' role='tab' id='tab-{key}' aria-controls='p-{key}' "
                f"aria-selected='{'true' if selected else 'false'}'>{label}</button>")

    return (
        "<div class='tabs' role='tablist' aria-label='Bo‘limlar'>"
        + tab("main", "Asosiy", True)
        + (tab("plan", "Plan") if with_plan else "")
        + tab("tips", f"Tavsiyalar<span class='badge'>{n_tips}</span>")
        + "</div><section id='p-main' role='tabpanel' aria-labelledby='tab-main'>"
    )


def render_plan_panel(ctx: dict[str, Any]) -> str:
    """"Plan" bo'limi. Planlar /api/plan dan brauzerda olinadi (CDN keshidan qat'i nazar doim yangi),
    faktlar sahifaga ``ctx["actuals"]`` sifatida joylanadi."""
    esc = html.escape
    data = json.dumps(ctx, ensure_ascii=False).replace("</", "<\\/")
    elapsed, total = ctx["days_elapsed"], ctx["days_total"]
    pct = round(100 * elapsed / total) if total else 0
    nav = ""
    if ctx.get("prev_href") or ctx.get("next_href"):
        nav = ("<nav class='plan-nav'>"
               + (f"<a href='{esc(ctx['prev_href'])}'>← {esc(ctx.get('prev_label', ''))}</a>" if ctx.get("prev_href") else "")
               + (f"<a href='{esc(ctx['next_href'])}'>{esc(ctx.get('next_label', ''))} →</a>" if ctx.get("next_href") else "")
               + "</nav>")
    return (
        "<section id='p-plan' role='tabpanel' aria-labelledby='tab-plan' hidden>"
        f"<div class='plan-head'><div><h2 class='plan-title'>Plan · {esc(ctx['month_label'])}</h2>"
        f"<p class='muted plan-sub'>{elapsed} / {total} kun o'tdi ({pct}%)</p></div>{nav}</div>"
        "<div id='plan-cards' class='plan-grid'><div class='card'><p class='muted'>Yuklanmoqda…</p></div></div>"
        "<details class='card plan-edit' id='plan-edit'><summary>Planni tahrirlash</summary>"
        "<form id='plan-form' novalidate>"
        "<div class='plan-rows-head'><span>Ko'rsatkich</span><span>Plan</span><span>Fakt</span><span></span></div>"
        "<div id='plan-rows'></div>"
        "<div class='plan-actions'>"
        "<button type='button' id='plan-add' class='btn-ghost'>+ Ko'rsatkich qo'shish</button>"
        "<input type='password' id='plan-pass' placeholder='Parol' autocomplete='current-password' hidden>"
        "<button type='submit' id='plan-save'>Saqlash</button>"
        "<span id='plan-msg' class='muted' role='status'></span></div>"
        "<p class='muted note'>Obunachilar, postlar va ko'rishlar fakti avtomatik hisoblanadi. "
        "\"Boshqa\" ko'rsatkichlar (masalan, sifatli lidlar) faktini o'zingiz kiritasiz.</p>"
        "</form></details>"
        f"<script type='application/json' id='plan-ctx'>{data}</script>"
        + PLAN_SCRIPT + "</section>"
    )


PLAN_SCRIPT = r"""<script>(function(){
var ctx=JSON.parse(document.getElementById('plan-ctx').textContent),M=ctx.metrics,A=ctx.actuals;
var cards=document.getElementById('plan-cards'),rows=document.getElementById('plan-rows'),
    form=document.getElementById('plan-form'),msg=document.getElementById('plan-msg'),
    pass=document.getElementById('plan-pass'),edit=document.getElementById('plan-edit');
var state={items:[],protected:false,storage:true};
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function fmt(n){if(n==null||isNaN(n))return '—';var r=Math.round(n);return (r<0?'−':'')+String(Math.abs(r)).replace(/\B(?=(\d{3})+(?!\d))/g,' ');}
function signed(n){return n==null?'—':(n>0?'+':'')+fmt(n);}
function name(it){return it.metric==='custom'?it.name:(M[it.metric]||{}).label||it.metric;}
function actual(it){return it.metric==='custom'?it.actual:A[it.metric];}
function evaluate(it){
  var m=M[it.metric]||{kind:'sum',dir:'up'},plan=+it.plan,act=actual(it),T=ctx.days_total,E=ctx.days_elapsed;
  var done=E>=T,frac=T?E/T:0,r={act:act,plan:plan,lines:[]};
  if(act==null){r.status='nodata';r.label=m.source==='admin'?"Obunachilar statistikasi yo'q":"Fakt kiritilmagan";return r;}
  r.pct=plan>0?act/plan*100:null;r.diff=act-plan;
  if(m.kind==='sum'){
    r.marker=done?null:frac*100;var expected=plan*frac,left=T-E;
    if(E===0){r.status='wait';r.label='Boshlanmagan';}
    else if(m.dir==='down'){var lim=done?plan:expected;r.status=act<=lim?'ok':'behind';r.label=act<=lim?"Me'yorda":'Oshib ketdi';}
    else if(done){r.status=act>=plan?'done':'missed';r.label=act>=plan?'Bajarildi':'Bajarilmadi';}
    else{var q=expected?act/expected:1;r.status=q>=1.05?'ahead':q>=0.95?'ok':'behind';
      r.label=q>=1.05?'Oldinda':q>=0.95?'Rejada':'Orqada';}
    if(!done&&E>0){r.lines.push(['Bugungacha kerak',fmt(expected)]);
      r.lines.push(['Oy oxiri prognozi',fmt(act/E*T)]);
      if(m.dir!=='down'&&left>0&&act<plan)r.lines.push(['Kuniga kerak (qolgan '+left+' kun)',fmt((plan-act)/left)]);}
  }else{
    var ok=m.dir==='down'?act<=plan:act>=plan;r.status=ok?'done':'behind';
    r.label=ok?'Plan darajasida':'Plandan past';
  }
  return r;
}
function renderCards(){
  if(!state.items.length){cards.innerHTML="<div class='card plan-empty'><h2>Bu oy uchun plan kiritilmagan</h2>"+
    "<p class='muted'>Pastdagi \"Planni tahrirlash\" bo'limida maqsadlarni yozing va saqlang — fakt bilan farq shu yerda chiqadi.</p></div>";return;}
  cards.innerHTML=state.items.map(function(it){var r=evaluate(it),w=r.pct==null?0:Math.min(100,Math.max(0,r.pct));
    var bad=r.status==='behind'||r.status==='missed',good=r.status==='ahead'||r.status==='ok'||r.status==='done';
    return "<div class='card pcard'><div class='pk'>"+esc(name(it))+"</div>"+
      "<div class='pv'><b>"+fmt(r.act)+"</b> <span class='muted'>/ "+fmt(r.plan)+"</span>"+
      (r.pct!=null?"<span class='ppct'>"+Math.round(r.pct)+"%</span>":"")+"</div>"+
      "<div class='pbar"+(bad?' bad':good?' good':'')+"'><i style='width:"+w+"%'></i>"+
      (r.marker!=null?"<s style='left:"+r.marker+"%' title='Bugungacha kerak'></s>":"")+"</div>"+
      "<div class='pmeta'><span class='pstat "+r.status+"'>"+esc(r.label)+"</span>"+
      (r.diff!=null?"<span>Farq: <b>"+signed(r.diff)+"</b></span>":"")+"</div>"+
      (r.lines.length?"<dl class='plines'>"+r.lines.map(function(l){return "<dt>"+esc(l[0])+"</dt><dd>"+l[1]+"</dd>";}).join('')+"</dl>":"")+
      "</div>";}).join('');
}
function rowHtml(it){
  var opts=Object.keys(M).map(function(k){return "<option value='"+k+"'"+(it.metric===k?' selected':'')+">"+esc(M[k].label)+"</option>";}).join('');
  var custom=it.metric==='custom';
  return "<div class='plan-row'><div class='pr-metric'><select class='pr-sel' aria-label=\"Ko'rsatkich\">"+opts+"</select>"+
    "<input class='pr-name' type='text' maxlength='60' placeholder='Nomi (masalan, Sifatli lidlar)' value='"+esc(it.name||'')+"'"+(custom?'':' hidden')+"></div>"+
    "<input class='pr-plan' type='number' min='0' step='any' inputmode='decimal' placeholder='Plan' aria-label='Plan' value='"+(it.plan==null?'':it.plan)+"'>"+
    "<input class='pr-act' type='number' min='0' step='any' inputmode='decimal' placeholder='Fakt' aria-label='Fakt' value='"+(it.actual==null?'':it.actual)+"'"+(custom?'':' hidden')+">"+
    (custom?"":"<span class='pr-auto muted'>avto: "+fmt(A[it.metric])+"</span>")+
    "<button type='button' class='pr-del' aria-label=\"O'chirish\">×</button></div>";
}
function renderRows(items){rows.innerHTML=items.map(rowHtml).join('');}
function readRows(){return Array.prototype.map.call(rows.querySelectorAll('.plan-row'),function(r){
  var metric=r.querySelector('.pr-sel').value,it={metric:metric,plan:r.querySelector('.pr-plan').value};
  if(metric==='custom'){it.name=r.querySelector('.pr-name').value.trim();it.actual=r.querySelector('.pr-act').value;}
  return it;});}
rows.addEventListener('change',function(e){if(e.target.classList.contains('pr-sel')){var items=readRows();renderRows(items);}});
rows.addEventListener('click',function(e){if(e.target.classList.contains('pr-del')){e.target.closest('.plan-row').remove();}});
document.getElementById('plan-add').addEventListener('click',function(){var items=readRows();items.push({metric:'joined',plan:null});renderRows(items);});
function getPass(){try{return localStorage.getItem('tg-plan-pass')||'';}catch(e){return '';}}
form.addEventListener('submit',function(e){e.preventDefault();
  var items=readRows().filter(function(it){return it.plan!==''||(it.name||'');});
  var btn=document.getElementById('plan-save');btn.disabled=true;msg.textContent='Saqlanmoqda…';
  fetch('/api/plan',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({channel:ctx.channel,month:ctx.month,items:items,password:pass.value||getPass()})})
  .then(function(r){return r.json().then(function(d){return [r.status,d];});})
  .then(function(x){var st=x[0],d=x[1];btn.disabled=false;
    if(st===200){state.items=d.items;renderCards();renderRows(state.items.length?state.items:ctx.suggested);
      if(pass.value){try{localStorage.setItem('tg-plan-pass',pass.value);}catch(e){}}
      msg.textContent='Saqlandi ✓ '+new Date().toLocaleTimeString('uz',{hour:'2-digit',minute:'2-digit'});}
    else{if(d.protected){pass.hidden=false;}msg.textContent=d.error||'Xato';}})
  .catch(function(){btn.disabled=false;msg.textContent="Saqlab bo'lmadi: internet aloqasini tekshiring.";});});
fetch('/api/plan?month='+encodeURIComponent(ctx.month)+'&channel='+encodeURIComponent(ctx.channel),{cache:'no-store'})
  .then(function(r){return r.json();})
  .then(function(d){state.items=d.items||[];state.protected=!!d.protected;state.storage=d.storage!==false;
    pass.hidden=!(state.protected&&!getPass());
    renderCards();renderRows(state.items.length?state.items:ctx.suggested);
    if(!state.items.length)edit.open=true;
    if(d.error){msg.textContent=d.error;}
    if(!state.storage){document.getElementById('plan-save').disabled=true;}})
  .catch(function(){cards.innerHTML="<div class='card'><p class='muted'>Planni yuklab bo'lmadi. Sahifani yangilang.</p></div>";
    renderRows(ctx.suggested);edit.open=true;});
})();</script>"""


def render_churn_card(ins: dict[str, Any] | None) -> str:
    """"Nega obunachilar chiqib ketmoqda" kartochkasi (Tavsiyalar bo'limi tepasida)."""
    if not ins or not ins.get("avg_left"):
        return ""
    esc = html.escape
    findings = ins.get("findings") or []
    tips = ins.get("recommendations") or []
    parts = ["<div class='card churn'><h2>Nega obunachilar chiqib ketmoqda</h2>",
             f"<p class='muted'>Davrda {_n(ins['total_left'])} kishi chiqib ketgan, kuniga o'rtacha {ins['avg_left']:g}. "
             "Telegram sababini aytmaydi — quyida chiqishlar postlar va qo'shilish vaqti bilan solishtirilgan "
             "(bu bog'liqlik, isbot emas).</p>"]
    if findings:
        parts.append("<h3 class='aud-sub'>Nima topildi</h3><ul class='tips-list'>"
                     + "".join(f"<li>{esc(f)}</li>" for f in findings) + "</ul>")
    else:
        parts.append("<p>Chiqishlarda aniq bir naqsh topilmadi: kunlik chiqishlar bir tekis, postlar bilan kuchli "
                     "bog'liqlik yo'q.</p>")
    parts.append("<h3 class='aud-sub'>Ushlab qolish uchun nima qilish kerak</h3><ol class='tips-list'>"
                 + "".join(f"<li>{esc(t)}</li>" for t in tips) + "</ol>")
    spikes = ins.get("spikes") or []
    if spikes:
        rows = []
        for sp in spikes:
            d = date_of(sp["date"])
            posts = "<br>".join(
                (f"<a href='{esc(p['link'])}' target='_blank' rel='noopener'>" if p.get("link") else "")
                + esc(f"{p['time']} · {p['text'] or '[media]'}") + (" · sotuv" if p["promo"] else "")
                + ("</a>" if p.get("link") else "") for p in sp["posts"]) or "<span class='muted'>post yo'q</span>"
            rows.append(f"<tr><td>{d.day}-{_MONTHS_SHORT[d.month]}</td><td>−{_n(sp['left'])}</td>"
                        f"<td>×{sp['times_avg']:g}</td><td class='churn-posts'>{posts}</td></tr>")
        parts.append("<h3 class='aud-sub'>Ko'p chiqish bo'lgan kunlar</h3><div class='tw'><table><thead><tr>"
                     "<th>Sana</th><th>Chiqdi</th><th>Odatdagidan</th><th>Oldingi kun va o'sha kungi postlar</th>"
                     f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>")
    extra = []
    if ins.get("median_days_to_leave") is not None:
        hours = ins.get("median_hours_to_leave") or 0
        if hours < 1:
            extra.append(f"chiqib ketganlar qo'shilgandan keyin o'rtacha (mediana) ~{max(1, round(hours * 60))} daqiqada ketgan")
        elif ins["median_days_to_leave"] < 1:
            extra.append(f"chiqib ketganlar qo'shilgandan keyin o'rtacha (mediana) {hours:g} soatda ketgan")
        else:
            extra.append(f"chiqib ketganlar qo'shilgandan keyin o'rtacha (mediana) {ins['median_days_to_leave']:g} kunda ketgan")
    peak = ins.get("leave_peak_hour")
    if peak:
        extra.append(f"eng ko'p chiqish soati — {peak['hour']:02d}:00 ({peak['n']} / {peak['of']})")
    if extra:
        parts.append("<p class='muted note'>Jurnal bo'yicha: " + esc("; ".join(extra)) + ".</p>")
    parts.append("</div>")
    return "".join(parts)


def _tips_panel(ch: dict[str, Any], extra: str = "") -> str:
    """"Tavsiyalar" bo'limi: tavsiyalar ro'yxati va eng yaxshi vaqt jadvallari."""
    esc = html.escape
    tips = ch["recommendations"] or ["Bu davr uchun tavsiya topilmadi. Davrni kengaytirib ko'ring (masalan, 30 kun)."]
    min_posts = max(3, round(ch["posts_with_views"] * 0.02))
    hours = sorted((r for r in ch["views_by_hour"] if r["posts"] >= min_posts),
                   key=lambda r: -r["avg_views"])[:5]
    weekdays = sorted((r for r in ch["views_by_weekday"] if r["posts"] >= min(min_posts, 2)),
                      key=lambda r: -r["avg_views"])
    types = [r for r in ch["views_by_type"] if r["posts"] >= min(min_posts, 3)]
    parts = [
        "<section id='p-tips' role='tabpanel' aria-labelledby='tab-tips' hidden>",
        extra,
        "<div class='card tips'><h2>Tavsiyalar</h2><ul class='tips-list'>"
        + "".join(f"<li>{esc(x)}</li>" for x in tips) + "</ul></div>",
        "<div class='two'>",
    ]
    if hours:
        parts.append("<div class='card'><h2>Post chiqarish uchun eng yaxshi soatlar</h2>" + _table(
            ["Soat", "Postlar", "O'rt. ko'rish"],
            [[f"{r['key']:02d}:00", r["posts"], r["avg_views"]] for r in hours]) +
            f"<p class='muted note'>Kamida {min_posts} ta post chiqqan soatlar hisobga olingan.</p></div>")
    if weekdays:
        parts.append("<div class='card'><h2>Hafta kunlari</h2>" + _table(
            ["Kun", "Postlar", "O'rt. ko'rish"],
            [[r["key"], r["posts"], r["avg_views"]] for r in weekdays]) + "</div>")
    parts.append("</div>")
    if types:
        parts.append("<div class='card'><h2>Qaysi post turi ko'proq ko'riladi</h2>" + _table(
            ["Tur", "Postlar", "O'rt. ko'rish", "Odatdagisi"],
            [[r["key"], r["posts"], r["avg_views"], r["median_views"]] for r in types]) + "</div>")
    parts.append("</section>")
    return "".join(parts)


TABS_SCRIPT = """<script>(function(){
var names=['main','plan','tips'],hashes={main:'',plan:'#plan',tips:'#tavsiyalar'},tabs={},panels={};
names.forEach(function(k){var t=document.getElementById('tab-'+k),p=document.getElementById('p-'+k);
  if(t&&p){tabs[k]=t;panels[k]=p;}});
var keys=Object.keys(tabs);if(keys.length<2)return;
function withHash(href,hash){var u=new URL(href,location.href);u.hash=hash;return u.pathname+u.search+u.hash;}
function show(name,save){
  if(!tabs[name])name='main';
  keys.forEach(function(k){var on=k===name;tabs[k].setAttribute('aria-selected',on);
    tabs[k].tabIndex=on?0:-1;panels[k].hidden=!on;});
  var hash=hashes[name];
  if(save)history.replaceState(null,'',location.pathname+location.search+hash);
  // Filtr, oy, "Yangilash" va plan oyi havolalari tanlangan bo'limni saqlab qoladi.
  document.querySelectorAll('a.pill,.tp-pop a,#tb-refresh,.plan-nav a').forEach(function(a){a.href=withHash(a.href,hash);});
  var f=document.getElementById('tb-form');if(f)f.action=withHash(f.getAttribute('action').split('#')[0],hash);
}
keys.forEach(function(k){tabs[k].addEventListener('click',function(){show(k,true);});});
document.querySelector('.tabs').addEventListener('keydown',function(e){
  if(e.key!=='ArrowRight'&&e.key!=='ArrowLeft')return;
  var cur=keys.findIndex(function(k){return tabs[k].getAttribute('aria-selected')==='true';});
  var n=keys[(cur+(e.key==='ArrowRight'?1:keys.length-1))%keys.length];show(n,true);tabs[n].focus();});
var start=Object.keys(hashes).find(function(k){return hashes[k]&&hashes[k]===location.hash;});
show(start||'main',false);
})();</script>"""


# Sahifani qayta ochmasdan yangilash: yangi HTML orqada olinadi, faqat <main> almashadi. "Kim kirdi" bloki joyida qoladi.
SOFT_SCRIPT = r"""<script>window.JR=(function(){
var off=[],seq=0,root=document.documentElement,cur=location.pathname+location.search;
function on(t,k,f,o){t.addEventListener(k,f,o);off.push(function(){t.removeEventListener(k,f,o);});}
function every(f,ms){var i=setInterval(f,ms);off.push(function(){clearInterval(i);});}
function after(f,ms){var i=setTimeout(f,ms);off.push(function(){clearTimeout(i);});}
function ver(x){var m=x.querySelector('meta[name=jr-ver]');return m&&m.content;}
function toast(t){var b=document.createElement('div');b.className='jr-toast';b.setAttribute('role','status');b.textContent=t;document.body.append(b);setTimeout(function(){b.remove();},5000);}
// Odam biror narsa bilan band bo'lsa, avtomatik yangilanish kutadi: oyna ochiq yoki planga saqlanmagan narsa yozilgan.
var dirty=false;addEventListener('input',function(e){if(e.target.closest&&e.target.closest('#plan-edit'))dirty=true;},true);
function busyNow(){var a=document.activeElement;return dirty||!!document.querySelector('dialog[open],.dp.open,.tp.open')||!!(a&&a.matches('input,select,textarea')&&a.closest('#plan-edit'));}
function run(list,keep){list.forEach(function(s){if(s.type||(keep&&s.hasAttribute('data-once')))return;
  var n=document.createElement('script');n.textContent=s.textContent;if(s.isConnected&&s.ownerDocument===document){s.replaceWith(n);}else{document.body.append(n);n.remove();}});}
function swap(doc,url){
  var main=document.querySelector('main'),nm=document.importNode(doc.querySelector('main'),true),door=document.getElementById('door'),nd=nm.querySelector('#door'),
      open=[].map.call(document.querySelectorAll('details[open]'),function(x){return x.id;}),y=scrollY,id=(document.activeElement||{}).id;
  off.forEach(function(f){f();});off=[];dirty=false;
  if(door&&nd){['net','goal','at','posts'].forEach(function(k){door.dataset[k]=nd.dataset[k];});nd.replaceWith(door);}
  main.replaceWith(nm);document.title=doc.title;
  nm.querySelectorAll('details').forEach(function(x){if(x.id&&open.indexOf(x.id)>=0)x.open=true;});
  history.replaceState(null,'',url);cur=location.pathname+location.search;
  run([].slice.call(nm.querySelectorAll('script')),door&&nd);
  run([].filter.call(doc.querySelectorAll('body script'),function(s){return !s.closest('main');}),door&&nd);
  scrollTo(0,y);var f=id&&document.getElementById(id);if(f&&f!==document.activeElement)f.focus({preventScroll:true});
  if(door&&nd)door.dispatchEvent(new Event('base'));}
function go(href,o){
  o=o||{};var my=++seq,u=new URL(href,location.href),hash=u.hash||location.hash;root.classList.add('jr-busy');
  return fetch(u.pathname+u.search,{credentials:'same-origin'}).then(function(r){return r.text().then(function(t){
    if(my!==seq)return;
    var doc=new DOMParser().parseFromString(t,'text/html'),fin=new URL(r.url);fin.searchParams.delete('refresh');var to=fin.pathname+fin.search+hash;
    if(!r.ok||!doc.querySelector('main #tb-form')){if(o.push){location.href=u.href;return;}throw 0;}
    if(ver(doc)!==ver(document)){location.replace(to);return;}
    if(o.auto&&busyNow())return false;
    if(o.push)history.pushState(null,'',to);swap(doc,to);root.classList.remove('jr-busy');return true;});})
  .catch(function(){if(my!==seq)return;root.classList.remove('jr-busy');if(o.push)location.href=u.href;else if(!o.auto)toast("Yangilab bo'lmadi. Hozircha oldingi ma'lumot turibdi.");return false;});}
// Kimdir kirdi yoki chiqdi: raqam va grafiklar ham shu vaqtdan yangi ma'lumot bilan almashadi (ko'pi bilan daqiqada bir marta).
var last=0,wt=0,want=0;
function need(at){
  want=Math.max(want,at||0);clearTimeout(wt);
  var door=document.getElementById('door'),have=door&&door.dataset.at?Date.parse(door.dataset.at)/1000:0;
  if(!have||have>=want)return;
  wt=setTimeout(function(){if(document.hidden||busyNow()||root.classList.contains('jr-busy')){wt=setTimeout(need,4000);return;}
    last=Date.now();var u=new URL(location.href);u.searchParams.delete('refresh');u.searchParams.set('v',Math.ceil(want));
    go(u.toString(),{auto:true}).then(function(){need();});},Math.max(1500,last+60000-Date.now()));}
addEventListener('popstate',function(){if(location.pathname+location.search!==cur)go(location.href);});
return {on:on,every:every,after:after,go:go,busy:busyNow,need:need};
})();</script>"""


def _page(title: str, body: list[str]) -> str:
    # Dizayn yoki skriptlar yangilangan bo'lsa, yengil yangilash o'rniga sahifa bir marta to'liq ochiladi.
    code = CSS + charts.CSS + door.CSS + impact.CSS + impact.SCRIPT + charts.SCRIPT + door.SCRIPT + scenes.SCRIPT + SOFT_SCRIPT + TABS_SCRIPT + PLAN_SCRIPT
    version = hashlib.sha256(code.encode()).hexdigest()[:12]
    return (
        "<!doctype html><html lang='uz'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1,viewport-fit=cover'>"
        "<meta name='claude:viewport-fit-sides' content='cover'>"
        f"<title>{html.escape(title)} tahlili</title>"
        "<link rel='stylesheet' href='https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500;600"
        "&family=IBM+Plex+Sans:wght@400;600&display=swap'>"
        f"<meta name='jr-ver' content='{version}'><style>{CSS}{charts.CSS}{door.CSS}{impact.CSS}</style>{SOFT_SCRIPT}</head>"
        f"<body><main>{''.join(body)}</main>{charts.SCRIPT}</body></html>"
    )


def to_json(r: dict[str, Any]) -> str:
    return json.dumps(r, ensure_ascii=False, indent=2, default=str)
