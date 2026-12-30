"""Read stock netem counters in the two-link lab bridge. No packet capture."""
import json
import os
import select
import socket
import struct
import sys
import time

DEVICES=('fwd0','fwd1','rev0','rev1')
PERIOD_NS=2_000_000
CLOCK=time.monotonic_ns
def observe(sock,indices,seq):
    # One RTM_GETQDISC dump per sample. TCA_STATS is the legacy struct tc_stats.
    msg=struct.pack('=IHHII',36,38,0x301,seq,0)+bytes(20)
    first=CLOCK()
    sock.send(msg)
    entries={}
    done=False
    while not done:
        buf=sock.recv(262144)
        last=CLOCK()
        off=0
        while off<len(buf):
            n,kind,flags,number,_=struct.unpack_from('=IHHII',buf,off)
            assert number==seq and n>=16 and off+n<=len(buf) and not flags&16
            if kind==3:
                done=True
                break
            assert kind==36,kind
            dev=struct.unpack_from('=i',buf,off+20)[0]
            if dev in indices:
                j=off+36
                stats=None
                label=None
                while j+4<=off+n:
                    length,attr=struct.unpack_from('=HH',buf,j)
                    assert length>=4 and j+length<=off+n
                    if attr==1:label=buf[j+4:j+length].rstrip(b'\x00')
                    if attr==3:
                        b,p,d,_,_,_,q,back=struct.unpack_from('=Q7I',buf,j+4)
                        stats=(b,p,d,q,back)
                    j+=(length+3)&~3
                if label==b'netem':
                    assert stats and dev not in entries
                    entries[dev]=stats
            off+=(n+3)&~3
    return [first,last]+[z for i in indices for z in entries[i]]

def main():
    if os.stat('/proc/1/ns/net').st_ino==os.stat('/proc/self/ns/net').st_ino:
        raise RuntimeError('Expected the isolated bridge namespace')
    assert set(x for _,x in socket.if_nameindex())=={'lo','br0','br1',*DEVICES}
    indices=[socket.if_nametoindex(x) for x in DEVICES]
    with socket.socket(socket.AF_NETLINK,socket.SOCK_RAW,socket.NETLINK_ROUTE) as s:
        s.settimeout(1)
        s.bind((0,0))
        samples=[observe(s,indices,1)]
        print('ready',flush=True)
        deadline=samples[0][0]+PERIOD_NS
        while not select.select([sys.stdin],[],[],max(0,deadline-CLOCK())/1e9)[0]:
            samples.append(observe(s,indices,len(samples)+1))
            deadline+=PERIOD_NS*max(1,1+(CLOCK()-deadline)//PERIOD_NS)
            if len(samples)>32000:raise TimeoutError('observation interval')
        samples.append(observe(s,indices,len(samples)+1))
        print(json.dumps(samples,separators=(',',':')))
if __name__=='__main__':main()
