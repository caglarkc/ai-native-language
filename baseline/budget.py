"""Persistent experiment-wide budget over the existing per-task/arm Ledgers.

Trusted coordinator only: not a security sandbox. A lost reservation fails closed.
"""
import fcntl
import json
import math
import os
import secrets
from pathlib import Path
import sqlite3
import time
from metrics.harness import LedgerLimitNotStarted


class GlobalBudget:
    def __init__(self, authority_root, run_id, *, create=False, wall_limit=1800., gpu_limit=600.):
        self.root=Path(authority_root).resolve()
        if not (self.root/'authority-id').is_file() or not (self.root/'registry.sqlite').is_file():
            raise RuntimeError('metrics authority must exist')
        if not run_id or not 0 < wall_limit <= 1800 or not 0 < gpu_limit <= 600:
            raise ValueError('invalid global budget')
        self.path=self.root/'global-budget.sqlite'
        self.marker=self.root/'global-budget-bound'
        if create:
            token=secrets.token_hex(32)
            fd=os.open(self.marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as marker:
                marker.write(token); marker.flush(); os.fsync(marker.fileno())
            fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
        if not self.path.is_file() or not self.marker.is_file(): raise RuntimeError('global budget is missing')
        self.lock=(self.root/'global-budget.lock').open('a+b')
        self.db=sqlite3.connect(self.path,timeout=0,isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        if create:
            self.db.executescript('''CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
              CREATE TABLE reservations (id INTEGER PRIMARY KEY, task TEXT NOT NULL, arm TEXT NOT NULL,
                kind TEXT NOT NULL, gpu INTEGER NOT NULL, status TEXT NOT NULL, wall REAL, gpu_wall REAL,
                ledger_path TEXT NOT NULL, attempt_id INTEGER);''')
            rows={'run_id':run_id,'token':token,'authority_id':(self.root/'authority-id').read_text().strip(),
                  'start':str(time.monotonic()),'boot':str(time.time()-time.monotonic()),
                  'wall_limit':str(wall_limit),'gpu_limit':str(gpu_limit),'finalized':'0'}
            self.db.executemany('INSERT INTO meta VALUES (?,?)',rows.items())
        self.run_id=run_id; self.wall_limit=wall_limit; self.gpu_limit=gpu_limit
        try:
            self.verify()
        except BaseException:
            self.close()
            raise

    def close(self): self.db.close(); self.lock.close()

    def verify(self):
        try:
            if not self.path.is_file() or not (self.root/'registry.sqlite').is_file(): raise RuntimeError('global authority missing')
            meta=dict(self.db.execute('SELECT key,value FROM meta'))
            if meta['run_id'] != self.run_id or meta['token'] != self.marker.read_text().strip() or meta['authority_id'] != (self.root/'authority-id').read_text().strip(): raise RuntimeError('global identity mismatch')
            if float(meta['wall_limit'])!=self.wall_limit or float(meta['gpu_limit'])!=self.gpu_limit: raise RuntimeError('global limits changed')
            elapsed=time.monotonic()-float(meta['start'])
            if elapsed < 0 or abs((time.time()-time.monotonic())-float(meta['boot']))>2: raise RuntimeError('clock continuity unknown')
            if meta['finalized']!='0': raise RuntimeError('global budget finalized')
            if self.db.execute("SELECT count(*) FROM reservations WHERE status IN ('running','interrupted')").fetchone()[0]: raise RuntimeError('unresolved reservation; global cost unknown')
            gpu=sum(x[0] for x in self.db.execute("SELECT gpu_wall FROM reservations WHERE gpu=1 AND status!='not_started'"))
            return elapsed,gpu
        except (sqlite3.Error,OSError,KeyError,TypeError,ValueError) as e:
            raise RuntimeError('global budget missing, incomplete or corrupt') from e

    def run(self, ledger, command, *, task, arm, kind='tool', component='tool', gpu=False, timeout=None, reported=None, gpu_receipt=None):
        if not isinstance(gpu,bool) or arm not in ('A','B') or not task: raise ValueError('invalid scope')
        if kind not in ('initial','tool','repair','transient_retry','fallback'): raise ValueError('invalid operation')
        if gpu and (gpu_receipt is None or Path(gpu_receipt).exists()): raise ValueError('new GPU receipt path required')
        if Path(ledger.authority).resolve()!=self.root: raise RuntimeError('wrong metrics authority')
        manifest=json.loads(ledger.db.execute("SELECT value FROM meta WHERE key='manifest'").fetchone()[0])
        if (manifest['run_id'],manifest['task_id'],manifest['arm'])!=(self.run_id,task,arm): raise RuntimeError('wrong task ledger')
        try:
            fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as e: raise RuntimeError('global budget busy') from e
        try:
            elapsed,gpu_used=self.verify()
            remaining=self.wall_limit-elapsed-.1
            gpu_remaining=self.gpu_limit-gpu_used-.1
            if remaining<=0 or (gpu and gpu_remaining<=0): raise RuntimeError('global budget exhausted')
            deadline=min(remaining,gpu_remaining if gpu else remaining, timeout if timeout is not None else remaining)
            if not math.isfinite(deadline) or deadline<=0: raise ValueError('invalid deadline')
            cur=self.db.execute("INSERT INTO reservations(task,arm,kind,gpu,status,ledger_path) VALUES (?,?,?,?,'running',?)",(task,arm,kind,int(gpu),str(ledger.path)))
            reservation=cur.lastrowid
            try:
                result=ledger.run(command,kind=kind,component=component,gpu=gpu,timeout=deadline,reported=reported)
            except LedgerLimitNotStarted:
                # This exception is emitted under the task ledger lock before its attempt row exists.
                self.db.execute("UPDATE reservations SET status='not_started',wall=0,gpu_wall=? WHERE id=?",(0 if gpu else None,reservation))
                raise
            except BaseException:
                self.db.execute("UPDATE reservations SET status='interrupted' WHERE id=?",(reservation,))
                raise
            receipt_ok=True
            if gpu:
                try:
                    receipt=json.loads(Path(gpu_receipt).read_text())
                    receipt_ok=receipt.get('status') in ('completed','failed') and receipt.get('synchronization_confirmed') is True
                except (OSError, ValueError, TypeError): receipt_ok=False
            complete=receipt_ok and result['status']!='interrupted' and result['wall_seconds'] is not None and (not gpu or (result['status'] in ('completed','failed') and result['gpu_allocated_wall_upper_seconds'] is not None))
            self.db.execute('UPDATE reservations SET status=?,wall=?,gpu_wall=?,attempt_id=? WHERE id=?',
                            (result['status'] if complete else 'interrupted',result['wall_seconds'],result['gpu_allocated_wall_upper_seconds'],result['id'],reservation))
            if not complete:
                result=dict(result)
                result['global_status']='interrupted'
                result['global_gpu_process_wall_upper_seconds']=None
            else:
                result['global_status']=result['status']
                result['global_gpu_process_wall_upper_seconds']=result['gpu_allocated_wall_upper_seconds']
            return result
        finally:
            fcntl.flock(self.lock,fcntl.LOCK_UN)

    def finalize(self):
        fcntl.flock(self.lock,fcntl.LOCK_EX)
        try:
            elapsed,gpu=self.verify()
            self.db.execute("UPDATE meta SET value='1' WHERE key='finalized'")
            return {'wall_seconds':elapsed,'gpu_process_wall_upper_seconds':gpu,'gpu_kernel_seconds':None}
        finally: fcntl.flock(self.lock,fcntl.LOCK_UN)
