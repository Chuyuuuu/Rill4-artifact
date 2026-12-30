"""Verify the paired designs and retain unmatched submissions in lossy conditions."""
from collections import defaultdict,Counter
from contextlib import ExitStack
import gzip
import hashlib
import json
import numpy as np
import records as rec
import trace_records as old
import controls_lab as lab

DIR=rec.DATA/'controls'
SPEC=json.loads((rec.EXP/'controls_design.json').read_text())
MS=old.MS
WIDTH={**old.WIDTH,12:15,13:6,14:5,15:4}
KEYS=['experiment','block','profile','arm','policy','limit_b','order']
ID=['host','block','profile','arm','policy','limit_b','order']

def names(name):
    if name=='routewan':return ['records','s','c','windows']
    return ['records','events','clock']

def inputs():
    return {DIR/(name+'.'+k+'.jsonl.gz') for name in SPEC['series'] for k in names(name)}|{DIR/'build.json'}

def schedule(name):
    cfg=SPEC['series'][name]
    if cfg['scope']=='strict':
        import strict_lab
        return strict_lab.plan(name,cfg['blocks'],cfg['seed'])
    return lab.plan(name,cfg['blocks'],cfg['seed'],cfg['scope'])

def manifest():
    obj=json.loads((DIR/'build.json').read_text())
    assert obj['sources']==rec.BUILDS['diagnostic']['sources']
    for k,v in obj.items():
        if k.endswith(('.py','.in','.json')):assert rec.HASH(rec.EXP/k)==v,k
    return obj['binaries']

def take(stream,expected):
    line=stream.readline()
    assert hashlib.sha256(line).hexdigest()==expected
    return json.loads(line)

def checks(r,t,field):
    for side in ('c','s'):
        d=t[side]
        assert d['count']==len(d['events'])<=32768
        assert d['server']==(side=='s') and not d['omit']
        assert d['policy']==(r['policy'] if side=='c' else '')
        assert d['span_ns']>=0 and d['end_span_ns']>=0 and abs(d['drift_ns'])<100000
        assert all(len(v)==WIDTH[v[0]] for v in d['events'])
        assert all(0<=v[6]<=v[5] and v[9]<=v[10] for v in d['events'] if v[0]==1)
    assert [v for v in t['c']['events'] if v[0]==0]==[[0,0]]
    q=np.array(t['q'],dtype='int64')
    assert q.ndim==2 and q.shape[1]==22 and np.all(q[:,0]<=q[:,1])
    q,delta=old.check_queues(r,t)
    assert r['limits']==[160,r['limit_b']]*2
    assert (r['active4'],r['active6'],r['fast'])==(2,2,4)
    assert set(r['net'])==set(old.DEVICES)
    assert all(x>=0 for d in r['net'].values() for x in d.values())
    assert sum(r['net'][k]['offered'] for k in old.DEVICES[:2])>=r['bytes']
    assert r['stage']=='complete' and r['size']==1<<22
    rec.time_check(r,r['size'])
    for side in 'sc':
        a=r[side]
        assert a['race']==0
        assert 0<=a['same']+a['other']<=a['retired']<=a['sources']
        if r['arm'] in ('path','timer','pad','ignore'):assert a['retired']==0
        if r['arm'] in ('path','timer','pad'):assert a['reports']==0
        if r['arm'] in ('path','piggy'):assert a['session_due']==0
        if r['arm'] in ('path','timer'):assert a['formed_sym_bytes']==0
        if side=='s':assert not sum(v for k,v in a.items() if k.startswith('gate_'))
        if r['policy'] not in ('slack','joint'):assert not a['gate_skip']+a['gate_pass']
        if r['policy'] not in ('hold','joint'):assert not a['gate_hold']
        if r['policy'] not in ('loss','joint'):assert not a['gate_loss']+a['gate_age']+a['gate_block']
        if r['policy']!='pin':assert not a['gate_pin']
    if field:
        assert not r['adapter_errors'] and all(d['ports']>=2 for d in r['adapter'])
        assert all(d['in_bytes'] and d['out_bytes'] for d in r['adapter'])
        assert min(v[9] for v in t['s']['events'] if v[0]==1 and v[7]>=1000 and v[6]>0)==0
    return q,delta

def ack_records(t,field):
    """One row per submitted ACK-bearing record. All matches require (lane, PN)."""
    by_id={}
    sym={}
    for v in t['s']['events']:
        if v[0] in (4,14):
            dest=by_id if v[0]==4 else sym
            pair=tuple(v[2:4])
            assert pair not in dest
            dest[pair]=v
    due={}
    separate={}
    for e in t['c']['events']:
        if e[0]==3:due[e[1]]=e
        if e[0]==13:separate[e[1]]=e
    path=defaultdict(list)
    session={}
    linked=[]
    for v in t['c']['events']:
        code,at=v[:2]
        if code==2:path[at].append(v)
        if code==15:session[at]=v
        if code!=1 or not v[6]:continue
        lanes=path.pop(at,[])
        report=session.pop(at,None)
        if not lanes and not report and at not in separate:continue
        if not lanes and report and not report[2] and at not in separate:continue
        pic=separate.get(at)
        if pic and pic[2:4]!=[v[3],v[2]]:
            assert not lanes and report is None
            continue
        if not lanes and not report and pic:continue
        pair=tuple(v[3:5])
        event=by_id.pop(pair,None) if lanes else None
        symack=sym.pop(pair,None) if report and report[2]>0 else None
        if event is not None:assert event[4]==len(lanes) and event[5]==v[2]
        if symack is not None:assert symack[4]==v[2]
        received=event if event is not None else symack
        if received and not field:assert received[1]>=v[9]
        trigger=due.get(at)
        si=trigger is not None and trigger[2]==2
        lane_due=trigger[4] if si else None
        if lane_due is not None:assert lane_due>at
        if pic:
            assert pic[4]==si and pic[2]==v[3] and pic[3]==v[2]
            separate.pop(at)
        linked.append(dict(check_ns=at,tx_lo_ns=v[9],tx_ns=v[10],peer_ns=received[1] if received else None,
            family=v[2],lane=v[3],pn=v[4],record_bytes=v[7],reports=len(lanes),field_bytes=report[2] if report else 0,
            standalone=int(pic is not None),trigger=trigger[2] if trigger else 0,deadline_ns=lane_due,
            slack_ns=lane_due-v[10] if lane_due is not None else None,
            age_ns=v[10]-min(l[5]for l in lanes) if lanes else None))
    return linked,dict(unsent_reports=sum(map(len,path.values())),unlinked_peer=len(by_id)+len(sym),
                       other_standalone=len(separate))

def audit(name):
    b=manifest()
    field=name=='routewan'
    host=SPEC['series'][name]['host']
    read=lambda part:DIR/(name+'.'+part+'.jsonl.gz')
    rows=rec.line_records(read('records'))
    rec.validate_order(rows,schedule(name))
    if field:
        windows=rec.line_records(read('windows'))
        assert len(set(r['part'] for r in rows))==len(windows)
        assert all(v['part'] in {r['part']for r in rows} for v in windows)
    else:
        clocks=rec.line_records(read('clock'))
        assert len(rows)==len(clocks)
    with ExitStack()as stack:
        streams={k:stack.enter_context(gzip.open(read(k),'rb')) for k in (('s','c') if field else ('events',))}
        for i,r in enumerate(rows,1):
            r['host']=host
            if field:
                assert r['server_build']==b['r4-arm64'] and r['client_build']==b['r4-amd64']
                trace={}
                for key in ('s','c'):
                    if key+'_trace_sha256' not in r:assert not r['ok'];continue
                    info=take(streams[key],r[key+'_trace_sha256'])
                    assert info['id']==r['id']
                    trace[key]=info['endpoint']
                    if key=='c':trace['q']=info['q']
            else:
                assert r['build']==b['r4-amd64' if host=='client' else 'r4-arm64']
                clock=clocks[i-1]
                assert (clock['ordinal'],clock['profile'],clock['arm'])==(i,r['profile'],r['arm'])
                r['max_excess_us']=clock['max_excess_us']
                trace=take(streams['events'],r['trace_sha256'])
                assert all(trace[k]==r[k]for k in ['block','arm','profile','condition','seed'])
            if not r['ok']:
                assert any(k in r for k in ['reason','issues','controller_error'])
                yield r,None
                continue
            q,delta=checks(r,trace,field)
            if host=='client':
                merged=r['condition']=='merged'
                assert r['reverse_extra_ms']==(10 if r['profile']=='b60' else 0)
                assert r['prequeue_drops']==0
                a,z=r['net']['rev0'],r['net']['rev1']
                assert z['attempts']>0 and z['drops']==0 and (z['packets']==0)==merged
                assert a['packets']>0
                if merged:assert max(q[:,20])==0
            links,unmatched=ack_records(trace,field)
            caps=[v for v in trace['s']['events'] if v[0]==12]
            ticks=Counter((v[1],v[2]) for v in trace['s']['events'] if v[0]==5)
            assert caps and all((v[1],v[2]) in ticks and v[14]>=v[1] and min(v[5],v[6],v[7])>=0 for v in caps)
            if r['policy']=='pin':
                assert all(not v[3]for v in trace['c']['events'] if v[0]==13)
                assert r['c']['gate_pin']+r['c']['gate_none']==r['c']['gate_pick']
            yield r,dict(trace=trace,q=q,links=links,caps=caps,delta=delta,**unmatched)
        assert all(not f.read(1) for f in streams.values())
