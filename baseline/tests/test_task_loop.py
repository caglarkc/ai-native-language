"""Coordinator transitions; model and assessment are deliberately mocked."""
import unittest
import subprocess
import sys
from unittest.mock import patch
from baseline import coordinator


class TaskLoopTest(unittest.TestCase):
    def test_import_during_guard_patch_does_not_leave_guard_open(self):
        code='''from unittest.mock import patch
with patch('baseline.sandbox.guard.require_ready'):
 import baseline.sandbox.checks as checks
try:
 checks.require_ready()
except RuntimeError:
 pass
else:
 raise SystemExit('guard override leaked')
'''
        subprocess.run([sys.executable,'-c',code],check=True,capture_output=True,timeout=10)
    def test_guard_closed_before_preparation(self):
        with patch.object(coordinator,'prepare_initial') as prepare:
            with self.assertRaisesRegex(RuntimeError,'sandbox has not passed'):
                coordinator.run_task('access','A',None,None,None,None,None,lst_classpath='',manifest_sha256='a'*64)
            prepare.assert_not_called()
    def test_three_repairs_and_terminal_stop(self):
        prepares=[];submits=[]
        def initial(*a,**k):return {'attempt':0}
        def repair(task,arm,candidate,scratch,attempt,feedback,budget,ledger,**kwargs):
            prepares.append((attempt,feedback));return {'attempt':attempt}
        def submit(plan,*a,**k):submits.append(plan['attempt']);return {}
        def assess(plan,*a):
            attempt=plan['attempt']
            return {'status':'repair_limit_exhausted' if attempt==3 else 'needs_repair','candidate':'trusted','feedback':'visible','accepted':False,'oracle_result':None}
        with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'),patch.object(coordinator,'prepare_initial',side_effect=initial),patch.object(coordinator,'prepare_repair',side_effect=repair),patch.object(coordinator,'submit_initial',side_effect=submit),patch.object(coordinator,'submit_repair',side_effect=submit),patch.object(coordinator,'assess_candidate',side_effect=assess):
            result=coordinator.run_task('access','A',None,None,None,None,None,lst_classpath='',manifest_sha256='a'*64)
        self.assertEqual(submits,[0,1,2,3]);self.assertEqual(prepares,[(1,'visible'),(2,'visible'),(3,'visible')]);self.assertEqual(result['status'],'repair_limit_exhausted')
