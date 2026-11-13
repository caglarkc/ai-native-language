import hashlib
from pathlib import Path
import tempfile
import unittest
from baseline.adapters.diff import apply_diff
from baseline.workspace import stage

ROOT=Path(__file__).resolve().parents[2]

class WorkspaceTest(unittest.TestCase):
    def test_candidate_success_keeps_source_and_protected_test(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d); src=root/'src'; src.mkdir(); parent=root/'candidates'; parent.mkdir()
            for name,text in [('AccessPolicy.java','one\n'),('VisibleTest.java','safe\n'),('PROMPT.md','prompt\n')]: (src/name).write_text(text)
            patch='--- a/AccessPolicy.java\n+++ b/AccessPolicy.java\n@@ -1 +1 @@\n-one\n+two\n'
            candidate,hashes=stage('access',src,parent,lambda where,allow,pre:apply_diff(where,patch,allow,pre))
            self.assertEqual((src/'AccessPolicy.java').read_text(),'one\n')
            self.assertEqual((candidate/'AccessPolicy.java').read_text(),'two\n')
            self.assertEqual(hashes['VisibleTest.java'],hashlib.sha256(b'safe\n').hexdigest())
    def test_partial_write_and_protected_change_are_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d); src=root/'src'; src.mkdir(); parent=root/'candidates'; parent.mkdir()
            for name,text in [('PriceCalculator.java','one\n'),('Checkout.java','call\n'),('Receipt.java','old\n'),('VisibleTest.java','safe\n'),('PROMPT.md','prompt\n')]: (src/name).write_text(text)
            def fail_after_partial(where,allow,pre):
                (where/'PriceCalculator.java').write_text('partial\n')
                raise OSError('simulated write failure')
            with self.assertRaises(OSError): stage('price',src,parent,fail_after_partial)
            self.assertEqual((src/'PriceCalculator.java').read_text(),'one\n'); self.assertEqual((src/'Checkout.java').read_text(),'call\n'); self.assertEqual(list(parent.iterdir()),[])
            def tamper(where,allow,pre): (where/'VisibleTest.java').write_text('tampered\n')
            with self.assertRaisesRegex(ValueError,'protected'): stage('price',src,parent,tamper)
            self.assertEqual((src/'VisibleTest.java').read_text(),'safe\n'); self.assertEqual(list(parent.iterdir()),[])
    def test_only_named_new_class_can_be_added(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d); src=root/'src'; src.mkdir(); parent=root/'candidates'; parent.mkdir()
            for name in ('DependencyPlanner.java','VisibleTest.java','PROMPT.md'): (src/name).write_text('safe\n')
            def edit(where,allow,pre):
                self.assertIn('DependencyNode.java',allow); self.assertEqual(pre['DependencyNode.java'],'absent')
                (where/'DependencyNode.java').write_text('class DependencyNode {}\n')
            candidate,_=stage('planner',src,parent,edit,new_sources=['DependencyNode.java'])
            self.assertTrue((candidate/'DependencyNode.java').is_file())
            self.assertFalse((src/'DependencyNode.java').exists())
            with self.assertRaises(ValueError): stage('planner',src,parent,edit,new_sources=['../escape.java'])
