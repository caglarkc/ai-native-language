"""Fixed owned worker. No output text; launcher retains only bounded numeric receipt."""
import os
_devnull=os.open(os.devnull,os.O_RDWR)
os.dup2(_devnull,1)
os.dup2(_devnull,2)
os.close(_devnull)
import sys
import time
import hashlib
import platform
from pathlib import Path
import launcher
import runtime_safety as safety

def main():
    if len(sys.argv)!=3: raise ValueError("request")
    request_path,request_sha=sys.argv[1:]
    config,proof=launcher._admit(request_path,request_sha)
    active=config["active"]
    import torch
    import subprocess
    from transformers import AutoModelForCausalLM
    from transformers.utils import logging
    import measure_kernel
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
    safety.validate_profile(observed)
    if observed!=active["profile"]: raise ValueError("observed profile")
    launcher._lease(active)
    start=time.monotonic()
    model=AutoModelForCausalLM.from_pretrained(active["model_root"],local_files_only=True,
          trust_remote_code=False,torch_dtype=torch.bfloat16,device_map={"":0})
    for param in model.parameters(): param.requires_grad_(False)
    torch.cuda.synchronize()
    loaded=time.monotonic()-start
    launcher._lease(active)
    measurement=measure_kernel.observe(model,torch)
    launcher._lease(active)
    result={"schema":1,"request_sha256":request_sha,"profile_sha256":proof["profile_sha256"],
            "eg07_parity_sha256":proof["eg07_parity_sha256"],"load_seconds":loaded,**measurement}
    launcher.preflight._exclusive(Path(active["runtime_root"])/"egt17-capacity-result.json",result)

if __name__=="__main__":
    try: main()
    except BaseException: sys.exit(1)
