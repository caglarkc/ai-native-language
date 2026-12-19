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
