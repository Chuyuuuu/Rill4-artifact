"""Measure the service left to a backlogged CUBIC flow on path A."""
import contextlib
import json
import select
import subprocess as sp
import sys
import time
import lab
from trial import endpoints, operation, difference

# Dedicated TCP byte counters reside in the receiving namespace. The control
# pipe never competes for the shaped link. Both sockets require CUBIC.
COMMON=r"""
import sys,socket,select,time,hashlib,json,os
addr=('10.91.1.1',19601)
sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP)
sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_CONGESTION,b'cubic')
def check(c):
    assert c.getsockopt(socket.IPPROTO_TCP,socket.TCP_CONGESTION,32).split(b'\0')[0]==b'cubic'
"""
SENDER=COMMON+r"""
payload=hashlib.shake_256(b'incumbent').digest(65536)
sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
sock.bind(addr)
sock.listen(1)
print('ready')
c,_=sock.accept()
check(c)
while True:c.sendall(payload)
"""
RECEIVER=COMMON+r"""
sock.connect(addr)
check(sock)
print('ready')
n=0
buf=bytearray(65536)
while True:
    r,_,_=select.select([0,sock],[],[],90)
    if not r:break
    if sock in r:
        got=sock.recv_into(buf)
        if not got:break
        n+=got
    if 0 in r:
        if not os.read(0,1):break
        print(json.dumps([time.monotonic_ns(),n]))
"""

def read(p):
    if not select.select([p.stdout],[],[],10)[0]:raise TimeoutError('incumbent')
    line=p.stdout.readline().strip()
    if not line:raise RuntimeError('incumbent exited')
    return line

@contextlib.contextmanager
def spawn(prefix,prog):
    cmd=prefix+lab.unpriv()+[sys.executable,'-Bu','-c',prog]
    p=sp.Popen(cmd,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,bufsize=0)
    try:
        assert read(p)==b'ready'
        yield p
    finally:
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=2)
            except sp.TimeoutExpired:p.kill();p.wait()
        p.stdout.close();p.stdin.close()

def snap(p):
    p.stdin.write(b's')
    return json.loads(read(p))

def change(a,b):
    ns=b[0]-a[0]
    n=b[1]-a[1]
    assert ns>0 and n>=0
    return {'elapsed_ns':ns,'bytes':n,'mbps':round(8000*n/ns,6)}

def compete(net,args,row):
    assert row['profile'] in ('common','even','skew')
    name=row['arm']
    mode=name if name in ('quic','tcp','path') else 'full'
    lanes=1 if name in ('one','quic','tcp') else args.lanes
    first=lab.B if name=='b' else lab.A
    alt=lab.B if name in ('full','path') else ''
    row['limits']=net.shape(row['profile'],row['seed'],args.rate,False,args.queue)
    with endpoints(net.commands(args.exe),mode,lanes,[(first,alt)]*2,args.initial,args.ceiling) as (s,c,init,ms):
        time.sleep(.35)
        row.update(setup_ms=ms,active4=init.get('v4'),active6=init.get('v6'),fast=init.get('fast'))
        if mode in ('full','path'):
            if init['fast']!=lanes:raise ValueError('lane setup')
        net.shape(row['profile'],row['seed'],args.rate,True,args.queue)
        row['stage']='incumbent'
        with spawn([],SENDER),spawn(net.C,RECEIVER) as bg:
            start=snap(bg)
            time.sleep(2)
            ss,cs=s.ask('stats'),c.ask('stats')
            row['stage']='transfer'
            begin=snap(bg)
            row['prior']=change(start,begin)
            assert row['prior']['bytes']>0
            try:
                row.update(operation(c,row['size'],timeout=args.timeout))
            finally:
                end=snap(bg)
                row['incumbent']=change(begin,end)
        time.sleep(.32)
        row['s']=difference(ss,s.ask('stats'))
        if row.get('ok'):row['c']=difference(cs,c.ask('stats'))
        row['stage']='complete'
