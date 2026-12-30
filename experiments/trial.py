"""Small JSON control protocol. No per-object control traffic crosses the measured link."""
import contextlib
import datetime as dt
import json
import os
import select
import subprocess as sp
import time

def timestamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='milliseconds')

class Endpoint:
    def __init__(self,cmd):
        self.p=sp.Popen(cmd, stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,bufsize=0)
    def recv(self,wait=15):
        if not select.select([self.p.stdout],[],[],wait)[0]:
            raise TimeoutError('control deadline')
        raw=self.p.stdout.readline()
        if not raw:raise RuntimeError('control closed')
        row=json.loads(raw)
        if 'error' in row:raise RuntimeError(row['error'])
        return row
    def send(self,op,**kw):
        self.p.stdin.write(json.dumps(dict(op=op,**kw)).encode()+b'\n')
    def ask(self,op,wait=15,**kw):
        self.send(op,**kw)
        return self.recv(wait)
    def close(self):
        if self.p.poll() is None:
            try:
                self.send('stop')
                self.p.wait(timeout=1.5)
            except (OSError,sp.TimeoutExpired):
                self.p.terminate()
                try:self.p.wait(timeout=1)
                except sp.TimeoutExpired:self.p.kill();self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()
    def __enter__(self):return self
    def __exit__(self,*a):self.close()

@contextlib.contextmanager
def endpoints(commands, mode, lanes, addresses, initial=40, ceiling=250):
    """Order is always server, client. Both endpoints receive a fresh peer identity."""
    with Endpoint(commands[0]) as server, Endpoint(commands[1]) as client:
        peer_s,peer_c=server.recv()['hello'],client.recv()['hello']
        opt=dict(mode=mode,lanes=lanes,initial=initial,max=ceiling)
        server.ask('start',peer=peer_c,server=True,addr=addresses[0][0],alt=addresses[0][1],**opt)
        at=time.monotonic()
        cli=client.ask('start',wait=32,peer=peer_s,server=False,addr=addresses[1][0],alt=addresses[1][1],**opt)
        setup_ms=round((time.monotonic()-at)*1e3,3)
        yield server,client,cli,setup_ms

def difference(before,after):
    d={k:v-before[k] for k,v in after.items() if k in before and k not in (
        'fast','v4','v6','peak_oo','gomaxprocs')}
    d.update({k:v for k,v in after.items() if k in ('fast','v4','v6','peak_oo','gomaxprocs')})
    return d

def operation(client,n,up=False,count=1,timeout=30):
    result=client.ask('run',wait=timeout,n=n,up=up,count=count)
    if not result.get('ok') or result['bytes']!=n*count:
        raise ValueError('unverified transfer')
    result['mbps']=round(8*n*count/result['elapsed_us'],6)
    return result

def record(path,row):
    with open(path,'a',encoding='utf-8') as fp:
        fp.write(json.dumps(row,separators=(',',':'),sort_keys=True)+'\n')
        fp.flush()
        os.fsync(fp.fileno())
