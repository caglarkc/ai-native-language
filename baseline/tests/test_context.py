import json
from pathlib import Path
import tempfile
import unittest
from baseline.context import context

ROOT=Path(__file__).resolve().parents[2]
class ContextTest(unittest.TestCase):
    def test_equal_inputs_and_allowlisted_only(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            p=Path(d)
            for name in ('AccessPolicy.java','VisibleTest.java','PROMPT.md'): (p/name).write_text(name)
            (p/'not-visible.txt').write_text('task owned canary')
            loc=[{'file':'AccessPolicy.java','kind':'method','class':'AccessPolicy','method':'go','parameters':'int','index':None,'node_sha256':'a'*64}]
            a=context('access',p,loc,'A'); b=context('access',p,loc,'B')
            self.assertEqual(a[1],b[1]); self.assertNotEqual(a[0],b[0]); data=json.loads(a[1]['content'])
            self.assertEqual(set(data['files']),{'AccessPolicy.java','VisibleTest.java','PROMPT.md'})
            self.assertNotIn('task owned canary',a[1]['content'])
            loc[0]['file']='../not-visible.txt'
            with self.assertRaises(ValueError): context('access',p,loc,'B')
    def test_unknown_role_and_locator_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            with self.assertRaises(ValueError): context('access',d,[],'E')
            with self.assertRaises(ValueError): context('access',d,[{'opaque':'private'}],'A')
    def test_inspection_requires_all_source_files_and_parses_strictly(self):
        from baseline.context import inspect_records
        h='b'*64
        out='C\tAccessPolicy\t'+h+'\nM\tAccessPolicy\tgo\tint\t'+h+'\nS\tAccessPolicy\tgo\tint\t0\t'+h+'\n'
        loc=inspect_records('access',{'AccessPolicy.java':out})
        self.assertEqual([x['kind'] for x in loc],['class','method','statement'])
        with self.assertRaises(ValueError): inspect_records('price',{'Checkout.java':out})
        with self.assertRaises(ValueError): inspect_records('access',{'AccessPolicy.java':out+'bad\trow\n'})
        with self.assertRaises(ValueError): inspect_records('access',{'AccessPolicy.java':out+out})
