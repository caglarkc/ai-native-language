import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from baseline.adapters.diff import apply_diff

class DiffTest(unittest.TestCase):
    def test_valid_and_preimage(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'A.java'; p.write_text('first\nsecond\n')
            digest=hashlib.sha256(p.read_bytes()).hexdigest()
            patch='--- a/A.java\n+++ b/A.java\n@@ -1,2 +1,2 @@\n first\n-second\n+changed\n'
            apply_diff(t,patch,{'A.java'},{'A.java':digest})
            self.assertEqual(p.read_text(),'first\nchanged\n')
            with self.assertRaises(ValueError): apply_diff(t,patch,{'A.java'},{'A.java':digest})

    def test_fail_closed_and_links(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); p=root/'A.java'; p.write_text('one\n')
            h=hashlib.sha256(p.read_bytes()).hexdigest()
            patch='--- a/A.java\n+++ b/A.java\n@@ -1 +1 @@\n-one\n+two\n--- a/../outside.java\n+++ b/../outside.java\n@@ -1 +1 @@\n-a\n+b\n'
            with self.assertRaises(ValueError): apply_diff(root,patch,{'A.java'},{'A.java':h})
            self.assertEqual(p.read_text(),'one\n')
            os.link(p,root/'other')
            with self.assertRaises(ValueError): apply_diff(root,patch.split('--- a/../')[0],{'A.java'},{'A.java':h})

if __name__ == '__main__': unittest.main()
