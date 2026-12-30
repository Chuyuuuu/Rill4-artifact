"""Independent standard-library calculation of central estimates from raw trials.

Run with python3 -B quick_check.py. This check deliberately imports no analysis
module. For confidence intervals and full randomized-order checks, use
analysis/reproduce.py. All rates are decimal Mbit/s.
"""
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import mean,median

DATA=Path(__file__).resolve().parent/'data'

def integrity():
    manifest=DATA/'checksums.sha256'
    expected=set()
    for line in manifest.read_text().splitlines():
        digest,path=line.split('  ',1)
        p=DATA/path
        assert p.resolve().is_relative_to(DATA.resolve())and p not in expected
        assert hashlib.sha256(p.read_bytes()).hexdigest()==digest,p
        expected.add(p)
    actual={p for p in DATA.rglob('*')if p.is_file()and p!=manifest and not p.name.startswith('.')}
    assert actual==expected
    print(len(expected),'input checksums match')

def load(name):
    with gzip.open(DATA/(name+'.jsonl.gz'),'rt',encoding='utf-8') as f:
        return [json.loads(l)for l in f]

def percent(d):
    return 100*math.expm1(mean(d))

def lab(rows,p,x,y):
    # Use elapsed time per byte, ignoring the stored goodput field.
    pairs=defaultdict(dict)
    for z in rows:
        if z['profile']!=p or z['arm']not in (x,y)or not z['ok']:continue
        k=z['block']
        assert z['arm']not in pairs[k]
        assert z['bytes']==z['size']*z['streams']
        pairs[k][z['arm']]=z['bytes']/z['elapsed_us']
    return [math.log(d[x]/d[y])for d in pairs.values()if x in d and y in d]

def feedback(series):
    rows=load('lab/'+series)
    full=[z['s']for z in rows if z['arm']=='full' and z['ok']]
    n,r,c,d=[sum(z[k] for z in full)for k in ('sources','retired','same','other')]
    assert all(0<=z['same']+z['other']<=z['retired']<=z['sources'] for z in full)
    # Eq. (2) bounds the number of symbols with earlier evidence.
    candidates=r-c
    assert 0<r<=n and 0<=d<=candidates
    pos=[mean(lab(rows,p,'full','path')) for p in sorted({z['profile']for z in rows})]
    print(f'{series}  {sum(z["ok"]for z in rows)}/{len(rows)} transfers, {n:,} registered')
    print(f'  {r:,} retired by session, {c:,} in both, {100*c/r:.2f}% of retirements')
    print(f'  {candidates:,} candidates = {d:,} other-record matches + {candidates-d:,} unmatched')
    if candidates:
        print(f'  handler count / candidate count = {r/candidates:.2f}')
    print(f'  {1000*candidates/n:.3f} candidates per thousand, Full vs Path {percent(pos):+.2f}%')

def timing(series):
    rows=load('lab/'+series)
    print(series,'paired goodput change')
    for name in ('even','b60','b80','b120','skew','b240'):
        a,b=(lab(rows,name,x,y)for x,y in [('timer','path'),('full','timer')])
        print(f'  {name:<5} Timer/Path {percent(a):+6.2f}% ({len(a):2})  Full/Timer {percent(b):+6.2f}% ({len(b):2})')
    if series=='timing':forward_diagnostics(rows)
    baseline(rows)

def forward_diagnostics(rows):
    """Reproduce the pooled fractions in Fig. 4c and the post hoc split in Sec. 6.3."""
    for profile,rtt in [('b60',60),('skew',160)]:
        for arm in ('path','timer'):
            trials=[z for z in rows if z['profile']==profile and z['arm']==arm]
            assert len(trials)==48 and all(z['ok'] for z in trials)
            # 按图 4c 汇总两个前向队列的帧数后相除，避免误用每轮百分比的平均值。
            queues=[z['net'][k] for z in trials for k in ('fwd0','fwd1')]
            drops,offered=(sum(q[k] for q in queues) for k in ('drops','attempts'))
            assert 0<=drops<=offered and offered>0
            print(f'  40/{rtt} {arm} forward drops {drops}/{offered} ({100*drops/offered:.2f}%)')
    # 仅描述原始远端样本中的空档。这两个界限不参与任何效应估计或样本筛选。
    for arm in ('full','timer'):
        trials=[z for z in rows if z['profile']=='b80' and z['arm']==arm]
        assert len(trials)==48 and all(z['ok'] for z in trials)
        pairs=[(8*z['bytes']/z['elapsed_us'],z['net']['fwd0']['drops']) for z in trials]
        lower=[d for rate,d in pairs if rate<39.3]
        upper=[d for rate,d in pairs if rate>40.1]
        assert lower and upper and len(lower)+len(upper)==len(trials)
        print(f'  40/80 {arm} below 39.3: {len(lower)}/48, above 40.1: {len(upper)}/48, '
              f'mean forward drops on A {mean(lower):.2f} and {mean(upper):.2f}')

def baseline(rows):
    """Independently check the first-byte split and the RTT contrasts from individual trials."""
    blocks=sorted({r['block'] for r in rows})
    lookup={(r['block'],r['profile'],r['arm']):r for r in rows}
    assert len(lookup)==len(rows)
    first,rest,logfirst,logrest=[],[],[],[]
    for b in blocks:
        p,t=(lookup[b,'even',a] for a in ('path','timer'))
        assert p['ok'] and t['ok'] and p['bytes']==t['bytes']
        x,y=p['elapsed_us'],t['elapsed_us']
        w=math.log(x/y)/(x-y) if x!=y else 1/x
        df=p['first_us']-t['first_us']
        dz=(x-y)-df
        first.append(df/1000)
        rest.append(dz/1000)
        logfirst.append(w*df)
        logrest.append(w*dz)
    effect=mean(logfirst)+mean(logrest)
    assert math.isclose(effect,mean(lab(rows,'even','timer','path')),abs_tol=1e-12)
    print(f'  Path minus Timer, ms: first {mean(first):+.3f}, rest {mean(rest):+.3f}')
    print(f'  Eq. (5) log terms {mean(logfirst):+.7f}, {mean(logrest):+.7f}, gain {100*math.expm1(effect):+.2f}%')
    print('  RTT comparison: arm, geometric rates (40, 60), change, higher, return A%, forward B%')
    shift={}
    for arm in ('path','timer','piggy','full'):
        g,ra,fb=[],[],[]
        for pr in ('even','b60'):
            trials=[lookup[k,pr,arm] for k in blocks]
            assert all(r['ok'] and r['bytes']==4194304 for r in trials)
            g.append([33554432/r['elapsed_us'] for r in trials])
            def totals(side,field):
                return [sum(r['net'][side+link][field] for r in trials) for link in ('0','1')]
            rev=totals('rev','attempts')
            fwd=totals('fwd','offered')
            ra.append(100*rev[0]/sum(rev))
            fb.append(100*fwd[1]/sum(fwd))
        before,after=(math.prod(v)**(1/len(v)) for v in g)
        shift[arm]=after/before
        higher=sum(y>x for x,y in zip(*g,strict=True))
        shares=' '.join(f'{z:.1f}' for z in ra+fb)
        print(f'  {arm:6} {before:.2f} {after:.2f} {100*(after/before-1):+.2f}% {higher}/{len(blocks)}  {shares}')
    q=shift['path']/shift['timer']
    assert math.isclose(q,math.exp(mean(lab(rows,'even','timer','path'))-mean(lab(rows,'b60','timer','path'))))
    print(f'  Change in policy ratio (40 over 60): {100*(q-1):+.2f}%')

def absolute_rates():
    # 分组中位数只用校验通过的传输。分母保留失败，用星号标注未满的单元格。
    def summarize(rows,profile,arms,expected):
        rates=[]
        for arm in arms:
            group=[r for r in rows if r['profile']==profile and r['arm']==arm]
            assert len(group)==expected
            good=[r for r in group if r['ok']]
            for r in good:
                assert r['size']==r['bytes']==4*1024*1024 and r['streams']==1
            n=len(good)
            assert n==(18 if (profile,arm)==('burst','spc') else expected)
            rate=median(8*r['bytes']/r['elapsed_us'] for r in good)
            rates.append(f'{rate:6.2f}'+('*' if n<expected else ' '))
        return ''.join(rates)

    print('Timing medians (Mbit/s)                 Path  Timer   Full')
    for series,n in [('timing',48),('timingrep',32)]:
        rows=load('lab/'+series)
        for p in ('even','b60','b80','b120','skew','b240'):
            print(f'  {series:10} {p:6}  {n} per arm   ',summarize(rows,p,['path','timer','full'],n))

    print('Path capacity with fixed ACK policy')
    print('Transport medians (Mbit/s)    Rill/4               BBR          CUBIC')
    print('                 A      B     A+B    Std      A    A+B      A    A+B')
    rows=load('lab/pico')
    for p in ('even','skew','both1','both5','burst','common'):
        print(f'  {p:9}',summarize(rows,p,['a','b','full','std','sp','mp','spc','mpc'],20))
    print('* 18/20 verified. Other control cells: 20/20. HTTP/3 timing ends before digest verification.')
    # 按原始轮次配对计时，避免用两个中位数的比值代替正文的路径收益。
    assignment={'a':(4,0,4),'b':(0,4,4),'full':(2,2,4),'std':(2,2,0)}
    for record in rows:
        arm=record['arm']
        if arm in assignment:
            assert (record['active4'],record['active6'],record['fast'])==assignment[arm]
    print('Table 4 and Section 5.1, paired percent changes')
    for p in ('even','skew','both1','both5','burst','common'):
        for x,y in [('full','a'),('full','std'),('mp','sp'),('mpc','spc')]:
            scores=lab(rows,p,x,y)
            assert len(scores)==(18 if (p,y)==('burst','spc') else 20)
            print(f'  {p:7} {x}/{y} ({len(scores)}) {percent(scores):+.2f}%')

def follow_up(series):
    rows=load('trace/'+series+'.records')
    print(series, len(rows),'attempts,',sum(not x['ok']for x in rows),'incomplete')
    by_cell=defaultdict(dict)
    both=defaultdict(int)
    with gzip.open(DATA/'trace'/(series+'.events.jsonl.gz'),'rb') as f:
        for r in rows:
            if not r['traced']:continue
            raw=f.readline()
            assert hashlib.sha256(raw).hexdigest()==r['trace_sha256']
            if not r['ok']:continue
            e=json.loads(raw)
            k=r['profile'],r['arm'],r['condition']
            assert k==(e['profile'],e['arm'],e['condition'])
            assert r['block'] not in by_cell[k] and r['bytes']==4*1024*1024
            by_cell[k][r['block']]=r['elapsed_us']
            groups={a[2] for a in e['s']['events']if a[0]==5 and 0<=a[1]<r['elapsed_us']*1000
                    and a[3:5]==[0,1] and a[24:28]==[11,1,1,0] and a[20]>0}
            both[k]+=int(len(groups)==2)
        assert not f.read(1)
    for pr in ('even','b60'):
        a,b,c,d=[by_cell[pr,arm,cond] for cond in ('normal','omit') for arm in ('path','timer')]
        idx=sorted(set(a)&set(b)&set(c)&set(d))
        z,w=([math.log(i[x]/j[x])for x in idx]for i,j in ((a,b),(c,d)))
        print(f'  {pr} n={len(idx)} normal {percent(z):+.2f}% omit {percent(w):+.2f}% '
              f'interaction {percent([u-v for u,v in zip(z,w)]):+.2f}% '
              f'both groups scaled (Path, Timer) {both[pr,"path","normal"]}, {both[pr,"timer","normal"]}')

def controls(series):
    """Rebuild the factorial point estimates directly from verified byte counts."""
    grouped=defaultdict(dict)
    rows=load('controls/'+series+'.records')
    for r in rows:
        if not r['ok']:continue
        policy='merged' if series=='strictclient' and r['condition']=='merged' else r['policy']
        arm=r['arm'],r['profile'],r['limit_b'],policy
        group=grouped[r['block']]
        assert arm not in group and r['size']==r['bytes']==4194304
        assert r['limits']==[160,r['limit_b']]*2
        if r['policy']=='pin':
            c=r['c']
            assert c['gate_pin']+c['gate_none']==c['gate_pick']
        group[arm]=math.log(8*r['bytes']/r['elapsed_us'])
    print(series,len(rows),'attempts,',sum(not r['ok']for r in rows),'incomplete')
    def pairs(cells):
        return [[block[x]for x in cells] for block in grouped.values() if all(x in block for x in cells)]
    if series=='strictclient':
        for pr in ['even','b60']:
            for arm in ['path','timer']:
                m=pairs([(arm,pr,160,'merged'),(arm,pr,160,'pin')])
                print(f'  {pr} {arm}, all via A / pinned ACKs ({len(m)}) {percent([x-y for x,y in m]):+.2f}%')
        merged=[v for v in rows if v['ok'] and v['condition']=='merged']
        assert all(r['net']['rev1']['packets']==r['prequeue_drops']==0 for r in merged)
        print('  redirected B frames',sum(r['net']['rev1']['attempts'] for r in merged))
        return
    arms='path timer pad ignore full piggy'.split()
    loss=pairs([(a,'ack20',280,'auto')for a in arms])
    for x,y in [(1,0),(2,1),(3,2),(4,3),(3,0),(4,0),(5,0),(4,5)]:
        print(f'  Return 20 {arms[x]}/{arms[y]} ({len(loss)}) {percent([a[x]-a[y] for a in loss]):+.2f}%')
    print(f'  Deadline by field {percent([a[4]-a[5]-a[1]+a[0]for a in loss]):+.2f}%')
    if series=='returnguest':return
    shape=[(a,p,q,u) for a in ['path','timer']for p in ['even','b60']for q in [160,180]for u in ['auto','pin']]
    complete=pairs(shape)
    for a in ['path','timer']:
        logmean=[mean(z[x]for z in complete) for x in range(len(shape))]
        def v(pr,b=160,u='auto'):return logmean[shape.index((a,pr,b,u))]
        fixed=v('b60',160,'pin')-v('even',160,'pin')
        routing=v('b60')-v('even')-fixed
        buffer=v('b60',180)-v('b60')
        total=v('b60',180)-v('even')
        assert math.isclose(total,fixed+routing+buffer,abs_tol=1e-12)
        print(f'  {a} ({len(complete)}) RTT with A pinned, route interaction, B limit, total (%)',
              *[f'{100*math.expm1(x):+.2f}' for x in (fixed,routing,buffer,total)])
    gates=[('full',p,b,u) for p,b in [('even',160),('b60',180),('skew',280),('ack20',280)]
           for u in (['auto','slack','loss','hold','joint'] if p in ['even','ack20'] else ['auto','joint'])]
    block=pairs(gates)
    for i,(a,p,b,u) in enumerate(gates):
        if u=='auto':continue
        j=gates.index((a,p,b,'auto'))
        print(f'  {p} {u}/auto ({len(block)}) {percent([z[i]-z[j] for z in block]):+.2f}%')

def wide_area():
    """Count sender state changes from the original two-site log, including settling."""
    rows=load('controls/routewan.records')
    start=0
    exits=[0,0]
    samples=0
    with gzip.open(DATA/'controls/routewan.s.jsonl.gz','rb') as stream:
        for row in rows:
            if 's_trace_sha256' not in row:
                assert not row['ok']
                continue
            raw=stream.readline()
            assert hashlib.sha256(raw).hexdigest()==row['s_trace_sha256']
            record=json.loads(raw)
            assert record['id']==row['id']
            if not row['ok']:continue
            ticks=[e for e in record['endpoint']['events'] if e[0]==5 and e[1]>=0]
            samples+=len(ticks)
            assert {e[2] for e in ticks}=={1,2}
            changed={e[2] for e in ticks if e[3] or e[4]}
            start+=int(not changed)
            for group in changed:exits[group-1]+=1
        assert not stream.read(1)
    n=sum(r['ok'] for r in rows)
    print(f'WAN both groups in startup {start}/{n}, exits {exits}, {samples} updates')

def receiver_study():
    """Verify the last-copy timing identity independently of the main reduction."""
    rows=load('extension/split.records')
    saved=defaultdict(list)
    with gzip.open(DATA/'extension/split.events.jsonl.gz','rb') as stream:
        for r in rows:
            raw=stream.readline()
            assert hashlib.sha256(raw).hexdigest()==r['trace_sha256']
            if not r['ok'] or not r['detail']:continue
            t=json.loads(raw)
            sends={}
            sources={}
            for z in t['s']['events']:
                if z[0]==1:
                    for p in range(z[4],z[4]+z[6]):
                        sends[z[3],p]=(z[2],z[10]/1e6)
                if z[0]==6 and z[4] and not z[7] and z[6]:
                    sources[z[4]]=tuple(z[2:4])
            origin={k:sends[p][0] for k,p in sources.items()}
            first={}
            for e in t['c']['events']:
                if e[0]!=12 or e[5] not in sources:continue
                received,j,lane,pn,key=e[1:]
                assert sends[lane,pn][0]==j
                if key not in first or received<first[key][0]:
                    first[key]=(received,j,sends[lane,pn][1])
            assert first.keys()==sources.keys()
            b=[a for a in first.values() if a[1]]
            rx,_,tx=max(b)
            end=r['elapsed_us']/1000
            forward=sum(origin[k]==0 and v[1]==1 for k,v in first.items())
            back=sum(origin[k]==1 and v[1]==0 for k,v in first.items())
            assert len(b)==sum(origin.values())+forward-back
            saved[r['arm']].append((len(b),sum(origin.values()),forward,back,tx,rx/1e6-tx,end-rx/1e6,end))
        assert not stream.read(1)
    assert len(saved['timer'])==len(saved['path'])
    diff=[mean(a)-mean(b) for a,b in zip(zip(*saved['timer']),zip(*saved['path']))]
    assert math.isclose(sum(diff[4:7]),diff[-1],abs_tol=1e-6)
    print('40/240 Timer minus Path, B first receipts, first sends, A to B, B to A, write, transit, tail and total ms')
    print('  ',*[f'{v:+.2f}'for v in diff])
    for name in ('split','long'):
        rows=load('extension/'+name+'.records')
        for profile in sorted(set(r['profile']for r in rows)):
            pairs=defaultdict(dict)
            for r in rows:
                if r['profile']==profile and r['ok']:
                    pairs[r['block']][r['arm']]=sum(z['offered'] for d,z in r['net'].items() if d.startswith('rev'))
            logs=[math.log(p['cap']/p['full']) for p in pairs.values()if 'cap' in p and 'full' in p]
            print(f'{name} {profile} Cap/Full ({len(logs)}) '
                  f'goodput {percent(lab(rows,profile,"cap","full")):+.2f}% return bytes {percent(logs):+.2f}%')
    groups=defaultdict(list)
    before=0
    with gzip.open(DATA/'extension/long.events.jsonl.gz','rb') as f:
        for r in rows:
            raw=f.readline()
            assert hashlib.sha256(raw).hexdigest()==r['trace_sha256']
            if not r['ok']:continue
            marks=r['marks_us']
            assert len(marks)==32 and r['bytes']==32*2**20
            cc=[e for e in json.loads(raw)['s']['events'] if e[0]==5]
            before+=int({e[2]for e in cc if e[3]==0 and e[4]!=0 and 0<=e[1]<1000*marks[15]}=={1,2})
            groups[r['profile'],r['arm']].append(8*16*2**20/(marks[-1]-marks[15]))
        assert not f.read(1)
    print(f'32 MiB, both exited before midpoint {before}/{sum(map(len,groups.values()))}')
    for key,values in sorted(groups.items()):print(' ',*key,'last 16 MiB median',f'{median(values):.2f}')

def sharing():
    groups=defaultdict(list)
    for r in load('extension/share.records'):
        if not r['ok']:continue
        assert r['bytes']==16*2**20
        a,b=r['bytes'],r['incumbent']['bytes']
        scale=8000/r['incumbent']['elapsed_ns']
        groups[r['arm']].append((a*scale,b*scale,100*b/(a+b),(a+b)**2/(2*(a*a+b*b))))
    print('Sharing medians, entrant, incumbent, incumbent percent and Jain index')
    for k,v in sorted(groups.items()):
        print(' ',k,len(v),*[f'{median(x):.3f}'for x in zip(*v)])

def main():
    if not __debug__:raise SystemExit('Disable Python optimization to retain the checks.')
    integrity()
    for k in ('feedback','deep','concurrent'):feedback(k)
    for k in ('timing','timingrep'):timing(k)
    absolute_rates()
    for k in ('triggerremote','triggerguest'):follow_up(k)
    for k in ('returnguest','factorremote','strictclient','routewan'):controls(k)

    wide_area()
    receiver_study()
    sharing()

if __name__=='__main__':main()
