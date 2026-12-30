"""Paired route/buffer controls, six-arm replication and gated Full experiment."""
import argparse
import json
import random
import sys
from pathlib import Path
import lab
import diagnostic_lab
import trace_lab
BASE_TC=lab.tc
BASE_SHAPE=lab.Lab.shape
ORIG_ALIGN=trace_lab.align
ARMS=['path','timer','piggy','full','pad','ignore']
PROFILES=['even','b60','skew','ack20']
NATIVE=dict(even=160,b60=180,skew=280,ack20=280)
GATES=['slack','loss','hold','joint']

def cells(profile,series):
    n=NATIVE[profile]
    if series=='six':
        assert profile=='ack20'
        return [(a,'auto',n) for a in ARMS]
    if series=='smoke':
        return dict(even=[('path','pin',160),('timer','auto',180),('full','slack',160)],
            b60=[('timer','pin',160),('full','hold',180)],
            skew=[('full','joint',280)],ack20=[('full','loss',280),('full','joint',280),('pad','auto',280)])[profile]
    rows=[]
    if profile in ('even','b60'):
        rows.extend((a,p,b) for a in ('path','timer') for p in ('auto','pin') for b in (160,180))
    if profile=='ack20':
        rows.extend((a,'auto',n) for a in ARMS)
    else:rows.append(('full','auto',n))
    rows.extend(('full',p,n) for p in (GATES if profile in ('even','ack20') else ['joint']))
    assert len(rows)==len(set(rows))
    return rows

def plan(label,blocks,seed,series='all'):
    rng=random.Random(seed)
    out=[]
    for block in range(1,blocks+1):
        ps=['ack20'] if series=='six' else list(PROFILES)
        rng.shuffle(ps)
        for pr in ps:
            rows=cells(pr,series)
            rng.shuffle(rows)
            qseed=rng.randrange(1,2**30)
            for order,(arm,policy,limit) in enumerate(rows,1):
                out.append(dict(experiment=label,block=block,profile=pr,arm=arm,order=order,
                    seed=qseed,size=4<<20,streams=1,rate=24,queue=60,initial=40,ceiling=250,
                    lanes=4,timeout=45,policy=policy,limit_b=limit,condition=policy+str(limit),traced=True))
    return out

def shape(self,profile,seed,rate,load,queue=60):
    assert rate==24 and not self.shared
    old=lab.tc
    def bounded(prefix,iface,delay,p,burst,rate,seed,queue):
        limit=self.limit_b if iface.endswith('1') else 160
        # Keep delay and rate fixed. The old helper converts this budget to a limit.
        reserve=limit//2-delay
        assert reserve>=0 and delay in (20,30,80)
        actual=old(prefix,iface,delay,p,burst,rate,seed,reserve)
        assert limit==actual
        return limit
    lab.tc=bounded
    try:return BASE_SHAPE(self,profile,seed,rate,load,queue)
    finally:lab.tc=old

def align(trace):
    epoch=trace_lab.get_origin(trace)
    ORIG_ALIGN(trace)
    for v in trace['s']['events']:
        if v[0]==12:v[14]-=epoch

def trial(net,args,row):
    commands=net.commands
    def configured(path):
        x=commands(path)
        x[1].insert(-2,'LAB_POLICY='+row['policy'])
        return x
    net.commands=configured
    net.limit_b=row['limit_b']
    try:trace_lab.traced_trial(net,args,row)
    finally:net.commands=commands

def main():
    p=argparse.ArgumentParser(add_help=False)
    p.add_argument('--series',choices=['all','six','smoke'],default='all')
    a,rest=p.parse_known_args()
    assert not any(arg in rest for arg in ['--profiles','--arms','--bytes','--lanes','--rate','--initial','--ceiling','--queue','--streams','--timeout','--compete'])
    sys.argv[1:]=rest+['--profiles',*PROFILES,'--arms',*ARMS]
    if '--plan' not in rest:assert not Path(rest[rest.index('--output')+1]+'.events.gz').exists()
    lab.plan=lambda args:plan(args.label,args.blocks,args.seed,a.series)
    lab.Lab.trial=trial
    lab.Lab.shape=shape
    trace_lab.align=align
    diagnostic_lab.main()

if __name__=='__main__':main()
