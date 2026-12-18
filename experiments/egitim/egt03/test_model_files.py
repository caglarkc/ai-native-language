import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import model_files as m

class ModelTests(unittest.TestCase):
    def test_fake_index_integrity_and_revision(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shard = "model-00001-of-00005.safetensors"
            index = json.dumps({"weight_map": {"layer": shard}}).encode()
            (root / shard).write_bytes(b"synthetic")
            (root / "model.safetensors.index.json").write_bytes(index)
            digest = lambda b: hashlib.sha256(b).hexdigest()
            hashes = {shard: digest(b"synthetic"), "model.safetensors.index.json": digest(index)}
            with patch.dict(m.DIGESTS, hashes, clear=True), patch.dict(m.SHARDS, {shard: hashes[shard]}, clear=True):
                self.assertTrue(m.verify(root, m.REVISION))
                with self.assertRaises(ValueError): m.verify(root, "bad")
                (root / "extra").touch()
                with self.assertRaises(ValueError): m.verify(root, m.REVISION)
                (root / "extra").unlink()
                (root / shard).write_bytes(b"changed")
                with self.assertRaises(ValueError): m.verify(root, m.REVISION)

    def test_fake_wrong_index(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shard = "model-00001-of-00005.safetensors"
            index = json.dumps({"weight_map": {"layer": "../bad"}}).encode()
            (root / shard).write_bytes(b"x")
            (root / "model.safetensors.index.json").write_bytes(index)
            hashes = {shard: hashlib.sha256(b"x").hexdigest(), "model.safetensors.index.json": hashlib.sha256(index).hexdigest()}
            with patch.dict(m.DIGESTS, hashes, clear=True), patch.dict(m.SHARDS, {shard: hashes[shard]}, clear=True):
                with self.assertRaises(ValueError): m.verify(root, m.REVISION)

if __name__ == "__main__": unittest.main()
