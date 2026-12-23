"""Explicit synthetic operator; import does not start a phase."""
import argparse
import hashlib
import json
import os
import time
import tempfile
import sys
from pathlib import Path
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_safety as safety

FINAL_KEYS=("adapter_sha256","optimizer_sha256","scheduler_sha256","cpu_rng_sha256","cuda_rng_sha256","logits_sha256")
SEMANTIC_KEYS=("adapter","gradient","optimizer","scheduler","torch_rng","python_rng","numpy_rng","cuda_rng")

def make_bundle(repo, output):
    root=safety._root(repo)
    files={name:safety._sha(root/name) for name in safety.SOURCE_FILES}
    data=json.dumps({"schema":1,"files":files},sort_keys=True,separators=(",",":")).encode()
    path=Path(output)
    if not path.is_absolute() or path.parent.resolve()!=path.parent or path.is_symlink():
        raise ValueError("unsafe bundle destination")
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
    digest=hashlib.sha256(data).hexdigest()
    safety.verify_bundle(root,path,digest)
    return digest

def nested_prediction(outer_used, inner_used, reserve):
    if any(type(x) is not int or x<0 for x in (outer_used,inner_used,reserve)) or outer_used<inner_used:
        raise ValueError("unproven nested accounting")
    result=reserve+outer_used-inner_used
    if result<safety.MIN_RESERVE or outer_used+reserve>safety.DISK_CAP:
        raise ValueError("disk reserve")
    return result

def _hashes(value):
    return all(isinstance(x,str) and len(x)==64 and all(c in "0123456789abcdef" for c in x) for x in value)

def _phase(result, sidecar, name, profile, provenance):
    if not isinstance(result,dict) or result.get("phase")!=name or result.get("profile")!=profile:
        raise ValueError("phase profile")
    if any(result.get(k)!=v for k,v in provenance.items()):
        raise ValueError("phase provenance")
    if not isinstance(sidecar,dict) or not isinstance(sidecar.get("stages"),dict):
        raise ValueError("missing diagnostic")
    # A real backend must first authenticate the result, sidecar and file hashes.
    return sidecar["stages"]

def matrix(backend, profile, provenance, expected_order, clock, deadline_ns, close_reserve_ns, ledger):
    """Strict sequential fake-backend tested core; not a live admission gate."""
    if len(expected_order)!=15 or len(set(expected_order))!=15:
        raise ValueError("synthetic order")
    if type(deadline_ns) is not int or type(close_reserve_ns) is not int or close_reserve_ns<=0:
        raise ValueError("deadline")
    phase="admission"
    try:
        def run(name, slot):
            if clock()+close_reserve_ns>=deadline_ns:
                raise TimeoutError("allocation deadline")
            result,sidecar=backend.run(name,slot)
            if clock()+close_reserve_ns>=deadline_ns:
                raise TimeoutError("allocation deadline")
            stages=_phase(result,sidecar,name,profile,provenance)
            return result,stages
        phase="baseline_a"; a,sa=run("continuous","a")
        phase="baseline_b"; b,sb=run("continuous","b")
        if a.get("pid")==b.get("pid") or not a.get("process_nonce") or a.get("process_nonce")==b.get("process_nonce"):
            raise ValueError("baseline process identity")
        if a.get("global_step")!=4 or b.get("global_step")!=4 or a.get("sample_ids")!=expected_order or b.get("sample_ids")!=expected_order:
            raise ValueError("baseline stream")
        if any(not _hashes([a.get(k),b.get(k)]) or a[k]!=b[k] for k in FINAL_KEYS):
            raise ValueError("baseline final hash")
        for key in ("run_start","first_backward","step2"):
            if key not in sa or sa[key]!=sb.get(key):
                raise ValueError("baseline diagnostic mismatch")
        phase="split"; first,sfirst=run("split_first","a")
        if first.get("global_step")!=2 or first.get("sample_ids")!=expected_order[:8]:
            raise ValueError("split stream")
        for key in ("run_start","first_backward","step2"):
            if sfirst.get(key)!=sa.get(key):
                raise ValueError("split diagnostic mismatch")
        if not isinstance(sfirst.get("published"),dict) or not _hashes([sfirst["published"].get("manifest_sha256")]):
            raise ValueError("checkpoint manifest")
        phase="resume"; resumed,sresume=run("resume","a")
        if resumed.get("pid")==first.get("pid") or not resumed.get("process_nonce") or resumed.get("process_nonce")==first.get("process_nonce"):
            raise ValueError("resume process identity")
        if resumed.get("global_step")!=4 or resumed.get("sample_ids")!=expected_order[8:]:
            raise ValueError("resume stream")
        restore=sresume.get("restore_pre_forward")
        if not isinstance(restore,dict) or any(restore.get(k)!=sfirst["step2"].get(k) for k in SEMANTIC_KEYS):
            raise ValueError("restored semantic mismatch")
        backend.compare(a,first,resumed)
        return {"status":"complete"}
    except Exception:
        # No raw exception, source data, tensors, or paths in the ledger.
        ledger.record(phase,"failed")
        raise ValueError("diagnostic stopped") from None


# The live adapter is deliberately not wired into the CLI until independent
# admission, protected staging and end-to-end negative tests are in place.
def _validate_plan_shape(plan):
    """Validate the candidate plan schema without executing a phase."""
    keys={"schema","operator_sha256","bundle_path","bundle_sha256","primary","secondary",
          "model_dir","lock_path","profile","allocation","phase_seconds","predicted_bytes","new_spend"}
    if not isinstance(plan,dict) or set(plan) not in (keys, keys | {"preweight"}) or type(plan["schema"]) is not int or plan["schema"]!=1 or plan["new_spend"] is not False:
        raise ValueError("plan schema")
    if not _hashes([plan["operator_sha256"],plan["bundle_sha256"]]):
        raise ValueError("plan hashes")
    if type(plan["phase_seconds"]) is not int or plan["phase_seconds"]<6:
        raise ValueError("phase time")
    if type(plan["predicted_bytes"]) is not int or plan["predicted_bytes"]<safety.MIN_RESERVE:
        raise ValueError("disk reserve")
    allocation=plan["allocation"]
    required={"wall_start_ns","boot_start_ns","deadline_wall_ns","close_reserve_ns","historic_ns","boot_id_sha256"}
    if not isinstance(allocation,dict) or set(allocation)!=required:
        raise ValueError("allocation schema")
    for key in required-{"boot_id_sha256"}:
        if type(allocation[key]) is not int or allocation[key]<0:
            raise ValueError("allocation time")
    if not _hashes([allocation["boot_id_sha256"]]) or allocation["historic_ns"]<3058*10**9 or allocation["close_reserve_ns"]<=0:
        raise ValueError("allocation evidence")
    if allocation["deadline_wall_ns"]>allocation["wall_start_ns"]+1800*10**9:
        raise ValueError("allocation limit")
    safety.validate_profile(plan["profile"])
    if ("candidate" in plan["profile"]) != ("preweight" in plan):
        raise ValueError("candidate proof schema")
    if "candidate" not in plan["profile"] and (plan["profile"]["gpu_name"] not in ("A100-SXM4-40GB", "NVIDIA A100-SXM4-40GB") or plan["profile"]["allocation_family"]!="A100"):
        raise ValueError("profile")
    slotkeys={"root","manifest_path","manifest_sha256","lease_path","lease_sha256","identity"}
    for name in ("primary","secondary"):
        slot=plan[name]
        if not isinstance(slot,dict) or set(slot)!=slotkeys or not _hashes([slot["manifest_sha256"],slot["lease_sha256"]]):
            raise ValueError("slot schema")
        safety.check_checkpoint_profile(slot["identity"], plan["profile"])
    return True

def _allocation_remaining(plan, wall_ns, boot_ns, boot_id, reserve_only=False):
    """Return remaining nanoseconds; reject rollback, reset and close overruns."""
    _validate_plan_shape(plan)
    allocation=plan["allocation"]
    if type(wall_ns) is not int or type(boot_ns) is not int or boot_id!=allocation["boot_id_sha256"]:
        raise ValueError("clock evidence")
    wall_elapsed=wall_ns-allocation["wall_start_ns"]
    boot_elapsed=boot_ns-allocation["boot_start_ns"]
    if min(wall_elapsed,boot_elapsed)<0:
        raise ValueError("clock rollback")
    elapsed=max(wall_elapsed,boot_elapsed)
    window=min(1800*10**9, allocation["deadline_wall_ns"]-allocation["wall_start_ns"],
               safety.MAX_WALL_NS-allocation["historic_ns"])
    remaining=window-elapsed
    required=allocation["close_reserve_ns"]+(0 if reserve_only else plan["phase_seconds"]*10**9)
    if remaining<required:
        raise ValueError("allocation deadline")
    return remaining


def _exclusive(path, value):
    import preflight
    preflight._exclusive(Path(path), value)


class _LiveBackend:
    """One owned, synchronous, fail-closed synthetic matrix execution."""
    def __init__(self, plan):
        import guard
        import preflight
        import synthetic_snapshot
        self.plan, self.preflight, self.snapshot = plan, preflight, synthetic_snapshot
        self.last_clock = None
        a, b = (safety._root(plan[k]["root"]) for k in ("primary", "secondary"))
        if b.parent != a or a == b:
            raise ValueError("nested roots required")
        if Path(__file__).resolve().parents[3] != b / "repo":
            raise ValueError("single approved source root required")
        if safety._sha(Path(__file__)) != plan["operator_sha256"]:
            raise ValueError("operator fingerprint")
        safety.verify_bundle(b / "repo", plan["bundle_path"], plan["bundle_sha256"])
        self.roots = (a,b)
        manifests, leases = [], []
        for name in ("primary", "secondary"):
            slot = plan[name]
            manifest = guard.inspect(slot["manifest_path"], slot["manifest_sha256"], "synthetic_preflight")
            if manifest["run_id"] != slot["identity"]["run"]:
                raise ValueError("run identity")
            for key in ("dataset", "code", "tokenizer", "environment"):
                if manifest["inputs"][key]["sha256"] != slot["identity"][key]:
                    raise ValueError("input identity")
            if manifest["inputs"]["code"]["sha256"] != plan["bundle_sha256"] or manifest["inputs"]["code"]["path"] != plan["bundle_path"]:
                raise ValueError("bundle identity")
            lease = safety._read_json(slot["lease_path"], slot["lease_sha256"])
            if lease["roots"]["runtime"] != slot["root"]:
                raise ValueError("lease root")
            manifests.append(manifest); leases.append(lease)
        if manifests[0]["evidence"] != manifests[1]["evidence"]:
            raise ValueError("evidence mismatch")
        if any(leases[0]["roots"][k] != leases[1]["roots"][k] for k in ("model","environment","cache")):
            raise ValueError("shared roots mismatch")
        if leases[0]["roots"]["model"] != plan["model_dir"]:
            raise ValueError("model root mismatch")
        if any(leases[i][k] != plan["allocation"][k] for i in (0,1)
               for k in ("wall_start_ns","boot_start_ns","historic_ns","deadline_wall_ns","boot_id_sha256")):
            raise ValueError("lease allocation mismatch")
        if plan["primary"]["identity"]["run"] == plan["secondary"]["identity"]["run"]:
            raise ValueError("duplicate run identity")
        if any(plan["primary"]["identity"][k] != plan["secondary"]["identity"][k]
               for k in ("dataset","model","tokenizer","environment","code")):
            raise ValueError("cross-slot inputs")
        self.leases=leases
        self._resources(0)
        self._resources(1)

    def _time(self, reserve_only=False):
        wall=time.time_ns()
        boot=time.clock_gettime_ns(time.CLOCK_BOOTTIME)
        if self.last_clock is not None and (wall<self.last_clock[0] or boot<self.last_clock[1]):
            raise ValueError("clock regression")
        remaining=_allocation_remaining(self.plan,wall,boot,safety.current_boot_digest(),reserve_only)
        self.last_clock=(wall,boot)
        return remaining

    def _resources(self, slot_index, reserve_only=False):
        plan=self.plan
        self._time(reserve_only)
        lease=self.leases[slot_index]
        common=[safety._root(lease["roots"][k]) for k in ("model","environment","cache")]
        outer=safety._size_roots([self.roots[0]]+common)
        inner=safety._size_roots([self.roots[slot_index]]+common)
        predicted=nested_prediction(outer,inner,plan["predicted_bytes"])
        name=("primary","secondary")[slot_index]; slot=plan[name]
        safety.check_lease(slot["lease_path"],slot["lease_sha256"],slot["identity"]["run"],
                           slot["manifest_sha256"],slot["root"],plan["model_dir"],
                           1 if reserve_only else plan["phase_seconds"],predicted)
        return predicted

    def run(self, phase, slot_name):
        p=self.plan; i=0 if slot_name=="a" else 1
        if (phase,slot_name) not in (("continuous","a"),("continuous","b"),("split_first","a"),("resume","a")):
            raise ValueError("phase slot")
        slot=p[("primary","secondary")[i]]
        root=Path(slot["root"])
        predicted=self._resources(i)
        auth_path=root/("operator-"+phase+"-authorization.json")
        now=time.time_ns()
        expires=min(now+240*10**9,p["allocation"]["deadline_wall_ns"])
        if expires<=now:
            raise ValueError("authorization expiry")
        auth={"schema":1,"run_id":slot["identity"]["run"],"phase":phase,
              "issued_ns":now,"expires_ns":expires,"profile":p["profile"]}
        if "candidate" in p["profile"]:
            auth["preweight_plan"] = self.preweight_plan
        _exclusive(auth_path,auth)
        auth_sha=safety._sha(auth_path)
        safety.check_authorization(auth_path,auth_sha,slot["identity"]["run"],phase)
        checkpoint=prior=prior_sha=None
        if phase=="resume":
            prior=root/"split_first.result.json"
            prior_sha=safety._sha(prior)
            checkpoint=root/"checkpoint-2"
            if prior_sha != self.split_result_sha or safety._sha(checkpoint/"manifest.json") != self.split_checkpoint_sha:
                raise ValueError("prior checkpoint changed")
            self.snapshot.verify_resume(checkpoint,slot["identity"],4)
        predicted=self._resources(i)
        result=self.preflight.run_phase(phase=phase,root=root,manifest_path=slot["manifest_path"],
            manifest_sha256=slot["manifest_sha256"],model_dir=p["model_dir"],lock_path=p["lock_path"],
            identity=slot["identity"],lease_path=slot["lease_path"],lease_sha256=slot["lease_sha256"],
            bundle_path=p["bundle_path"],bundle_sha256=p["bundle_sha256"],
            authorization_path=str(auth_path),authorization_sha256=auth_sha,
            phase_seconds=p["phase_seconds"],predicted_bytes=predicted,
            checkpoint=checkpoint,prior_result=prior,prior_sha256=prior_sha,diagnostic=True)
        self._resources(i, reserve_only=True)
        result_path=root/(phase+".result.json"); sidecar_path=root/(phase+".diagnostics.json")
        saved=safety._read_json(result_path,safety._sha(result_path))
        sidecar=safety._read_json(sidecar_path,safety._sha(sidecar_path))
        if saved.get("authorization_sha256") != auth_sha or saved.get("profile_sha256") != safety.profile_digest(p["profile"]):
            raise ValueError("authorization or profile binding")
        if result != saved or saved.get("run_id") != slot["identity"]["run"]:
            raise ValueError("result binding")
        for key,value in (("manifest_sha256",slot["manifest_sha256"]),("lease_sha256",slot["lease_sha256"]),
                          ("bundle_sha256",p["bundle_sha256"])):
            if saved.get(key)!=value:
                raise ValueError("result provenance")
        checkpoint_hash=saved.get("checkpoint_manifest_sha256") if phase=="split_first" else None
        if phase=="resume":
            checkpoint_hash=safety._sha(checkpoint/"manifest.json")
        self.preflight.verify_diagnostics(saved,sidecar,prior_sha,checkpoint_hash,require_cuda=True)
        expected=self.snapshot.stream_order(4)
        expected_seen=expected if phase=="continuous" else expected[:8] if phase=="split_first" else expected[8:]
        if saved.get("sample_ids")!=expected_seen or saved.get("global_step")!=(2 if phase=="split_first" else 4):
            raise ValueError("phase stream")
        if phase=="continuous" and any(not _hashes([saved.get(k)]) for k in FINAL_KEYS):
            raise ValueError("baseline hashes")
        if phase=="split_first":
            self.snapshot.verify_resume(root/"checkpoint-2",slot["identity"],4)
            if safety._sha(root/"checkpoint-2"/"manifest.json")!=checkpoint_hash:
                raise ValueError("checkpoint hash")
            self.split_result_sha=safety._sha(result_path)
            self.split_checkpoint_sha=checkpoint_hash
        return saved,sidecar

    def compare(self, a, first, resumed):
        return self.preflight.compare(a,first,resumed)


class _Ledger:
    def __init__(self, root):
        self.root=Path(root)
    def record(self, phase, status):
        if phase not in ("admission","baseline_a","baseline_b","split","resume","finalize") or status!="failed":
            raise ValueError("ledger event")
        _exclusive(self.root/"diagnostic-operator-failed.json",{"schema":1,"phase":phase,"status":status})


def run_plan(plan_path, approved_plan_sha):
    plan=safety._read_json(plan_path,approved_plan_sha)
    _validate_plan_shape(plan)
    reference = {"path":str(plan_path), "sha256":approved_plan_sha}
    if "candidate" in plan["profile"]:
        slot=plan["primary"]
        safety.verify_preweight_plan(reference,plan["profile"],slot["lease_sha256"],plan["model_dir"],
                                     plan["bundle_sha256"],slot["identity"]["run"],slot["manifest_sha256"])
    backend=_LiveBackend(plan)
    backend.preweight_plan=reference
    root=backend.roots[0]
    _exclusive(root/"diagnostic-operator-claim.json",{"schema":1,"plan_sha256":approved_plan_sha})
    result=matrix(backend,plan["profile"],{"bundle_sha256":plan["bundle_sha256"]},
                  backend.snapshot.stream_order(4),time.time_ns,plan["allocation"]["deadline_wall_ns"],
                  plan["allocation"]["close_reserve_ns"],_Ledger(root))
    try:
        backend._time(reserve_only=True)
        _exclusive(root/"diagnostic-operator-result.json",{"schema":1,"status":result["status"],
                                                           "plan_sha256":approved_plan_sha})
    except Exception:
        try: _Ledger(root).record("finalize","failed")
        except Exception: pass
        raise ValueError("diagnostic stopped") from None
    return result


def _preweight_observe(authorization_path, authorization_sha):
    """Weight-free opt-in probe. No model is loaded and no phase is claimed."""
    import platform
    import subprocess
    import sys
    import preflight
    import guard
    auth = safety._read_json(authorization_path, authorization_sha)
    keys = {"schema", "snapshot", "allocation", "runtime_root", "model_root", "repo_root",
            "bundle_path", "bundle_sha256", "operator_sha256", "lock_path", "lock_sha256",
            "lease_path", "lease_sha256", "run_id", "manifest_sha256", "predicted_bytes", "new_spend"}
    if not isinstance(auth, dict) or set(auth) != keys or auth["schema"] != 1 or auth["new_spend"] is not False:
        raise ValueError("probe authorization schema")
    if not _hashes([authorization_sha, auth["bundle_sha256"], auth["operator_sha256"],
                    auth["lock_sha256"], auth["lease_sha256"], auth["manifest_sha256"]]):
        raise ValueError("probe hashes")
    safety.validate_candidate_hardware(auth["snapshot"])
    a = auth["allocation"]
    ak = {"wall_start_ns", "boot_start_ns", "deadline_wall_ns", "close_reserve_ns", "historic_ns", "boot_id_sha256"}
    if not isinstance(a, dict) or set(a) != ak or not _hashes([a["boot_id_sha256"]]):
        raise ValueError("probe allocation")
    if any(type(a[k]) is not int or a[k] < 0 for k in ak - {"boot_id_sha256"}):
        raise ValueError("probe allocation time")
    if a["historic_ns"] < 6457 * 10**9 or a["close_reserve_ns"] < 90 * 10**9 or a["deadline_wall_ns"] > a["wall_start_ns"] + 1800 * 10**9:
        raise ValueError("probe resource limit")
    def clock():
        wall, boot = time.time_ns(), time.clock_gettime_ns(time.CLOCK_BOOTTIME)
        if (safety.current_boot_digest() != a["boot_id_sha256"] or wall < a["wall_start_ns"] or boot < a["boot_start_ns"] or
            max(wall-a["wall_start_ns"], boot-a["boot_start_ns"]) + a["historic_ns"] >= safety.MAX_WALL_NS or
            max(wall-a["wall_start_ns"], boot-a["boot_start_ns"]) + a["close_reserve_ns"] >= min(1800 * 10**9, a["deadline_wall_ns"]-a["wall_start_ns"])):
            raise ValueError("probe deadline or boot")
        return wall, boot
    clock()
    runtime = safety._root(auth["runtime_root"]); model = safety._root(auth["model_root"])
    model_stat = model.stat()
    if (runtime.stat().st_uid != os.getuid() or runtime.stat().st_mode & 0o022 or
        model_stat.st_uid != os.getuid() or model_stat.st_mode & 0o022 or any(model.iterdir())):
        raise ValueError("model root is not owned and empty")
    if Path.cwd() != runtime:
        raise ValueError("probe working directory")
    repo = safety._root(auth["repo_root"])
    if (Path(__file__).resolve().parents[3] != repo or runtime not in repo.parents or
        repo.stat().st_dev != runtime.stat().st_dev or safety._sha(Path(__file__)) != auth["operator_sha256"]):
        raise ValueError("probe operator fingerprint")
    safety.verify_bundle(repo, auth["bundle_path"], auth["bundle_sha256"])
    if safety._sha(auth["lock_path"]) != auth["lock_sha256"]:
        raise ValueError("probe lock fingerprint")
    lease = safety._read_json(auth["lease_path"], auth["lease_sha256"])
    if any(lease[k] != a[k] for k in ("wall_start_ns", "boot_start_ns", "historic_ns", "deadline_wall_ns", "boot_id_sha256")):
        raise ValueError("probe lease allocation")
    if Path(sys.prefix).resolve() != safety._root(lease["roots"]["environment"]):
        raise ValueError("probe environment root")
    safety.check_lease(auth["lease_path"], auth["lease_sha256"], auth["run_id"], auth["manifest_sha256"],
                       str(runtime), str(model), 1, auth["predicted_bytes"])
    guard.existing_module("egt03_probe_profile", "runtime_profile.py").installed(auth["lock_path"])
    if os.environ.get("CUBLAS_WORKSPACE_CONFIG") != safety.CUBLAS_WORKSPACE:
        raise ValueError("probe workspace")
    import torch
    expected = auth["snapshot"]
    with preflight._deterministic_context(torch, {"determinism": safety.DETERMINISTIC_CUDA}):
        preflight._verify_deterministic_context(torch, {"determinism": safety.DETERMINISTIC_CUDA})
        actual = safety.observe_candidate(torch, expected)
        x = torch.ones((1, 1, 8, 8), device="cuda", dtype=torch.bfloat16)
        y = x @ x
        z = torch.nn.functional.scaled_dot_product_attention(x, x, x)
        if not bool(torch.isfinite(y).all().item()) or not bool(torch.isfinite(z).all().item()):
            raise ValueError("probe kernel result")
        torch.cuda.synchronize()
        preflight._verify_deterministic_context(torch, {"determinism": safety.DETERMINISTIC_CUDA})
    wall, boot = clock()
    safety.check_lease(auth["lease_path"], auth["lease_sha256"], auth["run_id"], auth["manifest_sha256"], str(runtime), str(model), 1, auth["predicted_bytes"])
    final_stat = model.stat()
    if (model.is_symlink() or (final_stat.st_dev, final_stat.st_ino) != (model_stat.st_dev, model_stat.st_ino) or
        any(model.iterdir())): raise ValueError("model root changed")
    return {"snapshot": actual, "wall_ns": wall, "boot_ns": boot,
            "os_release_sha256": safety._sha(Path("/etc/os-release").resolve())}


def preweight(authorization_path, authorization_sha, output):
    """Bounded owner of one fixed weight-free child; only this parent publishes."""
    import preflight
    auth = safety._read_json(authorization_path, authorization_sha)
    runtime = safety._root(auth["runtime_root"])
    repo = safety._root(auth["repo_root"])
    model = safety._root(auth["model_root"])
    model_identity = (model.stat().st_dev, model.stat().st_ino)
    if (Path.cwd() != runtime or not Path(output).is_absolute() or Path(output).parent != runtime or
        runtime.stat().st_uid != os.getuid() or runtime.stat().st_mode & 0o022 or
        model.stat().st_uid != os.getuid() or model.stat().st_mode & 0o022 or any(model.iterdir()) or
        runtime not in repo.parents or repo.stat().st_dev != runtime.stat().st_dev or
        Path(__file__).resolve().parents[3] != repo or safety._sha(Path(__file__)) != auth["operator_sha256"]):
        raise ValueError("probe parent roots or source")
    safety.verify_bundle(repo, auth["bundle_path"], auth["bundle_sha256"])
    lease=safety._read_json(auth["lease_path"],auth["lease_sha256"])
    a=auth["allocation"]
    if (auth["new_spend"] is not False or a["historic_ns"] < 6457*10**9 or a["close_reserve_ns"] < 90*10**9 or
        any(lease[k] != a[k] for k in ("wall_start_ns","boot_start_ns","historic_ns","deadline_wall_ns","boot_id_sha256")) or
        Path(sys.prefix).resolve() != safety._root(lease["roots"]["environment"])):
        raise ValueError("probe parent lease")
    safety.validate_candidate_hardware(auth["snapshot"])
    safety.check_lease(auth["lease_path"],auth["lease_sha256"],auth["run_id"],auth["manifest_sha256"],runtime,model,1,auth["predicted_bytes"])
    if safety._sha(auth["lock_path"]) != auth["lock_sha256"]:
        raise ValueError("probe parent lock changed")
    def remaining():
        wall=time.time_ns(); boot=time.clock_gettime_ns(time.CLOCK_BOOTTIME)
        if safety.current_boot_digest()!=a["boot_id_sha256"] or wall<a["wall_start_ns"] or boot<a["boot_start_ns"]:
            raise ValueError("probe clock")
        elapsed=max(wall-a["wall_start_ns"],boot-a["boot_start_ns"])
        return min(1800*10**9,a["deadline_wall_ns"]-a["wall_start_ns"],safety.MAX_WALL_NS-a["historic_ns"])-elapsed-a["close_reserve_ns"]
    seconds=min(60,remaining()//10**9-5)
    if seconds<1: raise ValueError("probe deadline")
    allowed=("PATH","HOME","VIRTUAL_ENV","LD_LIBRARY_PATH","CUDA_VISIBLE_DEVICES","LANG")
    env={k:os.environ[k] for k in allowed if k in os.environ}
    env.update({"CUBLAS_WORKSPACE_CONFIG":safety.CUBLAS_WORKSPACE,"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1",
                "HF_HOME":lease["roots"]["cache"],"PIP_CACHE_DIR":lease["roots"]["cache"],
                "XDG_CACHE_HOME":lease["roots"]["cache"],"TORCH_HOME":lease["roots"]["cache"]})
    command=[sys.executable,"-I","-B",str(Path(__file__).resolve()),"preweight-worker",
             "--authorization",str(authorization_path),"--authorization-sha",authorization_sha]
    result=preflight._watch(command,b"",seconds,env)
    if not isinstance(result,bytes) or len(result)>8192: raise ValueError("probe result size")
    observed=json.loads(result,object_pairs_hook=safety._object)
    wall=time.time_ns(); boot=time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    if (remaining()<=0 or not isinstance(observed,dict) or set(observed)!={"snapshot","wall_ns","boot_ns","os_release_sha256"} or
        observed["snapshot"]!=auth["snapshot"] or observed["os_release_sha256"]!=safety._sha(Path("/etc/os-release").resolve()) or
        type(observed["wall_ns"]) is not int or type(observed["boot_ns"]) is not int or
        not a["wall_start_ns"]<=observed["wall_ns"]<=wall or not a["boot_start_ns"]<=observed["boot_ns"]<=boot or
        model.is_symlink() or (model.stat().st_dev, model.stat().st_ino)!=model_identity or any(model.iterdir())):
        raise ValueError("probe result mismatch")
    proof={"schema":1,"authorization_sha256":authorization_sha,"bundle_sha256":auth["bundle_sha256"],
           "model_root":str(model),"snapshot":observed["snapshot"],"allocation":a,
           "wall_ns":observed["wall_ns"],"boot_ns":observed["boot_ns"],
           "os_release_sha256":observed["os_release_sha256"],"lock_sha256":auth["lock_sha256"]}
    safety.check_lease(auth["lease_path"],auth["lease_sha256"],auth["run_id"],auth["manifest_sha256"],runtime,model,1,auth["predicted_bytes"])
    if safety._sha(auth["lock_path"]) != auth["lock_sha256"]:
        raise ValueError("probe parent lock changed")
    safety.verify_bundle(repo,auth["bundle_path"],auth["bundle_sha256"])
    if safety._sha(Path(__file__)) != auth["operator_sha256"] or remaining() <= 0:
        raise ValueError("probe source or deadline changed")
    fd,temp=tempfile.mkstemp(prefix=".preweight-",dir=runtime)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            json.dump(proof,stream,sort_keys=True,separators=(",",":")); stream.flush(); os.fsync(stream.fileno())
        os.link(temp,output,follow_symlinks=False)
    finally:
        os.unlink(temp)
    return safety._sha(output)


def main(argv=None):
    parser=argparse.ArgumentParser(description="Explicit synthetic diagnostic operator")
    sub=parser.add_subparsers(dest="command",required=True)
    bundle=sub.add_parser("bundle")
    bundle.add_argument("--repo",required=True); bundle.add_argument("--output",required=True)
    run=sub.add_parser("run")
    run.add_argument("--plan",required=True); run.add_argument("--plan-sha",required=True)
    probe=sub.add_parser("preweight")
    probe.add_argument("--authorization",required=True); probe.add_argument("--authorization-sha",required=True); probe.add_argument("--output",required=True)
    worker=sub.add_parser("preweight-worker")
    worker.add_argument("--authorization",required=True); worker.add_argument("--authorization-sha",required=True)
    args=parser.parse_args(argv)
    if args.command=="bundle":
        print(make_bundle(Path(args.repo),Path(args.output)))
    elif args.command=="preweight-worker":
        try:
            print(json.dumps(_preweight_observe(args.authorization,args.authorization_sha),sort_keys=True,separators=(",",":")))
        except Exception:
            raise SystemExit("preweight worker stopped") from None
    elif args.command=="preweight":
        try:
            print(preweight(args.authorization,args.authorization_sha,args.output))
        except Exception:
            raise SystemExit("preweight stopped") from None
    else:
        try:
            print(json.dumps(run_plan(args.plan,args.plan_sha),sort_keys=True))
        except Exception:
            raise SystemExit("diagnostic stopped") from None

if __name__=="__main__":
    main()
