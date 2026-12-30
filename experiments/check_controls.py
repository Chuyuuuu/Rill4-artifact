"""Run focused Go tests on the instrumented scheduler in an isolated source copy."""
import argparse
from pathlib import Path
import os
import subprocess as sp
import tempfile
import build
import controls_build

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,required=True)
    args=p.parse_args()
    with tempfile.TemporaryDirectory()as temp:
        root=Path(temp)
        data=sp.check_output(['git','-C',str(args.repo),'archive',build.PINS['r4'],'go.mod','go.sum','internal/rill'])
        sp.run(['tar','xf','-','-C',str(root)],input=data,check=True)
        controls_build.instrument(root,'r4')
        pkg=root/'internal/rill'
        test=pkg/'controls_test.go'
        test.write_bytes((build.HERE/'controls_test.go.in').read_bytes())
        # Vendor tests use the pre-instrumentation signatures. Select the
        # production files and the three new functional tests explicitly.
        files=sorted(x.name for x in pkg.glob('*.go')if not x.name.endswith('_test.go'))
        names=sp.check_output(['go','list','-mod=readonly','-f','{{range .GoFiles}}{{.}} {{end}}','.'],
                             cwd=pkg,env=dict(os.environ,GOWORK='off',CGO_ENABLED='0'),text=True).split()
        assert set(names)<=set(files)
        sp.run(['go','test','-mod=readonly','-count=1','-v',*names,test.name],cwd=pkg,
               env=dict(os.environ,GOWORK='off',CGO_ENABLED='0'),check=True)
if __name__=='__main__':main()
