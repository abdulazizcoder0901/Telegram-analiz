"""Interaktiv grafiklar: ma'lumot sahifaga JSON bo'lib joylanadi, brauzerda chiziladi.

Har bir grafikda "Chiziqli / Ustunli" tanlovi bor (tanlov brauzerda eslab qolinadi), sichqoncha, barmoq
yoki strelkalar bilan yurganda o'sha nuqtaning qiymati chiqadi. Yozuvlar har qanday ekranda bir xil o'lchamda.
"""

from __future__ import annotations

import html
import json
from datetime import date
from typing import Any

MONTHS = ["", "yan", "fev", "mar", "apr", "may", "iyun", "iyul", "avg", "sen", "okt", "noy", "dek"]
WEEKDAYS = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]

_ICONS = {
    "line": "<svg viewBox='0 0 16 16' width='15' height='15' fill='none' stroke='currentColor' stroke-width='1.8' "
            "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M2 11l4-4 3 2.5L14 4'/></svg>",
    "bar": "<svg viewBox='0 0 16 16' width='15' height='15' fill='currentColor' aria-hidden='true'>"
           "<rect x='2' y='8' width='3' height='6' rx='1'/><rect x='6.5' y='3' width='3' height='11' rx='1'/>"
           "<rect x='11' y='6' width='3' height='8' rx='1'/></svg>",
}


def day_label(d: date) -> str:
    return f"{d:%d.%m}"


def day_title(d: date) -> str:
    """Kursor ostidagi oynaning sarlavhasi: '25-dek, juma'."""
    return f"{d.day}-{MONTHS[d.month]}, {WEEKDAYS[d.weekday()]}"


def series(name: str, values: list[Any], tone: str = "acc", sign: str = "", neg: bool = False) -> dict[str, Any]:
    """Bitta qator. ``tone``: acc | up | down | lead; ``neg`` — ustunli ko'rinishda nol chizig'idan pastga."""
    return {"n": name, "v": values, "c": tone, "g": sign, "neg": neg}


def chart_card(key: str, title: str, labels: list[str], rows: list[dict[str, Any]], *, mode: str = "bar",
               titles: list[str] | None = None, extra: list[dict[str, Any]] | None = None,
               weak: set[int] | None = None, from_min: bool = False, note: str = "", height: int = 230) -> str:
    """Grafikli kartochka. ``extra`` — faqat kursor ostida chiqadigan qatorlar ({"n": nom, "v": [matn]}).

    ``from_min`` — o'q noldan emas, eng kichik qiymatdan boshlanadi (jami obunachilar kabi katta sonlar uchun).
    """
    if not labels or not any(v is not None for s in rows for v in s["v"]):
        return ""
    spec = {"k": key, "m": mode, "l": labels, "t": titles or labels, "s": rows, "x": extra or [],
            "w": sorted(weak or ()), "lo": from_min, "h": height}
    data = json.dumps(spec, ensure_ascii=False).replace("<", "\\u003c")
    seg = "".join(
        f"<button type='button' data-m='{m}' aria-pressed='{'true' if m == mode else 'false'}'>{_ICONS[m]}{label}</button>"
        for m, label in (("line", "Chiziqli"), ("bar", "Ustunli")))
    legend = ""
    if len(rows) > 1:
        legend = "<div class='legend'>" + "".join(
            f"<span><i class='c-{s['c']}'></i>{html.escape(s['n'])}</span>" for s in rows) + "</div>"
    return (f"<div class='card cx-card'><div class='cx-h'><h2>{html.escape(title)}</h2>"
            f"<div class='seg' role='group' aria-label=\"Grafik ko'rinishi\">{seg}</div></div>{legend}"
            f"<div class='cx' role='group' tabindex='0' style='height:{height}px' "
            f"aria-label='{html.escape(title, quote=True)}. Strelkalar bilan qiymatlarni ko‘ring'>"
            f"<script type='application/json'>{data}</script></div>"
            + (f"<p class='muted note'>{html.escape(note)}</p>" if note else "")
            + ("<p class='muted note cx-lo' hidden></p>" if from_min else "") + "</div>")


CSS = """
.cx-h{display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap;margin-bottom:12px}.cx-h h2{margin:0}
.seg{display:inline-flex;gap:2px;padding:3px;border-radius:11px;background:var(--well);border:1px solid var(--line)}
.seg button{display:inline-flex;align-items:center;gap:6px;min-height:32px;padding:0 11px;border:0;border-radius:8px;background:none;color:var(--muted);font:600 13px var(--font-body);cursor:pointer;transition:background .18s,color .18s}
.seg button:hover{color:var(--fg)}.seg button[aria-pressed=true]{background:var(--card);color:var(--fg);box-shadow:0 1px 4px rgba(0,0,0,.22)}
.seg button[aria-pressed=true] svg{color:var(--hot)}
.seg button:focus-visible,.cx:focus-visible{outline:2px solid var(--hot);outline-offset:2px}
.cx{position:relative;touch-action:pan-y;border-radius:8px}.cx>svg{display:block;width:100%;height:100%;overflow:visible}
.cx text{font:500 11.5px var(--font-body);fill:var(--muted);font-variant-numeric:tabular-nums}
.cx .gr{stroke:var(--line);stroke-width:1}.cx .ax{stroke:var(--muted);stroke-opacity:.45;stroke-width:1}
.c-acc{--c:var(--accent)}.c-up{--c:var(--good)}.c-down{--c:var(--bad)}.c-lead{--c:var(--hot)}
.legend i,.cx-tip i{background:var(--c)}
.cx .b{fill:var(--c);transition:opacity .15s,fill .15s}.cx .b.weak{fill-opacity:.32}
.cx .st{fill:none;stroke:var(--c);stroke-width:2.2;stroke-linejoin:round;stroke-linecap:round}
.cx .dt{fill:var(--c);stroke:var(--card);stroke-width:2}.cx .dt.weak{fill-opacity:.4}
.cx.hv .b:not(.on){opacity:.42}.cx .b.c-acc.on{fill:var(--hot);fill-opacity:1}
.cx .xh{stroke:var(--fg);stroke-opacity:.35;stroke-width:1;opacity:0}.cx.hv .xh{opacity:1}
.cx .hd{fill:var(--c);stroke:var(--card);stroke-width:2.5;opacity:0}.cx.hv .hd.on{opacity:1}
.cx.in .b{animation:cx-up .5s cubic-bezier(.2,.8,.2,1) both;transform-box:fill-box;transform-origin:50% 100%}
.cx.in .b.neg{transform-origin:50% 0}.cx.in .st{stroke-dasharray:1;animation:cx-dr .8s ease both}.cx.in .ar,.cx.in .dt{animation:cx-fd .7s ease .25s both}
@keyframes cx-up{from{transform:scaleY(0)}}@keyframes cx-dr{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}@keyframes cx-fd{from{opacity:0}}
.cx-tip{position:absolute;z-index:6;top:0;left:0;pointer-events:none;min-width:112px;max-width:240px;padding:9px 12px;border-radius:11px;background:var(--pop);border:1px solid var(--line);box-shadow:0 12px 30px -10px rgba(0,0,0,.5);opacity:0;transition:opacity .12s,transform .12s ease-out;font-size:13px;line-height:1.35}
.cx-tip.on{opacity:1}.cx-tip p{margin:0 0 5px;color:var(--muted);white-space:nowrap}
.cx-tip div{display:flex;align-items:center;gap:8px;white-space:nowrap}.cx-tip i{width:12px;height:3px;border-radius:2px;flex:none}
.cx-tip b{font:600 15px var(--font-num);font-variant-numeric:tabular-nums}.cx-tip span{color:var(--muted)}
.heat rect[data-t]{cursor:default}.heat rect[data-t]:hover{stroke:var(--hot);stroke-width:2}
@media (max-width:560px){.seg button{min-height:36px}}
@media (prefers-reduced-motion:reduce){.cx *,.cx-tip{animation:none!important;transition:none!important}}
"""

SCRIPT = r"""<script>(function(){
var NS='http://www.w3.org/2000/svg';
function S(p,tag,a,cls){var e=document.createElementNS(NS,tag);for(var k in a)e.setAttribute(k,a[k]);if(cls)e.setAttribute('class',cls);p.appendChild(e);return e;}
function H(p,tag,txt,cls){var e=document.createElement(tag);if(txt!=null)e.textContent=txt;if(cls)e.className=cls;p.appendChild(e);return e;}
function fmt(v){var r=Math.round(v*10)/10,p=String(Math.abs(r)).split('.');
  return (r<0?'−':'')+p[0].replace(/\B(?=(\d{3})+$)/g,'\u00a0')+(p[1]?'.'+p[1]:'');}
function nice(x){var p=Math.pow(10,Math.floor(Math.log10(x))),f=x/p;return Math.max(1,(f<=1?1:f<=2?2:f<=2.5&&p>=10?2.5:f<=5?5:10)*p);}
function save(k,v){try{localStorage.setItem('cx-'+k,v);}catch(e){}}
function load(k){try{return localStorage.getItem('cx-'+k);}catch(e){return null;}}
document.querySelectorAll('.cx').forEach(function(box){
  var c=JSON.parse(box.querySelector('script').textContent),card=box.closest('.cx-card'),n=c.l.length,
      saved=load(c.k),mode=saved==='line'||saved==='bar'?saved:c.m,W=0,G={},cur=-1,svg,
      tip=H(box,'div',null,'cx-tip'),lo=card.querySelector('.cx-lo');
  function draw(anim){
    W=box.clientWidth;if(!W)return;
    if(svg)svg.remove();svg=document.createElementNS(NS,'svg');svg.setAttribute('aria-hidden','true');box.insertBefore(svg,tip);
    var bar=mode==='bar',up=[],dn=[];
    c.s.forEach(function(s){var to=bar&&s.neg?dn:up;s.v.forEach(function(v){if(v!=null)to.push(v);});});
    var hi=Math.max.apply(null,up.concat(0)),low=dn.length?-Math.max.apply(null,dn.concat(0)):0;
    if(c.lo){low=Math.min.apply(null,up);if(hi===low){hi+=1;low-=1;}}
    if(hi===low)hi=low+1;
    var st=nice((hi-low)/4),y0=Math.floor(low/st)*st,y1=Math.ceil(hi/st)*st,ticks=[];
    for(var t=y0;t<=y1+st/1e6;t+=st)ticks.push(Math.abs(t)<st/1e6?0:t);
    function tl(v){return dn.length?(v>0?'+':'')+fmt(v):fmt(v);}
    var L=Math.max.apply(null,ticks.map(function(v){return tl(v).length;}))*6.7+12,R=8,T=12,B=26,h=c.h-T-B,bw=(W-L-R)/n;
    function X(i){return L+bw*i+bw/2;}function Y(v){return T+h*(1-(v-y0)/(y1-y0));}
    G={L:L,bw:bw,X:X,Y:Y};
    ticks.forEach(function(v){S(svg,'line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v)},v===0&&dn.length?'ax':'gr');
      S(svg,'text',{x:L-9,y:Y(v)+4,'text-anchor':'end'}).textContent=tl(v);});
    var lw=Math.max.apply(null,c.l.map(function(x){return x.length;}))*6.6+12,k=Math.max(1,Math.ceil(lw/bw));
    c.l.forEach(function(x,i){if(i%k===0)S(svg,'text',{x:X(i),y:c.h-6,'text-anchor':'middle'}).textContent=x;});
    S(svg,'line',{x1:0,x2:0,y1:T,y2:T+h},'xh');
    var weak={};c.w.forEach(function(i){weak[i]=1;});
    c.s.forEach(function(s,si){
      if(bar){
        var groups=c.s.filter(function(q){return !q.neg;}).length,g=s.neg?1:groups,w=Math.max(2,Math.min(26,bw*.68)/g-(g>1?1:0)),base=Y(c.lo?y0:0);
        s.v.forEach(function(v,i){if(!v)return;
          var y=Y(s.neg?-v:v),x=X(i)-(w*g)/2+(g>1?w*si:0),a=Math.abs(y-base),r=Math.min(4,w/2,a),d=s.neg?1:-1;
          S(svg,'path',{d:'M'+x+' '+base+'V'+(y-d*r)+'Q'+x+' '+y+' '+(x+r)+' '+y+'H'+(x+w-r)+'Q'+(x+w)+' '+y+' '+(x+w)+' '+(y-d*r)+'V'+base+'Z','data-i':i,
            style:'animation-delay:'+Math.round(i*180/n)+'ms'},'b c-'+s.c+(s.neg?' neg':'')+(weak[i]?' weak':''));});
      }else{
        var run=[],runs=[];s.v.forEach(function(v,i){if(v==null){if(run.length)runs.push(run);run=[];}else run.push([X(i),Y(v),i]);});if(run.length)runs.push(run);
        runs.forEach(function(p){var d=p.map(function(q,j){return (j?'L':'M')+q[0].toFixed(1)+' '+q[1].toFixed(1);}).join('');
          if(c.s.length===1){var id='g-'+c.k,df=S(svg,'linearGradient',{id:id,x1:0,x2:0,y1:0,y2:1},'c-'+s.c);
            S(df,'stop',{offset:0,style:'stop-color:var(--c);stop-opacity:.3'});S(df,'stop',{offset:1,style:'stop-color:var(--c);stop-opacity:.02'});
            S(svg,'path',{d:d+'L'+p[p.length-1][0]+' '+(T+h)+'L'+p[0][0]+' '+(T+h)+'Z',fill:'url(#'+id+')'},'ar');}
          S(svg,'path',{d:d,pathLength:1},'st c-'+s.c);
          p.forEach(function(q,j){if(weak[q[2]]||p.length===1||(runs[runs.length-1]===p&&j===p.length-1&&!c.w.length))
            S(svg,'circle',{cx:q[0],cy:q[1],r:4.5},'dt c-'+s.c+(weak[q[2]]?' weak':''));});});
        S(svg,'circle',{r:5.5},'hd c-'+s.c);
      }});
    if(lo){lo.hidden=!bar;lo.textContent="Farq ko'rinishi uchun ustunlar noldan emas, "+fmt(y0)+' dan boshlanadi.';}
    box.classList.remove('in');if(anim){void box.offsetWidth;box.classList.add('in');}
    if(cur>=0)show(cur);
  }
  function show(i){
    cur=i;box.classList.add('hv');
    svg.querySelectorAll('.b').forEach(function(b){b.classList.toggle('on',+b.dataset.i===i);});
    var x=G.X(i),xh=svg.querySelector('.xh'),top=1e9;xh.setAttribute('x1',x);xh.setAttribute('x2',x);xh.style.display=mode==='line'?'':'none';
    svg.querySelectorAll('.hd').forEach(function(d,j){var v=c.s[j].v[i];d.classList.toggle('on',v!=null);
      if(v!=null){d.setAttribute('cx',x);d.setAttribute('cy',G.Y(v));}});
    tip.textContent='';H(tip,'p',c.t[i]);
    c.s.forEach(function(s){var v=s.v[i],r=H(tip,'div');H(r,'i',null,'c-'+s.c);H(r,'b',v==null?'—':(v?s.g:'')+fmt(v));H(r,'span',s.n);
      if(v!=null)top=Math.min(top,G.Y(mode==='bar'&&s.neg?0:v));});
    c.x.forEach(function(e){if(e.v[i]==null||e.v[i]==='')return;var r=H(tip,'div');H(r,'b',e.v[i]);H(r,'span',e.n);});
    var tw=tip.offsetWidth,th=tip.offsetHeight,left=x+14;if(left+tw>W)left=x-14-tw;if(left<0)left=Math.max(0,Math.min(W-tw,x-tw/2));
    tip.style.transform='translate('+Math.round(left)+'px,'+Math.round(Math.max(-6,Math.min(c.h-th,(top===1e9?0:top)-th/2)))+'px)';
    tip.classList.add('on');
  }
  function hide(){cur=-1;box.classList.remove('hv');tip.classList.remove('on');}
  function at(e){if(!svg)return;var i=Math.floor((e.clientX-box.getBoundingClientRect().left-G.L)/G.bw);show(Math.max(0,Math.min(n-1,i)));}
  box.addEventListener('pointermove',at);box.addEventListener('pointerdown',at);
  box.addEventListener('pointerleave',function(e){if(e.pointerType==='mouse')hide();});
  document.addEventListener('pointerdown',function(e){if(!box.contains(e.target))hide();});
  box.addEventListener('blur',hide);
  box.addEventListener('keydown',function(e){var d={ArrowLeft:-1,ArrowRight:1}[e.key];if(e.key==='Escape')return hide();if(!d||!svg)return;
    e.preventDefault();show(cur<0?(d>0?0:n-1):Math.max(0,Math.min(n-1,cur+d)));});
  function press(){card.querySelectorAll('.seg button').forEach(function(b){b.setAttribute('aria-pressed',b.dataset.m===mode);});}
  card.querySelectorAll('.seg button').forEach(function(b){b.addEventListener('click',function(){
    if(mode===b.dataset.m)return;mode=b.dataset.m;save(c.k,mode);press();draw(true);});});
  press();
  // Birinchi marta ekranga kirganda o'sib chiqadi; o'lcham o'zgarsa shunchaki qayta chiziladi.
  var seen=false,io=new IntersectionObserver(function(es){if(es[0].isIntersecting&&box.clientWidth){seen=true;io.disconnect();draw(true);}},{threshold:.15});io.observe(box);
  new ResizeObserver(function(){if(box.clientWidth&&box.clientWidth!==W)draw(!seen);}).observe(box);
});
var ht;document.querySelectorAll('.heat').forEach(function(g){
  function on(e){var r=e.target.closest('rect[data-t]');if(!r){if(ht)ht.classList.remove('on');return;}
    if(!ht)ht=H(document.body,'div',null,'cx-tip');ht.style.position='fixed';ht.style.zIndex=40;ht.textContent='';
    var p=r.dataset.t.split('|');H(ht,'p',p[0]);var d=H(ht,'div');H(d,'b',p[1]);H(d,'span',p[2]);
    var b=r.getBoundingClientRect(),x=Math.min(innerWidth-ht.offsetWidth-8,Math.max(8,b.left+b.width/2-ht.offsetWidth/2));
    ht.style.transform='translate('+x+'px,'+(b.top-ht.offsetHeight-8)+'px)';ht.classList.add('on');}
  g.addEventListener('pointermove',on);g.addEventListener('pointerdown',on);
  g.addEventListener('pointerleave',function(){if(ht)ht.classList.remove('on');});});
addEventListener('scroll',function(){if(ht)ht.classList.remove('on');},{passive:true});
})();</script>"""
