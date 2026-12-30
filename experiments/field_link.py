"""Client-side test adapter. Only the selected remote fixture and four Rill lanes.

Pre-connect a fresh pool of datagram sockets to the agreed server. Switch the
adapter into an empty namespace, then pass the sockets as file descriptors.
The adapter can forward only between those sockets and the private lab; it
never configures forwarding, host routes or the host's interfaces.
"""
import array
import ctypes
import os
import socket
import selectors
import subprocess as sp
import sys
import threading
import ipaddress
import lab
import controls_lab

N=8
PORT=61910

def pool(ips):
    out=[]
    for i,ip in enumerate(ips):
        addr=ipaddress.ip_address(ip)
        assert addr.version==(4,6)[i] and addr.is_global
        for _ in range(N):
            u=socket.socket((socket.AF_INET,socket.AF_INET6)[i],socket.SOCK_DGRAM)
            u.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4<<20)
            u.connect((ip,PORT))
            u.setblocking(False)
            out.append(u)
    return out

def drop():
    if os.geteuid()==0:
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)
    assert os.geteuid()!=0

def isolate(ips):
    assert len(ips)==2 and os.geteuid()==0
    inside,outside=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    pid=os.fork()
    if pid==0:
        try:
            inside.close()
            os.close(0)
            os.close(1)
            drop()
            while outside.recv(4)==b'next':
                sockets=pool(ips)
                fds=array.array("i",[x.fileno() for x in sockets])
                assert outside.sendmsg([b'ok'],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,fds)])==2
                for s in sockets:s.close()
            os._exit(0)
        except BaseException:os._exit(1)
    outside.close()
    if ctypes.CDLL(None,use_errno=True).unshare(0x40000000)!=0:raise OSError('unshare failed')
    lab.checkns()
    inside.settimeout(5)
    return pid,inside

class Adapter:
    def __init__(self,ctrl):
        assert os.stat('/proc/1/ns/net').st_ino!=os.stat('/proc/self/ns/net').st_ino
        ctrl.send(b'next')
        fds=array.array('i')
        buf,anc,flags,_=ctrl.recvmsg(16,socket.CMSG_SPACE(2*N*fds.itemsize))
        assert buf==b'ok' and not flags and len(anc)==1
        kind,typ,data=anc[0]
        assert kind==socket.SOL_SOCKET and typ==socket.SCM_RIGHTS
        fds.frombytes(data)
        assert len(fds)==2*N
        self.pool=[socket.socket(fileno=fd) for fd in fds]
        for u in self.pool:u.setblocking(False)
        self.stopped=threading.Event()
        self.errors=[]
        self.sel=selectors.DefaultSelector()
        self.local=[]
        self.counts=[dict(in_pkts=0,out_pkts=0,in_bytes=0,out_bytes=0,ports=0) for _ in (0,1)]
        for i,ip in enumerate(('10.91.1.1','fd91:2::1')):
            u=socket.socket((socket.AF_INET,socket.AF_INET6)[i],socket.SOCK_DGRAM)
            u.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4<<20)
            u.bind((ip,19404))
            u.setblocking(False)
            self.sel.register(u,selectors.EVENT_READ,(i,None))
            self.local.append(u)
        self.worker=threading.Thread(target=self.forward,daemon=True)
        self.worker.start()

    def forward(self):
        clients={}
        try:
            while not self.stopped.is_set():
                for key,_ in self.sel.select(.02):
                    i,target=key.data
                    u=key.fileobj
                    c=self.counts[i]
                    # Service both families regularly. No application data is logged.
                    for _ in range(32):
                        try:
                            if target is None:
                                try:payload,src=u.recvfrom(65536)
                                except BlockingIOError:break
                                assert src[0]==('10.91.1.2','fd91:2::2')[i]
                                k=i,src
                                if k not in clients:
                                    assert c['ports']<N
                                    clients[k]=self.pool[N*i+c['ports']]
                                    c['ports']+=1
                                    self.sel.register(clients[k],selectors.EVENT_READ,(i,src))
                                n=clients[k].send(payload)
                                c['out_pkts']+=1
                                c['out_bytes']+=n
                            else:
                                try:payload=u.recv(65536)
                                except BlockingIOError:break
                                n=self.local[i].sendto(payload,target)
                                c['in_pkts']+=1
                                c['in_bytes']+=n
                            assert n==len(payload)
                        except BlockingIOError:raise RuntimeError('test adapter send failed')
        except BaseException as exc:self.errors.append(type(exc).__name__)

    def close(self):
        self.stopped.set()
        self.worker.join(2)
        assert not self.worker.is_alive()
        self.sel.close()
        for sock in self.pool+self.local:sock.close()

def legacy_tc(prefix,iface,delay,p,burst,rate,seed,queue):
    assert not burst and rate==24 and p in (0,20)
    n=2*(delay+queue)
    options=['limit',str(n),'delay',f'{delay}ms']
    if p:options+=['loss','random',str(p)+'%']
    options+=['rate','24mbit']
    lab.run(prefix,'tc','qdisc','replace','dev',iface,'root','netem',*options)
    o=lab.stats(prefix,iface,True)['options']
    assert o['limit']==n and o['rate']['rate']==rate*125000
    assert abs(o['delay']['delay']-delay/1000)<1e-6
    assert abs(o.get('loss-random',{}).get('loss',0)-p/100)<1e-6
    return n

def network():
    # Linux 5.10 predates the netem seed option. TCP multipath is never used.
    original=lab.run
    def run(prefix,*args):
        if args[:2]==('ip','mptcp'):return ''
        return original(prefix,*args)
    lab.run=run
    lab.tc=legacy_tc
    lab.Lab.shape=controls_lab.shape
    return lab.Lab(False)
