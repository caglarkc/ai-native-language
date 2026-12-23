"""Bounded, source-pinned Colab CPU environment bootstrap. No work on import.

The manager must authorize the allocation and verify this file's SHA out of
band before executing it with the provider's CPython. This helper never loads a
model and never chooses another package source, lock, command or project root.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

LOCK_SHA="3eabbf6ad3f76c1c3073244cef56bc949c8f4d8a16177059a7422a70b1fe0f18"
PROFILE_SHA="6f04a412ce908de23a647a143bb771bfe454c692fb14248101ba5f4672ca0eed"
DISK_CAP=48*1024**3
MIN_FREE=56*1024**3
MODEL_RESERVE=24505083892
TRANSIENT_RESERVE=16*1024**2
RECOVERY_RESERVE=4*1024**3
MIN_HISTORIC=5722
MAX_WALL=72000
CLOSE_RESERVE=90
MAX_ATTEMPTS=4
# Fixed stdlib builder: activation scripts are unused and can inherit unsafe
# provider template modes. The interpreter is always invoked by absolute path.
VENV_PROGRAM="import sys,venv\nclass Builder(venv.EnvBuilder):\n def setup_scripts(self, context): pass\nBuilder(symlinks=False, with_pip=False).create(sys.argv[1])"

def _venv_command(envdir):
    return [sys.executable,'-I','-B','-c',VENV_PROGRAM,str(envdir)]

class TransientChange(Exception): pass

def _owned_root(root):
    root=Path(root)
    if (not root.is_absolute() or root.parent!=Path('/content') or root.is_symlink() or
        root.resolve()!=root or not root.is_dir()): raise ValueError('owned root')
    st=root.stat(follow_symlinks=False)
    if st.st_uid!=os.getuid() or st.st_mode & 0o022 or st.st_mode&0o500!=0o500: raise ValueError('root ownership')
    return root

def _regular_hash(path):
    p=Path(path)
    st=p.lstat()
    if p.is_symlink() or p.resolve()!=p or not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid() or st.st_mode&0o022 or not st.st_mode&0o400:
        raise ValueError('unsafe pinned file')
    h=hashlib.sha256()
    with p.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def _within(path,root):
    return path!=root and root in path.parents

def scan(root, mutable_roots=(), is_running=lambda:False, attempts=MAX_ATTEMPTS, fresh_env=None, check=lambda:None):
    """Count a whole tree or fail. Only active owned mutable descendants may vanish."""
    root=Path(root);mutable=tuple(Path(p) for p in mutable_roots)
    if type(attempts) is not int or not 1<=attempts<=MAX_ATTEMPTS: raise ValueError('scan attempts')
    root_stat=os.lstat(root);dev=root_stat.st_dev;root_key=(dev,root_stat.st_ino)
    anchors={}
    for _ in range(attempts):
        check()
        # Ownership is sampled once per full pass. A child may exit cleanly
        # between a rename and lstat; the next pass then runs strictly.
        attempt_active=is_running()
        current=os.lstat(root)
        if (current.st_dev,current.st_ino)!=root_key: raise ValueError('root replaced')
        for base in mutable:
            try: bst=os.lstat(base)
            except FileNotFoundError:
                if base==fresh_env and base not in anchors and attempt_active: continue
                raise ValueError('mutable root missing') from None
            if (not stat.S_ISDIR(bst.st_mode) or bst.st_dev!=dev or bst.st_uid!=os.getuid() or bst.st_mode&0o022 or bst.st_mode&0o500!=0o500):
                raise ValueError('mutable root identity')
            key=(bst.st_dev,bst.st_ino)
            if base in anchors and anchors[base]!=key: raise ValueError('mutable root replaced')
            anchors[base]=key
        seen=set(); size=0
        def vanished(path):
            if any(_within(path,p) for p in mutable) and attempt_active: raise TransientChange()
            raise ValueError('required path disappeared')
        def visit(path):
            nonlocal size
            check()
            try: st=os.lstat(path)
            except FileNotFoundError: return vanished(path)
            if st.st_dev!=dev or st.st_uid!=os.getuid():
                raise ValueError('device or ownership')
            if stat.S_ISLNK(st.st_mode) and fresh_env is not None and path==fresh_env/'lib64':
                target=fresh_env/'lib'
                try: link_target=os.readlink(path); target_stat=os.lstat(target)
                except FileNotFoundError: return vanished(path)
                if (link_target!='lib' or not stat.S_ISDIR(target_stat.st_mode) or
                    target_stat.st_dev!=dev or target_stat.st_uid!=os.getuid() or target_stat.st_mode&0o022 or target_stat.st_mode&0o500!=0o500 or
                    target.resolve()!=target):
                    raise ValueError('unexpected lib64 topology')
                size+=max(st.st_size,getattr(st,'st_blocks',0)*512)
                return
            if st.st_mode&0o022: raise ValueError('unsafe permissions')
            key=(st.st_dev,st.st_ino)
            if key in seen: raise ValueError('duplicate inode')
            seen.add(key)
            if stat.S_ISREG(st.st_mode):
                if not st.st_mode&0o400: raise ValueError('unreadable file')
                if st.st_nlink!=1: raise ValueError('hardlink')
                size+=max(st.st_size,getattr(st,'st_blocks',0)*512)
            elif stat.S_ISDIR(st.st_mode):
                if st.st_mode&0o500!=0o500: raise ValueError('unreadable directory')
                size+=max(st.st_size,getattr(st,'st_blocks',0)*512)
                try:
                    with os.scandir(path) as entries:
                        for entry in entries: visit(path/entry.name)
                except FileNotFoundError: vanished(path)
            else: raise ValueError('symlink or special file')
        try:
            visit(root)
            return size
        except TransientChange:
            continue
    raise ValueError('unstable mutable tree')

def budget(root,mutable=(),is_running=lambda:False,fresh_env=None,check=lambda:None):
    used=scan(root,mutable,is_running,fresh_env=fresh_env,check=check)
    fs=os.statvfs(root);free=fs.f_bavail*fs.f_frsize
    reserve=MODEL_RESERVE+TRANSIENT_RESERVE+RECOVERY_RESERVE
    if used+reserve>DISK_CAP or free<MIN_FREE: raise ValueError('disk budget')
    return {'used_bytes':used,'free_bytes':free,'reserve_bytes':reserve}

def stable_final_budget(root,check=lambda:None):
    first=budget(root,check=check);second=budget(root,check=check)
    if any(first[k]!=second[k] for k in ('used_bytes','reserve_bytes')):
        raise ValueError('unstable final measurement')
    return {**second,'free_bytes':min(first['free_bytes'],second['free_bytes'])}

def _clock(start_wall,start_boot,deadline,now_wall=None,now_boot=None,historic_seconds=MIN_HISTORIC):
    wall=time.time_ns() if now_wall is None else now_wall
    boot=time.clock_gettime_ns(time.CLOCK_BOOTTIME) if now_boot is None else now_boot
    if type(historic_seconds) is not int or historic_seconds<MIN_HISTORIC:
        raise ValueError('historical reserve')
    values=(start_wall,start_boot,deadline,wall,boot)
    if any(type(v) is not int or v<0 for v in values) or deadline>start_wall+1800*10**9:
        raise ValueError('clock bounds')
    elapsed=max(wall-start_wall,boot-start_boot)
    if min(wall-start_wall,boot-start_boot)<0 or historic_seconds*10**9+elapsed>=MAX_WALL*10**9:
        raise ValueError('clock rollback or total budget')
    if min(deadline-wall,1800*10**9-elapsed)<=CLOSE_RESERVE*10**9:
        raise TimeoutError('close reserve')
    return elapsed

def _group_gone(pid):
    try: os.killpg(pid,0)
    except ProcessLookupError: return True
    return False

def _run(argv,env,root,start_wall,start_boot,deadline,mutable,stage_seconds,fresh_env=None,historic_seconds=MIN_HISTORIC):
    """Owned process group with resource checks and no output containing paths."""
    if type(stage_seconds) is not int or stage_seconds<=0: raise ValueError('stage timeout')
    started=time.monotonic()
    def check():
        _clock(start_wall,start_boot,deadline,historic_seconds=historic_seconds)
        if time.monotonic()-started>=stage_seconds: raise TimeoutError('stage timeout')
    check()
    budget(root,check=check)
    proc=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                          env=env,start_new_session=True,umask=0o077)
    try:
        while proc.poll() is None:
            check()
            budget(root,mutable,lambda:proc.poll() is None,fresh_env,check)
            time.sleep(.5)
        code=proc.wait(timeout=5)
        if code!=0 or not _group_gone(proc.pid): raise RuntimeError('bootstrap subprocess failed')
        check()
        result=budget(root,fresh_env=fresh_env,check=check)
        return {'budget':result,'elapsed_seconds':time.monotonic()-started}
    except BaseException:
        try: os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError: pass
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired as exc: raise RuntimeError('bootstrap termination uncertain') from exc
        if not _group_gone(proc.pid): raise RuntimeError('bootstrap descendant remains')
        raise

def _remove_fresh_lib64(env):
    """Only the redundant stdlib-created lib64 -> lib in our fresh venv."""
    link=env/'lib64'
    if not os.path.lexists(link): return
    st=link.lstat(); target=env/'lib'; target_stat=target.lstat(); env_stat=env.lstat()
    if (not stat.S_ISLNK(st.st_mode) or st.st_uid!=os.getuid() or st.st_dev!=env_stat.st_dev or os.readlink(link)!='lib' or
        not stat.S_ISDIR(target_stat.st_mode) or target_stat.st_uid!=os.getuid() or target_stat.st_dev!=env_stat.st_dev or
        target_stat.st_mode&0o022 or target_stat.st_mode&0o500!=0o500 or target.resolve()!=target):
        raise ValueError('unexpected lib64 topology')
    link.unlink()

def _exclusive(path,value):
    data=json.dumps(value,sort_keys=True,separators=(',',':')).encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'wb') as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    fd=os.open(Path(path).parent,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)
    return hashlib.sha256(data).hexdigest()

def stage(root,start_wall,start_boot,deadline,historic_seconds,source_sha256):
    root=_owned_root(root)
    if (sys.implementation.name!='cpython' or tuple(sys.version_info[:3])!=(3,12,16) or
        sys.platform!='linux' or platform.machine()!='x86_64'):
        raise ValueError('provider Python profile')
    _clock(start_wall,start_boot,deadline,historic_seconds=historic_seconds)
    repo=root/'runtime/secondary/repo';lock=repo/'experiments/egitim/egt03/requirements.lock'
    profile=repo/'experiments/egitim/egt03/runtime_profile.py'
    if _regular_hash(lock)!=LOCK_SHA or _regular_hash(profile)!=PROFILE_SHA: raise ValueError('lock or profile fingerprint')
    helper=repo/'experiments/egitim/egt03/colab_bootstrap.py'
    if (not isinstance(source_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',source_sha256) or
        Path(__file__).resolve()!=helper or _regular_hash(helper)!=source_sha256):
        raise ValueError('bootstrap source fingerprint')
    envdir=root/'environment';tmp=root/'bootstrap-tmp';cache=root/'cache'
    if any(os.path.lexists(p) for p in (envdir,tmp,root/'bootstrap-claim.json',root/'bootstrap-proof.json')):
        raise ValueError('bootstrap already exists')
    if os.path.lexists(cache) and (cache.is_symlink() or not cache.is_dir() or cache.resolve()!=cache):
        raise ValueError('cache root')
    before=budget(root,check=lambda:_clock(start_wall,start_boot,deadline,historic_seconds=historic_seconds))
    _exclusive(root/'bootstrap-claim.json',{'schema':1,'lock_sha256':LOCK_SHA})
    tmp.mkdir(mode=0o700)
    if not cache.exists(): cache.mkdir(mode=0o700)
    # venv creation is itself an owned subprocess. --copies avoids executable links.
    clean={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':str(tmp),'TMPDIR':str(tmp),
           'PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1','PIP_CONFIG_FILE':os.devnull,
           'PIP_NO_INPUT':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1'}
    venv_result=_run(_venv_command(envdir),clean,root,
         start_wall,start_boot,deadline,(envdir,tmp),35,fresh_env=envdir,historic_seconds=historic_seconds)
    _remove_fresh_lib64(envdir)
    budget(root,check=lambda:_clock(start_wall,start_boot,deadline,historic_seconds=historic_seconds))
    # Only the exact project lock and fixed publisher index are permitted.
    install_result=_run([sys.executable,'-I','-B','-m','pip','--python',str(envdir/'bin/python'),'install',
          '--no-compile','--no-cache-dir','--require-hashes','--only-binary',':all:',
          '--index-url','https://pypi.org/simple','-r',str(lock)],clean,root,
         start_wall,start_boot,deadline,(envdir,tmp),390,historic_seconds=historic_seconds)
    check_result=_run([sys.executable,'-I','-B','-m','pip','--python',str(envdir/'bin/python'),'check'],clean,root,
         start_wall,start_boot,deadline,(envdir,tmp),30,historic_seconds=historic_seconds)
    metadata_result=_run([str(envdir/'bin/python'),'-I','-B',str(profile)],clean,root,start_wall,start_boot,deadline,(envdir,tmp),30,historic_seconds=historic_seconds)
    after=stable_final_budget(root,check=lambda:_clock(start_wall,start_boot,deadline,historic_seconds=historic_seconds))
    elapsed=_clock(start_wall,start_boot,deadline,historic_seconds=historic_seconds)
    proof={'schema':1,'status':'complete','lock_sha256':LOCK_SHA,'profile_sha256':PROFILE_SHA,
           'source_sha256':source_sha256,'python':'3.12.16','wall_start_ns':start_wall,
           'boot_start_ns':start_boot,'deadline_wall_ns':deadline,'close_reserve_seconds':CLOSE_RESERVE,
           'before':before,'after':after,'elapsed_ns':elapsed,'historic_seconds':historic_seconds,
           'subprocesses_reaped':True,'stages':{'venv':venv_result,'install':install_result,
              'pip_check':check_result,'metadata':metadata_result}}
    return _exclusive(root/'bootstrap-proof.json',proof)

def main():
    def interrupted(_signum,_frame):
        raise InterruptedError('bootstrap interrupted')
    signal.signal(signal.SIGTERM,interrupted)
    signal.signal(signal.SIGINT,interrupted)
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',required=True);parser.add_argument('--start-wall-ns',type=int,required=True)
    parser.add_argument('--start-boot-ns',type=int,required=True);parser.add_argument('--deadline-ns',type=int,required=True)
    parser.add_argument('--historic-seconds',type=int,required=True)
    parser.add_argument('--source-sha256',required=True)
    a=parser.parse_args()
    print(json.dumps({'bootstrap_proof_sha256':stage(a.root,a.start_wall_ns,a.start_boot_ns,a.deadline_ns,a.historic_seconds,a.source_sha256)},sort_keys=True))
if __name__=='__main__': main()
