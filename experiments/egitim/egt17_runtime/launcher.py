"""Explicit EGT-17 capacity launcher. Import never starts a process."""
import json
import os
import sys
from pathlib import Path

_REPO=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(_REPO/"experiments/egitim/egt05_runtime"))
sys.path.insert(0,str(_REPO/"experiments/egitim/egt03"))
import guard, preflight, runtime_safety as safety, synthetic_snapshot, model_files
import proof_guard

_WORKER=Path(__file__).with_name("measure_worker.py")
_SOURCES=("launcher.py","measure_worker.py","measure_kernel.py","proof_guard.py","capacity.py")
_PHASE="egt17_capacity"

def _lease(active):
    return safety.check_lease(active["lease_path"],active["lease_sha"],active["run_id"],
        active["manifest_sha"],active["runtime_root"],active["model_root"],
        active["phase_seconds"],active["predicted_bytes"])

def _admit(request_path, request_sha):
    if safety._regular(request_path).stat().st_size > 65536:
        raise ValueError("request size")
    config=safety._read_json(request_path,request_sha)
    if not isinstance(config,dict) or set(config)!={"schema","repo_root","source_sha256","status_path","status_sha256","active","proof"} or config["schema"]!=1:
        raise ValueError("request schema")
    if config["repo_root"]!=str(_REPO):
        raise ValueError("source root")
    hashes=config["source_sha256"]
    if not isinstance(hashes,dict) or set(hashes)!=set(_SOURCES):
        raise ValueError("source set")
    for name in _SOURCES:
        if safety._sha(Path(__file__).with_name(name)) != hashes[name]:
            raise ValueError("source mismatch")
    status=safety._read_json(config["status_path"],config["status_sha256"])
    tasks=status.get("tasks") if isinstance(status,dict) else None
    matches=[x for x in tasks if isinstance(x,dict) and x.get("id")=="EGT-07"] if isinstance(tasks,list) else []
    if len(matches)!=1 or matches[0].get("status")!="done":
        raise ValueError("EGT-07 is not accepted")
    active=config["active"]
    keys={"manifest_path","manifest_sha","lease_path","lease_sha","run_id","runtime_root",
          "model_root","auth_path","auth_sha","phase_seconds","predicted_bytes","profile","lock_path"}
    if not isinstance(active,dict) or set(active)!=keys or type(active["phase_seconds"]) is not int or active["phase_seconds"]<6:
        raise ValueError("active scope")
    _lease(active)
    manifest=guard.inspect(active["manifest_path"],active["manifest_sha"],"synthetic_preflight")
    if manifest["run_id"]!=active["run_id"]:
        raise ValueError("manifest run")
    authorization=safety.check_authorization(active["auth_path"],active["auth_sha"],active["run_id"],_PHASE)
    if authorization["profile"]!=active["profile"]:
        raise ValueError("profile approval")
    proof=config["proof"]
    keys={"bundle_path","bundle_sha","source_lease_sha","run_id","manifest_sha",
          "source_manifest_path","approval_path","approval_sha","phase_paths","phase_hashes",
          "checkpoint","checkpoint_identity"}
    if not isinstance(proof,dict) or set(proof)!=keys:
        raise ValueError("proof schema")
    if manifest["inputs"]["code"]["sha256"]!=proof["bundle_sha"] or manifest["inputs"]["environment"]["path"]!=active["lock_path"]:
        raise ValueError("active bundle or lock")
    verified=proof_guard.verify(safety=safety,guard=guard,preflight=preflight,
        snapshot=synthetic_snapshot,model_files=model_files,repo_root=str(_REPO),
        model_root=active["model_root"],profile=active["profile"],**proof)
    if verified["profile_sha256"]!=safety.profile_digest(active["profile"]):
        raise ValueError("proof profile")
    lease=safety._read_json(active["lease_path"],active["lease_sha"])
    if Path(sys.prefix).resolve()!=Path(lease["roots"]["environment"]):
        raise ValueError("environment root")
    guard.existing_module("egt17_profile","runtime_profile.py").installed(active["lock_path"])
    _lease(active)
    return config,verified

def launch(request_path,request_sha):
    config,proof=_admit(request_path,request_sha)
    active=config["active"]
    root=safety._root(active["runtime_root"])
    request=safety._regular(request_path)
    if request.parent!=root:
        raise ValueError("request root")
    receipt=root/"egt17-capacity-result.json"
    if receipt.exists() or receipt.is_symlink():
        raise ValueError("existing receipt")
    _lease(active)
    preflight._exclusive(root/"egt17-capacity-claim.json",{"schema":1,"request_sha256":request_sha})
    allowed=("PATH","HOME","VIRTUAL_ENV","LD_LIBRARY_PATH","CUDA_VISIBLE_DEVICES","LANG")
    env={k:os.environ[k] for k in allowed if k in os.environ}
    env.update({"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","PYTHONNOUSERSITE":"1"})
    raw=preflight._watch([sys.executable,str(_WORKER),str(request),request_sha],b"",
                         active["phase_seconds"]-5,env)
    if raw:
        raise ValueError("unexpected worker output")
    _lease(active)
    if safety._regular(receipt).stat().st_size > 4096:
        raise ValueError("receipt size")
    result=safety._read_json(receipt,safety._sha(receipt))
    keys={"schema","request_sha256","profile_sha256","eg07_parity_sha256","load_seconds",
          "prompt_tokens","generated_tokens","generation_seconds","peak_cuda_bytes","max_new_tokens"}
    if not isinstance(result,dict) or set(result)!=keys or result["schema"]!=1:
        raise ValueError("receipt schema")
    if (result["request_sha256"]!=request_sha or result["profile_sha256"]!=proof["profile_sha256"]
        or result["eg07_parity_sha256"]!=proof["eg07_parity_sha256"]):
        raise ValueError("receipt provenance")
    import math
    for key in ("load_seconds","generation_seconds"):
        if type(result[key]) not in (int,float) or not math.isfinite(result[key]) or result[key]<=0:
            raise ValueError("invalid timing")
    if any(type(result[k]) is not int or result[k]<=0 for k in ("prompt_tokens","generated_tokens","peak_cuda_bytes")):
        raise ValueError("invalid counts")
    if result["prompt_tokens"]!=3 or result["max_new_tokens"]!=384 or result["generated_tokens"]>384:
        raise ValueError("fixed prompt or generation cap")
    return result
