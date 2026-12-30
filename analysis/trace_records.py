"""Audit the follow-up and link each logged lane report to a UDP write and peer record."""
from collections import defaultdict
import gzip
import hashlib
import json
import subprocess as sp
import sys
import numpy as np
import records as rec

DIR=rec.DATA/'trace'
PLAN=json.loads((rec.EXP/'trace_design.json').read_text())
MS=1_000_000
RATES=8e-6
TRIALFILES=('records','events','clock')
WIDTH={0:2,1:13,2:6,3:5,4:6,5:32,6:8,7:5,8:5,9:3,10:7,11:11}
DEVICES=('fwd0','fwd1','rev0','rev1')

def inputs():
    return {DIR/(name+'.'+kind+'.jsonl.gz') for name in PLAN['series'] for kind in TRIALFILES}|{DIR/'build.json'}

def schedule(name):
    cfg=PLAN['series'][name]
    cmd=[sys.executable,str(rec.EXP/'trace_lab.py'),'--label',name,'--plan','--exe','unused','--output','unused',
         '--profiles',*PLAN['profiles'],'--arms',*PLAN['arms'],'--blocks',str(PLAN['blocks']),
         '--seed',str(cfg['seed']),'--control-every',str(PLAN['control_every'])]
    return json.loads(sp.check_output(cmd))

def check_shapes(t,condition):
    for side in ['s','c']:
        data=t[side]
        assert data['count']==len(data['events'])<=16384
        assert data['server']==(side=='s')
        assert data['omit']==(side=='s' and condition=='omit')
        assert all(len(e)==WIDTH[e[0]] for e in data['events'])
        assert data['span_ns']>=0 and data['end_span_ns']>=0
        assert abs(data['drift_ns'])<100_000
        assert all(0<=e[6]<=e[5] and e[9]<=e[10] for e in data['events'] if e[0]==1)
    assert [e for e in t['c']['events'] if e[0]==0]==[[0,0]]
    assert all(len(sample)==22 and sample[0]<=sample[1] for sample in t['q'])

def abscissa(t):
    return (t[:,0]+t[:,1])*.5/MS

def check_queues(r,t):
    q=np.asarray(t['q'],dtype=np.int64)
    assert q[0,1]<0 and q[-1,0]>r['elapsed_us']*1000
    assert np.all(q[:-1,1]<=q[1:,0]) and np.all(q[:,2:]>=0)
    # tc -s observations enclose setup/settlement at slightly different instants.
    # Check for comparable packet counts, without assuming identical cutoffs.
    diff=[]
    for i,dev in enumerate(DEVICES):
        b=2+5*i
        series=q[:,b:b+5]
        assert (np.diff(series[:,:3],axis=0)>=0).all()
        assert max(series[:,3])<=r['limits'][i]
        diff.append(abs(int(series[-1,1]-series[0,1])-r['net'][dev]['packets']))
    return q,max(diff)

def link_acks(t,end):
    # A loop can send independent pings before preparing its ACKs at the same time.
    # Pair with the first following submission in that loop, then require the receiver's
    # same (lane, packet number) and lane-report count. No nearest-time matching.
    received={}
    for v in t['s']['events']:
        if v[0]==4:
            k=tuple(v[2:4])
            assert k not in received
            received[k]=v
    due={}
    pending=defaultdict(list)
    origin={}
    linked=[]
    for v in t['c']['events']:
        code,at=v[:2]
        if code==9:origin[at]=v[2]
        if code==3:due[at]=v
        if code==2:pending[at].append(v)
        if code!=1 or at not in pending:continue
        reports=pending.pop(at)
        if not 0<=v[10]<=end:continue
        assert v[6]>0 and v[12]==0
        peer=received.pop((v[3],v[4]))
        assert peer[4]==len(reports) and peer[5]==v[2] and peer[1]>=v[9]
        reason=due.get(at)
        session=reason is not None and reason[2]==2
        lane_at=reason[4] if session else None
        if lane_at is not None:assert lane_at>at
        assert not session or at in origin
        linked.append(dict(check_ns=at,tx_lo_ns=v[9],tx_ns=v[10],rx_ns=peer[1],
                           family=v[2],lane=v[3],pn=v[4],reports=len(reports),standalone=v[11]==0,
                           trigger=0 if reason is None else reason[2],gap=origin.get(at,0) if session else 0,
                           slack_ns=None if lane_at is None else lane_at-v[10],
                           age_ns=v[10]-min(e[5] for e in reports),pending=sum(e[4] for e in reports)))
    assert not any(0<=k<end for k in pending)
    return linked,due

def controlled_transition(v,details,omit):
    # Verify the actual rate equation, independently of the tag identifying the switch case.
    assert v[3]==0 and v[4]==1
    assert v[24]==11 and v[25:28]==[1,1,0] and v[18]>12*MS and v[19]>v[18]+12*MS
    assert v[20]>0 and details[4]>0
    base=details[4]
    assert abs(base-min(v[5]+v[8]-v[7],v[30],v[21]))<=3
    expected=base if omit else base*v[20]/(v[20]+v[19])
    assert abs(expected-v[6])<=3,(expected,v)

def transitions(t,end,omit):
    log=t['s']['events']
    extra={(e[1],e[2]):e for e in log if e[0]==10}
    exits=[]
    for group in (1,2):
        ticks=[e for e in log if e[0]==5 and e[2]==group and 0<=e[1]<end]
        if not ticks:raise ValueError('missing sending group')
        v=next((v for v in ticks if v[3]==0 and v[4]!=0),None)
        if v is None:
            exits.append(dict(group=group,branch=-1,scaled=0,early=0))
            continue
        at=v[1]
        d=extra.get((at,group))
        scaled=int(v[24]==11 and v[25] and v[20]>0)
        if scaled:controlled_transition(v,d,omit)
        # The early-exit gate compares the current loss with two rounds' sampling resolution.
        gate=[a for a in log if a[0]==11 and a[2]==group and 0<=a[1]<=at and a[3]]
        if v[24]==2:
            assert gate and gate[-1][1]==at and gate[-1][9]>=gate[-1][10]
        x=[(a[9]-a[10])/1e7 for a in gate]
        exits.append(dict(group=group,branch=v[24],scaled=scaled,early=int(v[24]==2),
            time_ms=at/MS,rate_mbps=v[6]*RATES,before_mbps=v[5]*RATES,
            pre_factor_mbps=d[4]*RATES if scaled else None,
            prior_queue_ms=v[18]/MS,queue_ms=None if v[19]<0 else v[19]/MS,
            base_ms=v[20]/MS if v[20] else None,
            loss_gate_max_pp=max(x) if x else None,
            gate_below=int(bool(x) and max(x)<=0),gate_checks=len(gate),
            transition_rx_ns=at))
    return exits

def audit(name):
    cfg=PLAN['series'][name]
    manifest=json.loads((DIR/'build.json').read_text())
    assert manifest['sources']==rec.BUILDS['diagnostic']['sources']
    for file,digest in manifest.items():
        if file.endswith(('.py','.in','.json')):assert rec.HASH(rec.EXP/file)==digest,file
    trials=rec.line_records(DIR/(name+'.records.jsonl.gz'))
    clocks=rec.line_records(DIR/(name+'.clock.jsonl.gz'))
    rec.validate_order(trials,schedule(name))
    assert len(trials)==len(clocks)
    with gzip.open(DIR/(name+'.events.jsonl.gz'),'rb') as f:
        for i,(r,clock) in enumerate(zip(trials,clocks),1):
            assert (clock['ordinal'],clock['profile'],clock['arm'])==(i,r['profile'],r['arm'])
            traced=r['traced']
            assert (r['condition']!='reference')==traced
            binary=manifest if traced else rec.BUILDS['diagnostic']
            assert r['build']==binary['binaries']['r4-arm64']
            assert r['limits']==([160,160]*2 if r['profile']=='even' else [160,180]*2)
            t=None
            if traced:
                raw=f.readline()
                assert hashlib.sha256(raw).hexdigest()==r['trace_sha256']
                t=json.loads(raw)
                assert all(t[k]==r[k] for k in ['block','arm','profile','condition','seed'])
            r['host']=cfg['host']
            r['max_excess_us']=clock['max_excess_us']
            if not r['ok']:
                assert r['reason']
                yield r,None
                continue
            assert r['stage']=='complete'
            rec.time_check(r,4<<20)
            assert (r['active4'],r['active6'],r['fast'])==(2,2,4)
            for side in ['s','c']:
                counters=r[side]
                assert counters['race']==counters['reports']==counters['formed_sym_bytes']==0
                if r['arm']=='path':assert counters['session_due']==0
            if not traced:
                yield r,None
                continue
            check_shapes(t,r['condition'])
            q,discrepancy=check_queues(r,t)
            end=r['elapsed_us']*1000
            acks,due=link_acks(t,end)
            exits=transitions(t,end,r['condition']=='omit')
            yield r,dict(q=q,discrepancy=discrepancy,acks=acks,due=due,exits=exits,trace=t)
        assert not f.read(1)
