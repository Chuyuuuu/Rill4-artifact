"""Check delay and loss with low-rate sequenced traffic on the same bridges."""
import argparse
import contextlib
import hashlib
import json
import os
import random
import subprocess as sp
import sys
import time
from pathlib import Path
import lab
from trial import record,timestamp

PROBE=r'''
import json,select,socket,struct,sys,time
v,side,start,n,spacing=map(int,sys.argv[1:])
host=lambda i:'10.91.1.'+str(i) if v==4 else 'fd91:2::'+str(i)
s=socket.socket(socket.AF_INET if v==4 else socket.AF_INET6,socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,1<<20)
s.bind((host(side),19622))
s.setblocking(False)
dest=(host(3-side),19622)
times={}
i=0
late=0
until=start+n*spacing+500_000_000
while True:
    now=time.monotonic_ns()
    if now>=until:break
    if i<n and now>=start+i*spacing:
        late=max(late,now-start-i*spacing)
        s.sendto(struct.pack('!IQ',i,now)+b'x'*180,dest)
        i+=1
    try:
        while True:
            data,_=s.recvfrom(2048)
            at=time.monotonic_ns()
            assert len(data)==192
            k,t=struct.unpack('!IQ',data[:12])
            assert k not in times and k<n
            times[k]=(at-t)/1000
    except BlockingIOError:pass
    nxt=start+i*spacing if i<n else until
    select.select([s],[],[],max(0,(nxt-time.monotonic_ns())/1e9))
assert i==n and times
obs=sorted(times.values())
loss_runs=[]
miss=0
for i in range(n+1):
    if i<n and i not in times:miss+=1
    elif miss:
        loss_runs.append(miss)
        miss=0
quant=lambda q:round(obs[int(q*(len(obs)-1))],2)
print(json.dumps(dict(tx=n,rx=len(obs),runs=loss_runs,minimum_us=quant(0),median_us=quant(.5),p95_us=quant(.95),tx_max_lag_us=round(late/1e3,1))))
'''

def measure(net,row):
    net.shape(row['profile'],row['seed'],24,True,60)
    initial=net.read()
    start=time.monotonic_ns()+400_000_000
    jobs=[]
    try:
        for v in (4,6):
            for side,prefix in ((1,[]),(2,net.C)):
                cmd=prefix+lab.unpriv()+[sys.executable,'-Bu','-c',PROBE,str(v),str(side),str(start),'4096','500000']
                proc=sp.Popen(cmd,stdout=sp.PIPE,stderr=sp.PIPE)
                jobs.append((('rev' if side==1 else 'fwd')+str(v),proc))
        for direction,p in jobs:
            out,err=p.communicate(timeout=10)
            if p.returncode:raise RuntimeError('probe failed for '+direction)
            row[direction]=json.loads(out)
    finally:
        for _,p in jobs:
            if p.poll() is None:p.terminate();p.wait()
    final=net.read()
    row['net']={key:{k:v-initial[key][k]for k,v in z.items() if k!='qlen'}for key,z in final.items()}
    row['ok']=True

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--exe',help='Unused compatibility argument for a shared launcher')
    p.add_argument('--label',default='calibration')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--blocks',type=int,default=4)
    p.add_argument('--seed',type=int,default=391909)
    p.add_argument('--profiles',nargs='+',choices=list(lab.PROFILES),default=list(lab.PROFILES))
    p.add_argument('--tc')
    args=p.parse_args()
    lab.checkns()
    os.umask(0o077)
    if args.output.exists():raise FileExistsError('Use a new output file')
    if args.tc:
        tc=str(Path(args.tc).resolve())
        base=lab.run
        lab.run=lambda prefix,cmd,*rest:base(prefix,tc if cmd=='tc' else cmd,*rest)
    rng=random.Random(args.seed)
    build=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    net=None
    with contextlib.ExitStack() as stack:
        for block in range(1,1+args.blocks):
            names=args.profiles[:]
            rng.shuffle(names)
            for order,profile in enumerate(names,1):
                shared=lab.PROFILES[profile][4]
                if net is None or shared!=net.shared:
                    stack.close()
                    net=stack.enter_context(lab.Lab(shared))
                row=dict(experiment=args.label,block=block,order=order,profile=profile,build=build,
                         seed=rng.randrange(1,2**30),start_utc=timestamp(),ok=False)
                measure(net,row)
                record(args.output,row)
                print(block,profile,*(row[k]['rx']for k in ('fwd4','fwd6','rev4','rev6')),flush=True)
if __name__=='__main__':main()
