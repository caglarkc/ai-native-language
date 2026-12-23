import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import production_bundle as p

class Tests(unittest.TestCase):
    def test_sft_and_fit_validator_are_explicit_sources(self):
        self.assertIn("experiments/egitim/egt04_05/sft.py",p.FILES)
        self.assertIn("experiments/egitim/egt08_runtime/fit_gate.py",p.FILES)

    def test_exact_bundle_and_shared_contract(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); files={}
            for name in p.FILES:
                f=root/name; f.parent.mkdir(parents=True,exist_ok=True); f.write_text(name)
                files[name]=hashlib.sha256(f.read_bytes()).hexdigest()
            manifest=root/"manifest.json"; manifest.write_text(json.dumps({"schema":1,"files":files}))
            digest=hashlib.sha256(manifest.read_bytes()).hexdigest(); shared=Mock()
            self.assertTrue(p.verify(root,manifest,digest,shared,"shared","pin"))
            shared.verify_bundle.assert_called_once()
            with self.assertRaises(ValueError): p.verify(root,manifest,"0"*64,shared,"shared","pin")
            (root/"experiments/egitim/egt04_05/sft.py").write_text("changed")
            with self.assertRaises(ValueError): p.verify(root,manifest,digest,shared,"shared","pin")
if __name__ == "__main__": unittest.main()
