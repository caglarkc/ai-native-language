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
        return s._Owner(proc,self.admission(root,seconds),{'path':str(Path(root)/'receipt'),'release_sha256':'c'*64})
    def test_roundtrip_clean_reap(self):
        code="import json,sys\nfor l in sys.stdin:\n x=json.loads(l); print(json.dumps({'ok':True,'value':'PASS' if x['op']=='reply' else None}),flush=True)\n if x['op']=='finish': break"
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'egt09-check-only').mkdir(); (Path(d)/'egt09-check-only/r.custodian.json').write_text('{}')
            o=self.owner(d,code);self.assertIsNone(o.initial('1'));self.assertEqual(o.reply('1','baseline',0,trusted_reply_sha256='a'*64),'PASS');o.finish();o.close()
            self.assertEqual(json.loads((Path(d)/'receipt').read_text())['outcome'],'complete')
    def test_hang_idle_and_unrelated_process_survives(self):
        with tempfile.TemporaryDirectory() as d:
            untouched=Path(d)/'untouched';untouched.write_text('keep')
            sibling=subprocess.Popen([sys.executable,'-c','import time;time.sleep(10)'])
            try:
                o=self.owner(d,'import time;time.sleep(10)',.3)
                time.sleep(.8);o.close()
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
             patch.object(e,'_stdlib_read',return_value={'release_sha256':'c'*64}), \
             patch.object(e,'_module',return_value=SimpleNamespace(open_owned=opened)):
            with e.open_check_batch({'active':{}},acceptance_path='x',trusted_acceptance_sha='a'*64,
                 trusted_inference_authorization_sha='b'*64,custody_path='c',trusted_custody_sha='d'*64,
                 release={},summary={},shot_rows=[]) as result:
                self.assertIs(result,sentinel);custody.assert_called_once()

    def test_fixed_worker_rejects_untyped_start(self):
        worker=subprocess.run([sys.executable,'-I',str(P/'owned_worker.py')],input=b'{"op":"shell","command":"anything"}\n',
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertNotEqual(worker.returncode,0);self.assertEqual(worker.stdout,b'')

    def test_public_admission_failure_never_spawns(self):
        import trusted_entry as e
        with patch.object(e,'admit',side_effect=ValueError('approval')),patch('subprocess.Popen') as spawn:
            with self.assertRaises(ValueError):
                with e.open_check_batch({},acceptance_path='',trusted_acceptance_sha='',trusted_inference_authorization_sha='',custody_path='',trusted_custody_sha='',release={},summary={},shot_rows=[]): pass
            spawn.assert_not_called()

if __name__=='__main__': unittest.main()
