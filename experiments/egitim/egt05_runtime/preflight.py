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
import sys
import signal
import subprocess
import contextlib
import platform
from pathlib import Path

_FAILURE_STAGES = frozenset({"admission", "build", "training", "consumed_stream",
                             "probe", "publish", "final_receipt"})
_current_stage = "admission"


def _set_stage(stage):
    global _current_stage
    if stage not in _FAILURE_STAGES:
        raise ValueError("invalid diagnostic stage")
    _current_stage = stage


def _diagnostic_stage(stderr):
    # Never forward stderr. Only the final exact allowlisted sentinel is used.
    if not isinstance(stderr, bytes):
        return "unknown"
    tail = stderr[-256:].splitlines()
    if not tail:
        return "unknown"
    valid = {("EGT07_STAGE=" + name).encode(): name for name in _FAILURE_STAGES}
    return valid.get(tail[-1], "unknown")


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

def install_diagnostics(trainer, phase, seen, torch, resource_check):
    """Install opt-in hash-only observation; no inference or RNG mutation."""
    import random
    import numpy as np
    from transformers import TrainerCallback
    from types import MethodType
    observations = {}
    def capture(stage):
        if stage in observations:
            raise ValueError("duplicate diagnostic stage")
        resource_check()
        params = {n:p for n,p in trainer.model.named_parameters() if p.requires_grad}
        grads = {n:p.grad for n,p in params.items()}
        ns = np.random.get_state()
        state = {"adapter":_digest(params,torch), "gradient":_digest(grads,torch),
                 "optimizer":_digest(trainer.optimizer.state_dict(),torch),
                 "scheduler":_digest(trainer.lr_scheduler.state_dict(),torch),
                 "torch_rng":_digest(torch.get_rng_state(),torch),
                 "python_rng":_digest(random.getstate(),torch),
                 "numpy_rng":_digest((ns[0],ns[1].tolist(),ns[2],ns[3],ns[4]),torch),
                 "cuda_rng":_digest(torch.cuda.get_rng_state_all(),torch) if torch.cuda.is_initialized() else None,
                 "microbatches":len(seen), "global_step":trainer.state.global_step}
        resource_check()
        observations[stage] = state
    class Hooks(TrainerCallback):
        def on_train_begin(self,args,state,control,**kw):
            capture("run_start"); return control
        def on_step_begin(self,args,state,control,**kw):
            if phase == "resume" and "restore_pre_forward" not in observations:
                capture("restore_pre_forward")
            return control
        def on_step_end(self,args,state,control,**kw):
            if state.global_step == 2: capture("step2")
            return control
    original = trainer.training_step
    def training_step(self, model, inputs, *args, **kwargs):
        result = original(model, inputs, *args, **kwargs)
        if "first_backward" not in observations: capture("first_backward")
        return result
    trainer.training_step = MethodType(training_step, trainer)
    trainer.add_callback(Hooks())
    return observations

def diagnostic_publication(snapshot, checkpoint, identity, guard):
    snapshot.verify_resume(checkpoint, identity, 4)
    manifest = json.loads((checkpoint / "manifest.json").read_text(encoding="utf-8"))
    files = manifest["files"]
    return {"manifest_sha256":guard.sha_file(checkpoint / "manifest.json"),
            "adapter_file_sha256":files["adapter_model.safetensors"],
            "optimizer_file_sha256":files["optimizer.pt"],
            "scheduler_file_sha256":files["scheduler.pt"],
            "rng_file_sha256":files["rng_state.pth"]}

def diagnostic_envelope(result, stages, prior_sha256, checkpoint_sha256=None):
    data = json.dumps(result, sort_keys=True, separators=(",", ":")).encode()
    return {"schema":1, "run_id":result["run_id"], "phase":result["phase"],
            "manifest_sha256":result["manifest_sha256"], "lease_sha256":result["lease_sha256"],
            "bundle_sha256":result["bundle_sha256"], "profile_sha256":result["profile_sha256"],
            "prior_receipt_sha256":prior_sha256, "result_sha256":hashlib.sha256(data).hexdigest(),
            "checkpoint_manifest_sha256":checkpoint_sha256, "stages":stages}

def verify_diagnostics(result, envelope, prior_sha256, checkpoint_sha256=None, require_cuda=False):
    if not isinstance(envelope, dict) or "stages" not in envelope:
        raise ValueError("diagnostic envelope")
    stages = envelope["stages"]
    if not isinstance(stages, dict) or envelope != diagnostic_envelope(result, stages, prior_sha256, checkpoint_sha256):
        raise ValueError("diagnostic binding")
    phase = result["phase"]
    expected = {"run_start", "first_backward", "step2"}
    if phase == "split_first": expected.add("published")
    if phase == "resume": expected = {"run_start", "restore_pre_forward", "first_backward"}
    if phase not in ("continuous", "split_first", "resume") or set(stages) != expected:
        raise ValueError("diagnostic stages")
    if stages["first_backward"].get("microbatches") != 1 or stages["first_backward"].get("global_step") != (2 if phase == "resume" else 0):
        raise ValueError("first backward stage")
    if phase == "resume" and (stages["restore_pre_forward"].get("global_step") != 2 or stages["restore_pre_forward"].get("microbatches") != 0):
        raise ValueError("restore stage")
    if phase != "resume" and (stages["step2"].get("global_step") != 2 or stages["step2"].get("microbatches") != 8):
        raise ValueError("step2 stage")
    if phase == "split_first" and (stages["published"].get("manifest_sha256") != result.get("checkpoint_manifest_sha256") or checkpoint_sha256 != result.get("checkpoint_manifest_sha256")):
        raise ValueError("publication binding")
    if phase == "resume" and (not isinstance(prior_sha256, str) or not isinstance(checkpoint_sha256, str)):
        raise ValueError("resume binding")
    for value in (prior_sha256, checkpoint_sha256):
        if value is not None and (not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value)):
            raise ValueError("invalid binding hash")
    keys = {"adapter", "gradient", "optimizer", "scheduler", "torch_rng", "python_rng", "numpy_rng", "cuda_rng", "microbatches", "global_step"}
    for name, values in stages.items():
        if name == "published":
            expected = {"manifest_sha256", "adapter_file_sha256", "optimizer_file_sha256", "scheduler_file_sha256", "rng_file_sha256"}
            if not isinstance(values, dict) or set(values) != expected:
                raise ValueError("published hashes")
            hashes = list(values.values())
        else:
            if not isinstance(values, dict) or set(values) != keys:
                raise ValueError("stage hashes")
            if type(values["microbatches"]) is not int or type(values["global_step"]) is not int:
                raise ValueError("invalid stage counter")
            if name == "run_start" and (values["microbatches"] != 0 or values["global_step"] != (2 if phase == "resume" else 0)):
                raise ValueError("run start stage")
            hashes = [values[k] for k in keys - {"microbatches", "global_step", "cuda_rng"}]
            if require_cuda and values["cuda_rng"] is None:
                raise ValueError("missing CUDA hash")
            if values["cuda_rng"] is not None:
                hashes.append(values["cuda_rng"])
        if any(not isinstance(h, str) or len(h) != 64 or any(c not in "0123456789abcdef" for c in h) for h in hashes):
            raise ValueError("invalid stage hash")
    return True

def _deterministic_context(torch, profile, workspace=None):
    """Called before CUDA initialization. Legacy leaves all torch settings untouched."""
    if "determinism" not in profile:
        return contextlib.nullcontext()
    if workspace is None:
        workspace = _module("runtime_safety.py", "egt05_deterministic_safety").CUBLAS_WORKSPACE
    if (os.environ.get("CUBLAS_WORKSPACE_CONFIG") != workspace or torch.cuda.is_initialized() or
        torch.__version__ != "2.8.0+cu128"):
        raise ValueError("deterministic CUDA startup environment")
    torch.use_deterministic_algorithms(True, warn_only=False)
    if not torch.are_deterministic_algorithms_enabled() or torch.is_deterministic_algorithms_warn_only_enabled():
        raise ValueError("deterministic algorithm setting")
    return torch.nn.attention.sdpa_kernel([torch.nn.attention.SDPBackend.MATH])

def _verify_deterministic_context(torch, profile):
    if "determinism" not in profile:
        return
    cuda = torch.backends.cuda
    if (not torch.are_deterministic_algorithms_enabled() or
        torch.is_deterministic_algorithms_warn_only_enabled() or
        not cuda.math_sdp_enabled() or cuda.flash_sdp_enabled() or
        cuda.mem_efficient_sdp_enabled() or cuda.cudnn_sdp_enabled()):
        raise ValueError("deterministic execution settings")

def _run_phase(phase, root, manifest_path, manifest_sha256, model_dir, lock_path,
              identity, lease_path, lease_sha256, bundle_path, bundle_sha256,
              authorization_path, authorization_sha256, phase_seconds, predicted_bytes,
              checkpoint=None, prior_result=None, prior_sha256=None, diagnostic=False):
    _set_stage("admission")
    if type(diagnostic) is not bool:
        raise ValueError("diagnostic flag")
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
    safety = _module("runtime_safety.py", "egt05_phase_safety")
    repo_root = Path(__file__).resolve().parents[3]
    if Path(manifest["inputs"]["code"]["path"]).resolve() != Path(bundle_path).resolve() or manifest["inputs"]["code"]["sha256"] != bundle_sha256:
        raise ValueError("bundle not bound to manifest")
    safety.verify_bundle(repo_root, bundle_path, bundle_sha256)
    authorization = safety.check_authorization(authorization_path, authorization_sha256, identity["run"], phase)
    if "candidate" in authorization["profile"]:
        safety.verify_preweight_plan(authorization["preweight_plan"], authorization["profile"], lease_sha256,
                                     model_dir, bundle_sha256, identity["run"], manifest_sha256)
    safety.check_checkpoint_profile(identity, authorization["profile"])
    if "determinism" in authorization["profile"] and os.environ.get("CUBLAS_WORKSPACE_CONFIG") != safety.CUBLAS_WORKSPACE:
        raise ValueError("deterministic startup environment")
    started_ns = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    def resource_check():
        if time.clock_gettime_ns(time.CLOCK_BOOTTIME) - started_ns >= phase_seconds * 10**9:
            raise TimeoutError("phase deadline")
        return safety.check_lease(lease_path, lease_sha256, identity["run"], manifest_sha256,
                                  root, model_dir, 1, predicted_bytes)
    resource_check()
    lease = safety._read_json(lease_path, lease_sha256)
    if Path(sys.prefix).resolve() != Path(lease["roots"]["environment"]):
        raise ValueError("runtime environment root mismatch")
    if repo_root != root and root not in repo_root.parents:
        raise ValueError("source tree outside measured runtime root")
    # Check installed distribution versions and lock before importing torch.
    guard.existing_module("egt03_profile_before_torch", "runtime_profile.py").installed(lock_path)
    import torch
    with _deterministic_context(torch, authorization["profile"], safety.CUBLAS_WORKSPACE):
        _verify_deterministic_context(torch, authorization["profile"])
        return _execute_phase(torch, authorization, safety, guard, snapshot, identity, phase, root,
                              manifest_path, manifest_sha256, model_dir, lock_path, lease_sha256,
                              bundle_sha256, authorization_sha256, checkpoint, prior_result, prior_sha256,
                              diagnostic, resource_check)

def _execute_phase(torch, authorization, safety, guard, snapshot, identity, phase, root,
                   manifest_path, manifest_sha256, model_dir, lock_path, lease_sha256,
                   bundle_sha256, authorization_sha256, checkpoint, prior_result, prior_sha256,
                   diagnostic, resource_check):
    prior_resource_check = resource_check
    def resource_check():
        _verify_deterministic_context(torch, authorization["profile"])
        return prior_resource_check()
    if not torch.cuda.is_available():
        raise ValueError("GPU unavailable")
    if torch.cuda.device_count() != 1:
        raise ValueError("exactly one visible GPU required")
    smi = subprocess.run(["nvidia-smi", "--query-gpu=driver_version",
                          "--format=csv,noheader,nounits"], check=True,
                         capture_output=True, text=True, timeout=10)
    drivers = [line.strip() for line in smi.stdout.splitlines() if line.strip()]
    if len(drivers) != 1:
        raise ValueError("exactly one observed GPU driver required")
    observed = {"gpu_name":torch.cuda.get_device_name(0),
                "gpu_total_bytes":torch.cuda.get_device_properties(0).total_memory,
                "compute_capability":list(torch.cuda.get_device_capability(0)),
                "driver_version":drivers[0], "torch_version":torch.__version__,
                "cuda_version":torch.version.cuda, "python_version":platform.python_version(),
                "runtime_label":authorization["profile"]["runtime_label"],
                "allocation_family":authorization["profile"]["allocation_family"],
                "os_release_sha256":hashlib.sha256(Path("/etc/os-release").read_bytes()).hexdigest(),
                "lock_sha256":guard.sha_file(Path(lock_path))}
    if "determinism" in authorization["profile"]:
        observed["determinism"] = authorization["profile"]["determinism"]
    if "candidate" in authorization["profile"]:
        observed["candidate"] = safety.observe_candidate(torch, authorization["profile"]["candidate"])
    _verify_deterministic_context(torch, observed)
    safety.validate_profile(observed)
    if observed != authorization["profile"]:
        raise ValueError("worker profile differs from approved observation")
    previous = None
    if phase == "resume":
        if checkpoint is None or prior_result is None or prior_sha256 is None:
            raise ValueError("resume proof missing")
        if guard.sha_file(prior_result) != prior_sha256:
            raise ValueError("prior transcript mismatch")
        previous = json.loads(Path(prior_result).read_text(encoding="utf-8"))
        if previous.get("phase") != "split_first" or previous.get("manifest_sha256") != manifest_sha256:
            raise ValueError("wrong prior transcript")
        if previous.get("profile") != observed or previous.get("profile_sha256") != safety.profile_digest(observed):
            raise ValueError("split/resume profile differs; fresh preflight required")
        info = snapshot.verify_resume(checkpoint, identity, 4)
        if info["global_step"] != 2 or previous.get("checkpoint_manifest_sha256") != guard.sha_file(Path(checkpoint) / "manifest.json"):
            raise ValueError("resume checkpoint mismatch")
        if previous.get("pid") == os.getpid():
            raise ValueError("resume requires a fresh process")
    elif any(x is not None for x in (checkpoint, prior_result, prior_sha256)):
        raise ValueError("unexpected resume input")

    # Single-use phase claim; never automatically delete or retry after failure.
    _exclusive(root / (phase + ".claim.json"), {"schema":1, "manifest_sha256":manifest_sha256, "phase":phase})
    _set_stage("build")
    builder = _module("synthetic_builder.py", "egt05_phase_builder")
    prior_probe = previous["probe"] if previous else None
    trainer, probe, order, seen = builder.build(manifest_path, manifest_sha256, model_dir,
        lock_path, root / (phase + "-trainer"), 4, previous_probe=prior_probe,
        stop_after=2 if phase == "split_first" else None, resource_check=resource_check,
        **({"deterministic":True} if "determinism" in observed else {}))
    _verify_deterministic_context(torch, observed)
    diagnostics = install_diagnostics(trainer, phase, seen, torch, resource_check) if diagnostic else None
    torch.cuda.reset_peak_memory_stats()
    torch.cuda.synchronize()
    start = time.monotonic()
    _set_stage("training")
    trainer.train(resume_from_checkpoint=str(checkpoint) if phase == "resume" else None)
    _verify_deterministic_context(torch, observed)
    torch.cuda.synchronize()
    seconds = time.monotonic() - start
    if seconds <= 0:
        raise ValueError("invalid timing")
    expected_step = 2 if phase == "split_first" else 4
    if trainer.state.global_step != expected_step or trainer.state.max_steps != 4:
        raise ValueError("unexpected global or scheduled step count")
    _set_stage("consumed_stream")
    expected_seen = order[:8] if phase == "split_first" else order[8:] if phase == "resume" else order
    if seen != expected_seen:
        raise ValueError("sampler stream mismatch")
    _set_stage("probe")
    evidence = probe.evidence()
    if len(evidence["updates"]) != expected_step:
        raise ValueError("probe update count mismatch")
    result = {"schema":1, "phase":phase, "run_id":identity["run"],
              "manifest_sha256":manifest_sha256, "pid":os.getpid(), "process_nonce":uuid.uuid4().hex,
              "global_step":expected_step, "sample_ids":seen, "probe":evidence,
              "elapsed_seconds":seconds, "nonpadding_tokens":len(seen)*2048,
              "tokens_per_second":len(seen)*2048/seconds,
              "peak_cuda_bytes":torch.cuda.max_memory_allocated(),
              "profile":observed, "profile_sha256":safety.profile_digest(observed),
              "lease_sha256":lease_sha256, "bundle_sha256":bundle_sha256,
              "authorization_sha256":authorization_sha256, "resources":resource_check()}
    if phase == "split_first":
        _set_stage("publish")
        target = root / "checkpoint-2"
        snapshot.publish(root / (phase + "-trainer") / "checkpoint-2", target, identity, 4, 2)
        result["checkpoint_manifest_sha256"] = guard.sha_file(target / "manifest.json")
        if diagnostic:
            resource_check()
            diagnostics["published"] = diagnostic_publication(snapshot, target, identity, guard)
            resource_check()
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
    _verify_deterministic_context(torch, observed)
    _set_stage("final_receipt")
    if diagnostic:
        checkpoint_hash = previous.get("checkpoint_manifest_sha256") if previous else result.get("checkpoint_manifest_sha256")
        sidecar = diagnostic_envelope(result, diagnostics, prior_sha256, checkpoint_hash)
        verify_diagnostics(result, sidecar, prior_sha256, checkpoint_hash, require_cuda=True)
        resource_check()
        _exclusive(root / (phase + ".diagnostics.json"), sidecar)
        resource_check()
    _exclusive(root / (phase + ".result.json"), result)
    return result

def _watch(command, payload, timeout_seconds, environment):
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True, env=environment)
    try:
        stdout, stderr = proc.communicate(input=payload, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        try: proc.communicate(timeout=5)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("watchdog termination uncertain; operator must end own runtime") from exc
        raise TimeoutError("phase watchdog killed its child process group")
    if proc.returncode:
        raise RuntimeError("phase worker failed at stage: " + _diagnostic_stage(stderr))
    return stdout

def run_phase(phase, root, manifest_path, manifest_sha256, model_dir, lock_path, identity,
              lease_path, lease_sha256, bundle_path, bundle_sha256,
              authorization_path, authorization_sha256, phase_seconds, predicted_bytes,
              checkpoint=None, prior_result=None, prior_sha256=None, diagnostic=False):
    """Manager call. An externally approved lease and bundle are mandatory."""
    if type(diagnostic) is not bool:
        raise ValueError("diagnostic flag")
    if type(phase_seconds) is not int or phase_seconds < 6:
        raise ValueError("watchdog phase needs at least 6 seconds")
    guard = _module("guard.py", "egt05_parent_guard")
    safety = _module("runtime_safety.py", "egt05_parent_safety")
    manifest = guard.inspect(manifest_path, manifest_sha256, "synthetic_preflight")
    if phase not in ("continuous", "split_first", "resume") or identity.get("run") != manifest["run_id"]:
        raise ValueError("phase identity")
    if Path(manifest["inputs"]["code"]["path"]).resolve() != Path(bundle_path).resolve() or manifest["inputs"]["code"]["sha256"] != bundle_sha256:
        raise ValueError("bundle not bound to manifest")
    repo_root = Path(__file__).resolve().parents[3]
    safety.verify_bundle(repo_root, bundle_path, bundle_sha256)
    authorization = safety.check_authorization(authorization_path, authorization_sha256, identity["run"], phase)
    if "candidate" in authorization["profile"]:
        safety.verify_preweight_plan(authorization["preweight_plan"], authorization["profile"], lease_sha256,
                                     model_dir, bundle_sha256, identity["run"], manifest_sha256)
    safety.check_checkpoint_profile(identity, authorization["profile"])
    safety.check_lease(lease_path, lease_sha256, identity["run"], manifest_sha256,
                       root, model_dir, phase_seconds, predicted_bytes)
    lease = safety._read_json(lease_path, lease_sha256)
    if Path(sys.prefix).resolve() != Path(lease["roots"]["environment"]):
        raise ValueError("runtime environment root mismatch")
    root = Path(root)
    _exclusive(root / (phase + ".watchdog-claim.json"),
               {"schema":1,"phase":phase,"manifest_sha256":manifest_sha256,"lease_sha256":lease_sha256})
    config = {"phase":phase, "root":str(root), "manifest_path":str(manifest_path),
              "manifest_sha256":manifest_sha256, "model_dir":str(model_dir), "lock_path":str(lock_path),
              "identity":identity, "lease_path":str(lease_path), "lease_sha256":lease_sha256,
              "bundle_path":str(bundle_path), "bundle_sha256":bundle_sha256,
              "authorization_path":str(authorization_path), "authorization_sha256":authorization_sha256,
              "phase_seconds":phase_seconds, "predicted_bytes":predicted_bytes,
              "checkpoint":str(checkpoint) if checkpoint is not None else None,
              "prior_result":str(prior_result) if prior_result is not None else None, "prior_sha256":prior_sha256}
    if diagnostic:
        config["diagnostic"] = True
    allowed = ("PATH","HOME","VIRTUAL_ENV","LD_LIBRARY_PATH","CUDA_VISIBLE_DEVICES","LANG")
    env = {key:os.environ[key] for key in allowed if key in os.environ}
    env.update({"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1",
                "HF_HOME":lease["roots"]["cache"], "PIP_CACHE_DIR":lease["roots"]["cache"],
                "XDG_CACHE_HOME":lease["roots"]["cache"], "TORCH_HOME":lease["roots"]["cache"]})
    if "determinism" in authorization["profile"]:
        env["CUBLAS_WORKSPACE_CONFIG"] = safety.CUBLAS_WORKSPACE
    worker = Path(__file__).resolve().with_name("worker.py")
    _watch([sys.executable, str(worker)], json.dumps(config).encode(), phase_seconds - 5, env)
    result = json.loads((root / (phase + ".result.json")).read_text(encoding="utf-8"))
    if diagnostic:
        sidecar = json.loads((root / (phase + ".diagnostics.json")).read_text(encoding="utf-8"))
        checkpoint_hash = result.get("checkpoint_manifest_sha256")
        if phase == "resume":
            if guard.sha_file(prior_result) != prior_sha256:
                raise ValueError("prior receipt hash")
            prior = json.loads(Path(prior_result).read_text(encoding="utf-8"))
            checkpoint_hash = prior["checkpoint_manifest_sha256"]
            if guard.sha_file(Path(checkpoint) / "manifest.json") != checkpoint_hash:
                raise ValueError("prior checkpoint hash")
        verify_diagnostics(result, sidecar, prior_sha256, checkpoint_hash, require_cuda=True)
    return result

def compare(continuous, first, resumed):
    if [continuous.get("phase"), first.get("phase"), resumed.get("phase")] != ["continuous", "split_first", "resume"]:
        raise ValueError("phase mismatch")
    for key in ("manifest_sha256", "lease_sha256", "bundle_sha256", "profile_sha256"):
        if len({r.get(key) for r in (continuous, first, resumed)}) != 1 or not continuous.get(key):
            raise ValueError("run provenance mismatch: " + key)
    safety = _module("runtime_safety.py", "egt05_compare_safety")
    for result in (continuous, first, resumed):
        if result.get("profile_sha256") != safety.profile_digest(result.get("profile")):
            raise ValueError("profile digest mismatch")
    if [r.get("global_step") for r in (continuous, first, resumed)] != [4, 2, 4]:
        raise ValueError("step count mismatch")
    if len({r.get("run_id") for r in (continuous, first, resumed)}) != 1:
        raise ValueError("run mismatch")
    probe = _module("gradient_probe.py", "egt05_compare_probe")
    for result, count in ((continuous, 4), (first, 2), (resumed, 4)):
        probe.validate_transcript(result.get("probe"), count)
        if result["probe"]["warmup_steps"] != 4 or result["probe"]["total_steps"] != 4:
            raise ValueError("preflight schedule mismatch")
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
