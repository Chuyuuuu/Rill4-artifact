"""Rebuild isolated measurement binaries from immutable Rill sources. Python 3.9+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
PINS = {"r4":"6bcbd87d38aa496b11bf6673c4e7c889870e4af5"}

def edit(path, old, new):
    src=path.read_text()
    if src.count(old)!=1:
        raise ValueError(f"Unexpected anchor {old!r} in {path.name}")
    path.write_text(src.replace(old,new))

def instrument(root, version):
    pkg=root/"internal/rill"
    main=root/"cmd/study"
    main.mkdir(parents=True)
    module=(root/"go.mod").read_text().splitlines()[0].split()[1]
    (main/"main.go").write_text('package main\nimport "'+module+'/internal/rill"\nfunc main(){rill.StudyEndpoint()}\n')
    glue=pkg/"ni_endpoint.go"
    glue.write_text((HERE/"endpoint.go.in").read_text())
    if version=="r4":
        arq=pkg/"arq.go"
        p=pkg/"session.go"
        # 逐个明文报文分配编号，区分同一报文内的处理顺序和跨报文的确认差。
        edit(arq,'type arqSender struct {','type arqSender struct {\n niSeen [arqWindow]niReceipt')
        edit(p,'hadGap := s.arqRx.HasGap()', 'niEv:=niEvent{niFrameID.Add(1),now}\n hadGap := s.arqRx.HasGap()')
        for item in ('dispatchFrame(l, f, now','processPathAcks(acks.frames, now',
                     'arqTx.ApplySymAck(f.CumSym, f.SymBitmap','arqTx.Feedback(ackedSyms, lostSyms'):
            edit(p,item+')',item+',niEv)')
        for item in ('dispatchFrame(l *laneState, f Frame, now time.Time',
                     'processPathAcks(frames []Frame, now time.Time'):
            edit(p,item+')',item+',niEv niEvent)')
        edit(arq,'Feedback(acked []uint32, lost []LostSymEvent)',
             'Feedback(acked []uint32, lost []LostSymEvent, event ...niEvent)')
        edit(arq,'for _, id := range acked {','for _, id := range acked {\n if len(event)>0{s.niMatchLocked(id,event[0])}')
        edit(arq,'\t\t\ts.ackLocked(id)','\t\t\ts.niRetireLocked(id,niEv)')
        edit(arq,'s.ackLocked(cum + 1 + uint32(bits.TrailingZeros64(bitmap)))',
             's.niRetireLocked(cum + 1 + uint32(bits.TrailingZeros64(bitmap)),niEv)')
        # 抑制会话 ACK 时保留接收端去重、路径反馈与缺口检测。
        for fn,ret in [('symAckDeadline','return time.Time{}'),('SnapshotSymAck','return')]:
            h=next(x for x in arq.read_text().splitlines() if x.startswith('func (r *arqReceiver) '+fn+'('))
            edit(arq,h,h+'\n if niMode=="path" { '+ret+' }')
        h='func (s *arqSender) ApplySymAck(cum uint32, bitmap uint64) (wake bool) {'
        edit(arq,h,h.replace('bitmap uint64)','bitmap uint64, niEv niEvent)')+'''
            niReport.Add(1)
            if niMode=="ignore" { return false }
            if niMode=="cum" { bitmap=0 }
        ''')
        # 仅计入从 live 转到已确认的符号。重复反馈和已注销的槽位不计数。
        h="if cum-s.oldest < s.next-s.oldest {"
        edit(arq,h,'''before,beforeLost:=s.live,s.pending.Load()
        '''+h)
        edit(arq,'for bitmap != 0 {','afterCum:=s.live\n for bitmap != 0 {')
        edit(arq,'s.advanceLocked()'+'\n\treturn full && s.CanAccept()', '''niRetired.Add(uint64(before-s.live))
          niBits.Add(uint64(afterCum-s.live))
          niCancel.Add(uint64(beforeLost-s.pending.Load()))
          s.advanceLocked()
          return full && s.CanAccept()''')
        edit(arq,'s.live++','s.live++\n niSource.Add(1)')
        h='sl.sentAt, sl.pathID, sl.retried = now, pathID, true'
        edit(arq,h,'niRetry.Add(1)\n if sl.pathID!=pathID {niCross.Add(1)}\n '+h)
        h='if len(f.Body) > 0 && s.arqRx.OnSource(f.SymID) {'
        edit(p,h,'''accepted:=len(f.Body)>0 && s.arqRx.OnSource(f.SymID)
        if !accepted && len(f.Body)>0 { niRxDup.Add(1) }
        if accepted {''')
        # 仅阻止客户端请求接管，保留 rill 拥塞控制器和普通 DATAGRAM。
        edit(pkg/'std_quic.go','if !cubicMode && cliMeta != nil {',
             'if niMode!="std" && !cubicMode && cliMeta != nil {')
    sp.run(['gofmt','-w',str(glue)],check=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,default=HERE.parent.parent)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--arch',nargs='+',default=['arm64','amd64'])
    args=p.parse_args()
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    manifest={'go':sp.check_output(['go','version'],text=True).strip(),'sources':PINS,'binaries':{}}
    for version,commit in PINS.items():
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            arc=sp.check_output(['git','-C',str(args.repo),'archive',commit,
                                 'go.mod','go.sum','internal/rill'])
            sp.run(['tar','xf','-','-C',temp],input=arc,check=True)
            instrument(root,version)
            for arch in args.arch:
                name=version+'-'+arch
                env=dict(os.environ,CGO_ENABLED="0",GOOS="linux",GOARCH=arch,GOWORK='off')
                sp.run(['go','build','-buildvcs=false','-trimpath','-mod=readonly','-ldflags=-s -w',
                        '-o',str(out/name),'./cmd/study'],cwd=root,env=env,check=True)
                manifest['binaries'][name]=hashlib.sha256((out/name).read_bytes()).hexdigest()
                print(name,'ready',flush=True)
    for file in ('build.py','endpoint.go.in'):
        manifest[file]=hashlib.sha256((HERE/file).read_bytes()).hexdigest()
    (out/'build.json').write_text(json.dumps(manifest,indent=2)+'\n')
if __name__=='__main__':
    main()
