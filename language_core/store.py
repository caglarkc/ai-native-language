"""Append-only, fsynced project decisions; recovery replays committed snapshots.

This implementation is experimental: crash, concurrent process and disk-full
behavior has not been independently tested. No network filesystems are supported.
"""
import copy
import fcntl
import json
import os
from pathlib import Path
from .codec import canonical, parse, fail, CoreError
from .graph import validate
from .transactions import MemoryProject, digest, identities, transaction_payload
from .transactions_v02 import MemoryProject as MemoryProjectV02, identities as identities_v02
from .schema_v02 import validate as validate_v02

class DurableProject:
    def __init__(self, directory, initial=None, *, semantic='0.1'):
        if semantic not in ('0.1','0.2'): fail('UNSUPPORTED_VERSION','project semantic')
        self.path=Path(directory)
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock_path=self.path/'project.lock'; self.wal_path=self.path/'decisions.wal'
        with open(self.lock_path,'a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            if not self.wal_path.exists():
                if initial is None: fail('INVALID_PROGRAM','project does not exist')
                (validate if semantic=='0.1' else validate_v02)(initial)
                fd=os.open(self.wal_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                try:
                    record={'kind':'init','snapshot':initial} if semantic=='0.1' else {'kind':'init','semantic':'0.2','snapshot':initial}
                    self._write(fd, record)
                finally: os.close(fd)
                self._sync_directory()
            elif initial is not None:
                fail('CONFLICT','project already exists')
            self.semantic=self._load()._semantic
    def _sync_directory(self):
        fd=os.open(self.path, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    @staticmethod
    def _write(fd, record):
        envelope={'record':record,'sha256':digest(record)}; data=canonical(envelope)+b'\n'; offset=0
        while offset<len(data):
            n=os.write(fd,data[offset:])
            if n<=0: raise OSError('short WAL write')
            offset+=n
        os.fsync(fd)
    def _load(self):
        with open(self.wal_path,'rb') as f:
            data=f.read(256*1024*1024+1)
        if len(data)>256*1024*1024: fail('RESOURCE_LIMIT','WAL limit')
        # A trailing partial append is never a committed decision. Preserve it;
        # do not append behind it or silently overwrite it.
        if data and not data.endswith(b'\n'): fail('COMMIT_PENDING','incomplete WAL requires recovery')
        lines=data.splitlines()
        if not lines: fail('INTEGRITY_FAILURE','empty WAL')
        project=None
        for index,line in enumerate(lines):
            try:
                envelope=parse(line)
                if not isinstance(envelope,dict) or set(envelope)!={'record','sha256'} or digest(envelope['record'])!=envelope['sha256']: fail('INTEGRITY_FAILURE','WAL digest')
                r=envelope['record']
                if index==0:
                    if not isinstance(r,dict) or r.get('kind')!='init' or set(r) not in ({'kind','snapshot'},{'kind','semantic','snapshot'}): fail('INTEGRITY_FAILURE','WAL init')
                    semantic=r.get('semantic','0.1')
                    if semantic not in ('0.1','0.2'): fail('UNSUPPORTED_VERSION','project semantic')
                    project=(MemoryProject if semantic=='0.1' else MemoryProjectV02)(r['snapshot']);project._semantic=semantic;continue
                if set(r)!={'kind','transactionId','payloadHash','snapshot','previousRevision'} or r['kind']!='commit': fail('INTEGRITY_FAILURE','WAL record')
                snap=r['snapshot']; (validate if project._semantic=='0.1' else validate_v02)(snap)
                if r['previousRevision']!=project._active['revision'] or snap['programId']!=project._active['programId'] or snap['revision'] in project._history or r['transactionId'] in project._ledger: fail('INTEGRITY_FAILURE','WAL sequence')
                project._issued.update((identities if project._semantic=='0.1' else identities_v02)(snap)); project._history[snap['revision']]=copy.deepcopy(snap); project._active=copy.deepcopy(snap); project._ledger[r['transactionId']]=(r['payloadHash'],copy.deepcopy(snap))
            except CoreError: raise
            except (KeyError,TypeError,ValueError) as e: raise CoreError('INTEGRITY_FAILURE','invalid WAL record') from e
        return project
    def recover_partial(self):
        """Archive an incomplete final append, then replay the durable prefix.

        A complete but corrupt record is never discarded by this method.
        """
        import secrets
        with open(self.lock_path,'a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with open(self.wal_path,'rb') as stream: data=stream.read(256*1024*1024+1)
            if len(data)>256*1024*1024: fail('RESOURCE_LIMIT','WAL limit')
            if not data or data.endswith(b'\n'): return self._load().snapshot()
            end=data.rfind(b'\n')+1
            if end==0: fail('INTEGRITY_FAILURE','no committed WAL prefix')
            tail=data[end:]; archive=self.path/('partial-'+secrets.token_hex(16)+'.wal')
            try:
                fd=os.open(archive,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                try:
                    offset=0
                    while offset<len(tail):
                        n=os.write(fd,tail[offset:])
                        if n<=0: raise OSError('short archive write')
                        offset+=n
                    os.fsync(fd)
                finally: os.close(fd)
                self._sync_directory()
                fd=os.open(self.wal_path,os.O_WRONLY)
                try: os.ftruncate(fd,end); os.fsync(fd)
                finally: os.close(fd)
            except OSError as e: raise CoreError('COMMIT_PENDING','partial WAL recovery failed') from e
            return self._load().snapshot()
    def snapshot(self):
        with open(self.lock_path,'a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_SH); return self._load().snapshot()
    def _mutate(self, kind, txid, expected, detail):
        with open(self.lock_path,'a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX); project=self._load()
            payload=transaction_payload(project._active['programId'],kind,txid,expected,detail)
            had=txid in project._ledger
            result=project.apply(txid,expected,detail) if kind=='edit' else project.rollback(txid,expected,detail)
            if had: return result
            record={'kind':'commit','transactionId':txid,'payloadHash':digest(payload),'previousRevision':expected,'snapshot':result}
            fd=os.open(self.wal_path,os.O_WRONLY|os.O_APPEND)
            try:
                try: self._write(fd,record)
                except OSError as e: raise CoreError('COMMIT_PENDING','WAL decision may be incomplete') from e
            finally: os.close(fd)
            return result
    def apply(self, txid, expected, edits): return self._mutate('edit',txid,expected,edits)
    def rollback(self, txid, expected, target): return self._mutate('rollback',txid,expected,target)
