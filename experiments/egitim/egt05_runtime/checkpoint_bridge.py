"""Prepare verified trusted Trainer files for EGT-03 atomic publication.

This adapter never deserializes optimizer or RNG pickle files. A separate EGT-07
must prove that the trainer's actual sampler obeys the recorded order/cursor.
"""
import hashlib
import importlib.util
import json
import re
import shutil
import stat
import tempfile
from pathlib import Path

SHA = re.compile(r"^[a-f0-9]{64}$")
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
TRAINER_FILES = {"adapter_model.safetensors", "adapter_config.json", "optimizer.pt",
                 "scheduler.pt", "trainer_state.json", "rng_state.pth"}

def checkpoint_module():
    path = Path(__file__).resolve().parent.parent / "egt03" / "checkpoint.py"
    spec = importlib.util.spec_from_file_location("egt03_checkpoint_bridge", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def validate_sampler(sampler, dataset_hash):
    if not isinstance(sampler, dict) or set(sampler) != {"schema", "dataset_sha256", "seed", "epoch", "order", "next_index"}:
        raise ValueError("sampler schema")
    if sampler["schema"] != 1 or not isinstance(dataset_hash, str) or not SHA.fullmatch(dataset_hash) or sampler["dataset_sha256"] != dataset_hash:
        raise ValueError("sampler dataset")
    if type(sampler["seed"]) is not int or sampler["seed"] != 3407 or sampler["epoch"] != 0:
        raise ValueError("sampler seed/epoch")
    order = sampler["order"]
    if not isinstance(order, list) or not order or not all(isinstance(x, str) and ID.fullmatch(x) for x in order):
        raise ValueError("sampler order")
    if len(order) != len(set(order)) or type(sampler["next_index"]) is not int or not 0 <= sampler["next_index"] <= len(order):
        raise ValueError("sampler cursor")

def publish(trainer_dir, destination, identity, sampler):
    source = Path(trainer_dir)
    if source.is_symlink() or not source.is_dir():
        raise ValueError("invalid trainer directory")
    validate_sampler(sampler, identity.get("dataset"))
    for name in TRAINER_FILES:
        path = source / name
        if path.is_symlink() or not path.is_file() or not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode):
            raise ValueError("missing or unsafe trainer file: " + name)
    target = Path(destination)
    with tempfile.TemporaryDirectory(prefix=".egt05-snapshot-", dir=target.parent) as temp:
        staging = Path(temp)
        for name in TRAINER_FILES:
            shutil.copyfile(source / name, staging / name, follow_symlinks=False)
        (staging / "sampler.json").write_text(json.dumps(sampler, sort_keys=True, separators=(",", ":")), encoding="utf-8")
        return checkpoint_module().publish(staging, target, identity)

def verify_published(destination, identity):
    return checkpoint_module().verify(destination, identity)
