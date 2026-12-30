"""Generate an offline, paired view of the observations underlying the startup figure."""
import json
from records import DERIVED

def pack(r,obs,links,exits):
    # Raw timestamps remain in the JSONL and CSV files. Round here only for display.
    t=obs['trace']
    stop=r['elapsed_us']
    us=lambda n:round(n/1000)
    q=[[us((v[0]+v[1])/2),int(v[5]),int(v[10])] for v in obs['q'] if -5_000_000<v[0]<(stop+5000)*1000]
    a=[[us(v['tx_ns']),us(v['rx_ns']),v['trigger'],v['reports'],
        None if v['slack_ns'] is None else us(v['slack_ns'])]for v in links]
    cc=[next(v[5] for v in t['s']['events'] if v[0]==5 and v[2]==group)*8 for group in (1,2)]
    rates=[[0,round(sum(cc)/10000)]]
    volume=[0]*((stop+19999)//20000)
    for v in t['s']['events']:
        if v[0]==1 and 0<v[10]<=stop*1000:
            volume[(v[10]-1)//20000000]+=v[7]
        if v[0]==5:
            i=v[2]-1
            if cc[i]!=8*v[6]:
                cc[i]=8*v[6]
                if v[31]<0:rates[0][1]=round(sum(cc)/10000)
                else:rates.append([us(v[31]),round(sum(cc)/10000)])
    e=[[v['group'],round(1000*v['time_ms']),v['branch'],v['scaled'],round(100*v['rate_mbps'])]
       for v in exits if 'time_ms' in v]
    rates.sort(key=lambda a:a[0])
    return dict(end=stop,q=q,ack=a,cc=rates,vol=volume,exit=e,mbps=r['mbps'],lag=r['max_excess_us'])

def write(data):
    DERIVED.mkdir(parents=True,exist_ok=True)
    target=DERIVED/'trace-viewer.html'
    raw=json.dumps(data,separators=(',',':'),sort_keys=True,allow_nan=False)
    assert '<' not in raw and len(data)==384
    target.write_text(PAGE.replace('@@PAYLOAD@@',raw),encoding='utf-8')

PAGE=r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>ACK timing · Paired traces</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f6f5;color:#173247;font:14px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1320px;margin:auto;padding:28px 34px}h1{font-size:30px;margin:0;letter-spacing:-.8px}h2{margin:0;font-size:21px;font-weight:650}p{margin:6px 0;color:#495f6f}
.kicker{font-size:11px;letter-spacing:1.6px;font-weight:700;text-transform:uppercase;color:#006c73}
.top,.settings,.row,.legend,.cursor{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.settings{justify-content:flex-start;margin:19px 0 15px;border-block:1px solid #ccd7da;padding:13px 0;gap:18px}
.settings label{font-size:12px;font-weight:600}select,button{font:inherit;color:inherit;border:1px solid #bdcdd4;border-radius:5px;background:white;padding:7px 10px;margin-left:5px;cursor:pointer}
button:disabled{opacity:.38;cursor:default}.controls{display:flex;align-items:center}
.legend{justify-content:flex-start;gap:17px;font-size:12px}.legend span:before{display:inline-block;content:"";height:3px;background:var(--c);width:14px;vertical-align:middle;margin-right:5px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:14px 0}
article{background:white;border:1px solid #d9e2e5;border-top:3px solid var(--line);padding:15px 18px;border-radius:6px;min-width:0}
article h2{color:var(--line)}.speed{font-size:20px;font-weight:600}.unit{font-size:12px;color:#597080;font-weight:400}
.facts,.point{font-size:12px;min-height:19px}.facts{margin-bottom:8px}
svg{width:100%;height:auto;display:block;touch-action:pan-y;cursor:crosshair}
text{font-family:inherit;fill:#526879;font-size:11px}.axis{font-weight:600;fill:#183549;font-size:12px}
.point{margin-top:7px;border-top:1px solid #e6ecee;padding-top:10px}
.exit{display:flex;justify-content:space-between;gap:10px;padding-top:6px;font-size:12px}.exit b{color:#973e1b}
.cursor input{flex:1;min-width:160px;accent-color:#236775}.cursor output{min-width:70px;text-align:right;font-weight:650}
footer{border-top:1px solid #d8e1e4;padding-top:10px;margin-top:16px;font-size:12px}
@media(max-width:850px){main{padding:15px}.grid{grid-template-columns:1fr}article{padding:12px}h1{font-size:23px}.settings{gap:10px}}
</style></head><body><main>
<div class="kicker">Rill/4 &nbsp; / &nbsp; Controller follow-up</div>
<div class="top"><h1>ACK timing and the startup rate cut</h1><strong id="gain"></strong></div>
<p>Compare the two transfers in the same randomized round. Each request starts at zero and downloads 4 MiB.</p>
<div class="settings">
<label>Host<select id="host"><option value="remote">Remote</option><option value="guest">Guest</option></select></label>
<label>RTTs<select id="profile"><option value="even">40/40 ms</option><option value="b60">40/60 ms</option></select></label>
<label>Controller<select id="condition"><option value="normal">Normal</option><option value="omit">Omit startup multiplier</option></select></label>
<div class="controls"><label>Round<select id="round"></select></label><button id="prev" aria-label="Previous round">←</button><button id="next" aria-label="Next round">→</button></div>
</div>
<div class="legend"><span style="--c:#163447">Lane or piggybacked ACK</span><span style="--c:#b84311">Session trigger</span><span style="--c:#226997">Queue A</span><span style="--c:#96602b">Queue B</span><span style="--c:#d8e3ea">400–600 ms</span></div>
<div class="grid"><article id="path" style="--line:#a74920"></article><article id="timer" style="--line:#006c73"></article></div>
<div class="cursor"><label for="time">Synchronized cursor</label><input type="range" id="time" min="0" max="1000" value="325" step="0.1"><output id="current" for="time"></output></div>
<footer><p>Move across either chart or use the slider. Each tick marks a completed UDP write carrying one or more lane ACKs. The readout shows the latest such write up to the cursor and its reception at the sender. Slack is the time left until the earliest pending lane deadline at that write.</p>
<p>Rates sum both paths. Targets follow the logged controller updates. UDP rate uses accepted payload bytes in 20 ms bins. Queue counts include simulated transit. Gaps longer than 8 ms break the occupancy lines. The plots end at verified completion. Observer flags mark excess poll waits of 50 ms or more, including setup and export. All 384 traced transfers are available here. The untraced controls enter the separate observer check.</p></footer>
</main>
<script id="data" type="application/json">@@PAYLOAD@@</script>
<script>
'use strict';
const $=id=>document.getElementById(id), D=JSON.parse($('data').textContent);
const arms=['path','timer'],colors=['#a74920','#006c73'], $time=$('time'), $round=$('round');
let pair, ceiling;
for(let i=1;i<=24;i++)$round.add(new Option(i+' / 24',i));
const f=(v,k=1)=>Number(v).toFixed(k);
const X=u=>46+490*u/ceiling;
function line(x,y,u,v,c,w=1,style=''){return '<line x1="'+x+'" y1="'+y+'" x2="'+u+'" y2="'+v+'" stroke="'+c+'" stroke-width="'+w+'" '+style+'/>'}
function label(x,y,s,ext=''){return '<text x="'+x+'" y="'+y+'" '+ext+'>'+s+'</text>'}
function panel(d,i,top){
 let c=colors[i],m=d.ack.filter(e=>e[2]===2&&e[4]>0);
 let html='<div class="row"><h2>'+(i?'Timer':'Path')+'</h2><span class="speed">'+f(d.mbps,2)+' <span class="unit">Mbit/s</span></span></div>';
 html+='<div class="facts">'+f(d.end/1000)+' ms &nbsp; · &nbsp; '+d.ack.length+' ACK writes &nbsp; · &nbsp; '+m.length+' early writes from session triggers</div>';
 if(d.lag>=50000)html+='<div style="font-size:12px;color:#8a3d1e">Observer flag · '+f(d.lag/1000)+' ms excess poll wait</div>';
 else if(pair.some(s=>s.lag>=50000))html+='<div style="font-size:12px;color:#495f6f">No observer flag</div>';
 let s='<svg viewBox="0 0 550 376" role="img" aria-label="ACK send times, rate target, UDP writes and queue occupancy">';
 s+='<rect x="'+X(400000)+'" y="20" width="'+(X(600000)-X(400000))+'" height="326" fill="#edf2f6"/>';
 for(let x=0;x<=ceiling;x+=100000){
   s+=line(X(x),20,X(x),346,'#e2e9eb',.7);
   if(ceiling<=1000000||x%200000===0)s+=label(X(x),363,x/1000,'text-anchor="middle"');
 }
 s+=label(46,13,'ACK writes','class="axis"')+label(536,13,'Time from request start (ms)','text-anchor="end"');
 for(let a of d.ack)s+=line(X(a[0]),22,X(a[0]),47,a[2]===2?'#b84311':'#163447',1.2);
 for(let j=0;j<3;j++){
   let y=[138,237,346][j],h=[64,65,74][j],lim=j===2?180:top;
   s+=label(46,y-h-8,['Rate target (Mbit/s)','UDP writes (Mbit/s)','Resident frames'][j],'class="axis"');
   let Y=v=>y-h*v/lim;
   for(let v of [0,lim/2,lim])s+=line(46,Y(v),536,Y(v),'#d9e3e5',.7)+label(38,Y(v)+3,v,'text-anchor="end"');
   let path=(p,col)=>'<path d="'+p+'" style="fill:none;stroke:'+col+';stroke-width:1.5;stroke-linejoin:round"/>';
   if(j===0){
     let points='M46 '+Y(d.cc[0][1]/100);
     for(let a of d.cc)if(a[0]>=0&&a[0]<=d.end)points+=' H'+X(a[0])+' V'+Y(a[1]/100);
     s+=path(points+' H'+X(d.end),c);
   }else if(j===1){
     for(let [k,value] of d.vol.entries()){
       let hgt=h*value*8/Math.min(20000,d.end-20000*k)/lim;
       s+='<rect x="'+X(20000*k)+'" y="'+(y-hgt)+'" width="'+Math.max(.5,X(Math.min(d.end,20000*(k+1)))-X(20000*k)-.7)+'" height="'+hgt+'" fill="'+c+'" opacity=".82"/>';
     }
   }else{
     for(let k of [1,2]){
       let p='',prev=-10000;
       for(let a of d.q)if(a[0]>=0&&a[0]<=d.end){p+=(a[0]-prev>8000?'M':'L')+X(a[0])+','+Y(a[k]);prev=a[0]}
       s+=path(p,k===1?'#226997':'#96602b');
     }
   }
 }
 s+=line(X(d.end),20,X(d.end),346,'#597080',1,'stroke-dasharray="3 3"');
 s+=line(0,20,0,346,'#132d41',1.1,'id="pointer'+i+'"');
 html+=s+'</svg><div class="point" id="read'+i+'"></div>';
 for(let e of d.exit){
   let reason=e[3]?($('condition').value==='normal'?'Queue multiplier applied':'Queue multiplier omitted'):(e[2]===2?'Loss exit':'Other exit');
   html+='<div class="exit"><span>Group '+(e[0]===1?'A':'B')+' &nbsp; '+f(e[1]/1000)+' ms</span><span>'+reason+' &nbsp; <strong>'+f(e[4]/100)+' Mbit/s</strong></span></div>';
 }
 let dom=$(arms[i]);dom.innerHTML=html;
 dom.querySelector('svg').addEventListener('pointermove',ev=>{
     let r=ev.currentTarget.getBoundingClientRect();
     $time.value=Math.max(0,Math.min(1,((ev.clientX-r.left)*550/r.width-46)/490))*ceiling/1000;cursor();
 });
}
function cursor(){
 let u=Number($time.value)*1000;
 $('current').textContent=f(u/1000)+' ms';
 pair.forEach((d,i)=>{
   let el=$('pointer'+i);el.setAttribute('x1',X(u));el.setAttribute('x2',X(u));
   let a=d.ack.filter(e=>e[0]<=u).pop(),q=d.q.filter(e=>e[0]<=u).pop();
   let msg=a?('Last ACK '+f(a[0]/1000,3)+' → '+f(a[1]/1000,3)+' ms · '+a[3]+' report'+(a[3]===1?'':'s')+
             (a[2]===2?' · session'+(a[4]!=null?' · slack '+f(a[4]/1000,2)+' ms':''):(a[2]===1?' · lane':' · no due check'))):'No ACK yet';
   let target=d.cc.filter(e=>e[0]<=u).pop(),k=Math.floor(u/20000);
   let rate=k<d.vol.length?d.vol[k]*8/Math.min(20000,d.end-20000*k):0;
   $('read'+i).innerHTML=msg+'<br>'+(u>d.end?'Request complete':'Target '+f(target?target[1]/100:40)+' · UDP '+f(rate)+' Mbit/s · A / B '+(q&&u-q[0]<=8000?q[1]+' / '+q[2]+' frames':'sample gap'));
 });
}
function show(){
 pair=arms.map(a=>D[[$('host').value,$('profile').value,$('condition').value,a,$round.value].join('-')]);
 ceiling=Math.ceil(Math.max(...pair.map(d=>d.end))/100000)*100000;
 $time.max=ceiling/1000;
 let top=20*Math.ceil(Math.max(100,...pair.flatMap(d=>d.cc.map(v=>v[1]/100)),...pair.flatMap(d=>d.vol.map((v,k)=>v*8/Math.min(20000,d.end-20000*k))))/20);
 let gain=100*(pair[0].end/pair[1].end-1);
 $('gain').textContent='Timer / Path this round   '+(gain>=0?'+':'')+f(gain,2)+'%';
 $('prev').disabled=$round.value==='1';$('next').disabled=$round.value==='24';
 pair.forEach((d,i)=>panel(d,i,top));cursor();
}
for(let item of document.querySelectorAll('select'))item.onchange=show;
$('prev').onclick=()=>{$round.selectedIndex--;show()};$('next').onclick=()=>{$round.selectedIndex++;show()};
$time.oninput=cursor;show();
</script></body></html>
'''
