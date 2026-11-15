"""Bound P/0.2 package, revision-checked in-memory editing and target export.

This object is process-local: reopening a package does not restore the edit
ledger, history, source provenance, or crash guarantees.
"""
import copy
from .package_v02 import read_package, write_package
from .transactions_v02 import MemoryProject
from .targets_v02 import emit_bound


class BoundProject:
    def __init__(self,package,core,artifacts):
        self._core=copy.deepcopy(core)
        self._artifacts=copy.deepcopy(artifacts)
        loaded=read_package(package,self._core,self._artifacts)
        self._manifest=copy.deepcopy(loaded['manifest'])
        self._project=MemoryProject(loaded['program'])

    def snapshot(self): return self._project.snapshot()

    def apply(self,transaction_id,expected_revision,edits):
        return self._project.apply(transaction_id,expected_revision,edits)

    def rollback(self,transaction_id,expected_revision,target_revision):
        return self._project.rollback(transaction_id,expected_revision,target_revision)

    def package(self):
        return write_package(self.snapshot(),self._manifest,self._core,self._artifacts)

    def emit(self,target,*,runtime_artifact=None):
        return emit_bound(self.snapshot(),target,self._manifest,self._core,self._artifacts,runtime_artifact=runtime_artifact)


class BoundDurableProject:
    """Experimental WAL-backed P/0.2 project with persisted bundle binding.

    The existing WAL governs edits, replay and transaction IDs; binding metadata
    persists the exact core and manifest. Supplied dependency bytes are checked
    on every open. This does not establish crash, disk-full or network FS safety.
    """
    def __init__(self,directory,core,artifacts,*,initial_package=None):
        import fcntl
        import hashlib
        import os
        from pathlib import Path
        from .bundle import resolve
        from .codec import canonical, parse, fail
        from .store import DurableProject

        self._core=copy.deepcopy(core);self._artifacts=copy.deepcopy(artifacts)
        path=Path(directory);path.mkdir(mode=0o700,parents=True,exist_ok=True)
        binding_path=path/'binding-v02.json';wal_path=path/'decisions.wal'
        with open(path/'binding.lock','a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            if initial_package is not None:
                loaded=read_package(initial_package,self._core,self._artifacts)
                record={'format':'0.1','semantic':'0.2','core':self._core,'manifest':loaded['manifest'],
                        'programId':loaded['program']['programId'],'initialPackageHash':hashlib.sha256(initial_package).hexdigest()}
                raw=canonical(record)
                if binding_path.exists():
                    if wal_path.exists(): fail('CONFLICT','bound project already exists')
                    if binding_path.read_bytes()!=raw: fail('INCOMPATIBLE_BUNDLE','incomplete project binding differs')
                else:
                    if wal_path.exists(): fail('CONFLICT','unbound project already exists')
                    fd=os.open(binding_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                    try:
                        offset=0
                        while offset<len(raw):
                            count=os.write(fd,raw[offset:])
                            if count<=0: raise OSError('short binding write')
                            offset+=count
                        os.fsync(fd)
                    finally: os.close(fd)
                    fd=os.open(path,os.O_RDONLY)
                    try: os.fsync(fd)
                    finally: os.close(fd)
                self._project=DurableProject(path,initial=loaded['program'],semantic='0.2')
            else:
                if not binding_path.exists(): fail('INVALID_PROGRAM','bound project does not exist')
                with open(binding_path,'rb') as stream: raw=stream.read(1024*1024+1)
                if len(raw)>1024*1024: fail('RESOURCE_LIMIT','binding size')
                record=parse(raw)
                if not isinstance(record,dict) or set(record)!={'format','semantic','core','manifest','programId','initialPackageHash'} or record['format']!='0.1' or record['semantic']!='0.2': fail('INTEGRITY_FAILURE','project binding')
                if record['core']!=self._core: fail('INCOMPATIBLE_BUNDLE','project core')
                resolve(record['manifest'],self._core,self._artifacts,supported_semantic=('0.2',))
                self._project=DurableProject(path,semantic='0.2')
                if self._project.semantic!='0.2' or self._project.snapshot()['programId']!=record['programId']: fail('INTEGRITY_FAILURE','project identity')
            self._manifest=copy.deepcopy(record['manifest'])

    def snapshot(self): return self._project.snapshot()
    def apply(self,transaction_id,expected_revision,edits): return self._project.apply(transaction_id,expected_revision,edits)
    def rollback(self,transaction_id,expected_revision,target_revision): return self._project.rollback(transaction_id,expected_revision,target_revision)
    def recover_partial(self): return self._project.recover_partial()

    def _checked_snapshot(self,expected_revision):
        from .codec import fail
        snapshot=self.snapshot()
        if expected_revision is not None and snapshot['revision']!=expected_revision: fail('STALE_REVISION','revision changed')
        return snapshot

    def package(self,*,expected_revision=None):
        return write_package(self._checked_snapshot(expected_revision),self._manifest,self._core,self._artifacts)

    def emit(self,target,*,runtime_artifact=None,expected_revision=None):
        return emit_bound(self._checked_snapshot(expected_revision),target,self._manifest,self._core,self._artifacts,runtime_artifact=runtime_artifact)
