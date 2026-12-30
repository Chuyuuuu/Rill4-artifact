"""Build the four-lane factorial from the exact trace revision, outside the checkout."""
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
import build
from build import edit
import trace_build

def instrument(root,version):
    trace_build.instrument(root,version)
    pkg=root/'internal/rill'
    p,r,f,t,g=[pkg/n for n in ('session.go','arq.go','path_fabric.go','ni_trace.go','ni_endpoint.go')]
    extra=pkg/'ni_controls.go'
    extra.write_text((build.HERE/'controls.go.in').read_text())
    edit(t,'trServer = server','trServer = server\nctlInit(server)')
    edit(t,'[16384]traceSlot','[32768]traceSlot')
    # Keep ACKs, raw writes and CC decisions. The previous startup experiment
    # already recorded individual data symbols and blocked transmit-loop passes.
    edit(t,'i := trNext.Add(1) - 1','if v[0]==6||v[0]==7||v[0]==8{return}\ni := trNext.Add(1) - 1')
    edit(g,'res["unsent"] = t.UDPUnsent.Load()','ctlStats(res)\nres["unsent"] = t.UDPUnsent.Load()')
    edit(t,'"omit": trOmit','"omit": trOmit, "policy":ctl.label')
    # The original TX loop alone owns the last successful lane and the reason.
    edit(p,'arqRx arqReceiver','arqRx arqReceiver\nctlLast uint32\nctlSession,ctlLossy bool')
    edit(p,'s.lossyHint.Store(lossy)','s.lossyHint.Store(lossy)\nif ctl.loss{s.arqRx.ctlLoss.Store(bulkLoss>=.04 || fastLoss>=.04)}')
    h='func (s *Session) checkAckStatus(now time.Time, lossy bool) (due bool, next time.Time) {'
    edit(p,h,h+'\ns.ctlSession,s.ctlLossy=false,lossy')
    edit(p,'niSessionFire.Add(1)','s.ctlSession=true\nniSessionFire.Add(1)')
    edit(r,'type arqReceiver struct {','type arqReceiver struct {\n ctlSince time.Time\n ctlLoss atomic.Bool')
    h='r.gap.Store(r.cum != r.highest)'
    edit(r,h,h+'''
        if ctl.loss{
            if r.cum==r.highest {r.ctlSince=time.Time{}} else if !hadGap {r.ctlSince=time.Now()}
        }''')
    h='trWrite(9, trT(now), 1)\n\t\treturn now'
    edit(r,h,'trWrite(9,trT(now),1)\nreturn r.ctlDeadline(now,now)')
    edit(r,'return r.lastAck.Add(maxAckDelay)','return r.ctlDeadline(now,r.lastAck.Add(maxAckDelay))')
    # Explicit stand-alone argument. No change to piggybacked ACKs or loss hints.
    edit(p,'budget int, now time.Time, lossy bool) []byte {','budget int, now time.Time, lossy, standalone bool) []byte {')
    edit(p,'s.appendPendingAcks(plain, targetPlainLen/3, now, lossy)','s.appendPendingAcks(plain,targetPlainLen/3,now,lossy,false)')
    edit(p,'s.appendPendingAcks(buf[:0], limit, now, true)','s.appendPendingAcks(buf[:0],limit,now,true,true)')
    h='laneBuf[nLanes] = l'
    edit(p,h,'''if standalone && s.ctlSession && ctl.slack{
           at:=l.ackDeadline(now,s.ctlLossy)
           if at.IsZero() || at.After(now.Add(2*time.Millisecond)){ctl.early.Add(1);continue}
           ctl.bypass.Add(1)
        }
        '''+h)
    # Keep the baseline score intact; hysteresis may retain only an eligible
    # measured lane within 2 ms in both SRTT and the complete score (seconds).
    h='func (f *PathFabric) PickLowestLatencyLane(lanes []*laneState, now time.Time, excludeID uint32, server bool) *laneState {'
    before,ranking=f.read_text().split(h)
    assert ranking.strip().endswith('return best\n}')
    edit(f,h+ranking,h+'''
        best,_:=f.ctlRank(lanes,now,excludeID,server,0,false,false)
        return best
    }
    func (f *PathFabric) ctlRank(lanes []*laneState, now time.Time, excludeID uint32, server bool, last uint32, pin, hold bool) (*laneState,*laneState) {
        var prior *laneState
        var priorScore float64
        '''+ranking[:ranking.rindex('return best')].replace('l.id == excludeID','l.id == excludeID || (pin && l.isV6)').replace(
        'if score < bestScore {','if hold && l.id==last { prior=l;priorScore=score }\nif score < bestScore {')+'''
        if hold && prior!=nil && best!=nil && prior!=best &&
            prior.cc.SRTT>0 && best.cc.SRTT>0 &&
            (prior.cc.SRTT-best.cc.SRTT).Abs()<=2*time.Millisecond && priorScore<=bestScore+.002{
            return prior,best
        }
        return best,best
    }
    ''')
    edit(p,'lane := s.fabric.PickLowestLatencyLane(s.lanes, now, 0, s.server)','lane := s.ctlPick(now)')
    edit(p,'return lane != nil && s.sendAckOnly(lane, now)','''ok:=lane!=nil && s.sendAckOnly(lane,now)
        if ok && !s.server{
            s.ctlLast=lane.id
            trWrite(13,trT(now),int64(lane.id),trB(lane.isV6),trB(s.ctlSession),trB(s.ctlLossy))
        }
        return ok''')
    # Event 12 records post-limiter allocations for each active member of
    # the ticked group; caps and bytes are distinct from byte/s pacing targets.
    h='g.trTick(now, membersBuf[:n], appLimited)\n\tf.limitUDP(lanes)'
    edit(f,h,h+'''
        if trServer{
            for _,x:=range lanes{
                c:=x.cc
                if x.phase==laneActive && c!=nil && c.GroupID==g.ID{
                    trWrite(12,trT(now),int64(g.ID),int64(x.id),trB(x.isV6),c.InflightCap,c.Inflight,
                    int64(c.EffectivePacingRate()),int64(c.SRTT),int64(c.MinRTT),int64(c.EffectiveQueueDelay()),
                    int64(c.FastLoss*1e9),int64(c.LossRate*1e9),int64(c.State),trMono())
                }
            }
        }''')
    h='niFormSym.Add(1)'
    edit(p,h,'trWrite(15,trT(now),int64(len(dst)-mark),trB(standalone))\n'+h)
    h='if niMode == "post" && f.Type == FrameSymAck {'
    edit(p,h,'if f.Type==FrameSymAck {trWrite(14,trT(now),int64(l.id),int64(pktNum),trB(l.isV6))}\n'+h)
    sp.run(['gofmt','-w',*[str(x) for x in (p,r,f,t,g,extra)]],check=True)

if __name__=='__main__':
    build.instrument=instrument
    build.main()
    target=Path(sys.argv[sys.argv.index('--out')+1])/'build.json'
    info=json.loads(target.read_text())
    for name in ['trace.go.in','diagnostic_build.py','trace_build.py','controls.go.in','controls_build.py']:
        info[name]=hashlib.sha256((build.HERE/name).read_bytes()).hexdigest()
    target.write_text(json.dumps(info,indent=2)+'\n')
