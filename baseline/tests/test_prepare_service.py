import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from baseline.budget import GlobalBudget
from baseline.prepare_service import prepare
from baseline.tests.test_budget import manifest
from metrics.harness import Ledger,initialize_authority

ROOT=Path(__file__).resolve().parents[2]
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home/bin'
CP=(ROOT/'.agent-local/f01-t02/cp.txt').read_text().strip()
class PrepareServiceTest(unittest.TestCase):
    def test_equal_context_from_budgeted_inspections(self):
        task_root=ROOT/'.agent-local/f03-t04'; task_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=task_root) as d:
            root=Path(d); src=root/'src';src.mkdir(); scratch=root/'scratch';scratch.mkdir(); classes=root/'classes';classes.mkdir()
            (src/'AccessPolicy.java').write_text('class AccessPolicy { int f(int v) { return v; } }\n')
            (src/'VisibleTest.java').write_text('class VisibleTest {}\n'); (src/'PROMPT.md').write_text('task')
            subprocess.run([str(JDK/'javac'),'-proc:none','-cp',CP,'-d',str(classes),str(ROOT/'baseline/adapters/LstEdit.java'),str(ROOT/'baseline/adapters/LstInspect.java')],check=True,capture_output=True)
            cp=str(classes)+os.pathsep+CP
            auth=root/'authority';initialize_authority(auth);g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('access','A'),authority_root=auth);b=Ledger(root/'b.sqlite',manifest('access','B'),authority_root=auth)
            try:
                a_messages,a_loc=prepare('access','A',src,scratch,g,a,lst_classpath=cp)
                b_messages,b_loc=prepare('access','B',src,scratch,g,b,lst_classpath=cp)
                self.assertEqual(a_messages[1],b_messages[1]); self.assertEqual(a_loc,b_loc)
                self.assertEqual(a.totals()['tools'],1);self.assertEqual(b.totals()['tools'],1)
                self.assertEqual(list(scratch.iterdir()),[])
            finally: g.close();a.close();b.close()
