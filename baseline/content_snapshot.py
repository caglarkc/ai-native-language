"""Hash only declared, tracked preregistration inputs; no approval or model load.

Trusted same-UID coordinator/storage assumption; this is not a race-proof OS
security boundary. The separately required clean Git head binds other code.
"""
import hashlib
import os
from pathlib import Path
import stat
from baseline.enablement_evidence import REQUIRED

ROOT=Path(__file__).resolve().parents[1]


def collect():
    root=ROOT.resolve(strict=True);result={}
    for name in sorted(REQUIRED):
        path=root/name
        if not path.is_relative_to(root) or any(p.is_symlink() for p in path.parents if p!=root and p.is_relative_to(root)):
            raise ValueError('unsafe preregistration path')
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>1048576: raise ValueError('unsafe preregistration file')
            with os.fdopen(fd,'rb',closefd=False) as f:data=f.read(1048577)
            if len(data)!=st.st_size: raise ValueError('file changed during read')
            result[name]=hashlib.sha256(data).hexdigest()
        finally:os.close(fd)
    return result
