import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import guard

class GuardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        evidence = {}
        for key in sorted(guard.GATES):
            p = self.root / key
            p.write_text(key)
            evidence[key] = {"path": str(p), "sha256": guard.sha_file(p)}
        inputs = {}
        for key in sorted(guard.INPUTS):
            p = self.root / ("input-" + key)
            p.write_text(key)
            inputs[key] = {"path": str(p), "sha256": guard.sha_file(p)}
        self.doc = {"schema":1, "run_id":"demo-1", "mode":"synthetic_preflight",
                    "evidence":evidence, "inputs":inputs,
                    "resources":{"elapsed_seconds":600,"planned_seconds":100,
                                 "project_disk_bytes":1,"free_disk_bytes":56*1024**3,"new_spend":False}}

    def manifest(self, doc):
        path = self.root / "manifest.json"
        path.write_text(json.dumps(doc))
        return path, guard.sha_file(path)

    def test_valid_and_corruption(self):
        path, digest = self.manifest(self.doc)
        self.assertEqual(guard.inspect(path, digest, "synthetic_preflight")["run_id"], "demo-1")
        Path(self.doc["inputs"]["code"]["path"]).write_text("changed")
        with self.assertRaises(ValueError): guard.inspect(path, digest, "synthetic_preflight")

    def test_resources_and_mode(self):
        for key, value in [("elapsed_seconds",599), ("new_spend",True),
                           ("free_disk_bytes",0), ("planned_seconds",72000)]:
            doc = copy.deepcopy(self.doc)
            doc["resources"][key] = value
            with self.assertRaises(ValueError): guard.validate_document(doc, "synthetic_preflight")
        with self.assertRaises(ValueError): guard.validate_document(self.doc, "single_sft")

    def test_sft_requires_extra_gates(self):
        doc = copy.deepcopy(self.doc)
        doc["mode"] = "single_sft"
        with self.assertRaises(ValueError): guard.validate_document(doc, "single_sft")
        for gate in guard.EXTRA:
            p = self.root / gate
            p.write_text(gate)
            doc["evidence"][gate] = {"path":str(p), "sha256":guard.sha_file(p)}
        path, digest = self.manifest(doc)
        self.assertEqual(guard.inspect(path, digest, "single_sft")["mode"], "single_sft")

    def test_symlink_and_unknown_field_rejected(self):
        doc = copy.deepcopy(self.doc)
        link = self.root / "link"
        link.symlink_to(doc["inputs"]["code"]["path"])
        doc["inputs"]["code"]["path"] = str(link)
        path, digest = self.manifest(doc)
        with self.assertRaises(ValueError): guard.inspect(path, digest, "synthetic_preflight")
        doc["surprise"] = 1
        with self.assertRaises(ValueError): guard.validate_document(doc, "synthetic_preflight")

if __name__ == "__main__": unittest.main()
