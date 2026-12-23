"""Bind an externally approved EGT-17 fit link to actual pinned measurement bytes.

A hash or decision field does not authenticate a decision. The caller must first
verify the independent capsule, manifest, approved source and live lease.
"""
import math
from pathlib import Path

MODEL_INDEX="f14ac27ce39aa8652e83b8e3a9c59babba2831711e5b31512c1f96bfeeee09cf"
LINK_KEYS={"schema","decision","profile_sha256","eg07_parity_sha256","capacity_path",
           "capacity_sha256","request_path","request_sha256","lease_sha256","boot_id_sha256",
           "model_sha256","bundle_sha256"}
RESULT_KEYS={"schema","request_sha256","profile_sha256","eg07_parity_sha256","load_seconds",
             "prompt_tokens","generated_tokens","generation_seconds","peak_cuda_bytes","max_new_tokens"}
SOURCES=("launcher.py","measure_worker.py","measure_kernel.py","proof_guard.py","capacity.py")
ACTIVE_KEYS={"manifest_path","manifest_sha","lease_path","lease_sha","run_id","runtime_root",
             "model_root","auth_path","auth_sha","phase_seconds","predicted_bytes","profile","lock_path","close_reserve_seconds"}
PROOF_KEYS={"bundle_path","bundle_sha","source_lease_sha","run_id","manifest_sha","source_manifest_path",
            "approval_path","approval_sha","phase_paths","phase_hashes","checkpoint","checkpoint_identity"}

def verify(manifest, gates, identity, profile, live_lease, repo_root, safety):
    """Only authenticated capsule gate bindings may be presented here."""
    evidence=manifest["evidence"]
    for name,digest in gates.items():
        if evidence[name]["sha256"]!=digest: raise ValueError("manifest gate binding")
    profile_sha=safety.profile_digest(profile)
    if identity["profile"]!=profile_sha or identity["environment"]!=profile["lock_sha256"]:
        raise ValueError("SFT profile binding")
    fit=safety._read_json(evidence["egt17"]["path"],gates["egt17"])
    if not isinstance(fit,dict) or set(fit)!=LINK_KEYS or type(fit["schema"]) is not int or fit["schema"]!=1 or fit["decision"]!="accepted":
        raise ValueError("EGT-17 fit link")
    if (fit["profile_sha256"]!=profile_sha or fit["eg07_parity_sha256"]!=gates["egt07"] or
        fit["model_sha256"]!=MODEL_INDEX or fit["bundle_sha256"]!=manifest["inputs"]["code"]["sha256"]):
        raise ValueError("EGT-17 fit identity")
    capacity=safety._read_json(fit["capacity_path"],fit["capacity_sha256"])
    if not isinstance(capacity,dict) or set(capacity)!=RESULT_KEYS or type(capacity["schema"]) is not int or capacity["schema"]!=1:
        raise ValueError("EGT-17 measurement schema")
    for key in ("profile_sha256","eg07_parity_sha256","request_sha256"):
        if capacity[key]!=fit[key]: raise ValueError("EGT-17 measurement binding")
    if any(type(capacity[k]) not in (int,float) or not math.isfinite(capacity[k]) or capacity[k]<=0 for k in ("load_seconds","generation_seconds")):
        raise ValueError("EGT-17 timing")
    if (type(capacity["prompt_tokens"]) is not int or capacity["prompt_tokens"]!=3 or
        type(capacity["max_new_tokens"]) is not int or capacity["max_new_tokens"]!=384 or
        type(capacity["generated_tokens"]) is not int or not 1<=capacity["generated_tokens"]<=384 or
        type(capacity["peak_cuda_bytes"]) is not int or capacity["peak_cuda_bytes"]<=0):
        raise ValueError("EGT-17 measurement bounds")
    request=safety._read_json(fit["request_path"],fit["request_sha256"])
    if not isinstance(request,dict) or set(request)!={"schema","repo_root","source_sha256","status_path","status_sha256","active","proof"} or type(request["schema"]) is not int or request["schema"]!=1 or not isinstance(request.get("active"),dict) or not isinstance(request.get("proof"),dict):
        raise ValueError("EGT-17 request")
    active=request["active"]; proof=request["proof"]
    if set(active)!=ACTIVE_KEYS or set(proof)!=PROOF_KEYS:
        raise ValueError("EGT-17 request scope")
    if (active.get("profile")!=profile or active.get("lease_sha")!=fit["lease_sha256"] or
        proof.get("bundle_sha")!=fit["bundle_sha256"] or proof.get("approval_sha")!=gates["egt07"] or
        request.get("repo_root")!=str(repo_root)):
        raise ValueError("EGT-17 request binding")
    source=request.get("source_sha256")
    if not isinstance(source,dict) or set(source)!=set(SOURCES): raise ValueError("EGT-17 source set")
    for name in SOURCES:
        if safety._sha(Path(repo_root)/"experiments/egitim/egt17_runtime"/name)!=source[name]:
            raise ValueError("EGT-17 source binding")
    root=Path(active["runtime_root"])
    if (not root.is_absolute() or root.resolve()!=root or Path(fit["request_path"]).parent!=root or
        Path(fit["capacity_path"])!=root/"egt17-capacity-result.json"):
        raise ValueError("EGT-17 producer paths")
    measured_lease=safety._read_json(active["lease_path"],fit["lease_sha256"])
    roots=measured_lease.get("roots",{}); live_roots=live_lease.get("roots",{})
    if (measured_lease.get("run_id")!=active.get("run_id") or
        measured_lease.get("manifest_sha256")!=active.get("manifest_sha") or
        roots.get("runtime")!=str(root) or roots.get("model")!=active.get("model_root") or
        any(roots.get(k)!=live_roots.get(k) or k not in roots or k not in live_roots
            for k in ("model","environment"))):
        raise ValueError("EGT-17 lease identity")
    auth=safety._read_json(active["auth_path"],active["auth_sha"])
    if (not isinstance(auth,dict) or set(auth)!={"schema","run_id","phase","issued_ns","expires_ns","profile"} or
        type(auth["schema"]) is not int or auth["schema"]!=1 or auth["run_id"]!=active["run_id"] or
        auth["phase"]!="egt17_capacity" or auth["profile"]!=profile or
        type(auth["issued_ns"]) is not int or type(auth["expires_ns"]) is not int or
        not 0<auth["expires_ns"]-auth["issued_ns"]<=300*10**9):
        raise ValueError("EGT-17 historical authorization")
    if (fit["boot_id_sha256"]!=measured_lease.get("boot_id_sha256") or
        live_lease.get("boot_id_sha256")!=fit["boot_id_sha256"] or
        any(live_lease.get(k)!=measured_lease.get(k) or k not in live_lease or k not in measured_lease
            for k in ("wall_start_ns","boot_start_ns","historic_ns"))):
        raise ValueError("EGT-17 boot binding")
    if identity["model"]!=MODEL_INDEX: raise ValueError("model identity")
    return True
