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

def deterministic_profile():
    return {**profile(), "gpu_name":"NVIDIA A100-SXM4-40GB", "gpu_total_bytes":42405855232,
            "driver_version":"580.82.07", "torch_version":"2.8.0+cu128",
            "determinism":op.safety.DETERMINISTIC_CUDA}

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



class TestRealBackendRoute(unittest.TestCase):
    def exercise(self, mismatch=None, gpu_name="A100-SXM4-40GB", deterministic=False):
        import json
        import hashlib
        import guard
        import preflight
        import synthetic_snapshot
        from test_preflight import probe
        from contextlib import ExitStack
        digest=lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        def write(p,value):
            Path(p).write_text(json.dumps(value,sort_keys=True,separators=(",",":")),encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); b=root/"b"; b.mkdir()
            repo=b/"repo"; source=repo/"experiments/egitim/egt05_runtime"
            source.mkdir(parents=True)
            operator_file=source/"diagnostic_operator.py"; operator_file.write_text("fixture")
            for name in ("model","env","cache"): (root/name).mkdir()
            p=plan(root); p["operator_sha256"]=digest(operator_file)
            p["profile"].update(gpu_name=gpu_name, gpu_total_bytes=42405855232,
                                driver_version="580.82.07", torch_version="2.8.0+cu128")
            common={"model":str(root/"model"),"environment":str(root/"env"),"cache":str(root/"cache")}
            p["model_dir"]=common["model"]
            if deterministic: p["profile"]=deterministic_profile()
            ids=synthetic_snapshot.stream_order(4)
            manifests={}
            for idx,name in enumerate(("primary","secondary")):
                slot=p[name]
                slot["identity"]={"run":"run-a" if idx==0 else "run-b",
                    "dataset":synthetic_snapshot.dataset_hash(4),"model":"c"*64,"tokenizer":"d"*64,
                    "environment":"e"*64,"code":H}
                if deterministic: slot["identity"]["profile"]=op.safety.profile_digest(p["profile"])
                slot["manifest_path"]=str(root/("manifest-"+name))
                slot["lease_path"]=str(root/("lease-"+name))
                lease={"schema":1,"run_id":slot["identity"]["run"],"manifest_sha256":H,
                       "roots":{"runtime":slot["root"],**common},
                       **{k:v for k,v in p["allocation"].items() if k!="close_reserve_ns"}}
                write(slot["lease_path"],lease); slot["lease_sha256"]=digest(slot["lease_path"])
                manifests[slot["manifest_path"]]={"run_id":slot["identity"]["run"],
                    "evidence":{"f00":{"sha256":H,"path":"approved"}},
                    "inputs":{k:{"sha256":slot["identity"][k],"path":p["bundle_path"] if k=="code" else "approved"}
                              for k in ("dataset","code","tokenizer","environment")}}
            calls=[]
            def resource(_self, slot, reserve_only=False):
                if mismatch=="checkpoint" and len(calls)==3 and slot==0 and not reserve_only:
                    (root/"checkpoint-2"/"manifest.json").write_text("changed")
                return op.safety.MIN_RESERVE
            def state(step, micro):
                return {**{k:H for k in op.SEMANTIC_KEYS},"global_step":step,"microbatches":micro}
            def fake_phase(**kw):
                phase=kw["phase"]; slot="a" if str(kw["root"])==str(root) else "b"
                calls.append((phase,slot))
                ident=kw["identity"]; prof=p["profile"]
                result={"phase":phase,"profile":prof,"profile_sha256":op.safety.profile_digest(prof),
                    "run_id":ident["run"],"manifest_sha256":kw["manifest_sha256"],
                    "lease_sha256":kw["lease_sha256"],"bundle_sha256":kw["bundle_sha256"],
                    "authorization_sha256":kw["authorization_sha256"],"pid":10+len(calls),
                    "process_nonce":str(len(calls)),"global_step":2 if phase=="split_first" else 4,
                    "sample_ids":ids if phase=="continuous" else ids[:8] if phase=="split_first" else ids[8:],
                    "probe":probe(2 if phase=="split_first" else 4)}
                if phase!="split_first": result.update({k:H for k in op.FINAL_KEYS})
                checkpoint_hash=None
                if phase=="split_first":
                    cp=Path(kw["root"])/"checkpoint-2"; cp.mkdir()
                    (cp/"manifest.json").write_text("checkpoint")
                    checkpoint_hash=digest(cp/"manifest.json")
                    result["checkpoint_manifest_sha256"]=checkpoint_hash
                if phase=="resume": checkpoint_hash=digest(Path(kw["checkpoint"])/"manifest.json")
                stages={"run_start":state(2 if phase=="resume" else 0,0),
                        "first_backward":state(2 if phase=="resume" else 0,1)}
                if phase!="resume": stages["step2"]=state(2,8)
                else: stages["restore_pre_forward"]=state(2,0)
                if phase=="split_first":
                    stages["published"]={k:H for k in ("adapter_file_sha256","optimizer_file_sha256","scheduler_file_sha256","rng_file_sha256")}
                    stages["published"]["manifest_sha256"]=checkpoint_hash
                if mismatch=="baseline" and slot=="b": stages["step2"]["adapter"]="b"*64
                if mismatch=="split" and phase=="split_first": stages["step2"]["adapter"]="b"*64
                envelope=preflight.diagnostic_envelope(result,stages,kw["prior_sha256"],checkpoint_hash)
                write(Path(kw["root"])/(phase+".result.json"),result)
                if not (mismatch=="missing" and len(calls)==1):
                    write(Path(kw["root"])/(phase+".diagnostics.json"),envelope)
                return result
            plan_path=root/"plan.json"; write(plan_path,p)
            with ExitStack() as stack:
                stack.enter_context(patch.object(op,"__file__",str(operator_file)))
                stack.enter_context(patch.object(op.safety,"verify_bundle"))
                stack.enter_context(patch.object(guard,"inspect",side_effect=lambda path,*_:manifests[str(path)]))
                stack.enter_context(patch.object(op._LiveBackend,"_resources",autospec=True,side_effect=resource))
                stack.enter_context(patch.object(op._LiveBackend,"_time",return_value=1))
                stack.enter_context(patch.object(synthetic_snapshot,"verify_resume",return_value={"global_step":2,"next_index":8}))
                stack.enter_context(patch.object(preflight,"run_phase",side_effect=fake_phase))
                if mismatch:
                    with self.assertRaises(ValueError): op.run_plan(str(plan_path),digest(plan_path))
                else:
                    self.assertEqual(op.run_plan(str(plan_path),digest(plan_path)),{"status":"complete"})
            return calls
    def test_real_backend_fake_phase_and_no_next(self):
        for mismatch, count in ((None,4),("missing",1),("baseline",2),("split",3),("checkpoint",3)):
            with self.subTest(mismatch=mismatch):
                self.assertEqual(len(self.exercise(mismatch)),count)

    def test_observed_and_legacy_names_through_real_backend(self):
        for name in ("NVIDIA A100-SXM4-40GB", "A100-SXM4-40GB"):
            with self.subTest(gpu_name=name):
                self.assertEqual(len(self.exercise(gpu_name=name)), 4)

    def test_deterministic_profile_through_real_backend(self):
        self.assertEqual(len(self.exercise(deterministic=True)), 4)

    def test_invalid_profiles_stop_before_backend(self):
        variants = [
            {"gpu_name": name} for name in (
                "NVIDIA A100-SXM4-80GB", "A100-SXM4-80GB", "NVIDIA A100-PCIE-40GB",
                "NVIDIA A100-SXM4-40GB extra", " NVIDIA A100-SXM4-40GB",
                "NVIDIA A100-SXM4-40GB ", "A100-SXM4-40GB extra", "A100")
        ] + [{"gpu_name": "NVIDIA A100-SXM4-80GB", "gpu_total_bytes": 85899345920},
             {"allocation_family": "G4"}, {"allocation_family": "other"},
             {"gpu_total_bytes": 0}, {"gpu_total_bytes": -1}, {"gpu_total_bytes": True}]
        for variant in variants:
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as directory:
                p = plan(Path(directory))
                p["profile"].update(gpu_name="NVIDIA A100-SXM4-40GB", gpu_total_bytes=42405855232)
                p["profile"].update(variant)
                with patch.object(op.safety, "_read_json", return_value=p), \
                     patch.object(op, "_LiveBackend") as backend:
                    with self.assertRaises(ValueError):
                        op.run_plan("unused", H)
                    backend.assert_not_called()

    def test_names_remain_distinct_profile_digests(self):
        old = profile()
        observed = dict(old, gpu_name="NVIDIA A100-SXM4-40GB")
        self.assertNotEqual(op.safety.profile_digest(old), op.safety.profile_digest(observed))

    def test_public_entry_rejects_real_manifest_hash_before_dispatch(self):
        import json
        import hashlib
        import preflight
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); b=root/"b"; b.mkdir()
            source=b/"repo/experiments/egitim/egt05_runtime"; source.mkdir(parents=True)
            operator_file=source/"diagnostic_operator.py"; operator_file.write_text("fixture")
            p=plan(root)
            p["operator_sha256"]=hashlib.sha256(operator_file.read_bytes()).hexdigest()
            manifest=Path(p["primary"]["manifest_path"])
            manifest.write_text("{}")
            plan_file=root/"plan.json"; plan_file.write_text(json.dumps(p))
            sha=hashlib.sha256(plan_file.read_bytes()).hexdigest()
            with (patch.object(op,"__file__",str(operator_file)),
                  patch.object(op.safety,"verify_bundle"),
                  patch.object(preflight,"run_phase") as dispatch):
                with self.assertRaisesRegex(SystemExit,"diagnostic stopped"):
                    op.main(["run","--plan",str(plan_file),"--plan-sha",sha])
                dispatch.assert_not_called()
            self.assertFalse((root/"diagnostic-operator-claim.json").exists())

if __name__=="__main__": unittest.main()
