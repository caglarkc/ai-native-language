import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import manager_runtime as m
import worker_envelope as e
import single_run
from test_supervisor import create_request

class Fixtures:
    def records(self):
        return iter([{"id":"train-"+str(i),"split":"train"} for i in range(128)]+
                    [{"id":"dev-"+str(i),"split":"dev"} for i in range(16)])
    def validate(self,rows): return m.DATASET

class Tests(unittest.TestCase):
    def test_manager_through_verified_fake_supervisor_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            request=create_request(root)
            req=json.loads(request.read_text())
            config_path=Path(req["config_path"])
            config=json.loads(config_path.read_text())
            config["identity"]["dataset"]=m.DATASET
            child_hash="a"*64
            source_manifest={"files":{m.CHILD:child_hash}}
            evidence=root/"evidence"; evidence.write_text(json.dumps(source_manifest))
            sha=hashlib.sha256(evidence.read_bytes()).hexdigest()
            for item in config["files"].values(): item["sha256"]=sha
            config_path.write_text(json.dumps(config))
            req["config_sha256"]=hashlib.sha256(config_path.read_bytes()).hexdigest()
            request.write_text(json.dumps(req))
            request_sha=hashlib.sha256(request.read_bytes()).hexdigest()
            cp=root/"checkpoint-32"; cp.mkdir()
            (cp/"manifest.json").write_text("{}")
            (cp/"rng_state.pth").write_text("fake")
            (cp/"sampler.json").write_text(json.dumps({"order":["train-"+str(i) for i in range(128)]}))
            checkpoint=Mock()
            checkpoint.digest_file.side_effect=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
            safety=Mock(); bundle=Mock(); shared=Mock(); shared.inspect.return_value={"run_id":"r"}
            supervisor=Mock()
            def launch(**kwargs):
                receipt={"run_id":"r","status":"complete","checkpoint":str(cp)}
                kwargs["verify_receipt"](receipt,req)
                return receipt
            supervisor.launch.side_effect=launch
            runtime=m.Runtime(request,request_sha,e,safety,checkpoint,bundle,shared,Mock(),Fixtures(),supervisor,single_run)
            ledger=root/"sft-ledger"; ledger.mkdir()
            self.assertEqual(m.start(ledger,"r",config["gates"],config["identity"],runtime,single_run),"complete")
            self.assertEqual(json.loads((ledger/"r.claim"/"state.json").read_text())["status"],"complete")
            self.assertTrue(checkpoint.verify_full_checkpoint.called)
            with self.assertRaises(ValueError): m.resume(ledger,"r",runtime,single_run)

if __name__=="__main__": unittest.main()
