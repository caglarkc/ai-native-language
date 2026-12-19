"""Import-safe CPU-only evidence and resource gate; no downloads or model execution.

Evidence authenticity and Colab resource decisions are independently verified by
the manager. This tool verifies supplied fingerprints and numeric limits only.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import stat
from pathlib import Path

HEX = re.compile(r"^[0-9a-f]{64}$")
GATES = {"egt00", "egt01", "egt02", "egt03", "egt04", "egt06", "egt18", "f00"}
EXTRA = {"egt07", "egt17"}
INPUTS = {"code", "dataset", "tokenizer", "environment"}
MAX_SECONDS = 72000
HISTORICAL_RESERVE = 600

def sha_file(path):
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or path.resolve() != path or not path.is_file() or not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode):
        raise ValueError("evidence must be a regular non-symlink file")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def validate_document(document, mode):
    if mode not in ("synthetic_preflight", "single_sft"):
        raise ValueError("invalid mode")
    if not isinstance(document, dict) or set(document) != {"schema", "run_id", "mode", "evidence", "inputs", "resources"}:
        raise ValueError("manifest schema")
    if document["schema"] != 1 or document["mode"] != mode:
        raise ValueError("manifest mode")
    run_id = document["run_id"]
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", run_id):
        raise ValueError("run identity")
    required = GATES | (EXTRA if mode == "single_sft" else set())
    if not isinstance(document["evidence"], dict) or set(document["evidence"]) != required:
        raise ValueError("evidence gate set")
    if not isinstance(document["inputs"], dict) or set(document["inputs"]) != INPUTS:
        raise ValueError("input set")
    for group in ("evidence", "inputs"):
        for entry in document[group].values():
            if not isinstance(entry, dict) or set(entry) != {"path", "sha256"}:
                raise ValueError("file fingerprint schema")
            if not isinstance(entry["path"], str) or not entry["path"] or not isinstance(entry["sha256"], str) or not HEX.fullmatch(entry["sha256"]):
                raise ValueError("invalid fingerprint")
    resources = document["resources"]
    if not isinstance(resources, dict) or set(resources) != {"elapsed_seconds", "planned_seconds", "project_disk_bytes", "free_disk_bytes", "new_spend"}:
        raise ValueError("resource schema")
    for key in ("elapsed_seconds", "planned_seconds", "project_disk_bytes", "free_disk_bytes"):
        if type(resources[key]) is not int or resources[key] < 0:
            raise ValueError("invalid resource measurement")
    if resources["new_spend"] is not False:
        raise ValueError("new spend is not authorized")
    if resources["elapsed_seconds"] < HISTORICAL_RESERVE or resources["planned_seconds"] == 0:
        raise ValueError("missing time reserve or plan")
    if resources["elapsed_seconds"] + resources["planned_seconds"] > MAX_SECONDS:
        raise ValueError("wall time limit")
    if resources["project_disk_bytes"] > 48 * 1024**3 or resources["free_disk_bytes"] < 56 * 1024**3:
        raise ValueError("disk bounds")
    return True

def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate manifest key")
        result[key] = value
    return result

def inspect(manifest_path, expected_sha256, mode):
    if not isinstance(expected_sha256, str) or not HEX.fullmatch(expected_sha256):
        raise ValueError("approved manifest hash required")
    path = Path(manifest_path)
    if sha_file(path) != expected_sha256:
        raise ValueError("manifest fingerprint mismatch")
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("manifest too large")
    document = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_object)
    validate_document(document, mode)
    for group in ("evidence", "inputs"):
        for name, entry in document[group].items():
            if sha_file(entry["path"]) != entry["sha256"]:
                raise ValueError("fingerprint mismatch: " + name)
    return document

def existing_module(name, filename):
    root = Path(__file__).resolve().parent.parent / "egt03"
    spec = importlib.util.spec_from_file_location(name, root / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def verify_profile_and_model(model_directory, lock_path):
    """Explicit manager-invoked stage; reads installed metadata and local shards only."""
    profile = existing_module("egt03_runtime_profile", "runtime_profile.py")
    model = existing_module("egt03_model_files", "model_files.py")
    profile.installed(lock_path)
    model.verify(model_directory, model.REVISION)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", required=True)
    p.add_argument("--manifest-sha256", required=True)
    p.add_argument("--mode", choices=("synthetic_preflight", "single_sft"), required=True)
    p.add_argument("--verify-existing-model")
    p.add_argument("--lock")
    args = p.parse_args()
    result = inspect(args.manifest, args.manifest_sha256, args.mode)
    if bool(args.verify_existing_model) != bool(args.lock):
        raise ValueError("model directory and lock must be supplied together")
    if args.verify_existing_model:
        verify_profile_and_model(args.verify_existing_model, args.lock)
    print(json.dumps({"result": "fingerprints_checked", "mode": args.mode, "run_id": result["run_id"],
                      "model_and_profile_checked": bool(args.verify_existing_model)}, sort_keys=True))

if __name__ == "__main__":
    main()
