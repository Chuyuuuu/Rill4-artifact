"""Check original ARQ tests and injected counters, using isolated source trees."""
import argparse
from pathlib import Path
import subprocess as sp
import tempfile
import build
import diagnostic_build

def verify(repo,variant):
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        arc=sp.check_output(['git','-C',str(repo),'archive',build.PINS['r4'],'go.mod','go.sum','internal/rill'])
        sp.run(['tar','xf','-','-C',temp],input=arc,check=True)
        pat='^Test(ARQ|AckSchedule)'
        if variant!='base':
            for f in (root/'internal/rill').glob('*_test.go'):f.unlink()
            {'study':build,'diagnostic':diagnostic_build}[variant].instrument(root,'r4')
            (root/'internal/rill/ni_measurement_test.go').write_bytes((build.HERE/'measurement_test.go.in').read_bytes())
            (root/'internal/rill/ni_attribution_test.go').write_bytes((build.HERE/'attribution_test.go.in').read_bytes())
            if variant=='diagnostic':
                (root/'internal/rill/ni_timing_test.go').write_bytes((build.HERE/'timing_test.go.in').read_bytes())
            pat='^TestStudy'
        p=sp.run(['go','test','-count=1','-mod=readonly','-run',pat,'./internal/rill'],cwd=temp,capture_output=True,text=True)
        if p.returncode:
            module=(root/'go.mod').read_text().splitlines()[0].split()[1]
            raise RuntimeError((p.stdout+p.stderr).replace(module,'study'))
        print(variant,'passed')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,default=build.HERE.parent.parent)
    repo=p.parse_args().repo
    for name in ('base','study','diagnostic'):verify(repo,name)
