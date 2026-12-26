"""Eshikdan tashqari ikki sahna: "Daraxt" (oydagi sof o'sish) va "Xona" (harorat — kanalning ahvoli).

Ikkalasi ham hodisalarni va hisobni ``door.SCRIPT`` dan oladi; bu yerda faqat chizish.
"""

from __future__ import annotations

PLANE = "M-13 0.6L13-10.4L8.6 11.2L1.2 5.6L-3 9.8L-3.8 3.4L7.4-5.4L-6.2 2.6Z"  # qog'oz samolyot


def _snow(n: int, cls: str) -> str:
    out = []
    for i in range(n):
        x, r = 180 + (i * 37) % 106, 1.2 + (i * 7 % 5) * .3
        out.append(f"<circle class='{cls}' cx='{x}' cy='44' r='{r:.1f}' "
                   f"style='animation-delay:-{i * .67 % 5:.2f}s;animation-duration:{4 + i % 4}s'/>")
    return "".join(out)


def tree() -> str:
    return "<div class='sc sc-tree' data-s='tree' hidden><i class='tr-sky'></i><canvas></canvas></div>"


def room() -> str:
    rain = "".join(f"<path class='rm-drop' d='M{184 + i * 13 % 104} 40l-3 9' style='animation-delay:-{i * .13:.2f}s'/>" for i in range(12))
    flow = "".join(f"<path d='M{352 + i * 24} 80q-9 20 0 38t-4 38' style='animation-delay:-{i * .4:.1f}s'/>" for i in range(5))
    ice = "".join(f"<path d='M{348 + i * 17} 76h8l-4 {9 + i * 5 % 11}z'/>" for i in range(7))
    return f"""<div class='sc sc-room' data-s='room' hidden><svg viewBox='0 0 640 290' preserveAspectRatio='xMidYMid slice' aria-hidden='true'>
<defs><linearGradient id='rmH' x1='0' y1='0' x2='.6' y2='1'><stop offset='0' stop-color='#5cc4f2'/><stop offset='1' stop-color='#2390cc'/></linearGradient>
<clipPath id='rmW'><rect x='178' y='42' width='112' height='118' rx='5'/></clipPath></defs>
<rect width='640' height='290' fill='var(--rm-wall)'/><rect y='226' width='640' height='64' fill='var(--dr-f1)'/><rect y='222' width='640' height='6' fill='var(--dr-trim)' opacity='.6'/>
<ellipse cx='345' cy='262' rx='170' ry='19' fill='var(--rm-rug)'/>
<g class='rm-win'><rect x='170' y='34' width='128' height='134' rx='9' fill='var(--rm-frame)'/><g clip-path='url(#rmW)'>
<rect class='rm-sky' x='178' y='42' width='112' height='118'/><circle class='rm-sun' cx='262' cy='70' r='13'/>
<path class='rm-hill' d='M178 142q30-22 58-8t54-10v36H178z'/>
<g class='rm-tree'><path d='M210 146v-26' stroke='#6b4a33' stroke-width='4'/><circle cx='210' cy='112' r='15'/><circle cx='200' cy='119' r='9'/><circle cx='221' cy='119' r='9'/></g>
<g class='rm-snow'>{_snow(18, 'rm-fl')}</g><g class='rm-rain'>{rain}</g>
<g class='rm-frost'><path d='M178 160v-34q10 22 34 34zM290 42v32q-8-22-32-32zM178 42h26q-20 6-26 26zM290 160h-28q22-6 28-28z'/></g></g>
<path d='M234 42v118M178 100h112' stroke='var(--rm-frame)' stroke-width='5'/><rect x='162' y='164' width='144' height='9' rx='4' fill='var(--rm-frame)'/></g>
<g class='rm-side'><rect x='520' y='96' width='92' height='132' rx='6' fill='var(--dr-wood)'/><path d='M527 138h78M527 180h78' stroke='#0004' stroke-width='5'/>
<path d='M533 135v-28M541 135v-32M549 135v-25M566 135l8-30' stroke='var(--hot)' stroke-width='6'/><path d='M560 177v-26M568 177v-31M576 177v-24M584 177v-29' stroke='#4aa3d8' stroke-width='6'/><circle cx='540' cy='168' r='9' fill='#3f9a68'/><rect x='533' y='172' width='14' height='6' fill='var(--dr-pot)'/>
<path d='M74 230q-6-40-30-52 26 4 32 30 0-44 24-62-8 34-16 84z' fill='var(--dr-leafc)'/><path d='M58 226h38l-5 34H63z' fill='var(--dr-pot)'/></g>
<g class='rm-ac'><rect x='336' y='32' width='134' height='44' rx='10' fill='#eef3f8'/><rect x='336' y='32' width='134' height='44' rx='10' fill='none' stroke='#0002'/><path d='M348 66h110' stroke='#9fb0c1' stroke-width='5' stroke-linecap='round'/>
<circle class='rm-led' cx='350' cy='46' r='3.4'/><text x='458' y='54' text-anchor='end' class='rm-deg'>—</text></g>
<g class='rm-flow'>{flow}</g><g class='rm-ice'>{ice}</g>
<g class='rm-wet'><path d='M360 82q-4 7 0 9 4-2 0-9zM420 82q-4 7 0 9 4-2 0-9z'/></g>
<g><path d='M296 262v-64q0-28 26-28h66q26 0 26 28v64z' fill='var(--rm-chair)'/><path d='M284 214q0-13 13-13t13 13v48h-26zM400 214q0-13 13-13t13 13v48h-26z' fill='var(--rm-chair2)'/><rect x='308' y='236' width='94' height='26' rx='7' fill='var(--rm-chair2)'/></g>
<g class='rm-man'><g class='rm-body'>
<path d='M336 246q-2 14-6 24M372 246q2 14 6 24' stroke='#2b4a66' stroke-width='13' stroke-linecap='round' fill='none'/><path d='M322 274h12M374 274h12' stroke='#f4f7fa' stroke-width='9' stroke-linecap='round'/>
<path d='M327 246q-3-52 27-52t27 52q-27 9-54 0z' fill='#f3f6fa'/><g transform='translate(354 226) scale(.78)'><path d='{PLANE}' fill='#2fa4de'/></g>
<g class='rm-arms a-ok' stroke='#dfe7ef' stroke-width='11' stroke-linecap='round' fill='none'><path d='M334 208q-15 14-9 32'/><path d='M374 208q15 14 9 32'/></g>
<g class='rm-arms a-up' stroke='#dfe7ef' stroke-width='11' stroke-linecap='round' fill='none'><path d='M334 208q-20-6-26-30'/><path d='M374 208q20-6 26-30'/></g>
<g class='rm-arms a-hug' stroke='#dfe7ef' stroke-width='11' stroke-linecap='round' fill='none'><path d='M334 208q-10 22 30 22'/><path d='M374 208q10 14-28 24'/></g>
<circle cx='354' cy='160' r='38' fill='url(#rmH)'/><ellipse cx='341' cy='138' rx='12' ry='6' fill='#fff' opacity='.28' transform='rotate(-24 341 138)'/>
<path class='rm-frz' d='M320 146q34-42 68 0-12-6-20 1-8-9-16 0-9-8-15 1-9-6-17-2z' fill='#e9f7ff'/>
<g class='rm-eyes' fill='#fff'><circle cx='341' cy='158' r='7.5'/><circle cx='367' cy='158' r='7.5'/></g><g class='rm-pup' fill='#123247'><circle cx='342' cy='159' r='3.7'/><circle cx='366' cy='159' r='3.7'/></g>
<g class='rm-cheek' fill='#ff8f8f' opacity='.6'><circle cx='329' cy='171' r='5'/><circle cx='379' cy='171' r='5'/></g>
<g fill='none' stroke='#123247' stroke-width='3.2' stroke-linecap='round'><path class='m-good' d='M343 173q11 12 22 0'/><path class='m-ok' d='M346 176h16'/><path class='m-bad' d='M343 180q3-6 6 0t6 0 6 0 5-1'/></g>
<g class='rm-scarf'><path d='M324 192q30 14 60 0l2 11q-32 14-64 0z' fill='var(--hot)'/><path d='M370 202l9 28h-12l-7-26z' fill='var(--hot)'/></g>
<g class='rm-sweat' fill='#bfe8ff'><path d='M322 150q-6 9 0 12 6-3 0-12zM389 146q-6 9 0 12 6-3 0-12z'/></g></g>
<g class='rm-puff' fill='#fff'><circle cx='312' cy='176' r='6'/><circle cx='303' cy='171' r='8'/></g></g>
<g><rect x='226' y='226' width='56' height='7' rx='3' fill='var(--dr-wood)'/><path d='M234 233v34M274 233v34' stroke='var(--dr-wood2)' stroke-width='5'/><rect x='240' y='209' width='19' height='17' rx='4' fill='#f3f6fa'/><path d='M259 213q8 0 8 5t-8 5' fill='none' stroke='#f3f6fa' stroke-width='3'/>
<g class='rm-steam' fill='none' stroke='#fff' stroke-width='2.4' stroke-linecap='round'><path d='M245 204q-4-6 0-11t0-10'/><path d='M254 204q-4-6 0-11t0-10'/></g></g>
<rect class='rm-tint' width='640' height='290'/></svg></div>"""


CSS = """
.sc{position:absolute;inset:0;z-index:4}.sc[hidden]{display:none}.sc svg,.sc canvas{display:block;width:100%;height:100%;position:relative}
.dr-tabs{margin-left:auto}.door .cx-h{flex-wrap:wrap;row-gap:10px}
.sc-chip{position:absolute;left:50%;top:14px;z-index:6;transform:translate(-50%,-14px);opacity:0;transition:opacity .25s,transform .35s cubic-bezier(.3,1.5,.5,1);display:grid;padding:6px 14px;border-radius:11px;background:var(--pop);border:1px solid var(--line);box-shadow:0 10px 24px -10px #0009;text-align:center;white-space:nowrap;font-size:12.5px;line-height:1.3;pointer-events:none}
.sc-chip.on{opacity:1;transform:translate(-50%,0)}.sc-chip b{font-size:15px;max-width:210px;overflow:hidden;text-overflow:ellipsis}.sc-chip span{font-weight:600;color:var(--good)}.sc-chip.leave span{color:var(--bad)}
.dr-scene[data-m=tree] .dr-stop,.dr-scene[data-m=room] .dr-stop{top:auto;bottom:10px}.dr-scene[data-m=room] .sc-chip{top:74px;left:55%}
.tr-sky{position:absolute;inset:0;background:linear-gradient(#bfe0fa,#eaf5fd 80%)}
.sc-tree.s-spring .tr-sky{background:linear-gradient(#bfe3f7,#fdeef3 80%)}.sc-tree.s-autumn .tr-sky{background:linear-gradient(#cfdfee,#fbe9d3 80%)}.sc-tree.s-winter .tr-sky{background:linear-gradient(#cddcec,#f1f6fb 80%)}
.sc-room{--rm-wall:#e6edf6;--rm-frame:#fff;--rm-rug:#d9b48f;--rm-chair:#d9854b;--rm-chair2:#c06f38}
:root[data-theme="dark"] .sc-room{--rm-wall:#1b2942;--rm-frame:#3a4f73;--rm-rug:#5a3f33;--rm-chair:#a85f31;--rm-chair2:#8a4c26}
:root[data-theme="dark"] .tr-sky,:root[data-theme="dark"] .sc-tree[class] .tr-sky{background:radial-gradient(circle at 82% 20%,#f4efd8 0 13px,transparent 14px),radial-gradient(circle at 82% 20%,#f4efd833 0 30px,transparent 46px),linear-gradient(#111d36,#27395c 82%)}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .sc-room{--rm-wall:#1b2942;--rm-frame:#3a4f73;--rm-rug:#5a3f33;--rm-chair:#a85f31;--rm-chair2:#8a4c26}
:root:not([data-theme="light"]) .tr-sky,:root:not([data-theme="light"]) .sc-tree[class] .tr-sky{background:radial-gradient(circle at 82% 20%,#f4efd8 0 13px,transparent 14px),radial-gradient(circle at 82% 20%,#f4efd833 0 30px,transparent 46px),linear-gradient(#111d36,#27395c 82%)}}
.rm-deg{font:700 19px var(--font-num);fill:#1c4a6b}.rm-led{fill:#2fbf7f}.v-bad .rm-led{fill:#e5484d;animation:rm-blink 1s steps(2) infinite}.v-bad .rm-deg{fill:#b3363a}
.rm-sky{fill:#9fc4e4}.s-winter .rm-sky{fill:#7f9ab8}.s-autumn .rm-sky{fill:#93a5b5}.s-spring .rm-sky{fill:#a7d8f5}.s-summer .rm-sky{fill:#7cc7f5}
.rm-hill{fill:#7bb661}.s-winter .rm-hill{fill:#f3f8fd}.s-autumn .rm-hill{fill:#b98d4c}.rm-tree circle{fill:#4f9f57}.s-winter .rm-tree circle{fill:#dcebf6}.s-autumn .rm-tree circle{fill:#d97b32}.s-spring .rm-tree circle{fill:#f0a6bf}
.rm-sun{fill:#ffd65c;display:none}.s-summer .rm-sun,.s-spring .rm-sun{display:inline}.rm-snow,.rm-rain,.rm-frost{display:none}.s-winter .rm-snow,.s-autumn .rm-rain{display:inline}.s-winter.v-bad .rm-frost,.s-autumn.v-bad .rm-frost{display:inline}.rm-frost{fill:#ffffffc9}
.rm-fl{fill:#fff;animation:rm-fall 5s linear infinite}.rm-drop{stroke:#dcecf8;stroke-width:1.6;animation:rm-fall .9s linear infinite}
.rm-flow path{fill:none;stroke:#ff9d4d;stroke-width:4;stroke-linecap:round;stroke-dasharray:16 90;animation:rm-air 1.9s linear infinite}.t-hot .rm-flow path{stroke:#7cc9ff}
.rm-flow{opacity:.75;transition:opacity .8s}.v-ok .rm-flow{opacity:.4}.v-bad .rm-flow{opacity:0}.boost .rm-flow{opacity:1}.boost .rm-flow path{animation-duration:.75s;stroke-width:6}
.rm-ice,.rm-wet,.rm-frz,.rm-scarf,.rm-sweat,.rm-puff,.rm-arms,.rm-steam,.m-good,.m-ok,.m-bad{display:none}.rm-ice{fill:#d9f1ff}.rm-wet{fill:#8fd0f5}
.t-cold.v-bad .rm-ice,.t-cold.v-bad .rm-frz,.t-cold.v-bad .rm-scarf,.t-cold.v-ok .rm-scarf,.t-cold.v-bad .rm-puff,.t-hot.v-bad .rm-wet,.t-hot.v-bad .rm-sweat,.t-hot.v-ok .rm-sweat,.t-cold.v-good .rm-steam,.t-cold.v-ok .rm-steam{display:inline}
.v-good .m-good,.v-ok .m-ok,.v-bad .m-bad,.v-good .a-ok,.v-ok .a-ok,.v-bad .a-ok{display:inline}.t-cold.v-bad .a-ok{display:none}.t-cold.v-bad .a-hug{display:inline}
.boost .rm-arms,.boost .m-ok,.boost .m-bad{display:none!important}.boost .a-up,.boost .m-good{display:inline!important}
.gust .rm-arms,.gust .m-ok,.gust .m-good{display:none!important}.gust .a-hug,.gust .m-bad{display:inline!important}
.v-bad .rm-cheek{opacity:0}.t-cold.v-bad .rm-body,.gust .rm-body{animation:rm-shiver .16s linear infinite alternate}.v-good .rm-body,.v-ok .rm-body{animation:rm-breathe 3.4s ease-in-out infinite alternate;transform-origin:354px 262px}.boost .rm-body{animation:rm-hop .34s ease-in-out infinite alternate}
.v-bad .rm-ac{animation:rm-rattle .22s linear infinite alternate}.rm-puff{animation:rm-puff 2.6s ease-out infinite}.rm-steam path{opacity:.55;stroke-dasharray:7 24;animation:rm-steam 2.4s linear infinite}
.rm-eyes,.rm-pup{transform-box:fill-box;transform-origin:50% 50%;animation:rm-eye 4.6s infinite}
.rm-tint{fill:#ff9b45;opacity:.1;transition:opacity 1.2s,fill 1.2s;pointer-events:none}.t-cold.v-ok .rm-tint{fill:#7fb2e8}.t-cold.v-bad .rm-tint{fill:#5fa3ee;opacity:.27}.t-hot.v-good .rm-tint{fill:#7cc9ff}.t-hot.v-ok .rm-tint{opacity:.12}.t-hot.v-bad .rm-tint{fill:#ff5a2b;opacity:.25}.t-cold.boost .rm-tint{fill:#ff9b45;opacity:.2}.t-cold.gust .rm-tint{fill:#5fa3ee;opacity:.3}
@keyframes rm-fall{to{transform:translate(-14px,128px)}}@keyframes rm-air{from{stroke-dashoffset:106}to{stroke-dashoffset:0}}@keyframes rm-blink{50%{opacity:.2}}
@keyframes rm-shiver{from{transform:translateX(-1.3px)}to{transform:translateX(1.3px)}}@keyframes rm-rattle{from{transform:translateY(-.6px)}to{transform:translateY(.8px) rotate(.12deg)}}
@keyframes rm-breathe{to{transform:scale(1.012,1.018)}}@keyframes rm-hop{to{transform:translateY(-8px)}}@keyframes rm-puff{0%{opacity:0;transform:translate(8px,2px)}30%{opacity:.7}100%{opacity:0;transform:translate(-26px,-12px)}}
@keyframes rm-steam{from{stroke-dashoffset:31}to{stroke-dashoffset:0}}@keyframes rm-eye{0%,94%,100%{transform:none}97%{transform:scaleY(.1)}}
.still .sc *{animation-play-state:paused!important}
@media (max-width:760px){.dr-tabs{order:3;width:100%;margin:0}.dr-tabs button{flex:1;justify-content:center;min-height:40px}.door .dr-sum{margin-left:0;width:100%}.dr-scene[data-m=room] .sc-chip{left:calc(50% + 34px)}}
"""

SCRIPT = r"""<script>window.JRS={
season:function(){var m=new Date().getMonth();return m<2||m===11?'winter':m<5?'spring':m<8?'summer':'autumn';},
// api: wait(ms,id), calm, alive(), say(e) (ism yorlig'i), hush(), state() → {level,flow,comfort,posts}
tree:function(el,api){
  var cv=el.querySelector('canvas'),c=cv.getContext('2d'),W=0,H=0,on=false,g=null,to=0,pop=0,yel=0,raf=0,last=0,fly=[],T=0,season=JRS.season(),
      PAL={winter:['#4f9d86','#6bb39b','#3c8470','#a9d6c8'],spring:['#7cc36a','#a5d97b','#f3a9c2','#5fae5b'],summer:['#3f9a54','#5fb868','#2e7f47','#86cf74'],autumn:['#e0892f','#c9602b','#eab03c','#a94e2a']}[season],
      s=20261,R=function(){s=(s*16807)%2147483647;return s/2147483647;};
  el.classList.add('s-'+season);
  function make(d){var n={d:d,born:d/8.6+R()*.05,l:.74+R()*.16,p:R()*6.3,lv:[0,1,2,3].map(function(){return [R()*2-1,R()*2-1,R()*3.1,Math.floor(R()*4),.75+R()*.5];}),k:[]};
    if(d<7){var a=.36+R()*.22;n.k.push([-a,make(d+1)],[a*(.8+R()*.4),make(d+1)]);if(d>0&&d<3&&R()>.45)n.k.push([(R()-.5)*.3,make(d+1)]);}return n;}
  var root=make(0),tips=[],snow=[];for(var i=0;i<34;i++)snow.push([R(),R(),.6+R()*1.5,.5+R()]);
  function mix(a,b,t){function h(x,i){return parseInt(x.substr(1+i*2,2),16);}return 'rgb('+[0,1,2].map(function(i){return Math.round(h(a,i)+(h(b,i)-h(a,i))*t);})+')';}
  var LC=[];function tint(){LC=PAL.map(function(x){return mix(x,'#b98a3a',yel);});}
  function leaf(x,y,a,r,k){c.fillStyle=LC[k];c.beginPath();c.ellipse(x,y,r,r*.55,a,0,6.3);c.fill();}
  function walk(n,x,y,a,len,w,gg){
    var t=Math.max(0,Math.min(1,(gg-n.born)/.2)),sway=api.calm?0:Math.sin(T*1.1+n.p)*.012*(n.d+1);
    if(t<=0)return false;a+=sway;
    var L=len*n.l*(.35+.65*t),x2=x+Math.sin(a)*L,y2=y-Math.cos(a)*L;
    c.strokeStyle=mix('#7a5236','#8f9a4a',Math.max(0,.6-gg*2.4));c.lineWidth=Math.max(1,w);c.lineCap='round';c.beginPath();c.moveTo(x,y);
    c.quadraticCurveTo(x+Math.sin(a-.12)*L*.55,y-Math.cos(a-.12)*L*.55,x2,y2);c.stroke();
    var grown=0;n.k.forEach(function(q){if(walk(q[1],x2,y2,a+q[0],len*n.l,w*.68,gg))grown++;});
    if(!grown||n.d>2){var r=(gg<.2?8.5:6.6)*(.5+.5*t),sp=gg<.2?4:9;if(!grown)tips.push([x2,y2]);
      n.lv.forEach(function(v,i){if(!n.d&&i>1)return;var o=n.d?[v[0]*sp,v[1]*sp,v[2]]:[i?7:-7,-3,i?-.5:.5];leaf(x2+o[0],y2+o[1],o[2]+sway*6,r*v[4],v[3]);});}
    return true;}
  function draw(){
    c.setTransform(cv.width/W,0,0,cv.width/W,0,0);c.clearRect(0,0,W,H);
    var by=H*.8,cs=getComputedStyle(el),dark=cs.getPropertyValue('--dr-trim').trim()!=='#fff',win=season==='winter',
        G=win?(dark?['#8fa6c4','#5d7699']:['#ffffff','#dbe7f3']):season==='autumn'?(dark?['#7a5a34','#4a3822']:['#d2a763','#b98a4a']):dark?['#3f7350','#254a36']:['#9ccf7e','#6fae5a'],gr=c.createLinearGradient(0,by-14,0,H);
    gr.addColorStop(0,G[0]);gr.addColorStop(1,G[1]);c.fillStyle=gr;c.beginPath();c.moveTo(0,H);c.lineTo(0,by+20);c.quadraticCurveTo(W/2,by-24,W,by+20);c.lineTo(W,H);c.fill();
    c.fillStyle='#0002';c.beginPath();c.ellipse(W/2,by+3,14+g*80,3+g*6,0,0,6.3);c.fill();
    tips=[];walk(root,W/2,by,0,(27+g*40)*(1+pop*.06),2.6+g*13,.05+g*.95);
    if(win){c.fillStyle='#fffc';snow.forEach(function(p){var y=((p[1]+(api.calm?0:T*.035*p[3]))%1)*H,x=p[0]*W+Math.sin(T*.6+p[0]*20)*7;c.beginPath();c.arc(x,y,p[2],0,6.3);c.fill();});}
    fly.forEach(function(f){var t=f.t,e=t<.5?2*t*t:1-2*(1-t)*(1-t),x,y;
      if(f.join){x=f.x0+(f.x1-f.x0)*e+Math.sin(t*9)*10*(1-t);y=f.y0+(f.y1-f.y0)*e;c.fillStyle='#ffe08a55';c.beginPath();c.arc(x,y,13,0,6.3);c.fill();}
      else{x=f.x0+Math.sin(t*11)*26*(1-t*.4);y=f.y0+(by+8-f.y0)*t;}
      c.globalAlpha=t>.92&&!f.join?(1-t)/.08:1;c.fillStyle=f.join?LC[1]:'#d08a35';c.beginPath();c.ellipse(x,y,9,5,f.join?.5:Math.sin(t*11),0,6.3);c.fill();c.globalAlpha=1;});}
  function size(){var b=el.getBoundingClientRect();if(!b.width)return;W=b.width;H=b.height;var k=Math.min(2,devicePixelRatio||1);cv.width=W*k;cv.height=H*k;}
  function frame(t){raf=0;if(!on)return;if(!api.alive()){last=0;return;}
    if(!last||t-last>32){var dt=last?Math.min(.1,(t-last)/1000):0;last=t;T+=dt;var d=to-g;g+=d*Math.min(1,dt*1.6);pop*=Math.pow(.02,dt);
      fly=fly.filter(function(f){f.t+=dt/f.s;if(f.t>=1){if(f.done)f.done();return false;}return true;});draw();}
    raf=requestAnimationFrame(frame);}
  function wake(){if(on&&!raf&&!api.calm)raf=requestAnimationFrame(frame);}
  function level(){var st=api.state();to=st.level;yel=Math.max(0,Math.min(.75,-st.flow*1.6));tint();if(g===null)g=api.calm?to:0;if(api.calm){g=to;if(on)draw();}}
  addEventListener('resize',function(){if(on){size();draw();}});
  return {show:function(){on=true;size();level();draw();wake();},hide:function(){on=false;fly=[];},wake:wake,base:level,
    text:function(st){return st.known?(st.net<0?'Shu oyda −'+(-st.net)+'. Daraxt kichrayib turibdi':'Shu oyda +'+st.net+' obunachi. '+(st.net>=st.goal?"Daraxt to'liq o'sdi":"To'liq o'sishiga yana "+(st.goal-st.net)+' ta')):"Daraxt oxirgi 24 soat bo'yicha";},
    play:function(e,id){api.say(e);if(api.calm)return api.wait(3000,id).then(api.hush);
      var j=e.t==='join',p=tips.length?tips[Math.floor(Math.random()*tips.length)]:[W/2,H*.7];
      fly.push(j?{join:1,t:0,s:1.7,x0:W/2,y0:66,x1:p[0],y1:p[1],done:function(){pop=1;}}:{t:0,s:2.8,x0:p[0],y0:p[1]});wake();
      return api.wait(j?3000:3200,id).then(api.hush).then(function(){return api.wait(350,id);});}};
},
room:function(el,api){
  var season=JRS.season(),hot=season==='summer'||season==='spring',deg=el.querySelector('.rm-deg'),shown=null,timer=0;
  el.classList.add('s-'+season,hot?'t-hot':'t-cold');
  function temp(k){return Math.round(hot?38-k*15:8+k*16);}
  function put(k){k=Math.max(0,Math.min(1,k));['good','ok','bad'].forEach(function(v){el.classList.toggle('v-'+v,v===(k>=.6?'good':k>=.38?'ok':'bad'));});
    var t=temp(k);clearInterval(timer);if(shown===null||api.calm){shown=t;deg.textContent=t+'°';return;}
    timer=setInterval(function(){if(shown===t)return clearInterval(timer);shown+=shown<t?1:-1;deg.textContent=shown+'°';},260);}
  function base(){put(api.state().comfort);}
  return {show:base,hide:function(){clearInterval(timer);shown=null;el.classList.remove('boost','gust');},wake:function(){},base:base,
    text:function(st){var k=st.comfort,a=k>=.6?'Xonada '+temp(k)+'°, qulay':k>=.38?'Xonada '+temp(k)+"°, o'rtacha":'Xonada '+temp(k)+(hot?'°, isib ketdi':'°, sovib ketdi');
      return a+': '+(st.flow>.08?"ko'proq odam qo'shilyapti":st.flow<-.08?"ko'proq odam chiqib ketyapti":'kirgan va chiqqan deyarli teng')+(st.posts===null?'':st.posts>1.15?", postlar yaxshi ko'rilyapti":st.posts<.85?", postlar kamroq ko'rilyapti":'');},
    play:function(e,id){var j=e.t==='join';api.say(e);el.classList.remove('boost','gust');el.classList.add(j?'boost':'gust');put(api.state().comfort+(j?.14:-.14));
      return api.wait(3300,id).then(function(){api.hush();el.classList.remove('boost','gust');base();return api.wait(700,id);});}};
}};</script>"""
