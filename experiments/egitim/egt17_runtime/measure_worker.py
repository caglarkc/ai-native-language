"""Fixed owned worker; no model output is emitted."""
import os
import sys, json, time, hashlib, platform
from pathlib import Path

def _claim_and_import():
    if len(sys.argv)!=3: raise ValueError("request")
    request=Path(sys.argv[1]); expected=sys.argv[2]
    if not request.is_absolute() or request.is_symlink() or request.resolve()!=request or not request.is_file() or request.stat().st_size>65536: raise ValueError("request")
    data=request.read_bytes()
    if hashlib.sha256(data).hexdigest()!=expected: raise ValueError("request hash")
    cfg=json.loads(data)
    root=Path(cfg["active"]["runtime_root"]); repo=Path(__file__).resolve().parents[3]
    if not root.is_absolute() or root.is_symlink() or root.resolve()!=root or request.parent!=root or cfg["repo_root"]!=str(repo): raise ValueError("root")
    claim=root/"egt17-capacity-claim.json"
    if claim.is_symlink() or not claim.is_file() or claim.stat().st_size>4096: raise ValueError("claim")
    if json.loads(claim.read_text())!={"schema":1,"request_sha256":expected,"parent_pid":os.getppid()}: raise ValueError("parent")
    for name in ("launcher.py","measure_worker.py"):
        path=Path(__file__).with_name(name)
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=cfg["source_sha256"][name]: raise ValueError("source")
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0)
    fd=os.open(root/"egt17-capacity-worker-claim.json",flags,0o600)
    try:
        os.write(fd,b"claimed");os.fsync(fd)
    finally: os.close(fd)
    os.chdir(repo)
    import importlib.util
    path=Path(__file__).with_name("launcher.py")
    spec=importlib.util.spec_from_file_location("egt17_launcher_verified",path)
    launcher=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    return launcher,expected

def main():
    launcher,request_sha=_claim_and_import()
    request_path=sys.argv[1]
    config,proof=launcher._admit(request_path,request_sha,in_phase=True)
    safety=launcher.safety
    active=config["active"]
    if "determinism" in active["profile"] and os.environ.get("CUBLAS_WORKSPACE_CONFIG") != safety.CUBLAS_WORKSPACE:
        raise ValueError("deterministic startup environment")
    import torch
    import subprocess
    from transformers import AutoModelForCausalLM
    from transformers.utils import logging
    import importlib.util
    spec=importlib.util.spec_from_file_location("egt17_kernel_verified",Path(__file__).with_name("measure_kernel.py"))
    measure_kernel=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(measure_kernel)
    with launcher.preflight._deterministic_context(torch,active["profile"],safety.CUBLAS_WORKSPACE):
        launcher.preflight._verify_deterministic_context(torch,active["profile"])
        _measure(launcher,torch,AutoModelForCausalLM,logging,measure_kernel,subprocess,active,proof,request_sha)

def _measure(launcher,torch,AutoModelForCausalLM,logging,measure_kernel,subprocess,active,proof,request_sha):
    safety=launcher.safety
    logging.set_verbosity_error()
    if not torch.cuda.is_available() or torch.cuda.device_count()!=1 or not torch.cuda.is_bf16_supported(including_emulation=False):
        raise ValueError("device")
    drivers=subprocess.run(["nvidia-smi","--query-gpu=driver_version","--format=csv,noheader,nounits"],
                           check=True,capture_output=True,text=True,timeout=10).stdout.splitlines()
    if len(drivers)!=1: raise ValueError("driver")
    observed={"gpu_name":torch.cuda.get_device_name(0),
      "gpu_total_bytes":torch.cuda.get_device_properties(0).total_memory,
      "compute_capability":list(torch.cuda.get_device_capability(0)),"driver_version":drivers[0].strip(),
      "torch_version":torch.__version__,"cuda_version":torch.version.cuda,
      "python_version":platform.python_version(),"runtime_label":active["profile"]["runtime_label"],
      "allocation_family":active["profile"]["allocation_family"],
      "os_release_sha256":hashlib.sha256(Path("/etc/os-release").read_bytes()).hexdigest(),
      "lock_sha256":safety._sha(active["lock_path"])}
    if "determinism" in active["profile"]:
        observed["determinism"]=active["profile"]["determinism"]
    if "candidate" in active["profile"]:
        observed["candidate"]=safety.observe_candidate(torch,active["profile"]["candidate"])
    launcher.preflight._verify_deterministic_context(torch,observed)
    safety.validate_profile(observed)
    if observed!=active["profile"]: raise ValueError("observed profile")
    launcher._lease(active,1)
    start=time.monotonic()
    model=AutoModelForCausalLM.from_pretrained(active["model_root"],local_files_only=True,
          trust_remote_code=False,torch_dtype=torch.bfloat16,device_map={"":0},
          **({"attn_implementation":"sdpa"} if "determinism" in observed else {}))
    if "determinism" in observed and (model.config.model_type!="mistral" or
        model.config._attn_implementation!="sdpa" or type(model).__name__!="MistralForCausalLM"):
        raise ValueError("unexpected Mistral attention implementation")
    launcher.preflight._verify_deterministic_context(torch,observed)
    for param in model.parameters(): param.requires_grad_(False)
    torch.cuda.synchronize()
    loaded=time.monotonic()-start
    launcher._lease(active,1)
    measurement=measure_kernel.observe(model,torch)
    launcher.preflight._verify_deterministic_context(torch,observed)
    launcher._lease(active,1)
    result={"schema":1,"request_sha256":request_sha,"profile_sha256":proof["profile_sha256"],
            "eg07_parity_sha256":proof["eg07_parity_sha256"],"load_seconds":loaded,**measurement}
    launcher.preflight._exclusive(Path(active["runtime_root"])/"egt17-capacity-result.json",result)

if __name__=="__main__":
    _fd=os.open(os.devnull,os.O_RDWR)
    os.dup2(_fd,1);os.dup2(_fd,2);os.close(_fd)
    try: main()
    except BaseException: sys.exit(1)
