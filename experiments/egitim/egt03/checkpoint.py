"""Fail-closed, immutable checkpoint publication; does not deserialize checkpoint data."""
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

REQUIRED = {"adapter_model.safetensors", "adapter_config.json", "optimizer.pt",
            "scheduler.pt", "trainer_state.json", "rng_state.pth", "sampler.json"}
IDENTITY = {"run", "dataset", "model", "tokenizer", "environment", "code"}
HEX = re.compile(r"^[0-9a-f]{64}$")
NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")

def _identity(value):
    if not isinstance(value, dict) or set(value) not in (IDENTITY, IDENTITY | {"profile"}):
        raise ValueError("identity fields")
    if not isinstance(value["run"], str) or not NAME.fullmatch(value["run"]):
        raise ValueError("run identity")
    if any(not isinstance(value[k], str) or not HEX.fullmatch(value[k]) for k in set(value) - {"run"}):
        raise ValueError("identity hash")

def _files(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("unsafe directory")
    result = {}
    for entry in directory.iterdir():
        if entry.is_symlink() or not stat.S_ISREG(entry.stat(follow_symlinks=False).st_mode):
            raise ValueError("nonregular entry")
        result[entry.name] = entry
    return result

def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def _verify(path, identity, staged=False):
    _identity(identity)
    path = Path(path)
    if not staged and (path.name.startswith(".") or not NAME.fullmatch(path.name)):
        raise ValueError("not a published checkpoint")
    files = _files(path)
    if set(files) != REQUIRED | {"manifest.json", "COMMITTED"}:
        raise ValueError("unexpected or missing checkpoint files")
    try:
        data = json.loads(files["manifest.json"].read_text(encoding="utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise ValueError("invalid manifest") from exc
    if not isinstance(data, dict) or set(data) != {"schema", "identity", "files"}:
        raise ValueError("manifest schema")
    if data["schema"] != 1 or data["identity"] != identity or not isinstance(data["files"], dict):
        raise ValueError("manifest identity")
    if set(data["files"]) != REQUIRED:
        raise ValueError("manifest file list")
    for name in sorted(REQUIRED):
        expected = data["files"][name]
        if not isinstance(expected, str) or not HEX.fullmatch(expected) or _hash(files[name]) != expected:
            raise ValueError("file hash mismatch: " + name)
    marker = files["COMMITTED"].read_text(encoding="ascii")
    if marker != _hash(files["manifest.json"]) + "\n":
        raise ValueError("invalid commit marker")
    return data

def verify(path, identity):
    return _verify(path, identity)

class PublicationUncertain(RuntimeError):
    """Rename completed but durable publication could not be confirmed."""

def publish(source, destination, identity):
    """Copy to a private sibling staging directory and atomically publish a new name.

    Never replace an existing checkpoint. Concurrent untrusted writers are unsupported.
    Source must be a complete, trusted Trainer snapshot; pickle files are never loaded.
    """
    _identity(identity)
    source, destination = Path(source), Path(destination)
    files = _files(source)
    if set(files) != REQUIRED:
        raise ValueError("incomplete source")
    parent = destination.parent
    if not NAME.fullmatch(destination.name) or parent.is_symlink() or not parent.is_dir() or destination.exists() or destination.is_symlink():
        raise ValueError("unsafe destination")
    stage = Path(tempfile.mkdtemp(prefix=".checkpoint-stage-", dir=parent))
    try:
        for name in sorted(REQUIRED):
            shutil.copyfile(files[name], stage / name, follow_symlinks=False)
        hashes = {name: _hash(stage / name) for name in sorted(REQUIRED)}
        payload = {"schema": 1, "identity": identity, "files": hashes}
        with (stage / "manifest.json").open("x", encoding="utf-8") as f:
            json.dump(payload, f, sort_keys=True, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        for name in REQUIRED:
            with (stage / name).open("rb") as f:
                os.fsync(f.fileno())
        with (stage / "COMMITTED").open("x", encoding="ascii") as f:
            f.write(_hash(stage / "manifest.json") + "\n")
            f.flush()
            os.fsync(f.fileno())
        fd = os.open(stage, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
        _verify(stage, identity, staged=True)
        if destination.exists() or destination.is_symlink():
            raise ValueError("destination already exists")
        os.rename(stage, destination)
        try:
            fd = os.open(parent, os.O_RDONLY)
            try: os.fsync(fd)
            finally: os.close(fd)
        except OSError as exc:
            raise PublicationUncertain("renamed but parent sync failed; inspect before reuse") from exc
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    try:
        return verify(destination, identity)
    except (ValueError, OSError) as exc:
        raise PublicationUncertain("published checkpoint failed final verification") from exc
