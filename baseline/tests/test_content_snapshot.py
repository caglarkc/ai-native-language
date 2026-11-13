import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline import content_snapshot as c

class ContentSnapshotTest(unittest.TestCase):
    def test_only_predownload_stage_may_omit_runtime_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);folder=root/'docs/experiments';folder.mkdir(parents=True);(folder/'identity').write_bytes(b'metadata')
            names={'docs/experiments/identity','docs/experiments/F03-T04-model-manifest.json'}
            with patch.object(c,'ROOT',root),patch.object(c,'REQUIRED',names):
                self.assertEqual(set(c.collect(stage='predownload')) ,{'docs/experiments/identity'})
                with self.assertRaises(OSError):c.collect()
                with self.assertRaises(ValueError):c.collect(stage='unknown')
    def test_hash_change_missing_symlink_and_hardlink(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);folder=root/'safe';folder.mkdir();p=folder/'prompt';p.write_bytes(b'first')
            with patch.object(c,'ROOT',root),patch.object(c,'REQUIRED',{'safe/prompt'}):
                self.assertEqual(c.collect(),{'safe/prompt':hashlib.sha256(b'first').hexdigest()})
                p.write_bytes(b'second');self.assertNotEqual(c.collect()['safe/prompt'],hashlib.sha256(b'first').hexdigest())
                p.unlink()
                with self.assertRaises(OSError):c.collect()
                outside=root/'outside';outside.write_bytes(b'other');p.symlink_to(outside)
                with self.assertRaises(OSError):c.collect()
                p.unlink();os.link(outside,p)
                with self.assertRaises(ValueError):c.collect()
    def test_parent_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);actual=root/'actual';actual.mkdir();(actual/'prompt').write_text('x');(root/'safe').symlink_to(actual,target_is_directory=True)
            with patch.object(c,'ROOT',root),patch.object(c,'REQUIRED',{'safe/prompt'}):
                with self.assertRaises(ValueError):c.collect()

class RemoteContentTest(unittest.TestCase):
    def test_remote_set_is_independent_and_hash_bound(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'remote').write_text('one')
            with patch.object(c,'ROOT',root),patch.object(c,'REMOTE_REQUIRED',{'remote'}):
                before=c.collect(stage='remote')
                (root/'remote').write_text('two')
                self.assertNotEqual(before,c.collect(stage='remote'))
                (root/'remote').unlink()
                with self.assertRaises(OSError):c.collect(stage='remote')
