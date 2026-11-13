import hashlib,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from baseline import local_budget as b

class LocalBudgetTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);root=Path(self.temp.name).resolve()
        self.task=root/'task';self.task.mkdir();self.manifest=root/'manifest';self.manifest.write_bytes(b'manifest')
        self.run='a'*32;self.status=self.task/('download-'+self.run+'.json')
        status={'run_id':self.run,'status':'verified_artifacts','model':b.MODEL,'revision':b.REVISION,'bytes_complete':5977073303,'files_complete':13,'wall_seconds':300.0,'gpu_seconds':None,'paid_amount':None}
        self.status.write_text(json.dumps(status));self.evidence=root/'evidence'
        self.record={'schema':'1.0','run_id':self.run,'model':b.MODEL,'revision':b.REVISION,'files':13,'artifact_bytes':5977073303,'download_wall_seconds':300.0,'gpu_seconds':None,'billing_amount':None,'local_status_sha256':hashlib.sha256(self.status.read_bytes()).hexdigest(),'manifest_sha256':hashlib.sha256(self.manifest.read_bytes()).hexdigest(),'cache':'test','inference_ran':False}
        self.evidence.write_text(json.dumps(self.record))
        for key,value in (('LOCAL_TASK_ROOT',self.task),('EVIDENCE',self.evidence),('MANIFEST',self.manifest)):
            p=patch.object(b,key,value);p.start();self.addCleanup(p.stop)
    def test_includes_setup_in_1800_seconds(self):
        self.assertEqual(b.setup_seconds(),300)
        self.assertLess(b.remaining_wall_limit(),1500)
        self.assertEqual(b.require_budget(SimpleNamespace(wall_limit=1500)),300)
        with self.assertRaises(ValueError):b.require_budget(SimpleNamespace(wall_limit=1500.001))
    def test_missing_or_changed_setup_cannot_reset_budget(self):
        self.status.write_text('{}')
        with self.assertRaisesRegex(ValueError,'status mismatch'):b.setup_seconds()
        self.status.unlink()
        with self.assertRaises(OSError):b.setup_seconds()
    def test_bad_or_unknown_cost_rejected(self):
        for value in (None,float('nan'),0,-1,1800,True):
            record=dict(self.record,download_wall_seconds=value);self.evidence.write_text(json.dumps(record))
            with self.subTest(value=value),self.assertRaises(ValueError):b.setup_seconds()
    def test_changed_manifest_rejected(self):
        self.manifest.write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError,'manifest mismatch'):b.setup_seconds()

if __name__=='__main__':unittest.main()
