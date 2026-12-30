"""Strict return control on the client machine. Run in an empty namespace only.

Pinning standalone ACKs does not redirect feedback piggybacked on another
transmission. Compare Pin to the same Pin with every reverse Ethernet frame
using the rate-limited A queue. Preserve the B propagation delay at both
settings through the same pre-queue delay in both routing conditions.
"""
import argparse
import json
import os
from pathlib import Path
import random
import sys
import controls_lab as ctl
import diagnostic_lab
import field_link
import lab
import trace_lab

def plan(label,blocks,seed):
    rng=random.Random(seed)
    out=[]
    for block in range(1,blocks+1):
        pp=['even','b60']
        rng.shuffle(pp)
        for profile in pp:
            cells=[(a,u)for a in ['path','timer']for u in ['separate','merged']]
            rng.shuffle(cells)
            seed_tc=rng.randrange(1,2**30)
            for i,(arm,u) in enumerate(cells,1):
                out.append(dict(experiment=label,block=block,profile=profile,arm=arm,order=i,
                    seed=seed_tc,size=4<<20,streams=1,rate=24,queue=60,initial=40,ceiling=250,
                    lanes=4,timeout=45,policy='pin',limit_b=160,condition=u,traced=True))
    return out

def shape(net,profile,seed,rate,load,queue=60):
    delay=lab.PROFILES[profile][1]//2
    assert not net.shared and profile in ['even','b60'] and rate==24
    limits=[]
    for i,(p,d) in enumerate(net.paths):
        # The B reverse propagation increment is applied before the bridge.
        ms=delay if d=='fwd1' else 20
        limits.append(field_link.legacy_tc(p,d,ms,0,False,24,seed+i*107,80-ms))
    return limits

def address(dev):
    return json.loads(lab.run([],'ip','-j','link','show','dev',dev))[0]['address']

def config(net,row):
    assert os.stat('/proc/self/ns/net').st_ino!=os.stat('/proc/1/ns/net').st_ino
    assert net.paths==[(net.R,k)for k in ['fwd0','fwd1','rev0','rev1']]
    merged=row['condition']=='merged'
    extra=10 if row['profile']=='b60' else 0
    row['reverse_extra_ms']=extra
    options=['limit','160']+(['delay','10ms'] if extra else [])
    lab.run(net.C,'tc','qdisc','replace','dev','nc1','root','netem',*options)
    a=lab.stats(net.C,'nc1',True)['options']
    assert a['limit']==160 and abs(a.get('delay',{}).get('delay',0)-extra/1000)<1e-6
    assert not any(k.startswith('loss') for k in a)
    lab.run(net.R,'tc','filter','del','dev','rev1','egress')
    actions=['mirred','egress','redirect','dev','rev0'] if merged else ['pass']
    lab.run(net.R,'tc','filter','add','dev','rev1','egress','pref','1','matchall','action',*actions)
    mac=address('ns0'if merged else 'ns1')
    lab.run(net.C,'ip','-6','neigh','replace','fd91:2::1','lladdr',mac,'nud','permanent','dev','nc1')
    action=lab.run(net.R,'tc','filter','show','dev','rev1','egress').lower()
    assert ('mirred' in action and 'rev0'in action)==merged

def trial(net,args,row):
    config(net,row)
    before=lab.stats(net.C,'nc1',True)
    original=net.commands
    def command(path):
        # An unprivileged child inherits the private working directory.
        return original('./controls')
    net.commands=command
    try:ctl.trial(net,args,row)
    finally:
        net.commands=original
        after=lab.stats(net.C,'nc1',True)
        row['prequeue_drops']=after['drops']-before['drops']
        assert row['prequeue_drops']==0
    if row['ok']:
        b=row['net']['rev1']
        assert b['attempts']>0 and b['drops']==0
        assert (b['packets']==0)==(row['condition']=='merged')

def main():
    assert Path('./controls').resolve()==Path(sys.argv[sys.argv.index('--exe')+1]).resolve()
    p=argparse.ArgumentParser(add_help=False)
    p.add_argument('--blocks',type=int)
    p.add_argument('--label')
    p.add_argument('--seed',type=int)
    x,rest=p.parse_known_args()
    if '--plan' in rest:print(json.dumps(plan(x.label,x.blocks,x.seed)));return
    lab.checkns()
    assert os.getuid()==0 and int(os.environ['SUDO_UID'])!=0
    old=lab.run
    def run(prefix,*a):
        if a[:2]==('ip','mptcp'):return ''
        return old(prefix,*a)
    lab.run=run
    lab.plan=lambda args:plan(args.label,args.blocks,args.seed)
    lab.Lab.shape=shape
    lab.Lab.trial=trial
    trace_lab.align=ctl.align
    assert not Path(sys.argv[sys.argv.index('--output')+1]+'.events.gz').exists()
    sys.argv[1:]+=['--profiles','even','b60','--arms','path','timer']
    diagnostic_lab.main()

if __name__=='__main__':main()
