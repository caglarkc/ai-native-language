"""Explicit EGT-17 capacity launcher. Import never starts a process."""
import json, os, sys, stat, hashlib, importlib.util
from pathlib import Path
_REPO=Path(__file__).resolve().parents[3]
guard=preflight=safety=synthetic_snapshot=model_files=proof_guard=None

def _read_pinned(path,digest,limit):
    p=Path(path)
    if not p.is_absolute() or p.is_symlink() or p.resolve()!=p or not p.is_file():
        raise ValueError("unsafe pinned file")
    st=p.stat(follow_symlinks=False)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>limit:
        raise ValueError("unsafe pinned file")
    data=p.read_bytes()
    if hashlib.sha256(data).hexdigest()!=digest: raise ValueError("pinned digest")
    return data

def _unique(pairs):
    result={}
    for k,v in pairs:
        if k in result: raise ValueError("duplicate key")
        result[k]=v
    return result

def _load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
    return module

def _bootstrap(request_path,request_sha):
    global guard,preflight,safety,synthetic_snapshot,model_files,proof_guard
    cfg=json.loads(_read_pinned(request_path,request_sha,65536),object_pairs_hook=_unique)
    if not isinstance(cfg,dict) or set(cfg)!={"schema","repo_root","source_sha256","status_path","status_sha256","active","proof"} or type(cfg["schema"]) is not int or cfg["schema"]!=1 or cfg["repo_root"]!=str(_REPO):
        raise ValueError("request")
    hashes=cfg["source_sha256"]
    if not isinstance(hashes,dict) or set(hashes)!=set(_SOURCES): raise ValueError("sources")
    for name in _SOURCES: _read_pinned(Path(__file__).with_name(name),hashes[name],2*1024*1024)
    proof=cfg["proof"]
    if not isinstance(proof,dict): raise ValueError("proof")
    bundle=json.loads(_read_pinned(proof["bundle_path"],proof["bundle_sha"],65536),object_pairs_hook=_unique)
    if not isinstance(bundle,dict) or set(bundle)!={"schema","files"} or bundle["schema"]!=1 or not isinstance(bundle["files"],dict):
        raise ValueError("bundle")
    rel="experiments/egitim/egt05_runtime/runtime_safety.py"
    _read_pinned(_REPO/rel,bundle["files"][rel],2*1024*1024)
    safety=_load("runtime_safety",_REPO/rel)
    safety.verify_bundle(_REPO,proof["bundle_path"],proof["bundle_sha"])
    runtime=_REPO/"experiments/egitim/egt05_runtime"
    guard=_load("guard",runtime/"guard.py")
    preflight=_load("preflight",runtime/"preflight.py")
    synthetic_snapshot=_load("synthetic_snapshot",runtime/"synthetic_snapshot.py")
    model_files=_load("model_files",_REPO/"experiments/egitim/egt03/model_files.py")
    proof_guard=_load("proof_guard",Path(__file__).with_name("proof_guard.py"))
    return cfg

_WORKER=Path(__file__).with_name("measure_worker.py")
_SOURCES=("launcher.py","measure_worker.py","measure_kernel.py","proof_guard.py","capacity.py")
_PHASE="egt17_capacity"

def _lease(active,seconds=None):
    return safety.check_lease(active["lease_path"],active["lease_sha"],active["run_id"],
        active["manifest_sha"],active["runtime_root"],active["model_root"],
        (active["phase_seconds"] if seconds is None else seconds)+active["close_reserve_seconds"],active["predicted_bytes"])

def _admit(request_path, request_sha, in_phase=False):
    config=_bootstrap(request_path,request_sha)
    if config["status_path"]!=str(_REPO/"docs/plan/egitim/gorevler.json"):
        raise ValueError("status source")
    status=safety._read_json(config["status_path"],config["status_sha256"])
    tasks=status.get("tasks") if isinstance(status,dict) else None
    matches=[x for x in tasks if isinstance(x,dict) and x.get("id")=="EGT-07"] if isinstance(tasks,list) else []
    if len(matches)!=1 or matches[0].get("status")!="done":
        raise ValueError("EGT-07 is not accepted")
    active=config["active"]
    keys={"manifest_path","manifest_sha","lease_path","lease_sha","run_id","runtime_root",
          "model_root","auth_path","auth_sha","phase_seconds","predicted_bytes","profile","lock_path","close_reserve_seconds"}
    if not isinstance(active,dict) or set(active)!=keys or type(active["phase_seconds"]) is not int or active["phase_seconds"]<6 or type(active["close_reserve_seconds"]) is not int or active["close_reserve_seconds"]<1:
        raise ValueError("active scope")
    runtime=safety._root(active["runtime_root"])
    if _REPO!=runtime and runtime not in _REPO.parents:
        raise ValueError("source outside measured runtime")
    _lease(active,1 if in_phase else None)
    lease=safety._read_json(active["lease_path"],active["lease_sha"])
    if lease["historic_ns"]<3058*10**9: raise ValueError("historic reserve")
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
    if manifest["inputs"]["environment"]["sha256"]!=active["profile"]["lock_sha256"]:
        raise ValueError("active profile lock")
    verified=proof_guard.verify(safety=safety,guard=guard,preflight=preflight,
        snapshot=synthetic_snapshot,model_files=model_files,repo_root=str(_REPO),
        model_root=active["model_root"],profile=active["profile"],**proof)
    if verified["profile_sha256"]!=safety.profile_digest(active["profile"]):
        raise ValueError("proof profile")
    lease=safety._read_json(active["lease_path"],active["lease_sha"])
    if Path(sys.prefix).resolve()!=Path(lease["roots"]["environment"]):
        raise ValueError("environment root")
    guard.existing_module("egt17_profile","runtime_profile.py").installed(active["lock_path"])
    _lease(active,1 if in_phase else None)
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
    authorization=safety.check_authorization(active["auth_path"],active["auth_sha"],active["run_id"],_PHASE)
    if authorization["profile"]!=active["profile"]: raise ValueError("profile approval")
    preflight._exclusive(root/"egt17-capacity-claim.json",{"schema":1,"request_sha256":request_sha,"parent_pid":os.getpid()})
    allowed=("PATH","HOME","VIRTUAL_ENV","LD_LIBRARY_PATH","CUDA_VISIBLE_DEVICES","LANG")
    env={k:os.environ[k] for k in allowed if k in os.environ}
    lease=safety._read_json(active["lease_path"],active["lease_sha"])
    cache=lease["roots"]["cache"]
    env.update({"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","PYTHONNOUSERSITE":"1",
                "HOME":cache,"HF_HOME":cache,"XDG_CACHE_HOME":cache,"TORCH_HOME":cache,
                "PIP_CACHE_DIR":cache,"TMPDIR":cache})
    if "determinism" in active["profile"]:
        env["CUBLAS_WORKSPACE_CONFIG"]=safety.CUBLAS_WORKSPACE
    raw=preflight._watch([sys.executable,"-I",str(_WORKER),str(request),request_sha],b"",
                         active["phase_seconds"]-5,env)
    if raw:
        raise ValueError("unexpected worker output")
    _lease(active,1)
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
