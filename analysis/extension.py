"""Recompute the size, startup, RTT-skew and single-flow sharing checks from raw rows."""
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import mean, median
import numpy as np
from scipy.stats import t as student
import records as rec
import extension_lab as lab
import trace_records as tr

BASE=rec.DATA/'extension'
PILOT=('pilot','checklong','checkshare')
LABELS={'split':'Feedback and exit','long':'32 MiB transfers','share':'One CUBIC incumbent'}
MIB=1<<20
MS=1_000_000

def inputs():
    return {BASE/'build.json'}|{BASE/(name+'.'+kind+'.jsonl.gz')
                for name in (*PILOT,*LABELS) for kind in ('clock','events','records')}

def records(name):
    return rec.line_records(BASE/(name+'.records.jsonl.gz'))

def batches(name):
    manifest=json.loads((BASE/'build.json').read_text())
    assert manifest['sources']==rec.BUILDS['diagnostic']['sources']
    for f,v in manifest.items():
        if f.endswith(('.py','.in','.json')):assert rec.HASH(rec.EXP/f)==v,f
    rows=records(name)
    clock=rec.line_records(BASE/(name+'.clock.jsonl.gz'))
    rec.validate_order(rows,lab.plan(name))
    assert len(rows)==len(clock)
    with gzip.open(BASE/(name+'.events.jsonl.gz'),'rb')as f:
        for i,(r,obs)in enumerate(zip(rows,clock),1):
            assert (i,r['arm'],r['profile'])==(obs['ordinal'],obs['arm'],obs['profile'])
            assert obs['poll_period_us']==10_000
            assert r['build']==manifest['binaries']['r4-arm64']
            raw=f.readline()
            assert hashlib.sha256(raw).hexdigest()==r['trace_sha256']
            t=json.loads(raw)
            assert all(r[k]==t[k]for k in ('experiment','block','profile','arm','seed'))
            if r['ok']:
                assert r['stage']=='complete'
                rec.time_check(r,r['size'])
                expect={'even':[160,160],'far':[350,350],'b240':[160,360],'common':[160]}
                assert r['limits']==expect[r['profile']]*2
                if r['size']>4*MIB:
                    marks=r['marks_us']
                    assert len(marks)==r['size']//MIB
                    elapsed=[r['first_us'],*marks,r['elapsed_us']]
                    assert all(v<u for v,u in zip(elapsed[:-2],elapsed[1:-1])) and marks[-1]<=r['elapsed_us']
                else:assert r['marks_us'] is None
                if r['compete']:
                    for k in ['prior','incumbent']:
                        x=r[k]
                        assert x['bytes']>0 and abs(x['mbps']-8000*x['bytes']/x['elapsed_ns'])<.00000051
                    assert r['prior']['elapsed_ns']>=2_000_000_000
                if r['arm']!='tcp':
                    assert (r['active4'],r['active6'],r['fast'])==(2,2,4)
                    assert t['s']['server'] and not t['c']['server']
                    assert t['s']['omit']==r['omit'] and not t['c']['omit']
                    assert [e for e in t['c']['events']if e[0]==0]==[[0,0]]
                    for side in ('s','c'):
                        assert r[side]['race']==0
                        if r['mode'] in ('path','piggy'):assert not r[side]['session_due']
                        if r['mode'] in ('timer','path'):assert not r[side]['formed_sym_bytes']
                        trace=t[side]
                        assert abs(trace['drift_ns'])<100_000 and trace['count']==len(trace['events'])<=32768
                        widths=dict(tr.WIDTH)
                        widths[12]=6
                        assert all(len(v)==widths[v[0]]for v in trace['events'])
                        if not r['detail']:assert all(v[0]in(0,5,10)for v in trace['events'])
                else:assert not t.get('s') and not t.get('c')
            yield r,obs,t
        assert not f.read(1)

def summarize_base(r):
    result=dict(series=r['experiment'],block=r['block'],profile=r['profile'],arm=r['arm'],ok=r['ok'])
    if not r['ok']:
        return dict(result,reason=r['reason'])
    # 前文开销按入队前计量，不能用出队字节替换。传播中残留的帧可能跨过计数边界。
    back=[q for k,q in r['net'].items() if k.startswith('rev')]
    x=dict(result,goodput=8*r['bytes']/r['elapsed_us'],elapsed_ms=r['elapsed_us']/1000,
           first_ms=r['first_us']/1000,return_bytes=sum(q['offered'] for q in back),
           return_departed=sum(q['bytes'] for q in back),return_drops=sum(q['drops'] for q in back))
    if r['arm']=='tcp':return x
    x.update(retry=r['s']['retry'],duplicates=r['c']['dup'],cross=r['s']['cross'],sources=r['s']['sources'],
             lane_reports=r['c']['formed_paths'],session_triggers=r['c']['session_due'])
    for j,k in enumerate('AB'):
        if 'fwd'+str(j) not in r['net']:continue
        q=r['net']['fwd'+str(j)]
        x[k+'_offered']=q['attempts']
        x[k+'_departed']=q['packets']
        x[k+'_drops']=q['drops']
        x[k+'_bytes']=q['bytes']
        x[k+'_service_ms']=8000*q['bytes']/(r['rate']*1e6)
    if 'B_bytes'in x:x['residual_ms']=x['elapsed_ms']-x['B_service_ms']
    return x

def summarize_cc(r,t,x):
    # 对齐后的时间原点来自请求端，只数计时区间内的状态转移，不把结算期当作稳态。
    end=r['elapsed_us']*1000
    codes=[v for v in t['s']['events'] if v[0]==5 and 0<=v[1]<end]
    extra={(v[1],v[2]):v for v in t['s']['events']if v[0]==10}
    marks=r.get('marks_us')
    mid=marks[len(marks)//2-1]*1000 if marks else end/2
    transitions=[]
    for j,k in enumerate('AB',1):
        g=[v for v in codes if v[2]==j]
        assert g and all(v[3]in(0,1,2)and v[4]in(0,1,2)for v in g)
        assert all(a[4]==b[3] for a,b in zip(g,g[1:]))
        changes=[v for v in g if v[3]==0 and v[4]!=0]
        assert len(changes)<=1
        entry=changes[0] if changes else None
        hit=bool(entry and entry[24]==11 and entry[25] and entry[20]>0)
        if hit:tr.controlled_transition(entry,extra[entry[1],j],r['omit'])
        x[k+'_cut']=int(hit and not r['omit'])
        x[k+'_gate']=int(hit)
        x[k+'_loss_exit']=int(bool(entry and entry[24]==2))
        x[k+'_exit_ms']=entry[1]/MS if entry else None
        x[k+'_exit_code']=entry[24] if entry else -1
        x[k+'_post_cycles']=sum(v[10]!=v[11] and v[1]>=mid for v in g)
        x[k+'_post_switches']=sum(v[1]>=mid and v[3]!=v[4] for v in g)
        x[k+'_post_probe']=int(any(v[1]>=mid and v[4]==2 for v in g))
        if entry:transitions.append(entry[1])
    x['both_cut']=x['A_cut']*x['B_cut']
    x['both_gate']=x['A_gate']*x['B_gate']
    x['both_exited']=int(len(transitions)==2)
    x['both_before_mid']=int(x['both_exited'] and max(transitions)<mid)
    x['last_exit_ms']=max(transitions)/MS if x['both_exited'] else None
    x['min_cycles']=min(x['A_post_cycles'],x['B_post_cycles'])

def long_counters(r,x):
    marks=r['marks_us']
    n=len(marks)
    assert n%4==0
    for i in range(4):
        t=marks[(i+1)*n//4-1]-(marks[i*n//4-1] if i>0 else 0)
        x['Q'+str(i+1)+'_mbps']=2*n*MIB/t
    x['back_mbps']=4*n*MIB/(marks[-1]-marks[n//2-1])
    x['Qchange_pct']=100*(x['Q4_mbps']/x['Q3_mbps']-1)
    x['mark_overhead_us']=r['elapsed_us']-marks[-1]
    if r['compete']:
        active=r['incumbent']
        x['prior_mbps']=8000*r['prior']['bytes']/r['prior']['elapsed_ns']
        x['window_extra_ms']=active['elapsed_ns']/MS-x['elapsed_ms']
        assert x['window_extra_ms']>=-.01
        a,b=[v*8000/active['elapsed_ns']for v in (r['bytes'],active['bytes'])]
        x.update(entrant=a,cubic=b,combined=a+b,incumbent_pct=100*b/(a+b),
                 bracket_pct=100*x['window_extra_ms']/x['elapsed_ms'],
                 jain=(a+b)**2/(2*(a*a+b*b)))

def packet_trace(r,t,x):
    q,delta=tr.check_queues(r,t)
    x.update(max_frame_delta=delta,max_poll_ms=max(np.diff(tr.abscissa(q))))
    end=r['elapsed_us']*1000
    send=t['s']['events']
    recv=t['c']['events']
    # code 6 为发送批次中的一个包，code 1 给出实际成功前缀及 UDP 调用区间。
    writes={}
    for z in send:
        if z[0]!=1:continue
        assert z[9]<=z[10] and z[6]<=z[5]
        for j in range(z[6]):
            key=z[3],z[4]+j
            assert key not in writes
            writes[key]=z
    slots={(z[2],z[3]):z for z in send if z[0]==6}
    assert len(slots)==sum(z[0]==6 for z in send)
    sources={z[4]:z for z in slots.values() if z[4] and z[7]==0}
    assert len(sources)==r['s']['sources']
    arrivals=[[],[]]
    seen=set()
    duplicates=0
    for a in sorted([z for z in recv if z[0]==12],key=lambda z:z[1]):
        family,lane,pn,sym=a[2:]
        key=lane,pn
        tx,edge=slots[key],writes[key]
        assert edge[2]==family and tx[4]==sym and edge[9]<=edge[10]<=a[1]
        if sym in seen:
            duplicates+=1
            continue
        seen.add(sym)
        origin=sources[sym]
        if not 0<=a[1]<=end or origin[6]==0:continue
        arrivals[family].append((a[1],edge[9],edge[10],int(bool(tx[7])),origin[6],writes[origin[2],origin[3]][2]))
    assert duplicates==r['c']['dup']
    assert len(seen)==r['s']['sources']
    x['B_last']=int(arrivals[1][-1][0]>arrivals[0][-1][0])
    x['end_gap_ms']=(end-max(a[-1][0] for a in arrivals))/MS
    for j,k in enumerate('AB'):
        a=arrivals[j]
        rx,lo,hi,retry,_,_=a[-1]
        if k=='B':assert hi==max(z[2] for z in a)
        x[k+'_last_rx_ms']=rx/MS
        x[k+'_last_write_ms']=hi/MS
        x[k+'_last_send_to_rx_ms']=(rx-hi)/MS
        x[k+'_last_call_ms']=(hi-lo)/MS
        x[k+'_tail_ms']=(end-rx)/MS
        x[k+'_last_retry']=retry
        x[k+'_useful']=len(a)
        x[k+'_useful_stream_wire']=sum(u[4]for u in a)
        x[k+'_useful_repair']=sum(u[3]for u in a)
        x[k+'_from_other']=sum(u[5]!=j for u in a)
        x[k+'_arrived_by_800']=sum(u[0]<800*MS for u in a)
        x[k+'_first_assigned']=sum(z[6]>0 and writes[z[2],z[3]][2]==j for z in sources.values())
        field=5+j*5
        x[k+'_max_frames']=int(q[:,field].max())
        # 时间加权平均，窗口固定在请求开始后的 400 到 600 ms。
        mid=tr.abscissa(q)
        lo,hi=400,600
        knots=np.r_[lo,mid[(mid>lo)&(mid<hi)],hi]
        levels=np.interp(knots,mid,q[:,field])
        x[k+'_q400_600']=float(np.sum(np.diff(knots)*(levels[1:]+levels[:-1])/2)/(hi-lo))
        x[k+'_writes400_600']=8*sum(z[7]for z in send if z[0]==1 and z[2]==j and lo*MS<z[10]<=hi*MS)/200000
    assert abs(x['elapsed_ms']-sum(x['B_'+k]for k in ('last_write_ms','last_send_to_rx_ms','tail_ms')))<1e-7
    # 对每条传输逐符号核对首发与首达的守恒关系，不能把重传总数当作跨族转移量。
    for k,other in (('A','B'),('B','A')):
        assert x[k+'_useful']==x[k+'_first_assigned']+x[k+'_from_other']-x[other+'_from_other']
    assert sum(len(z)for z in arrivals)<=len(seen)
    assert r['s']['unsent']==0
    return x

def row_metrics(r,obs,t):
    x=summarize_base(r)
    x.update(poll_us=obs['max_excess_us'],flag=int(obs['ge50ms']>0))
    if r['ok']:
        if r['arm']!='tcp':summarize_cc(r,t,x)
        if r['marks_us']:long_counters(r,x)
        if r['detail']:packet_trace(r,t,x)
    return x

def original():
    trials=[]
    for name in ['timing','timingrep']:
        data=rec.study(name)
        clock=rec.line_records(rec.DATA/'clock'/(name+'.jsonl.gz')) if name=='timingrep' else None
        if clock is not None:assert len(clock)==len(data)
        for pos,r in enumerate(data):
            if r['profile']=='b240' and r['arm']in ('path','timer'):
                assert r['ok']
                x=summarize_base(r)
                x.update(flag=0,poll_us=None)
                if clock is not None:
                    obs=clock[pos]
                    assert (obs['ordinal'],obs['profile'],obs['arm'])==(pos+1,r['profile'],r['arm'])
                    x.update(flag=int(obs['ge50ms']>0),poll_us=obs['max_excess_us'])
                trials.append(x)
    return trials

def estimate(d,logratio):
    n=len(d)
    assert n>1
    m=mean(d)
    hw=float(student.ppf(.975,n-1))*float(np.std(d,ddof=1))/math.sqrt(n)
    fn=(lambda x:100*math.expm1(x))if logratio else (lambda x:x)
    return dict(n=n,estimate=fn(m),low=fn(m-hw),high=fn(m+hw),
                median_pair=fn(median(d)),positive=sum(v>0 for v in d))

def paired(cells):
    results=[]
    for (series,profile),group in rec.groups(cells,['series','profile']).items():
        lookup={(x['block'],x['arm']):x for x in group if x['ok']}
        arms={r['arm']for r in group}
        ids=sorted({r['block'] for r in group})
        lag={r['block'] for r in group if r['flag']}
        contrasts=[('timer','path'),('piggy','full'),('cap','piggy'),('cap','full'),
                   ('fullcap','full'),('cap','fullcap'),('budget','cap'),('budget','tcp'),
                   ('full','tcp'),('cap','tcp')]
        for upper,lower in contrasts:
            if {upper,lower}-arms:continue
            for name,blocks in [('all',ids),('without_lag',[b for b in ids if b not in lag])]:
                if name=='without_lag' and not lag:continue
                match=[(lookup[b,upper],lookup[b,lower])for b in blocks
                       if (b,upper) in lookup and (b,lower)in lookup]
                if len(match)<2:continue
                for field in sorted(set.intersection(*(set(q) for pair in match for q in pair))):
                    if field in ('block','series','profile','arm','ok','poll_us','flag','A_exit_code','B_exit_code'):continue
                    if not all(isinstance(x[field],(int,float)) for pair in match for x in pair):continue
                    ratio=field in ('goodput','Q1_mbps','Q2_mbps','Q3_mbps','Q4_mbps','back_mbps','return_bytes','return_departed','cubic','entrant','combined')
                    d=[math.log(x[field]/y[field]) if ratio else x[field]-y[field] for x,y in match]
                    results.append(dict(series=series,profile=profile,contrast=upper+'/'+lower,metric=field,
                        sample=name,scale='percent' if ratio else 'difference',**estimate(d,ratio)))
        # 比较同一轮内两种发送策略下接收端解耦的相对效应。
        if {'full','fullcap','piggy','cap'}<=arms:
            for field in ('goodput','return_bytes'):
                delta=[]
                for b in ids:
                    if any((b,n)not in lookup for n in ('full','fullcap','piggy','cap')):continue
                    v=lambda arm:lookup[b,arm][field]
                    delta.append(math.log((v('cap')/v('fullcap'))/(v('piggy')/v('full'))))
                results.append(dict(series=series,profile=profile,contrast='interaction',metric=field,
                    sample='all',scale='percent',**estimate(delta,True)))
        if series=='long':
            for arm in sorted(arms):
                v=[lookup[b,arm]for b in ids if (b,arm)in lookup]
                d=[math.log(x['Q4_mbps']/x['Q3_mbps'])for x in v]
                results.append(dict(series=series,profile=profile,contrast=arm+'/self',metric='last_quarter',
                    sample='all',scale='percent',**estimate(d,True)))
    return results

def summary(rows):
    out=[]
    for (series,profile,arm),group in rec.groups(rows,['series','profile','arm']).items():
        ok=[x for x in group if x['ok']]
        z=dict(series=series,profile=profile,arm=arm,attempts=len(group),n=len(ok))
        for key in sorted(set().union(*(x.keys() for x in ok))):
            if key in ('block','profile','series','arm','ok'):continue
            v=[x[key]for x in ok if x.get(key)is not None]
            if not v:continue
            z[key+'_mean']=mean(v)
            z[key+'_median']=median(v)
            if key in ('flag','both_cut','both_gate','both_exited','both_before_mid','B_last',
                       'A_cut','B_cut','A_post_probe','B_post_probe','duplicates'):
                z[key+'_total']=sum(v)
        out.append(z)
    return sorted(out,key=lambda x:(x['series'],x['profile'],x['arm']))

def wan():
    # 与 WAN 既有计时口径一致，包含结算期，不按是否退出挑选传输。
    tr_rows=list(csv.DictReader((rec.DERIVED/'controls-trials.csv').open()))
    ok=[x for x in tr_rows if x['host']=='cross' and x['ok']=='True']
    exits=[x for x in csv.DictReader((rec.DERIVED/'controls-exits.csv').open())if x['host']=='cross']
    return dict(n=len(ok),updates=sum(int(x['samples'])for x in exits),
                both_startup=sum(int(x['startup_only'])for x in ok),
                left_A=sum(x['A_branch']!='-1'for x in ok),left_B=sum(x['B_branch']!='-1'for x in ok),
                **{k:median(float(x[k]) for x in ok)for k in ('elapsed_ms','A_srtt_ms','B_srtt_ms')})

def reduce_all(save=False):
    for name in PILOT:
        for r,obs,t in batches(name):row_metrics(r,obs,t)
    rows=original()
    for name in LABELS:
        trial=[row_metrics(*triplet) for triplet in batches(name)]
        print('checked',name,len(trial),'attempts,',sum(not r['ok']for r in trial),'incomplete')
        rows.extend(trial)
    estimates=paired(rows)
    cells=summary(rows)
    if save:
        rec.write_csv('exit-trials.csv',rows)
        rec.write_csv('exit-summary.csv',cells)
        rec.write_csv('exit-contrasts.csv',estimates)
        rec.write_csv('wan-startup.csv',[wan()])
    return rows,cells,estimates
