import json
import hashlib
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import launcher

H="a"*64
class Tests(unittest.TestCase):
    def test_invalid_proof_or_lease_starts_no_worker(self):
        for problem in ("proof","lease"):
            with self.subTest(problem=problem), patch.object(launcher,"_admit",side_effect=ValueError(problem)), patch.object(launcher.preflight,"_watch") as watch:
                with self.assertRaises(ValueError): launcher.launch("/bad",H)
                watch.assert_not_called()
    def test_real_transport_with_test_only_worker(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=root/"request.json";request.write_text("{}")
            worker=root/"benign.py"
            worker.write_text("import json,sys; from pathlib import Path; p=Path(sys.argv[1]); (p.parent/'egt17-capacity-result.json').write_text(json.dumps(dict(schema=1,request_sha256=sys.argv[2],profile_sha256='a'*64,eg07_parity_sha256='a'*64,load_seconds=1,prompt_tokens=3,generated_tokens=1,generation_seconds=1,peak_cuda_bytes=1,max_new_tokens=384)))")
            cfg={"active":{"runtime_root":str(root),"phase_seconds":15}}
            proof={"profile_sha256":H,"eg07_parity_sha256":H}
            with patch.object(launcher,"_admit",return_value=(cfg,proof)), patch.object(launcher,"_lease"), patch.object(launcher,"_WORKER",worker):
                result=launcher.launch(str(request),H)
            self.assertEqual(result["generated_tokens"],1)
            self.assertTrue((root/"egt17-capacity-claim.json").exists())
    def test_watchdog_reaps_only_owned_child(self):
        with tempfile.TemporaryDirectory() as d:
            marker=Path(d)/"pid"
            sibling=subprocess.Popen([sys.executable,"-c","import time; time.sleep(30)"],start_new_session=True)
            try:
                script="import os,time; from pathlib import Path; Path(%r).write_text(str(os.getpid())); time.sleep(30)" % str(marker)
                with self.assertRaises(TimeoutError):
                    launcher.preflight._watch([sys.executable,"-c",script],b"",1,{})
                self.assertIsNone(sibling.poll())
                pid=int(marker.read_text())
                with self.assertRaises(ProcessLookupError): os.kill(pid,0)
            finally:
                os.killpg(sibling.pid,signal.SIGKILL)
                sibling.wait(timeout=5)

    def test_real_admission_blocked_status_and_lease_no_spawn(self):
        def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            status=root/"status.json"
            request=root/"request.json"
            hashes={name:sha(Path(launcher.__file__).with_name(name)) for name in launcher._SOURCES}
            def invoke(stage):
                status.write_text(json.dumps({"tasks":[{"id":"EGT-07","status":stage}]}))
                active={k:"x" for k in ("manifest_path","manifest_sha","lease_path","lease_sha","run_id",
                    "runtime_root","model_root","auth_path","auth_sha","profile","lock_path")}
                active.update(phase_seconds=15,predicted_bytes=4*1024**3)
                config={"schema":1,"repo_root":str(launcher._REPO),"source_sha256":hashes,
                        "status_path":str(status),"status_sha256":sha(status),"active":active,"proof":{}}
                request.write_text(json.dumps(config))
                with (patch.object(launcher.preflight,"_watch") as watch,
                      patch.object(launcher.safety,"check_lease",side_effect=ValueError("lease")) as lease):
                    with self.assertRaises(ValueError): launcher.launch(str(request),sha(request))
                    watch.assert_not_called()
                    if stage=="done": lease.assert_called_once()
                    else: lease.assert_not_called()
            invoke("blocked")
            invoke("done")

if __name__=="__main__": unittest.main()
