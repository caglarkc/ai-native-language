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
                active.update(phase_seconds=15,predicted_bytes=4*1024**3,close_reserve_seconds=1,runtime_root=str(root))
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
        from test_diagnostic_operator_next import deterministic_profile
        for alternate in (False,True):
            with self.subTest(alternate=alternate), tempfile.TemporaryDirectory() as d:
                root=Path(d);request=root/"request.json";request.write_text("{}")
                worker=root/"benign.py"
                expected=runtime_safety.CUBLAS_WORKSPACE if alternate else None
                worker.write_text("import json,os,sys; from pathlib import Path; assert os.environ.get('CUBLAS_WORKSPACE_CONFIG') == %r; p=Path(sys.argv[1]); (p.parent/'egt17-capacity-result.json').write_text(json.dumps(dict(schema=1,request_sha256=sys.argv[2],profile_sha256='a'*64,eg07_parity_sha256='a'*64,load_seconds=1,prompt_tokens=3,generated_tokens=1,generation_seconds=1,peak_cuda_bytes=1,max_new_tokens=384)))" % expected)
                profile=deterministic_profile() if alternate else {}
                cfg={"active":{"runtime_root":str(root),"phase_seconds":15,"auth_path":"a","auth_sha":H,"run_id":"run","profile":profile,"lease_path":"lease","lease_sha":H}}
                proof={"profile_sha256":H,"eg07_parity_sha256":H}
                with (patch.object(launcher,"_admit",return_value=(cfg,proof)),patch.object(launcher,"_lease"),patch.object(launcher,"_WORKER",worker),
                      patch.dict(os.environ,{"CUBLAS_WORKSPACE_CONFIG":"untrusted"}),
                      patch.object(runtime_safety,"check_authorization",return_value={"profile":profile}),
                      patch.object(runtime_safety,"_read_json",side_effect=lambda p,h: {"roots":{"cache":str(root)}} if p=="lease" else json.loads(Path(p).read_text()))):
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
            root=Path(d); fixture,_,_=RealContracts().make_fixture(root,deterministic=True)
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
                with patch.object(runtime_safety,"check_authorization",return_value={"profile":{}}):
                    with self.assertRaisesRegex(ValueError,"profile approval"):
                        launcher.launch(str(request),H)
                watch.assert_not_called()

    def test_direct_worker_without_parent_claim_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=root/"request.json"
            request.write_text(json.dumps({"active":{"runtime_root":str(root)},"repo_root":str(launcher._REPO),"source_sha256":{}}))
            worker=Path(launcher.__file__).with_name("measure_worker.py")
            p=subprocess.run([sys.executable,str(worker),str(request),sha(request)],timeout=10)
            self.assertNotEqual(p.returncode,0)
            self.assertFalse((root/"egt17-capacity-worker-claim.json").exists())

    def _exercise_real_proof_lease_auth_to_benign_worker(self, deterministic):
        import guard, proof_guard, synthetic_snapshot, time
        from types import SimpleNamespace
        from test_proof_guard import RealContracts
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            env=root/"env";env.mkdir();cache=root/"cache";cache.mkdir()
            lock=env/"requirements.lock";lock.write_text("synthetic-lock")
            fixture,values,approval=RealContracts().make_fixture(root,deterministic=deterministic,lock_sha=sha(lock))
            repo=Path(fixture["repo_root"])
            status=repo/"docs/plan/egitim/gorevler.json";status.parent.mkdir(parents=True)
            status.write_text(json.dumps({"tasks":[{"id":"EGT-07","status":"done"}]}))
            fixture["profile"]["lock_sha256"]=sha(lock)
            profile_sha=runtime_safety.profile_digest(fixture["profile"])
            for name,value in values.items():
                value["profile_sha256"]=profile_sha
                Path(fixture["phase_paths"][name]).write_text(json.dumps(value,sort_keys=True,separators=(",",":")))
            hashes={k:sha(v) for k,v in fixture["phase_paths"].items()}
            approval["profile_sha256"]=profile_sha;approval["phase_sha256"]=hashes
            Path(fixture["approval_path"]).write_text(json.dumps(approval,sort_keys=True,separators=(",",":")))
            fixture["approval_sha"]=sha(fixture["approval_path"]);fixture["phase_hashes"]=hashes
            evidence=root/"evidence";evidence.write_text("fixture")
            inputs={}
            for name in ("dataset","tokenizer"):
                f=root/name;f.write_text(name);inputs[name]={"path":str(f),"sha256":sha(f)}
            inputs["environment"]={"path":str(lock),"sha256":sha(lock)}
            inputs["code"]={"path":fixture["bundle_path"],"sha256":fixture["bundle_sha"]}
            active_manifest={"schema":1,"run_id":"active","mode":"synthetic_preflight",
                "evidence":{k:{"path":str(evidence),"sha256":sha(evidence)} for k in guard.GATES},
                "inputs":inputs,"resources":{"elapsed_seconds":3058,"planned_seconds":30,
                    "project_disk_bytes":0,"free_disk_bytes":56*1024**3,"new_spend":False}}
            manifest=root/"active-manifest.json";manifest.write_text(json.dumps(active_manifest))
            now=time.time_ns();boot=time.clock_gettime_ns(time.CLOCK_BOOTTIME)
            lease={"schema":1,"run_id":"active","manifest_sha256":sha(manifest),
                   "wall_start_ns":now,"boot_start_ns":boot,"historic_ns":3058*10**9,
                   "deadline_wall_ns":now+1800*10**9,"boot_id_sha256":runtime_safety.current_boot_digest(),
                   "roots":{"runtime":str(root),"model":fixture["model_root"],"environment":str(env),"cache":str(cache)}}
            lease_file=root/"lease.json";lease_file.write_text(json.dumps(lease))
            auth={"schema":1,"run_id":"active","phase":"egt17_capacity","issued_ns":now,
                  "expires_ns":now+240*10**9,"profile":fixture["profile"]}
            auth_file=root/"auth.json";auth_file.write_text(json.dumps(auth))
            request=root/"request.json";request.write_text("{}")
            active={"manifest_path":str(manifest),"manifest_sha":sha(manifest),"lease_path":str(lease_file),
                    "lease_sha":sha(lease_file),"run_id":"active","runtime_root":str(root),
                    "model_root":fixture["model_root"],"auth_path":str(auth_file),"auth_sha":sha(auth_file),
                    "phase_seconds":15,"close_reserve_seconds":5,"predicted_bytes":4*1024**3,
                    "profile":fixture["profile"],"lock_path":str(lock)}
            keys=("bundle_path","bundle_sha","source_lease_sha","run_id","manifest_sha","source_manifest_path",
                  "approval_path","approval_sha","phase_paths","phase_hashes","checkpoint","checkpoint_identity")
            proof={k:fixture[k] for k in keys}
            cfg={"status_path":str(status),"status_sha256":sha(status),"active":active,"proof":proof}
            worker=root/"benign.py"
            worker.write_text("import json,os,sys; from pathlib import Path; assert os.environ.get('CUBLAS_WORKSPACE_CONFIG') == %r; p=Path(sys.argv[1]); (p.parent/'egt17-capacity-result.json').write_text(json.dumps(dict(schema=1,request_sha256=sys.argv[2],profile_sha256=%r,eg07_parity_sha256=%r,load_seconds=1,prompt_tokens=3,generated_tokens=1,generation_seconds=1,peak_cuda_bytes=1,max_new_tokens=384)))" % (runtime_safety.CUBLAS_WORKSPACE if deterministic else None,profile_sha,fixture["approval_sha"]))
            original_sha=runtime_safety._sha
            def fake_sha(p):
                return proof_guard.MODEL_INDEX if Path(p).name=="model.safetensors.index.json" else original_sha(p)
            with (patch.object(launcher,"_REPO",repo),patch.object(launcher,"_bootstrap",return_value=cfg),
                  patch.object(launcher,"guard",guard),patch.object(launcher,"proof_guard",proof_guard),
                  patch.object(launcher,"synthetic_snapshot",synthetic_snapshot),
                  patch.object(launcher,"model_files",fixture["model_files"]),patch.object(launcher,"_WORKER",worker),
                  patch.object(launcher.sys,"prefix",str(env)),
                  patch.object(guard,"existing_module",return_value=SimpleNamespace(installed=lambda _:None)),
                  patch.object(runtime_safety,"_sha",side_effect=fake_sha),
                  patch.object(runtime_safety.os,"statvfs",return_value=SimpleNamespace(f_bavail=100*1024**3//4096,f_frsize=4096))):
                result=launcher.launch(str(request),sha(request))
            self.assertEqual(result["generated_tokens"],1)

    def test_real_proof_lease_auth_to_benign_worker(self):
        for deterministic in (False, True):
            with self.subTest(deterministic=deterministic):
                self._exercise_real_proof_lease_auth_to_benign_worker(deterministic)

if __name__=="__main__": unittest.main()
