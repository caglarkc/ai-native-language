import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import worker_envelope as e
from test_supervisor import create_request
from single_run import EnvironmentalInterruption

class Tests(unittest.TestCase):
    def test_config_corruption_and_fields(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); req=create_request(root); data=json.loads(req.read_text())
            config=e.validate(data,root)
            self.assertEqual(config["run_id"],"r")
            altered=copy.deepcopy(data); altered["config_sha256"]="0"*64
            with self.assertRaises(ValueError): e.validate(altered,root)
            Path(config["files"]["lease"]["path"]).write_text("corrupt")
            with self.assertRaises(ValueError): e.validate(data,root)

    def test_terminal_requires_verified_checkpoint(self):
        verifier=Mock(return_value={"step":32})
        result=e.receipt_to_single_run({"run_id":"r","status":"complete","checkpoint":"cp"},"r",verifier,EnvironmentalInterruption)
        self.assertEqual(result["step"],32)
        verifier.return_value={"step":16}
        with self.assertRaises(EnvironmentalInterruption) as cm:
            e.receipt_to_single_run({"run_id":"r","status":"environmental_interruption","checkpoint":"cp"},"r",verifier,EnvironmentalInterruption)
        self.assertEqual(cm.exception.checkpoint["step"],16)
        with self.assertRaises(ValueError):
            e.receipt_to_single_run({"run_id":"wrong","status":"complete","checkpoint":"cp"},"r",verifier,EnvironmentalInterruption)

if __name__ == "__main__": unittest.main()
