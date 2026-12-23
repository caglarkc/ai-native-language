"""Synthetic typed fit-link tests. No GPU, real acceptance or private data."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt05_runtime"))
import runtime_safety as safety
from test_diagnostic_operator_next import deterministic_profile
import fit_gate
H="a"*64

def write(path,value):
    path.write_text(json.dumps(value,sort_keys=True,separators=(",",":")))
    return hashlib.sha256(path.read_bytes()).hexdigest()

class Tests(unittest.TestCase):
    def fixture(self,root):
        repo=root/"repo"; source=repo/"experiments/egitim/egt17_runtime";source.mkdir(parents=True)
        hashes={}
        for name in fit_gate.SOURCES:
            p=source/name;p.write_text(name);hashes[name]=hashlib.sha256(p.read_bytes()).hexdigest()
        runtime=root/"measurement";runtime.mkdir();model=root/"model";model.mkdir();env=root/"env";env.mkdir()
        profile=deterministic_profile(); profile_sha=safety.profile_digest(profile)
        common={"wall_start_ns":100,"boot_start_ns":50,"historic_ns":300,"boot_id_sha256":H}
        measured={**common,"run_id":"measure","manifest_sha256":"b"*64,"deadline_wall_ns":500,
                  "roots":{"runtime":str(runtime),"model":str(model),"environment":str(env)}}
        lease=runtime/"lease.json";lease_sha=write(lease,measured)
        auth=runtime/"auth.json";auth_sha=write(auth,{"schema":1,"run_id":"measure","phase":"egt17_capacity",
            "issued_ns":120,"expires_ns":200,"profile":profile})
        active={"runtime_root":str(runtime),"model_root":str(model),"run_id":"measure","manifest_sha":"b"*64,
                "lease_path":str(lease),"lease_sha":lease_sha,"auth_path":str(auth),"auth_sha":auth_sha,"profile":profile,
                "manifest_path":"manifest","phase_seconds":10,"predicted_bytes":4*1024**3,"lock_path":"lock","close_reserve_seconds":5}
        parity=root/"parity.json";parity_sha=write(parity,{"synthetic":"approval"})
        request=runtime/"request.json";request_sha=write(request,{"schema":1,"repo_root":str(repo),"source_sha256":hashes,
            "status_path":"unused","status_sha256":H,"active":active,"proof":{
                "bundle_path":"bundle","bundle_sha":"c"*64,"source_lease_sha":H,"run_id":"synthetic","manifest_sha":H,
                "source_manifest_path":"archive","approval_path":"approval","approval_sha":parity_sha,
                "phase_paths":{},"phase_hashes":{},"checkpoint":"checkpoint","checkpoint_identity":{}}})
        result=runtime/"egt17-capacity-result.json";result_sha=write(result,{"schema":1,"request_sha256":request_sha,
            "profile_sha256":profile_sha,"eg07_parity_sha256":parity_sha,"load_seconds":1,"prompt_tokens":3,
            "generated_tokens":4,"generation_seconds":1,"peak_cuda_bytes":4,"max_new_tokens":384})
        fit=root/"fit.json";link={"schema":1,"decision":"accepted","profile_sha256":profile_sha,
            "eg07_parity_sha256":parity_sha,"capacity_path":str(result),"capacity_sha256":result_sha,
            "request_path":str(request),"request_sha256":request_sha,"lease_sha256":lease_sha,"boot_id_sha256":H,
            "model_sha256":fit_gate.MODEL_INDEX,"bundle_sha256":"c"*64}
        fit_sha=write(fit,link);gates={"egt07":parity_sha,"egt17":fit_sha}
        manifest={"evidence":{"egt07":{"path":str(parity),"sha256":parity_sha},
                  "egt17":{"path":str(fit),"sha256":fit_sha}},"inputs":{"code":{"sha256":"c"*64}}}
        identity={"profile":profile_sha,"model":fit_gate.MODEL_INDEX,"environment":profile["lock_sha256"]}
        live={**common,"roots":{"runtime":str(root),"model":str(model),"environment":str(env)}}
        return locals()

    def verify(self,x):
        return fit_gate.verify(x["manifest"],x["gates"],x["identity"],x["profile"],x["live"],str(x["repo"]),safety)

    def test_bound_historical_receipt_and_exact_decision(self):
        with tempfile.TemporaryDirectory() as d:
            x=self.fixture(Path(d));self.assertTrue(self.verify(x))
            # An expired historical EGT-17 authorization is evidence, not a new launch.
            self.assertEqual(x["measured"]["deadline_wall_ns"],500)
            for key,value in (("profile_sha256","d"*64),("eg07_parity_sha256","d"*64),
                              ("decision","pending"),("bundle_sha256","d"*64)):
                bad={**x["link"],key:value};sha=write(x["fit"],bad)
                x["gates"]["egt17"]=sha;x["manifest"]["evidence"]["egt17"]["sha256"]=sha
                with self.subTest(key=key),self.assertRaises(ValueError): self.verify(x)
            sha=write(x["fit"],x["link"]);x["gates"]["egt17"]=sha;x["manifest"]["evidence"]["egt17"]["sha256"]=sha
            x["live"]["boot_id_sha256"]="f"*64
            with self.assertRaises(ValueError): self.verify(x)

    def test_capacity_bytes_and_source_fail_closed(self):
        for corrupt in ("result","source","gate","profile"):
            with self.subTest(corrupt=corrupt),tempfile.TemporaryDirectory() as d:
                x=self.fixture(Path(d))
                if corrupt=="result": x["result"].write_text("{}")
                if corrupt=="source": (x["source"]/"launcher.py").write_text("tampered")
                if corrupt=="gate": x["gates"]["egt07"]="f"*64
                if corrupt=="profile": x["identity"]["profile"]="f"*64
                with self.assertRaises(ValueError): self.verify(x)
