"""Hash-pinned request validation; no torch, model, or network imports."""
import hashlib
import json
import re
from pathlib import Path

HEX = re.compile(r"^[0-9a-f]{64}$")
FILES = frozenset(("production_bundle","shared_bundle","capsule","manifest","lease","authorization","lock"))
PATHS = frozenset(("repo_root","runtime_root","model_root","output_root","checkpoint_root"))
IDENTITY = frozenset(("code","dataset","environment","model","tokenizer","profile"))
GATES = frozenset(("egt02","egt03","egt04","egt06","egt07","egt17","egt18","f00"))

def _file(path, limit):
    p = Path(path)
    if not p.is_absolute() or p.is_symlink() or p.resolve()!=p or not p.is_file() or p.stat().st_size > limit:
        raise ValueError("unsafe file")
    return p

def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value: raise ValueError("duplicate JSON key")
        value[key] = item
    return value

def validate(request, root):
    keys = {"run_id","phase","resume","config_path","config_sha256"}
    if not isinstance(request, dict) or set(request) != keys or request["phase"] not in ("start","resume"):
        raise ValueError("request schema")
    if not isinstance(request["run_id"],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",request["run_id"]):
        raise ValueError("request run")
    if (request["phase"] == "start") != (request["resume"] is None):
        raise ValueError("resume scope")
    if request["phase"] == "resume" and not isinstance(request["resume"],str):
        raise ValueError("resume path")
    path = _file(request["config_path"],65536)
    if path.parent != Path(root) or not isinstance(request["config_sha256"],str) or hashlib.sha256(path.read_bytes()).hexdigest()!=request["config_sha256"]:
        raise ValueError("config fingerprint")
    config = json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=_unique)
    if not isinstance(config,dict) or set(config)!={"schema","run_id","identity","gates","files","paths","phase_seconds","predicted_bytes"} or config["schema"]!=1 or config["run_id"]!=request["run_id"]:
        raise ValueError("config schema")
    for name, expected in (("identity",IDENTITY),("gates",GATES)):
        value=config[name]
        if not isinstance(value,dict) or set(value)!=expected or any(not isinstance(x,str) or not HEX.fullmatch(x) for x in value.values()):
            raise ValueError("invalid fingerprints")
    if not isinstance(config["files"],dict) or set(config["files"])!=FILES:
        raise ValueError("file set")
    for value in config["files"].values():
        if not isinstance(value,dict) or set(value)!={"path","sha256"} or not isinstance(value["sha256"],str) or not HEX.fullmatch(value["sha256"]):
            raise ValueError("file descriptor")
        target=_file(value["path"],1024*1024)
        if hashlib.sha256(target.read_bytes()).hexdigest()!=value["sha256"]:
            raise ValueError("file fingerprint")
    if not isinstance(config["paths"],dict) or set(config["paths"])!=PATHS:
        raise ValueError("directory set")
    for value in config["paths"].values():
        p=Path(value)
        if not p.is_absolute() or p.is_symlink() or p.resolve()!=p:
            raise ValueError("unsafe path")
    if Path(config["paths"]["runtime_root"])!=Path(root):
        raise ValueError("runtime root")
    if request["resume"] is not None:
        checkpoint = Path(request["resume"])
        if not checkpoint.is_absolute() or checkpoint.is_symlink() or checkpoint.resolve()!=checkpoint or checkpoint.parent != Path(config["paths"]["checkpoint_root"]):
            raise ValueError("unsafe resume path")
    if type(config["phase_seconds"]) is not int or config["phase_seconds"]<6 or type(config["predicted_bytes"]) is not int or config["predicted_bytes"]<4*1024**3:
        raise ValueError("resource bounds")
    return config

def receipt_to_single_run(receipt, run_id, verify_checkpoint, interruption_type, profile_sha=None, fit_sha=None, authorization_sha=None):
    expected={"run_id","status","checkpoint"}
    pins=(profile_sha,fit_sha,authorization_sha)
    if any(value is not None for value in pins):
        if any(not isinstance(value,str) or not HEX.fullmatch(value) for value in pins):
            raise ValueError("incomplete terminal binding")
        expected|={"profile_sha256","fit_gate_sha256","authorization_sha256"}
    if not isinstance(receipt,dict) or set(receipt)!=expected or receipt["run_id"]!=run_id or receipt["status"] not in ("complete","environmental_interruption"):
        raise ValueError("invalid terminal receipt")
    if profile_sha is not None and (receipt.get("profile_sha256")!=profile_sha or receipt.get("fit_gate_sha256")!=fit_sha or receipt.get("authorization_sha256")!=authorization_sha):
        raise ValueError("terminal profile or fit binding")
    item=verify_checkpoint(receipt["checkpoint"])
    if receipt["status"]=="complete":
        if item.get("step")!=32: raise ValueError("incomplete checkpoint")
        return {"status":"complete","step":32,"checkpoint":item}
    if item.get("step")!=16: raise ValueError("invalid interruption checkpoint")
    exc=interruption_type("verified same-run environmental interruption")
    exc.checkpoint=item
    raise exc
