"""Operator-approved EGT-08 source manifest; does not start a runtime."""
import hashlib
import json
from pathlib import Path

FILES = frozenset(("experiments/egitim/egt04_05/sft.py",
                   "experiments/egitim/egt08_runtime/fit_gate.py",
                   "experiments/egitim/egt08_runtime/single_run.py",
                   "experiments/egitim/egt08_runtime/checkpoint_gate.py",
                   "experiments/egitim/egt08_runtime/integration.py",
                   "experiments/egitim/egt08_runtime/production_bundle.py",
                   "experiments/egitim/egt08_runtime/production_worker.py",
                   "experiments/egitim/egt08_runtime/worker_envelope.py",
                   "experiments/egitim/egt08_runtime/child.py",
                   "experiments/egitim/egt08_runtime/manager_runtime.py",
                   "experiments/egitim/egt08_runtime/supervisor.py"))

def verify(repo_root, manifest_path, approved_sha, shared_safety, shared_manifest, shared_sha):
    root = Path(repo_root)
    if not root.is_absolute() or root.resolve() != root or not root.is_dir():
        raise ValueError("unsafe root")
    # Preserve the unmodified exact #94 SOURCE_FILES contract.
    shared_safety.verify_bundle(root, shared_manifest, shared_sha)
    path = Path(manifest_path)
    if not path.is_absolute() or path.is_symlink() or path.resolve() != path or not path.is_file():
        raise ValueError("unsafe manifest")
    data = path.read_bytes()
    if not isinstance(approved_sha, str) or hashlib.sha256(data).hexdigest() != approved_sha:
        raise ValueError("unapproved production manifest")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise ValueError("duplicate manifest key")
            result[key] = value
        return result
    manifest = json.loads(data, object_pairs_hook=unique)
    if not isinstance(manifest, dict) or set(manifest) != {"schema", "files"} or manifest["schema"] != 1 or not isinstance(manifest["files"], dict) or set(manifest["files"]) != FILES:
        raise ValueError("production manifest file set")
    for name in FILES:
        target = root / name
        if target.is_symlink() or target.resolve() != target or not target.is_file():
            raise ValueError("unsafe production source")
        expected = manifest["files"][name]
        if not isinstance(expected, str) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise ValueError("production source mismatch")
    return True
