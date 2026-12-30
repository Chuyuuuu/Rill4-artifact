"""Two-node coordinator for the fixed-object experiment, via authenticated stdio.

Provide two remote commands already scoped to the private directory on each
host (no shell parsing). Install the client lab in a disposable network namespace
as root. The data endpoint runs as nobody. Use a non-root server. Address and
SSH configuration are external to the released data. A source-restricted test
port, already reserved on both address families, is required.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import select
import subprocess as sp
import time
import controls_lab as design
import trial

def transmit(p,x):
    p.stdin.write((json.dumps(x,separators=(',',':'))+'\n').encode())
    p.stdin.flush()

def receive(p,timeout=35):
    if not select.select([p.stdout],[],[],timeout)[0]:raise TimeoutError('controller')
    raw=p.stdout.readline()
    if not raw:raise RuntimeError('closed controller')
    return json.loads(raw)

@contextlib.contextmanager
def channel(cmd,label,role,server,build):
    with sp.Popen(cmd,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,bufsize=0) as p:
        try:
            for _ in range(12):
                if not select.select([p.stdout],[],[],45)[0]:raise TimeoutError('startup marker')
                line=p.stdout.readline()
                if not line:raise RuntimeError('node startup')
                if line.endswith(b'FIELD_NODE\n'):break
            else:raise RuntimeError('startup marker')
            transmit(p,dict(role=role,label=label,server=server if role=='c' else []))
            response=receive(p,60)
            if not response.get('ready'):raise RuntimeError('node setup failed',response.get('where'))
            assert response['build']==build
            yield p
        finally:
            if p.poll() is None:
                try:
                    transmit(p,dict(op='exit'))
                    assert receive(p,45).get('finished') and p.wait(timeout=8)==0
                finally:
                    if p.poll() is None:p.terminate()

def request(p,op,**kwargs):
    transmit(p,dict(op=op,**kwargs))
    return receive(p,75 if op=='measure' else 45)

def transfer(s,c,row,tag):
    for p in (s,c):transmit(p,dict(op='open',id=tag,row=row))
    row.update(id=tag,start_utc=trial.timestamp(),stage='open',ok=False)
    status=[]
    try:
        a,b=receive(s),receive(c)
        if 'failed' in a or 'failed' in b:
            status.extend([(side,x) for side,x in [('s',a),('c',b)] if 'failed' in x])
            return
        row['stage']='setup'
        x=request(s,'start',peer=b['hello'])
        if 'failed'in x:status.append(('s',x));return
        x=request(c,'start',peer=a['hello'])
        if 'failed'in x:status.append(('c',x));return
        row.update(x)
        if row['active4']!=2 or row['active6']!=2 or row['fast']!=4:
            status.append(('c',dict(failed='lanes')))
            return
        x=request(s,'before')
        if 'failed'in x:status.append(('s',x));return
        row['stage']='transfer'
        result=request(c,'measure')
        if 'failed' in result:status.append(('c',result));return
        row.update(result['result'])
        assert row['bytes']==row['size'] and row['ok']
        row['stage']='complete'
    finally:
        # Complete the receiver trace and close its adapter while the source
        # still listens. Otherwise a trailing datagram can hit a closed port.
        for p,k in [(c,'c'),(s,'s')]:
            transmit(p,dict(op='collect'))
            result=receive(p,52)
            if 'failed' in result:
                status.append((k,result))
                assert request(p,'cancel')['closed']
                continue
            data=result['record']
            if 'stats'in data:row[k]=data.pop('stats')
            if 'trace'in data:row[k+'_trace_sha256']=data.pop('trace')
            if k=='c':
                row.update(data)
                if data['adapter_errors']:status.append(('c',dict(failed='adapter')))
        if status:
            row.update(ok=False,issues=status)
        row['end_utc']=trial.timestamp()

def run(commands,server,builds,rows,label,path,budget=1800):
    start=time.monotonic()
    assert rows and not path.exists()
    with channel(commands[0],label,'s',server,builds[0])as s,channel(commands[1],label,'c',server,builds[1])as c:
        for i,plan in enumerate(rows,1):
            if time.monotonic()-start>=budget:break
            row=dict(plan,part=label,server_build=builds[0],client_build=builds[1])
            try:
                transfer(s,c,row,label+'x'+str(i))
            except BaseException as exc:
                row.update(ok=False,controller_error=type(exc).__name__,end_utc=trial.timestamp())
                trial.record(path,row)
                raise
            trial.record(path,row)
            print(i,row['block'],row['profile'],row['arm'],row['condition'],row.get('mbps','failed'),row.get('issues',''),flush=True)
            # Preserve the first failure and stop for inspection before continuing.
            if not row['ok']:break

if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--label',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--offset',type=int,default=0)
    p.add_argument('--count',type=int,default=35)
    args=p.parse_args()
    cfg=json.loads(args.config.read_text())
    a=json.loads(Path(__file__).with_name('controls_design.json').read_text())['series']['routewan']
    rows=design.plan('routewan',a['blocks'],a['seed'])[args.offset:args.offset+args.count]
    run(cfg['commands'],cfg['server'],cfg['builds'],rows,args.label,args.output)
