import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline.budget import GlobalBudget
from baseline.launch_guard import artifact_preflight,verify_ticket
from baseline.tests.test_budget import manifest
from metrics.harness import Ledger,initialize_authority

ROOT=Path(__file__).resolve().parents[2]
class LaunchGuardTest(unittest.TestCase):
    def test_missing_real_model_manifest_is_accounted_and_fails_closed(self):
        task_root=ROOT/'.agent-local/f03-t04';task_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=task_root) as d:
            root=Path(d);auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'a.sqlite',manifest('access','A'),authority_root=auth)
            try:
                with self.assertRaisesRegex(RuntimeError,'preflight failed'):
                    artifact_preflight(budget,ledger,task='access',arm='A',manifest_sha256='a'*64,request_sha256='b'*64,proof_path=root/'proof')
                self.assertEqual(ledger.totals()['tools'],1)
                self.assertEqual(budget.db.execute('select status from reservations').fetchone()[0],'failed')
                failure=json.loads((root/'proof').read_text())
                self.assertEqual(failure['status'],'failed'); self.assertEqual(failure['error_type'],'FileNotFoundError')
            finally: budget.close();ledger.close()
    def test_mock_proof_is_bound_to_pid_nonce_request_and_instance(self):
        task_root=ROOT/'.agent-local/f03-t04';task_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=task_root) as d:
            root=Path(d);auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'a.sqlite',manifest('access','A'),authority_root=auth)
            mf=root/'manifest';mf.write_bytes(b'manifest');digest=hashlib.sha256(b'manifest').hexdigest();proof=root/'proof';snapshot={'piece':[1,2,3,4,5]}
            def fake_run(ledger,command,**kwargs):
                nonce=command[-2]
                proof.write_text(json.dumps({'status':'verified','nonce':nonce,'worker_pid':777,'manifest_sha256':digest,'snapshot':snapshot}))
                return {'status':'completed','global_status':'completed','child_pid':777}
            try:
                with patch('baseline.launch_guard.TASK_ROOT',root),patch('baseline.launch_guard.MANIFEST',mf),patch('baseline.launch_guard.MODEL_ROOT',root/'model'),patch('baseline.launch_guard.artifact_snapshot',return_value=snapshot),patch('baseline.launch_guard.require_task_headroom',return_value=0),patch.object(budget,'run',side_effect=fake_run):
                    ticket=artifact_preflight(budget,ledger,task='access',arm='A',manifest_sha256=digest,request_sha256='b'*64,proof_path=proof)
                    with self.assertRaisesRegex(RuntimeError,'sandbox has not passed'):
                        verify_ticket(budget,ticket,ledger=ledger,task='access',arm='A',request_sha256='b'*64)
                    with patch('baseline.sandbox.guard.require_ready'):
                        with self.assertRaisesRegex(RuntimeError,'remote preregistration'):
                            verify_ticket(budget,ticket,ledger=ledger,task='access',arm='A',request_sha256='b'*64)
                    with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'):
                        verify_ticket(budget,ticket,ledger=ledger,task='access',arm='A',request_sha256='b'*64)
                        with self.assertRaisesRegex(ValueError,'scope mismatch'): verify_ticket(budget,ticket,ledger=ledger,task='access',arm='B',request_sha256='b'*64)
                        ticket['payload']['request_sha256']='c'*64
                        with self.assertRaisesRegex(ValueError,'invalid integrity ticket'): verify_ticket(budget,ticket,ledger=ledger,task='access',arm='A',request_sha256='c'*64)
            finally: budget.close();ledger.close()
