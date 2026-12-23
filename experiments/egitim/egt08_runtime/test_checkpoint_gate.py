import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import checkpoint_gate as g

class Tests(unittest.TestCase):
    def test_capsule_scope_and_expiry(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"capsule"; c={"schema":1,"run_id":"r","identity":{},"gates":{},"issued_ns":1,"expires_ns":100,"operation":"single_sft"}
            p.write_text(json.dumps(c)); sha=g.digest_file(p)
            self.assertEqual(g.approved_capsule(p,sha,"r",{}, {},now_ns=50),c)
            for digest,now in (("0"*64,50),(sha,101)):
                with self.assertRaises(ValueError): g.approved_capsule(p,digest,"r",{}, {},now_ns=now)
            with self.assertRaises(ValueError): g.approved_capsule(p,sha,"other",{}, {},now_ns=50)
    def test_real_checkpoint_profile_and_synthetic_trial_cannot_cross(self):
        import importlib.util
        path=Path(__file__).resolve().parent.parent/"egt03/checkpoint.py"
        spec=importlib.util.spec_from_file_location("egt08_test_checkpoint",path)
        checkpoint=importlib.util.module_from_spec(spec);spec.loader.exec_module(checkpoint)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); source=root/"source";source.mkdir()
            identity={k:"a"*64 for k in ("dataset","environment","model","tokenizer","code","profile")}
            for name in checkpoint.REQUIRED: (source/name).write_text(name)
            (source/"trainer_state.json").write_text(json.dumps({"global_step":16}))
            (source/"sampler.json").write_text(json.dumps({"dataset_sha256":identity["dataset"],
                "order":[str(i) for i in range(128)],"next_index":64}))
            expected={**identity,"run":"r"}; cp=root/"checkpoint-16"
            checkpoint.publish(source,cp,expected)
            item={"run_id":"r","step":16,"manifest_sha256":g.digest_file(cp/"manifest.json"),
                  "rng_sha256":g.digest_file(cp/"rng_state.pth"),"sampler_sha256":g.digest_file(cp/"sampler.json")}
            g.verify_full_checkpoint(cp,item,identity,checkpoint.verify,profile_bound=True)
            with self.assertRaises(ValueError): g.verify_full_checkpoint(cp,item,{**identity,"profile":"b"*64},checkpoint.verify,profile_bound=True)
            with self.assertRaises(ValueError): g.verify_full_checkpoint(cp,item,identity,checkpoint.verify)
            synthetic=root/"synthetic"; checkpoint.publish(source,synthetic,{**expected,"dataset":"c"*64})
            item["manifest_sha256"]=g.digest_file(synthetic/"manifest.json")
            with self.assertRaises(ValueError): g.verify_full_checkpoint(synthetic,item,identity,checkpoint.verify,profile_bound=True)

    def test_checkpoint_identity_and_cursor(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); identity={k:"a"*64 for k in ("dataset","environment","model","tokenizer","code")}
            for name,value in (("manifest.json","{}"),("rng_state.pth","fake"),("trainer_state.json",json.dumps({"global_step":16})),("sampler.json",json.dumps({"dataset_sha256":identity["dataset"],"order":[str(i) for i in range(128)],"next_index":64}))): (p/name).write_text(value)
            item={"run_id":"r","step":16,"manifest_sha256":g.digest_file(p/"manifest.json"),"rng_sha256":g.digest_file(p/"rng_state.pth"),"sampler_sha256":g.digest_file(p/"sampler.json")}
            seen=[]; g.verify_full_checkpoint(p,item,identity,lambda root,ident:seen.append(ident))
            self.assertEqual(seen[0]["run"],"r")
            item["step"]=15
            with self.assertRaises(ValueError): g.verify_full_checkpoint(p,item,identity,lambda *x:None)
            item["step"]=16; item["rng_sha256"]="0"*64
            with self.assertRaises(ValueError): g.verify_full_checkpoint(p,item,identity,lambda *x:None)
if __name__ == "__main__": unittest.main()
