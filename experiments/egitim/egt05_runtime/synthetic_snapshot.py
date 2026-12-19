"""Synthetic stream checkpoint metadata checks; no model or optimizer loading."""
import hashlib
import importlib.util
import json
from pathlib import Path

def _bridge():
    path = Path(__file__).resolve().with_name("checkpoint_bridge.py")
    spec = importlib.util.spec_from_file_location("egt05_checkpoint_bridge", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def stream_order(updates):
    if type(updates) is not int or not 2 <= updates <= 8:
        raise ValueError("synthetic updates")
    return [f"egtsyn-{i:02}" for i in range(4 * updates - 1)]

def dataset_spec_bytes(updates):
    spec = {"schema":1, "order":stream_order(updates), "input_ids":[1] + [1082]*1663 + [1616]*383 + [2],
            "labels":[-100]*1664 + [1616]*383 + [2], "attention_mask":[1]*2048}
    body = json.dumps(spec, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return body

def dataset_hash(updates):
    return hashlib.sha256(dataset_spec_bytes(updates)).hexdigest()

def sampler(updates, step):
    order = stream_order(updates)
    if type(step) is not int or not 1 <= step <= updates:
        raise ValueError("invalid optimizer step")
    return {"schema":1, "dataset_sha256":dataset_hash(updates), "seed":3407,
            "epoch":0, "order":order, "next_index":min(step * 4, len(order))}

def publish(trainer_checkpoint, destination, identity, updates, step):
    if identity.get("dataset") != dataset_hash(updates):
        raise ValueError("synthetic dataset identity mismatch")
    state_path = Path(trainer_checkpoint) / "trainer_state.json"
    if state_path.is_symlink() or not state_path.is_file():
        raise ValueError("missing trainer state")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("global_step") != step:
        raise ValueError("trainer step mismatch")
    return _bridge().publish(trainer_checkpoint, destination, identity, sampler(updates, step))

def verify_resume(checkpoint, identity, updates):
    _bridge().verify_published(checkpoint, identity)
    root = Path(checkpoint)
    state = json.loads((root / "trainer_state.json").read_text(encoding="utf-8"))
    data = json.loads((root / "sampler.json").read_text(encoding="utf-8"))
    step = state.get("global_step")
    if data != sampler(updates, step) or identity.get("dataset") != dataset_hash(updates):
        raise ValueError("resume sampler mismatch")
    return {"checkpoint":str(root), "global_step":step, "next_index":data["next_index"]}
