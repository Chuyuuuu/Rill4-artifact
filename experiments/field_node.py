"""Restricted two-site measurement endpoint. Control channel is standard I/O.

An existing, private, authenticated control connection carries only small
control messages while an object is being measured. Keep raw traces local
until the end of a series. The server binds only the designated test port
and uses only the study's fixed in-memory object. Restrict the port to the
designated client before starting this program.
"""
import contextlib
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess as sp
import sys
import time
import traceback
import controls_lab
import lab
import trace_lab
import trial
import field_link

HERE=Path(__file__).resolve().parent
BINARY=HERE/'controls'
DIGEST=hashlib.sha256(BINARY.read_bytes()).hexdigest()

def emit(**fields):
    print(json.dumps(fields,separators=(',',':')),flush=True)

def sample():
    return (time.monotonic_ns(),time.process_time_ns(),*os.getloadavg()[:1])

def client_image():
    # Private 0700 working directory. Drop privileges before exec, using a
    # read-only executable copy of exactly the verified bytes in a memfd.
    fd=os.memfd_create('study',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
    import fcntl
    with os.fdopen(os.dup(fd),'wb') as fh:fh.write(BINARY.read_bytes())
    os.fchown(fd,65534,65534)
    os.fchmod(fd,0o500)
    fcntl.fcntl(fd,fcntl.F_ADD_SEALS,fcntl.F_SEAL_WRITE|fcntl.F_SEAL_SEAL|fcntl.F_SEAL_GROW|fcntl.F_SEAL_SHRINK)
    return fd

def client_endpoint(net,fd,policy):
    cmd=net.C+['setpriv','--reuid','65534','--regid','65534','--clear-groups','--no-new-privs',
        'env','LAB_POLICY='+policy,'/proc/self/fd/'+str(fd),'study']
    e=trial.Endpoint.__new__(trial.Endpoint)
    e.p=sp.Popen(cmd,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,bufsize=0,pass_fds=(fd,))
    return e

def shift(data,origin):
    for v in data['events']:
        for j in {1:(1,9,10),2:(1,5),3:(1,4),5:(1,31),12:(1,14)}.get(v[0],(1,)):
            if not v[j]:
                assert (v[0],j)==(3,4)
                v[j]=None
            else:v[j]-=origin

def finish(peer,server,observer):
    q=[]
    if observer:
        try:
            data,_=observer.communicate(input=b'\n',timeout=12)
            assert not observer.returncode
            q=json.loads(data)
        finally:
            if observer.poll() is None:observer.kill();observer.wait()
    ep=trace_lab.read_trace(peer)
    assert ep['server']==server
    if server:
        # Local sender clock, anchored to the first large data submission.
        at=[v[9] for v in ep['events'] if v[0]==1 and v[7]>=1000 and v[6]>0]
        origin=min(at) if at else min((v[1] for v in ep['events']),default=0)
    else:
        at=[v[1] for v in ep['events'] if v[0]==0]
        origin=at[0] if at else min((v[1] for v in ep['events']),default=0)
    shift(ep,origin)
    for v in q:
        v[0]-=origin
        v[1]-=origin
    return ep,q

def save(file,trial_id,ep,q):
    line=(json.dumps(dict(id=trial_id,endpoint=ep,q=q),separators=(',',':'))+'\n').encode()
    with file.open('ab') as out:
        with gzip.GzipFile(filename='',mode='wb',fileobj=out,mtime=0,compresslevel=2) as stream:stream.write(line)
        out.flush();os.fsync(out.fileno())
    return hashlib.sha256(line).hexdigest()

class Node:
    def __init__(self,server,path,net=None,ctrl=None,fd=None):
        self.server,self.path,self.net,self.ctrl,self.fd=server,path,net,ctrl,fd
        self.adapter=self.ep=self.watch=None
        self.before=self.before_net=None
        self.pending=False
        self.data={}
    def open(self,x):
        assert self.ep is None and self.adapter is None
        self.tag=x['id']
        assert re.fullmatch('[a-z0-9]{1,30}',self.tag)
        self.row=row=x['row']
        assert row['profile'] in controls_lab.PROFILES and row['arm'] in controls_lab.ARMS
        assert row['policy'] in ('auto','pin',*controls_lab.GATES)
        assert row['limit_b'] in (160,180,280) and row['size']==4<<20
        self.before=self.before_net=None
        self.pending=False
        self.data={}
        if self.server:
            assert os.geteuid()!=0
            self.ep=trial.Endpoint([str(BINARY),'study'])
        else:
            self.net.limit_b=row['limit_b']
            self.data['limits']=self.net.shape(row['profile'],row['seed'],24,False)
            self.adapter=field_link.Adapter(self.ctrl)
            self.ep=client_endpoint(self.net,self.fd,row['policy'])
        emit(hello=self.ep.recv()['hello'])

    def start(self,x):
        a,b=('0.0.0.0:61910','[::]:61910') if self.server else (lab.A,lab.B)
        t0=time.monotonic()
        init=self.ep.ask('start',wait=26,peer=x['peer'],mode=self.row['arm'],server=self.server,addr=a,alt=b,lanes=4,initial=40,max=250)
        self.setup=time.monotonic()
        if self.server:emit(started=True)
        else:emit(started=True,setup_ms=round((self.setup-t0)*1000,3),active4=init.get('v4'),active6=init.get('v6'),fast=init.get('fast'))

    def measure(self):
        assert not self.server
        now=time.monotonic()
        if now<self.setup+.35:time.sleep(self.setup+.35-now)
        self.data['setup_to_shape_ms']=round((time.monotonic()-self.setup)*1000,3)
        assert self.net.shape(self.row['profile'],self.row['seed'],24,True)==self.data['limits']
        self.before_net=self.net.read()
        self.before=self.ep.ask('stats')
        self.watch=sp.Popen(self.net.R+[sys.executable,'-Bu',str(HERE/'queue_trace.py')],stdin=sp.PIPE,stdout=sp.PIPE)
        assert select.select([self.watch.stdout],[],[],6)[0] and self.watch.stdout.readline()==b'ready\n'
        self.adapter_before=sample()
        self.pending=True
        v=trial.operation(self.ep,4<<20,timeout=45)
        self.pending=False
        self.data['adapter_time_ns']=[int(b-a) for a,b in zip(self.adapter_before[:2],sample()[:2])]
        time.sleep(.32)
        emit(result=v)

    def collect(self):
        assert self.ep is not None
        try:
            if self.before_net:
                end=self.net.read()
                self.data['net']={dev:{k:v-self.before_net[dev][k] for k,v in d.items() if k!='qlen'} for dev,d in end.items()}
                self.data['qend']=sum(d['qlen'] for d in end.values())
            if not self.pending:
                if self.before:self.data['stats']=trial.difference(self.before,self.ep.ask('stats'))
                e,q=finish(self.ep,self.server,self.watch)
                self.watch=None
                self.data['trace']=save(self.path,self.tag,e,q)
        finally:self.close()
        emit(record=self.data)

    def close(self):
        if self.watch:
            if self.watch.poll() is None:self.watch.kill();self.watch.wait()
            self.watch=None
        if self.ep:
            self.ep.close()
            self.ep=None
        if self.adapter:
            self.adapter.close()
            self.data['adapter']=self.adapter.counts
            self.data['adapter_errors']=self.adapter.errors
            self.adapter=None

    def serve(self):
        emit(ready=True,build=DIGEST)
        try:
            while True:
                if not select.select([sys.stdin],[],[],130)[0]:raise TimeoutError()
                line=sys.stdin.readline()
                if not line:break
                x=json.loads(line)
                op=x['op']
                try:
                    if op=='open':self.open(x)
                    elif op=='start':self.start(x)
                    elif op=='before':
                        assert self.server
                        self.before=self.ep.ask('stats')
                        emit(ready=True)
                    elif op=='measure':self.measure()
                    elif op=='collect':self.collect()
                    elif op=='cancel':self.close();emit(closed=True)
                    elif op=='exit':break
                    else:raise ValueError('unknown operation')
                except Exception as e:
                    emit(failed=type(e).__name__,where=[a.lineno for a in traceback.extract_tb(e.__traceback__)])
        finally:self.close()

def main():
    os.umask(0o077)
    def stop(*_):raise SystemExit(143)
    for sig in (signal.SIGTERM,signal.SIGHUP):signal.signal(sig,stop)
    print('FIELD_NODE',flush=True)
    req=json.loads(sys.stdin.readline())
    assert re.fullmatch('[a-z0-9]{1,24}',req['label'])
    p=HERE/(req['label']+'.events.gz')
    assert not p.exists() and not p.is_symlink()
    if req['role']=='s':
        Node(True,p).serve()
    else:
        assert req['role']=='c'
        pid,ctrl=field_link.isolate(req['server'])
        try:
            fd=client_image()
            try:
                with field_link.network() as net:Node(False,p,net,ctrl,fd).serve()
            finally:os.close(fd)
        finally:
            ctrl.close()
            assert os.waitpid(pid,0)[1]==0
    emit(finished=True)

if __name__=='__main__':
    try:main()
    except Exception as e:
        emit(failed=type(e).__name__,where=[a.lineno for a in traceback.extract_tb(e.__traceback__)])
        sys.exit(2)
