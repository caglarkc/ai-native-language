"""Collect and cross-check live evidence; does not issue a guard capability.

Repeated observations detect changes but are not an atomic transaction. GitHub,
manager, coordinator, host and same-UID storage remain trusted boundaries.
"""
import hashlib
import os
from pathlib import Path
import platform
import stat
from baseline import canary_source,ci_collector,content_snapshot,manager_review,remote_snapshot
from baseline.enablement_evidence import BRANCH,PR,verify_facts
from baseline.sandbox.profile import JDK,ROOT


def _jdk_hash(root):
    root=Path(root)
    if root.is_symlink() or not root.is_dir(): raise ValueError('invalid JDK root')
    h=hashlib.sha256(b'f03-jdk-tree-v1\0');stack=[root]
    while stack:
        directory=stack.pop()
        with os.scandir(directory) as entries: entries=sorted(entries,key=lambda e:e.name,reverse=True)
        for entry in entries:
            p=Path(entry.path);relative=p.relative_to(root).as_posix().encode();s=entry.stat(follow_symlinks=False)
            h.update(len(relative).to_bytes(4,'big')+relative+stat.S_IMODE(s.st_mode).to_bytes(4,'big'))
            if stat.S_ISDIR(s.st_mode):h.update(b'D');stack.append(p)
            elif stat.S_ISLNK(s.st_mode):raise ValueError('JDK symlink target is not bound')
            elif stat.S_ISREG(s.st_mode) and s.st_nlink==1:
                fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
                try:
                    before=os.fstat(fd)
                    if (before.st_dev,before.st_ino,before.st_size)!=(s.st_dev,s.st_ino,s.st_size): raise ValueError('JDK changed')
                    h.update(b'F'+s.st_size.to_bytes(8,'big'))
                    with os.fdopen(fd,'rb',closefd=False) as f:
                        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
                    after=os.fstat(fd)
                    if (after.st_size,after.st_mtime_ns,after.st_ctime_ns)!=(before.st_size,before.st_mtime_ns,before.st_ctime_ns):raise ValueError('JDK changed')
                finally:os.close(fd)
            else:raise ValueError('unsafe JDK entry')
    return h.hexdigest()


def environment():
    version=platform.mac_ver()[0];architecture=platform.machine()
    if platform.system()!='Darwin' or not version or architecture!='arm64':raise ValueError('unsupported sandbox host')
    profile=(ROOT/'baseline/sandbox/profile.py').read_bytes()
    return {'os':'Darwin '+version,'architecture':architecture,'jdk_sha256':_jdk_hash(JDK),'profile_sha256':hashlib.sha256(profile).hexdigest()}


def capture(comment_id,*,stage='runtime'):
    """Compare two independently obtained live snapshots; never open guards."""
    if stage not in ('predownload','runtime','remote'):raise ValueError('invalid evidence stage')
    first=remote_snapshot.observe()
    if not first['heads_match'] or not first['clean_tracked_and_untracked']:raise ValueError('local/remote state not ready')
    files=content_snapshot.collect(stage=stage)
    host=environment();ci=ci_collector.collect();review=manager_review.fetch(comment_id)
    canary=canary_source.fetch(review['review']['canary']['comment_id'])
    snapshot={'local_head':first['local_head'],'remote_head':ci['remote_head'],'base_sha':ci['base_sha'],
              'base_branch':ci['base_branch'],'merge_sha':ci['merge_sha'],'merge_parents':ci['merge_parents'],
              'clean':first['clean_tracked_and_untracked'],'url':PR,'branch':BRANCH,'state':'OPEN',
              'files':files,'review':review['review'],'canary':canary,'checks':ci['checks'],'environment':host}
    verify_facts(snapshot,stage=stage)
    second=remote_snapshot.observe()
    if (first!=second or files!=content_snapshot.collect(stage=stage) or host!=environment()
        or ci!=ci_collector.collect() or review!=manager_review.fetch(comment_id)
        or canary!=canary_source.fetch(review['review']['canary']['comment_id'])):
        raise ValueError('evidence changed during collection')
    return {'stage':stage,'snapshot':snapshot,'review_source':{k:review[k] for k in ('comment_id','url','created_at')}}
