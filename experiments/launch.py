"""Replay one controlled schedule in a fresh, empty Linux network namespace."""
import argparse
import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys

HERE=Path(__file__).resolve().parent
PLANS=json.loads((HERE/'design.json').read_text())
CAL={'calibration':391909,'calremote':391917}

def command(args):
    key=args.series
    py=[sys.executable,'-Bu']
    script,kind='lab','study'
    def executable(variant):
        return str((args.binaries/variant/('r4-'+args.arch)).resolve())
    extra=[]
    if key in CAL:
        script='calibration'
    elif key=='pico':
        script='pico_lab'
        extra+=['--pico',str((args.binaries/'pico/build/picoquicdemo').resolve())]
    elif key in ('timing','timingrep'):
        script,kind='diagnostic_lab','diagnostic'
    if args.tc and script!='lab':extra+=['--tc',str(args.tc.resolve())]
    argv=py+[str(HERE/(script+'.py')),'--label',key,'--output',str(args.output.resolve())]
    if key in CAL:
        argv+=['--seed',str(CAL[key])]
    else:
        argv+=['--exe',executable(kind),*PLANS[key]]
    argv+=extra
    if args.plan:
        if key in CAL:raise ValueError('Calibration has a fixed four-round design. Use --show.')
        return argv+['--plan']
    if args.output.exists():raise FileExistsError(args.output)
    prefix=[]
    if args.clock:
        if args.clock.exists() or args.clock.resolve()==args.output.resolve():raise FileExistsError(args.clock)
        prefix=py+[str(HERE/'watch.py'),str(args.clock.resolve())]
    return prefix+['unshare','--net',*argv]

def main():
    cpu={'aarch64':'arm64','arm64':'arm64','x86_64':'amd64'}.get(platform.machine(),'arm64')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('series',choices=list(PLANS)+list(CAL))
    p.add_argument('--binaries',type=Path,default=Path('bin'))
    p.add_argument('--arch',choices=['arm64','amd64'],default=cpu)
    p.add_argument('--output',type=Path)
    p.add_argument('--tc',type=Path,help='Override tc on the remote-host replication')
    p.add_argument('--clock',type=Path,help='Collect one scheduler record per completed progress line.')
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--plan',action='store_true',help='Print the randomized JSON plan without running it.')
    g.add_argument('--show',action='store_true',help='Print the shell command without running it.')
    g.add_argument('--run',action='store_true',help='Run on a dedicated Linux test host with namespace privileges.')
    args=p.parse_args()
    if not args.output:args.output=Path(args.series+'.jsonl')
    if args.run and (platform.system()!='Linux' or not __debug__):p.error('Use Linux and enable assertions.')
    cmd=command(args)
    if args.show:print(shlex.join(cmd))
    else:
        os.umask(0o077)
        subprocess.run(cmd,check=True)

if __name__=='__main__':main()
