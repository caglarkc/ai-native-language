import json
import unittest
from pathlib import Path
from baseline import remote_protocol as p

ROOT = Path(__file__).resolve().parents[2]

class RemoteProtocolTests(unittest.TestCase):
    def test_same_context_both_arms(self):
        source = ROOT / 'baseline/dev/access'
        a = json.loads(p.request('access', source, [], 'A'))
        b = json.loads(p.request('access', source, [], 'B'))
        self.assertEqual(a['messages'][1], b['messages'][1])
        self.assertNotEqual(a['messages'][0], b['messages'][0])
        self.assertEqual(a['model'], b['model'])
        self.assertEqual(a['max_tokens'], b['max_tokens'])

    def test_source_scope_rejects_other_directories(self):
        with self.assertRaises(ValueError):
            p.request('access', ROOT, [], 'A')

    def test_failure_and_usage_remain_visible(self):
        good = p.response(b'{"choices":[{"finish_reason":"stop","message":{"content":"x"}}],"usage":{"prompt_tokens":5,"completion_tokens":2,"total_tokens":7}}')
        truncated = p.response(b'{"choices":[{"finish_reason":"length","message":{"content":"partial"}}],"usage":{"prompt_tokens":4,"completion_tokens":3,"total_tokens":7}}')
        invalid = p.response(b'{"choices":[],"choices":[]}')
        self.assertEqual(good['content'], 'x')
        self.assertEqual(truncated['status'], 'model_truncated')
        self.assertIsNone(truncated['content'])
        self.assertEqual(invalid['status'], 'invalid_envelope')
        total = p.aggregate([good, truncated, invalid])
        self.assertEqual(total['calls'], 3)
        self.assertIsNone(total['usage']['total_tokens'])
        self.assertIsNone(total['remote_gpu_seconds'])
        self.assertIsNone(p.aggregate([{'usage':None}])['usage']['total_tokens'])
        self.assertEqual(total['statuses'], ['complete', 'model_truncated', 'invalid_envelope'])

    def test_invalid_counts_and_response(self):
        raw = b'{"usage":{"total_tokens":true},"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
        self.assertIsNone(p.response(raw)['usage']['total_tokens'])
        self.assertEqual(p.response(b'not json')['status'], 'invalid_envelope')
        self.assertEqual(p.response(b'x' * (p.MAX_RESPONSE_BYTES + 1))['status'], 'response_too_large')

if __name__ == '__main__': unittest.main()

class RepairContextTests(unittest.TestCase):
    def test_candidate_feedback_is_bound_and_protected(self):
        import shutil
        import tempfile
        from baseline.feedback import VisibleFeedback,candidate_digest
        root=ROOT/'.agent-local/f03-t04';root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as d:
            candidate=Path(d)/'candidate';shutil.copytree(ROOT/'baseline/dev/access',candidate)
            feedback=VisibleFeedback('access','B',candidate_digest('access',candidate),'test_failure','visible only')
            payload=json.loads(p.request('access',candidate,[],'B',feedback))
            self.assertEqual(json.loads(payload['messages'][2]['content'])['source'],'visible_test')
            (candidate/'PROMPT.md').write_text('changed')
            with self.assertRaises(ValueError): p.request('access',candidate,[],'B',feedback)
