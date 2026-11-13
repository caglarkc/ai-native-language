"""Real guarded assessment/coordinator with trusted fixtures and fake model stage."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from baseline import coordinator
from baseline.budget import GlobalBudget
from baseline.inputs import model_input
from baseline.sandbox.profile import ROOT,TASK_ROOT
from baseline.tests.test_budget import manifest
from baseline.tests.test_trusted_check_chain import TRUSTED_CHILD,TRUSTED_SOURCE
from metrics.harness import Ledger,initialize_authority


class TrustedCoordinatorTest(unittest.TestCase):
    def test_terminal_success_failure_and_visible_repair(self):
        TASK_ROOT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TASK_ROOT) as d:
            root=Path(d);scratch=root/'scratch';scratch.mkdir();candidates=root/'candidates';candidates.mkdir()
            def fixture(name,source):
                p=candidates/name;shutil.copytree(ROOT/'baseline/dev/access',p);(p/'AccessPolicy.java').write_text(source);return p
            good=fixture('good',TRUSTED_SOURCE)
            mutant=fixture('mutant',(ROOT/'baseline/dev/access/AccessPolicy.java').read_text())
            bad=fixture('bad','public class AccessPolicy { syntax error }')
            auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=120,gpu_limit=10)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),{'tools':100},authority_root=auth)
            real_run=budget.run;queued=[];repairs=[]
            def trusted_child(ledger_arg,command,**kwargs):
                if command[1:3]!=['-m','baseline.sandbox.check_worker']: raise AssertionError('unexpected process')
                return real_run(ledger_arg,[sys.executable,'-c',TRUSTED_CHILD,*command[-3:]],**kwargs)
            def initial(task,arm,source,scratch,budget,ledger,**kwargs):
                return {'task':task,'arm':arm,'source':source,'scratch':scratch,'attempt':0}
            def repair(task,arm,candidate,scratch,attempt,feedback,budget,ledger,**kwargs):
                repairs.append(feedback.render(task,arm))
                return {'task':task,'arm':arm,'source':candidate,'scratch':scratch,'attempt':attempt}
            def stage(plan,*args,**kwargs):
                candidate=queued.pop(0)
                return {'status':'candidate_staged','task':plan['task'],'arm':plan['arm'],'attempt':plan['attempt'],
                        'candidate':candidate,'file_sha256':{n:v['sha256'] for n,v in model_input('access',candidate).items()},
                        'accepted':False,'oracle_result':None}
            try:
                guards=(patch('baseline.sandbox.guard.require_ready'),patch('baseline.sandbox.checks.require_ready'),patch('baseline.review_guard.require_reviewed'))
                with guards[0],guards[1],guards[2],patch.object(budget,'run',side_effect=trusted_child),patch.object(coordinator,'prepare_initial',side_effect=initial),patch.object(coordinator,'prepare_repair',side_effect=repair),patch.object(coordinator,'submit_initial',side_effect=stage),patch.object(coordinator,'submit_repair',side_effect=stage):
                    def run():return coordinator.run_task('access','A',good,scratch,budget,ledger,candidates,lst_classpath='',manifest_sha256='a'*64)
                    queued[:]=[good];self.assertTrue(run()['accepted'])
                    queued[:]=[mutant];failed=run();self.assertFalse(failed['accepted']);self.assertFalse(failed['oracle_result']);self.assertNotIn('feedback',failed)
                    queued[:]=[bad,good];self.assertTrue(run()['accepted'])
                self.assertEqual(len(repairs),1);self.assertIn('compile_failure',repairs[0]);self.assertNotIn('oracle',repairs[0])
                self.assertEqual(ledger.totals()['tools'],58)
                self.assertTrue(all(row[0]=='completed' and row[1]>0 for row in ledger.db.execute('select status,wall from attempts')))
            finally:
                ledger.close();budget.close()
