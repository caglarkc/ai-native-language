"""Fixed EGT-09 worker owner. Not an executor or verifier."""
import contextlib
import hashlib
import importlib.util
import stat
import json
import os
import re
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
        self.deadline=admission['deadline_ns']; self.lock=threading.Lock(); self.sequence=-1
        self.stop=threading.Event(); self.failed=False; self.finished=False; self.uncertain=False; self.export_sha256=None
        self.thread=threading.Thread(target=self._watch,daemon=True); self.thread.start()
        self.timer=threading.Thread(target=self._deadline_watch,daemon=True); self.timer.start()
    def _lease(self):
        a=self.admission['request']['active']; s=self.admission['modules']['safety']
        if time.monotonic_ns()>=self.deadline: raise WorkerFailure('deadline')
        s.check_lease(a['lease_path'],a['lease_sha256'],a['run_id'],a['manifest_sha256'],a['runtime_root'],a['model_root'],1,a['predicted_bytes'])
        if self.failed or time.monotonic_ns()>=self.deadline: raise WorkerFailure('deadline')
    def _exit_observed(self):
        if self.proc.returncode is not None:
            return True
        return os.waitid(os.P_PID,self.proc.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT) is not None

    def _live_group_members(self):
        try:
            snapshot=subprocess.run(['/bin/ps','-axo','pid=,pgid=,stat=,uid='],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=1,check=True,text=True,env={'PATH':'/usr/bin:/bin','LC_ALL':'C'}).stdout
            members=[]
            for line in snapshot.splitlines():
                pid,pgid,state,uid=line.split()
                if int(pgid)==self.proc.pid and not state.startswith('Z'):
                    members.append((int(pid),int(uid)))
            return members
        except (OSError,subprocess.SubprocessError,ValueError):
            self.uncertain=True
            raise WorkerFailure('group inspection') from None

    def _signal_owned_group(self, sig):
        # The leader remains our unreaped child, pinning PID and PGID.
        if self.proc.returncode is not None:
            raise WorkerFailure('group identity no longer pinned')
        try:
            os.killpg(self.proc.pid,sig)
        except ProcessLookupError:
            pass
        except PermissionError:
            # Darwin can report EPERM for an exclusively zombie group.
            if self._live_group_members():
                self.uncertain=True
                raise WorkerFailure('group signal denied') from None
        except OSError:
            self.uncertain=True
            raise WorkerFailure('group signal failed') from None

    def _signal_pair(self):
        for sig in (signal.SIGTERM,signal.SIGKILL):
            try:
                self._signal_owned_group(sig)
            except WorkerFailure:
                # Attempt KILL even when TERM or its confirmation failed.
                self.uncertain=True

    def _verify_group_stopped(self):
        until=time.monotonic()+2
        while True:
            members=self._live_group_members()
            if not members:
                return
            if any(uid!=os.getuid() for _,uid in members):
                self.uncertain=True
                raise WorkerFailure('foreign group member')
            if time.monotonic()>=until:
                self.uncertain=True
                raise WorkerFailure('group cleanup')
            time.sleep(.02)

    def _terminate(self):
        if not self.lock.acquire(timeout=5):
            self.failed=True
            self.uncertain=True
            return
        try:
            self.failed=True
            if self.proc.returncode is None:
                self._signal_pair()
                try:
                    self._verify_group_stopped()
                except WorkerFailure:
                    self.uncertain=True
                try:
                    self.proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.uncertain=True
        finally:
            self.lock.release()

    def _clean_group_and_reap(self):
        with self.lock:
            if self.failed or self.proc.returncode is not None or not self._exit_observed():
                raise WorkerFailure('worker completion unavailable')
            # Signal while WNOWAIT keeps the exited leader and its identity pinned.
            self._signal_pair()
            try:
                self._verify_group_stopped()
            except WorkerFailure:
                self.uncertain=True
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.uncertain=True
                raise WorkerFailure('worker reap') from None
            if self.uncertain:
                raise WorkerFailure('group cleanup unconfirmed')

    def _deadline_watch(self):
        if not self.stop.wait(max(0,(self.deadline-time.monotonic_ns())/1e9)): self._terminate()
    def _bounded_lease(self):
        done=threading.Event(); errors=[]
        def scan():
            try: self._lease()
            except Exception as exc: errors.append(exc)
            finally: done.set()
        threading.Thread(target=scan,daemon=True).start()
        if not done.wait(min(30,max(0,(self.deadline-time.monotonic_ns())/1e9))) or errors or self.failed or time.monotonic_ns()>=self.deadline:
            raise WorkerFailure("lease unavailable")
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
                if self.failed or self._exit_observed(): raise WorkerFailure('worker stopped')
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
            self._bounded_lease()
            self.sequence+=1; message=dict(message,seq=self.sequence)
            raw=json.dumps(message,separators=(',',':'),allow_nan=False).encode()+b'\n'
            if len(raw)>LIMIT: raise WorkerFailure('oversize request')
            self._io(self.proc.stdin.fileno(),raw)
            response=self._io(self.proc.stdout.fileno())
            if not isinstance(response,dict) or set(response)!={'ok','seq','op','value'} or response['ok'] is not True or type(response['seq']) is not int or response['seq']!=self.sequence or response['op']!=message['op']: raise WorkerFailure('worker rejected request')
            value=response['value']
            self._validate_value(message,value)
            self._bounded_lease()
            return value
        except Exception:
            self._terminate(); raise WorkerFailure('worker operation failed') from None
    def _validate_value(self,message,value):
        if (message['op']=='reply' and value not in ('PASS','FAIL','INVALID')) or (message['op']!='reply' and value is not None): raise WorkerFailure('response value')
    def _task(self,task_id):
        if not isinstance(task_id,str) or task_id not in self.receipt['task_ids']: raise WorkerFailure('task')
    def initial(self,task_id):
        self._task(task_id); return self._exchange({'op':'initial','task_id':task_id})
    def reply(self,task_id,arm,turn,*,trusted_reply_sha256):
        self._task(task_id)
        if arm not in ('baseline','sft') or type(turn) is not int or turn not in (0,1) or not isinstance(trusted_reply_sha256,str) or not re.fullmatch('[0-9a-f]{64}',trusted_reply_sha256): raise WorkerFailure('reply scope')
        return self._exchange({'op':'reply','task_id':task_id,'arm':arm,'turn':turn,'sha256':trusted_reply_sha256})
    def repair(self,task_id,arm):
        self._task(task_id)
        if arm not in ('baseline','sft'): raise WorkerFailure('arm')
        return self._exchange({'op':'repair','task_id':task_id,'arm':arm})
    def finish(self):
        value=self._exchange({'op':'finish'})
        if value is not None: self._terminate(); raise WorkerFailure('finish response')
        self.proc.stdin.close()
        while not self._exit_observed():
            if self.failed or time.monotonic_ns()>=self.deadline: raise WorkerFailure('finish timeout')
            time.sleep(.01)
        self._clean_group_and_reap()
        self._bounded_lease()
        if self.failed or self.proc.returncode!=0 or self.proc.stdout.read(1)!=b'':
            self._terminate(); raise WorkerFailure('worker exit')
        a=self.admission['request']['active']
        path=Path(a['runtime_root'])/'egt09-check-only'/(a['run_id']+'.custodian.json')
        fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|getattr(os,'O_NOFOLLOW',0))
        with os.fdopen(fd,'rb') as stream:
            st=os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_mode&0o022 or st.st_size>80*(262144+1)+1024:
                raise WorkerFailure('unsafe export')
            data=stream.read(80*(262144+1)+1025)
            if len(data)>80*(262144+1)+1024: raise WorkerFailure('export size')
            digest=hashlib.sha256(data)
            def unique(pairs):
                result={}
                for key,value in pairs:
                    if key in result: raise ValueError('duplicate')
                    result[key]=value
                return result
            try:
                doc=json.loads(data,object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
                expected={'schema','run','release_sha256','summary_release_sha256','results'}
                if set(doc)!=expected or type(doc['schema']) is not int or doc['schema']!=1 or doc['run']!=a['run_id'] or doc['release_sha256']!=self.receipt['release_sha256'] or doc['summary_release_sha256']!=self.receipt['summary_sha256']:
                    raise ValueError('export binding')
                rows=doc['results']
                if not isinstance(rows,list) or len(rows)!=80: raise ValueError('export count')
                pairs=set()
                for row in rows:
                    if not isinstance(row,dict) or row.get('status') not in ('checked','missing_or_failed'): raise ValueError('row')
                    keys={'task_id','arm','status'} | ({'request'} if row['status']=='checked' else set())
                    if set(row)!=keys or row['task_id'] not in self.receipt['task_ids'] or row['arm'] not in ('baseline','sft'): raise ValueError('scope')
                    pair=(row['task_id'],row['arm'])
                    if pair in pairs: raise ValueError('duplicate row')
                    pairs.add(pair)
                    if row['status']=='checked':
                        req=row['request']
                        if not isinstance(req,dict) or set(req)!={'schema','release_sha256','run','summary_release_sha256','task_id','arm','turn','action_sha256','action'} or type(req.get('schema')) is not int or req['schema']!=1 or type(req.get('turn')) is not int or req['turn'] not in (0,1) or not isinstance(req.get('action_sha256'),str) or not re.fullmatch('[0-9a-f]{64}',req['action_sha256']) or req.get('task_id')!=row['task_id'] or req.get('arm')!=row['arm'] or req.get('run')!=a['run_id'] or req.get('release_sha256')!=self.receipt['release_sha256'] or req.get('summary_release_sha256')!=self.receipt['summary_sha256']: raise ValueError('request binding')
                        action=json.dumps(req['action'],sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
                        if hashlib.sha256(action).hexdigest()!=req['action_sha256']: raise ValueError('action digest')
                if len(pairs)!=80: raise ValueError('coverage')
            except Exception: raise WorkerFailure('invalid export') from None
        self._bounded_lease()
        with self.lock:
            if self.failed or time.monotonic_ns()>=self.deadline: raise WorkerFailure('expired export')
            self.export_sha256=digest.hexdigest()
            self.finished=True
    def close(self):
        if not self.finished: self._terminate()
        self.stop.set(); self.thread.join(timeout=3); self.timer.join(timeout=3)
        if self.thread.is_alive() or self.timer.is_alive(): self.failed=True; self.uncertain=True
        if self.proc.returncode is None: self._terminate()
        if time.monotonic_ns()>=self.deadline: self.failed=True
        for f in (self.proc.stdin,self.proc.stdout):
            if f and not f.closed: f.close()
        a=self.admission['request']['active']
        result={'schema':1,'run_id':a['run_id'],'lease_sha256':a['lease_sha256'],
                'release_sha256':self.receipt['release_sha256'],'summary_release_sha256':self.receipt['summary_sha256'],'export_sha256':self.export_sha256,'outcome':'complete' if self.finished and not self.failed else 'failure',
                'reaped':self.proc.returncode is not None and not self.uncertain,'returncode':self.proc.returncode}
        fd=os.open(self.receipt['path'],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:
            json.dump(result,f,sort_keys=True,separators=(',',':')); f.flush(); os.fsync(f.fileno())

def _snapshot(value):
    raw=json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    if len(raw)>262144:raise ValueError('input bound')
    def unique(items):
        d={}
        for key,item in items:
            if key in d:raise ValueError('duplicate')
            d[key]=item
        return d
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('constant')))

def _projection_inputs(projection, projection_sha, permit, permit_sha, run):
    if (not isinstance(projection,dict) or set(projection)!={'schema','run','task_id','arm','turn','prompt'} or
        type(projection['schema']) is not int or projection['schema']!=1 or projection['run']!=run or
        not isinstance(projection['task_id'],str) or not re.fullmatch('[A-Za-z0-9_-]{1,80}',projection['task_id']) or
        projection['arm'] not in ('baseline','sft') or type(projection['turn']) is not int or projection['turn'] not in (0,1) or
        not isinstance(projection['prompt'],str) or not isinstance(projection_sha,str) or not re.fullmatch('[0-9a-f]{64}',projection_sha)):
        raise ValueError('projection')
    canonical=lambda value:json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
    if hashlib.sha256(canonical(projection)).hexdigest()!=projection_sha: raise ValueError('digest')
    prompt=projection['prompt']
    if projection['turn']==1:
        if not prompt.endswith('\ncargo check failed'): raise ValueError('repair')
        prompt=prompt[:-len('\ncargo check failed')]
    def unique(items):
        d={}
        for k,v in items:
            if k in d: raise ValueError('duplicate')
            d[k]=v
        return d
    doc=json.loads(prompt,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('constant')))
    if not isinstance(doc,dict) or set(doc)!={'schema','task','train_examples'} or doc['schema']!='rust-action-v1' or canonical(doc).decode()!=prompt: raise ValueError('prompt')
    shots=doc['train_examples']
    if not isinstance(shots,list) or len(shots)!=2 or any(not isinstance(r,list) or len(r)!=4 or any(not isinstance(v,str) or not v for v in r) for r in shots) or shots[0][0]==shots[1][0]:raise ValueError('shots')
    path=Path(__file__).resolve().parent/'paired.py'
    spec=importlib.util.spec_from_file_location('egt09_projection_paired',path);paired=importlib.util.module_from_spec(spec);spec.loader.exec_module(paired)
    paired.validate_task(doc['task'])
    if doc['task']['id']!=projection['task_id']:raise ValueError('task')
    if projection['turn']==0:
        if permit is not None or permit_sha is not None:raise ValueError('permit')
    else:
        keys={'schema','run','task_id','arm','turn','projection_sha256','manifest_sha256','status'}
        if (not isinstance(permit,dict) or set(permit)!=keys or type(permit['schema']) is not int or permit['schema']!=1 or
            type(permit['turn']) is not int or permit['turn']!=0 or permit['run']!=run or permit['task_id']!=projection['task_id'] or
            permit['arm']!=projection['arm'] or permit['status']!='FAIL' or
            any(not isinstance(permit[k],str) or not re.fullmatch('[0-9a-f]{64}',permit[k]) for k in ('projection_sha256','manifest_sha256')) or
            not isinstance(permit_sha,str) or hashlib.sha256(canonical(permit)).hexdigest()!=permit_sha):raise ValueError('permit')
    return doc['task'],paired

class _ProjectionOwner(_Owner):
    def __init__(self,proc,admission,receipt):
        super().__init__(proc,admission,receipt)
        self.transcript=hashlib.sha256()
        self.count=0
    def _validate_value(self,message,value):
        if message['op']!='project':
            if value is not None: raise WorkerFailure('response value')
            return
        if (not isinstance(value,dict) or set(value)!={'schema','projection_sha256','manifest'} or
            type(value['schema']) is not int or value['schema']!=1 or value['projection_sha256']!=message['projection_sha256'] or
            not isinstance(value['manifest'],dict)):
            raise WorkerFailure('projection response')
    def project(self,projection,*,trusted_projection_sha256,permit=None,trusted_permit_sha256=None):
        try:
            projection=_snapshot(projection)
            permit=_snapshot(permit)
            task,paired=_projection_inputs(projection,trusted_projection_sha256,permit,trusted_permit_sha256,self.admission['request']['active']['run_id'])
        except Exception:
            self._terminate();raise WorkerFailure('projection scope') from None
        message={'op':'project','projection':projection,'projection_sha256':trusted_projection_sha256,
                 'permit':permit,'permit_sha256':trusted_permit_sha256}
        value=self._exchange(message)
        try:
            manifest=value['manifest']
            action=json.loads(json.dumps(manifest))
            if not isinstance(action,dict) or not isinstance(action.get('operations'),list) or len(action['operations'])!=1 or not isinstance(action['operations'][0],dict) or 'kind' in action['operations'][0]:raise ValueError('manifest')
            action['operations'][0]['kind']=task['kind']
            if paired.bridge_manifest(action,task)!=manifest:raise ValueError('manifest binding')
            source=(Path(__file__).resolve().parents[3]/'scripts/egt18/manifest.py').read_bytes()
            if hashlib.sha256(source).hexdigest()!='3e6a511904ad2d737a03410d7201decad636eae25ed377ab4af244bd05aaa2a4':raise ValueError('manifest pin')
            namespace={};exec(compile(source,'fixed egt18 manifest','exec'),namespace)
            namespace['apply_manifest'](json.dumps(manifest,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode(),task['before'].encode(),task['id'],task['revision'])
        except Exception:
            self._terminate();raise WorkerFailure('invalid projection result') from None
        record={'projection_sha256':trusted_projection_sha256,'result_sha256':hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()}
        with self.lock:
            expired=self.failed or time.monotonic_ns()>=self.deadline
            if not expired:
                self.transcript.update(json.dumps(record,sort_keys=True,separators=(',',':')).encode()+b'\n')
                self.count+=1
        if expired:
            self._terminate();raise WorkerFailure('projection expired')
        return value
    def finish(self):
        self._exchange({'op':'finish_projection'})
        self.proc.stdin.close()
        while not self._exit_observed():
            if self.failed or time.monotonic_ns()>=self.deadline: raise WorkerFailure('finish timeout')
            time.sleep(.01)
        self._clean_group_and_reap();self._bounded_lease()
        if self.failed or self.proc.returncode!=0 or self.proc.stdout.read(1)!=b'':
            self._terminate();raise WorkerFailure('worker exit')
        with self.lock:
            if self.failed or time.monotonic_ns()>=self.deadline: raise WorkerFailure('expired')
            self.finished=True
    def close(self):
        if not self.finished:self._terminate()
        self.stop.set();self.thread.join(timeout=3);self.timer.join(timeout=3)
        if self.thread.is_alive() or self.timer.is_alive():self.failed=True;self.uncertain=True
        if self.proc.returncode is None:self._terminate()
        if time.monotonic_ns()>=self.deadline:self.failed=True
        for f in (self.proc.stdin,self.proc.stdout):
            if f and not f.closed:f.close()
        a=self.admission['request']['active']
        result={'schema':1,'run_id':a['run_id'],'lease_sha256':a['lease_sha256'],
                'scope_sha256':self.receipt['scope_sha256'],'profile_sha256':self.admission['identity']['profile'],'transcript_sha256':self.transcript.hexdigest(),'result_count':self.count,
                'outcome':'closed' if self.finished and not self.failed else 'failure',
                'reaped':self.proc.returncode is not None and not self.uncertain,'returncode':self.proc.returncode}
        fd=os.open(self.receipt['path'],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:
            json.dump(result,f,sort_keys=True,separators=(',',':'));f.flush();os.fsync(f.fileno())

class _ProjectionFacade:
    __slots__=('__owner',)
    def __init__(self,owner): self.__owner=owner
    def project(self,projection,*,trusted_projection_sha256,permit=None,trusted_permit_sha256=None):
        return self.__owner.project(projection,trusted_projection_sha256=trusted_projection_sha256,permit=permit,trusted_permit_sha256=trusted_permit_sha256)
    def finish(self): return self.__owner.finish()

@contextlib.contextmanager
def _open_owned(admission,request,args,root,projection):
    a=request['active']; directory=Path(a['runtime_root'])
    if projection and (not isinstance(args,dict) or set(args)!={'acceptance_path','trusted_acceptance_sha','trusted_inference_authorization_sha','scope','trusted_scope_sha','trusted_projection_source_sha'}): raise WorkerFailure('projection args')
    receipt=({'path':str(directory/(a['run_id']+'.egt09-projection-terminal.json')),'scope_sha256':args['trusted_scope_sha']} if projection else
             {'path':str(directory/(a['run_id']+'.egt09-owner-terminal.json')), 'release_sha256':admission['custody_release_sha256'], 'summary_sha256':admission['custody_summary_sha256'], 'task_ids':[row['id'] for row in args['release']['tasks']]})
    # A durable exclusive claim prevents replay even when startup fails.
    claim=directory/(a['run_id']+'.egt09-owner.claim')
    fd=os.open(claim,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    proc=None
    owner=None
    try:
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        directory_fd=os.open(directory,os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        lease=admission['modules']['safety']._read_json(a['lease_path'],a['lease_sha256'])
        environment=Path(lease['roots']['environment'])
        if Path(sys.prefix).resolve()!=environment: raise WorkerFailure('environment root')
        if admission['profile'].get('determinism')!='cuda-deterministic-math-v1': raise WorkerFailure('profile')
        env={'PATH':str(environment/'bin')+':/usr/bin:/bin','HOME':str(directory),
             'VIRTUAL_ENV':str(environment),'LANG':'C.UTF-8','CUBLAS_WORKSPACE_CONFIG':':4096:8',
             'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1'}
        cache=lease['roots']['cache']
        for key in ('HF_HOME','PIP_CACHE_DIR','XDG_CACHE_HOME','TORCH_HOME','TMPDIR'):
            env[key]=cache
        driver=Path('/usr/lib64-nvidia')
        if driver.exists():
            resolved=driver.resolve(strict=True)
            st=resolved.stat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid!=0 or st.st_mode&0o022: raise WorkerFailure('driver directory')
            env['LD_LIBRARY_PATH']=str(resolved)
        if 'CUDA_VISIBLE_DEVICES' in os.environ: env['CUDA_VISIBLE_DEVICES']=os.environ['CUDA_VISIBLE_DEVICES']
        if time.monotonic_ns()>=admission['deadline_ns']: raise WorkerFailure('deadline')
        proc=subprocess.Popen([sys.executable,'-I','-B',str(root/'experiments/egitim/egt09/owned_worker.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,env=env,bufsize=0)
        owner=(_ProjectionOwner if projection else _Owner)(proc,admission,receipt)
        os.set_blocking(proc.stdin.fileno(),False)
        os.set_blocking(proc.stdout.fileno(),False)
        owner._exchange({'op':'start_projection' if projection else 'start','request':request,'args':args,'deadline_ns':admission['deadline_ns']})
        try:
            yield _ProjectionFacade(owner) if projection else owner
        except BaseException:
            owner.failed=True
            raise
    finally:
        if owner is not None:
            owner.close()
        else:
            if proc is not None:
                try: os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                try: proc.wait(timeout=2)
                except subprocess.TimeoutExpired: pass
                for stream in (proc.stdin,proc.stdout):
                    if stream: stream.close()
            if projection:
                result={'schema':1,'run_id':a['run_id'],'lease_sha256':a['lease_sha256'],'scope_sha256':receipt['scope_sha256'],'profile_sha256':admission['identity']['profile'],'transcript_sha256':None,'result_count':0,'outcome':'failure','reaped':proc is not None and proc.returncode is not None,'returncode':proc.returncode if proc else None}
            else:
                result={'schema':1,'run_id':a['run_id'],'lease_sha256':a['lease_sha256'],
                    'release_sha256':receipt['release_sha256'],'summary_release_sha256':receipt['summary_sha256'],
                    'export_sha256':None,'outcome':'failure',
                    'reaped':proc is not None and proc.returncode is not None,
                    'returncode':proc.returncode if proc else None}
            fd=os.open(receipt['path'],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as stream:
                json.dump(result,stream,sort_keys=True,separators=(',',':'))
                stream.flush()
                os.fsync(stream.fileno())


def open_owned(admission,request,args,root):
    return _open_owned(admission,request,args,root,False)

def open_owned_projection(admission,request,args,root):
    return _open_owned(admission,request,args,root,True)
