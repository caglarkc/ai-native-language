"""Persistent experiment-wide budget over the existing per-task/arm Ledgers.

Trusted coordinator only: not a security sandbox. A lost reservation fails closed.
"""
import fcntl
import hashlib
import json
import math
import os
import secrets
from pathlib import Path
import sqlite3
import stat
import time
from metrics.harness import LedgerLimitNotStarted,validate_capability_fd,validate_permit_fd


def _is_gpu_worker(command, receipt_path, output_path, request_sha256):
    """Only the fixed local MLX worker may create a GPU receipt in F03."""
    repo=Path(__file__).resolve().parents[1]
    worker_python=repo/'.agent-local/f01-t03/venv/bin/python'
    if Path.cwd().resolve()!=repo: return False
    if (not isinstance(command,list) or len(command)!=9 or command[0]!=str(worker_python)
            or command[1:5]!=['-I','-S','-B',str(repo/'baseline/local_bootstrap.py')]): return False
    try:
        request_path=Path(command[5])
        if not request_path.is_absolute() or not request_path.parent.resolve().is_relative_to((repo/'.agent-local/f03-t04').resolve()): return False
        fd=os.open(request_path,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>1048576: return False
            with os.fdopen(fd,'rb',closefd=False) as f: request_bytes=f.read(1048577)
            request=json.loads(request_bytes)
        finally: os.close(fd)
        return (hashlib.sha256(request_bytes).hexdigest()==request_sha256
                and request_path.parent.resolve().is_relative_to((repo/'.agent-local/f03-t04').resolve())
                and Path(request['metrics_path'])==Path(receipt_path) and Path(request['output_path'])==Path(output_path)
                and Path(receipt_path).parent.resolve()==request_path.parent.resolve()
                and Path(output_path).parent.resolve()==request_path.parent.resolve()
                and request['model_path']==str(repo/'.agent-local/f03-t04/model-9b')
                and type(request['seed']) is int and request['seed']==42
                and type(request['max_tokens']) is int and request['max_tokens']==1024
                and type(request['max_input_tokens']) is int and request['max_input_tokens']==4096)
    except (OSError,ValueError,TypeError,KeyError): return False


def _require_gpu_permit(command,task,arm,permit_fd,kind,component):
    # Validate the entire fixed bootstrap schema and descriptor before trusting
    # positional scope. The request itself is bound by _is_gpu_worker.
    validate_permit_fd(command,kind,component,True,permit_fd,None)
    if (permit_fd is None or not isinstance(command,list) or len(command)!=9
        or command[6:8]!=[task,arm] or command[8]!=str(permit_fd)):
        raise ValueError('GPU requires a scoped local permit')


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
                ledger_path TEXT NOT NULL, attempt_id INTEGER, nonce_hash TEXT, worker_pid INTEGER, reason TEXT);
              CREATE TABLE used_tickets (ticket_hash TEXT PRIMARY KEY);''')
            rows={'run_id':run_id,'token':token,'authority_id':(self.root/'authority-id').read_text().strip(),
                  'start':str(time.monotonic()),'boot':str(time.time()-time.monotonic()),
                  'wall_limit':str(wall_limit),'gpu_limit':str(gpu_limit),'finalized':'0'}
            self.db.executemany('INSERT INTO meta VALUES (?,?)',rows.items())
        self.run_id=run_id; self.wall_limit=wall_limit; self.gpu_limit=gpu_limit
        self._ticket_secret=secrets.token_hex(32)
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

    def run(self, ledger, command, *, task, arm, kind='tool', component='tool', gpu=False, timeout=None, reported=None, gpu_receipt=None, gpu_output=None, gpu_request_sha256=None, gpu_integrity_ticket=None, capability_fd=None, permit_fd=None):
        if not isinstance(gpu,bool) or arm not in ('A','B') or not task: raise ValueError('invalid scope')
        if kind not in ('initial','tool','repair','transient_retry','fallback'): raise ValueError('invalid operation')
        if capability_fd is not None:
            if not isinstance(command,list) or not all(isinstance(x,str) for x in command):raise ValueError('invalid command')
            validate_capability_fd(command,kind,component,gpu,capability_fd)
        task_root=(Path(__file__).resolve().parents[1]/'.agent-local/f03-t04').resolve()
        if gpu and (gpu_receipt is None or not Path(gpu_receipt).is_absolute() or not Path(gpu_receipt).parent.resolve().is_relative_to(task_root)):
            raise ValueError('GPU receipt outside task storage')
        if gpu and (gpu_output is None or not Path(gpu_output).is_absolute() or not Path(gpu_output).parent.resolve().is_relative_to(task_root)):
            raise ValueError('GPU output outside task storage')
        if gpu and (Path(gpu_receipt).exists() or Path(gpu_receipt).is_symlink()): raise ValueError('new GPU receipt path required')
        if gpu and (Path(gpu_output).exists() or Path(gpu_output).is_symlink()): raise ValueError('new GPU output path required')
        if gpu and (not isinstance(gpu_request_sha256,str) or len(gpu_request_sha256)!=64 or any(c not in '0123456789abcdef' for c in gpu_request_sha256)): raise ValueError('GPU request digest required')
        if gpu and not _is_gpu_worker(command,gpu_receipt,gpu_output,gpu_request_sha256): raise ValueError('GPU requires the pinned local model worker')
        if gpu:_require_gpu_permit(command,task,arm,permit_fd,kind,component)
        if Path(ledger.authority).resolve()!=self.root: raise RuntimeError('wrong metrics authority')
        manifest=json.loads(ledger.db.execute("SELECT value FROM meta WHERE key='manifest'").fetchone()[0])
        if (manifest['run_id'],manifest['task_id'],manifest['arm'])!=(self.run_id,task,arm): raise RuntimeError('wrong task ledger')
        try:
            fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as e: raise RuntimeError('global budget busy') from e
        try:
            elapsed,gpu_used=self.verify()
            if gpu:
                from baseline.launch_guard import verify_ticket
                try:
                    verify_ticket(self,gpu_integrity_ticket,ledger=ledger,task=task,arm=arm,request_sha256=gpu_request_sha256)
                except Exception as exc:
                    self.db.execute("INSERT INTO reservations(task,arm,kind,gpu,status,wall,gpu_wall,ledger_path,reason) VALUES (?,?,?,1,'not_started',0,0,?,?)",(task,arm,kind,str(ledger.path),type(exc).__name__))
                    raise
                elapsed,gpu_used=self.verify()
            remaining=self.wall_limit-elapsed-.1
            gpu_remaining=self.gpu_limit-gpu_used-.1
            if remaining<=0 or (gpu and gpu_remaining<=0): raise RuntimeError('global budget exhausted')
            deadline=min(remaining,gpu_remaining if gpu else remaining, timeout if timeout is not None else remaining)
            if not math.isfinite(deadline) or deadline<=0: raise ValueError('invalid deadline')
            self.db.execute('BEGIN IMMEDIATE')
            try:
                if gpu:
                    ticket_hash=hashlib.sha256(json.dumps(gpu_integrity_ticket,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                    try: self.db.execute('INSERT INTO used_tickets VALUES (?)',(ticket_hash,))
                    except sqlite3.IntegrityError as e: raise RuntimeError('integrity ticket already consumed') from e
                if component=='remote_model':
                    self.db.execute("INSERT OR REPLACE INTO meta VALUES ('remote_gpu_unmeasured','1')")
                cur=self.db.execute("INSERT INTO reservations(task,arm,kind,gpu,status,ledger_path) VALUES (?,?,?,?,'running',?)",(task,arm,kind,int(gpu),str(ledger.path)))
                reservation=cur.lastrowid
                self.db.execute('COMMIT')
            except BaseException:
                if self.db.in_transaction: self.db.execute('ROLLBACK')
                raise
            nonce=secrets.token_hex(32) if gpu else None
            if nonce:
                self.db.execute('UPDATE reservations SET nonce_hash=? WHERE id=?',(hashlib.sha256(nonce.encode()).hexdigest(),reservation))
            try:
                if component=='remote_model':
                    if (gpu or capability_fd is None or command[3:5] != [task,arm]): raise ValueError('invalid remote worker scope')
                    safe_env={'PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1'}
                elif component in ('visible_test','oracle') and permit_fd is not None:
                    safe_env={'PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1'}
                else:
                    safe_env={'PATH':'/usr/bin:/bin','HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1',
                              'PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1'} if gpu else None
                extra={}
                if capability_fd is not None: extra['capability_fd']=capability_fd
                if permit_fd is not None: extra['permit_fd']=permit_fd
                result=ledger.run([*command,nonce] if gpu else command,kind=kind,component=component,gpu=gpu,timeout=deadline,reported=reported,child_env=safe_env,**extra)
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
                    fd=os.open(gpu_receipt,os.O_RDONLY|os.O_NOFOLLOW)
                    try:
                        st=os.fstat(fd)
                        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>16384: raise ValueError('unsafe receipt')
                        with os.fdopen(fd,'rb',closefd=False) as f: receipt=json.load(f)
                    finally: os.close(fd)
                    output_fd=os.open(gpu_output,os.O_RDONLY|os.O_NOFOLLOW)
                    try:
                        ost=os.fstat(output_fd)
                        if not stat.S_ISREG(ost.st_mode) or ost.st_nlink!=1 or ost.st_size>4194304: raise ValueError('unsafe model output')
                        with os.fdopen(output_fd,'rb',closefd=False) as f: output_hash=hashlib.sha256(f.read(4194305)).hexdigest()
                    finally: os.close(output_fd)
                    receipt_ok=(receipt.get('output_sha256')==output_hash and receipt.get('status') == result['status'] and receipt.get('status') in ('completed','failed') and receipt.get('synchronization_confirmed') is True
                                and receipt.get('receipt_nonce')==nonce and isinstance(result['child_pid'],int)
                                and not isinstance(result['child_pid'],bool) and type(receipt.get('worker_pid')) is int and receipt.get('worker_pid')==result['child_pid'])
                except (OSError, ValueError, TypeError, KeyError): receipt_ok=False
            complete=receipt_ok and result['status']!='interrupted' and result['wall_seconds'] is not None and (not gpu or (result['status'] in ('completed','failed') and result['gpu_allocated_wall_upper_seconds'] is not None))
            # Remote completion remains unresolved until a bound receipt is validated.
            if component=='remote_model': complete=False
            self.db.execute('UPDATE reservations SET status=?,wall=?,gpu_wall=?,attempt_id=?,worker_pid=? WHERE id=?',
                            (result['status'] if complete else 'interrupted',result['wall_seconds'],result['gpu_allocated_wall_upper_seconds'],result['id'],result.get('child_pid'),reservation))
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

    def confirm_remote(self, ledger, attempt_id, *, output_path, request_sha256, worker_pid):
        """Resolve only a completed worker with a bound, definitive response receipt."""
        fcntl.flock(self.lock,fcntl.LOCK_EX)
        try:
            if Path(ledger.authority).resolve()!=self.root: raise RuntimeError('wrong authority')
            rows=self.db.execute("SELECT id,status,worker_pid,wall FROM reservations WHERE ledger_path=? AND attempt_id=?",(str(ledger.path),attempt_id)).fetchall()
            if len(rows)!=1 or rows[0][1]!='interrupted' or rows[0][2]!=worker_pid or rows[0][3] is None: raise RuntimeError('remote reservation not unresolved')
            row=ledger.db.execute("SELECT component,status,exit_code FROM attempts WHERE id=?",(attempt_id,)).fetchone()
            if row!=('remote_model','completed',0): raise RuntimeError('remote worker did not complete')
            path=Path(output_path)
            root=(Path(__file__).resolve().parents[1]/'.agent-local/f03-t04').resolve()
            if not path.is_absolute() or path.is_symlink() or not path.parent.resolve().is_relative_to(root): raise ValueError('invalid receipt path')
            fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
            try:
                st=os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>5*1024**2: raise ValueError('invalid receipt')
                with os.fdopen(fd,'rb',closefd=False) as f: receipt=json.load(f)
            finally: os.close(fd)
            if (receipt.get('worker_pid')!=worker_pid or receipt.get('request_sha256')!=request_sha256
                    or receipt.get('provider_work_may_continue') is not False or receipt.get('remote_gpu_seconds') is not None
                    or type(receipt.get('http_status')) is not int or receipt['http_status']!=200
                    or receipt.get('status') not in ('complete','model_truncated')):
                raise RuntimeError('remote response or cost uncertain')
            response=receipt.get('response')
            if (not isinstance(response,dict) or set(response)!={'status','finish_reason','usage','content','response_sha256'}
                or response.get('status')!=receipt['status']
                or response.get('finish_reason')!=('stop' if receipt['status']=='complete' else 'length')
                or (not isinstance(response.get('content'),str) if receipt['status']=='complete' else response.get('content') is not None)
                or not isinstance(response.get('response_sha256'),str) or len(response['response_sha256'])!=64
                or any(c not in '0123456789abcdef' for c in response['response_sha256'])):
                raise RuntimeError('remote termination receipt inconsistent')
            self.db.execute("UPDATE reservations SET status='completed' WHERE id=?",(rows[0][0],))
            return receipt
        finally: fcntl.flock(self.lock,fcntl.LOCK_UN)

    def finalize(self):
        fcntl.flock(self.lock,fcntl.LOCK_EX)
        try:
            elapsed,gpu=self.verify()
            self.db.execute("UPDATE meta SET value='1' WHERE key='finalized'")
            marker=self.db.execute("SELECT value FROM meta WHERE key='remote_gpu_unmeasured'").fetchone()
            return {'wall_seconds':elapsed,'gpu_process_wall_upper_seconds':gpu,'gpu_kernel_seconds':None,
                    'remote_gpu_unmeasured':marker is not None,'gpu_seconds':None,'remote_gpu_seconds':None,'total_gpu_seconds':None}
        finally: fcntl.flock(self.lock,fcntl.LOCK_UN)
