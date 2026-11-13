import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline.coordinator import submit_initial

ROOT=Path(__file__).resolve().parents[2]
class CoordinatorTest(unittest.TestCase):
    def test_unreviewed_sandbox_never_submits_model(self):
        plan={'request':{},'task':'access','arm':'A','scratch':Path('/unused')}
        with patch('baseline.coordinator.artifact_preflight') as preflight,patch('baseline.coordinator.apply') as apply:
            with self.assertRaisesRegex(RuntimeError,'sandbox has not passed'):
                submit_initial(plan,None,None,None,manifest_sha256='a'*64)
            preflight.assert_not_called();apply.assert_not_called()
            with patch('baseline.sandbox.guard.require_ready'):
                with self.assertRaisesRegex(RuntimeError,'remote preregistration'):
                    submit_initial(plan,None,None,None,manifest_sha256='a'*64)
            preflight.assert_not_called();apply.assert_not_called()
    def test_fake_model_response_is_staged_without_acceptance(self):
        taskroot=ROOT/'.agent-local/f03-t04';taskroot.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=taskroot) as d:
            root=Path(d); output=root/'out';receipt=root/'receipt';output.write_bytes(b'model result')
            receipt.write_text(json.dumps({'output_sha256':hashlib.sha256(b'model result').hexdigest()}))
            req={'request_sha256':'a'*64,'command':['fake'],'receipt_path':receipt,'output_path':output,'locators':[]}
            plan={'task':'access','arm':'A','source':root,'scratch':root,'request':req,'lst_classpath':'fake'}
            class FakeBudget:
                def run(self,*a,**k):return {'status':'completed','global_status':'completed'}
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.coordinator.artifact_preflight',return_value='mock-ticket'),patch('baseline.coordinator.apply',return_value=(root/'candidate',{'x':'hash'})) as edit:
                result=submit_initial(plan,FakeBudget(),object(),root,manifest_sha256='b'*64)
                self.assertEqual(result['status'],'candidate_staged');self.assertFalse(result['accepted']);self.assertIsNone(result['oracle_result'])
                self.assertEqual(edit.call_args.args[5],'model result')
                output.write_bytes(b'tampered')
                with self.assertRaisesRegex(RuntimeError,'output changed'): submit_initial(plan,FakeBudget(),object(),root,manifest_sha256='b'*64)
    def test_mock_visible_and_terminal_oracle_are_separate(self):
        from baseline.coordinator import assess_candidate
        from baseline.feedback import candidate_digest
        rootbase=ROOT/'.agent-local/f03-t04';rootbase.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=rootbase) as d:
            root=Path(d); candidate=root/'candidate';candidate.mkdir()
            for n in ('AccessPolicy.java','VisibleTest.java','PROMPT.md'): (candidate/n).write_text(n)
            plan={'task':'access','arm':'A','scratch':root,'attempt':0}
            staged={'status':'candidate_staged','candidate':candidate,'accepted':False}
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.sandbox.checks.run_visible',return_value={'status':'test_failure','detail':'visible failed'}),patch('baseline.sandbox.checks.run_oracle') as oracle:
                result=assess_candidate(plan,staged,None,None)
                self.assertEqual(result['status'],'needs_repair');self.assertIsNone(result['oracle_result']);oracle.assert_not_called()
                self.assertEqual(result['feedback'].candidate_sha256,candidate_digest('access',candidate))
                plan['attempt']=3
                self.assertEqual(assess_candidate(plan,staged,None,None)['status'],'repair_limit_exhausted')
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.sandbox.checks.run_visible',return_value={'status':'pass','detail':''}),patch('baseline.sandbox.checks.run_oracle',return_value={'passed':True}):
                result=assess_candidate(plan,staged,None,None)
                self.assertEqual(result,{'status':'terminal','candidate':candidate,'accepted':True,'oracle_result':True})
                self.assertNotIn('feedback',result)
    def test_unimplemented_runners_remain_closed(self):
        from baseline.sandbox import checks
        with patch('baseline.sandbox.checks.require_ready'):
            with self.assertRaisesRegex(RuntimeError,'not implemented'): checks.run_visible('access',None,None,None,None)
            with self.assertRaisesRegex(RuntimeError,'not implemented'): checks.run_oracle('access',None,None,None,None)

    def test_repair_submission_uses_repair_budget_kind(self):
        from baseline.coordinator import submit_repair
        rootbase=ROOT/'.agent-local/f03-t04';rootbase.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=rootbase) as d:
            root=Path(d); output=root/'out';receipt=root/'receipt';output.write_bytes(b'model result')
            receipt.write_text(json.dumps({'output_sha256':hashlib.sha256(b'model result').hexdigest()}))
            req={'request_sha256':'a'*64,'command':['fake'],'receipt_path':receipt,'output_path':output,'locators':[]}
            plan={'task':'access','arm':'A','source':root,'scratch':root,'request':req,'lst_classpath':'fake','attempt':1}
            class FakeBudget:
                def run(self,*a,**k):self.kind=k['kind'];return {'status':'completed','global_status':'completed'}
            budget=FakeBudget()
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.coordinator.artifact_preflight',return_value='mock-ticket'),patch('baseline.coordinator.apply',return_value=(root/'candidate',{})):
                result=submit_repair(plan,budget,object(),root,manifest_sha256='b'*64)
                self.assertEqual(budget.kind,'repair');self.assertFalse(result['accepted'])
