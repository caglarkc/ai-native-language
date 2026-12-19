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
                active.update(phase_seconds=15,predicted_bytes=4*1024**3)
                cfg={"status_path":str(status),"status_sha256":sha(status),"active":active}
                with (patch.object(launcher,"_REPO",root),patch.object(launcher,"_bootstrap",return_value=cfg),
                      patch.object(launcher.preflight,"_watch") as watch,
                      patch.object(runtime_safety,"check_lease",side_effect=ValueError("lease")) as lease):
                    with self.assertRaises(ValueError): launcher.launch(str(request),H)
                    watch.assert_not_called()
                    if stage=="done": lease.assert_called_once()
                    else: lease.assert_not_called()

    def test_simulated_success_actual_subprocess(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=root/"request.json";request.write_text("{}")
            worker=root/"benign.py"
            worker.write_text("import json,sys; from pathlib import Path; p=Path(sys.argv[1]); (p.parent/'egt17-capacity-result.json').write_text(json.dumps(dict(schema=1,request_sha256=sys.argv[2],profile_sha256='a'*64,eg07_parity_sha256='a'*64,load_seconds=1,prompt_tokens=3,generated_tokens=1,generation_seconds=1,peak_cuda_bytes=1,max_new_tokens=384)))")
            cfg={"active":{"runtime_root":str(root),"phase_seconds":15}}
            proof={"profile_sha256":H,"eg07_parity_sha256":H}
            with (patch.object(launcher,"_admit",return_value=(cfg,proof)),patch.object(launcher,"_lease"),patch.object(launcher,"_WORKER",worker)):
                result=launcher.launch(str(request),H)
            self.assertEqual(result["generated_tokens"],1)

    def test_public_timeout_reaps_only_own_child(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=root/"request.json";request.write_text("{}")
            marker=root/"pid";worker=root/"sleep.py"
            worker.write_text("import os,time; from pathlib import Path; Path(%r).write_text(str(os.getpid())); time.sleep(30)" % str(marker))
            sibling=subprocess.Popen([sys.executable,"-c","import time; time.sleep(30)"],start_new_session=True)
            try:
                cfg={"active":{"runtime_root":str(root),"phase_seconds":6}}
                with (patch.object(launcher,"_admit",return_value=(cfg,{})),patch.object(launcher,"_lease"),patch.object(launcher,"_WORKER",worker)):
                    with self.assertRaises(TimeoutError): launcher.launch(str(request),H)
                self.assertIsNone(sibling.poll())
                with self.assertRaises(ProcessLookupError): os.kill(int(marker.read_text()),0)
            finally:
                os.killpg(sibling.pid,signal.SIGKILL);sibling.wait(timeout=5)

if __name__=="__main__": unittest.main()
