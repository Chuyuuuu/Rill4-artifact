"""Prepare local source packages. No publication, signing, or network operation."""
import argparse
import hashlib
import io
from pathlib import Path
import re
import zipfile

ROOT=Path(__file__).resolve().parent
TEX=ROOT/'manuscript'
PART=re.compile(r'\\(?:input|tableinput)\{([\w/-]+)\}')
PICTURE=re.compile(r'\\fig\{[^}]+\}\{([\w-]+)\}')
TITLE=r'\newcommand{\PaperTitle}'
END=r'\end{document}'
HIDDEN={'.DS_Store','__pycache__','.git','.venv'}

def inclusion(main,files):
    body=main.decode('utf-8')
    for stem in PART.findall(body):
        path=stem+'.tex'
        if path in files:continue
        data=(TEX/path).read_bytes()
        files[path]=data
        inclusion(data,files)
    for stem in PICTURE.findall(body):
        name='figures/'+stem+'.pdf'
        b=(TEX/name).read_bytes()
        if not b.startswith(b'%PDF-'):raise ValueError(name)
        files[name]=b

def manuscript():
    # 稿件只有一个编译入口，源码包仅包含该入口实际引用的文件。
    files={'main.tex':(TEX/'main.tex').read_bytes()}
    assert files['main.tex'].count(END.encode())==1
    inclusion(files['main.tex'],files)
    assert {k for k,v in files.items() if k.endswith('.tex') and b'\\documentclass'in v}=={'main.tex'}
    assert all(b'??'not in z for k,z in files.items()if k.endswith('.tex'))
    return files

def artifact():
    files={}
    def include(path):
        key=path.relative_to(ROOT)
        if path.is_symlink()or '..'in key.parts:raise ValueError(str(key))
        if path.is_file():files[str(key)]=path.read_bytes()
    for name in ('README.md','DATA.md','requirements.txt','assemble.py','quick_check.py','Highlights.txt','Cover-letter.txt'):
        include(ROOT/name)
    for subtree,suffixes in [
        ('analysis',{'.py'}),
        ('experiments',{'.py','.in','.md','.json'}),
        ('data',{'.csv','.json','.gz','.sha256'}),
        ('derived',{'.csv','.html'})
    ]:
        for path in (ROOT/subtree).rglob('*'):
            if any(x in HIDDEN or x.startswith('.') for x in path.relative_to(ROOT).parts):continue
            if not path.is_file():continue
            if path.suffix not in suffixes and path!=ROOT/'experiments/controls.patch':
                raise ValueError(str(path.relative_to(ROOT)))
            include(path)
    for k,v in manuscript().items():files['manuscript/'+k]=v
    # 复算包保留全量数值输出，方便与原始记录逐项核对。
    for path in (TEX/'auto').glob('*.tex'):include(path)
    assert {'data/checksums.sha256','requirements.txt','analysis/reproduce.py',
            'experiments/design.json','DATA.md','README.md','Highlights.txt'}<=set(files)
    return files

def flatten(source):
    def insert(m):
        return flatten((TEX/(m[1]+'.tex')).read_text()) if m[0].startswith(r'\input')else ''
    return PART.sub(insert,source)

def printable(s):
    # 此处只展开作者稿使用的符号。新命令必须先核对可读文本，不能默默丢掉。
    for a,b in [(r'\%', '%'),(r'\,',' '),(r'\mbps{}',' Mbit/s'),(r'\ms{}',' ms'),
                (r'\mib{}',' MiB'),(r'\kib{}',' KiB'),('~',' '),('--','–'),('$','')]:
        s=s.replace(a,b)
    assert not re.search(r'[\\{}]',s),s
    return ' '.join(s.split())

def editorial():
    files={'Highlights.txt':(ROOT/'Highlights.txt').read_bytes()}
    if (ROOT/'Cover-letter.txt').is_file():
        files['Cover-letter.txt']=(ROOT/'Cover-letter.txt').read_bytes()
    master=(TEX/'main.tex').read_text()
    title,=re.findall(re.escape(TITLE)+r'\{([^{}]+)\}',master)
    keywords,=re.findall(r'pdfkeywords=\{([^{}]+)\}',master)
    abstract=printable((TEX/'abstract.tex').read_text())
    assert 1<=len(keywords.split(','))<=7 and len(abstract.split())<=250
    # 按原稿顺序读取署名，避免投稿信息与首页的单位、邮箱错配。
    byline=(TEX/'byline.tex').read_text()
    authors=re.findall(r'\\AuthorEntry\{([^{}]+)\}\{([^{}]+)\}\{([^{}]+)\}',byline)
    assert len(authors)==byline.count(r'\AuthorEntry') and authors
    entries='\n'.join(f'{name} | {school} | {email}' for name,school,email in authors)
    files['Article-metadata.txt']=(
        'Title\n'+title+'\n\nAuthors\n'+entries+'\n\nAbstract\n'+abstract+'\n\nKeywords\n'+keywords+
        '\n\nArticle type\nResearch article\n\nSuggested arXiv category\n'
        'cs.NI (Networking and Internet Architecture)\n').encode('utf-8')
    caps=[]
    flat=flatten((TEX/'main.tex').read_text())
    figures=re.findall(r'\\begin\{figure\*?\}(.*?)\\end\{figure\*?\}',flat,re.S)
    assert figures and len(figures)==len(PICTURE.findall(flat))
    for i,block in enumerate(figures,1):
        name,=PICTURE.findall(block)
        text,=re.findall(r'\\caption\{(.*?)\}\s*\\label\{fig:',block,re.S)
        data=(TEX/'figures'/(name+'.pdf')).read_bytes()
        assert data.startswith(b'%PDF-')
        filename=f'Figure_{i}_{name}.pdf'
        assert filename not in files
        files[filename]=data
        caps.append(f'Figure {i}. '+printable(text))
    assert len(caps)==9
    files['Figure-captions.txt']=('\n\n'.join(caps)+'\n').encode('utf-8')
    return files

def archive(files):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9)as z:
        for name,b in sorted(files.items()):
            assert not Path(name).is_absolute() and '..'not in Path(name).parts
            info=zipfile.ZipInfo(name)
            info.external_attr=0o100644<<16
            z.writestr(info,b,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(stream)as z:
        assert z.testzip()is None
        assert {item:z.read(item)for item in z.namelist()}==files
    return stream.getvalue()

def produce(folder):
    if not __debug__:raise ValueError('Enable Python assertions.')
    if folder.exists():raise FileExistsError('Choose a fresh output directory.')
    lines=(ROOT/'Highlights.txt').read_text().strip().splitlines()
    assert 3<=len(lines)<=5 and all(v.startswith('- ') and len(v)<=85 for v in lines)
    packs={'Article-source.zip':manuscript(),
           'Journal-materials.zip':editorial(),
           'Measurement-artifact.zip':artifact()}
    results={k:archive(v)for k,v in packs.items()}
    folder.mkdir(parents=True,exist_ok=False)
    for name,blob in results.items():
        dest=folder/name
        with dest.open('xb')as f:f.write(blob)
        print(name,len(packs[name]),'members,',len(blob),'bytes,',hashlib.sha256(blob).hexdigest())

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path,help='A new directory for the source and editorial packages.')
    produce(p.parse_args().output)
