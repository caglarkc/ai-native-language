import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import preflight
import runtime_safety
from test_diagnostic_operator_next import profile, deterministic_profile

class WiringTests(unittest.TestCase):
    def test_resume_binding_rejects_wrong_or_missing_checkpoint(self):
        result={"run_id":"r","phase":"resume","manifest_sha256":"a"*64,"lease_sha256":"b"*64,"bundle_sha256":"c"*64,"profile_sha256":"d"*64}
        state={k:"e"*64 for k in ("adapter","gradient","optimizer","scheduler","torch_rng","python_rng","numpy_rng")}
        state.update(cuda_rng=None,microbatches=0,global_step=2)
        stages={"run_start":state,"restore_pre_forward":state,"first_backward":{**state,"microbatches":1}}
        env=preflight.diagnostic_envelope(result,stages,"f"*64,"a"*64)
        self.assertTrue(preflight.verify_diagnostics(result,env,"f"*64,"a"*64))
        with self.assertRaises(ValueError): preflight.verify_diagnostics(result,env,"f"*64,"b"*64)
        with self.assertRaises(ValueError): preflight.verify_diagnostics(result,env,"f"*64,None)
        with self.assertRaises(ValueError): preflight.verify_diagnostics(result,env,"f"*64,"a"*64,require_cuda=True)
        stages["run_start"]={**state,"microbatches":False}
        env=preflight.diagnostic_envelope(result,stages,"f"*64,"a"*64)
        with self.assertRaises(ValueError): preflight.verify_diagnostics(result,env,"f"*64,"a"*64)
    def test_parent_config_and_receipt(self):
        for mode in ("normal", "alt", "diagnostic", "missing", "bad_stage"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                root=Path(directory); bundle=root/"bundle"; bundle.write_text("x")
                guard=Mock(); guard.inspect.return_value={"run_id":"r", "inputs":{"code":{"path":str(bundle),"sha256":"b"*64}}}
                safety=Mock(); safety._read_json.return_value={"roots":{"environment":sys.prefix,"cache":directory}}
                p=profile()
                if mode=="alt": p=deterministic_profile()
                safety.check_authorization.return_value={"profile":p}
                safety.check_checkpoint_profile.side_effect=runtime_safety.check_checkpoint_profile
                safety.CUBLAS_WORKSPACE=runtime_safety.CUBLAS_WORKSPACE
                identity={"run":"r"}
                if mode=="alt": identity["profile"]=runtime_safety.profile_digest(p)
                args=("continuous",root,"manifest","a"*64,"model","lock",identity,"lease","c"*64,str(bundle),"b"*64,"auth","d"*64,60,0)
                state={k:"e"*64 for k in ("adapter","gradient","optimizer","scheduler","torch_rng","python_rng","numpy_rng")}
                state.update(cuda_rng="e"*64,microbatches=1,global_step=0)
                start={**state,"microbatches":0}
                stage2={**state,"microbatches":8,"global_step":2}
                def fake_watch(command,payload,timeout,environment):
                    config=json.loads(payload)
                    self.assertEqual(config.get("diagnostic",False),mode not in ("normal", "alt"))
                    self.assertEqual(environment.get("CUBLAS_WORKSPACE_CONFIG"), ":4096:8" if mode=="alt" else None)
                    result={"run_id":"r","phase":"continuous","manifest_sha256":"a"*64,"lease_sha256":"c"*64,"bundle_sha256":"b"*64,"profile_sha256":"d"*64}
                    (root/"continuous.result.json").write_text(json.dumps(result))
                    if mode not in ("normal","alt","missing"):
                        stages={"run_start":start,"first_backward":state,"step2":stage2}
                        if mode=="bad_stage": stages.pop("step2")
                        (root/"continuous.diagnostics.json").write_text(json.dumps(preflight.diagnostic_envelope(result,stages,None)))
                with patch.object(preflight,"_module",side_effect=lambda name,alias:guard if name=="guard.py" else safety), patch.object(preflight,"_watch",side_effect=fake_watch):
                    if mode in ("missing","bad_stage"):
                        with self.assertRaises((ValueError,FileNotFoundError)): preflight.run_phase(*args,diagnostic=True)
                    else:
                        self.assertEqual(preflight.run_phase(*args,diagnostic=mode=="diagnostic")["run_id"],"r")
                        if mode in ("normal", "alt"): self.assertFalse((root/"continuous.diagnostics.json").exists())
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError): preflight.run_phase("continuous",directory,"m","a","m","l",{},"l","s","b","s","a","s",60,0,diagnostic="yes")
            self.assertEqual(list(Path(directory).iterdir()),[])
if __name__=="__main__": unittest.main()
