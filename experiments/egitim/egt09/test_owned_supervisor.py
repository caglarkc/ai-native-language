"""Owned supervisor CPU transport tests; no GPU, model, or verifier."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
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
        return {'request':{'active':active},'modules':{'safety':safety},'deadline_ns':time.monotonic_ns()+int(seconds*1e9)}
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

    def test_public_admission_failure_never_spawns(self):
        import trusted_entry as e
        with patch.object(e,'admit',side_effect=ValueError('approval')),patch('subprocess.Popen') as spawn:
            with self.assertRaises(ValueError):
                with e.open_check_batch({},acceptance_path='',trusted_acceptance_sha='',trusted_inference_authorization_sha='',custody_path='',trusted_custody_sha='',release={},summary={},shot_rows=[]): pass
            spawn.assert_not_called()

if __name__=='__main__': unittest.main()
