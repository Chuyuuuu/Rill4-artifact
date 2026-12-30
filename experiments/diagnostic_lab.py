"""Use the same lab topology and randomization for follow-up experiments."""
import argparse
import contextlib
from pathlib import Path
import copy
import hashlib
import json
import os
import signal
import sys
import lab
from trial import record,timestamp

ARMS='full path post nogap bare due duepath dueignore ignore cum tcp quic a b one stock instrumented pad timer piggy'
for delay in (60,80,120,240):
    lab.PROFILES['b'+str(delay)]=(40,delay,0,0,False,False)
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--exe',required=True)
    p.add_argument('--stock')
    p.add_argument('--base')
    p.add_argument('--tc')
    p.add_argument('--label',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--profiles',nargs='+',choices=list(lab.PROFILES),required=True)
    p.add_argument('--arms',nargs='+',choices=ARMS.split(),required=True)
    p.add_argument('--compete',action='store_true')
    p.add_argument('--plan',action='store_true')
    for key,value in [('blocks',1),('seed',78101),('rate',24),('queue',60),('timeout',45),
                      ('lanes',4),('bytes',4<<20),('initial',40),('ceiling',250),('streams',1),('skip',0)]:
        p.add_argument('--'+key,type=int,default=value)
    args=p.parse_args()
    args.start=1
    rows=lab.plan(args)[args.skip:]
    if args.plan:print(json.dumps(rows));return
    lab.checkns()
    os.umask(0o077)
    if args.output.exists():raise FileExistsError('Use a new output file')
    if args.tc:
        tc=str(Path(args.tc).resolve())
        base=lab.run
        lab.run=lambda prefix,cmd,*rest:base(prefix,tc if cmd=='tc' else cmd,*rest)
    if args.compete:
        import competition
        assert args.streams==1
        assert set(args.arms)<=set('full path tcp quic one a b'.split())
    signal.signal(signal.SIGTERM,lambda *_: sys.exit(143))
    binaries={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in
              (args.exe,args.stock,args.base) if p}
    failures=0
    net=None
    with contextlib.ExitStack() as stack:
        for i,row in enumerate(rows,1):
            shared=lab.PROFILES[row['profile']][4]
            if net is None or shared!=net.shared:
                stack.close()
                net=stack.enter_context(lab.Lab(shared))
            selected=row['arm']
            target={'stock':args.stock,'instrumented':args.base}.get(selected,args.exe)
            cfg=copy.copy(args)
            cfg.exe=str(Path(target).resolve())
            row.update(build=binaries[target],ok=False,stage='setup',start_utc=timestamp())
            if selected in ('stock','instrumented'):row['arm']='full'
            try:
                if args.compete:competition.compete(net,cfg,row)
                else:net.trial(cfg,row)
            except (TimeoutError,ValueError,RuntimeError,BrokenPipeError) as e:
                row.update(ok=False,reason=type(e).__name__+':'+str(e)[:48])
            row['arm']=selected
            record(args.output,row)
            print(i,row['profile'],row['arm'],row.get('mbps',row.get('reason')),
                  row.get('incumbent',{}).get('mbps',''),flush=True)
            failures=0 if row['ok'] else failures+1
            if failures>=3:raise RuntimeError('Three consecutive failures')
if __name__=='__main__':main()
