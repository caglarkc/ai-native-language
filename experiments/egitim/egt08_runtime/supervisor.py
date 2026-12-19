"""Owned subprocess supervisor for a trusted, reviewed production worker.

No GPU work on import. This supervisor requires the separately reviewed worker
entry executable; it never selects an alternative entrypoint or retries.
"""
import hashlib
import json
import os
import re
import signal
import subprocess
from pathlib import Path

PHASES = {"start", "resume"}

def launch(*, phase, run_id, root, model_dir, lease_path, lease_sha, manifest_sha,
           authorization_path, authorization_sha, phase_seconds, predicted_bytes,
           worker_path, worker_sha, request, safety, verify_bundles, verify_capsule):
    if phase not in PHASES or not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",run_id):
        raise ValueError("invalid phase or run")
    if type(phase_seconds) is not int or phase_seconds < 6:
        raise ValueError("invalid deadline")
    root=Path(root); worker=Path(worker_path)
    if not root.is_absolute() or root.is_symlink() or root.resolve()!=root or not root.is_dir():
        raise ValueError("unsafe root")
    if not worker.is_absolute() or worker.is_symlink() or worker.resolve()!=worker or not worker.is_file():
        raise ValueError("unsafe worker")
    if not isinstance(worker_sha,str) or hashlib.sha256(worker.read_bytes()).hexdigest()!=worker_sha:
        raise ValueError("worker identity")
    if not isinstance(request,dict) or request.get("run_id") != run_id or request.get("phase") != phase:
        raise ValueError("request identity")
    if (phase == "start" and request.get("resume") is not None) or (phase == "resume" and not request.get("resume")):
        raise ValueError("resume scope")
    # Both callbacks must authenticate independent operator-approved manifests.
    verify_bundles(); verify_capsule()
    safety.check_authorization(authorization_path,authorization_sha,run_id,phase)
    safety.check_lease(lease_path,lease_sha,run_id,manifest_sha,root,model_dir,phase_seconds,predicted_bytes)
    claim=root / (run_id + "." + phase + ".supervisor-claim")
    with claim.open("x", encoding="utf-8") as f:
        json.dump({"run_id":run_id,"phase":phase,"lease_sha":lease_sha},f,sort_keys=True)
        f.flush(); os.fsync(f.fileno())
    fd=os.open(root,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)
    allowed=("PATH","HOME","VIRTUAL_ENV","LD_LIBRARY_PATH","CUDA_VISIBLE_DEVICES","LANG")
    env={k:os.environ[k] for k in allowed if k in os.environ}
    env.update({"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1"})
    proc=subprocess.Popen([os.sys.executable,str(worker)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,start_new_session=True,env=env)
    try:
        out,err=proc.communicate(json.dumps(request).encode(),timeout=phase_seconds-5)
    except subprocess.TimeoutExpired:
        try: os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError: pass
        try: proc.communicate(timeout=5)
        except subprocess.TimeoutExpired as exc: raise RuntimeError("termination uncertain") from exc
        raise TimeoutError("owned worker deadline; inspect checkpoint before any retry")
    if proc.returncode:
        raise RuntimeError("worker failed; no automatic retry")
    if len(out)>65536: raise ValueError("worker output limit")
    result=json.loads(out)
    if not isinstance(result,dict) or result.get("run_id")!=run_id or result.get("status") not in ("complete","environmental_interruption"):
        raise ValueError("invalid worker receipt")
    return result
