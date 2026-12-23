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

def fake_safety():
    safety=Mock()
    safety.check_authorization.return_value={"profile":{}}
    safety.profile_digest.return_value="a"*64
    return safety

class Tests(unittest.TestCase):
    def test_terminal_alternate_binding_is_atomic_and_checked_first(self):
        check=Mock(return_value={"step":32})
        bare={"run_id":"r","status":"complete","checkpoint":"cp"}
        extended={**bare,"profile_sha256":"a"*64,"fit_gate_sha256":"b"*64,"authorization_sha256":"c"*64}
        pins={"profile_sha":"a"*64,"fit_sha":"b"*64,"authorization_sha":"c"*64}
        for receipt,expected in ((bare,pins),(extended,{"fit_sha":"b"*64}),
                                 ({**extended,"authorization_sha256":"d"*64},pins)):
            with self.assertRaises(ValueError):
                envelope.receipt_to_single_run(receipt,"r",check,RuntimeError,**expected)
            check.assert_not_called()
        self.assertEqual(envelope.receipt_to_single_run(extended,"r",check,RuntimeError,**pins)["status"],"complete")

    def test_rejects_unpinned_and_unauthorized(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text("pass")
            request=create_request(root); safety=fake_safety(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),manifest_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),authorization_path=root/"evidence",authorization_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),phase_seconds=10,predicted_bytes=4*1024**3,worker_path=worker,worker_sha="0"*64,request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=safety,verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=Mock())
            with self.assertRaises(ValueError): supervisor.launch(**kw)
            kw["worker_sha"]=hashlib.sha256(worker.read_bytes()).hexdigest(); kw["verify_capsule"].side_effect=ValueError("unapproved")
            with self.assertRaises(ValueError): supervisor.launch(**kw)
            self.assertFalse((root/"r.start.supervisor-claim").exists())
    def test_alternate_env_and_receipt_bound_before_verification(self):
        for wrong in (False,True):
            with self.subTest(wrong=wrong),tempfile.TemporaryDirectory() as d:
                root=Path(d).resolve();worker=root/"worker.py";request=create_request(root)
                result={"run_id":"r","status":"complete","checkpoint":"cp","profile_sha256":"a"*64,
                        "fit_gate_sha256":("f" if wrong else "b")*64,
                        "authorization_sha256":hashlib.sha256((root/"evidence").read_bytes()).hexdigest()}
                worker.write_text("import json,os; assert os.environ['CUBLAS_WORKSPACE_CONFIG']==':4096:8'; print("+repr(json.dumps(result))+")")
                safety=fake_safety();safety.check_authorization.return_value={"profile":{"determinism":"fixed"}}
                safety.CUBLAS_WORKSPACE=":4096:8"; receipt=Mock()
                sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest()
                kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=sha,
                    manifest_sha=sha,authorization_path=root/"evidence",authorization_sha=sha,phase_seconds=10,
                    predicted_bytes=4*1024**3,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),
                    request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=safety,
                    verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=receipt)
                if wrong:
                    with self.assertRaises(ValueError): supervisor.launch(**kw)
                    receipt.assert_not_called()
                else:
                    self.assertEqual(supervisor.launch(**kw),result)
                    receipt.assert_called_once()

    def test_expired_start_and_resume_cannot_spawn(self):
        import sys,time
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt05_runtime"))
        import runtime_safety as real
        from test_diagnostic_operator_next import deterministic_profile
        for phase in ("start","resume"):
            with self.subTest(phase=phase),tempfile.TemporaryDirectory() as d:
                root=Path(d).resolve();worker=root/"worker.py";worker.write_text("raise Exception('must not run')")
                request=create_request(root); req=json.loads(request.read_text());cfg_path=Path(req["config_path"])
                cfg=json.loads(cfg_path.read_text());profile=deterministic_profile();cfg["identity"]["profile"]=real.profile_digest(profile)
                now=time.time_ns();auth=root/"auth.json";auth.write_text(json.dumps({"schema":1,"run_id":"r","phase":phase,
                    "issued_ns":now-600*10**9,"expires_ns":now-400*10**9,"profile":profile}))
                auth_sha=hashlib.sha256(auth.read_bytes()).hexdigest();cfg["files"]["authorization"]={"path":str(auth),"sha256":auth_sha}
                cfg_path.write_text(json.dumps(cfg));req["config_sha256"]=hashlib.sha256(cfg_path.read_bytes()).hexdigest()
                req["phase"]=phase;req["resume"]=str(root/"checkpoint-16") if phase=="resume" else None
                request.write_text(json.dumps(req));sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest()
                kw=dict(phase=phase,run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=sha,
                    manifest_sha=sha,authorization_path=auth,authorization_sha=auth_sha,phase_seconds=10,predicted_bytes=4*1024**3,
                    worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,
                    request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=real,verify_bundles=Mock(),
                    verify_capsule=Mock(),verify_receipt=Mock())
                with self.assertRaisesRegex(ValueError,"stale"): supervisor.launch(**kw)
                self.assertFalse((root/("r."+phase+".supervisor-claim")).exists())

    def test_existing_terminal_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();worker=root/"worker.py";request=create_request(root)
            worker.write_text('import json; print(json.dumps({"run_id":"r","status":"complete","checkpoint":"cp"}))')
            terminal=root/"r.start.terminal-receipt.json";terminal.write_text("preserved")
            sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest()
            kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=sha,
                manifest_sha=sha,authorization_path=root/"evidence",authorization_sha=sha,phase_seconds=10,predicted_bytes=4*1024**3,
                worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,
                request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=fake_safety(),verify_bundles=Mock(),
                verify_capsule=Mock(),verify_receipt=Mock())
            with self.assertRaises(FileExistsError): supervisor.launch(**kw)
            self.assertEqual(terminal.read_text(),"preserved")
            self.assertFalse(list(root.glob(".terminal-*")))
            self.assertEqual(json.loads((root/"r.start.supervisor-result.json").read_text())["outcome"],"failure")

    def test_no_automatic_retry(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text("import sys; sys.exit(2)")
            request=create_request(root); safety=fake_safety(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),manifest_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),authorization_path=root/"evidence",authorization_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),phase_seconds=10,predicted_bytes=4*1024**3,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=safety,verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=Mock())
            with self.assertRaises(RuntimeError): supervisor.launch(**kw)
            with self.assertRaises(FileExistsError): supervisor.launch(**kw)
    def test_receipt_verified_and_bounded(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"
            worker.write_text('import json,sys,os; assert os.getcwd()=='+repr(str(root))+'; json.load(open(sys.argv[1])); print(json.dumps({"run_id":"r","status":"complete","checkpoint":"cp"}))')
            request=create_request(root); receipt=Mock(); kw=dict(phase="start",run_id="r",root=root,model_dir=root,lease_path=root/"evidence",lease_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),manifest_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),authorization_path=root/"evidence",authorization_sha=hashlib.sha256((root/"evidence").read_bytes()).hexdigest(),phase_seconds=10,predicted_bytes=4*1024**3,worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest(),safety=fake_safety(),verify_bundles=Mock(),verify_capsule=Mock(),verify_receipt=receipt)
            self.assertEqual(supervisor.launch(**kw)["status"],"complete")
            receipt.assert_called_once()
            terminal=json.loads((root/"r.start.terminal-receipt.json").read_text())
            self.assertEqual(terminal["request_sha256"],kw["request_sha"])
            self.assertEqual(terminal["lease_sha256"],kw["lease_sha"])
            self.assertEqual(terminal["receipt"]["status"],"complete")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); worker=root/"worker.py"; worker.write_text('print("x"*100000)')
            request=create_request(root); kw.update(root=root,model_dir=root,lease_path=root/"evidence",authorization_path=root/"evidence",worker_path=worker,worker_sha=hashlib.sha256(worker.read_bytes()).hexdigest(),request_path=request,request_sha=hashlib.sha256(request.read_bytes()).hexdigest())
            with self.assertRaises(ValueError): supervisor.launch(**kw)
if __name__ == "__main__": unittest.main()
