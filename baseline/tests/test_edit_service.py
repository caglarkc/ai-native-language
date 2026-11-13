import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from baseline.context import inspect_records
from baseline.edit_service import apply
from baseline.tests.test_budget import manifest
from baseline.budget import GlobalBudget
from metrics.harness import Ledger,initialize_authority

ROOT=Path(__file__).resolve().parents[2]
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home/bin'
CP=(ROOT/'.agent-local/f01-t02/cp.txt').read_text().strip()

class EditServiceTest(unittest.TestCase):
    def test_actual_ledger_counts_diff_and_lst_workers(self):
        task_root=ROOT/'.agent-local/f03-t04'; task_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=task_root) as d:
            root=Path(d); src=root/'src';src.mkdir(); candidates=root/'candidates';candidates.mkdir(); scratch=root/'scratch';scratch.mkdir(); classes=root/'classes';classes.mkdir()
            (src/'AccessPolicy.java').write_text('class AccessPolicy { int f(int v) { return v; } }\n')
            (src/'VisibleTest.java').write_text('class VisibleTest {}\n'); (src/'PROMPT.md').write_text('task')
            subprocess.run([str(JDK/'javac'),'-proc:none','-cp',CP,'-d',str(classes),str(ROOT/'baseline/adapters/LstEdit.java'),str(ROOT/'baseline/adapters/LstInspect.java')],check=True,capture_output=True)
            cp=str(classes)+os.pathsep+CP
            raw=subprocess.run([str(JDK/'java'),'-cp',cp,'LstInspect',str(src/'AccessPolicy.java')],check=True,capture_output=True,text=True).stdout
            loc=inspect_records('access',{'AccessPolicy.java':raw})
            method=next(x for x in loc if x['kind']=='method' and x['method']=='f')
            op={'kind':'replace_body','file':'AccessPolicy.java','class':'AccessPolicy','method':'f','parameters':method['parameters'],'node_sha256':method['node_sha256'],'snippet':'{ return v + 1; }'}
            patch='--- a/AccessPolicy.java\n+++ b/AccessPolicy.java\n@@ -1 +1 @@\n-class AccessPolicy { int f(int v) { return v; } }\n+class AccessPolicy { int f(int v) { return v + 1; } }\n'
            auth=root/'authority'; initialize_authority(auth); g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ma=manifest('access','A'); mb=manifest('access','B')
            a=Ledger(root/'a.sqlite',ma,authority_root=auth); b=Ledger(root/'b.sqlite',mb,authority_root=auth)
            try:
                ca,_=apply('access','A',src,candidates,scratch,patch,loc,g,a,lst_classpath=cp)
                cb,_=apply('access','B',src,candidates,scratch,json.dumps({'operations':[op]}),loc,g,b,lst_classpath=cp)
                self.assertIn('return v + 1;', (ca/'AccessPolicy.java').read_text())
                self.assertIn('return v + 1;', (cb/'AccessPolicy.java').read_text())
                self.assertIn('return v;', (src/'AccessPolicy.java').read_text())
                self.assertEqual(a.totals()['tools'],1); self.assertEqual(b.totals()['tools'],1)
                self.assertEqual((ca/'VisibleTest.java').read_text(),(cb/'VisibleTest.java').read_text())
                self.assertEqual(list(scratch.iterdir()),[])
                before=set(candidates.iterdir())
                cls=next(x for x in loc if x['kind']=='class' and x['class']=='AccessPolicy')
                first={'kind':'add_method','file':'AccessPolicy.java','class':'AccessPolicy','method':'extra','parameters':None,'node_sha256':cls['node_sha256'],'snippet':'int extra() { return 0; }'}
                second=dict(op); second['snippet']='not Java'
                with self.assertRaises(RuntimeError):
                    apply('access','B',src,candidates,scratch,json.dumps({'operations':[first,second]}),loc,g,b,lst_classpath=cp)
                self.assertEqual(set(candidates.iterdir()),before)
                self.assertEqual(b.totals()['tools'],3)
                self.assertIn('return v;', (src/'AccessPolicy.java').read_text())
                self.assertEqual(list(scratch.iterdir()),[])
            finally: g.close(); a.close(); b.close()
