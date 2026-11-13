"""Only explicitly allowlisted DEV inputs may enter a model context."""
import hashlib
import os
from pathlib import Path
import stat

FILES={
 'access':('AccessPolicy.java',),
 'price':('PriceCalculator.java','Checkout.java','Receipt.java'),
 'planner':('DependencyPlanner.java',),
 'names':('NameNormalizer.java','NameDisplay.java'),
}


def _read(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>262144:
            raise ValueError('unsafe DEV input')
        with os.fdopen(fd,'rb',closefd=False) as f: data=f.read(262145)
        if len(data)>262144: raise ValueError('DEV input too large')
        return data
    finally: os.close(fd)


def model_input(task, dev_dir):
    if task not in FILES: raise ValueError('unknown DEV task')
    root=Path(dev_dir)
    if root.is_symlink() or not root.is_dir(): raise ValueError('invalid DEV root')
    files={}
    for name in (*FILES[task],'VisibleTest.java','PROMPT.md'):
        data=_read(root/name)
        files[name]={'text':data.decode('utf-8'),'sha256':hashlib.sha256(data).hexdigest()}
    return files
