"""CPU fake-dispatch coverage for public operator entry. No model or GPU."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import diagnostic_operator as op
from test_diagnostic_operator import Backend, H

class Snapshot:
    @staticmethod
    def stream_order(_): return [str(i) for i in range(15)]

def profile():
    return {"gpu_name":"A100-SXM4-40GB","gpu_total_bytes":123,
            "compute_capability":[8,0],"driver_version":"1","allocation_family":"A100",
            "torch_version":"2","cuda_version":"12.8","python_version":"3.12.16",
            "runtime_label":"2026.07","os_release_sha256":H,"lock_sha256":H}

def plan(root):
    now=time.time_ns()
    slot={"root":str(root),"manifest_path":str(root/"manifest"),"manifest_sha256":H,
          "lease_path":str(root/"lease"),"lease_sha256":H,"identity":{}}
    return {"schema":1,"operator_sha256":H,"bundle_path":str(root/"bundle"),
            "bundle_sha256":H,"primary":slot,"secondary":dict(slot,root=str(root/"b")),
            "model_dir":str(root/"model"),"lock_path":str(root/"lock"),"profile":profile(),
            "allocation":{"wall_start_ns":now,"boot_start_ns":100,"deadline_wall_ns":now+300*10**9,
                          "close_reserve_ns":5*10**9,"historic_ns":3058*10**9,"boot_id_sha256":H},
            "phase_seconds":6,"predicted_bytes":op.safety.MIN_RESERVE,"new_spend":False}

class Fixture(Backend):
    def __init__(self,p,mismatch=None):
        super().__init__(mismatch)
        self.roots=(Path(p["primary"]["root"]),)
        self.snapshot=Snapshot()
    def _time(self,reserve_only=False): return 1
    def run(self,phase,slot):
        if self.mismatch=="missing_a" and not self.calls:
            self.calls.append((phase,slot))
            raise ValueError("missing receipt")
        result, sidecar = super().run(phase,slot)
        result["profile"]=profile()
        return result, sidecar

class TestOperatorEntry(unittest.TestCase):
    def exercise(self,mismatch):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); p=plan(root); backend=Fixture(p,mismatch)
            with patch.object(op.safety,"_read_json",return_value=p), patch.object(op,"_LiveBackend",return_value=backend):
                if mismatch:
                    with self.assertRaisesRegex(SystemExit,"diagnostic stopped"):
                        op.main(["run","--plan","unused","--plan-sha",H])
                else:
                    op.main(["run","--plan","unused","--plan-sha",H])
            return list(backend.calls)
    def test_public_success_and_stop(self):
        for mismatch,count in ((None,5),("missing_a",1),("baseline",2),("split",3),("restore",4)):
            with self.subTest(mismatch=mismatch):
                self.assertEqual(len(self.exercise(mismatch)),count)
    def test_allocation_total_and_clock(self):
        with tempfile.TemporaryDirectory() as directory:
            p=plan(Path(directory)); a=p["allocation"]
            wall=a["wall_start_ns"]; boot=a["boot_start_ns"]
            self.assertGreater(op._allocation_remaining(p,wall,boot,H),0)
            with self.assertRaises(ValueError): op._allocation_remaining(p,wall-1,boot,H)
            with self.assertRaises(ValueError): op._allocation_remaining(p,wall,boot-1,H)
            with self.assertRaises(ValueError): op._allocation_remaining(p,wall,boot,"b"*64)
            a["historic_ns"]=71999*10**9
            with self.assertRaises(ValueError): op._allocation_remaining(p,wall,boot,H)

if __name__=="__main__": unittest.main()
