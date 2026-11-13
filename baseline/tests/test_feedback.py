import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline.feedback import VisibleFeedback,candidate_digest
from baseline.model_requests import prepare_request
ROOT=Path(__file__).resolve().parents[2]
class FeedbackTest(unittest.TestCase):
    def test_repairs_only_use_matching_visible_failure_and_are_bounded(self):
        root=ROOT/'.agent-local/f03-t04';root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as d,patch('baseline.model_requests.prepare',return_value=([{'role':'user','content':'DEV'}],[])):
            scratch=Path(d); candidate=scratch/'candidate';candidate.mkdir()
            for name in ('AccessPolicy.java','VisibleTest.java','PROMPT.md'): (candidate/name).write_text(name)
            feedback=VisibleFeedback('access','A',candidate_digest('access',candidate),'test_failure','visible assertion failed')
            req=prepare_request('access','A',candidate,scratch,1,None,None,lst_classpath='unused',visible_feedback=feedback)
            msg=json.loads(req['request_path'].read_text())['messages'][-1]
            self.assertEqual(json.loads(msg['content']),{'source':'visible_test','status':'test_failure','detail':'visible assertion failed'})
            with self.assertRaises(ValueError): prepare_request('access','B',candidate,scratch,1,None,None,lst_classpath='unused',visible_feedback=feedback)
            with self.assertRaises(ValueError): prepare_request('access','A',candidate,scratch,0,None,None,lst_classpath='unused',visible_feedback=feedback)
            with self.assertRaises(ValueError): prepare_request('access','A',candidate,scratch,2,None,None,lst_classpath='unused',visible_feedback={'oracle':'secret'})
            with self.assertRaises(ValueError): prepare_request('access','A',candidate,scratch,4,None,None,lst_classpath='unused',visible_feedback=feedback)
            (candidate/'AccessPolicy.java').write_text('candidate changed')
            with self.assertRaisesRegex(ValueError,'candidate mismatch'): prepare_request('access','A',candidate,scratch,2,None,None,lst_classpath='unused',visible_feedback=feedback)
    def test_candidate_identity_rejects_extra_file(self):
        root=ROOT/'.agent-local/f03-t04';root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as d:
            candidate=Path(d)
            for name in ('AccessPolicy.java','VisibleTest.java','PROMPT.md'): (candidate/name).write_text(name)
            candidate_digest('access',candidate)
            (candidate/'Unexpected.java').write_text('class Unexpected {}')
            with self.assertRaisesRegex(ValueError,'inventory changed'): candidate_digest('access',candidate)
