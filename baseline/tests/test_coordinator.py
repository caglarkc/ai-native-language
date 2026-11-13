import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline.coordinator import submit_initial

ROOT=Path(__file__).resolve().parents[2]

def mock_permit(*args,**kwargs):
    r,w=os.pipe();os.close(w);return r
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
            plan={'task':'access','arm':'A','source':root,'scratch':root,'request':req,'lst_classpath':'fake','comment_id':1,'evidence_stage':'runtime'}
            class FakeBudget:
                def run(self,*a,**k):return {'status':'completed','global_status':'completed'}
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.remote_capability.issue',side_effect=mock_permit),patch('baseline.model_integrity.require_local_classpath'),patch('baseline.local_budget.require_budget'),patch('baseline.coordinator.artifact_preflight',return_value='mock-ticket'),patch('baseline.coordinator.apply',return_value=(root/'candidate',{'x':'hash'})) as edit:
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
            from baseline.inputs import model_input
            staged={'status':'candidate_staged','task':'access','arm':'A','attempt':0,'candidate':candidate,'accepted':False,'oracle_result':None,'file_sha256':{n:v['sha256'] for n,v in model_input('access',candidate).items()}}
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.sandbox.checks.run_visible',return_value={'status':'test_failure','detail':'visible failed'}),patch('baseline.sandbox.checks.run_oracle') as oracle:
                result=assess_candidate(plan,staged,None,None)
                self.assertEqual(result['status'],'needs_repair');self.assertIsNone(result['oracle_result']);oracle.assert_not_called()
                self.assertEqual(result['feedback'].candidate_sha256,candidate_digest('access',candidate))
                plan['attempt']=3; staged['attempt']=3
                self.assertEqual(assess_candidate(plan,staged,None,None)['status'],'repair_limit_exhausted')
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.sandbox.checks.run_visible',return_value={'status':'pass','detail':''}),patch('baseline.sandbox.checks.run_oracle',return_value={'passed':True}):
                result=assess_candidate(plan,staged,None,None)
                self.assertEqual(result,{'status':'terminal','candidate':candidate,'accepted':True,'oracle_result':True})
                self.assertNotIn('feedback',result)
    def test_runners_remain_closed(self):
        from baseline.sandbox import checks
        with self.assertRaisesRegex(RuntimeError,'sandbox has not passed'): checks.run_visible('access',None,None,None,None)
        with self.assertRaisesRegex(RuntimeError,'sandbox has not passed'): checks.run_oracle('access',None,None,None,None)

    def test_repair_submission_uses_repair_budget_kind(self):
        from baseline.coordinator import submit_repair
        rootbase=ROOT/'.agent-local/f03-t04';rootbase.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=rootbase) as d:
            root=Path(d); output=root/'out';receipt=root/'receipt';output.write_bytes(b'model result')
            receipt.write_text(json.dumps({'output_sha256':hashlib.sha256(b'model result').hexdigest()}))
            req={'request_sha256':'a'*64,'command':['fake'],'receipt_path':receipt,'output_path':output,'locators':[]}
            plan={'task':'access','arm':'A','source':root,'scratch':root,'request':req,'lst_classpath':'fake','attempt':1,'comment_id':1,'evidence_stage':'runtime'}
            class FakeBudget:
                def run(self,*a,**k):self.kind=k['kind'];return {'status':'completed','global_status':'completed'}
            budget=FakeBudget()
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.remote_capability.issue',side_effect=mock_permit),patch('baseline.model_integrity.require_local_classpath'),patch('baseline.local_budget.require_budget'),patch('baseline.coordinator.artifact_preflight',return_value='mock-ticket'),patch('baseline.coordinator.apply',return_value=(root/'candidate',{})):
                result=submit_repair(plan,budget,object(),root,manifest_sha256='b'*64)
                self.assertEqual(budget.kind,'repair');self.assertFalse(result['accepted'])
    def test_stage_mutant_and_wrong_identity_rejected_before_visible(self):
        from baseline.coordinator import assess_candidate
        from baseline.inputs import model_input
        rootbase=ROOT/'.agent-local/f03-t04';rootbase.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=rootbase) as d:
            root=Path(d);candidate=root/'candidate';candidate.mkdir()
            for n in ('AccessPolicy.java','VisibleTest.java','PROMPT.md'): (candidate/n).write_text(n)
            plan={'task':'access','arm':'A','scratch':root,'attempt':0}
            hashes={n:v['sha256'] for n,v in model_input('access',candidate).items()}
            staged={'status':'candidate_staged','task':'access','arm':'A','attempt':0,'candidate':candidate,'file_sha256':hashes,'accepted':False,'oracle_result':None}
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.sandbox.checks.run_visible',return_value={'status':'pass','detail':''}) as visible,patch('baseline.sandbox.checks.run_oracle',return_value={'passed':True}) as oracle:
                (candidate/'AccessPolicy.java').write_text('mutant')
                with self.assertRaisesRegex(ValueError,'file identity mismatch'): assess_candidate(plan,staged,None,None)
                visible.assert_not_called();oracle.assert_not_called()
                (candidate/'AccessPolicy.java').write_text('AccessPolicy.java')
                variants=[{'task':'price'},{'arm':'B'},{'attempt':1},{'file_sha256':{}},{'file_sha256':{**hashes,'extra':'0'*64}},{'accepted':True}]
                for override in variants:
                    bad=dict(staged);bad.update(override)
                    with self.subTest(override=override),self.assertRaises(ValueError): assess_candidate(plan,bad,None,None)
                missing=dict(staged);del missing['oracle_result']
                with self.assertRaises(ValueError):assess_candidate(plan,missing,None,None)
                visible.assert_not_called();oracle.assert_not_called()
    def test_stage_mutation_during_checks_never_accepts(self):
        from baseline.coordinator import assess_candidate
        from baseline.inputs import model_input
        rootbase=ROOT/'.agent-local/f03-t04';rootbase.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=rootbase) as d:
            root=Path(d);candidate=root/'candidate';candidate.mkdir()
            for n in ('AccessPolicy.java','VisibleTest.java','PROMPT.md'): (candidate/n).write_text(n)
            plan={'task':'access','arm':'A','scratch':root,'attempt':0}
            staged={'status':'candidate_staged','task':'access','arm':'A','attempt':0,'candidate':candidate,'file_sha256':{n:v['sha256'] for n,v in model_input('access',candidate).items()},'accepted':False,'oracle_result':None}
            def mutate_visible(*args):
                (candidate/'AccessPolicy.java').write_text('changed during visible');return {'status':'pass','detail':''}
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.sandbox.checks.run_visible',side_effect=mutate_visible),patch('baseline.sandbox.checks.run_oracle') as oracle:
                with self.assertRaisesRegex(ValueError,'file identity mismatch'): assess_candidate(plan,staged,None,None)
                oracle.assert_not_called()
            (candidate/'AccessPolicy.java').write_text('AccessPolicy.java')
            def mutate_oracle(*args):
                (candidate/'AccessPolicy.java').write_text('changed during oracle');return {'passed':True}
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch('baseline.sandbox.checks.run_visible',return_value={'status':'pass','detail':''}),patch('baseline.sandbox.checks.run_oracle',side_effect=mutate_oracle):
                with self.assertRaisesRegex(ValueError,'file identity mismatch'): assess_candidate(plan,staged,None,None)
