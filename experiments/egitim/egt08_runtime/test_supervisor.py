import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import supervisor

class Tests(unittest.TestCase):
    def test_rejects_unpinned_and_unauthorized(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text("pass")
            safety=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path="l",lease_sha="s",manifest_sha="m",authorization_path="a",authorization_sha="s",phase_seconds=10,predicted_bytes=1,worker_path=worker,worker_sha="0"*64,request={"run_id":"r","phase":"start","resume":None},safety=safety,verify_bundles=Mock(),verify_capsule=Mock())
            with self.assertRaises(ValueError): supervisor.launch(**kw)
            kw["worker_sha"]=hashlib.sha256(worker.read_bytes()).hexdigest(); kw["verify_capsule"].side_effect=ValueError("unapproved")
            with self.assertRaises(ValueError): supervisor.launch(**kw)
            self.assertFalse((root/"r.start.supervisor-claim").exists())
    def test_no_automatic_retry(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text("import sys; sys.exit(2)")
            safety=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path="l",lease_sha="s",manifest_sha="m",authorization_path="a",authorization_sha="s",phase_seconds=10,predicted_bytes=1,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request={"run_id":"r","phase":"start","resume":None},safety=safety,verify_bundles=Mock(),verify_capsule=Mock())
            with self.assertRaises(RuntimeError): supervisor.launch(**kw)
            with self.assertRaises(FileExistsError): supervisor.launch(**kw)
if __name__ == "__main__": unittest.main()
