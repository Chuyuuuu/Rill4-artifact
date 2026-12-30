"""Standalone viewer of paired summaries. No libraries, server or external assets."""
import json
from math import isfinite
import records as rec
from factor_results import CELL,NAMES

def write(rows,summary,curves,samples):
    group=lambda x:tuple(x[k]for k in CELL)
    groups={}
    for s in summary:
        h,pr,arm,policy,q=group(s)
        groups[group(s)]=dict(h=h,p=pr,a=arm,u=policy,b=q,n=s['n'],failed=s['failed'],runs={},curve=[],
            A=s.get('pooled_A_pct'),drops=s.get('pooled_drop_pct'),cut=s.get('both_scaled_total'),startup=s.get('startup_only_total'),
            median=s.get('goodput_mbps'))
    for r in rows:
        if r['ok']:
            ticks,ys=samples[group(r),r['block']]
            series=[[int(t)]+[round(float(y),3) if isfinite(y) else None for y in row] for t,row in zip(ticks,ys)]
            decisions=[[r[k+'_branch'],r[k+'_time_ms']] for k in ('A','B')]
            groups[group(r)]['runs'][r['block']]=[r['goodput_mbps'],r['return_bytes'],r['standalone_A_pct'],
                r['return_drop_pct'],r['both_scaled'],r['startup_only'],decisions,series]
    for c in curves:
        z=groups[group(c)]
        z['curve'].append([c['end_ms']]+[round(c[k],3) if c[k+'_n']==z['n'] and c[k]is not None else None for k in NAMES])
    data=json.dumps(list(groups.values()),separators=(',',':'),allow_nan=False)
    assert '<' not in data
    (rec.DERIVED/'controls-viewer.html').write_text(PAGE.replace('@@PAYLOAD@@',data),encoding='utf-8')

PAGE=r'''<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline'">
<title>Rill/4 · ACK scheduling experiments</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f5f6f6;color:#173346;font:14px/1.5 system-ui,-apple-system,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1280px;padding:25px 34px 38px;margin:auto}
h1{font-size:29px;letter-spacing:-.85px;margin:1px 0 5px;line-height:1.22}
h2{font-size:15px;letter-spacing:-.2px;margin:0}
p{margin:3px 0 10px}.eyebrow{font-size:11px;font-weight:750;letter-spacing:1.6px;color:#006c73}
header,.row,.controls,.labels{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,.row{justify-content:space-between}
.controls{padding:14px 0 15px;border-block:1px solid #c7d3db;margin-top:14px}
label{display:flex;flex-direction:column;gap:5px;font-weight:650;font-size:12px}
select,button{color:#173346;line-height:1.3;background:#fff;border:1px solid #aabdc6;font:normal 14px system-ui;padding:8px 10px;border-radius:5px;cursor:pointer;max-width:100%}
button{font-weight:550}button:hover{background:#eaf2f5}
.p{color:#a74920}.q{color:#006c73}
small,.note{color:#516a78;font-size:12px}
.numbers{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:20px;margin:16px 0 12px}
.number{font-size:26px;letter-spacing:-.6px;font-weight:600;line-height:1.4}
.labels{font-size:13px;gap:20px;font-weight:650}
.labels span:before{display:inline-block;content:"";width:17px;height:3px;vertical-align:middle;margin-right:6px;background:currentColor}
.labels .q:before{height:0;border-top:3px dashed #006c73;background:transparent}
.panels{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:12px 0 14px}
article{background:white;padding:12px 15px 9px;border:1px solid #d7e2e6;min-width:0;border-radius:7px}
.value{font-size:13px;font-weight:650}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{font-family:system-ui;font-size:11px;fill:#5d7380}
svg .series{stroke-linejoin:round;stroke-linecap:round;fill:none;stroke-width:2.15}
.ruler{display:flex;align-items:center;gap:11px;font-weight:600;font-size:13px;min-width:280px;flex:1;justify-content:flex-end}
input{width:min(34vw,390px);accent-color:#197083;cursor:pointer}
output{min-width:68px;text-align:right}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:6px 8px;white-space:nowrap;border-bottom:1px solid #d7e2e6;text-align:right}
th:first-child,td:first-child{text-align:left}
.table{overflow:auto;margin-bottom:10px}
@media(max-width:870px){main{padding:20px}.panels{grid-template-columns:1fr}.numbers{grid-template-columns:repeat(2,1fr);gap:10px}.ruler{justify-content:space-between}input{width:100%}h1{font-size:24px}}
@media print{main{padding:0}.panels{gap:5px}button,.ruler{display:none}article{break-inside:avoid}}
</style></head><body><main>
<header><div><div class="eyebrow">RILL/4 &nbsp; / &nbsp; CONTROLLED AND CROSS-SITE TRANSFERS</div>
<h1>When does a second ACK change throughput?</h1></div><button id="reset">Reset comparison</button></header>
<p>Compare the same 4 MiB download across feedback policies, queue limits and return routes.</p>
<div class="controls">
<label>Experiment<select id="site"></select></label>
<label>Delay and loss<select id="profile"></select></label>
<label class="p">Reference<select id="a"></select></label>
<label class="q">Comparison<select id="b"></select></label>
<label>View<select id="round"></select></label>
</div>
<div id="numbers" class="numbers"></div>
<p id="clock" class="note"></p>
<div class="row">
<div id="key" class="labels"></div>
<label class="ruler" style="flex-direction:row">Elapsed <input id="time" type="range" min="20" step="20" max="700" value="480"><output id="ms"></output></label>
</div>
<div id="plots" class="panels"></div><div id="table" class="table"></div>
<div class="note">
<p>Choose a matched round to inspect two individual transfers. The summary shows cell medians at each 20 ms boundary or within each bin, requiring complete coverage at that instant. Window and pacing traces start when both path groups have reported. Blank values are unavailable. The in-flight limit is the overlay controller's allocation in bytes.</p>
<p>Summary changes are geometric means of within-round ratios. Selected comparisons use complete pairs. The manuscript uses complete families for simultaneous intervals. Return bytes count all offered frames at the client-side queue, including control traffic. The share on A uses standalone ACK records only.</p>
<p>Path omits the session trigger and field. Timer retains the trigger and consumes the snapshot. Piggy retains the field without the standalone trigger. Pad reserves space, Ignore receives the report without applying it, and Full processes it. The four receiver variants of Full modify slack, loss gating, lane hysteresis or all three (Joint). On the client, both policies pin standalone ACKs to A. All via A also sends all residual reverse frames through the A queue. The frame limit shown is for B in each direction. A stays at 160 frames.</p>
</div></main>
<script id="data" type="application/json">@@PAYLOAD@@</script>
<script>
'use strict';
const $=id=>document.getElementById(id), ds=JSON.parse($('data').textContent);
const sites={remote:'Arm server · controlled',guest:'Debian guest · controlled',client:'Client · strict return',cross:'Two sites · WAN'};
const profiles={even:'40/40 ms',b60:'40/60 ms',skew:'40/160 ms',ack20:'40/160 ms · 20% return loss'};
const metrics=[[1,'ACK-bearing writes','records','Receiver'],[6,'Forward queue per path','frames','Receiver'],[2,'Pacing target','Mbit/s','Sender'],[5,'UDP submissions','Mbit/s','Sender'],[3,'In-flight limit','KiB','Sender'],[4,'Bytes in flight','KiB','Sender']];
const cap=x=>x[0].toUpperCase()+x.slice(1);
const label=d=>cap(d.a)+(d.u==='pin'?' · ACKs on A':d.u==='merged'?' · All via A':d.u==='auto'?'':' · '+cap(d.u))+' · '+d.b;
const code=d=>[d.a,d.u,d.b].join('_');
const fmt=(n,k=2)=>n==null?'—':Number(n).toFixed(k);
const percent=x=>x==null?'—':(x>=0?'+':'')+x.toFixed(2)+'%';
function options(id,items,v){
 let e=$(id);e.replaceChildren(...items.map(([x,t])=>new Option(t,x)));
 if(items.some(x=>x[0]===v))e.value=v;
}
function site(){
 let h=$('site').value;
 options('profile',Object.entries(profiles).filter(([p])=>ds.some(d=>d.h===h&&d.p===p)).map(([p,t])=>[p,(h==='cross'?'+ ':'')+t]),h==='guest'?'ack20':'even');profile()
}
function selected(){return ds.filter(d=>d.h===$('site').value&&d.p===$('profile').value)}
function profile(){
 let d=selected().sort((a,b)=>label(a).localeCompare(label(b)));
 const pr=$('profile').value, loss=pr==='ack20',skew=pr==='skew', n=({even:160,b60:180,skew:280,ack20:280})[pr];
 let items=d.filter(z=>z.n).map(z=>[code(z),label(z)]);
 if($('site').value==='client'){options('a',items,'path_pin_160');options('b',items,'path_merged_160');draw();return}
 options('a',items,(skew?'full':loss?'ignore':'path')+'_auto_'+n);
 options('b',items,(skew?'full_joint':loss?'full_auto':'timer_auto')+'_'+n);
 draw()
}
let shown=[];
function draw(){
 const base=['a','b'].map(k=>selected().find(d=>code(d)===$(k).value));
 const available=Object.keys(base[0].runs).filter(t=>t in base[1].runs);
 options('round',[['all','All rounds'],...available.map(t=>[t,'Round '+t])],$('round').value);
 const round=$('round').value, single=round!=='all';
 const common=single?[round]:available;
 const pair=base.map(d=>{
   if(!single)return d;
   const [median,,A,drops,cut,startup,decisions,curve]=d.runs[round];
   return {...d,n:1,failed:0,median,A,drops,cut,startup,decisions,curve};
 });
 const [a,b]=pair;shown=pair;
 function delta(j){return common.length?100*Math.expm1(common.reduce((s,t)=>s+Math.log(b.runs[t][j]/a.runs[t][j]),0)/common.length):null}
 $('numbers').innerHTML=[[single?'Reference':'Reference median',fmt(a.median),'Mbit/s verified','p'],[single?'Comparison':'Comparison median',fmt(b.median),'Mbit/s verified','q'],['Goodput change',percent(delta(0)),'Paired downloads',''],['Return byte change',percent(delta(1)),'Before queue drops',''],[single?'Selected round':'Matched rounds',single?round:common.length,single?'Two individual transfers':'New sessions in each arm','']].map(([title,v,sub,cl])=>'<div><small>'+title+'</small><div class="number '+cl+'">'+v+'</div><small>'+sub+'</small></div>').join('');
 $('key').innerHTML='<span class="p">'+label(a)+'</span><span class="q">'+label(b)+'</span>';
 let wan=a.h==='cross';
 $('clock').textContent=wan?'WAN delays and loss are added to the native route. Each receiver plot starts at the request. Each sender plot starts at the first large data write on its own clock. Times across machines cannot be subtracted.':'Both endpoints and the bridge share one clock. Zero marks the start of the client request.';
 const limit=Math.min(...pair.map(x=>x.curve.at(-1)[0]));
 $('time').max=limit;
 if(Number($('time').value)>limit)$('time').value=limit;
 function exit([branch,ms]){
   if(branch<0)return 'No exit seen';
   const name=({2:'Loss',11:'Standing queue',12:'Excess loss'})[branch]||'Other exit';
   return name+' · '+fmt(ms,1)+' ms';
 }
 const endHead=single?'<th>A exit</th><th>B exit</th>':'<th>Both stayed in startup</th>';
 const endCells=z=>single?z.decisions.map(v=>'<td>'+exit(v)+'</td>').join(''):'<td>'+z.startup+' / '+z.n+'</td>';
 $('table').innerHTML='<table><thead><tr><th>Policy and B limit</th><th>Verified</th><th>Failed</th><th>ACKs on A</th><th>Return drops</th><th>Both cut at startup</th>'+endHead+'</tr></thead><tbody>'+pair.map(z=>'<tr><td>'+label(z)+'</td><td>'+z.n+'</td><td>'+z.failed+'</td><td>'+fmt(z.A,1)+'%</td><td>'+fmt(z.drops,2)+'%</td><td>'+z.cut+' / '+z.n+'</td>'+endCells(z)+'</tr>').join('')+'</tbody></table>';
 $('plots').innerHTML=metrics.map(([key,title,unit,side])=>{
   const max=Math.max(1,...pair.flatMap(x=>x.curve.map(d=>d[0]<=limit?d[key]||0:0)));
   const step=10**Math.floor(Math.log10(max/2));
   const ceil=2*step*Math.ceil(max/(2*step));
   const X=t=>42+t/limit*464,Y=v=>125-112*v/ceil;
   let out='<article><div class="row"><h2>'+title+' <small>('+unit+')</small></h2><div id="v'+key+'" class="value"></div></div><svg viewBox="0 0 528 159" role="img" aria-label="'+title+' by time">';
   for(let v of [0,ceil/2,ceil])out+='<path d="M42 '+Y(v)+'H506" stroke="#dce4e8"/><text x="35" y="'+(Y(v)+4)+'" text-anchor="end">'+v+'</text>';
   for(let t=0;t<=limit;t+=limit<=800?100:limit<=1450?200:400)out+='<text x="'+X(t)+'" y="144" text-anchor="middle">'+t+'</text>';
   pair.forEach((z,i)=>{
     let ok=false,d='';
     for(let row of z.curve){
       if(row[0]>limit)break;
       if(row[key]==null){ok=false;continue}
       d+=(ok?'L':'M')+X(row[0]).toFixed(2)+' '+Y(row[key]).toFixed(2)+' ';ok=true
     }
     out+='<path class="series" d="'+d+'" stroke="'+(i?'#006c73':'#a74920')+'" '+(i?'stroke-dasharray="5 3"':'')+'/>';
   });
   return out+'<path class="cursor" d="M0 9V125" stroke="#647b87" stroke-width="1.1"/></svg><small>'+side+' clock · ms</small></article>';
 }).join('');
 cursor()
}
function cursor(){
 const t=Number($('time').value);
 $('ms').textContent=t+' ms';
 document.querySelectorAll('.cursor').forEach(x=>x.setAttribute('transform','translate('+(42+t/Number($('time').max)*464)+' 0)'));
 for(const [k] of metrics){
   $('v'+k).innerHTML=shown.map((r,i)=>'<span class="'+(i?'q':'p')+'">'+fmt(r.curve.find(d=>d[0]===t)?.[k],k===1?1:2)+'</span>').join(' &nbsp; / &nbsp; ')
 }
}
function reset(){$('round').value='all';options('site',Object.entries(sites).filter(([k])=>ds.some(d=>d.h===k)),'remote');$('time').value=480;site()}
$('site').onchange=site;$('profile').onchange=profile;$('a').onchange=$('b').onchange=$('round').onchange=draw;$('time').oninput=cursor;$('reset').onclick=reset;reset()
</script></body></html>'''
