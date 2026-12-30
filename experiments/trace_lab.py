"""Narrow four-cell replication. Reuse the timing trial, digest, setup and settlement."""
import argparse
import contextlib
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import random
import select
import subprocess as sp
import sys

import diagnostic_lab
import lab

BASE_PLAN,BASE_TRIAL=lab.plan,lab.Lab.trial
ENDPOINTS,OPERATION=lab.endpoints,lab.operation
ROOT=Path(__file__).resolve().parent

def make_plan(args,period):
    assert set(args.profiles)=={'even','b60'} and set(args.arms)=={'path','timer'}
    assert (args.rate,args.queue,args.bytes,args.lanes,args.initial,args.ceiling,args.streams)==(24,60,4<<20,4,40,250,1)
    assert period==0 or (period>=2 and args.blocks%period==0)
    rng=random.Random(args.seed+19191)
    reference=set() if not period else {i+rng.randrange(period) for i in range(1,args.blocks+1,period)}
    pairs=BASE_PLAN(args)
    rows=[]
    for a,b in zip(pairs[::2],pairs[1::2]):
        assert a['profile']==b['profile'] and a['block']==b['block']
        variants=['normal','omit']+(['reference'] if a['block'] in reference else [])
        cells=[dict(x,traced=v!='reference',condition=v) for v in variants for x in [a,b]]
        rng.shuffle(cells)
        for i,x in enumerate(cells,1):x['order']=i
        rows.extend(cells)
    return rows

def read_trace(peer):
    peer.send('trace')
    if not select.select([peer.p.stdout],[],[],10)[0]:raise TimeoutError('trace output')
    f=io.BufferedReader(peer.p.stdout,65536)
    try:events=json.loads(f.readline())
    finally:f.detach()
    assert events['count']==len(events['events'])
    return events

def get_origin(trace):
    t,=[e[1] for e in trace['c']['events'] if e[0]==0]
    return t

def align(trace):
    # Remove boot-time offsets and retain exact differences in nanoseconds.
    origin=get_origin(trace)
    for side in ('s','c'):
        for v in trace[side]['events']:
            for j in {1:(1,9,10),2:(1,5),3:(1,4),5:(1,31),8:(1,2)}.get(v[0],(1,)):
                if not v[j]:
                    assert (v[0],j) in [(3,4),(8,2)]
                    v[j]=None
                else:v[j]-=origin
    for sample in trace['q']:
        sample[0]-=origin
        sample[1]-=origin

def traced_trial(net,args,row):
    trace={k:row[k] for k in ['block','profile','arm','seed','condition']}
    watcher=None
    commands=net.commands
    def endpoint_commands(path):
        result=commands(path)
        result[0].insert(-2,'LAB_OMIT_STARTUP_FACTOR='+str(int(row['condition']=='omit')))
        return result
    def run(*a,**kw):
        nonlocal watcher
        watcher=sp.Popen(net.R+[sys.executable,'-Bu',str(ROOT/'queue_trace.py')],stdin=sp.PIPE,stdout=sp.PIPE)
        if not select.select([watcher.stdout],[],[],5)[0] or watcher.stdout.readline()!=b'ready\n':
            raise RuntimeError('netem observer startup')
        return OPERATION(*a,**kw)
    @contextlib.contextmanager
    def peers(*a,**kw):
        with ENDPOINTS(*a,**kw) as channels:
            try:yield channels
            finally:
                if watcher is not None:
                    try:
                        data,_=watcher.communicate(input=b'\n',timeout=8)
                        if watcher.returncode:raise RuntimeError('netem observer exit')
                        trace['q']=json.loads(data)
                    finally:
                        if watcher.poll() is None:watcher.kill();watcher.wait()
                if row.get('ok'):
                    trace['s'],trace['c']=map(read_trace,channels[:2])
                    assert trace['s']['server'] and not trace['c']['server']
                    assert trace['s']['omit']==(row['condition']=='omit') and not trace['c']['omit']
                    align(trace)
    net.commands=endpoint_commands
    lab.endpoints,lab.operation=peers,run
    try:BASE_TRIAL(net,args,row)
    finally:
        net.commands=commands
        lab.endpoints,lab.operation=ENDPOINTS,OPERATION
        raw=(json.dumps(trace,separators=(',',':'))+'\n').encode()
        row['trace_sha256']=hashlib.sha256(raw).hexdigest()
        with open(str(args.output)+'.events.gz','ab') as stream:
            with gzip.GzipFile(filename='',fileobj=stream,mode='wb',compresslevel=2,mtime=0) as gz:
                gz.write(raw)
            stream.flush()
            os.fsync(stream.fileno())

def main():
    p=argparse.ArgumentParser(add_help=False)
    p.add_argument('--reference')
    p.add_argument('--control-every',default=0,type=int)
    opt,rest=p.parse_known_args()
    sys.argv[1:]=rest
    def trial(self,args,row):
        if row['traced']:return traced_trial(self,args,row)
        args.exe=str(Path(opt.reference).resolve())
        row['build']=hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
        return BASE_TRIAL(self,args,row)
    lab.plan=lambda a:make_plan(a,opt.control_every)
    lab.Lab.trial=trial
    if '--plan' not in rest:
        assert not opt.control_every or opt.reference
        assert not Path(rest[rest.index('--output')+1]+'.events.gz').exists()
    diagnostic_lab.main()

if __name__=='__main__':main()
