"""Real endpoint experiments inside temporary Linux network namespaces.

Run in a new, empty network namespace. This program does not change the host
network, persist network namespaces, publish ports, or run an SSH server.
"""
import argparse
import contextlib
import hashlib
import json
import math
import os
import random
import signal
import subprocess as sp
import sys
import time
from pathlib import Path
from trial import endpoints,difference,operation,record,timestamp

MB=1<<20
# RTTs in milliseconds. Columns are path A, path B, downstream loss, upstream
# loss, one shared bottleneck, and correlated rather than i.i.d. erasures.
PROFILES={
    'even':(40,40,0,0,False,False),
    'skew':(40,160,0,0,False,False),
    'both1':(40,160,1,1,False,False),
    'both5':(40,160,5,5,False,False),
    'both10':(40,160,10,10,False,False),
    'data5':(40,160,5,0,False,False),
    'ack5':(40,160,0,5,False,False),
    'ack20':(40,160,0,20,False,False),
    'burst':(40,160,1,1,False,True),
    'common':(40,40,0,0,True,False),
    'common5':(40,40,5,5,True,False),
    'even5':(40,40,5,5,False,False),
}
A='10.91.1.1:19404'
B='[fd91:2::1]:19404'

def run(prefix,*a):
    return sp.check_output(prefix+list(a),text=True,timeout=10).strip()

def tc(prefix,iface,delay,p,burst,rate,seed,queue):
    # 等量字节的近似排队预算，预留传播期间驻留的满长数据包。
    n=math.ceil((delay+queue)*rate*1000/(1500*8))
    options=['limit',str(n),'delay',f'{delay}ms']
    if p:
        if burst:
            options+=['loss','gemodel',f'{25*p/(100-p):.8f}%','25%','100%','0%']
        else:
            options+=['loss','random',str(p)+'%']
    options+=['rate',f'{rate}mbit','seed',str(seed)]
    run(prefix,'tc','qdisc','replace','dev',iface,'root','netem',*options)
    q=stats(prefix,iface,True)
    o=q['options']
    if o['limit']!=n or o['rate']['rate']!=rate*125000 or o['seed']!=seed:
        raise AssertionError('qdisc options')
    assert abs(o['delay']['delay']-delay/1000)<1e-6
    if p and not burst:assert abs(o['loss-random']['loss']-p/100)<1e-6
    if not p:assert not any(k.startswith('loss') for k in o)
    return n

def stats(prefix,dev,raw=False):
    r=json.loads(run(prefix,'tc','-s','-j','qdisc','show','dev',dev))
    t=next(q for q in r if q['kind']=='netem' and q['root'])
    if raw:return t
    answer={k:t[k] for k in ('bytes','packets','drops','qlen')}
    filters=json.loads(run(prefix,'tc','-s','-j','filter','show','dev',dev,'egress'))
    offered=next(q['options']['actions'][0]['stats'] for q in filters if 'options' in q)
    answer.update(offered=offered['bytes'],attempts=offered['packets'])
    return answer

def checkns():
    if os.stat('/proc/1/ns/net').st_ino==os.stat('/proc/self/ns/net').st_ino:
        raise SystemExit('Start with unshare --net in a new network namespace')
    if [x['ifname'] for x in json.loads(run([],'ip','-j','link'))]!=['lo']:
        raise SystemExit('An empty namespace is required')

def unpriv():
    if 'SUDO_UID' in os.environ and int(os.environ['SUDO_UID'])!=0:
        return ['setpriv','--reuid',os.environ['SUDO_UID'],'--regid',os.environ['SUDO_GID'],'--clear-groups','--no-new-privs']
    return []

def newns():
    ns=sp.Popen(['unshare','--net',sys.executable,'-u','-c',
                         'import sys;print("ready");sys.stdin.read()'],stdin=sp.PIPE,stdout=sp.PIPE)
    assert ns.stdout.readline()==b'ready\n'
    return ns,['nsenter','-t',str(ns.pid),'-n','--']

class Lab:
    def __init__(self,shared):
        self.shared=shared
        self.ns,self.C=newns()
        self.router,self.R=newns()
        self.count=1 if shared else 2
        self.paths=[(self.R,d+str(i)) for d in ('fwd','rev') for i in range(self.count)]
    def __enter__(self):
        for prefix in [[],self.C]:
            run(prefix,'ip','link','set','lo','up')
            run(prefix,'sysctl','-q','-w','net.ipv4.tcp_congestion_control=cubic')
            run(prefix,'ip','mptcp','limits','set','subflows','1','add_addr_accepted','1')
        # 两端先在 veth 边界分段，再在独立网桥的出口逐帧施加丢包。
        run(self.R,'sysctl','-q','-w','net.ipv6.conf.all.disable_ipv6=1','net.ipv6.conf.default.disable_ipv6=1')
        for i in range(self.count):
            br=f'br{i}'
            run(self.R,'ip','link','add',br,'type','bridge','mcast_snooping','0')
            run(self.R,'ip','link','set',br,'up')
            mac={}
            for prefix,dev,x in [([],f'ns{i}',1),(self.C,f'nc{i}',2)]:
                out=('fwd' if x==2 else 'rev')+str(i)
                run(prefix,'ip','link','add','dev',dev,'type','veth','peer','name',out)
                run(prefix,'ip','link','set',out,'netns',str(self.router.pid))
                run(self.R,'ip','link','set',out,'master',br,'up')
                run(prefix,'ip','link','set',dev,'mtu','1500','up')
                for side,devname in [(prefix,dev),(self.R,out)]:
                    run(side,'ethtool','-K',devname,'gro','off','gso','off','tso','off','tx-udp-segmentation','off')
                mac[x]=json.loads(run(prefix,'ip','-j','link','show','dev',dev))[0]['address']
                run(self.R,'tc','qdisc','add','dev',out,'clsact')
                run(self.R,'tc','filter','add','dev',out,'egress','matchall','action','pass')
            for prefix,dev,x in [([],f'ns{i}',1),(self.C,f'nc{i}',2)]:
                for j in ([0,1] if self.shared else [i]):
                    run(prefix,'ip','addr','add',f'10.91.{j+1}.{x}/24','dev',dev)
                    run(prefix,'ip','-6','addr','add',f'fd91:{j+1}::{x}/64','dev',dev,'nodad')
                    for other in (f'10.91.{j+1}.{3-x}',f'fd91:{j+1}::{3-x}'):
                        run(prefix,'ip','neigh','replace',other,'lladdr',mac[3-x],'nud','permanent','dev',dev)
        if not self.shared:
            run([],'ip','mptcp','endpoint','add','10.91.2.1','id','81','dev','ns1','signal')
        return self
    def __exit__(self,*a):
        if not self.shared:run([],'ip','mptcp','endpoint','delete','id','81')
        # 先删除本侧 veth。退出网桥命名空间后异步回收对端会与显式删除竞争。
        for i in range(self.count):
            run([],'ip','link','del',f'ns{i}')
        for ns in [self.router,self.ns]:
            ns.stdin.close()
            ns.wait(timeout=5)
            ns.stdout.close()
        assert [x['ifname'] for x in json.loads(run([],'ip','-j','link'))]==['lo']
    def shape(self,profile,seed,rate,load,queue=60):
        a,b,dl,ul,shared,burst=PROFILES[profile]
        assert self.shared==shared
        limits=[]
        for i,(prefix,ifname) in enumerate(self.paths):
            delay=(a,b)[i%self.count]//2
            p=(ul if ifname.startswith('rev') else dl) if load else 0
            limits.append(tc(prefix,ifname,delay,p,burst,rate,seed+107*i,queue))
        return limits
    def read(self):
        return {dev:stats(p,dev) for p,dev in self.paths}
    def commands(self,path):
        return [p+unpriv()+['env','LAB_SERVER_NS='+os.readlink('/proc/self/ns/net'),path,'study'] for p in [[],self.C]]
    def trial(self,args,row):
        mode=row['arm']
        primary,alt=A,B
        if mode=='b':primary=B
        if mode in ['a','b','tcp','mptcp','quic','one']:alt=''
        lanes=1 if mode in ['tcp','mptcp','quic','one'] else args.lanes
        if mode in ('a','b','one'):mode='full'
        if mode=='mptcp' and self.shared:raise ValueError('MPTCP requires two devices')
        setup=self.shape(row['profile'],row['seed'],args.rate,False,args.queue)
        row.update(limits=setup)
        addrs=[(primary,alt)]*2
        if mode=='mptcp':addrs[0]=('10.91.1.1:19404','')
        with endpoints(self.commands(args.exe),mode,lanes,addrs,args.initial,args.ceiling) as (s,c,init,ms):
            time.sleep(.35)
            row.update(setup_ms=ms,active4=init.get('v4'),active6=init.get('v6'),fast=init.get('fast'))
            if mode=='mptcp':
                for _ in range(12):
                    row['subflows']=len(run(self.C,'ss','-Htn','state','established','( dport = :19404 )').splitlines())
                    if row['subflows']==2:break
                    time.sleep(.1)
                if row['subflows']!=2:raise ValueError('MPTCP subflow setup')
            if mode not in ('tcp','quic','mptcp'):
                if init['v4']+init['v6']!=lanes:raise ValueError('incomplete lane setup')
                if init['fast']!=(0 if mode=='std' else lanes):raise ValueError('unexpected data plane')
            self.shape(row['profile'],row['seed'],args.rate,True,args.queue)
            prev=self.read()
            ss=s.ask('stats')
            cs=c.ask('stats')
            row.update(stage='transfer')
            try:
                row.update(operation(c,row['size'],count=args.streams,timeout=args.timeout))
            finally:
                time.sleep(.32)
                current=self.read()
                row['net']={dev:{k:v-prev[dev][k] for k,v in d.items() if k!='qlen'} for dev,d in current.items()}
                row['qend']=sum(d['qlen'] for d in current.values())
                row['s']=difference(ss,s.ask('stats'))
                if row.get('ok'):row['c']=difference(cs,c.ask('stats'))
            row['stage']='complete'

def plan(args):
    rng=random.Random(args.seed)
    rows=[]
    for block in range(args.start,args.start+args.blocks):
        profiles=args.profiles[:]
        rng.shuffle(profiles)
        for pr in profiles:
            arms=args.arms[:]
            if PROFILES[pr][4] and 'mptcp' in arms:arms.remove('mptcp')
            rng.shuffle(arms)
            seed=rng.randrange(1,2**30)
            for order,arm in enumerate(arms):
                rows.append(dict(experiment=args.label,block=block,profile=pr,arm=arm,order=order+1,
                                 seed=seed,size=args.bytes,streams=args.streams,rate=args.rate,queue=args.queue,
                                 initial=args.initial,ceiling=args.ceiling,lanes=args.lanes,timeout=args.timeout))
    return rows

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--exe',required=True)
    p.add_argument('--label',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--profiles',nargs='+',choices=list(PROFILES),default=list(PROFILES))
    p.add_argument('--arms',nargs='+',choices='full path ignore cum std a b one tcp mptcp quic'.split(),
                   default='full path ignore cum'.split())
    p.add_argument('--seed',type=int,default=271828)
    p.add_argument('--blocks',type=int,default=1)
    p.add_argument('--start',type=int,default=1)
    p.add_argument('--skip',type=int,default=0,help='Already captured rows of this exact plan')
    p.add_argument('--bytes',type=int,default=4*MB)
    p.add_argument('--rate',type=int,default=24)
    p.add_argument('--queue',type=int,default=60)
    p.add_argument('--lanes',type=int,default=4)
    p.add_argument('--streams',type=int,default=1)
    p.add_argument('--initial',type=int,default=40)
    p.add_argument('--ceiling',type=int,default=250)
    p.add_argument('--timeout',type=int,default=30)
    p.add_argument('--plan',action='store_true')
    args=p.parse_args()
    rows=plan(args)[args.skip:]
    if args.plan:
        print(json.dumps(rows));return
    checkns()
    if args.output.exists():raise FileExistsError('Use a new output file')
    args.exe=str(Path(args.exe).resolve())
    build=hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    os.umask(0o077)
    signal.signal(signal.SIGTERM,lambda *_: sys.exit(143))
    lab=None
    fails=0
    with contextlib.ExitStack() as stack:
        for i,row in enumerate(rows):
            shared=PROFILES[row['profile']][4]
            if lab is None or lab.shared!=shared:
                stack.close()
                lab=stack.enter_context(Lab(shared))
            row.update(start_utc=timestamp(),build=build,ok=False,stage='setup')
            try:lab.trial(args,row)
            except (TimeoutError,RuntimeError,ValueError,BrokenPipeError) as exc:
                row['ok']=False
                row['reason']=type(exc).__name__+':'+str(exc)[:48]
            record(args.output,row)
            print(i+1,row['profile'],row['arm'],row.get('mbps',row.get('reason')),row.get('subflows',''),flush=True)
            fails=0 if row['ok'] else fails+1
            if fails>=3:raise RuntimeError("Three consecutive failures")
if __name__=='__main__':main()
