"""CPU-only EGT-17 pre-child proof guard. Does not launch or authorize a run."""
import re

SHA = re.compile(r"^[0-9a-f]{64}$")
MODEL_INDEX = "f14ac27ce39aa8652e83b8e3a9c59babba2831711e5b31512c1f96bfeeee09cf"
PHASES = ("continuous", "split_first", "resume")


def verify(*, safety, preflight, repo_root, bundle_path, bundle_sha, lease_path,
           lease_sha, run_id, manifest_sha, runtime_root, model_root, model_index,
           profile, approval_path, approval_sha, phase_paths, phase_hashes,
           phase_seconds, predicted_bytes):
    """Call with trusted imported safety/preflight modules and independently pinned hashes.

    Checks are necessary but not sufficient: no process may be launched by this
    module. Caller must authenticate the external acceptance and input hashes.
    """
    for digest in (bundle_sha, lease_sha, manifest_sha, approval_sha):
        if not isinstance(digest, str) or not SHA.fullmatch(digest):
            raise ValueError("invalid pinned digest")
    if type(phase_seconds) is not int or not 6 <= phase_seconds <= 300:
        raise ValueError("short phase limit")
    if not isinstance(phase_paths, dict) or set(phase_paths) != set(PHASES) or not isinstance(phase_hashes, dict) or set(phase_hashes) != set(PHASES):
        raise ValueError("phase proof set")
    if any(not isinstance(x, str) or not SHA.fullmatch(x) for x in phase_hashes.values()):
        raise ValueError("phase digest")
    profile_sha = safety.profile_digest(profile)
    if safety._sha(model_index) != MODEL_INDEX:
        raise ValueError("model index mismatch")
    safety.verify_bundle(repo_root, bundle_path, bundle_sha)
    resources = safety.check_lease(lease_path, lease_sha, run_id, manifest_sha,
                                   runtime_root, model_root, phase_seconds, predicted_bytes)
    approval = safety._read_json(approval_path, approval_sha)
    expected = {"schema": 1, "decision": "accepted", "run_id": run_id,
                "manifest_sha256": manifest_sha, "lease_sha256": lease_sha,
                "bundle_sha256": bundle_sha, "profile_sha256": profile_sha,
                "model_sha256": MODEL_INDEX, "phase_sha256": phase_hashes}
    if approval != expected or type(approval.get("schema")) is not int:
        raise ValueError("independent acceptance mismatch")
    phases = [safety._read_json(phase_paths[p], phase_hashes[p]) for p in PHASES]
    for item in phases:
        if any(item.get(k) != v for k, v in (("run_id", run_id), ("manifest_sha256", manifest_sha),
               ("lease_sha256", lease_sha), ("bundle_sha256", bundle_sha), ("profile_sha256", profile_sha))):
            raise ValueError("phase identity mismatch")
    compared = preflight.compare(*phases)
    if not isinstance(compared, dict) or compared.get("result") != "parity_pass":
        raise ValueError("parity failed")
    return {"schema": 1, "profile_sha256": profile_sha, "model_sha256": MODEL_INDEX,
            "bundle_sha256": bundle_sha, "eg07_parity_sha256": approval_sha,
            "lease_sha256": lease_sha, "phase_sha256": dict(phase_hashes), "resources": resources}
