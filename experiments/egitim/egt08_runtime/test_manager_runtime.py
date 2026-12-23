import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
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
    def test_witness_requires_fresh_approved_reaped_step16(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            runtime=object.__new__(m.Runtime)
            runtime.root=root; runtime.phase="resume"; runtime.envelope=e
            runtime.paths={"checkpoint_root":str(root)}
            cp=root/"checkpoint-16"; cp.mkdir()
            runtime.request={"resume":str(cp)}
            runtime.files={"lease":{"sha256":"a"*64},
                           "authorization":{"path":"unused","sha256":"b"*64}}
            runtime.checkpoint_gate=Mock()
            runtime.checkpoint_gate.digest_file.side_effect=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
            runtime.safety=Mock()
            runtime.safety.check_authorization.return_value={"profile":{}}
            runtime.safety.profile_digest.return_value="c"*64
            item={"step":16,"manifest_sha256":"d"*64}
            runtime._checkpoint=Mock(return_value=item)
            status=root/"r.start.supervisor-result.json"
            status.write_text(json.dumps({"schema":1,"run_id":"r","phase":"start","outcome":"watchdog_timeout",
                "reaped":True,"returncode":-9,"lease_sha256":"a"*64,"request_sha256":"e"*64}))
            now=time.time_ns()
            witness=root/"witness.json"
            doc={"schema":1,"run_id":"r","reason":"watchdog_timeout","issued_ns":now-1_000_000,
                 "expires_ns":now+60_000_000_000,"approved":True,"profile_sha256":"c"*64,
                 "lease_sha256":"a"*64,"supervisor_sha256":hashlib.sha256(status.read_bytes()).hexdigest(),
                 "checkpoint_manifest_sha256":"d"*64}
            witness.write_text(json.dumps(doc))
            ref={"path":str(witness),"sha256":hashlib.sha256(witness.read_bytes()).hexdigest()}
            self.assertEqual(runtime.verify_interruption(ref,"r",{"profile":"c"*64},"e"*64),item)
            status_doc=json.loads(status.read_text()); status_doc["reaped"]=False
            status.write_text(json.dumps(status_doc))
            doc["supervisor_sha256"]=hashlib.sha256(status.read_bytes()).hexdigest()
            witness.write_text(json.dumps(doc)); ref["sha256"]=hashlib.sha256(witness.read_bytes()).hexdigest()
            with self.assertRaises(ValueError): runtime.verify_interruption(ref,"r",{"profile":"c"*64},"e"*64)

    def test_completion_uses_pinned_historical_auth_without_extending_admission(self):
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt05_runtime"))
        import runtime_safety as real
        from test_diagnostic_operator_next import deterministic_profile
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); cp=root/"checkpoint-32"; cp.mkdir()
            (cp/"manifest.json").write_text("{}"); (cp/"rng_state.pth").write_text("fake")
            (cp/"sampler.json").write_text(json.dumps({"order":["train-"+str(i) for i in range(128)]}))
            profile=deterministic_profile(); now=time.time_ns()
            auth={"schema":1,"run_id":"r","phase":"start","issued_ns":now-600*10**9,
                  "expires_ns":now-400*10**9,"profile":profile}
            path=root/"auth.json";path.write_text(json.dumps(auth)); digest=hashlib.sha256(path.read_bytes()).hexdigest()
            runtime=object.__new__(m.Runtime);runtime.paths={"checkpoint_root":str(root)};runtime.phase="start"
            runtime.files={"authorization":{"path":str(path),"sha256":digest}}
            runtime.safety=real;runtime.checkpoint_gate=Mock()
            runtime.checkpoint_gate.digest_file.side_effect=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
            runtime.checkpoint_verifier=Mock();runtime.fixtures=Fixtures()
            identity={"profile":real.profile_digest(profile),"dataset":m.DATASET}
            with self.assertRaises(ValueError): real.check_authorization(path,digest,"r","start")
            self.assertEqual(runtime._checkpoint(cp,identity,"r",32)["step"],32)
            self.assertTrue(runtime.checkpoint_gate.verify_full_checkpoint.call_args.kwargs["profile_bound"])
            with self.assertRaises(ValueError): runtime._checkpoint(cp,{**identity,"profile":"f"*64},"r",32)
            auth["issued_ns"]=now+10**9;auth["expires_ns"]=now+2*10**9
            path.write_text(json.dumps(auth));runtime.files["authorization"]["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaises(ValueError): runtime._checkpoint(cp,identity,"r",32)

    def test_alternate_manager_rechecks_fit_before_supervisor_and_receipt(self):
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt05_runtime"))
        import runtime_safety as real
        from test_fit_gate import Tests as FitFixture, write
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); f=FitFixture().fixture(root)
            for name in e.GATES:
                if name not in f["gates"]:
                    f["gates"][name]="a"*64
                    f["manifest"]["evidence"][name]={"path":"fixture","sha256":"a"*64}
            f["manifest"]["run_id"]="r"
            live=root/"sft-lease.json"; live_sha=write(live,f["live"])
            now=time.time_ns(); auth=root/"sft-auth.json";auth_sha=write(auth,{"schema":1,"run_id":"r",
                "phase":"start","issued_ns":now-1,"expires_ns":now+60*10**9,"profile":f["profile"]})
            runtime=object.__new__(m.Runtime); runtime.phase="start";runtime.root=root
            runtime.request={"phase":"start","resume":None};runtime.envelope=e
            runtime.request_path=root/"request.json";runtime.request_path.write_text("{}")
            runtime.request_sha=hashlib.sha256(runtime.request_path.read_bytes()).hexdigest()
            prod=root/"production.json";write(prod,{"files":{m.CHILD:"d"*64}})
            runtime.files={"production_bundle":{"path":str(prod),"sha256":"a"*64},
                "shared_bundle":{"path":"shared","sha256":"c"*64},"capsule":{"path":"capsule","sha256":"a"*64},
                "manifest":{"path":"manifest","sha256":"a"*64},"lease":{"path":str(live),"sha256":live_sha},
                "authorization":{"path":str(auth),"sha256":auth_sha}}
            runtime.paths={"repo_root":str(f["repo"]),"model_root":str(f["model"]),"checkpoint_root":str(root)}
            identity={**f["identity"],"dataset":m.DATASET};runtime.config={"run_id":"r","identity":identity,
                "gates":f["gates"],"phase_seconds":10,"predicted_bytes":4*1024**3}
            runtime.safety=real;runtime.prod_bundle=Mock();runtime.shared_guard=Mock()
            runtime.shared_guard.inspect.return_value=f["manifest"];runtime.checkpoint_gate=Mock()
            runtime.single_run=single_run;runtime.supervisor=Mock()
            item={"step":32};runtime._checkpoint=Mock(return_value=item)
            def launch(**kw):
                kw["verify_bundles"]();kw["verify_capsule"]()
                receipt={"run_id":"r","status":"complete","checkpoint":"cp", "profile_sha256":identity["profile"],
                         "fit_gate_sha256":f["gates"]["egt17"],"authorization_sha256":auth_sha}
                kw["verify_receipt"](receipt,runtime.request)
                return receipt
            runtime.supervisor.launch.side_effect=launch
            with patch.object(real,"check_lease"):
                self.assertEqual(runtime.execute_owned_phase("r",identity,None)["status"],"complete")
                self.assertTrue(runtime.supervisor.launch.called)
                runtime.supervisor.launch.reset_mock()
                f["live"]["boot_id_sha256"]="f"*64
                runtime.files["lease"]["sha256"]=write(live,f["live"])
                with self.assertRaises(ValueError): runtime.execute_owned_phase("r",identity,None)
                runtime.supervisor.launch.assert_not_called()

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
            safety.check_authorization.return_value={"profile":{}}
            safety._read_json.return_value={"profile":{},"issued_ns":1}
            safety.profile_digest.return_value=config["identity"]["profile"]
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
