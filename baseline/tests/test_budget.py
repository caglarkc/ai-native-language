import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from metrics.harness import Ledger, initialize_authority
from baseline.budget import GlobalBudget

ROOT=Path(__file__).resolve().parents[2]
def manifest(task,arm):
    m=dict.fromkeys(('repository','dataset','core_bundle','model_bundle','event_version','codebook','compiler','runtime','host','precision','batching','cache','seed','oracle'))
    m.update(schema_version='1.0',run_id='budget-test',task_id=task,arm=arm,protocol='test')
    return m

@patch('baseline.budget._is_gpu_worker', return_value=True)
class BudgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): (ROOT/'.agent-local/f03-t04').mkdir(exist_ok=True)
    def setUp(self):
        gate=patch('baseline.launch_guard.verify_ticket',return_value=None)
        gate.start(); self.addCleanup(gate.stop)
        scope=patch('baseline.budget._require_gpu_permit',return_value=None)
        scope.start(); self.addCleanup(scope.stop)
    def test_shared_budget_persists_across_ledgers(self, _gpu_policy):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
            b=Ledger(root/'b.sqlite',manifest('x','B'),authority_root=auth)
            try:
                receipt=root/'receipt.json'; output=root/'model-output'
                code="import json,os,sys,hashlib;open(%r,'wb').write(b'test');open(%r,'w').write(json.dumps({'status':'completed','synchronization_confirmed':True,'worker_pid':os.getpid(),'receipt_nonce':sys.argv[-1],'output_sha256':hashlib.sha256(b'test').hexdigest()}))" % (str(output),str(receipt))
                r=g.run(a,[sys.executable,'-c',code],task='x',arm='A',gpu=True,gpu_receipt=receipt,gpu_output=output,gpu_request_sha256='a'*64)
                self.assertEqual(r['status'],'completed'); self.assertGreater(r['gpu_allocated_wall_upper_seconds'],0)
                g.close(); g=GlobalBudget(auth,'budget-test',wall_limit=30,gpu_limit=10)
                r=g.run(b,[sys.executable,'-c','raise SystemExit(7)'],task='x',arm='B')
                self.assertEqual(r['status'],'failed')
                self.assertEqual(g.db.execute('select count(*) from reservations').fetchone()[0],2)
                totals=g.finalize(); self.assertGreater(totals['gpu_process_wall_upper_seconds'],0)
                with self.assertRaises(RuntimeError): g.run(b,[sys.executable,'-c','pass'],task='x',arm='B')
            finally: g.close(); a.close(); b.close()

    def test_interrupted_global_fails_closed(self, _gpu_policy):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
            try:
                r=g.run(a,[sys.executable,'-c','import time;time.sleep(2)'],task='x',arm='A',gpu=True,timeout=.3,gpu_receipt=root/'never.json',gpu_output=root/'never.out',gpu_request_sha256='a'*64)
                self.assertEqual(r['status'],'timeout')
                self.assertIsNone(r['global_gpu_process_wall_upper_seconds'])
                with self.assertRaises(RuntimeError): g.finalize()
                with self.assertRaises(RuntimeError): g.run(a,[sys.executable,'-c','pass'],task='x',arm='A')
            finally: g.close(); a.close()

    def test_task_limit_rejection_does_not_block_other_arm(self, _gpu_policy):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),{'tools':1},authority_root=auth)
            b=Ledger(root/'b.sqlite',manifest('x','B'),authority_root=auth)
            try:
                self.assertEqual(g.run(a,[sys.executable,'-c','pass'],task='x',arm='A')['status'],'completed')
                with self.assertRaisesRegex(RuntimeError,'shared budget exhausted'):
                    g.run(a,[sys.executable,'-c','pass'],task='x',arm='A',gpu=True,gpu_receipt=root/'unused',gpu_output=root/'unused.out',gpu_request_sha256='a'*64)
                self.assertEqual(g.db.execute('SELECT status,wall,gpu_wall FROM reservations ORDER BY id').fetchall()[-1],('not_started',0,0))
                self.assertEqual(g.run(b,[sys.executable,'-c','pass'],task='x',arm='B')['status'],'completed')
            finally: g.close(); a.close(); b.close()

    def test_ambiguous_error_after_start_remains_blocked(self, _gpu_policy):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
            b=Ledger(root/'b.sqlite',manifest('x','B'),authority_root=auth)
            original=a.run
            def start_then_lose_result(*args,**kwargs):
                original(*args,**kwargs)
                raise RuntimeError('coordinator lost result after process started')
            try:
                with patch.object(a,'run',side_effect=start_then_lose_result):
                    with self.assertRaisesRegex(RuntimeError,'lost result'):
                        g.run(a,[sys.executable,'-c','pass'],task='x',arm='A')
                self.assertEqual(g.db.execute('SELECT status FROM reservations').fetchone()[0],'interrupted')
                self.assertEqual(a.totals()['tools'],1)
                with self.assertRaisesRegex(RuntimeError,'unresolved reservation'):
                    g.run(b,[sys.executable,'-c','pass'],task='x',arm='B')
            finally: g.close(); a.close(); b.close()

    def test_real_coordinator_crash_after_started_process_blocks_resume(self, _gpu_policy):
        import subprocess
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10); g.close()
            ledger=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth); ledger.close()
            marker=root/'started'
            script='''import os,sys
from baseline.budget import GlobalBudget
from baseline.tests.test_budget import manifest
from metrics.harness import Ledger
root,auth,marker=sys.argv[1:]
g=GlobalBudget(auth,'budget-test',wall_limit=30,gpu_limit=10)
a=Ledger(root+'/a.sqlite',manifest('x','A'),authority_root=auth)
real=a.run
def lose(*args,**kwargs):
    real(*args,**kwargs)
    os._exit(77)
a.run=lose
child="from pathlib import Path; Path(%r).write_text('started')" % marker
g.run(a,[sys.executable,'-c',child],task='x',arm='A')
'''
            p=subprocess.run([sys.executable,'-c',script,str(root),str(auth),str(marker)],capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,77,p.stderr); self.assertEqual(marker.read_text(),'started')
            with self.assertRaisesRegex(RuntimeError,'unresolved reservation'):
                GlobalBudget(auth,'budget-test',wall_limit=30,gpu_limit=10)

    def test_task_wall_deadline_rejection_does_not_block_other_arm(self, _gpu_policy):
        import time
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),{'wall_seconds':.3},authority_root=auth)
            b=Ledger(root/'b.sqlite',manifest('x','B'),authority_root=auth)
            try:
                time.sleep(.35)
                with self.assertRaisesRegex(RuntimeError,'wall or GPU budget exhausted'):
                    g.run(a,[sys.executable,'-c','pass'],task='x',arm='A')
                self.assertEqual(a.totals()['tools'],0)
                self.assertEqual(g.db.execute('SELECT status,wall FROM reservations').fetchone(),('not_started',0))
                self.assertEqual(g.run(b,[sys.executable,'-c','pass'],task='x',arm='B')['status'],'completed')
            finally: g.close(); a.close(); b.close()

    def test_task_gpu_deadline_rejection_does_not_block_other_arm(self, _gpu_policy):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),{'gpu_seconds':.5},authority_root=auth)
            b=Ledger(root/'b.sqlite',manifest('x','B'),authority_root=auth)
            totals=a.totals(); totals['gpu_allocated_wall_upper_seconds']=.45
            try:
                with patch.object(a,'totals',return_value=totals):
                    with self.assertRaisesRegex(RuntimeError,'wall or GPU budget exhausted'):
                        g.run(a,[sys.executable,'-c','pass'],task='x',arm='A',gpu=True,gpu_receipt=root/'unused',gpu_output=root/'unused.out',gpu_request_sha256='a'*64)
                self.assertEqual(a.totals()['tools'],0)
                self.assertEqual(g.db.execute('SELECT status,wall,gpu_wall FROM reservations').fetchone(),('not_started',0,0))
                self.assertEqual(g.run(b,[sys.executable,'-c','pass'],task='x',arm='B')['status'],'completed')
            finally: g.close(); a.close(); b.close()

    def test_receipt_forgery_is_interrupted_and_blocks_next_arm(self, _gpu_policy):
        import json, os
        for kind in ('nonce','pid','hash'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
                root=Path(d); auth=root/'authority'; initialize_authority(auth)
                g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
                a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
                b=Ledger(root/'b.sqlite',manifest('x','B'),authority_root=auth)
                receipt=root/'receipt'; output=root/'output'; env_seen=root/'environment'
                code='''import hashlib,json,os,sys
output,receipt,seen,kind=sys.argv[1:5]
open(output,'wb').write(b'worker output')
n=sys.argv[-1] if kind!='nonce' else 'old'
p=os.getpid() if kind!='pid' else os.getpid()+1
h=hashlib.sha256(b'worker output' if kind!='hash' else b'other').hexdigest()
open(receipt,'w').write(json.dumps({'status':'completed','synchronization_confirmed':True,'receipt_nonce':n,'worker_pid':p,'output_sha256':h}))
open(seen,'w').write(os.getenv('F03_PRIVATE_CANARY','absent'))
'''
                try:
                    with patch.dict(os.environ,{'F03_PRIVATE_CANARY':'present'}):
                        result=g.run(a,[sys.executable,'-c',code,str(output),str(receipt),str(env_seen),kind],task='x',arm='A',gpu=True,gpu_receipt=receipt,gpu_output=output,gpu_request_sha256='a'*64)
                    self.assertEqual(result['status'],'completed')
                    self.assertEqual(result['global_status'],'interrupted')
                    self.assertIsNone(result['global_gpu_process_wall_upper_seconds'])
                    self.assertEqual(env_seen.read_text(),'absent')
                    with self.assertRaisesRegex(RuntimeError,'unresolved reservation'):
                        g.run(b,[sys.executable,'-c','pass'],task='x',arm='B')
                finally: g.close(); a.close(); b.close()

class GpuPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): (ROOT/'.agent-local/f03-t04').mkdir(exist_ok=True)
    def test_arbitrary_gpu_command_is_rejected_before_reservation(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
            try:
                with self.assertRaisesRegex(ValueError,'pinned local model worker'):
                    g.run(a,[sys.executable,'-c','pass'],task='x',arm='A',gpu=True,gpu_receipt=root/'receipt',gpu_output=root/'output',gpu_request_sha256='a'*64)
                self.assertEqual(g.db.execute('select count(*) from reservations').fetchone()[0],0)
            finally: g.close(); a.close()
    def test_gpu_worker_request_must_bind_receipt_and_output(self):
        import json
        from baseline.budget import _is_gpu_worker
        task_root=ROOT/'.agent-local/f03-t04'; task_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=task_root) as d:
            root=Path(d); request=root/'request.json'; receipt=root/'receipt'; output=root/'output'
            request.write_text(json.dumps({'metrics_path':str(receipt),'output_path':str(output),
                'model_path':str(ROOT/'.agent-local/f03-t04/model-9b'),'seed':42,'max_tokens':1024,'max_input_tokens':4096}))
            import hashlib
            digest=hashlib.sha256(request.read_bytes()).hexdigest()
            python=ROOT/'.agent-local/f01-t03/venv/bin/python'
            cmd=[str(python),'-I','-S','-B',str(ROOT/'baseline/local_bootstrap.py'),str(request),'access','A','3']
            self.assertTrue(_is_gpu_worker(cmd,receipt,output,digest))
            self.assertFalse(_is_gpu_worker(cmd,receipt,root/'other-output',digest))
            request.write_text(request.read_text().replace('1024','1000'))
            self.assertFalse(_is_gpu_worker(cmd,receipt,output,digest))
            link=root/'link.json'; link.symlink_to(request); cmd[5]=str(link)
            self.assertFalse(_is_gpu_worker(cmd,receipt,output,digest))

    def test_no_sandbox_proof_blocks_gpu_before_reservation(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
            try:
                with patch('baseline.budget._is_gpu_worker',return_value=True),patch('baseline.budget._require_gpu_permit'):
                    with self.assertRaisesRegex(RuntimeError,'sandbox has not passed'):
                        g.run(a,[sys.executable,'-c','pass'],task='x',arm='A',gpu=True,gpu_receipt=root/'r',gpu_output=root/'o',gpu_request_sha256='a'*64)
                self.assertEqual(g.db.execute('SELECT status,reason FROM reservations').fetchone(),('not_started','RuntimeError'))
                self.assertEqual(a.totals()['tools'],0)
            finally: g.close(); a.close()
    def test_gpu_ticket_is_single_use(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d);auth=root/'authority';initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
            ticket={'payload':{'scope':'fake test'},'seal':'fake test'}
            script='''import hashlib,json,os,sys
out,receipt=sys.argv[1:3];open(out,'wb').write(b'test')
open(receipt,'w').write(json.dumps({'status':'completed','synchronization_confirmed':True,'worker_pid':os.getpid(),'receipt_nonce':sys.argv[-1],'output_sha256':hashlib.sha256(b'test').hexdigest()}))
'''
            try:
                with patch('baseline.budget._is_gpu_worker',return_value=True),patch('baseline.budget._require_gpu_permit'),patch('baseline.launch_guard.verify_ticket'):
                    out=root/'out1';receipt=root/'receipt1'
                    first=g.run(a,[sys.executable,'-c',script,str(out),str(receipt)],task='x',arm='A',gpu=True,gpu_receipt=receipt,gpu_output=out,gpu_request_sha256='a'*64,gpu_integrity_ticket=ticket)
                    self.assertEqual(first['global_status'],'completed')
                    with self.assertRaisesRegex(RuntimeError,'ticket already consumed'):
                        g.run(a,[sys.executable,'-c',script,str(root/'out2'),str(root/'receipt2')],task='x',arm='A',gpu=True,gpu_receipt=root/'receipt2',gpu_output=root/'out2',gpu_request_sha256='a'*64,gpu_integrity_ticket=ticket)
                    self.assertEqual(g.db.execute('SELECT count(*) FROM reservations').fetchone()[0],1)
            finally:g.close();a.close()
    def test_gpu_request_outside_task_root_is_not_opened(self):
        from baseline.budget import _is_gpu_worker
        worker=ROOT/'.agent-local/f01-t03/venv/bin/python'
        cmd=[str(worker),'-m','baseline.adapters.model_worker','/tmp/f03-unrelated-request.json']
        with patch('baseline.budget.os.open') as opened:
            self.assertFalse(_is_gpu_worker(cmd,Path('/tmp/r'),Path('/tmp/o'),'a'*64))
            opened.assert_not_called()
