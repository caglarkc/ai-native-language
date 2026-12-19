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
            request=root/"request.json"; request.write_text('{"run_id":"r","phase":"start","resume":null}'); safety=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path="l",lease_sha="s",manifest_sha="m",authorization_path="a",authorization_sha="s",phase_seconds=10,predicted_bytes=1,worker_path=worker,worker_sha="0"*64,request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=safety,verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=Mock())
            with self.assertRaises(ValueError): supervisor.launch(**kw)
            kw["worker_sha"]=hashlib.sha256(worker.read_bytes()).hexdigest(); kw["verify_capsule"].side_effect=ValueError("unapproved")
            with self.assertRaises(ValueError): supervisor.launch(**kw)
            self.assertFalse((root/"r.start.supervisor-claim").exists())
    def test_no_automatic_retry(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text("import sys; sys.exit(2)")
            request=root/"request.json"; request.write_text('{"run_id":"r","phase":"start","resume":null}'); safety=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path="l",lease_sha="s",manifest_sha="m",authorization_path="a",authorization_sha="s",phase_seconds=10,predicted_bytes=1,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=safety,verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=Mock())
            with self.assertRaises(RuntimeError): supervisor.launch(**kw)
            with self.assertRaises(FileExistsError): supervisor.launch(**kw)
    def test_receipt_verified_and_bounded(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"
            worker.write_text('import json,sys; json.load(open(sys.argv[1])); print(json.dumps({"run_id":"r","status":"complete","checkpoint":"cp"}))')
            request=root/"request.json"; request.write_text('{"run_id":"r","phase":"start","resume":null}'); receipt=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path="l",lease_sha="s",manifest_sha="m",authorization_path="a",authorization_sha="s",phase_seconds=10,predicted_bytes=1,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=Mock(),verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=receipt)
            self.assertEqual(supervisor.launch(**kw)["status"],"complete")
            receipt.assert_called_once()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text('print("x"*100000)')
            request=root/"request.json"; request.write_text('{"run_id":"r","phase":"start","resume":null}'); kw.update(root=root,model_dir=root,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest())
            with self.assertRaises(ValueError): supervisor.launch(**kw)
if __name__ == "__main__": unittest.main()
