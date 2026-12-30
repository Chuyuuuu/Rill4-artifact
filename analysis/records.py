"""Load the released data. Recreate randomized schedules before any reduction."""
import csv
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
from collections import defaultdict

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'
EXP=ROOT/'experiments'
DERIVED=ROOT/'derived'
TEX=ROOT/'manuscript'
sys.path.insert(0,str(EXP))
import lab
import diagnostic_lab
BUILDS=json.loads((DATA/'builds.json').read_text())
PLANS=json.loads((EXP/'design.json').read_text())
HASH=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def write_csv(filename,rows):
    p=DERIVED/filename
    p.parent.mkdir(exist_ok=True,parents=True)
    cols=list(dict.fromkeys(k for r in rows for k in r))
    assert rows and cols
    with p.open('w',encoding='utf-8',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=cols,lineterminator='\n')
        w.writeheader();w.writerows(rows)

def groups(rows,keys):
    out=defaultdict(list)
    for r in rows:out[tuple(r[k] for k in keys)].append(r)
    return out

def line_records(path):
    with gzip.open(path,'rt',encoding='utf-8') as fp:
        return [json.loads(r) for r in fp]

def schedule(name):
    runner='lab.py'
    base=[]
    if name=='pico':runner='pico_lab.py';base=['--pico','unused']
    if name in ('timing','timingrep'):runner='diagnostic_lab.py'
    cmd=[sys.executable,str(EXP/runner),'--label',name,'--plan','--exe','unused','--output','unused']
    return json.loads(sp.check_output(cmd+base+PLANS[name]))

def validate_order(actual,expected,complete=True):
    if complete:assert len(actual)==len(expected),(len(actual),len(expected))
    else:assert len(actual)<=len(expected)
    for i,(a,e) in enumerate(zip(actual,expected),1):
        assert all(a[k]==v for k,v in e.items()),(i,{k:(a[k],v)for k,v in e.items()if a[k]!=v})

def lab_digest(name,arm):
    if arm in ('sp','mp','spc','mpc'):return BUILDS['picoquic']['sha256']
    kind='diagnostic' if name in ('timing','timingrep') else 'study'
    return BUILDS[kind]['binaries']['r4-arm64']

def time_check(x,size):
    assert x['bytes']==size and x['ok'] and x['elapsed_us']>0
    assert abs(x['mbps']-8*size/x['elapsed_us'])<=.00000051
    if 'first_us' in x:assert 0<=x['first_us']<=x['elapsed_us']

def audit_lab(name,rows,complete=True):
    exp=schedule(name)
    validate_order(rows,exp,complete)
    for r in rows:
        mode=r['arm']
        assert r['build']==lab_digest(name,mode)
        assert dt.datetime.fromisoformat(r['start_utc']).utcoffset()==dt.timedelta(0)
        if not r['ok']:
            assert r['reason']
            continue
        assert r['stage']=='complete'
        time_check(r,r['size']*r['streams'])
        profile=r['profile']
        n=1 if lab.PROFILES[profile][4] else 2
        assert set(r['net'])=={d+str(i) for d in ['fwd','rev'] for i in range(n)}
        assert sum(a['offered']for d,a in r['net'].items() if d.startswith('fwd'))>=r['bytes']
        assert all(v>=0 for item in r['net'].values()for v in item.values())
        if mode in ('mp','mpc','sp','spc'):
            assert r['validated']==1+int(mode.startswith('mp')) and r['mp']==r['validated']-1
        else:
            assert r['active4']+r['active6']==r['lanes']
            if name!='pico':assert (r['active4'],r['active6'])==(2,2)
            assert r['fast']==(0 if mode=='std' else r['lanes'])
            for side in ('s','c'):
                a=r[side]
                assert a['race']==0
                assert 0<=a['cancel']<=a['retired'] and 0<=a['bits']<=a['retired']
                assert a['gt40']<=a['gt10']<=a['gt1']<=a['other']
                assert a['cross']<=a['retry']
                if mode in ('path','timer','pad'):assert a['reports']==0
                if mode in ('path','piggy') and 'session_due' in a:assert a['session_due']==0
                if mode=='timer':assert a['formed_sym_bytes']==0
                assert 0<=a['same']+a['other']<=a['retired']<=a['sources']
                if mode in ('path','timer','pad','ignore'):assert a['retired']==0
                if mode=='cum':assert a['bits']==0
    return rows

def study(name):
    return audit_lab(name,line_records(DATA/'lab'/(name+'.jsonl.gz')))

def validate_sources():
    variants=('study','diagnostic')
    for variant in variants:
        for filename,digest in BUILDS[variant].items():
            if filename.endswith(('.py','.in')):assert HASH(EXP/filename)==digest
    assert len({BUILDS[k]['sources']['r4']for k in variants})==1

if __name__=='__main__':
    validate_sources()
    for name in PLANS:
        rows=study(name)
        print(name,len(rows),'incomplete',sum(not r['ok'] for r in rows))
