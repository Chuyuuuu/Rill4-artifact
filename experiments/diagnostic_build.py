"""Additional sensitivity experiments motivated by overlap in the first series.

Apply these changes only to the temporary study build. No Rill checkout is edited.
"""
import subprocess as sp
from pathlib import Path
import json
import hashlib
import sys
import build
from build import edit

BASE=build.instrument

def instrument(root,version):
    BASE(root,version)
    pkg=root/'internal/rill'
    arq,p,glue=pkg/'arq.go',pkg/'session.go',pkg/'ni_endpoint.go'
    # Reuse the original positive-ACK ablations, also under the new policies.
    for ret in ('return time.Time{}','return'):
        deadline=' || niMode=="piggy"' if ret=='return time.Time{}' else ''
        edit(arq,'if niMode=="path" { '+ret+' }',
             'if niMode=="path" || niMode=="duepath" || niMode=="bare"'+deadline+' { '+ret+' }')
    edit(arq,'if niMode=="ignore" { return false }',
             'if niMode=="ignore" || niMode=="dueignore" { return false }')
    # 仅令三个调用方看不到缺口提示。内部接收窗口、快照、去重和路径丢包信号不变。
    edit(arq,'func (r *arqReceiver) HasGap() bool { return r.gap.Load() }',
             'func (r *arqReceiver) HasGap() bool { return niMode!="nogap" && niMode!="bare" && r.gap.Load() }')
    # Reverse only the two types of positive feedback in the same received record.
    edit(p,'var acks *ackFrames','var acks *ackFrames\n var deferred []Frame')
    edit(p,'if s.dispatchFrame(l, f, now,niEv) {','''if niMode=="post" && f.Type==FrameSymAck {
            deferred=append(deferred,f)
            return nil
        }
        if s.dispatchFrame(l, f, now,niEv) {''')
    edit(p,'acks.release()\n\t}\n\tif ackEliciting {','''acks.release()
        }
        for _,f:=range deferred {s.dispatchFrame(l,f,now,niEv)}
        if ackEliciting {''')
    # The due policy withholds early lane reports. Reuse each lane's existing
    # threshold and timer, including the original loss-sensitive choice.
    edit(p,'var laneBuf [maxActiveLanes * 2]*laneState','''var laneBuf [maxActiveLanes * 2]*laneState
        dueOnly:=niMode=="due" || niMode=="dueignore" || niMode=="duepath"
        if dueOnly {lossy=s.lossyHint.Load() || s.arqRx.HasGap()}''')
    h='if l.phase != laneRetired && l.rxAckDirtyFlag.Load() && nLanes < len(laneBuf) {'
    edit(p,h,h+'''
            if dueOnly {
                at:=l.ackDeadline(now,lossy)
                if at.IsZero() || at.After(now) {continue}
            }''')
    h='dst = AppendSymAck(dst, cum, hi, bm)'
    # timer 更新与原版相同的会话计时状态而不写会话字段，pad 用同长的填充替换该字段。
    edit(p,h,'''mark:=len(dst)
        if niMode!="timer" {
            dst=AppendSymAck(dst,cum,hi,bm)
            if niMode=="pad" {clear(dst[mark:])}
        }
        niFormSym.Add(1)
        niFormSymBytes.Add(uint64(len(dst)-mark))''')
    edit(p,'if !now.Before(at) {\n\t\t\ts.stateMu.Unlock()\n\t\t\treturn true, at',
         '''if !now.Before(at) {
            niLaneFire.Add(1)
            s.stateMu.Unlock()
            return true,at''')
    edit(p,'return !next.IsZero() && !now.Before(next), next',
         '''if !next.IsZero() && !now.Before(next) {niSessionFire.Add(1)}
          return !next.IsZero() && !now.Before(next), next''')
    h='dst = AppendPathAck(dst, l.id, largest, cum, delayUS, rxMonoUS, bm, rangeBuf[:count])'
    edit(p,h,'mark:=len(dst)\n '+h+'\n niFormPath.Add(1);niFormPathBytes.Add(uint64(len(dst)-mark))')
    edit(glue,'var niMode string','var niMode string\nvar niFormSym,niFormPath,niFormSymBytes,niFormPathBytes,niLaneFire,niSessionFire atomic.Uint64')
    edit(glue,'res["reports"] = niReport.Load()', '''res["reports"] = niReport.Load()
        res["lane_due"]=niLaneFire.Load()
        res["session_due"]=niSessionFire.Load()
        res["formed_syms"]=niFormSym.Load()
        res["formed_paths"]=niFormPath.Load()
        res["formed_sym_bytes"]=niFormSymBytes.Load()
        res["formed_path_bytes"]=niFormPathBytes.Load()''')
    sp.run(['gofmt','-w',str(glue),str(arq),str(p)],check=True)

if __name__=='__main__':
    build.instrument=instrument
    build.main()
    manifest=Path(sys.argv[sys.argv.index('--out')+1])/'build.json'
    info=json.loads(manifest.read_text())
    info['diagnostic_build.py']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    manifest.write_text(json.dumps(info,indent=2)+'\n')
