"""Trusted EGT-08 child. No work on import; supervisor pins request and source."""
import contextlib
import hashlib
import importlib.util
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

PRODUCTION_FILES = frozenset((
 "single_run.py","checkpoint_gate.py","integration.py","production_bundle.py",
 "production_worker.py","supervisor.py","worker_envelope.py","child.py","manager_runtime.py","fit_gate.py"))

def _sha(path):
    p=Path(path)
    if not p.is_absolute() or p.is_symlink() or p.resolve()!=p or not p.is_file():
        raise ValueError("unsafe pinned file")
    h=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def _unique(pairs):
    data={}
    for key,value in pairs:
        if key in data: raise ValueError("duplicate JSON key")
        data[key]=value
    return data

def _load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def _source_check(repo, manifest, required):
    data=json.loads(Path(manifest).read_text(),object_pairs_hook=_unique)
    if not isinstance(data,dict) or set(data)!={"schema","files"} or data["schema"]!=1 or not isinstance(data["files"],dict):
        raise ValueError("source manifest")
    if set(data["files"])!=set(required): raise ValueError("source file set")
    for relative,expected in data["files"].items():
        if _sha(repo/relative)!=expected: raise ValueError("source mismatch: "+relative)

def prepare(request_path, request_sha, envelope, safety, checkpoint_gate, shared_guard, prod_bundle):
    path=Path(request_path)
    if path.stat().st_size>65536 or _sha(path)!=request_sha:
        raise ValueError("request fingerprint")
    request=json.loads(path.read_text(), object_pairs_hook=envelope._unique)
    root=path.parent
    config=envelope.validate(request,root)
    files=config["files"]; paths=config["paths"]; repo=Path(paths["repo_root"])
    runtime=Path(paths["runtime_root"])
    if repo!=runtime and runtime not in repo.parents: raise ValueError("source outside runtime root")
    for key in ("output_root","checkpoint_root"):
        p=Path(paths[key])
        if p!=runtime and runtime not in p.parents: raise ValueError("output outside runtime root")
    prod_bundle.verify(repo,files["production_bundle"]["path"],files["production_bundle"]["sha256"],
                       safety,files["shared_bundle"]["path"],files["shared_bundle"]["sha256"])
    checkpoint_gate.approved_capsule(files["capsule"]["path"],files["capsule"]["sha256"],
                                     config["run_id"],config["identity"],config["gates"])
    manifest=shared_guard.inspect(files["manifest"]["path"],files["manifest"]["sha256"],"single_sft")
    if manifest["run_id"]!=config["run_id"]: raise ValueError("run manifest")
    for key in ("dataset","tokenizer","environment"):
        if manifest["inputs"][key]["sha256"]!=config["identity"][key]:
            raise ValueError("run input identity: "+key)
    if Path(manifest["inputs"]["tokenizer"]["path"])!=Path(paths["model_root"])/"tokenizer.json":
        raise ValueError("tokenizer file binding")
    if Path(manifest["inputs"]["environment"]["path"])!=Path(files["lock"]["path"]):
        raise ValueError("environment lock binding")
    if Path(manifest["inputs"]["code"]["path"])!=Path(files["shared_bundle"]["path"]) or manifest["inputs"]["code"]["sha256"]!=files["shared_bundle"]["sha256"]:
        raise ValueError("shared bundle identity")
    auth=safety.check_authorization(files["authorization"]["path"],files["authorization"]["sha256"],
                                    config["run_id"],request["phase"])
    if safety.profile_digest(auth["profile"])!=config["identity"]["profile"]:
        raise ValueError("profile authorization binding")
    if "determinism" in auth["profile"]:
        fit=_load(Path(__file__).with_name("fit_gate.py"),"egt08_child_fit_gate")
        lease=safety._read_json(files["lease"]["path"],files["lease"]["sha256"])
        fit.verify(manifest,config["gates"],config["identity"],auth["profile"],lease,repo,safety)
    if request["resume"] is not None:
        cp=Path(request["resume"])
        item={"run_id":config["run_id"],"step":16,
              "manifest_sha256":_sha(cp/"manifest.json"),"rng_sha256":_sha(cp/"rng_state.pth"),
              "sampler_sha256":_sha(cp/"sampler.json")}
        checkpoint_gate.verify_full_checkpoint(cp,item,config["identity"],
            shared_guard.existing_module("egt08_early_checkpoint","checkpoint.py").verify,
            profile_bound="determinism" in auth["profile"])
    safety.check_lease(files["lease"]["path"],files["lease"]["sha256"],config["run_id"],
        files["manifest"]["sha256"],paths["runtime_root"],paths["model_root"],
        config["phase_seconds"],config["predicted_bytes"])
    shared_guard.existing_module("egt08_profile", "runtime_profile.py").installed(files["lock"]["path"])
    return request,config,manifest,auth

def observed_profile(torch, lock, auth):
    if not torch.cuda.is_available() or torch.cuda.device_count()!=1:
        raise ValueError("one GPU required")
    smi=subprocess.run(["nvidia-smi","--query-gpu=driver_version","--format=csv,noheader,nounits"],
                        check=True,capture_output=True,text=True,timeout=10)
    drivers=[x.strip() for x in smi.stdout.splitlines() if x.strip()]
    if len(drivers)!=1: raise ValueError("GPU driver identity")
    result = {"gpu_name":torch.cuda.get_device_name(0),
            "gpu_total_bytes":torch.cuda.get_device_properties(0).total_memory,
            "compute_capability":list(torch.cuda.get_device_capability(0)),
            "driver_version":drivers[0],"torch_version":torch.__version__,"cuda_version":torch.version.cuda,
            "python_version":platform.python_version(),"runtime_label":auth["profile"]["runtime_label"],
            "allocation_family":auth["profile"]["allocation_family"],
            "os_release_sha256":hashlib.sha256(Path("/etc/os-release").read_bytes()).hexdigest(),
            "lock_sha256":_sha(lock)}
    if "candidate" in auth["profile"]:
        safety=_load(Path(__file__).resolve().parents[1]/"egt05_runtime"/"runtime_safety.py", "egt08_candidate_safety")
        result["candidate"]=safety.observe_candidate(torch,auth["profile"]["candidate"])
    return result

def execute(request,config,auth,safety,shared_guard,checkpoint_gate,worker,bridge,harness,builder,fixtures,torch,callback_type,preflight=None):
    paths=config["paths"]; files=config["files"]; identity=config["identity"]; run_id=config["run_id"]
    if identity["dataset"]!="40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42":
        raise ValueError("EGT-01 dataset identity")
    if identity["model"]!="f14ac27ce39aa8652e83b8e3a9c59babba2831711e5b31512c1f96bfeeee09cf":
        raise ValueError("model identity")
    binding=hashlib.sha256((files["production_bundle"]["sha256"]+files["shared_bundle"]["sha256"]).encode()).hexdigest()
    if identity["code"]!=binding: raise ValueError("combined source identity")
    output_base=Path(paths["output_root"])
    if output_base.is_symlink() or not output_base.is_dir(): raise ValueError("unsafe output root")
    scratch=output_base/("start" if request["phase"]=="start" else "resume")
    if scratch.exists() or scratch.is_symlink(): raise ValueError("phase scratch already exists")
    profile=observed_profile(torch,files["lock"]["path"],auth)
    deterministic="determinism" in auth["profile"]
    if deterministic:
        if preflight is None: raise ValueError("deterministic context unavailable")
        preflight._verify_deterministic_context(torch,auth["profile"])
        profile["determinism"]=auth["profile"]["determinism"]
    if profile!=auth["profile"] or safety.profile_digest(profile)!=identity["profile"]:
        raise ValueError("observed profile mismatch")
    if Path(sys.prefix).resolve()!=Path(safety._read_json(files["lease"]["path"],files["lease"]["sha256"])["roots"]["environment"]):
        raise ValueError("environment root mismatch")
    shared_guard.verify_profile_and_model(paths["model_root"],files["lock"]["path"])
    tokenizer=harness.load_tokenizer(paths["model_root"])
    rows=list(fixtures.records())
    if fixtures.validate(rows)!=identity["dataset"]: raise ValueError("fixture manifest mismatch")
    integration=_load(Path(__file__).with_name("integration.py"),"egt08_integration")
    train,dev=integration.prepare_data(rows,tokenizer,harness,builder,"23e7432f62ca6b25c689e979627a063974fceda6")
    order=[r["metadata"]["fixture_id"] for r in train]
    checkpoint_root=Path(paths["checkpoint_root"])
    class LocalGuard:
        def check_live_resources(self):
            if deterministic: preflight._verify_deterministic_context(torch,profile)
            return safety.check_lease(files["lease"]["path"],files["lease"]["sha256"],run_id,
                files["manifest"]["sha256"],paths["runtime_root"],paths["model_root"],1,config["predicted_bytes"])
        def verify_before_worker(self, actual_run, actual_identity, gates, model_dir, output_dir):
            if actual_run!=run_id or actual_identity!=identity or gates!=config["gates"] or str(model_dir)!=paths["model_root"] or Path(output_dir)!=scratch:
                raise ValueError("worker identity")
            self.check_live_resources()
        def _item(self,path,step):
            p=Path(path)
            if p.parent!=checkpoint_root or p.name!="checkpoint-"+str(step): raise ValueError("checkpoint path")
            return {"run_id":run_id,"step":step,"manifest_sha256":_sha(p/"manifest.json"),
                    "dataset_sha256":identity["dataset"],"sampler_sha256":_sha(p/"sampler.json"),
                    "rng_sha256":_sha(p/"rng_state.pth"),"kind":"sft"}
        def verify_resume_checkpoint(self,path,actual_run,actual_identity,expected):
            if actual_run!=run_id or actual_identity!=identity or expected!=order: raise ValueError("resume identity")
            item=self._item(path,16)
            checkpoint_gate.verify_full_checkpoint(path,item,identity,
                shared_guard.existing_module("egt03_verify_resume","checkpoint.py").verify,profile_bound=deterministic)
            sample=json.loads((Path(path)/"sampler.json").read_text())
            if sample["order"]!=order: raise ValueError("sampler order")
            return {"step":16,"order_prefix":order[:64]}
        def check_resources_before_save(self,step): self.check_live_resources()
        def verify_final_checkpoint(self,path,actual_run,actual_identity,expected):
            if actual_run!=run_id or actual_identity!=identity or expected!=order: raise ValueError("final identity")
            item=self._item(path,32)
            checkpoint_gate.verify_full_checkpoint(path,item,identity,
                shared_guard.existing_module("egt03_verify_final","checkpoint.py").verify,profile_bound=deterministic)
            if json.loads((Path(path)/"sampler.json").read_text())["order"]!=order: raise ValueError("final sampler")
    guard=LocalGuard()
    result=worker.run(guard=guard,builder=builder,bridge=bridge,callback_type=callback_type,
        sequential_sampler=torch.utils.data.SequentialSampler,tokenizer=tokenizer,train_rows=train,dev_rows=dev,
        model_directory=paths["model_root"],output_dir=scratch,checkpoint_root=checkpoint_root,
        identity=identity,gates=config["gates"],run_id=run_id,resume=request["resume"],
        **({"deterministic":True} if deterministic else {}))
    receipt={"run_id":run_id,"status":result["status"],"checkpoint":result["final_checkpoint"]}
    if deterministic:
        preflight._verify_deterministic_context(torch,profile)
        receipt.update(profile_sha256=identity["profile"],fit_gate_sha256=config["gates"]["egt17"],
                       authorization_sha256=files["authorization"]["sha256"])
    return receipt

def main():
    if len(sys.argv)!=3: raise ValueError("pinned request arguments")
    request_path=Path(sys.argv[1])
    if not request_path.is_absolute() or _sha(request_path)!=sys.argv[2]: raise ValueError("request")
    request=json.loads(request_path.read_text(),object_pairs_hook=_unique)
    if not isinstance(request,dict) or set(request)!={"run_id","phase","resume","config_path","config_sha256"}:
        raise ValueError("request schema")
    config_path=Path(request["config_path"])
    if config_path.parent!=request_path.parent or config_path.stat().st_size>65536 or _sha(config_path)!=request["config_sha256"]:
        raise ValueError("config fingerprint")
    config=json.loads(config_path.read_text(),object_pairs_hook=_unique)
    repo=Path(config["paths"]["repo_root"])
    files=config["files"]
    for key in ("production_bundle","shared_bundle"):
        if _sha(files[key]["path"])!=files[key]["sha256"]: raise ValueError("source manifest fingerprint")
    prefix="experiments/egitim/egt08_runtime/"
    required=[prefix+n for n in PRODUCTION_FILES]+["experiments/egitim/egt04_05/sft.py"]
    _source_check(repo,files["production_bundle"]["path"],required)
    envelope=_load(Path(__file__).with_name("worker_envelope.py"),"egt08_envelope")
    config=envelope.validate(request,request_path.parent)
    shared=json.loads(Path(files["shared_bundle"]["path"]).read_text(),object_pairs_hook=_unique)
    shared_files=shared["files"]
    for rel in ("experiments/egitim/egt05_runtime/runtime_safety.py","experiments/egitim/egt05_runtime/guard.py"):
        if _sha(repo/rel)!=shared_files[rel]: raise ValueError("shared bootstrap mismatch")
    safety=_load(repo/"experiments/egitim/egt05_runtime/runtime_safety.py","egt08_safety")
    shared_guard=_load(repo/"experiments/egitim/egt05_runtime/guard.py","egt08_shared_guard")
    checkpoint_gate=_load(Path(__file__).with_name("checkpoint_gate.py"),"egt08_checkpoint_gate")
    prod_bundle=_load(Path(__file__).with_name("production_bundle.py"),"egt08_bundle")
    request,config,manifest,auth=prepare(request_path,sys.argv[2],envelope,safety,checkpoint_gate,shared_guard,prod_bundle)
    # All shared and production sources verified before dependency imports or GPU work.
    lease=safety._read_json(config["files"]["lease"]["path"],config["files"]["lease"]["sha256"])
    for key in ("HF_HOME","XDG_CACHE_HOME","TORCH_HOME","PIP_CACHE_DIR"):
        os.environ[key]=lease["roots"]["cache"]
    os.environ["HF_HUB_OFFLINE"]="1"
    os.environ["TRANSFORMERS_OFFLINE"]="1"
    if "determinism" in auth["profile"] and os.environ.get("CUBLAS_WORKSPACE_CONFIG")!=safety.CUBLAS_WORKSPACE:
        raise ValueError("deterministic startup environment")
    preflight=_load(repo/"experiments/egitim/egt05_runtime/preflight.py","egt08_preflight")
    sys.path.insert(0,str(repo/"experiments/egitim/egt04_05"))
    sys.path.insert(0,str(repo/"experiments/egitim"))
    import torch
    from transformers import TrainerCallback
    import harness, sft, fixtures
    worker=_load(Path(__file__).with_name("production_worker.py"),"egt08_worker")
    bridge=_load(repo/"experiments/egitim/egt05_runtime/checkpoint_bridge.py","egt08_bridge")
    log=Path(config["paths"]["runtime_root"])/(config["run_id"]+"."+request["phase"]+".worker.log")
    with preflight._deterministic_context(torch,auth["profile"],safety.CUBLAS_WORKSPACE):
        preflight._verify_deterministic_context(torch,auth["profile"])
        with log.open("x") as stream, contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            receipt=execute(request,config,auth,safety,shared_guard,checkpoint_gate,worker,bridge,harness,sft,fixtures,torch,TrainerCallback,preflight)
    print(json.dumps(receipt,sort_keys=True,separators=(",",":")))

if __name__=="__main__": main()
