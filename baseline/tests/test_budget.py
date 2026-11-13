import sys
import tempfile
import unittest
from pathlib import Path
from metrics.harness import Ledger, initialize_authority
from baseline.budget import GlobalBudget

ROOT=Path(__file__).resolve().parents[2]
def manifest(task,arm):
    m=dict.fromkeys(('repository','dataset','core_bundle','model_bundle','event_version','codebook','compiler','runtime','host','precision','batching','cache','seed','oracle'))
    m.update(schema_version='1.0',run_id='budget-test',task_id=task,arm=arm,protocol='test')
    return m

class BudgetTest(unittest.TestCase):
    def test_shared_budget_persists_across_ledgers(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
            b=Ledger(root/'b.sqlite',manifest('x','B'),authority_root=auth)
            try:
                receipt=root/'receipt.json'
                code="import json;open(%r,'w').write(json.dumps({'status':'completed','synchronization_confirmed':True}))" % str(receipt)
                r=g.run(a,[sys.executable,'-c',code],task='x',arm='A',gpu=True,gpu_receipt=receipt)
                self.assertEqual(r['status'],'completed'); self.assertGreater(r['gpu_allocated_wall_upper_seconds'],0)
                g.close(); g=GlobalBudget(auth,'budget-test',wall_limit=30,gpu_limit=10)
                r=g.run(b,[sys.executable,'-c','raise SystemExit(7)'],task='x',arm='B')
                self.assertEqual(r['status'],'failed')
                self.assertEqual(g.db.execute('select count(*) from reservations').fetchone()[0],2)
                totals=g.finalize(); self.assertGreater(totals['gpu_process_wall_upper_seconds'],0)
                with self.assertRaises(RuntimeError): g.run(b,[sys.executable,'-c','pass'],task='x',arm='B')
            finally: g.close(); a.close(); b.close()

    def test_interrupted_global_fails_closed(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d); auth=root/'authority'; initialize_authority(auth)
            g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('x','A'),authority_root=auth)
            try:
                r=g.run(a,[sys.executable,'-c','import time;time.sleep(2)'],task='x',arm='A',gpu=True,timeout=.3,gpu_receipt=root/'never.json')
                self.assertEqual(r['status'],'timeout')
                self.assertIsNone(r['global_gpu_process_wall_upper_seconds'])
                with self.assertRaises(RuntimeError): g.finalize()
                with self.assertRaises(RuntimeError): g.run(a,[sys.executable,'-c','pass'],task='x',arm='A')
            finally: g.close(); a.close()
