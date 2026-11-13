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
