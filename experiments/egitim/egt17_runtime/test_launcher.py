import hashlib, json, os, signal, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import launcher
sys.path.insert(0,str(launcher._REPO/"experiments/egitim/egt05_runtime"))
import runtime_safety, preflight
H="a"*64
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

class Tests(unittest.TestCase):
    def setUp(self):
        launcher.safety=runtime_safety
        launcher.preflight=preflight

    def test_bootstrap_pinned_source(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);bundle=root/"bundle.json";request=root/"request.json"
            files={n:sha(launcher._REPO/n) for n in runtime_safety.SOURCE_FILES}
            bundle.write_text(json.dumps({"schema":1,"files":files}))
            cfg={"schema":1,"repo_root":str(launcher._REPO),
                 "source_sha256":{n:sha(Path(launcher.__file__).with_name(n)) for n in launcher._SOURCES},
                 "status_path":"unused","status_sha256":H,"active":{},
                 "proof":{"bundle_path":str(bundle),"bundle_sha":sha(bundle)}}
            request.write_text(json.dumps(cfg))
            self.assertEqual(launcher._bootstrap(request,sha(request))["schema"],1)
            with self.assertRaises(ValueError): launcher._bootstrap(request,"b"*64)

    def test_blocked_status_and_lease_start_no_child(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);status=root/"docs/plan/egitim/gorevler.json";status.parent.mkdir(parents=True)
            request=root/"request.json";request.write_text("{}")
            for stage in ("blocked","done"):
                status.write_text(json.dumps({"tasks":[{"id":"EGT-07","status":stage}]}))
                active={k:"x" for k in ("manifest_path","manifest_sha","lease_path","lease_sha","run_id","runtime_root","model_root","auth_path","auth_sha","profile","lock_path")}
                active.update(phase_seconds=15,predicted_bytes=4*1024**3,close_reserve_seconds=1)
                lease_file=root/"lease.json";lease_file.write_text("{}")
                active["lease_path"]=str(lease_file);active["lease_sha"]="b"*64
                cfg={"status_path":str(status),"status_sha256":sha(status),"active":active}
                with (patch.object(launcher,"_REPO",root),patch.object(launcher,"_bootstrap",return_value=cfg),
                      patch.object(launcher.preflight,"_watch") as watch,
                      patch.object(runtime_safety,"check_lease",wraps=runtime_safety.check_lease) as lease):
                    with self.assertRaises(ValueError): launcher.launch(str(request),H)
                    watch.assert_not_called()
                    if stage=="done": lease.assert_called_once()
                    else: lease.assert_not_called()

    def test_simulated_success_actual_subprocess(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=root/"request.json";request.write_text("{}")
            worker=root/"benign.py"
            worker.write_text("import json,sys; from pathlib import Path; p=Path(sys.argv[1]); (p.parent/'egt17-capacity-result.json').write_text(json.dumps(dict(schema=1,request_sha256=sys.argv[2],profile_sha256='a'*64,eg07_parity_sha256='a'*64,load_seconds=1,prompt_tokens=3,generated_tokens=1,generation_seconds=1,peak_cuda_bytes=1,max_new_tokens=384)))")
            cfg={"active":{"runtime_root":str(root),"phase_seconds":15,"auth_path":"a","auth_sha":H,"run_id":"run","profile":{},"lease_path":"lease","lease_sha":H}}
            proof={"profile_sha256":H,"eg07_parity_sha256":H}
            with (patch.object(launcher,"_admit",return_value=(cfg,proof)),patch.object(launcher,"_lease"),patch.object(launcher,"_WORKER",worker),
                  patch.object(runtime_safety,"check_authorization",return_value={"profile":{}}),
                  patch.object(runtime_safety,"_read_json",side_effect=lambda p,h: {"roots":{"cache":str(root)}} if p=="lease" else json.loads(Path(p).read_text())):
                result=launcher.launch(str(request),H)
            self.assertEqual(result["generated_tokens"],1)

    def test_public_timeout_reaps_only_own_child(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=root/"request.json";request.write_text("{}")
            marker=root/"pid";worker=root/"sleep.py"
            worker.write_text("import os,time; from pathlib import Path; Path(%r).write_text(str(os.getpid())); time.sleep(30)" % str(marker))
            sibling=subprocess.Popen([sys.executable,"-c","import time; time.sleep(30)"],start_new_session=True)
            try:
                cfg={"active":{"runtime_root":str(root),"phase_seconds":6,"auth_path":"a","auth_sha":H,"run_id":"run","profile":{},"lease_path":"lease","lease_sha":H}}
                with (patch.object(launcher,"_admit",return_value=(cfg,{})),patch.object(launcher,"_lease"),patch.object(launcher,"_WORKER",worker),
                      patch.object(runtime_safety,"check_authorization",return_value={"profile":{}}),
                      patch.object(runtime_safety,"_read_json",return_value={"roots":{"cache":str(root)}})):
                    with self.assertRaises(TimeoutError): launcher.launch(str(request),H)
                self.assertIsNone(sibling.poll())
                with self.assertRaises(ProcessLookupError): os.kill(int(marker.read_text()),0)
            finally:
                os.killpg(sibling.pid,signal.SIGKILL);sibling.wait(timeout=5)

    def test_real_archived_proof_rejects_bad_approval_before_spawn(self):
        import guard, proof_guard, synthetic_snapshot
        from test_proof_guard import RealContracts
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); fixture,_,_=RealContracts().make_fixture(root)
            repo=Path(fixture["repo_root"])
            status=repo/"docs/plan/egitim/gorevler.json";status.parent.mkdir(parents=True)
            status.write_text(json.dumps({"tasks":[{"id":"EGT-07","status":"done"}]}))
            request=root/"request.json";request.write_text("{}")
            active={"manifest_path":"m","manifest_sha":H,"lease_path":"l","lease_sha":H,
                    "run_id":"active","runtime_root":str(root),"model_root":fixture["model_root"],
                    "auth_path":"a","auth_sha":H,"phase_seconds":15,"predicted_bytes":4*1024**3,
                    "profile":fixture["profile"],"lock_path":"lock","close_reserve_seconds":1}
            keys=("bundle_path","bundle_sha","source_lease_sha","run_id","manifest_sha","source_manifest_path",
                  "approval_path","approval_sha","phase_paths","phase_hashes","checkpoint","checkpoint_identity")
            proof={k:fixture[k] for k in keys};proof["approval_sha"]="b"*64
            active["profile"]["lock_sha256"]=proof["checkpoint_identity"]["environment"]
            cfg={"status_path":str(status),"status_sha256":sha(status),"active":active,"proof":proof}
            manifest={"run_id":"active","inputs":{"code":{"sha256":proof["bundle_sha"]},
                                                  "environment":{"path":"lock","sha256":proof["checkpoint_identity"]["environment"]},
                                                  "dataset":{"sha256":proof["checkpoint_identity"]["dataset"]},
                                                  "tokenizer":{"sha256":proof["checkpoint_identity"]["tokenizer"]}}}
            original_read=runtime_safety._read_json
            def fake_read(p,h):
                return {"historic_ns":3058*10**9} if p=="l" else original_read(p,h)
            original_sha=runtime_safety._sha
            def fake_sha(p):
                return proof_guard.MODEL_INDEX if Path(p).name=="model.safetensors.index.json" else original_sha(p)
            with (patch.object(launcher,"_REPO",repo),patch.object(launcher,"_bootstrap",return_value=cfg),
                  patch.object(launcher,"guard",guard),patch.object(launcher,"proof_guard",proof_guard),
                  patch.object(launcher,"synthetic_snapshot",synthetic_snapshot),
                  patch.object(launcher,"model_files",fixture["model_files"]),
                  patch.object(launcher,"_lease"),patch.object(guard,"inspect",return_value=manifest),
                  patch.object(runtime_safety,"check_authorization",return_value={"profile":active["profile"]}),
                  patch.object(runtime_safety,"_read_json",side_effect=fake_read),
                  patch.object(runtime_safety,"_sha",side_effect=fake_sha),
                  patch.object(launcher.preflight,"_watch") as watch):
                with self.assertRaises(ValueError): launcher.launch(str(request),H)
                watch.assert_not_called()

    def test_direct_worker_without_parent_claim_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=root/"request.json"
            request.write_text(json.dumps({"active":{"runtime_root":str(root)},"repo_root":str(launcher._REPO),"source_sha256":{}}))
            worker=Path(launcher.__file__).with_name("measure_worker.py")
            p=subprocess.run([sys.executable,str(worker),str(request),sha(request)],timeout=10)
            self.assertNotEqual(p.returncode,0)
            self.assertFalse((root/"egt17-capacity-worker-claim.json").exists())

if __name__=="__main__": unittest.main()
