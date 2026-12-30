"""Layer timestamp probes on the pinned diagnostic build. No protocol checkout edits."""
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
import build
import diagnostic_build
from build import edit

def instrument(root,version):
    diagnostic_build.instrument(root,version)
    pkg=root/'internal/rill'
    p,cc,arq,glue=[pkg/f for f in ('session.go','coupled_cc.go','arq.go','ni_endpoint.go')]
    extra=pkg/'ni_trace.go'
    extra.write_text((build.HERE/'trace.go.in').read_text())
    edit(glue,'niMode = c.Mode','niMode = c.Mode\n trInit(c.Server)')
    edit(glue,'case "stats":','case "trace":\n niEmit(trDump())\n case "stats":')
    edit(glue,'start := time.Now()','start := time.Now()\n trWrite(0,trT(start))')

    # 两类发送都以实际 UDP 写调用为边界。记录调用区间、短写及接收端相同的包号。
    edit(p,'plain []byte, symID uint32, ackEliciting bool) (*[MaxWireDatagram]byte',
           'plain []byte, symID uint32, ackEliciting bool, trPN *uint64) (*[MaxWireDatagram]byte')
    edit(p,'pktNum := lane.nextPktNum\n\tlane.nextPktNum++',
           'pktNum := lane.nextPktNum\n *trPN=pktNum\n lane.nextPktNum++')
    h='wire, tp, ok := s.sealAndRecordPacket(lane, now, plain, symID, ackEliciting)'
    edit(p,h,'var trPN uint64\n '+h[:-1]+',&trPN)')
    edit(p,'tracked uint64, now time.Time, grp *GroupCC) int {',
           'tracked uint64, now time.Time, grp *GroupCC, trPN uint64,trKind int64) int {')
    edit(p,'totWire, tracked, now, batchGrp)','totWire, tracked, now, batchGrp,batchBasePN,1+trB(retryID!=0))')
    edit(p,'uint64(len(tp.Data)), tracked, now, nil)','uint64(len(tp.Data)), tracked, now, nil,trPN,0)')
    h='n, err = WriteUDPBatch(lane.socket, s.server, lane.caps, pkts)'
    edit(p,h,'''trLo:=trMono()
        '''+h+'''
        trHi:=trMono()
        var sent int64
        for i:=0;i<n;i++{sent+=int64(len(pkts[i].Data))}
        trWrite(1,trT(now),trB(lane.isV6),int64(lane.id),int64(trPN),int64(len(pkts)),int64(n),
            sent,int64(tracked),trLo,trHi,trKind,trB(err!=nil))''')
    edit(p,'l.rxUnackedPkts = 0','''trWrite(2,trT(now),int64(l.id),int64(largest),
        int64(l.rxUnackedPkts),trT(l.rxAckDeadline.Add(-maxAckDelay)))
        l.rxUnackedPkts = 0''')
    # Keep the first pending lane threshold the scheduler actually saw, before consulting the session.
    edit(p,'niLaneFire.Add(1)','niLaneFire.Add(1)\n trWrite(3,trT(now),1,trB(lossy),trT(at))')
    h='if at := s.arqRx.symAckDeadline(now);'
    edit(p,h,'trNextLane:=next\n '+h)
    edit(p,'niSessionFire.Add(1)','niSessionFire.Add(1);trWrite(3,trT(now),2,trB(lossy),trT(trNextLane))')
    h='s.processPathAcks(acks.frames, now, niEv)'
    edit(p,h,'''trWrite(4,trT(now),int64(l.id),int64(pktNum),int64(len(acks.frames)),trB(l.isV6))
        '''+h)
    h='c := &batchCommits[i]\n\t\t\t\ttotWire += uint64(c.wireLen)'
    edit(p,h,h+'''
        if s.server {trWrite(6,trT(now),int64(lane.id),int64(c.pktNum),int64(c.symID),
            int64(c.wireLen),int64(c.streamLen),int64(retryID))}''')
    edit(arq,'r.dirty = true','''if !trServer{trWrite(7,trMono(),int64(id),int64(r.cum),int64(r.highest))}
        r.dirty = true''')
    h='s.waitCapacity = waitCapacity'
    edit(p,h,'''if s.server && lane==nil {trWrite(8,trT(now),trT(earliestNext),trB(held),trB(waitCapacity))}
        '''+h)
    edit(arq,'if r.closedGap {','if r.closedGap {\n trWrite(9,trT(now),1)')
    h='if r.dirty && r.cum != r.highest {'
    edit(arq,h,h+'\n if !now.Before(r.lastAck.Add(maxAckDelay)) {trWrite(9,trT(now),2)}')
    # Each decision is tagged where it is taken. Do not infer branches from rate thresholds.
    edit(pkg/'path_fabric.go','g.Tick(now, membersBuf[:n], appLimited)','g.trTick(now, membersBuf[:n], appLimited)')
    edit(cc,'type GroupCC struct {','type GroupCC struct {\n tr trCC')
    for key,tag in [('g.drain(now, measured, resolution)',1),('g.drain(now, measured, x.uncertainty)',2),
                    ('g.Rate += add',3),('g.control(g.sample, queue, minRTT.Seconds(), appLimited)',4)]:
        edit(cc,key,'g.tr.branch='+str(tag)+'\n '+key)
    h='g.control(g.sample, queue, minRTT.Seconds(), appLimited)'
    edit(cc,h+'\n\t\t} else {',h+'\n } else {g.tr.branch=5;g.tr.queue=queue')
    h='x, ok := a.point(g.Rate - g.startupAdded)'
    edit(cc,h,h+'''
        g.tr.queue=queue;g.tr.base=baseRTT;g.tr.good=x.good;g.tr.wire=x.wire;g.tr.budget=x.budget''')
    edit(cc,'if underfed || appLimited {','if underfed || appLimited {\n g.tr.branch=6')
    h='if min(queue, g.previousQueue) > maxAckDelay.Seconds() {'
    edit(cc,h,h+'\n g.tr.branch=7')
    h='limit := min(g.probeCeiling(), x.good*(1+maxProbeFraction))'
    edit(cc,h,h+'\n g.tr.rising=rising;g.tr.standing=standing;g.tr.best=best;g.tr.branch=8')
    cases=[s.strip() for s in cc.read_text().split(h)[1].split('g.Rate = max(float64(minGroupRateBytes)')[0].splitlines()
           if s.strip().startswith('case ')]
    assert len(cases)==9,cases
    for code,h in enumerate(cases,10):edit(cc,h,h+'\n g.tr.branch='+str(code))
    # In the matched diagnostic condition only, suppress one multiplication on the
    # server's transition from startup. The drain transition and its rate cap stay intact.
    h='g.Rate *= baseRTT / (baseRTT + queue)'
    edit(cc,h,'g.tr.unclipped=g.Rate\n if !(trOmit && g.tr.startup){'+h+'}')
    for code,cond in enumerate([
        'if g.sample.loss() <= p || !g.sample.usable(false) {',
        'if !ok || g.sample.loss() <= p+prior.uncertainty {',
        'g.sample.loss() <= p+g.prev.lossResolution()+g.sample.lossResolution() {',
        'if delivered > missing {',
        'if estimate >= g.Rate {'],1):
        edit(cc,cond,cond+'\n g.tr.fail='+str(code))
    h='g.tr.fail=3'
    edit(cc,h,h+'''
        if !ok {g.tr.fail=31} else if x.wire<=prior.wire*(1+x.uncertainty) {
            g.tr.fail=32
            if g.sample.loss()<=p+g.prev.lossResolution()+g.sample.lossResolution(){g.tr.fail=34}
        } else {g.tr.fail=33}''')
    h='x, ok := g.sample.point(g.Rate - g.startupAdded)'
    edit(cc,h,h+'''
        if trServer {trWrite(11,trT(now),int64(g.ID),trB(ok),int64(prior.wire),int64(x.wire),
            int64(prior.good),int64(x.good),int64(x.uncertainty*1e9),int64(g.sample.loss()*1e9),
            int64((p+g.prev.lossResolution()+g.sample.lossResolution())*1e9))}''')
    sp.run(['gofmt','-w',str(extra),str(glue),str(p),str(cc),str(arq),str(pkg/'path_fabric.go')],check=True)

if __name__=='__main__':
    build.instrument=instrument
    build.main()
    target=Path(sys.argv[sys.argv.index('--out')+1])/'build.json'
    info=json.loads(target.read_text())
    for name in ['trace.go.in','diagnostic_build.py','trace_build.py']:
        info[name]=hashlib.sha256((build.HERE/name).read_bytes()).hexdigest()
    target.write_text(json.dumps(info,indent=2)+'\n')
