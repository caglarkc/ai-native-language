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
# Git blob IDs from the pinned provider API; these are SHA-1 object IDs,
# not SHA-256 file checksums. LFS pointer blob IDs are deliberately omitted.
GIT_BLOBS={
 '.gitattributes':(1570,'52373fe24473b1aa44333d318f578ae6bf04b49b'),
 'README.md':(666,'3c2aeb25cdf23c52dfa032b50bf8a4a07e4e2591'),
 'chat_template.jinja':(7756,'a585dec894e63da457d9440ec6aa7caa16d20860'),
 'config.json':(3331,'0435ae3f4b3c8b907f7359a2f8f7150d316f3435'),
 'model.safetensors.index.json':(123592,'d366fa524ccd8f4ed93a67c7857597dc56172b92'),
 'preprocessor_config.json':(390,'2ea84a437d448ff71b08df68fdd949d5cc4ebb64'),
 'processor_config.json':(1300,'7ad6acdf4203f22b7b990e36ccc3a1fe38563d5e'),
 'tokenizer_config.json':(1139,'a068e2468cff426a9b105006e74e044030a6faf4'),
 'video_preprocessor_config.json':(385,'3ba673a5ad7d4d13f54155ecd38b2a94a6dac8fe'),
 'vocab.json':(6722759,'0aa0ce0658d60ac4a5d609f4eadb0e8e43514176')}


def verify_identity(manifest):
    """Validate pre-download provider metadata; it is not a runtime manifest."""
    expected={}
    for name,(size,oid) in GIT_BLOBS.items():
        entry={'size':size,'kind':'git_blob','git_blob_sha1':oid}
        if name in KNOWN: entry['sha256']=KNOWN[name][1]
        expected[name]=entry
    for name in FILES-set(GIT_BLOBS):
        size,digest=KNOWN[name]
        expected[name]={'size':size,'kind':'lfs','sha256':digest}
    source='https://huggingface.co/api/models/'+MODEL+'/revision/'+REVISION+'?blobs=true'
    if manifest!={'model':MODEL,'revision':REVISION,'source':source,'files':expected}:
        raise ValueError('provider identity metadata mismatch')
    return True


def _verify_files(root,files,limit,git_blobs=None):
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
            git=None
            if git_blobs is not None and name in git_blobs:
                size,oid=git_blobs[name]
                if st.st_size!=size: raise ValueError('pinned Git blob size mismatch')
                git=hashlib.sha1(b'blob '+str(size).encode()+b'\0')
            with os.fdopen(fd,'rb',closefd=False) as f:
                for block in iter(lambda:f.read(1024*1024),b''):
                    h.update(block)
                    if git is not None: git.update(block)
            if h.hexdigest()!=digest: raise ValueError('artifact digest mismatch')
            if git is not None and git.hexdigest()!=oid: raise ValueError('pinned Git blob mismatch')
        finally: os.close(fd)
    return total


def verify_9b(root,manifest,limit=16*1024**3):
    if not isinstance(manifest,dict) or set(manifest)!={'model','revision','files'} or manifest['model']!=MODEL or manifest['revision']!=REVISION:
        raise ValueError('model identity mismatch')
    files=manifest['files']
    if not isinstance(files,dict) or set(files)!=FILES: raise ValueError('incomplete locked artifact manifest')
    for name,(size,digest) in KNOWN.items():
        if not isinstance(files[name],dict) or files[name].get('sha256')!=digest or (size is not None and files[name].get('size')!=size): raise ValueError('pinned metadata mismatch')
    return _verify_files(root,files,limit,GIT_BLOBS)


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
