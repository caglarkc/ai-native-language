import json
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt05_runtime"))
import preflight, synthetic_snapshot, runtime_safety, guard
from test_preflight import probe
import proof_guard as g

H="a"*64
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v): Path(p).write_text(json.dumps(v,sort_keys=True,separators=(",",":")))

class RealContracts(unittest.TestCase):
    def make_fixture(self, root, deterministic=False, lock_sha=None):
        profile={"gpu_name":"A100","gpu_total_bytes":123,"compute_capability":[8,0],
                 "driver_version":"1","allocation_family":"A100","torch_version":"2","cuda_version":"12.8",
                 "python_version":"3.12.16","runtime_label":"2026.07","os_release_sha256":H,"lock_sha256":H}
        if lock_sha is not None: profile["lock_sha256"]=lock_sha
        if deterministic:
            profile.update(gpu_name="NVIDIA A100-SXM4-40GB",gpu_total_bytes=42405855232,
                driver_version="580.82.07",torch_version="2.8.0+cu128",
                determinism=runtime_safety.DETERMINISTIC_CUDA)
        source=root/"repo";source.mkdir()
        files={}
        for name in runtime_safety.SOURCE_FILES:
            f=source/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b"fixture");files[name]=sha(f)
        bundle=root/"bundle.json";write(bundle,{"schema":1,"files":files});bundle_sha=sha(bundle)
        identity={"run":"run","dataset":synthetic_snapshot.dataset_hash(4),"model":g.MODEL_INDEX,
                  "tokenizer":H,"environment":H,"code":bundle_sha}
        if deterministic: identity["profile"]=runtime_safety.profile_digest(profile)
        archive={"schema":1,"run_id":"run","mode":"synthetic_preflight",
                 "evidence":{k:{"path":"/unavailable/archive","sha256":H} for k in guard.GATES},
                 "inputs":{k:{"path":"/unavailable/archive","sha256":identity[k]}
                           for k in ("code","dataset","tokenizer","environment")},
                 "resources":{"elapsed_seconds":600,"planned_seconds":1,"project_disk_bytes":0,
                              "free_disk_bytes":56*1024**3,"new_spend":False}}
        manifest=root/"archived-manifest.json";write(manifest,archive);manifest_sha=sha(manifest)
        src=root/"trainer";src.mkdir()
        for name in ("adapter_model.safetensors","adapter_config.json","optimizer.pt","scheduler.pt","rng_state.pth"):
            (src/name).write_bytes(b"fixture")
        write(src/"trainer_state.json",{"global_step":2})
        cp=root/"checkpoint-2"
        synthetic_snapshot.publish(src,cp,identity,4,2)
        cpsha=sha(cp/"manifest.json")
        profsha=runtime_safety.profile_digest(profile)
        ids=synthetic_snapshot.stream_order(4)
        shared={"run_id":"run","manifest_sha256":manifest_sha,"lease_sha256":H,"bundle_sha256":bundle_sha,
                "profile":profile,"profile_sha256":profsha}
        final={k:H for k in ("adapter_sha256","optimizer_sha256","scheduler_sha256","cpu_rng_sha256","cuda_rng_sha256","logits_sha256")}
        values={"continuous":{**shared,"phase":"continuous","global_step":4,"pid":10,"sample_ids":ids,"probe":probe(4),**final},
                "split_first":{**shared,"phase":"split_first","global_step":2,"pid":11,"sample_ids":ids[:8],"probe":probe(2),"checkpoint_manifest_sha256":cpsha},
                "resume":{**shared,"phase":"resume","global_step":4,"pid":12,"sample_ids":ids[8:],"probe":probe(4),**final}}
        for index,(phase,value) in enumerate(values.items()):
            value.update(schema=1,process_nonce=f"fixture-{index}",authorization_sha256=H,
                         elapsed_seconds=1.0,nonpadding_tokens=len(value["sample_ids"])*2048,
                         tokens_per_second=2048.0,peak_cuda_bytes=1,resources={"remaining_ns":1})
        paths={k:str(root/(k+".json")) for k in g.PHASES}
        for k in paths: write(paths[k],values[k])
        hashes={k:sha(paths[k]) for k in paths}
        approval={"schema":1,"decision":"accepted","run_id":"run","manifest_sha256":manifest_sha,"lease_sha256":H,
                  "bundle_sha256":bundle_sha,"profile_sha256":profsha,"model_sha256":g.MODEL_INDEX,"phase_sha256":hashes}
        ap=root/"approval.json";write(ap,approval)
        model=root/"model";model.mkdir()
        return dict(safety=runtime_safety,guard=guard,preflight=preflight,snapshot=synthetic_snapshot,model_files=Mock(),
                    repo_root=str(source),bundle_path=str(bundle),bundle_sha=bundle_sha,source_lease_sha=H,
                    run_id="run",manifest_sha=manifest_sha,source_manifest_path=str(manifest),model_root=str(model),profile=profile,
                    approval_path=str(ap),approval_sha=sha(ap),phase_paths=paths,phase_hashes=hashes,
                    checkpoint=str(cp),checkpoint_identity=identity),values,approval

    def verify(self,kw):
        realsha=runtime_safety._sha
        def fake_sha(p):
            return g.MODEL_INDEX if Path(p).name=="model.safetensors.index.json" else realsha(p)
        with patch.object(runtime_safety,"_sha",side_effect=fake_sha):
            return g.verify(**kw)

    def test_real_compare_checkpoint_and_distinct_historical_lease(self):
        with tempfile.TemporaryDirectory() as d:
            kw,_,_=self.make_fixture(Path(d))
            result=self.verify(kw)
            self.assertFalse(result["live_resources_checked"])
            self.assertEqual(result["source_lease_sha256"],H)
            kw["model_files"].verify.assert_called_once_with(kw["model_root"],g.REVISION)

    def test_alternate_profile_bound_to_real_checkpoint_and_approval(self):
        with tempfile.TemporaryDirectory() as d:
            kw,values,approval=self.make_fixture(Path(d),deterministic=True)
            result=self.verify(kw)
            self.assertFalse(result["live_resources_checked"])
            self.assertEqual(result["profile_sha256"],runtime_safety.profile_digest(kw["profile"]))
            bads=[dict(kw,approval_sha="b"*64),
                  dict(kw,checkpoint_identity={k:v for k,v in kw["checkpoint_identity"].items() if k!="profile"}),
                  dict(kw,checkpoint_identity={**kw["checkpoint_identity"],"profile":"b"*64}),
                  dict(kw,profile={**kw["profile"],"gpu_name":"A100-SXM4-40GB"}),
                  dict(kw,profile={**kw["profile"],"determinism":"forged"})]
            for bad in bads:
                with self.assertRaises(ValueError): self.verify(bad)
            # Rehash a forged receipt and approval to ensure raw profile comparison,
            # not merely a stale fingerprint, rejects it.
            forged=dict(values["resume"],profile={**kw["profile"],"gpu_name":"A100-SXM4-40GB"})
            write(kw["phase_paths"]["resume"],forged)
            hashes={**kw["phase_hashes"],"resume":sha(kw["phase_paths"]["resume"])}
            approval["phase_sha256"]=hashes;write(kw["approval_path"],approval)
            with self.assertRaises(ValueError):
                self.verify(dict(kw,phase_hashes=hashes,approval_sha=sha(kw["approval_path"])))

    def test_alternate_wrong_phase_rejected_even_with_rehashed_approval(self):
        with tempfile.TemporaryDirectory() as d:
            kw,values,approval=self.make_fixture(Path(d),deterministic=True)
            altered=dict(values["resume"],phase="continuous")
            write(kw["phase_paths"]["resume"],altered)
            hashes={**kw["phase_hashes"],"resume":sha(kw["phase_paths"]["resume"])}
            approval["phase_sha256"]=hashes;write(kw["approval_path"],approval)
            with self.assertRaisesRegex(ValueError,"phase mismatch"):
                self.verify(dict(kw,phase_hashes=hashes,approval_sha=sha(kw["approval_path"])))

    def test_strict_live_style_divergence_and_nonreceipt_markers_fail(self):
        with tempfile.TemporaryDirectory() as d:
            kw,values,approval=self.make_fixture(Path(d))
            for label in ("adapter_sha256","optimizer_sha256","logits_sha256"):
                altered=dict(values["resume"]);altered[label]="b"*64
                write(kw["phase_paths"]["resume"],altered)
                hashes=dict(kw["phase_hashes"]);hashes["resume"]=sha(kw["phase_paths"]["resume"])
                approval["phase_sha256"]=hashes;write(kw["approval_path"],approval)
                bad=dict(kw,phase_hashes=hashes,approval_sha=sha(kw["approval_path"]))
                with self.subTest(label=label),self.assertRaises(ValueError): self.verify(bad)
            for marker in ({"status":"failed"},{"result":"parity_pass"},{"status":"complete"}):
                write(kw["phase_paths"]["resume"],marker)
                hashes=dict(kw["phase_hashes"]);hashes["resume"]=sha(kw["phase_paths"]["resume"])
                approval["phase_sha256"]=hashes;write(kw["approval_path"],approval)
                with self.assertRaises(ValueError): self.verify(dict(kw,phase_hashes=hashes,approval_sha=sha(kw["approval_path"])))

    def test_checkpoint_corruption_or_wrong_provenance_fails(self):
        with tempfile.TemporaryDirectory() as d:
            kw,_,_=self.make_fixture(Path(d))
            with self.assertRaises(ValueError): self.verify(dict(kw,source_lease_sha="b"*64))
            with self.assertRaises(ValueError): self.verify(dict(kw,manifest_sha="b"*64))
            for name in ("tokenizer","environment"):
                wrong=dict(kw["checkpoint_identity"],**{name:"b"*64})
                with self.subTest(name=name),self.assertRaises(ValueError):
                    self.verify(dict(kw,checkpoint_identity=wrong))
            (Path(kw["checkpoint"])/"optimizer.pt").write_bytes(b"tampered")
            with self.assertRaises(ValueError): self.verify(kw)

if __name__=="__main__": unittest.main()
