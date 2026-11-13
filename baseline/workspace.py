"""Stage edits in a fresh task-owned directory; never modify the input tree.

The coordinator must serialize access, pass a private task-owned parent and
account edit execution with the budget ledger. Staging is not an OS sandbox.
"""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile

from baseline.inputs import FILES, model_input


def stage(task, source, parent, editor, *, new_sources=()):
    """Publish only a validated complete candidate; no mutation of source on failure."""
    parent=Path(parent)
    if parent.is_symlink() or not parent.is_dir(): raise ValueError('invalid staging parent')
    inputs=model_input(task,source)
    extras=frozenset(new_sources)
    if any(not isinstance(n,str) or '/' in n or '\\' in n or n in ('.','..') or not n.endswith('.java') or n in inputs for n in extras):
        raise ValueError('invalid new source allowlist')
    pending=Path(tempfile.mkdtemp(prefix='.candidate-',dir=parent))
    destination=parent / pending.name.replace('.candidate-','candidate-',1)
    published=False
    try:
        for name, item in inputs.items():
            fd=os.open(pending/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb') as f:
                f.write(item['text'].encode('utf-8')); f.flush(); os.fsync(f.fileno())
        allowed=frozenset(FILES[task]) | extras
        preimages={name:inputs[name]['sha256'] if name in inputs else 'absent' for name in allowed}
        editor(pending,allowed,preimages)
        # The callback may only edit existing allowlisted sources. Hidden or
        # additional files, changed visible tests and links are not permitted.
        found={p.name for p in pending.iterdir()}
        if not set(inputs).issubset(found) or not found.issubset(set(inputs)|extras): raise ValueError('unexpected staged path')
        hashes={}
        for name in found:
            fd=os.open(pending/name,os.O_RDONLY|os.O_NOFOLLOW)
            try:
                st=os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>262144: raise ValueError('unsafe staged file')
                with os.fdopen(fd,'rb',closefd=False) as f: data=f.read(262145)
                os.fsync(fd)
            finally: os.close(fd)
            data.decode('utf-8')
            if len(data)>262144: raise ValueError('staged file too large')
            hashes[name]=hashlib.sha256(data).hexdigest()
            if name not in allowed and hashes[name]!=inputs[name]['sha256']:
                raise ValueError('protected task input changed')
        if destination.exists() or destination.is_symlink(): raise ValueError('candidate already exists')
        dfd=os.open(pending,os.O_RDONLY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
        os.rename(pending,destination)
        published=True
        pfd=os.open(parent,os.O_RDONLY)
        try: os.fsync(pfd)
        finally: os.close(pfd)
        return destination,hashes
    finally:
        if not published and pending.exists(): shutil.rmtree(pending)
