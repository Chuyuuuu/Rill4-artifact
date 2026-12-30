"""Transfer-size and receiver/exit study. Only instrument a disposable pinned copy."""
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
import build
import trace_build
from build import edit

def instrument(root,version):
    trace_build.instrument(root,version)
    pkg=root/'internal/rill'
    glue,tr,se=[pkg/f for f in ('ni_endpoint.go','ni_trace.go','session.go')]
    # 仅放宽固定对象长度。4 MiB 的既有传输仍使用原始单次 CopyN。
    edit(glue,'const niSize = 16 << 20','const niSize = 32 << 20')
    edit(glue,'trWrite(0, trT(start))','''trWrite(0, trT(start))
        var milestones []int64''')
    edit(glue,'r.n, err = io.CopyN(h, st, int64(c.N-1))','''if c.N>4<<20 && c.Count==1 {
            // 控制通道在计时结束后一次取回各 MiB 边界，不逐次写管道。
            for off:=1;off<c.N; {
                end:=min(c.N, ((off>>20)+1)<<20)
                copied,e:=io.CopyN(h,st,int64(end-off))
                r.n+=copied
                if e!=nil {return}
                milestones=append(milestones,time.Since(start).Microseconds())
                off=end
            }
        } else {
            r.n,err=io.CopyN(h,st,int64(c.N-1))
        }''')
    edit(glue,'"first_us": ttfb}', '"first_us":ttfb,"marks_us":milestones}')
    # 记录每一份到达的可靠符号，包括被上层判重的副本。收发两端以通道号和包号联接。
    tag='if niMode == "post" && f.Type == FrameSymAck {'
    edit(se,tag,'''if !s.server && f.Type==FrameSymTail && len(f.Body)>0 {
            trWrite(12,trT(now),trB(l.isV6),int64(l.id),int64(pktNum),int64(f.SymID))
        }
        '''+tag)
    edit(tr,'var trBuffer [16384]traceSlot','var trBuffer [32768]traceSlot\nvar trWindowOnly bool')
    edit(tr,'trServer = server','trServer = server\n trWindowOnly=os.Getenv("LAB_WINDOW_ONLY")=="1"')
    edit(tr,'func trWrite(v ...int64) {','''func trWrite(v ...int64) {
        if trWindowOnly && v[0]!=0 && v[0]!=5 && v[0]!=10 {return}''')
    # 长流只保留每个反馈周期的边界、状态转移及首末状态之间的稀疏快照。
    edit(tr,'type trCC struct {','var trPrevious [4]int64\n type trCC struct {')
    anchor='trWrite(5, trT(now), int64(g.ID),'
    edit(tr,anchor,'''if trWindowOnly {
        if g.State==state && g.epoch.round==round && trT(now)-trPrevious[g.ID]<20_000_000 {return}
        trPrevious[g.ID]=trT(now)
    }
    '''+anchor)
    sp.run(['gofmt','-w',str(glue),str(tr),str(se)],check=True)

def manifest(out):
    p=out/'build.json'
    m=json.loads(p.read_text())
    for name in ['diagnostic_build.py','trace_build.py','trace.go.in','extension_build.py']:
        m[name]=hashlib.sha256((build.HERE/name).read_bytes()).hexdigest()
    p.write_text(json.dumps(m,indent=2)+'\n')

if __name__=='__main__':
    build.instrument=instrument
    build.main()
    manifest(Path(sys.argv[sys.argv.index('--out')+1]))
