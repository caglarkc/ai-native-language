"""Owned supervisor CPU transport tests; no GPU, model, or verifier."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

P=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('owned_supervisor',P/'owned_supervisor.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)

class Tests(unittest.TestCase):
    def admission(self,root,seconds=4):
        active={'run_id':'r','lease_path':'lease','lease_sha256':'a'*64,'manifest_sha256':'b'*64,'runtime_root':root,'model_root':root,'predicted_bytes':1}
        safety=SimpleNamespace(check_lease=lambda *a:None)
        return {'profile':{'determinism':'cuda-deterministic-math-v1'},'request':{'active':active},'modules':{'safety':safety},'deadline_ns':time.monotonic_ns()+int(seconds*1e9)}
    def owner(self,root,code,seconds=4):
        proc=subprocess.Popen([sys.executable,'-u','-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,bufsize=0)
        os.set_blocking(proc.stdin.fileno(),False);os.set_blocking(proc.stdout.fileno(),False)
        return s._Owner(proc,self.admission(root,seconds),{'path':str(Path(root)/'receipt'),'release_sha256':'c'*64,'summary_sha256':'d'*64,'task_ids':[str(i) for i in range(40)]})
    def test_roundtrip_clean_reap(self):
        code="import json,sys\nfor l in sys.stdin:\n x=json.loads(l); print(json.dumps({'ok':True,'seq':x['seq'],'op':x['op'],'value':'PASS' if x['op']=='reply' else None}),flush=True)\n if x['op']=='finish': break"
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'egt09-check-only').mkdir(); (Path(d)/'egt09-check-only/r.custodian.json').write_text(json.dumps({'schema':1,'run':'r','release_sha256':'c'*64,'summary_release_sha256':'d'*64,'results':[{'task_id':str(i),'arm':arm,'status':'missing_or_failed'} for i in range(40) for arm in ('baseline','sft')]}))
            o=self.owner(d,code);self.assertIsNone(o.initial('1'));self.assertEqual(o.reply('1','baseline',0,trusted_reply_sha256='a'*64),'PASS');o.finish();o.close()
            self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'complete')
    def test_hang_idle_and_unrelated_process_survives(self):
        with tempfile.TemporaryDirectory() as d:
            untouched=Path(d)/'untouched';untouched.write_text('keep')
            sibling=subprocess.Popen([sys.executable,'-c','import time;time.sleep(10)'])
            try:
                o=self.owner(d,'import time;time.sleep(10)',.3)
                time.sleep(.8);self.assertIsNotNone(o.proc.poll());self.assertTrue(o.failed);o.close()
                self.assertIsNone(sibling.poll());self.assertEqual(untouched.read_text(),'keep')
                self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'failure')
            finally: sibling.terminate();sibling.wait()
    def test_invalid_and_oversize_response_fail(self):
        for response in ('not json', 'x'*100):
            with self.subTest(response=response[:8]), tempfile.TemporaryDirectory() as d:
                code='import sys;sys.stdin.readline();print('+repr(response)+',flush=True)'
                o=self.owner(d,code)
                with patch.object(s,'LIMIT',64), self.assertRaises(s.WorkerFailure): o.initial('1')
                o.close();self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'failure')
    def test_public_entry_uses_authenticated_supervisor(self):
        import trusted_entry as e
        admission={'schema':1}; sentinel=object()
        @__import__('contextlib').contextmanager
        def opened(got,request,args,root):
            self.assertEqual(got['custody_release_sha256'],'c'*64)
            self.assertEqual(request,{'active':{}})
            self.assertEqual(args['trusted_custody_sha'],'d'*64)
            yield sentinel
        with patch.object(e,'admit',return_value=admission),patch.object(e,'_validate_custody') as custody, \
             patch.object(e,'_stdlib_read',return_value={'release_sha256':'c'*64,'summary_sha256':'d'*64}), \
             patch.object(e,'_module',return_value=SimpleNamespace(open_owned=opened)):
            with e.open_check_batch({'active':{}},acceptance_path='x',trusted_acceptance_sha='a'*64,
                 trusted_inference_authorization_sha='b'*64,custody_path='c',trusted_custody_sha='d'*64,
                 release={},summary={},shot_rows=[]) as result:
                self.assertIs(result,sentinel);custody.assert_called_once()

    def test_fixed_worker_rejects_untyped_start(self):
        worker=subprocess.run([sys.executable,'-I',str(P/'owned_worker.py')],input=b'{"op":"shell","command":"anything"}\n',
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertNotEqual(worker.returncode,0);self.assertEqual(worker.stdout,b'')

    def test_stale_sequence_wrong_operation_and_empty_export_fail(self):
        with tempfile.TemporaryDirectory() as d:
            code="import json,sys; x=json.loads(sys.stdin.readline()); print(json.dumps({'ok':True,'seq':x['seq']-1,'op':x['op'],'value':None}),flush=True)"
            o=self.owner(d,code)
            with self.assertRaises(s.WorkerFailure): o.initial('1')
            o.close()
            self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'failure')
        with tempfile.TemporaryDirectory() as d:
            code="import json,sys\nfor l in sys.stdin:\n x=json.loads(l); print(json.dumps({'ok':True,'seq':x['seq'],'op':x['op'],'value':None}),flush=True)\n if x['op']=='finish': break"
            (Path(d)/'egt09-check-only').mkdir()
            (Path(d)/'egt09-check-only/r.custodian.json').write_text('{}')
            o=self.owner(d,code)
            with self.assertRaises(s.WorkerFailure): o.finish()
            o.close()
            self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'failure')

    def test_deadline_terminates_even_when_lease_scan_hangs(self):
        with tempfile.TemporaryDirectory() as d:
            o=self.owner(d,'import time; time.sleep(10)',.3)
            o.admission['modules']['safety'].check_lease=lambda *args:time.sleep(3)
            time.sleep(.8)
            self.assertIsNotNone(o.proc.poll())
            self.assertTrue(o.failed)
            o.close()
            self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'failure')

    def test_lease_return_after_deadline_fails(self):
        with tempfile.TemporaryDirectory() as d:
            o=self.owner(d,'import time; time.sleep(10)',.35)
            entered=threading.Event()
            release=threading.Event()
            o.admission['modules']['safety'].check_lease=lambda *args:(entered.set(),release.wait(3))
            errors=[]
            def scan():
                try: o._bounded_lease()
                except Exception as exc: errors.append(exc)
            t=threading.Thread(target=scan)
            t.start()
            self.assertTrue(entered.wait(1))
            time.sleep(.8)
            self.assertIsNotNone(o.proc.poll())
            release.set()
            t.join(2)
            self.assertTrue(errors)
            o.close()
            self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'failure')

    def test_group_descendant_terminated_and_sibling_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            marker=Path(d)/'childpid'
            code="import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(15)']); open("+repr(str(marker))+",'w').write(str(p.pid)); time.sleep(15)"
            sibling=subprocess.Popen([sys.executable,'-c','import time;time.sleep(15)'])
            o=self.owner(d,code,5)
            try:
                until=time.monotonic()+3
                while not marker.exists() and time.monotonic()<until: time.sleep(.02)
                self.assertTrue(marker.exists())
                descendant=int(marker.read_text())
                o._terminate()
                self.assertIsNone(sibling.poll())
                ps=subprocess.run(['/bin/ps','-o','stat=','-p',str(descendant)],capture_output=True,text=True,timeout=2)
                self.assertTrue(ps.returncode!=0 or not ps.stdout.strip() or ps.stdout.strip().startswith('Z'))
                o.close()
                self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'failure')
            finally:
                sibling.terminate()
                sibling.wait()

    def test_finish_cleans_descendant_before_reaping_leader(self):
        with tempfile.TemporaryDirectory() as d:
            marker=Path(d)/'childpid'
            export=Path(d)/'egt09-check-only/r.custodian.json'
            export.parent.mkdir()
            export.write_text(json.dumps({'schema':1,'run':'r','release_sha256':'c'*64,'summary_release_sha256':'d'*64,
                'results':[{'task_id':str(i),'arm':arm,'status':'missing_or_failed'} for i in range(40) for arm in ('baseline','sft')]}))
            code="import json,sys,subprocess; x=json.loads(sys.stdin.readline()); p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(15)']); open("+repr(str(marker))+",'w').write(str(p.pid)); print(json.dumps({'ok':True,'seq':x['seq'],'op':x['op'],'value':None}),flush=True)"
            sibling=subprocess.Popen([sys.executable,'-c','import time;time.sleep(15)'])
            o=self.owner(d,code,5)
            try:
                o.finish()
                descendant=int(marker.read_text())
                ps=subprocess.run(['/bin/ps','-o','stat=','-p',str(descendant)],capture_output=True,text=True,timeout=2)
                self.assertTrue(ps.returncode!=0 or not ps.stdout.strip() or ps.stdout.strip().startswith('Z'))
                self.assertIsNone(sibling.poll())
                o.close()
                self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'complete')
            finally:
                sibling.terminate()
                sibling.wait()

    def test_scan_failure_still_kills_owned_group(self):
        with tempfile.TemporaryDirectory() as d:
            sibling=subprocess.Popen([sys.executable,'-c','import time;time.sleep(15)'])
            owner=self.owner(d,'import time;time.sleep(15)',5)
            try:
                with patch.object(s.subprocess,'run',side_effect=OSError('ps unavailable')):
                    owner._terminate()
                    self.assertIsNotNone(owner.proc.returncode)
                    self.assertIsNone(sibling.poll())
                    owner.close()
                result=json.loads((Path(d)/'receipt').read_text())
                self.assertEqual(result['outcome'],'failure')
                self.assertFalse(result['reaped'])
                self.assertTrue(owner.uncertain)
            finally:
                sibling.terminate()
                sibling.wait()

    def test_fifo_export_fails_without_blocking(self):
        code="import json,sys; x=json.loads(sys.stdin.readline()); print(json.dumps({'ok':True,'seq':x['seq'],'op':x['op'],'value':None}),flush=True)"
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)/'egt09-check-only'
            directory.mkdir()
            os.mkfifo(directory/'r.custodian.json')
            owner=self.owner(d,code,4)
            start=time.monotonic()
            with self.assertRaises(s.WorkerFailure): owner.finish()
            self.assertLess(time.monotonic()-start,3)
            owner.close()
            self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'failure')

    def test_fixed_worker_authenticated_roundtrip(self):
        import hashlib
        import trusted_entry as entry
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            worker_dir=root/'experiments/egitim/egt09'
            worker_dir.mkdir(parents=True)
            worker=(P/'owned_worker.py').read_bytes()
            (worker_dir/'owned_worker.py').write_bytes(worker)
            self.assertEqual(hashlib.sha256((worker_dir/'owned_worker.py').read_bytes()).digest(),hashlib.sha256(worker).digest())
            acceptance=root/'acceptance'
            custody=root/'custody'
            acceptance.write_bytes(b'owned acceptance')
            custody.write_bytes(b'owned custody')
            acceptance_hash=hashlib.sha256(acceptance.read_bytes()).hexdigest()
            custody_hash=hashlib.sha256(custody.read_bytes()).hexdigest()
            fake_entry="""import contextlib,hashlib,json,os
from pathlib import Path
@contextlib.contextmanager
def _open_check_batch_child(request,**args):
    if any(k in os.environ for k in ('HF_TOKEN','AWS_SECRET_ACCESS_KEY','LD_PRELOAD','PYTHONPATH')): raise ValueError('environment')
    if os.environ.get('HF_HUB_OFFLINE')!='1' or os.environ.get('TRANSFORMERS_OFFLINE')!='1': raise ValueError('offline')
    for path,sha in ((args['acceptance_path'],args['trusted_acceptance_sha']),(args['custody_path'],args['trusted_custody_sha'])):
        if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=sha: raise ValueError('revalidation')
    if request['active']['run_id']!='r' or args['trusted_inference_authorization_sha']!='b'*64: raise ValueError('authority')
    class Batch:
        def initial(self,task_id):
            if task_id!='1': raise ValueError('task')
        def reply(self,task_id,arm,turn,*,trusted_reply_sha256):
            if (task_id,arm,turn,trusted_reply_sha256)!=('1','baseline',0,'e'*64): raise ValueError('reply')
            return 'FAIL'
        def repair(self,task_id,arm):
            if (task_id,arm)!=('1','baseline'): raise ValueError('repair')
        def finish(self):
            dest=Path(request['active']['runtime_root'])/'egt09-check-only'
            dest.mkdir()
            rows=[{'task_id':str(i),'arm':arm,'status':'missing_or_failed'} for i in range(40) for arm in ('baseline','sft')]
            (dest/'r.custodian.json').write_text(json.dumps({'schema':1,'run':'r','release_sha256':'c'*64,'summary_release_sha256':'d'*64,'results':rows}))
    yield Batch()
"""
            (worker_dir/'trusted_entry.py').write_text(fake_entry)
            admission=self.admission(str(root),8)
            admission['modules']['safety']._read_json=lambda *a:{'roots':{'environment':str(Path(sys.prefix).resolve()),'cache':str(root)}}
            request=admission['request']
            release={'tasks':[{'id':str(i)} for i in range(40)]}
            with patch.dict(os.environ,{'HF_TOKEN':'redacted','AWS_SECRET_ACCESS_KEY':'redacted','LD_PRELOAD':'redacted','PYTHONPATH':'redacted'}), \
                 patch.object(entry,'ROOT',root),patch.object(entry,'admit',return_value=admission), \
                 patch.object(entry,'_validate_custody'),patch.object(entry,'_stdlib_read',return_value={'release_sha256':'c'*64,'summary_sha256':'d'*64}), \
                 patch.object(entry,'_module',return_value=s):
                with entry.open_check_batch(request,acceptance_path=str(acceptance),trusted_acceptance_sha=acceptance_hash,
                     trusted_inference_authorization_sha='b'*64,custody_path=str(custody),trusted_custody_sha=custody_hash,
                     release=release,summary={},shot_rows=[]) as batch:
                    batch.initial('1')
                    self.assertEqual(batch.reply('1','baseline',0,trusted_reply_sha256='e'*64),'FAIL')
                    batch.repair('1','baseline')
                    batch.finish()
            receipt=json.loads((root/'r.egt09-owner-terminal.json').read_text())
            self.assertEqual(receipt['outcome'],'complete')
            self.assertTrue(receipt['reaped'])
            self.assertEqual(receipt['export_sha256'],hashlib.sha256((root/'egt09-check-only/r.custodian.json').read_bytes()).hexdigest())

    def test_real_entry_and_admission_with_cpu_fakes_in_fixed_worker(self):
        # Real production admission/custody and child context; model and safety
        # dependencies are CPU fakes, not live resource or custody acceptance.
        import hashlib
        import trusted_entry as entry
        from test_trusted_entry import Tests as TrustedFixture
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            f=TrustedFixture().fixture(d)
            f['lease']['roots']['cache']=d
            worker_dir=root/'experiments/egitim/egt09'
            worker_dir.mkdir(parents=True)
            (worker_dir/'owned_worker.py').write_bytes((P/'owned_worker.py').read_bytes())
            wrapper="""import sys
sys.path.insert(0, %r)
sys.path.insert(0, %r)
import builtins,contextlib,json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import test_trusted_entry as fixture
import trusted_entry as real
from test_batch_stage import action
from test_generator import Tensor,Tok
_original_mkdir=Path.mkdir
def mkdir(self,*a,**kw):
    kw['exist_ok']=True
    return _original_mkdir(self,*a,**kw)
with patch.object(Path,'mkdir',mkdir):
    data=fixture.Tests().fixture(%r)
data['lease']['roots']['cache']=%r
model=fixture.FakePEFT()
tok=Tok()
tok.decode=lambda *a,**k:json.dumps(action(data['release']['tasks'][0]))
weight=SimpleNamespace(dtype='bf16',shape=(1,),detach=lambda:SimpleNamespace(cpu=lambda:weight))
torch=SimpleNamespace(bfloat16='bf16',float32='fp32',tensor=lambda x,device:Tensor(x),inference_mode=contextlib.nullcontext,
    equal=lambda a,b:True,isfinite=lambda _:SimpleNamespace(all=lambda:SimpleNamespace(item=lambda:True)),cuda=SimpleNamespace(is_available=lambda:True,device_count=lambda:1,is_bf16_supported=lambda **k:True))
transformer=SimpleNamespace(AutoModelForCausalLM=SimpleNamespace(from_pretrained=Mock(return_value=fixture.MistralForCausalLM())))
peft=SimpleNamespace(PeftModel=SimpleNamespace(from_pretrained=Mock(return_value=model)),get_peft_model_state_dict=lambda *a,**k:{'adapter':weight})
safe=SimpleNamespace(load_file=lambda *a,**k:{'adapter':weight})
original_import=builtins.__import__
def fake_import(name,*args,**kwargs):
    return {'torch':torch,'transformers':transformer,'peft':peft,'safetensors.torch':safe}.get(name) or original_import(name,*args,**kwargs)
original_module=real._module
def load(relative,name):
    if relative.endswith('egt04_05/harness.py'): return SimpleNamespace(load_tokenizer=lambda _:tok)
    return original_module(relative,name)
@contextlib.contextmanager
def _open_check_batch_child(request,**args):
    with patch.object(real,'_modules',return_value=data['modules']),patch.object(real,'_module',side_effect=load),patch('builtins.__import__',side_effect=fake_import),patch.dict(sys.modules,{}):
        for name in ('paired','generator','file_handoff'): sys.modules.pop(name,None)
        with real._open_check_batch_child(request,**args) as batch:
            yield batch
""" % (str(P),str(P.parent/'egt08_runtime'),d,d)
            (worker_dir/'trusted_entry.py').write_text(wrapper)
            original=entry._module
            def load(relative,name):
                if relative.endswith('owned_supervisor.py'): return s
                return original(relative,name)
            with patch.object(entry,'ROOT',root),patch.object(entry,'_modules',return_value=f['modules']),patch.object(entry,'_module',side_effect=load),patch.dict(sys.modules,{}):
                for name in ('paired','generator','file_handoff'): sys.modules.pop(name,None)
                # admit validates the production source root, while only the
                # fixed synthetic worker files are staged under the test root.
                with patch.object(entry,'ROOT',Path(__file__).resolve().parents[3]):
                    admission=entry.admit(f['request'],acceptance_path=str(f['approval_path']),trusted_acceptance_sha=f['approval_sha'],trusted_inference_authorization_sha='c'*64)
                    entry._validate_custody(admission,str(f['custody_path']),f['custody_sha'],f['release'],f['summary'],f['rows'])
                # The parent wrapper repeats these real functions against the
                # production source root; the supervisor receives test worker root.
                real_admit=entry.admit
                real_custody=entry._validate_custody
                def admitted(*args,**kwargs):
                    with patch.object(entry,'ROOT',Path(__file__).resolve().parents[3]): return real_admit(*args,**kwargs)
                def custody(*args,**kwargs):
                    with patch.object(entry,'ROOT',Path(__file__).resolve().parents[3]): return real_custody(*args,**kwargs)
                with patch.object(entry,'admit',side_effect=admitted),patch.object(entry,'_validate_custody',side_effect=custody):
                    with entry.open_check_batch(f['request'],**TrustedFixture().kwargs(f)) as batch:
                        batch.initial('0')
                        batch.finish()
            receipt=json.loads((root/'r.egt09-owner-terminal.json').read_text())
            self.assertEqual(receipt['outcome'],'complete')
            self.assertEqual(receipt['export_sha256'],hashlib.sha256((root/'egt09-check-only/r.custodian.json').read_bytes()).hexdigest())

    def test_projection_fixed_worker_cpu_roundtrip(self):
        import file_handoff as fh
        import offline_handoff as offline
        from test_batch_stage import setup
        with tempfile.TemporaryDirectory() as d:
            ex,shots=setup(d);local=offline.LocalEnd(ex,shots)
            admission=self.admission(d,8);admission['request']['active']['run_id']='run';admission['identity']={'profile':'f'*64}
            proc=subprocess.Popen([sys.executable,'-I','-B',str(P/'owned_projection_fixture.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,bufsize=0)
            os.set_blocking(proc.stdin.fileno(),False);os.set_blocking(proc.stdout.fileno(),False)
            receipt={'path':str(Path(d)/'projection-terminal'),'scope_sha256':'a'*64}
            owner=s._ProjectionOwner(proc,admission,receipt)
            args={'acceptance_path':'x','trusted_acceptance_sha':'b'*64,'trusted_inference_authorization_sha':'c'*64,'scope':{},'trusted_scope_sha':'a'*64,'trusted_projection_source_sha':'d'*64}
            try:
                owner._exchange({'op':'start_projection','request':admission['request'],'args':args,'deadline_ns':admission['deadline_ns']})
                a=local.initial('0','baseline'); b=local.initial('0','sft');self.assertEqual(a['prompt'],b['prompt'])
                original_a=json.loads(json.dumps(a)); original_exchange=owner._exchange
                def mutate_project(message):
                    if message['op']=='project':a['secret']='should not cross'
                    return original_exchange(message)
                with patch.object(owner,'_exchange',side_effect=mutate_project):
                    result=owner.project(a,trusted_projection_sha256=fh.digest(original_a))
                self.assertEqual(result['projection_sha256'],fh.digest(original_a));a=original_a
                req=local.submit(a,result,trusted_result_sha256=fh.digest(result))
                result=owner.project(b,trusted_projection_sha256=fh.digest(b));other=local.submit(b,result,trusted_result_sha256=fh.digest(result))
                outcome={'schema':1,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'check':'FAIL','behavior':'NOT_RUN'}
                sha=local.prepare_checked_reply('0','baseline',0,outcome,trusted_outcome_sha256=fh.digest(outcome));local.reply('0','baseline',0,trusted_sha256=sha)
                repair,permit=local.repair('0','baseline');oldpermit=json.loads(json.dumps(permit))
                def mutate_permit(message):
                    if message['op']=='project':permit['secret']='should not cross'
                    return original_exchange(message)
                with patch.object(owner,'_exchange',side_effect=mutate_permit):
                    result=owner.project(repair,trusted_projection_sha256=fh.digest(repair),permit=permit,trusted_permit_sha256=fh.digest(oldpermit))
                req=local.submit(repair,result,trusted_result_sha256=fh.digest(result));self.assertEqual(req['turn'],1)
                def check_pass(request):
                    outcome={'schema':1,'request_sha256':fh.digest(request),'action_sha256':request['action_sha256'],'check':'PASS','behavior':'NOT_RUN'}
                    tid,arm,turn=request['task_id'],request['arm'],request['turn']
                    sha=local.prepare_checked_reply(tid,arm,turn,outcome,trusted_outcome_sha256=fh.digest(outcome));local.reply(tid,arm,turn,trusted_sha256=sha)
                check_pass(req);check_pass(other)
                for tid in list(ex.tasks)[1:]:
                    for arm in ('baseline','sft'):
                        p=local.initial(tid,arm);result=owner.project(p,trusted_projection_sha256=fh.digest(p))
                        request=local.submit(p,result,trusted_result_sha256=fh.digest(result));check_pass(request)
                rows=local.finish();self.assertEqual(len(rows),80);self.assertTrue(all(row['status']=='checked' for row in rows))
                owner.finish()
            finally:owner.close()
            receipt=json.loads(Path(d,'projection-terminal').read_text());self.assertEqual(receipt['outcome'],'closed');self.assertTrue(receipt['reaped']);self.assertEqual(receipt['result_count'],81)
            self.assertNotIn('release_sha256',receipt)

    def test_projection_rejects_foreign_extra_digest_and_duplicate(self):
        import file_handoff as fh
        import offline_handoff as offline
        from test_batch_stage import setup
        for mode in ('foreign','extra','digest','duplicate'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                ex,shots=setup(d);local=offline.LocalEnd(ex,shots);p=local.initial('0','baseline')
                admission=self.admission(d,5);admission['request']['active']['run_id']='run';admission['identity']={'profile':'f'*64}
                proc=subprocess.Popen([sys.executable,'-I','-B',str(P/'owned_projection_fixture.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,bufsize=0)
                os.set_blocking(proc.stdin.fileno(),False);os.set_blocking(proc.stdout.fileno(),False)
                owner=s._ProjectionOwner(proc,admission,{'path':str(Path(d)/'terminal'),'scope_sha256':'a'*64})
                args={'acceptance_path':'x','trusted_acceptance_sha':'b'*64,'trusted_inference_authorization_sha':'c'*64,'scope':{},'trusted_scope_sha':'a'*64,'trusted_projection_source_sha':'d'*64}
                try:
                    owner._exchange({'op':'start_projection','request':admission['request'],'args':args,'deadline_ns':admission['deadline_ns']})
                    if mode=='duplicate':owner.project(p,trusted_projection_sha256=fh.digest(p))
                    if mode=='foreign':p={**p,'run':'foreign'}
                    if mode=='extra':p={**p,'secret':'no'}
                    with self.assertRaises(s.WorkerFailure):owner.project(p,trusted_projection_sha256='0'*64 if mode=='digest' else fh.digest(p))
                finally:owner.close()
                self.assertEqual(json.loads(Path(d,'terminal').read_text())['outcome'],'failure')

    def test_projection_result_after_deadline_is_failure(self):
        import file_handoff as fh
        import offline_handoff as offline
        import paired
        from test_batch_stage import setup,action
        with tempfile.TemporaryDirectory() as d:
            ex,shots=setup(d);local=offline.LocalEnd(ex,shots);p=local.initial('0','baseline')
            admission=self.admission(d,5);admission['request']['active']['run_id']='run';admission['identity']={'profile':'f'*64}
            proc=subprocess.Popen([sys.executable,'-c','import time;time.sleep(10)'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,bufsize=0)
            owner=s._ProjectionOwner(proc,admission,{'path':str(Path(d)/'terminal'),'scope_sha256':'a'*64})
            manifest=paired.bridge_manifest(action(ex.tasks['0']),ex.tasks['0'])
            def late(_message):
                owner.deadline=0
                return {'schema':1,'projection_sha256':fh.digest(p),'manifest':manifest}
            try:
                with patch.object(owner,'_exchange',side_effect=late):
                    with self.assertRaises(s.WorkerFailure):owner.project(p,trusted_projection_sha256=fh.digest(p))
                self.assertEqual(owner.count,0)
            finally:owner.close()
            self.assertEqual(json.loads(Path(d,'terminal').read_text())['outcome'],'failure')

    def test_projection_public_entry_checks_scope_before_supervisor(self):
        import hashlib
        import trusted_entry as entry
        from test_trusted_entry import Tests as TrustedFixture
        with tempfile.TemporaryDirectory() as d:
            f=TrustedFixture().fixture(d)
            source=hashlib.sha256((entry.ROOT/'experiments/egitim/egt09/offline_handoff.py').read_bytes()).hexdigest()
            scope={'schema':1,'run':'r','profile_sha256':'f'*64,'lease_sha256':'5'*64,'authorization_sha256':'c'*64,'acceptance_sha256':f['approval_sha'],'projection_source_sha256':source}
            import file_handoff as fh
            args=dict(acceptance_path=str(f['approval_path']),trusted_acceptance_sha=f['approval_sha'],trusted_inference_authorization_sha='c'*64,scope=scope,trusted_scope_sha=fh.digest(scope),trusted_projection_source_sha=source)
            sentinel=object();called=[]
            @__import__('contextlib').contextmanager
            def launch(admission,request,wire,root):
                scope['run']='foreign';f['request']['active']['run_id']='foreign'
                called.append((json.loads(json.dumps(wire)),json.loads(json.dumps(request))));yield sentinel
            original=entry._module
            def module(path,name):
                if path.endswith('owned_supervisor.py'):return SimpleNamespace(open_owned_projection=launch)
                return original(path,name)
            with patch.object(entry,'_modules',return_value=f['modules']),patch.object(entry,'_module',side_effect=module):
                with entry.open_owned_projection(f['request'],**args) as owner:self.assertIs(owner,sentinel)
                scope['run']='r';f['request']['active']['run_id']='r'
                self.assertEqual(len(called),1);self.assertEqual(called[0][0]['scope'],scope);self.assertEqual(called[0][1]['active']['run_id'],'r')
                with self.assertRaises(ValueError):
                    with entry.open_owned_projection(f['request'],**{**args,'trusted_scope_sha':'0'*64}):pass
                self.assertEqual(len(called),1)

    def test_public_admission_failure_never_spawns(self):
        import trusted_entry as e
        with patch.object(e,'admit',side_effect=ValueError('approval')),patch('subprocess.Popen') as spawn:
            with self.assertRaises(ValueError):
                with e.open_check_batch({},acceptance_path='',trusted_acceptance_sha='',trusted_inference_authorization_sha='',custody_path='',trusted_custody_sha='',release={},summary={},shot_rows=[]): pass
            spawn.assert_not_called()

if __name__=='__main__': unittest.main()
