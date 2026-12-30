"""Small, paired follow-up in the isolated namespace laboratory. One object per process."""
import argparse
import contextlib
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import select
import subprocess as sp
import sys
import time
import competition
import lab
import trace_lab
import trial

ROOT=Path(__file__).resolve().parent
PLAN=json.loads((ROOT/'extension_design.json').read_text())
lab.PROFILES['far']=(230,230,0,0,False,False)
POLICIES={'full':'full','piggy':'piggy','path':'path','timer':'timer',
          'cap':'piggy','budget':'piggy','fullcap':'full','tcp':'tcp'}

def plan(label):
    cfg=PLAN[label]
    rng=random.Random(cfg['seed'])
    out=[]
    for block in range(1,cfg['blocks']+1):
        profiles=list(cfg['cells'])
        rng.shuffle(profiles)
        for profile in profiles:
            arms=cfg['cells'][profile][:]
            rng.shuffle(arms)
            seed=rng.randrange(1,2**30)
            for i,arm in enumerate(arms,1):
                out.append(dict(experiment=label,block=block,profile=profile,arm=arm,order=i,
                    mode=POLICIES[arm],omit=arm in ('cap','fullcap','budget'),seed=seed,size=cfg['mib']<<20,
                    streams=1,initial=12 if arm=='budget' else 40,ceiling=12 if arm=='budget' else 250,
                    rate=24,queue=60,timeout=105,
                    lanes=1 if arm=='tcp' else 4,detail=profile=='b240' and arm in ('path','timer'),
                    compete=profile=='common'))
    return out

@contextlib.contextmanager
def observer(net,events,detail):
    if not detail:
        yield
        return
    p=sp.Popen(net.R+[sys.executable,'-Bu',str(ROOT/'queue_trace.py')],stdin=sp.PIPE,stdout=sp.PIPE)
    try:
        if not select.select([p.stdout],[],[],6)[0] or p.stdout.readline()!=b'ready\n':
            raise RuntimeError('queue observer startup')
        yield
    finally:
        try:
            data,_=p.communicate(input=b'\n',timeout=8)
            if p.returncode:raise RuntimeError('queue observer exit')
            events['q']=json.loads(data)
        finally:
            if p.poll() is None:p.kill();p.wait()

@contextlib.contextmanager
def incumbent(net,row):
    if not row['compete']:
        yield
        return
    # 两种地址族和竞争流都经过同一个前向队列；计数器读数由控制管道传回。
    assert net.shared
    assert lab.run([],'sysctl','-n','net.ipv4.tcp_congestion_control')=='cubic'
    with competition.spawn([],competition.SENDER),competition.spawn(net.C,competition.RECEIVER) as bg:
        start=competition.snap(bg)
        time.sleep(2)
        begin=competition.snap(bg)
        row['prior']=competition.change(start,begin)
        assert row['prior']['bytes']>0
        try:yield
        finally:
            end=competition.snap(bg)
            row['incumbent']=competition.change(begin,end)

def run(net,row,exe,events):
    pr=row['profile']
    setup=net.shape(pr,row['seed'],24,False,60)
    row['limits']=setup
    commands=net.commands(exe)
    for cmd in commands:cmd.insert(-2,'LAB_WINDOW_ONLY='+str(int(not row['detail'])))
    commands[0].insert(-2,'LAB_OMIT_STARTUP_FACTOR='+str(int(row['omit'])))
    addr=(lab.A,'' if row['arm']=='tcp' else lab.B)
    with trial.endpoints(commands,row['mode'],row['lanes'],[addr]*2,row['initial'],row['ceiling']) as (s,c,init,ms):
        time.sleep(.35)
        row.update(setup_ms=ms,active4=init.get('v4'),active6=init.get('v6'),fast=init.get('fast'))
        if row['arm']!='tcp' and (init.get('v4'),init.get('v6'),init.get('fast'))!=(2,2,4):
            raise ValueError('incomplete lane setup')
        assert setup==net.shape(pr,row['seed'],24,True,60)
        before=net.read()
        ss,cs=s.ask('stats'),c.ask('stats')
        row['stage']='transfer'
        with observer(net,events,row['detail']):
            with incumbent(net,row):
                row.update(trial.operation(c,row['size'],timeout=row['timeout']))
        row.update(stage='settlement',ok=False)
        time.sleep(.32)
        after=net.read()
        row['net']={dev:{k:v-before[dev][k] for k,v in d.items() if k!='qlen'} for dev,d in after.items()}
        row['qend']=sum(d['qlen'] for d in after.values())
        row['s']=trial.difference(ss,s.ask('stats'))
        row['c']=trial.difference(cs,c.ask('stats'))
        if row['arm']!='tcp':
            events['s'],events['c']=map(trace_lab.read_trace,(s,c))
            assert events['s']['omit']==row['omit'] and not events['c']['omit']
            trace_lab.align(events)
        row.update(ok=True,stage='complete')

def collect(label,exe,out,skip):
    lab.checkns()
    os.umask(0o077)
    exe=str(Path(exe).resolve())
    digest=hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    logs=Path(str(out)+'.events.gz')
    if out.exists() or logs.exists():raise FileExistsError(str(out))
    schedule=plan(label)
    assert 0<=skip<len(schedule)
    with lab.Lab(schedule[0]['compete']) as net:
        for ordinal,row in enumerate(schedule[skip:],1):
            row.update(start_utc=trial.timestamp(),build=digest,ok=False,stage='setup')
            t={k:row[k]for k in ('experiment','block','profile','arm','seed')}
            t['q']=[]
            try:run(net,row,exe,t)
            except (ValueError,RuntimeError,TimeoutError,BrokenPipeError,AssertionError) as err:
                row.update(ok=False,reason=type(err).__name__+':'+str(err)[:64])
            raw=(json.dumps(t,separators=(',',':'))+'\n').encode()
            row['trace_sha256']=hashlib.sha256(raw).hexdigest()
            with logs.open('ab') as fp:
                with gzip.GzipFile(filename='',fileobj=fp,mode='wb',compresslevel=3,mtime=0)as g:g.write(raw)
                fp.flush();os.fsync(fp.fileno())
            trial.record(out,row)
            print(ordinal,row['profile'],row['arm'],row.get('mbps',row.get('reason')),
                  row.get('incumbent',{}).get('mbps',''),flush=True)
            if not row['ok']:raise RuntimeError('inspect incomplete row before resuming')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--label',required=True,choices=PLAN)
    ap.add_argument('--exe',default='./extension')
    ap.add_argument('--output',type=Path,default=Path('records.jsonl'))
    ap.add_argument('--plan',action='store_true')
    ap.add_argument('--skip',type=int,default=0)
    a=ap.parse_args()
    if a.plan:print(json.dumps(plan(a.label)[a.skip:]))
    else:collect(a.label,a.exe,a.output,a.skip)
