"""Trusted test fixture only: real Ledger, worker, observer, sandbox and Java.

The production guard remains closed. This test replaces the child entry point
solely to patch that guard for the task-owned benign access fixture; never use
this test hook to evaluate generated or otherwise untrusted code.
"""
import base64
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from baseline.budget import GlobalBudget
from baseline.oracles.controller import CASES
from baseline.sandbox import checks
from baseline.sandbox.profile import ROOT,TASK_ROOT
from baseline.tests.test_budget import manifest
from metrics.harness import Ledger,initialize_authority

TRUSTED_SOURCE='''public class AccessPolicy {
 public record User(boolean active, boolean exportPermission) {}
 public record Document(boolean readable, boolean archived) {}
 public static boolean canExport(User u, Document d) {
  return u.active() && u.exportPermission() && d.readable() && !d.archived();
 }
}'''
# A test-local child patches only the guard; check_worker.execute and observe
# remain the genuine implementations, and the real Ledger owns this process group.
TRUSTED_CHILD='''import sys
from unittest.mock import patch
from baseline.sandbox.check_worker import execute
with patch('baseline.sandbox.guard.require_ready'):
    execute(*sys.argv[1:])
'''

class TrustedCheckChainTest(unittest.TestCase):
    def test_real_sandbox_ledger_and_oracle_comparison(self):
        TASK_ROOT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TASK_ROOT) as d:
            root=Path(d);candidate=root/'candidate';shutil.copytree(ROOT/'baseline/dev/access',candidate)
            (candidate/'AccessPolicy.java').write_text(TRUSTED_SOURCE)
            scratch=root/'scratch';scratch.mkdir();auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=120,gpu_limit=10)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=auth)
            real_run=budget.run
            calls=[]
            def trusted_child(ledger_arg,command,**kwargs):
                self.assertEqual(command[1:3],['-m','baseline.sandbox.check_worker'])
                result=real_run(ledger_arg,[sys.executable,'-c',TRUSTED_CHILD,*command[-3:]],**kwargs)
                calls.append(result)
                return result
            try:
                with patch('baseline.sandbox.checks.require_ready'),patch.object(budget,'run',side_effect=trusted_child):
                    visible=checks.run_visible('access',candidate,scratch,budget,ledger)
                    oracle=checks.run_oracle('access',candidate,scratch,budget,ledger)
                    # The original trusted fixture lacks the archived check: the
                    # independent expected values must reject it.
                    (candidate/'AccessPolicy.java').write_bytes((ROOT/'baseline/dev/access/AccessPolicy.java').read_bytes())
                    negative=checks.run_oracle('access',candidate,scratch,budget,ledger)
                    # Trusted slow initializer exercises the real observer timeout.
                    (candidate/'AccessPolicy.java').write_text(TRUSTED_SOURCE.replace('public class AccessPolicy {','public class AccessPolicy { static { try { Thread.sleep(7000); } catch (InterruptedException e) { throw new RuntimeException(e); } }'))
                    timed=checks.run_visible('access',candidate,scratch,budget,ledger)
                self.assertEqual(visible,{'status':'pass','detail':''});self.assertEqual(oracle,{'passed':True})
                self.assertEqual(negative,{'passed':False});self.assertEqual(timed['status'],'timeout')
                self.assertEqual(len(calls),38)
                self.assertTrue(all(x['status']==x['global_status']=='completed' and x['wall_seconds']>0 and type(x['child_pid']) is int for x in calls))
                self.assertGreaterEqual(calls[-1]['wall_seconds'],5)
                self.assertEqual(ledger.totals()['tools'],38)
                rows=ledger.db.execute('select component,status,wall,exit_code,gpu_declared from attempts order by id').fetchall()
                self.assertEqual([r[0] for r in rows].count('visible_test'),4);self.assertEqual([r[0] for r in rows].count('oracle'),34)
                self.assertTrue(all(r[1]=='completed' and r[2]>0 and r[3]==0 and r[4]==0 for r in rows))
                receipts=list(scratch.glob('*/*.receipt.json'));self.assertEqual(len(receipts),38)
                results=[json.loads(p.read_text())['result'] for p in receipts]
                self.assertEqual([r['status'] for r in results].count('timeout'),1)
                self.assertTrue(all(r['status'] in ('completed','timeout') and r['rss_samples']>0 and r['child_pid']>0 for r in results))
                # The actual Launcher output is parsed independently, not trusted as PASS.
                records=[base64.b64decode(r['stdout']) for r in results if r['stdout']]
                self.assertEqual(len(records),2*len(CASES['access']))
                self.assertTrue(all(len(x.splitlines())==1 and x.count(b':')==2 for x in records))
                self.assertNotIn('feedback',oracle)
            finally:
                ledger.close();budget.close()
