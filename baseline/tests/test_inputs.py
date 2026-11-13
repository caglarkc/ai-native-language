import os
from pathlib import Path
import tempfile
import unittest
from baseline.inputs import model_input
ROOT=Path(__file__).resolve().parents[2]
class InputTest(unittest.TestCase):
    def test_only_allowlist_and_links_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d)
            for name in ('AccessPolicy.java','VisibleTest.java','PROMPT.md'): (root/name).write_text(name)
            (root/'DO_NOT_READ').write_text('task-owned canary')
            self.assertEqual(set(model_input('access',root)),{'AccessPolicy.java','VisibleTest.java','PROMPT.md'})
            (root/'AccessPolicy.java').unlink(); (root/'AccessPolicy.java').symlink_to(root/'DO_NOT_READ')
            with self.assertRaises(OSError): model_input('access',root)
            (root/'AccessPolicy.java').unlink(); os.link(root/'DO_NOT_READ',root/'AccessPolicy.java')
            with self.assertRaises(ValueError): model_input('access',root)
