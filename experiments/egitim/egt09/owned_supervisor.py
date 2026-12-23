"""Fixed EGT-09 worker owner. Not an executor or verifier."""
import contextlib
import hashlib
import stat
import json
import os
import select
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

LIMIT=4*1024*1024

class WorkerFailure(RuntimeError): pass

class _Owner:
    def __init__(self, proc, admission, receipt):
        self.proc=proc; self.admission=admission; self.receipt=receipt
        self.deadline=admission['deadline_ns']; self.lock=threading.Lock()
        self.stop=threading.Event(); self.failed=False; self.finished=False; self.uncertain=False; self.export_sha256=None
        self.thread=threading.Thread(target=self._watch,daemon=True); self.thread.start()
    def _lease(self):
        a=self.admission['request']['active']; s=self.admission['modules']['safety']
        if time.monotonic_ns()>=self.deadline: raise WorkerFailure('deadline')
        s.check_lease(a['lease_path'],a['lease_sha256'],a['run_id'],a['manifest_sha256'],a['runtime_root'],a['model_root'],1,a['predicted_bytes'])
    def _terminate(self):
        with self.lock:
            self.failed=True
            if self.proc.poll() is None:
                try: os.killpg(self.proc.pid,signal.SIGTERM)
                except ProcessLookupError: pass
                try: self.proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try: os.killpg(self.proc.pid,signal.SIGKILL)
                    except ProcessLookupError: pass
                    try: self.proc.wait(timeout=2)
                    except subprocess.TimeoutExpired: self.uncertain=True
    def _watch(self):
        while not self.stop.wait(1):
            try: self._lease()
            except Exception:
                self._terminate(); return
    def _io(self, fd, data=None):
        if data is not None:
            view=memoryview(data)
            while view:
                if time.monotonic_ns()>=self.deadline: raise WorkerFailure('deadline')
                if self.failed or self.proc.poll() is not None: raise WorkerFailure('worker stopped')
                if not select.select([], [fd], [], min(.1,max(0,(self.deadline-time.monotonic_ns())/1e9)))[1]: continue
                try: n=os.write(fd,view)
                except BlockingIOError: continue
                if n<=0: raise WorkerFailure('write')
                view=view[n:]
            return
        buf=bytearray()
        while len(buf)<=LIMIT:
            if time.monotonic_ns()>=self.deadline: raise WorkerFailure('deadline')
            if self.failed: raise WorkerFailure('worker stopped')
            if not select.select([fd], [], [], min(.1,max(0,(self.deadline-time.monotonic_ns())/1e9)))[0]: continue
            try: chunk=os.read(fd,min(65536,LIMIT+1-len(buf)))
            except BlockingIOError: continue
            if not chunk: raise WorkerFailure('incomplete reply')
            buf.extend(chunk)
            if b'\n' in buf:
                if not buf.endswith(b'\n') or buf.count(b'\n')!=1: raise WorkerFailure('extra frame')
                try:
                    def unique(pairs):
                        d={}
                        for k,v in pairs:
                            if k in d: raise ValueError('duplicate')
                            d[k]=v
                        return d
                    return json.loads(buf[:-1],object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
                except Exception: raise WorkerFailure('invalid reply') from None
        raise WorkerFailure('oversize reply')
    def _exchange(self, message):
        try:
            self._lease()
            raw=json.dumps(message,separators=(',',':'),allow_nan=False).encode()+b'\n'
            if len(raw)>LIMIT: raise WorkerFailure('oversize request')
            self._io(self.proc.stdin.fileno(),raw)
            response=self._io(self.proc.stdout.fileno())
            if not isinstance(response,dict) or set(response)!={'ok','value'} or response['ok'] is not True: raise WorkerFailure('worker rejected request')
            self._lease()
            return response['value']
        except Exception:
            self._terminate(); raise WorkerFailure('worker operation failed') from None
    def initial(self,task_id): return self._exchange({'op':'initial','task_id':task_id})
    def reply(self,task_id,arm,turn,*,trusted_reply_sha256): return self._exchange({'op':'reply','task_id':task_id,'arm':arm,'turn':turn,'sha256':trusted_reply_sha256})
    def repair(self,task_id,arm): return self._exchange({'op':'repair','task_id':task_id,'arm':arm})
    def finish(self):
        value=self._exchange({'op':'finish'})
        if value is not None: self._terminate(); raise WorkerFailure('finish response')
        self.proc.stdin.close()
        try: self.proc.wait(timeout=max(0,(self.deadline-time.monotonic_ns())/1e9))
        except subprocess.TimeoutExpired: self._terminate(); raise WorkerFailure('finish timeout') from None
        self._lease()
        if self.failed or self.proc.returncode!=0 or self.proc.stdout.read(1)!=b'':
            self._terminate(); raise WorkerFailure('worker exit')
        a=self.admission['request']['active']
        path=Path(a['runtime_root'])/'egt09-check-only'/(a['run_id']+'.custodian.json')
        fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
        with os.fdopen(fd,'rb') as stream:
            st=os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_mode&0o022 or st.st_size>80*(262144+1)+1024:
                raise WorkerFailure('unsafe export')
            digest=hashlib.sha256()
            while True:
                chunk=stream.read(65536)
                if not chunk: break
                digest.update(chunk)
        self._lease()
        if self.failed: raise WorkerFailure('expired export')
        self.export_sha256=digest.hexdigest(); self.finished=True
    def close(self):
        if not self.finished: self._terminate()
        self.stop.set(); self.thread.join(timeout=3)
        if self.thread.is_alive(): self.failed=True; self.uncertain=True
        if self.proc.poll() is None: self._terminate()
        for f in (self.proc.stdin,self.proc.stdout):
            if f and not f.closed: f.close()
        a=self.admission['request']['active']
        result={'schema':1,'run_id':a['run_id'],'lease_sha256':a['lease_sha256'],
                'release_sha256':self.receipt['release_sha256'],'export_sha256':self.export_sha256,'outcome':'complete' if self.finished and not self.failed else 'failure',
                'reaped':self.proc.returncode is not None and not self.uncertain,'returncode':self.proc.returncode}
        fd=os.open(self.receipt['path'],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:
            json.dump(result,f,sort_keys=True,separators=(',',':')); f.flush(); os.fsync(f.fileno())

@contextlib.contextmanager
def open_owned(admission,request,args,root):
    a=request['active']; directory=Path(a['runtime_root'])
    receipt={'path':str(directory/(a['run_id']+'.egt09-owner-terminal.json')),
             'release_sha256':admission['custody_release_sha256']}
    # A durable exclusive claim prevents replay even when startup fails.
    claim=directory/(a['run_id']+'.egt09-owner.claim')
    fd=os.open(claim,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
    lease=admission['modules']['safety']._read_json(a['lease_path'],a['lease_sha256'])
    environment=Path(lease['roots']['environment'])
    if Path(sys.prefix).resolve()!=environment: raise WorkerFailure('environment root')
    env={'PATH':str(environment/'bin')+':/usr/bin:/bin','HOME':str(directory),
         'VIRTUAL_ENV':str(environment),'LANG':'C.UTF-8','CUBLAS_WORKSPACE_CONFIG':':4096:8',
         'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','PYTHONDONTWRITEBYTECODE':'1'}
    if 'CUDA_VISIBLE_DEVICES' in os.environ: env['CUDA_VISIBLE_DEVICES']=os.environ['CUDA_VISIBLE_DEVICES']
    try:
        proc=subprocess.Popen([sys.executable,'-I',str(root/'experiments/egitim/egt09/owned_worker.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,env=env,bufsize=0)
    except Exception:
        result={'schema':1,'run_id':a['run_id'],'lease_sha256':a['lease_sha256'],
                'release_sha256':receipt['release_sha256'],'export_sha256':None,
                'outcome':'failure','reaped':False,'returncode':None}
        fd=os.open(receipt['path'],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream:
            json.dump(result,stream,sort_keys=True,separators=(',',':'));stream.flush();os.fsync(stream.fileno())
        raise WorkerFailure('worker startup') from None
    os.set_blocking(proc.stdin.fileno(),False); os.set_blocking(proc.stdout.fileno(),False)
    owner=_Owner(proc,admission,receipt)
    try:
        owner._exchange({'op':'start','request':request,'args':args,'deadline_ns':admission['deadline_ns']})
        yield owner
    finally: owner.close()
