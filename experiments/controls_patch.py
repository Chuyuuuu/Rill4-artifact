"""Export the study build as a reviewable diff. Apply and verify only in a disposable tree."""
import argparse
import difflib
import hashlib
from pathlib import Path
import subprocess as sp
import tempfile
import build
import controls_build

def source_files(folder):
    return {p.relative_to(folder).as_posix():p.read_bytes()for p in folder.rglob('*.go')}

def export(repo,out):
    source=sp.check_output(['git','-C',str(repo),'archive',build.PINS['r4'],'go.mod','go.sum','internal/rill'])
    with tempfile.TemporaryDirectory()as tmp:
        def extract(name):
            root=Path(tmp)/name
            root.mkdir()
            sp.run(['tar','xf','-','-C',str(root)],input=source,check=True)
            return root
        edited=extract('recipe')
        before=source_files(edited)
        controls_build.instrument(edited,'r4')
        test=edited/'internal/rill/controls_test.go'
        assert not test.exists()
        test.write_bytes((build.HERE/'controls_test.go.in').read_bytes())
        after=source_files(edited)
        assert set(before)<=set(after)
        chunks=[]
        for path,b in sorted(after.items()):
            if b==before.get(path):continue
            old=before.get(path,b'')
            assert b.endswith(b'\n') and (not old or old.endswith(b'\n'))
            chunks.append(f'diff --git a/{path} b/{path}\n')
            if path not in before:chunks.append('new file mode 100644\n')
            chunks.extend(difflib.unified_diff(old.decode().splitlines(True),b.decode().splitlines(True),
                          fromfile='a/'+path if path in before else '/dev/null',tofile='b/'+path))
        patch=''.join(chunks).encode()
        # 只在新的临时源码副本回放，逐文件验证与实际插桩脚本一致。
        replay=extract('replay')
        sp.run(['git','apply','--check','-'],cwd=replay,input=patch,check=True)
        sp.run(['git','apply','-'],cwd=replay,input=patch,check=True)
        assert source_files(replay)==after
    with out.open('xb')as fp:fp.write(patch)
    print('Patch verified against the study recipe.',hashlib.sha256(patch).hexdigest())

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    export(args.repo,args.out)
