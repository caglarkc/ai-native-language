"""Reviewed local runtime and compiler output binding; not a same-UID sandbox."""
import hashlib,json,os,stat
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home'
VENV=ROOT/'.agent-local/f01-t03/venv'
PYTHON=Path('/opt/homebrew/Cellar/python@3.14/3.14.4/Frameworks/Python.framework/Versions/3.14')
MANIFEST=ROOT/'docs/experiments/F03-T04-runtime-manifest.json'
SOURCES=('baseline/adapters/LstEdit.java','baseline/adapters/LstInspect.java','baseline/adapters/LstNewClass.java')


def tree(root):
    """Hash exact tree, including link targets and executable mode; never follow links."""
    root=Path(root)
    if not root.is_absolute() or root.is_symlink() or root.resolve()!=root or not root.is_dir():raise ValueError('unsafe runtime root')
    rows=[]
    for base,dirs,files in os.walk(root,followlinks=False):
        for name in sorted(dirs+files):
            p=Path(base)/name;rel=p.relative_to(root).as_posix();st=p.lstat();mode=stat.S_IMODE(st.st_mode)
            if stat.S_ISLNK(st.st_mode): rows.append([rel,'link',mode,os.readlink(p)])
            elif stat.S_ISDIR(st.st_mode): rows.append([rel,'dir',mode])
            elif stat.S_ISREG(st.st_mode):
                if st.st_nlink!=1:raise ValueError('hardlinked runtime file')
                fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW);h=hashlib.sha256()
                try:
                    with os.fdopen(fd,'rb',closefd=False) as f:
                        for block in iter(lambda:f.read(1048576),b''):h.update(block)
                finally:os.close(fd)
                rows.append([rel,'file',mode,st.st_size,h.hexdigest()])
            else:raise ValueError('unsafe runtime entry')
    raw=json.dumps(sorted(rows),separators=(',',':'),ensure_ascii=True).encode()
    return {'sha256':hashlib.sha256(raw).hexdigest(),'entries':len(rows)}


def manifest():
    data=json.loads(MANIFEST.read_text())
    if set(data)!={'schema','trees','packages','sources','classes'} or data['schema']!='1.0':raise ValueError('invalid runtime manifest')
    return data


def require_runtime():
    if (VENV/'bin/python').resolve(strict=True)!=(PYTHON/'bin/python3.14').resolve(strict=True):
        raise ValueError('runtime interpreter target changed')
    expected=manifest()['trees']
    if set(expected)!={'jdk','venv','python'}:raise ValueError('invalid runtime trees')
    for name,path in (('jdk',JDK),('venv',VENV),('python',PYTHON)):
        if tree(path)!=expected[name]:raise ValueError('runtime tree changed: '+name)
    return True


def require_classes(classes):
    data=manifest()
    if set(data['sources'])!=set(SOURCES):raise ValueError('invalid source inventory')
    for name in SOURCES:
        p=ROOT/name
        if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=data['sources'][name]:raise ValueError('LST source changed')
    if tree(classes)!=data['classes']:raise ValueError('LST classes changed')
    return True
