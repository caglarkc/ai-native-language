import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import supervisor
import worker_envelope as envelope
import json

def create_request(root):
    item=root/'evidence'; item.write_text('evidence'); digest=hashlib.sha256(item.read_bytes()).hexdigest()
    cfg={'schema':1,'run_id':'r','identity':{k:'a'*64 for k in envelope.IDENTITY},'gates':{k:'b'*64 for k in envelope.GATES},'files':{k:{'path':str(item),'sha256':digest} for k in envelope.FILES},'paths':{k:str(root) for k in envelope.PATHS},'phase_seconds':10,'predicted_bytes':4*1024**3}
    config=root/'config.json'; config.write_text(json.dumps(cfg)); request=root/'request.json'
    request.write_text(json.dumps({'run_id':'r','phase':'start','resume':None,'config_path':str(config),'config_sha256':hashlib.sha256(config.read_bytes()).hexdigest()}))
    return request

class Tests(unittest.TestCase):
    def test_rejects_unpinned_and_unauthorized(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text("pass")
            request=create_request(root); safety=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),manifest_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),authorization_path=root/"evidence",authorization_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),phase_seconds=10,predicted_bytes=4*1024**3,worker_path=worker,worker_sha="0"*64,request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=safety,verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=Mock())
            with self.assertRaises(ValueError): supervisor.launch(**kw)
            kw["worker_sha"]=hashlib.sha256(worker.read_bytes()).hexdigest(); kw["verify_capsule"].side_effect=ValueError("unapproved")
            with self.assertRaises(ValueError): supervisor.launch(**kw)
            self.assertFalse((root/"r.start.supervisor-claim").exists())
    def test_no_automatic_retry(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text("import sys; sys.exit(2)")
            request=create_request(root); safety=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),manifest_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),authorization_path=root/"evidence",authorization_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),phase_seconds=10,predicted_bytes=4*1024**3,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=safety,verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=Mock())
            with self.assertRaises(RuntimeError): supervisor.launch(**kw)
            with self.assertRaises(FileExistsError): supervisor.launch(**kw)
    def test_receipt_verified_and_bounded(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"
            worker.write_text('import json,sys,os; assert os.getcwd()=='+repr(str(root))+'; json.load(open(sys.argv[1])); print(json.dumps({"run_id":"r","status":"complete","checkpoint":"cp"}))')
            request=create_request(root); receipt=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),manifest_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),authorization_path=root/"evidence",authorization_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),phase_seconds=10,predicted_bytes=4*1024**3,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=Mock(),verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=receipt)
            self.assertEqual(supervisor.launch(**kw)["status"],"complete")
            receipt.assert_called_once()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text('print("x"*100000)')
            request=create_request(root); kw.update(root=root,model_dir=root,lease_path=root/"evidence",authorization_path=root/"evidence",worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest())
            with self.assertRaises(ValueError): supervisor.launch(**kw)
if __name__ == "__main__": unittest.main()
