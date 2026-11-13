import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import contextmanager
from unittest.mock import patch
from baseline import remote_protocol as protocol, remote_worker as worker

ROOT = Path(__file__).resolve().parents[2]

@contextmanager
def fake_permit(fd,**kwargs):
    os.close(fd)
    yield

class Reply:
    def __init__(self, body): self.body = body
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, n): return self.body[:n]

class Opener:
    def __init__(self, body): self.body = body; self.calls = 0
    def open(self, req, timeout):
        self.calls += 1
        assert req.full_url == worker.NVIDIA_URL and timeout == 180
        return Reply(self.body)

class RemoteWorkerTest(unittest.TestCase):
    def setUp(self):
        worker.TASK_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=worker.TASK_ROOT)
        self.root = Path(self.tmp.name)
        self.req = self.root/'request'; self.out = self.root/'result'
        self.req.write_bytes(protocol.request('access', ROOT/'baseline/dev/access', [], 'A'))
    def tearDown(self): self.tmp.cleanup()
    def pipe(self):
        r,w = os.pipe(); os.write(w,b'unit-secret-12345678'); os.close(w); return r
    def test_closed_guards_prevent_call(self):
        r=self.pipe(); permit=self.pipe(); opener=Opener(b'{}')
        try:
            with patch('baseline.guard_context.worker',side_effect=fake_permit):
                with self.assertRaises(RuntimeError): worker.exchange('access','A',ROOT/'baseline/dev/access',self.req,self.out,r,permit,opener=opener)
            self.assertEqual(opener.calls,0); self.assertFalse(self.out.exists())
        finally: os.close(r)
    def test_single_call_and_secret_redaction(self):
        body=b'{"choices":[{"finish_reason":"stop","message":{"content":"unit\\u002dsecret-12345678"}}]}'
        opener=Opener(body); r=self.pipe(); permit=self.pipe()
        with patch('baseline.sandbox.guard.require_ready'), patch('baseline.review_guard.require_reviewed'), patch('baseline.guard_context.worker',side_effect=fake_permit):
            result=worker.exchange('access','A',ROOT/'baseline/dev/access',self.req,self.out,r,permit,opener=opener)
        self.assertEqual(opener.calls,1); self.assertEqual(result['status'],'secret_in_response')
        self.assertNotIn(b'unit-secret-12345678',self.out.read_bytes())
        self.assertIsNone(result['remote_gpu_seconds'])
    def test_repair_request_reconstructed_from_candidate(self):
        import shutil
        from baseline.feedback import VisibleFeedback, candidate_digest
        candidate=self.root/'candidate'; shutil.copytree(ROOT/'baseline/dev/access',candidate)
        feedback=VisibleFeedback('access','A',candidate_digest('access',candidate),'test_failure','visible failure')
        self.req.write_bytes(protocol.request('access',candidate,[],'A',feedback))
        body=b'{"choices":[{"finish_reason":"stop","message":{"content":"answer"}}]}'
        opener=Opener(body); r=self.pipe(); permit=self.pipe()
        with patch('baseline.sandbox.guard.require_ready'), patch('baseline.review_guard.require_reviewed'), patch('baseline.guard_context.worker',side_effect=fake_permit):
            result=worker.exchange('access','A',candidate,self.req,self.out,r,permit,opener=opener)
        self.assertEqual(result['status'],'complete'); self.assertEqual(opener.calls,1)

    def test_changed_payload_cannot_reach_provider(self):
        payload=json.loads(self.req.read_bytes()); payload['messages'][1]['content']='{}'
        self.req.write_text(json.dumps(payload)); opener=Opener(b'{}'); r=self.pipe(); permit=self.pipe()
        try:
            with patch('baseline.sandbox.guard.require_ready'), patch('baseline.review_guard.require_reviewed'), patch('baseline.guard_context.worker',side_effect=fake_permit):
                with self.assertRaises(ValueError): worker.exchange('access','A',ROOT/'baseline/dev/access',self.req,self.out,r,permit,opener=opener)
            self.assertEqual(opener.calls,0)
        finally: os.close(r)

if __name__ == '__main__': unittest.main()

class RemoteBudgetTest(unittest.TestCase):
    def test_failed_guard_leaves_global_reservation_unresolved(self):
        from baseline.budget import GlobalBudget
        from baseline.tests.test_budget import manifest
        from metrics.harness import Ledger, initialize_authority
        import sys
        worker.TASK_ROOT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=worker.TASK_ROOT) as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=auth)
            request=root/'request'; request.write_bytes(protocol.request('access',ROOT/'baseline/dev/access',[],'A'))
            r,w=os.pipe(); os.write(w,b'unit-secret-12345678'); os.close(w)
            permit,pw=os.pipe();os.close(pw)
            try:
                cmd=[sys.executable,'-m','baseline.remote_worker','access','A',str(ROOT/'baseline/dev/access'),str(request),str(root/'output'),str(r),str(permit)]
                result=budget.run(ledger,cmd,task='access',arm='A',kind='initial',component='remote_model',timeout=10,capability_fd=r,permit_fd=permit)
                self.assertEqual(result['status'],'failed')
                self.assertEqual(result['global_status'],'interrupted')
                with self.assertRaises(RuntimeError): budget.verify()
                self.assertFalse((root/'output').exists())
            finally:
                os.close(r); os.close(permit); ledger.close(); budget.close()

    def test_remote_receipt_required_before_budget_can_resume(self):
        from baseline.budget import GlobalBudget
        from baseline.tests.test_budget import manifest
        from metrics.harness import Ledger, initialize_authority
        worker.TASK_ROOT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=worker.TASK_ROOT) as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=auth)
            receipt=root/'receipt.json'; digest='a'*64; pid=12345
            try:
                cur=ledger.db.execute("INSERT INTO attempts(kind,component,started_utc,wall,status,exit_code,gpu_declared) VALUES ('initial','remote_model','test',1,'completed',0,0)")
                aid=cur.lastrowid
                budget.db.execute("INSERT INTO reservations(task,arm,kind,gpu,status,wall,ledger_path,attempt_id,worker_pid) VALUES ('access','A','initial',0,'interrupted',1,?,?,?)",(str(ledger.path),aid,pid))
                payload={'worker_pid':pid,'request_sha256':digest,'provider_work_may_continue':True,'remote_gpu_seconds':None,'status':'provider_transport'}
                receipt.write_text(json.dumps(payload))
                with self.assertRaises(RuntimeError): budget.confirm_remote(ledger,aid,output_path=receipt,request_sha256=digest,worker_pid=pid)
                with self.assertRaises(RuntimeError): budget.verify()
                payload.update(status='model_truncated',provider_work_may_continue=False)
                receipt.write_text(json.dumps(payload))
                result=budget.confirm_remote(ledger,aid,output_path=receipt,request_sha256=digest,worker_pid=pid)
                self.assertEqual(result['status'],'model_truncated')
                budget.verify()
                with self.assertRaises(RuntimeError): budget.confirm_remote(ledger,aid,output_path=receipt,request_sha256=digest,worker_pid=pid)
            finally: ledger.close(); budget.close()

class BoundWorkerTest(unittest.TestCase):
    def test_real_pipe_capability_and_secret_are_separate(self):
        import hashlib
        from baseline import remote_capability as cap
        worker.TASK_ROOT.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=worker.TASK_ROOT) as d:
            root=Path(d);req=root/'request';out=root/'result'
            req.write_bytes(protocol.request('access',ROOT/'baseline/dev/access',[],'A'))
            with patch.object(cap,'ROOT',root/'authority'):
                cap.bootstrap()
                with patch.object(cap,'capture',return_value={'snapshot':{'local_head':'a'*40}}):
                    permit=cap.issue(1,role='remote_model',task='access',arm='A',request_sha256=hashlib.sha256(req.read_bytes()).hexdigest())
                key,w=os.pipe();os.write(w,b'unit-secret-12345678');os.close(w)
                opener=Opener(b'{"choices":[{"finish_reason":"stop","message":{"content":"answer"}}]}')
                with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch.object(worker,'_clean_head',return_value='a'*40):
                    result=worker.exchange('access','A',ROOT/'baseline/dev/access',req,out,key,permit,opener=opener)
                self.assertEqual(result['status'],'complete');self.assertEqual(opener.calls,1)
                self.assertNotIn(b'unit-secret-12345678',out.read_bytes())
