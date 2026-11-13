"""Experimental read-only pipe capabilities; does not open production guards.

Authority and same-UID coordinator/storage are trusted. API keys never enter
this protocol. A capability is only a bounded, one-use transport primitive;
issuing one is not yet wired to any executable worker.
"""
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import time
from baseline.enablement_snapshot import capture

ROOT=Path(__file__).resolve().parents[1]/'.agent-local/f03-t04/capability-authority'
ROLES=frozenset({'remote_model','local_model','visible_test','oracle'})


def bootstrap():
    """Explicitly create new authority; never replace a missing or old key."""
    ROOT.mkdir(mode=0o700,parents=False,exist_ok=False)
    fd=os.open(ROOT/'key',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as out:
        out.write(secrets.token_bytes(32));out.flush();os.fsync(out.fileno())
    db=sqlite3.connect(ROOT/'used.sqlite',isolation_level=None)
    try:
        db.execute('PRAGMA synchronous=FULL')
        db.execute('CREATE TABLE used (nonce TEXT PRIMARY KEY)')
    finally:db.close()
    fd=os.open(ROOT,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)


def _key():
    if ROOT.is_symlink() or not ROOT.is_dir(): raise RuntimeError('authority missing')
    fd=os.open(ROOT/'key',os.O_RDONLY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or stat.S_IMODE(st.st_mode)!=0o600 or st.st_size!=32:
            raise ValueError('unsafe authority key')
        key=os.read(fd,33)
        if len(key)!=32:raise ValueError('invalid key')
        return key
    finally:os.close(fd)


def _canonical(obj):return json.dumps(obj,sort_keys=True,separators=(',',':')).encode()
def _valid_hash(value,length):return isinstance(value,str) and len(value)==length and all(c in '0123456789abcdef' for c in value)


def issue(comment_id,*,role,task,arm,request_sha256,stage='remote'):
    """Collect live facts independently before issuing a short-lived token."""
    if stage not in ('remote','runtime') or (role=='remote_model' and stage!='remote') or (role=='local_model' and stage!='runtime'):raise ValueError('invalid capability stage')
    if role not in ROLES or task not in ('access','price','planner','names') or arm not in ('A','B') or not _valid_hash(request_sha256,64):
        raise ValueError('invalid capability scope')
    key=_key()
    if not (ROOT/'used.sqlite').is_file():raise RuntimeError('replay authority missing')
    evidence=capture(comment_id,stage=stage)
    snapshot=evidence['snapshot'];head=snapshot['local_head']
    if not _valid_hash(head,40):raise ValueError('invalid observed head')
    payload={'version':1,'stage':stage,'head':head,'role':role,'task':task,'arm':arm,'request_sha256':request_sha256,
             'nonce':secrets.token_hex(32),'expires':time.monotonic()+60}
    seal=hmac.new(key,_canonical(payload),hashlib.sha256).hexdigest()
    data=_canonical({'payload':payload,'seal':seal})
    r,w=os.pipe()
    try:
        os.write(w,data);os.close(w)
    except BaseException:
        os.close(r);os.close(w);raise
    return r


def consume(fd,*,head,role,task,arm,request_sha256,stage='remote'):
    """Verify and consume a dedicated descriptor exactly once."""
    if type(fd) is not int or fd<3 or not stat.S_ISFIFO(os.fstat(fd).st_mode) or fcntl.fcntl(fd,fcntl.F_GETFL)&os.O_ACCMODE!=os.O_RDONLY:
        raise ValueError('read-only capability pipe required')
    data=b''
    while len(data)<=8192:
        chunk=os.read(fd,8193-len(data))
        if not chunk:break
        data+=chunk
    if len(data)>8192:raise ValueError('capability too large')
    from baseline.operations import _unique
    obj=json.loads(data,object_pairs_hook=_unique);p=obj['payload'];seal=obj['seal']
    if set(obj)!={'payload','seal'} or set(p)!={'version','stage','head','role','task','arm','request_sha256','nonce','expires'}:
        raise ValueError('invalid capability fields')
    expected=hmac.new(_key(),_canonical(p),hashlib.sha256).hexdigest()
    if not isinstance(seal,str) or not hmac.compare_digest(expected,seal):raise ValueError('invalid capability signature')
    if (p['version']!=1 or p['stage']!=stage or stage not in ('remote','runtime') or (role=='remote_model' and stage!='remote') or (role=='local_model' and stage!='runtime')
        or (p['head'],p['role'],p['task'],p['arm'],p['request_sha256'])!=(head,role,task,arm,request_sha256)
        or role not in ROLES or not _valid_hash(p['nonce'],64) or type(p['expires']) not in (float,int)
        or not time.monotonic()<=p['expires']<=time.monotonic()+60):raise ValueError('expired or wrong capability scope')
    path=ROOT/'used.sqlite'
    if path.is_symlink() or not path.is_file():raise RuntimeError('replay authority missing')
    db=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,isolation_level=None)
    try:
        db.execute('PRAGMA synchronous=FULL')
        try:db.execute('INSERT INTO used VALUES (?)',(p['nonce'],))
        except sqlite3.IntegrityError as exc:raise ValueError('replayed capability') from exc
    finally:db.close()
    return True
