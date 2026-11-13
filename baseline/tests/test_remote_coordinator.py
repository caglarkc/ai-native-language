import os
from pathlib import Path
import unittest
import tempfile
from contextlib import nullcontext
from unittest.mock import patch
from baseline import remote_coordinator as c
from baseline.feedback import VisibleFeedback

class RemoteCoordinatorTest(unittest.TestCase):
    def test_three_repairs_preserve_usage_and_visible_feedback(self):
        calls=[]
        def pipe():
            r,w=os.pipe(); os.close(w); return r
        def submit(task,arm,source,locators,scratch,budget,ledger,fd,*,comment_id,attempt,feedback):
            calls.append((attempt,feedback))
            return {'receipt':{'status':'complete','roundtrip_seconds':1.,'response':{'finish_reason':'stop','usage':{'total_tokens':10},'content':'model output'}}}
        def assess(plan,stage,budget,ledger):
            if plan['attempt']<3:
                return {'status':'needs_repair','feedback':VisibleFeedback('access','A','a'*64,'test_failure','visible'),'accepted':False,'oracle_result':None}
            return {'status':'repair_limit_exhausted','accepted':False,'oracle_result':None}
        with tempfile.TemporaryDirectory() as scratch, patch('baseline.remote_gpu_policy.require_supported'), patch('baseline.guard_context.coordinator',return_value=nullcontext()), patch('baseline.sandbox.guard.require_ready'), patch('baseline.review_guard.require_reviewed'), \
             patch.object(c,'require_task_headroom'), patch.object(c,'prepare',return_value=([],[])), patch.object(c.remote_submit,'submit',side_effect=submit), \
             patch.object(c,'apply',return_value=(Path('/candidate'),{})), patch.object(c,'assess_candidate',side_effect=assess), \
             patch.object(c,'candidate_digest',return_value='a'*64):
            result=c.run_task('access','A',scratch,'/candidates',None,None,pipe,lst_classpath='fixture',comment_id=1)
        self.assertEqual([x[0] for x in calls],[0,1,2,3])
        self.assertIsNone(calls[0][1]); self.assertTrue(all(x[1].detail=='' for x in calls[1:]))
        self.assertEqual(result['status'],'repair_limit_exhausted'); self.assertFalse(result['accepted'])
        self.assertEqual([x['usage']['total_tokens'] for x in result['events']],[10,10,10,10])
        self.assertIsNone(result['remote_gpu_seconds'])

    def test_truncation_is_terminal_and_never_applied(self):
        def pipe():
            r,w=os.pipe(); os.close(w); return r
        response={'receipt':{'status':'model_truncated','roundtrip_seconds':2.,'response':{'finish_reason':'length','usage':None}}}
        with tempfile.TemporaryDirectory() as scratch, patch('baseline.remote_gpu_policy.require_supported'), patch('baseline.guard_context.coordinator',return_value=nullcontext()), patch('baseline.sandbox.guard.require_ready'), patch('baseline.review_guard.require_reviewed'), \
             patch.object(c,'require_task_headroom'), patch.object(c,'prepare',return_value=([],[])), patch.object(c.remote_submit,'submit',return_value=response), \
             patch.object(c,'apply') as apply:
            result=c.run_task('access','B',scratch,'/candidates',None,None,pipe,lst_classpath='fixture',comment_id=1)
        apply.assert_not_called(); self.assertEqual(result['status'],'model_truncated')
        self.assertEqual(result['events'][0]['finish_reason'],'length')

if __name__=='__main__': unittest.main()

class InterruptedResultTest(unittest.TestCase):
    def test_uncertain_response_is_saved_without_body_and_still_raises(self):
        import json
        def pipe():
            r,w=os.pipe();os.close(w);return r
        with tempfile.TemporaryDirectory() as scratch:
            path=Path(scratch)/'access-A-0-remote.result.json'
            path.write_text(json.dumps({'status':'provider_pending','http_status':202,'roundtrip_seconds':1.5,
                                        'response':{'usage':{'prompt_tokens':4,'total_tokens':None},'content':'do not copy'},
                                        'provider_work_may_continue':True}))
            with patch('baseline.remote_gpu_policy.require_supported'),patch('baseline.guard_context.coordinator',return_value=nullcontext()), \
                 patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'), \
                 patch.object(c,'require_task_headroom'),patch.object(c,'prepare',return_value=([],[])), \
                 patch.object(c.remote_submit,'submit',side_effect=RuntimeError('unresolved')):
                with self.assertRaisesRegex(RuntimeError,'unresolved'):
                    c.run_task('access','A',scratch,'/candidates',None,None,pipe,lst_classpath='fixture',comment_id=1)
            text=(Path(scratch)/'access-A-remote-summary.json').read_text();result=json.loads(text)
            self.assertEqual(result['status'],'interrupted');self.assertEqual(result['events'][0]['http_status'],202)
            self.assertEqual(result['events'][0]['provider_status'],'provider_pending')
            self.assertEqual(result['events'][0]['usage']['prompt_tokens'],4)
            self.assertNotIn('do not copy',text);self.assertIsNone(result['gpu_seconds'])
