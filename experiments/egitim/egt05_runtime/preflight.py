"""Explicit manager-controlled 4-update synthetic run phases. No automatic entrypoint.

Call in separate Python processes only after independent gate and resource
approval. This code has not been executed against a model or GPU.
"""
import hashlib
import importlib.util
import json
import os
import time
import uuid
from pathlib import Path

def _module(filename, name):
    path = Path(__file__).resolve().with_name(filename)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def _canonical_update(h, value, torch):
    if isinstance(value, torch.Tensor):
        data = value.detach().cpu().contiguous()
        if data.is_floating_point() and not bool(torch.isfinite(data).all().item()):
            raise ValueError("nonfinite result tensor")
        h.update(("tensor:" + str(data.dtype) + ":" + repr(tuple(data.shape)) + ":").encode())
        h.update(data.reshape(-1).view(torch.uint8).numpy().tobytes())
    elif isinstance(value, dict):
        h.update(b"{")
        for key in sorted(value, key=lambda k: (type(k).__name__, str(k))):
            _canonical_update(h, key, torch)
            _canonical_update(h, value[key], torch)
        h.update(b"}")
    elif isinstance(value, (list, tuple)):
        h.update(b"[")
        for item in value: _canonical_update(h, item, torch)
        h.update(b"]")
    elif value is None or type(value) in (bool, int, float, str):
        h.update((type(value).__name__ + ":" + repr(value) + ";").encode())
    else:
        raise ValueError("unsupported optimizer state")

def _digest(value, torch):
    h = hashlib.sha256()
    _canonical_update(h, value, torch)
    return h.hexdigest()

def _exclusive(path, obj):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(obj, stream, sort_keys=True, separators=(",", ":"))
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def run_phase(phase, root, manifest_path, manifest_sha256, model_dir, lock_path,
              identity, checkpoint=None, prior_result=None, prior_sha256=None):
    if phase not in ("continuous", "split_first", "resume"):
        raise ValueError("unknown phase")
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("invalid preflight root")
    guard = _module("guard.py", "egt05_phase_guard")
    snapshot = _module("synthetic_snapshot.py", "egt05_phase_snapshot")
    manifest = guard.inspect(manifest_path, manifest_sha256, "synthetic_preflight")
    if identity.get("run") != manifest["run_id"] or identity.get("dataset") != snapshot.dataset_hash(4):
        raise ValueError("run or synthetic dataset identity mismatch")
    for key in ("dataset", "code", "tokenizer", "environment"):
        if identity.get(key) != manifest["inputs"][key]["sha256"]:
            raise ValueError("manifest identity mismatch: " + key)
    if identity.get("model") != "f14ac27ce39aa8652e83b8e3a9c59babba2831711e5b31512c1f96bfeeee09cf":
        raise ValueError("model index identity mismatch")
    previous = None
    if phase == "resume":
        if checkpoint is None or prior_result is None or prior_sha256 is None:
            raise ValueError("resume proof missing")
        if guard.sha_file(prior_result) != prior_sha256:
            raise ValueError("prior transcript mismatch")
        previous = json.loads(Path(prior_result).read_text(encoding="utf-8"))
        if previous.get("phase") != "split_first" or previous.get("manifest_sha256") != manifest_sha256:
            raise ValueError("wrong prior transcript")
        info = snapshot.verify_resume(checkpoint, identity, 4)
        if info["global_step"] != 2 or previous.get("checkpoint_manifest_sha256") != guard.sha_file(Path(checkpoint) / "manifest.json"):
            raise ValueError("resume checkpoint mismatch")
        if previous.get("pid") == os.getpid():
            raise ValueError("resume requires a fresh process")
    elif any(x is not None for x in (checkpoint, prior_result, prior_sha256)):
        raise ValueError("unexpected resume input")

    # Single-use phase claim; never automatically delete or retry after failure.
    _exclusive(root / (phase + ".claim.json"), {"schema":1, "manifest_sha256":manifest_sha256, "phase":phase})
    builder = _module("synthetic_builder.py", "egt05_phase_builder")
    prior_probe = previous["probe"] if previous else None
    trainer, probe, order, seen = builder.build(manifest_path, manifest_sha256, model_dir,
        lock_path, root / (phase + "-trainer"), 4, previous_probe=prior_probe,
        stop_after=2 if phase == "split_first" else None)
    import torch
    torch.cuda.reset_peak_memory_stats()
    torch.cuda.synchronize()
    start = time.monotonic()
    trainer.train(resume_from_checkpoint=str(checkpoint) if phase == "resume" else None)
    torch.cuda.synchronize()
    seconds = time.monotonic() - start
    if seconds <= 0:
        raise ValueError("invalid timing")
    expected_step = 2 if phase == "split_first" else 4
    if trainer.state.global_step != expected_step or trainer.state.max_steps != 4:
        raise ValueError("unexpected global or scheduled step count")
    expected_seen = order[:8] if phase == "split_first" else order[8:] if phase == "resume" else order
    if seen != expected_seen:
        raise ValueError("sampler stream mismatch")
    evidence = probe.evidence()
    if len(evidence["updates"]) != expected_step:
        raise ValueError("probe update count mismatch")
    result = {"schema":1, "phase":phase, "run_id":identity["run"],
              "manifest_sha256":manifest_sha256, "pid":os.getpid(), "process_nonce":uuid.uuid4().hex,
              "global_step":expected_step, "sample_ids":seen, "probe":evidence,
              "elapsed_seconds":seconds, "nonpadding_tokens":len(seen)*2048,
              "tokens_per_second":len(seen)*2048/seconds,
              "peak_cuda_bytes":torch.cuda.max_memory_allocated()}
    if phase == "split_first":
        target = root / "checkpoint-2"
        snapshot.publish(root / (phase + "-trainer") / "checkpoint-2", target, identity, 4, 2)
        result["checkpoint_manifest_sha256"] = guard.sha_file(target / "manifest.json")
    else:
        adapters = {n:p for n,p in trainer.model.named_parameters() if p.requires_grad}
        result["adapter_sha256"] = _digest(adapters, torch)
        result["optimizer_sha256"] = _digest(trainer.optimizer.state_dict(), torch)
        result["scheduler_sha256"] = _digest(trainer.lr_scheduler.state_dict(), torch)
        result["cpu_rng_sha256"] = _digest(torch.get_rng_state(), torch)
        result["cuda_rng_sha256"] = _digest(torch.cuda.get_rng_state(), torch)
        trainer.model.eval()
        with torch.inference_mode():
            logits = trainer.model(input_ids=torch.tensor([[1,1082,1616]], device="cuda")).logits
        result["logits_sha256"] = _digest(logits, torch)
    _exclusive(root / (phase + ".result.json"), result)
    return result

def compare(continuous, first, resumed):
    if [continuous.get("phase"), first.get("phase"), resumed.get("phase")] != ["continuous", "split_first", "resume"]:
        raise ValueError("phase mismatch")
    if len({r.get("manifest_sha256") for r in (continuous, first, resumed)}) != 1:
        raise ValueError("manifest mismatch")
    if [r.get("global_step") for r in (continuous, first, resumed)] != [4, 2, 4]:
        raise ValueError("step count mismatch")
    if len({r.get("run_id") for r in (continuous, first, resumed)}) != 1:
        raise ValueError("run mismatch")
    probe = _module("gradient_probe.py", "egt05_compare_probe")
    for result, count in ((continuous, 4), (first, 2), (resumed, 4)):
        probe.validate_transcript(result.get("probe"), count)
    if resumed["probe"]["updates"][:2] != first["probe"]["updates"]:
        raise ValueError("restored probe transcript mismatch")
    if first.get("pid") == resumed.get("pid"):
        raise ValueError("resume was not a fresh process")
    expected = _module("synthetic_snapshot.py", "egt05_compare_snapshot").stream_order(4)
    if continuous.get("sample_ids") != expected or continuous.get("sample_ids") != first.get("sample_ids", []) + resumed.get("sample_ids", []):
        raise ValueError("sample order mismatch")
    keys = ("adapter_sha256", "optimizer_sha256", "scheduler_sha256",
            "cpu_rng_sha256", "cuda_rng_sha256", "logits_sha256")
    if any(not continuous.get(key) or continuous.get(key) != resumed.get(key) for key in keys):
        raise ValueError("continuous/resume parity failed")
    return {"schema":1, "result":"parity_pass", "compared":list(keys)}
