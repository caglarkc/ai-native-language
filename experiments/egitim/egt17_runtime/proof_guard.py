"""CPU-only archived EGT-07 proof checks. Does not authorize a phase."""
import re
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{64}$")
MODEL_INDEX = "f14ac27ce39aa8652e83b8e3a9c59babba2831711e5b31512c1f96bfeeee09cf"
REVISION = "04d8a90549d23fc6bd7f642064003592df51e9b3"
PHASES = ("continuous","split_first","resume")

def verify(*, safety, guard, preflight, snapshot, model_files, repo_root, bundle_path,
           bundle_sha, source_lease_sha, run_id, manifest_sha, source_manifest_path, model_root,
           profile, approval_path, approval_sha, phase_paths, phase_hashes,
           checkpoint, checkpoint_identity):
    """Check archived evidence. Independent acceptance and active EGT-17 lease remain external."""
    for value in (bundle_sha, source_lease_sha, manifest_sha, approval_sha):
        if not isinstance(value,str) or not SHA.fullmatch(value): raise ValueError("digest")
    if not isinstance(phase_paths,dict) or set(phase_paths)!=set(PHASES) or not isinstance(phase_hashes,dict) or set(phase_hashes)!=set(PHASES):
        raise ValueError("phase proof set")
    if any(not isinstance(x,str) or not SHA.fullmatch(x) for x in phase_hashes.values()):
        raise ValueError("phase digest")
    archived=safety._read_json(source_manifest_path,manifest_sha)
    guard.validate_document(archived,"synthetic_preflight")
    if archived["run_id"]!=run_id or not isinstance(checkpoint_identity,dict):
        raise ValueError("archived run identity")
    for name in ("dataset","tokenizer","environment","code"):
        if archived["inputs"][name]["sha256"] != checkpoint_identity.get(name):
            raise ValueError("archived input identity")
    safety.check_checkpoint_profile(checkpoint_identity,profile)
    profile_sha=safety.profile_digest(profile)
    safety.verify_bundle(repo_root,bundle_path,bundle_sha)
    model_files.verify(model_root,REVISION)
    if safety._sha(Path(model_root)/"model.safetensors.index.json") != MODEL_INDEX:
        raise ValueError("model index")
    expected={"schema":1,"decision":"accepted","run_id":run_id,"manifest_sha256":manifest_sha,
              "lease_sha256":source_lease_sha,"bundle_sha256":bundle_sha,"profile_sha256":profile_sha,
              "model_sha256":MODEL_INDEX,"phase_sha256":phase_hashes}
    approval=safety._read_json(approval_path,approval_sha)
    if approval!=expected or type(approval.get("schema")) is not int:
        raise ValueError("independent acceptance mismatch")
    phases=[safety._read_json(phase_paths[p],phase_hashes[p]) for p in PHASES]
    for item in phases:
        if not isinstance(item,dict) or any(item.get(k)!=v for k,v in
            (("run_id",run_id),("manifest_sha256",manifest_sha),("lease_sha256",source_lease_sha),
             ("bundle_sha256",bundle_sha),("profile_sha256",profile_sha),("profile",profile))):
            raise ValueError("phase identity mismatch")
    if not isinstance(checkpoint_identity,dict) or checkpoint_identity.get("run")!=run_id or checkpoint_identity.get("model")!=MODEL_INDEX or checkpoint_identity.get("code")!=bundle_sha:
        raise ValueError("checkpoint identity")
    info=snapshot.verify_resume(checkpoint,checkpoint_identity,4)
    checkpoint_sha=safety._sha(Path(checkpoint)/"manifest.json")
    if info["global_step"]!=2 or info["next_index"]!=8 or phases[1].get("checkpoint_manifest_sha256")!=checkpoint_sha:
        raise ValueError("checkpoint binding")
    compared=preflight.compare(*phases)
    if not isinstance(compared,dict) or compared.get("result")!="parity_pass":
        raise ValueError("parity failed")
    return {"schema":1,"profile_sha256":profile_sha,"model_sha256":MODEL_INDEX,
            "bundle_sha256":bundle_sha,"eg07_parity_sha256":approval_sha,
            "source_lease_sha256":source_lease_sha,"checkpoint_manifest_sha256":checkpoint_sha,
            "phase_sha256":dict(phase_hashes),"live_resources_checked":False}
