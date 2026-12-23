"""Owned subprocess supervisor for a trusted, reviewed production worker.

No GPU work on import. This supervisor requires the separately reviewed worker
entry executable; it never selects an alternative entrypoint or retries.
"""
import hashlib
import json
import os
import re
import signal
import selectors
import time
import subprocess
import tempfile
from pathlib import Path
from worker_envelope import validate as validate_request

PHASES = {"start", "resume"}

def launch(*, phase, run_id, root, model_dir, lease_path, lease_sha, manifest_sha,
           authorization_path, authorization_sha, phase_seconds, predicted_bytes,
           worker_path, worker_sha, request_path, request_sha, safety, verify_bundles, verify_capsule, verify_receipt):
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
    request_file=Path(request_path)
    if not request_file.is_absolute() or request_file.is_symlink() or request_file.resolve()!=request_file or request_file.parent != root or not request_file.is_file() or request_file.stat().st_size > 65536:
        raise ValueError("unsafe request file")
    data=request_file.read_bytes()
    if hashlib.sha256(data).hexdigest()!=request_sha: raise ValueError("request fingerprint")
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise ValueError("duplicate request key")
            result[key]=value
        return result
    request=json.loads(data,object_pairs_hook=unique)
    if not isinstance(request,dict) or request.get("run_id") != run_id or request.get("phase") != phase:
        raise ValueError("request identity")
    if (phase == "start" and request.get("resume") is not None) or (phase == "resume" and not request.get("resume")):
        raise ValueError("resume scope")
    config = validate_request(request, root)
    if config["phase_seconds"] != phase_seconds or config["predicted_bytes"] != predicted_bytes:
        raise ValueError("request resource mismatch")
    files = config["files"]
    if (files["lease"] != {"path":str(lease_path),"sha256":lease_sha} or
        files["authorization"] != {"path":str(authorization_path),"sha256":authorization_sha} or
        files["manifest"]["sha256"] != manifest_sha or
        config["paths"]["model_root"] != str(model_dir)):
        raise ValueError("supervisor request mismatch")
    # Both callbacks must authenticate independent operator-approved manifests.
    verify_bundles(); verify_capsule()
    auth=safety.check_authorization(authorization_path,authorization_sha,run_id,phase)
    if safety.profile_digest(auth["profile"])!=config["identity"]["profile"]:
        raise ValueError("profile authorization binding")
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
    if "determinism" in auth["profile"]: env["CUBLAS_WORKSPACE_CONFIG"]=safety.CUBLAS_WORKSPACE
    # Pass an owned, pinned file rather than blocking on an unread child stdin.
    proc=subprocess.Popen([os.sys.executable,str(worker),str(request_file),request_sha],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,start_new_session=True,env=env,cwd=config["paths"]["repo_root"])
    selector=selectors.DefaultSelector(); data=bytearray(); deadline=time.monotonic()+phase_seconds-5
    outcome="failure"
    try:
        selector.register(proc.stdout,selectors.EVENT_READ)
        while True:
            remaining=deadline-time.monotonic()
            if remaining <= 0 or not selector.select(remaining): raise TimeoutError("owned worker deadline")
            chunk=os.read(proc.stdout.fileno(),4096)
            if not chunk: break
            data.extend(chunk)
            if len(data)>65536: raise ValueError("worker output limit")
        if proc.wait(timeout=max(0.01,deadline-time.monotonic())) != 0:
            raise RuntimeError("worker failed; no automatic retry")
        result=json.loads(bytes(data))
        expected={"run_id","status","checkpoint"}
        if "determinism" in auth["profile"]: expected|={"profile_sha256","fit_gate_sha256","authorization_sha256"}
        if not isinstance(result,dict) or set(result) != expected or result["run_id"]!=run_id or result["status"] not in ("complete","environmental_interruption"):
            raise ValueError("invalid worker receipt")
        if "determinism" in auth["profile"] and (result["profile_sha256"]!=config["identity"]["profile"] or result["fit_gate_sha256"]!=config["gates"]["egt17"] or result["authorization_sha256"]!=authorization_sha):
            raise ValueError("worker profile or fit receipt binding")
        # Trusted verifier checks same-run/dataset full checkpoint, status and cursor.
        verify_receipt(result,request)
        # Archive only a successfully verified terminal receipt with immutable
        # request and lease bindings. A failure to persist is not completion.
        terminal=root/(run_id+"."+phase+".terminal-receipt.json")
        fd,tmp=tempfile.mkstemp(prefix=".terminal-",dir=root)
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as stream:
                json.dump({"schema":1,"request_sha256":request_sha,"lease_sha256":lease_sha,
                           "receipt":result},stream,sort_keys=True,separators=(",",":"))
                stream.flush();os.fsync(stream.fileno())
            os.link(tmp,terminal,follow_symlinks=False)
        finally:
            os.unlink(tmp)
        fd=os.open(root,os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
        outcome="complete"
        return result
    except TimeoutError:
        outcome="watchdog_timeout"
        raise
    finally:
        selector.close()
        if proc.poll() is None:
            try: os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError: pass
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired as exc: raise RuntimeError("termination uncertain") from exc
        if proc.stdout: proc.stdout.close()
        status_path=root/(run_id+"."+phase+".supervisor-result.json")
        with status_path.open("x",encoding="utf-8") as f:
            json.dump({"schema":1,"run_id":run_id,"phase":phase,"outcome":outcome,
                       "reaped":proc.poll() is not None,"returncode":proc.returncode,
                       "lease_sha256":lease_sha,"request_sha256":request_sha},f,sort_keys=True)
            f.flush(); os.fsync(f.fileno())
        fd=os.open(root,os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
