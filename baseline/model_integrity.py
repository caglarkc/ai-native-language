"""Verify task-owned 9B artifacts after download and before inference.

No network access. Caller must authenticate the committed, reviewed manifest;
this function verifies its bytes and known pinned metadata, not its authorship.
"""
import hashlib
import os
from pathlib import Path
import stat

REVISION='8b2b98c00a6b4d291155e4890773ca8f769aee53'
MODEL='mlx-community/Qwen3.5-9B-4bit'
FILES=frozenset({'.gitattributes','README.md','chat_template.jinja','config.json',
 'model-00001-of-00002.safetensors','model-00002-of-00002.safetensors',
 'model.safetensors.index.json','preprocessor_config.json','processor_config.json',
 'tokenizer.json','tokenizer_config.json','video_preprocessor_config.json','vocab.json'})
KNOWN={
 'model-00001-of-00002.safetensors':(5349771222,'a68b87558c6ef43f74c2bd63ce7e9092ceddc3101f3def0030774bae5f42aadd'),
 'model-00002-of-00002.safetensors':(600449850,'b0a770bf8469c7f3f18756a0e0283f1c1174344a83e059a4e483f6af4907352d'),
 'tokenizer.json':(19989343,'87a7830d63fcf43bf241c3c5242e96e62dd3fdc29224ca26fed8ea333db72de4'),
 'config.json':(None,'a96942cb6a8a1d3f1d17514d81a1925d04362a6a3233b389d13012211baaa9f8'),
 'tokenizer_config.json':(None,'e98f1901ac6f0adff67b1d540bfa0c36ac1a0cf59eb72ed78146ef89aafa1182'),
 'README.md':(None,'1407e3e3337063c280b2fe1a63724908a5051cfbf26cd8b98f247432b0382537')}


def _verify_files(root,files,limit):
    root=Path(root)
    if type(limit) is not int or not 0<=limit<=16*1024**3: raise ValueError('invalid disk limit')
    if root.is_symlink() or not root.is_dir(): raise ValueError('invalid model directory')
    if {p.name for p in root.iterdir()}!=set(files): raise ValueError('model inventory mismatch')
    total=0
    for name,meta in files.items():
        if not isinstance(name,str) or '/' in name or '\\' in name or name in ('.','..'): raise ValueError('invalid filename')
        if not isinstance(meta,dict) or set(meta)!={'size','sha256'} or type(meta['size']) is not int or meta['size']<0: raise ValueError('invalid file manifest')
        digest=meta['sha256']
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest): raise ValueError('invalid digest')
        fd=os.open(root/name,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size!=meta['size']: raise ValueError('unsafe artifact or size mismatch')
            total+=st.st_size
            if total>limit: raise ValueError('model disk limit exceeded')
            h=hashlib.sha256()
            with os.fdopen(fd,'rb',closefd=False) as f:
                for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
            if h.hexdigest()!=digest: raise ValueError('artifact digest mismatch')
        finally: os.close(fd)
    return total


def verify_9b(root,manifest,limit=16*1024**3):
    if not isinstance(manifest,dict) or set(manifest)!={'model','revision','files'} or manifest['model']!=MODEL or manifest['revision']!=REVISION:
        raise ValueError('model identity mismatch')
    files=manifest['files']
    if not isinstance(files,dict) or set(files)!=FILES: raise ValueError('incomplete locked artifact manifest')
    for name,(size,digest) in KNOWN.items():
        if not isinstance(files[name],dict) or files[name].get('sha256')!=digest or (size is not None and files[name].get('size')!=size): raise ValueError('pinned metadata mismatch')
    return _verify_files(root,files,limit)


def task_storage_bytes(root,limit=16*1024**3):
    """Count regular files under the dedicated F03 task root, rejecting links."""
    root=Path(root)
    if type(limit) is not int or not 0<=limit<=16*1024**3 or root.is_symlink() or not root.is_dir(): raise ValueError('invalid task storage')
    total=0; stack=[root]
    while stack:
        directory=stack.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                st=entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(st.st_mode): stack.append(Path(entry.path))
                elif stat.S_ISREG(st.st_mode) and st.st_nlink==1:
                    total+=st.st_size
                    if total>limit: raise ValueError('task storage limit exceeded')
                else: raise ValueError('unsafe task storage entry')
    return total


def artifact_snapshot(root):
    """A cheap post-hash change detector, not a cryptographic re-hash."""
    root=Path(root)
    if root.is_symlink() or not root.is_dir() or {p.name for p in root.iterdir()}!=FILES: raise ValueError('invalid model inventory')
    result={}
    for name in sorted(FILES):
        st=(root/name).stat(follow_symlinks=False)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1: raise ValueError('unsafe model artifact')
        result[name]=[st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]
    return result


def require_task_headroom(root,reserve_bytes):
    """Conservative snapshot, not an OS-enforced filesystem quota."""
    import shutil
    if type(reserve_bytes) is not int or not 0<=reserve_bytes<=16*1024**3: raise ValueError('invalid reserve')
    total=task_storage_bytes(root,16*1024**3-reserve_bytes)
    if shutil.disk_usage(root).free<reserve_bytes: raise ValueError('insufficient free disk')
    return total
