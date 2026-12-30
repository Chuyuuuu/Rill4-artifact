"""Warm HTTP/3 references with matching single-path controls inside the lab."""
import argparse
import contextlib
import hashlib
import os
from pathlib import Path
import random
import re
import select
import signal
import subprocess as sp
import tempfile
import time

import lab
from trial import timestamp,record

@contextlib.contextmanager
def process(cmd,cwd,control):
    p=sp.Popen(cmd,stdin=sp.PIPE if control else sp.DEVNULL,stdout=sp.DEVNULL,
               stderr=sp.PIPE if control else sp.DEVNULL,bufsize=0,cwd=cwd)
    try:yield p
    finally:
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=2)
            except sp.TimeoutExpired:p.kill();p.wait()
        if control:p.stderr.close();p.stdin.close()

def wait_for(p,label,timeout):
    end=time.monotonic()+timeout
    log=b''
    while time.monotonic()<end:
        if not select.select([p.stderr],[],[],max(0,end-time.monotonic()))[0]:break
        line=os.read(p.stderr.fileno(),4096)
        if not line:raise ValueError('pico closed before '+label)
        log=(log+line)[-8192:]
        m=re.search(('NI_'+label+r' (\d+) (\d+)\n').encode(),log)
        if m:return tuple(int(x) for x in m.groups())
    raise TimeoutError(label)

def chown(path):
    if 'SUDO_UID' in os.environ:
        os.chown(path,int(os.environ['SUDO_UID']),int(os.environ['SUDO_GID']))

def material(root,size):
    # 仅在临时命名空间内使用。每次创建全新的测试证书，不保存密钥或票据。
    chown(root)
    origin=root/'origin'
    origin.mkdir()
    chown(origin)
    payload=hashlib.shake_256(b'ni-h3-reference').digest(size)
    obj=origin/'sample.bin'
    obj.write_bytes(payload)
    chown(obj)
    sp.run(lab.unpriv()+['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1',
                    '-nodes','-days','2','-keyout','k.pem','-out','c.pem','-subj','/CN=study.invalid',
                    '-addext','subjectAltName=DNS:study.invalid'],cwd=root,check=True,capture_output=True)
    return hashlib.sha256(payload).hexdigest()

def h3trial(net,args,row,root,digest):
    multi=row['arm'].startswith('mp')
    cc='cubic' if row['arm'].endswith('c') else 'bbr'
    args_base=[args.pico,'-G',cc,'-a','h3']+(['-M'] if multi else [])
    shape=lambda loaded:net.shape(row['profile'],row['seed'],args.rate,loaded,args.queue)
    row['limits']=shape(False)
    server=lab.unpriv()+args_base+['-p','19404','-c','c.pem','-k','k.pem','-w','origin']
    with tempfile.TemporaryDirectory(dir=root) as out:
        chown(out)
        client=net.C+lab.unpriv()+args_base+['-n','study.invalid','-t',str(root/'c.pem'),'-o',out]
        if multi:client+=['-A','fd91:2::2/0/fd91:2::1']
        client+=['10.91.1.1','19404','/sample.bin']
        with process(server,root,False) as srv:
            for _ in range(50):
                time.sleep(.01)
                if srv.poll() is not None:raise ValueError('pico listener')
                if lab.run([],'ss','-Hnlu','sport = :19404'):break
            else:raise ValueError('no listener')
            with process(client,out,True) as cli:
                paths,mp=wait_for(cli,'ARMED',10)
                row.update(mp=mp,validated=paths,cc=cc)
                if paths!=1+int(multi) or mp!=int(multi):raise ValueError('pico path setup')
                time.sleep(.35)
                shape(True)
                prev=net.read()
                row.update(stage='transfer')
                cli.stdin.write(b'G')
                cli.stdin.flush()
                elapsed,end_paths=wait_for(cli,'FINISH',args.timeout)
                time.sleep(.32)
                nexts=net.read()
                row['net']={dev:{k:v-prev[dev][k] for k,v in d.items() if k!='qlen'} for dev,d in nexts.items()}
                row['qend']=sum(d['qlen'] for d in nexts.values())
                row.update(elapsed_us=elapsed,end_paths=end_paths)
                f=Path(out)/'sample.bin'
                if not f.is_file():raise ValueError('no H3 file')
                if f.stat().st_size!=args.bytes or hashlib.sha256(f.read_bytes()).hexdigest()!=digest:
                    raise ValueError('H3 integrity')
                row.update(ok=True,stage='complete',bytes=args.bytes,mbps=round(args.bytes*8/elapsed,6))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--exe',required=True)
    p.add_argument('--pico',required=True)
    p.add_argument('--tc')
    p.add_argument('--label',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--profiles',nargs='+',choices=list(lab.PROFILES),default=['even','skew','both1','both5','common'])
    p.add_argument('--arms',nargs='+',choices='sp mp spc mpc full a b quic std one path'.split(),
                   default='sp mp spc mpc full a'.split())
    p.add_argument('--seed',type=int,default=62010)
    p.add_argument('--blocks',type=int,default=1)
    p.add_argument('--skip',type=int,default=0,help='Already captured rows of this exact plan')
    p.add_argument('--bytes',type=int,default=4<<20)
    p.add_argument('--rate',type=int,default=24)
    p.add_argument('--queue',type=int,default=60)
    p.add_argument('--timeout',type=int,default=45)
    p.add_argument('--plan',action='store_true')
    args=p.parse_args()
    args.lanes,args.streams,args.initial,args.ceiling,args.start=4,1,40,250,1
    rows=lab.plan(args)[args.skip:]
    if args.plan:
        import json
        print(json.dumps(rows));return
    lab.checkns()
    os.umask(0o077)
    if args.output.exists():raise FileExistsError('Use a new output path')
    if args.tc:
        tc=str(Path(args.tc).resolve())
        base=lab.run
        lab.run=lambda prefix,cmd,*rest:base(prefix,tc if cmd=='tc' else cmd,*rest)
    args.exe=str(Path(args.exe).resolve())
    args.pico=str(Path(args.pico).resolve())
    builds={x:hashlib.sha256(Path(x).read_bytes()).hexdigest() for x in (args.exe,args.pico)}
    signal.signal(signal.SIGTERM,lambda *_:exit(143))
    net=None
    failures=0
    with tempfile.TemporaryDirectory(dir='/dev/shm') as temp,contextlib.ExitStack() as stack:
        root=Path(temp)
        digest=material(root,args.bytes)
        for i,row in enumerate(rows,1):
            common=lab.PROFILES[row['profile']][4]
            if net is None or net.shared!=common:
                stack.close()
                net=stack.enter_context(lab.Lab(common))
            pico=row['arm'] in ('sp','mp','spc','mpc')
            row.update(build=builds[args.pico if pico else args.exe],ok=False,stage='setup',start_utc=timestamp())
            try:
                if pico:h3trial(net,args,row,root,digest)
                else:net.trial(args,row)
            except (TimeoutError,ValueError,RuntimeError,BrokenPipeError) as e:
                row.update(ok=False,reason=type(e).__name__+':'+str(e)[:48])
            record(args.output,row)
            print(i,row['profile'],row['arm'],row.get('mbps',row.get('reason')),row.get('validated',''),flush=True)
            failures=0 if row['ok'] else failures+1
            if failures>=3:raise RuntimeError('Three consecutive failures')
if __name__=='__main__':main()
