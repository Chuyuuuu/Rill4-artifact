"""Optional outer scheduler monitor for a single run.

Run with an unbuffered experiment command. Each completed stdout record marks
the end of one observation interval. Intervals also contain setup, settlement
and possible namespace changes. The first starts before the launcher runs.
"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import select
import subprocess as sp
import sys
import time

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='microseconds')

def main():
    log=Path(sys.argv[1])
    args=sys.argv[2:]
    assert args and not log.exists()
    with log.open('x',encoding='ascii')as fp, sp.Popen(args,stdout=sp.PIPE,bufsize=0)as child:
        i=0
        stamps=[]
        start=now()
        buffer=b''
        period=10_000_000
        while True:
            # 仅观察此进程从 poll 返回的额外等待。调度、时钟和宿主机停顿都可能导致超时。
            t=time.monotonic_ns()
            ready=select.select([child.stdout],[],[],period/1e9)[0]
            stamps.append(max(0,time.monotonic_ns()-t-period))
            if not ready:continue
            data=os.read(child.stdout.fileno(),65536)
            if not data:break
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
            buffer+=data
            while b'\n'in buffer:
                line,buffer=buffer.split(b'\n',1)
                m=re.match(rb'^(\d+)\s+([a-z0-9]+)\s+([a-z0-9]+)\s+',line)
                if not m:continue
                i+=1
                assert i==int(m[1]) and stamps
                end=now()
                record=dict(ordinal=i,profile=m[2].decode(),arm=m[3].decode(),
                    start_utc=start,end_utc=end,poll_period_us=period//1000,polls=len(stamps),
                    max_excess_us=max(stamps)//1000,ge10ms=sum(x>=10_000_000 for x in stamps),
                    ge50ms=sum(x>=50_000_000 for x in stamps))
                fp.write(json.dumps(record,sort_keys=True,separators=(',',':'))+'\n')
                fp.flush()
                os.fsync(fp.fileno())
                start=end
                stamps.clear()
        assert not buffer
        return child.wait()

if __name__=='__main__':
    sys.exit(main())
