import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from baseline.model_integrity import _verify_files,verify_9b
ROOT=Path(__file__).resolve().parents[2]
class ModelIntegrityTest(unittest.TestCase):
    def test_hash_inventory_size_and_links(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d)/'model';root.mkdir();p=root/'a';p.write_bytes(b'example'); meta={'a':{'size':7,'sha256':hashlib.sha256(b'example').hexdigest()}}
            self.assertEqual(_verify_files(root,meta,20),7)
            with self.assertRaises(ValueError): _verify_files(root,meta,6)
            p.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'digest mismatch'): _verify_files(root,meta,20)
            p.unlink(); outside=Path(d)/'outside'; outside.write_bytes(b'example'); os.link(outside,p)
            with self.assertRaisesRegex(ValueError,'unsafe artifact'): _verify_files(root,meta,20)
            p.unlink();p.symlink_to(outside)
            with self.assertRaises(OSError): _verify_files(root,meta,20)
    def test_incomplete_manifest_rejected_without_download(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            with self.assertRaisesRegex(ValueError,'identity mismatch'): verify_9b(d,{'model':'other','revision':'x','files':{}})
    def test_predownload_identity_contains_only_known_hashes(self):
        from baseline.model_integrity import verify_identity
        identity=json.loads((ROOT/'docs/experiments/F03-T04-model-identity.json').read_text())
        self.assertTrue(verify_identity(identity))
        self.assertNotIn('sha256',identity['files']['vocab.json'])
        identity['files']['vocab.json']['sha256']=None
        with self.assertRaisesRegex(ValueError,'identity metadata mismatch'):verify_identity(identity)
    def test_provider_git_blob_identity_is_distinct_from_sha256(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d);data=b'example';(root/'a').write_bytes(data)
            meta={'a':{'size':len(data),'sha256':hashlib.sha256(data).hexdigest()}}
            oid=hashlib.sha1(b'blob 7\0'+data).hexdigest()
            self.assertEqual(_verify_files(root,meta,20,{'a':(7,oid)}),7)
            with self.assertRaisesRegex(ValueError,'Git blob mismatch'): _verify_files(root,meta,20,{'a':(7,'0'*40)})
            with self.assertRaisesRegex(ValueError,'Git blob size mismatch'): _verify_files(root,meta,20,{'a':(6,oid)})
    def test_all_task_owned_files_count_and_symlink_fail(self):
        from baseline.model_integrity import task_storage_bytes
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d);(root/'cache').mkdir();(root/'cache'/'piece').write_bytes(b'12345');(root/'output').write_bytes(b'123')
            self.assertEqual(task_storage_bytes(root,8),8)
            with self.assertRaisesRegex(ValueError,'limit exceeded'): task_storage_bytes(root,7)
            (root/'link').symlink_to(root/'output')
            with self.assertRaisesRegex(ValueError,'unsafe task storage'): task_storage_bytes(root,8)

    def test_stat_snapshot_changes_and_rejects_symlink(self):
        from baseline.model_integrity import FILES,artifact_snapshot
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d)
            for name in FILES: (root/name).write_bytes(b'a')
            first=artifact_snapshot(root)
            (root/'README.md').write_bytes(b'changed')
            self.assertNotEqual(first,artifact_snapshot(root))
            (root/'README.md').unlink();(root/'README.md').symlink_to(root/'config.json')
            with self.assertRaisesRegex(ValueError,'unsafe model artifact'): artifact_snapshot(root)

    def test_headroom_rejects_insufficient_free_space(self):
        from baseline.model_integrity import require_task_headroom
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            with patch('shutil.disk_usage',return_value=SimpleNamespace(free=0)):
                with self.assertRaisesRegex(ValueError,'insufficient free disk'): require_task_headroom(d,1)
