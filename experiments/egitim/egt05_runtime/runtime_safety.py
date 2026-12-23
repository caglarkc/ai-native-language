"""Conservative local checks; manager remains responsible for account and GPU lease."""
import hashlib
import json
import os
import stat
import time
from pathlib import Path

MAX_WALL_NS = 72000 * 10**9
HISTORIC_NS = 600 * 10**9
DISK_CAP = 48 * 1024**3
MIN_FREE = 56 * 1024**3
MIN_RESERVE = 4 * 1024**3
SOURCE_FILES = (
    "experiments/egitim/egt05_runtime/guard.py",
    "experiments/egitim/egt05_runtime/runtime_safety.py",
    "experiments/egitim/egt05_runtime/worker.py",
    "experiments/egitim/egt05_runtime/preflight.py",
    "experiments/egitim/egt05_runtime/synthetic_builder.py",
    "experiments/egitim/egt05_runtime/synthetic_snapshot.py",
    "experiments/egitim/egt05_runtime/checkpoint_bridge.py",
    "experiments/egitim/egt05_runtime/gradient_probe.py",
    "experiments/egitim/egt03/checkpoint.py",
    "experiments/egitim/egt03/model_files.py",
    "experiments/egitim/egt03/runtime_profile.py",
    "experiments/egitim/egt03/requirements.lock",
    "experiments/egitim/egt04_05/harness.py",
    "experiments/egitim/fixtures.py",
)

def _regular(path):
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or path.resolve() != path or not path.is_file() or not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode):
        raise ValueError("unsafe file")
    return path

def _sha(path):
    h = hashlib.sha256()
    with _regular(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()

def _object(pairs):
    out = {}
    for k,v in pairs:
        if k in out: raise ValueError("duplicate JSON key")
        out[k] = v
    return out

def _read_json(path, digest):
    if _sha(path) != digest: raise ValueError("approved fingerprint mismatch")
    return json.loads(_regular(path).read_text(encoding="utf-8"), object_pairs_hook=_object)

def _root(path):
    p = Path(path)
    if not p.is_absolute() or p.is_symlink() or not p.is_dir() or p.resolve() != p:
        raise ValueError("project root must be an absolute real directory")
    return p

def verify_bundle(repo_root, bundle_path, bundle_sha256):
    root = _root(repo_root)
    bundle = _read_json(bundle_path, bundle_sha256)
    if not isinstance(bundle, dict) or set(bundle) != {"schema", "files"} or bundle["schema"] != 1:
        raise ValueError("bundle schema")
    files = bundle["files"]
    if not isinstance(files, dict) or set(files) != set(SOURCE_FILES):
        raise ValueError("bundle file set")
    for name in SOURCE_FILES:
        p = root / name
        if p.resolve() != p or _sha(p) != files[name]:
            raise ValueError("bundle mismatch: " + name)
    return True

def _size_roots(roots):
    seen, size = set(), 0
    def visit(path):
        nonlocal size
        if path.is_symlink(): raise ValueError("symlink in project root")
        st = path.stat(follow_symlinks=False)
        key = (st.st_dev, st.st_ino)
        if key in seen: return
        seen.add(key)
        if stat.S_ISREG(st.st_mode):
            if st.st_nlink != 1: raise ValueError("hardlink in project root")
            size += max(st.st_size, getattr(st, "st_blocks", 0)*512)
        elif stat.S_ISDIR(st.st_mode):
            size += max(st.st_size, getattr(st, "st_blocks", 0)*512)
            with os.scandir(path) as entries:
                for e in entries: visit(Path(e.path))
        else:
            raise ValueError("nonregular project entry")
    for root in roots: visit(root)
    return size

def current_boot_digest():
    # No raw boot identifier is returned or logged.
    boot_id = Path("/proc/sys/kernel/random/boot_id").read_bytes().strip()
    if not boot_id:
        raise ValueError("boot identity unavailable")
    return hashlib.sha256(boot_id).hexdigest()

def check_lease(lease_path, lease_sha256, run_id, manifest_sha256, runtime_root,
                model_root, phase_seconds, predicted_bytes, now_wall_ns=None, now_boot_ns=None,
                now_boot_identity=None):
    lease = _read_json(lease_path, lease_sha256)
    keys = {"schema","run_id","manifest_sha256","wall_start_ns","boot_start_ns",
            "historic_ns","roots","deadline_wall_ns","boot_id_sha256"}
    if not isinstance(lease, dict) or set(lease) != keys or lease["schema"] != 1:
        raise ValueError("lease schema")
    if lease["run_id"] != run_id or lease["manifest_sha256"] != manifest_sha256:
        raise ValueError("lease identity")
    nums = ("wall_start_ns","boot_start_ns","historic_ns","deadline_wall_ns")
    if any(type(lease[k]) is not int or lease[k] < 0 for k in nums):
        raise ValueError("lease time")
    if lease["historic_ns"] < HISTORIC_NS or lease["historic_ns"] >= MAX_WALL_NS:
        raise ValueError("historic reserve")
    if lease["deadline_wall_ns"] > lease["wall_start_ns"] + MAX_WALL_NS - lease["historic_ns"]:
        raise ValueError("lease exceeds total wall")
    identity = current_boot_digest() if now_boot_identity is None else now_boot_identity
    expected = lease["boot_id_sha256"]
    if not isinstance(expected, str) or len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected) or identity != expected:
        raise ValueError("runtime boot identity mismatch")
    wall = time.time_ns() if now_wall_ns is None else now_wall_ns
    boot = time.clock_gettime_ns(time.CLOCK_BOOTTIME) if now_boot_ns is None else now_boot_ns
    if wall < lease["wall_start_ns"] or boot < lease["boot_start_ns"]:
        raise ValueError("clock rollback or reboot")
    elapsed = lease["historic_ns"] + max(wall - lease["wall_start_ns"], boot - lease["boot_start_ns"])
    remaining = min(MAX_WALL_NS - elapsed, lease["deadline_wall_ns"] - wall)
    if type(phase_seconds) is not int or phase_seconds <= 0 or phase_seconds * 10**9 > remaining:
        raise ValueError("phase time exceeds lease")
    if type(predicted_bytes) is not int or predicted_bytes < MIN_RESERVE:
        raise ValueError("invalid disk reserve")
    mapping = lease["roots"]
    if not isinstance(mapping, dict) or set(mapping) != {"runtime", "model", "environment", "cache"}:
        raise ValueError("project root set")
    roots = {k:_root(v) for k,v in mapping.items()}
    if roots["runtime"] != _root(runtime_root) or roots["model"] != _root(model_root):
        raise ValueError("project root identity")
    used = _size_roots(list(roots.values()))
    free = min(os.statvfs(str(root)).f_bavail * os.statvfs(str(root)).f_frsize for root in roots.values())
    if used + predicted_bytes > DISK_CAP or free < max(MIN_FREE, predicted_bytes):
        raise ValueError("insufficient project disk budget")
    return {"used_bytes":used,"free_bytes":free,"remaining_ns":remaining,"elapsed_ns":elapsed}

PROFILE_KEYS = {"gpu_name", "gpu_total_bytes", "compute_capability", "driver_version", "allocation_family",
                "torch_version", "cuda_version", "python_version", "runtime_label",
                "os_release_sha256", "lock_sha256"}

DETERMINISTIC_CUDA = "cuda-deterministic-math-v1"
CUBLAS_WORKSPACE = ":4096:8"

def validate_candidate_hardware(snapshot):
    """Validate an opt-in *candidate* observation; this does not authorize a run.

    Exact CUDA memory remains part of the snapshot and is never normalized.
    Callers must still bind live observations and authorization before admission.
    """
    keys = {"selection", "gpu_name", "gpu_total_bytes", "smi_total_mib",
            "compute_capability", "driver_version", "torch_version", "cuda_version",
            "python_version", "runtime_label", "native_bf16", "torch_arch_list"}
    if not isinstance(snapshot, dict) or set(snapshot) != keys:
        raise ValueError("candidate hardware schema")
    choice = snapshot["selection"]
    if choice == "a100-sxm4-80":
        names = ("A100-SXM4-80GB", "NVIDIA A100-SXM4-80GB")
        low, high, capability, arch = 76, 80, [8, 0], "sm_80"
        if snapshot["smi_total_mib"] != 81920:
            raise ValueError("candidate nvidia-smi memory")
    elif choice == "rtx-pro-6000-server":
        names = ("NVIDIA RTX PRO 6000 Blackwell Server Edition",)
        low, high, capability, arch = 40, 96, [12, 0], "sm_120"
        mib = snapshot["smi_total_mib"]
        if type(mib) is not int or not (40 * 1024 <= mib <= 48 * 1024 or 85 * 1024 <= mib <= 96 * 1024):
            raise ValueError("candidate nvidia-smi memory")
        if type(snapshot["gpu_total_bytes"]) is not int or not ((40 * 2**30 <= snapshot["gpu_total_bytes"] <= 48 * 2**30 and mib <= 48 * 1024) or
                (85 * 2**30 <= snapshot["gpu_total_bytes"] <= 96 * 2**30 and mib >= 85 * 1024)):
            raise ValueError("candidate capacity class")
    else:
        raise ValueError("candidate selection")
    memory = snapshot["gpu_total_bytes"]
    arches = snapshot["torch_arch_list"]
    if (snapshot["gpu_name"] not in names or type(memory) is not int or
        not low * 2**30 <= memory <= high * 2**30 or
        snapshot["compute_capability"] != capability or
        snapshot["driver_version"] != "580.82.07" or snapshot["torch_version"] != "2.8.0+cu128" or
        snapshot["cuda_version"] != "12.8" or snapshot["python_version"] != "3.12.16" or
        snapshot["runtime_label"] != "2026.07" or snapshot["native_bf16"] is not True or
        not isinstance(arches, list) or any(not isinstance(a, str) for a in arches) or arch not in arches):
        raise ValueError("candidate hardware mismatch")
    return True

def validate_profile(profile):
    if not isinstance(profile, dict) or set(profile) not in (PROFILE_KEYS, PROFILE_KEYS | {"determinism"}):
        raise ValueError("hardware profile schema")
    if "determinism" in profile and profile["determinism"] != DETERMINISTIC_CUDA:
        raise ValueError("unknown deterministic profile")
    if "determinism" in profile and (
        profile["gpu_name"] not in ("A100-SXM4-40GB", "NVIDIA A100-SXM4-40GB") or
        profile["allocation_family"] != "A100" or profile["gpu_total_bytes"] != 42405855232 or
        profile["compute_capability"] != [8, 0] or profile["driver_version"] != "580.82.07" or
        profile["torch_version"] != "2.8.0+cu128" or profile["cuda_version"] != "12.8" or
        profile["python_version"] != "3.12.16" or profile["runtime_label"] != "2026.07"):
        raise ValueError("deterministic CUDA physical profile")
    if type(profile["gpu_total_bytes"]) is not int or profile["gpu_total_bytes"] <= 0:
        raise ValueError("GPU memory")
    if profile["allocation_family"] not in ("A100", "G4"):
        raise ValueError("unauthorized allocation family")
    if not isinstance(profile["gpu_name"], str):
        raise ValueError("GPU name type")
    if profile["allocation_family"] == "A100" and "A100" not in profile["gpu_name"].upper():
        raise ValueError("A100 allocation name mismatch")
    cap = profile["compute_capability"]
    if not isinstance(cap, list) or len(cap) != 2 or any(type(x) is not int or x < 0 for x in cap):
        raise ValueError("compute capability")
    for key in PROFILE_KEYS - {"gpu_total_bytes", "compute_capability", "os_release_sha256", "lock_sha256"}:
        if not isinstance(profile[key], str) or not profile[key]:
            raise ValueError("missing profile value: " + key)
    for key in ("os_release_sha256", "lock_sha256"):
        digest = profile[key]
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid profile digest")

def profile_digest(profile):
    validate_profile(profile)
    return hashlib.sha256(json.dumps(profile, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def check_checkpoint_profile(identity, profile):
    validate_profile(profile)
    expected = profile_digest(profile) if "determinism" in profile else None
    if not isinstance(identity, dict) or (identity.get("profile") != expected) or (expected is None and "profile" in identity):
        raise ValueError("checkpoint profile identity")

def require_default_profile(profile):
    validate_profile(profile)
    if "determinism" in profile:
        raise ValueError("deterministic profile unsupported by this runtime")

def check_authorization(path, digest, run_id, phase, now_ns=None):
    value = _read_json(path, digest)
    keys = {"schema","run_id","phase","issued_ns","expires_ns","profile"}
    if not isinstance(value, dict) or set(value) != keys or value["schema"] != 1:
        raise ValueError("phase authorization schema")
    if value["run_id"] != run_id or value["phase"] != phase:
        raise ValueError("phase authorization identity")
    if type(value["issued_ns"]) is not int or type(value["expires_ns"]) is not int:
        raise ValueError("phase authorization time")
    now = time.time_ns() if now_ns is None else now_ns
    if value["issued_ns"] > now or value["expires_ns"] < now or value["expires_ns"] - value["issued_ns"] > 300*10**9:
        raise ValueError("phase authorization stale")
    validate_profile(value["profile"])
    return value
