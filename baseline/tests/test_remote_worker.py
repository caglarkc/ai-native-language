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
    def __init__(self, body, status=200): self.body = body; self.status=status
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, n): return self.body[:n]

class Opener:
    def __init__(self, body, status=200): self.body = body; self.status=status; self.calls = 0
    def open(self, req, timeout):
        self.calls += 1
        assert req.full_url == worker.NVIDIA_URL and timeout == 180
        return Reply(self.body,self.status)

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
            with patch('baseline.remote_gpu_policy.require_supported'), patch('baseline.guard_context.worker',side_effect=fake_permit):
                with self.assertRaises(RuntimeError): worker.exchange('access','A',ROOT/'baseline/dev/access',self.req,self.out,r,permit,opener=opener)
            self.assertEqual(opener.calls,0); self.assertFalse(self.out.exists())
        finally: os.close(r)
    def test_single_call_and_secret_redaction(self):
        body=b'{"choices":[{"finish_reason":"stop","message":{"content":"unit\\u002dsecret-12345678"}}]}'
        opener=Opener(body); r=self.pipe(); permit=self.pipe()
        with patch('baseline.remote_gpu_policy.require_supported'), patch('baseline.sandbox.guard.require_ready'), patch('baseline.review_guard.require_reviewed'), patch('baseline.guard_context.worker',side_effect=fake_permit):
            result=worker.exchange('access','A',ROOT/'baseline/dev/access',self.req,self.out,r,permit,opener=opener)
        self.assertEqual(opener.calls,1); self.assertEqual(result['status'],'secret_in_response')
        self.assertNotIn(b'unit-secret-12345678',self.out.read_bytes())
        self.assertIsNone(result['remote_gpu_seconds'])
    def test_202_and_other_non_200_are_never_read_or_completed(self):
        class NoReadReply(Reply):
            def read(self,n): raise AssertionError('non-200 body must not be read')
        class Pending(Opener):
            def open(self,req,timeout): self.calls+=1;return NoReadReply(b'private-token',self.status)
        for code in (202,201,204):
            with self.subTest(code=code):
                out=self.root/('result-'+str(code));r=self.pipe();permit=self.pipe();opener=Pending(b'',code)
                with patch('baseline.remote_gpu_policy.require_supported'),patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.guard_context.worker',side_effect=fake_permit):
                    result=worker.exchange('access','A',ROOT/'baseline/dev/access',self.req,out,r,permit,opener=opener)
                self.assertEqual(result['status'],'provider_pending' if code==202 else 'provider_http')
                self.assertEqual(result['http_status'],code);self.assertTrue(result['provider_work_may_continue'])
                self.assertIsNone(result['response']);self.assertNotIn(b'private-token',out.read_bytes())

    def test_200_unfinished_or_malformed_remains_uncertain(self):
        for index,body in enumerate((b'not-json',b'{"choices":[{"finish_reason":"tool_calls","message":{"content":""}}]}')):
            with self.subTest(index=index):
                out=self.root/('bad-'+str(index));r=self.pipe();permit=self.pipe()
                with patch('baseline.remote_gpu_policy.require_supported'),patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.guard_context.worker',side_effect=fake_permit):
                    result=worker.exchange('access','A',ROOT/'baseline/dev/access',self.req,out,r,permit,opener=Opener(body))
                self.assertTrue(result['provider_work_may_continue']);self.assertEqual(result['http_status'],200)

    def test_repair_request_reconstructed_from_candidate(self):
        import shutil
        from baseline.feedback import VisibleFeedback, candidate_digest
        candidate=self.root/'candidate'; shutil.copytree(ROOT/'baseline/dev/access',candidate)
        feedback=VisibleFeedback('access','A',candidate_digest('access',candidate),'test_failure','visible failure')
        self.req.write_bytes(protocol.request('access',candidate,[],'A',feedback))
        body=b'{"choices":[{"finish_reason":"stop","message":{"content":"answer"}}]}'
        opener=Opener(body); r=self.pipe(); permit=self.pipe()
        with patch('baseline.remote_gpu_policy.require_supported'), patch('baseline.sandbox.guard.require_ready'), patch('baseline.review_guard.require_reviewed'), patch('baseline.guard_context.worker',side_effect=fake_permit):
            result=worker.exchange('access','A',candidate,self.req,self.out,r,permit,opener=opener)
        self.assertEqual(result['status'],'complete'); self.assertEqual(opener.calls,1)

    def test_changed_payload_cannot_reach_provider(self):
        payload=json.loads(self.req.read_bytes()); payload['messages'][1]['content']='{}'
        self.req.write_text(json.dumps(payload)); opener=Opener(b'{}'); r=self.pipe(); permit=self.pipe()
        try:
            with patch('baseline.remote_gpu_policy.require_supported'), patch('baseline.sandbox.guard.require_ready'), patch('baseline.review_guard.require_reviewed'), patch('baseline.guard_context.worker',side_effect=fake_permit):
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
                payload={'worker_pid':pid,'request_sha256':digest,'provider_work_may_continue':True,'remote_gpu_seconds':None,'status':'provider_transport','http_status':None,'response':None}
                receipt.write_text(json.dumps(payload))
                with self.assertRaises(RuntimeError): budget.confirm_remote(ledger,aid,output_path=receipt,request_sha256=digest,worker_pid=pid)
                with self.assertRaises(RuntimeError): budget.verify()
                payload.update(status='model_truncated',provider_work_may_continue=False,http_status=200,response={'status':'model_truncated','finish_reason':'length','content':None,'usage':{},'response_sha256':'c'*64})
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
                with patch('baseline.remote_gpu_policy.require_supported'),patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch.object(worker,'_clean_head',return_value='a'*40):
                    result=worker.exchange('access','A',ROOT/'baseline/dev/access',req,out,key,permit,opener=opener)
                self.assertEqual(result['status'],'complete');self.assertEqual(opener.calls,1)
                self.assertNotIn(b'unit-secret-12345678',out.read_bytes())

class PendingBudgetIntegrationTest(unittest.TestCase):
    def test_mock_202_leaves_global_budget_blocked_for_second_call(self):
        import sys
        from baseline.budget import GlobalBudget
        from baseline.tests.test_budget import manifest
        from metrics.harness import Ledger,initialize_authority
        worker.TASK_ROOT.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=worker.TASK_ROOT) as d:
            root=Path(d);auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=auth)
            req=root/'req';out=root/'out';req.write_bytes(protocol.request('access',ROOT/'baseline/dev/access',[],'A'))
            key,kw=os.pipe();os.write(kw,b'unit-secret-12345678');os.close(kw)
            permit,pw=os.pipe();os.close(pw);opener=Opener(b'{"requestId":"private-token"}',202)
            cmd=[sys.executable,'-m','baseline.remote_worker','access','A',str(ROOT/'baseline/dev/access'),str(req),str(out),str(key),str(permit)]
            def simulated_child(command,**kwargs):
                with patch('baseline.remote_gpu_policy.require_supported'),patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.guard_context.worker',side_effect=fake_permit):
                    worker.exchange('access','A',ROOT/'baseline/dev/access',req,out,key,permit,opener=opener)
                cur=ledger.db.execute("INSERT INTO attempts(kind,component,started_utc,wall,status,exit_code,gpu_declared) VALUES ('initial','remote_model','test',1,'completed',0,0)")
                return {'id':cur.lastrowid,'status':'completed','wall_seconds':1.,'gpu_allocated_wall_upper_seconds':None,'child_pid':os.getpid()}
            try:
                with patch.object(ledger,'run',side_effect=simulated_child):
                    result=budget.run(ledger,cmd,task='access',arm='A',kind='initial',component='remote_model',timeout=10,capability_fd=key,permit_fd=permit)
                self.assertEqual(result['global_status'],'interrupted')
                receipt=json.loads(out.read_text());self.assertEqual(receipt['status'],'provider_pending')
                self.assertNotIn('private-token',out.read_text())
                with self.assertRaises(RuntimeError):budget.confirm_remote(ledger,result['id'],output_path=out,request_sha256=receipt['request_sha256'],worker_pid=os.getpid())
                with self.assertRaises(RuntimeError):budget.run(ledger,[sys.executable,'-c','pass'],task='access',arm='A')
                self.assertEqual(opener.calls,1)
            finally:
                # The simulated worker consumed these descriptors in this process.
                ledger.close();budget.close()

class RemoteUnknownCostTest(unittest.TestCase):
    def test_completed_remote_call_keeps_total_gpu_unknown(self):
        import hashlib,sys
        from baseline.budget import GlobalBudget
        from baseline.tests.test_budget import manifest
        from metrics.harness import Ledger,initialize_authority
        worker.TASK_ROOT.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=worker.TASK_ROOT) as d:
            root=Path(d);auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=auth)
            req=root/'req';out=root/'out';req.write_bytes(protocol.request('access',ROOT/'baseline/dev/access',[],'A'))
            key,kw=os.pipe();os.write(kw,b'unit-secret-12345678');os.close(kw);permit,pw=os.pipe();os.close(pw)
            opener=Opener(b'{"choices":[{"finish_reason":"stop","message":{"content":"answer"}}]}',200)
            cmd=[sys.executable,'-m','baseline.remote_worker','access','A',str(ROOT/'baseline/dev/access'),str(req),str(out),str(key),str(permit)]
            def simulated_child(command,**kwargs):
                with patch('baseline.remote_gpu_policy.require_supported'),patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.guard_context.worker',side_effect=fake_permit):
                    worker.exchange('access','A',ROOT/'baseline/dev/access',req,out,key,permit,opener=opener)
                cur=ledger.db.execute("INSERT INTO attempts(kind,component,started_utc,wall,status,exit_code,gpu_declared) VALUES ('initial','remote_model','test',1,'completed',0,0)")
                return {'id':cur.lastrowid,'status':'completed','wall_seconds':1.,'gpu_allocated_wall_upper_seconds':None,'child_pid':os.getpid()}
            try:
                with patch.object(ledger,'run',side_effect=simulated_child):
                    result=budget.run(ledger,cmd,task='access',arm='A',kind='initial',component='remote_model',timeout=10,capability_fd=key,permit_fd=permit)
                budget.confirm_remote(ledger,result['id'],output_path=out,request_sha256=hashlib.sha256(req.read_bytes()).hexdigest(),worker_pid=os.getpid())
                budget.close();budget=GlobalBudget(auth,'budget-test',wall_limit=30,gpu_limit=10)
                ledger_totals=ledger.totals();self.assertTrue(ledger_totals['remote_gpu_unmeasured'])
                self.assertIsNone(ledger_totals['remote_gpu_seconds']);self.assertIsNone(ledger_totals['total_gpu_seconds'])
                totals=budget.finalize();self.assertTrue(totals['remote_gpu_unmeasured'])
                self.assertIsNone(totals['gpu_seconds']);self.assertIsNone(totals['remote_gpu_seconds']);self.assertIsNone(totals['total_gpu_seconds'])
            finally:ledger.close();budget.close()
