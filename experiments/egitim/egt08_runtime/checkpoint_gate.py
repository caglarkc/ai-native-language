"""CPU-only checkpoint and short-lived operator capsule validation for EGT-08.

No pickle deserialization or model loading. EGT-03 verifier is injected from the
reviewed source bundle. This module is not the missing GPU/watchdog adapter.
"""
import hashlib
import json
import time
from pathlib import Path

EXPECTED = {"schema", "run_id", "identity", "gates", "issued_ns", "expires_ns", "operation"}

def digest_file(path):
    p = Path(path)
    if p.is_symlink() or not p.is_file(): raise ValueError("unsafe file")
    h = hashlib.sha256()
    with p.open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""): h.update(block)
    return h.hexdigest()

def approved_capsule(path, approved_sha256, run_id, identity, gates, now_ns=None):
    if not isinstance(approved_sha256, str) or digest_file(path) != approved_sha256:
        raise ValueError("capsule fingerprint")
    def unique(pairs):
        result = {}
        for k,v in pairs:
            if k in result: raise ValueError("duplicate key")
            result[k] = v
        return result
    c = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(c, dict) or set(c) != EXPECTED or c["schema"] != 1 or c["operation"] != "single_sft" or c["run_id"] != run_id or c["identity"] != identity or c["gates"] != gates:
        raise ValueError("capsule scope")
    if type(c["issued_ns"]) is not int or type(c["expires_ns"]) is not int:
        raise ValueError("capsule time")
    now = time.time_ns() if now_ns is None else now_ns
    if c["issued_ns"] > now or c["expires_ns"] < now or not 0 < c["expires_ns"] - c["issued_ns"] <= 300_000_000_000:
        raise ValueError("stale capsule")
    return c

def verify_full_checkpoint(path, item, identity, verifier, profile_bound=False):
    """verifier is EGT-03 checkpoint.verify from trusted pinned source bundle."""
    root = Path(path)
    expected = {k: identity[k] for k in ("dataset", "environment", "model", "tokenizer", "code")}
    expected["run"] = item["run_id"]
    if type(profile_bound) is not bool: raise ValueError("profile binding flag")
    if profile_bound: expected["profile"] = identity["profile"]
    verifier(root, expected)
    if digest_file(root / "manifest.json") != item["manifest_sha256"]:
        raise ValueError("checkpoint manifest mismatch")
    if digest_file(root / "rng_state.pth") != item["rng_sha256"] or digest_file(root / "sampler.json") != item["sampler_sha256"]:
        raise ValueError("checkpoint state mismatch")
    trainer = json.loads((root / "trainer_state.json").read_text())
    sampler = json.loads((root / "sampler.json").read_text())
    if trainer.get("global_step") != item["step"] or sampler.get("dataset_sha256") != identity["dataset"]:
        raise ValueError("checkpoint step or dataset")
    order = sampler.get("order")
    if not isinstance(order, list) or len(order) != 128 or len(set(order)) != 128 or sampler.get("next_index") != min(item["step"]*4, 128):
        raise ValueError("sampler order or cursor")
    return root
