"""Inert EGT-09 manager admission. Does not read panel or launch a process.

The caller must load this reviewed source from its separately approved fixed
revision and supply the EGT-08 acceptance SHA through an out-of-band channel.
No caller-provided model, guard, callback or executor is accepted.
"""
import contextlib
import hashlib
import importlib.util
import json
import os
import sys
import time
import types
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
MODEL_INDEX="f14ac27ce39aa8652e83b8e3a9c59babba2831711e5b31512c1f96bfeeee09cf"
SOURCES=("experiments/egitim/egt09/trusted_entry.py","experiments/egitim/egt09/owned_supervisor.py",
         "experiments/egitim/egt09/owned_worker.py","experiments/egitim/egt09/generator.py",
         "experiments/egitim/egt09/paired.py","experiments/egitim/egt09/batch_prepare.py",
         "experiments/egitim/egt09/batch_stage.py","experiments/egitim/egt09/file_handoff.py",
         "scripts/egt18/manifest.py",
         "experiments/egitim/egt05_runtime/runtime_safety.py","experiments/egitim/egt05_runtime/guard.py",
         "experiments/egitim/egt05_runtime/preflight.py","experiments/egitim/egt03/checkpoint.py",
         "experiments/egitim/egt03/model_files.py","experiments/egitim/egt08_runtime/checkpoint_gate.py",
         "experiments/egitim/egt08_runtime/worker_envelope.py","experiments/egitim/egt08_runtime/production_bundle.py",
         "experiments/egitim/egt08_runtime/fit_gate.py","experiments/egitim/egt08_runtime/child.py",
         "experiments/egitim/egt04_05/harness.py")
PANEL_COMMITMENT="ede84dad17409982e968aee98d49bd121ebf7c1e68779b236300290c68478e6f"
VERIFIER_SHA="3e6a511904ad2d737a03410d7201decad636eae25ed377ab4af244bd05aaa2a4"
ACCEPT_KEYS={"schema","decision","run_id","request_sha256","ledger_sha256","terminal_sha256",
             "supervisor_sha256","checkpoint_manifest_sha256","profile_sha256","model_sha256",
             "production_bundle_sha256","shared_bundle_sha256","sources"}
REQUEST_KEYS={"sft_request_path","ledger_path","terminal_path","supervisor_path","active"}
ACTIVE_KEYS={"run_id","manifest_sha256","runtime_root","model_root","lease_path","lease_sha256",
             "authorization_path","authorization_sha256","phase_seconds","predicted_bytes"}

def _module(relative,name):
    spec=importlib.util.spec_from_file_location(name,ROOT/relative)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def _modules():
    return {name:_module(path,"egt09_trusted_"+name) for name,path in {
      "safety":"experiments/egitim/egt05_runtime/runtime_safety.py",
      "guard":"experiments/egitim/egt05_runtime/guard.py",
      "preflight":"experiments/egitim/egt05_runtime/preflight.py",
      "checkpoint":"experiments/egitim/egt03/checkpoint.py",
      "model_files":"experiments/egitim/egt03/model_files.py",
      "checkpoint_gate":"experiments/egitim/egt08_runtime/checkpoint_gate.py",
      "envelope":"experiments/egitim/egt08_runtime/worker_envelope.py",
      "bundle":"experiments/egitim/egt08_runtime/production_bundle.py",
      "fit":"experiments/egitim/egt08_runtime/fit_gate.py",
      "child":"experiments/egitim/egt08_runtime/child.py"}.items()}

def _read(safety,path,sha):
    return safety._read_json(path,sha)

def _stdlib_read(path,sha):
    p=Path(path)
    if not p.is_absolute() or p.is_symlink() or p.resolve()!=p or not p.is_file() or p.stat().st_size>1024*1024:
        raise ValueError("unsafe pinned file")
    raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=sha: raise ValueError("pinned digest")
    def unique(pairs):
        value={}
        for key,item in pairs:
            if key in value: raise ValueError("duplicate key")
            value[key]=item
        return value
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("constant")))

def admit(request, *, acceptance_path, trusted_acceptance_sha, trusted_inference_authorization_sha):
    """Verify EGT-08 archive and current inference lease, without importing torch.

    The acceptance digest is a distinct operator-pinned trust anchor, not a
    field supplied by the request. Result does not authenticate EGT-02 release.
    """
    started_ns=time.monotonic_ns()
    if not isinstance(request,dict) or set(request)!=REQUEST_KEYS or not isinstance(request["active"],dict) or set(request["active"])!=ACTIVE_KEYS:
        raise ValueError("request scope")
    approval=_stdlib_read(acceptance_path,trusted_acceptance_sha)
    if not isinstance(approval,dict) or set(approval)!=ACCEPT_KEYS or type(approval["schema"]) is not int or approval["schema"]!=1 or approval["decision"]!="accepted":
        raise ValueError("independent EGT-08 acceptance")
    if not isinstance(approval["sources"],dict) or set(approval["sources"])!=set(SOURCES): raise ValueError("entry sources")
    for name in SOURCES:
        path=ROOT/name
        if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=approval["sources"][name]:
            raise ValueError("entry source fingerprint")
    m=_modules();safety=m["safety"]
    sft_path=Path(request["sft_request_path"])
    sft=_read(safety,sft_path,approval["request_sha256"])
    config=m["envelope"].validate(sft,sft_path.parent)
    run=config["run_id"];identity=config["identity"];gates=config["gates"];files=config["files"];paths=config["paths"]
    if run!=approval["run_id"] or identity["profile"]!=approval["profile_sha256"] or identity["model"]!=MODEL_INDEX or approval["model_sha256"]!=MODEL_INDEX:
        raise ValueError("accepted SFT identity")
    if (paths["repo_root"]!=str(ROOT) or files["production_bundle"]["sha256"]!=approval["production_bundle_sha256"] or
        files["shared_bundle"]["sha256"]!=approval["shared_bundle_sha256"]):
        raise ValueError("accepted source identity")
    m["bundle"].verify(ROOT,files["production_bundle"]["path"],files["production_bundle"]["sha256"],safety,
                       files["shared_bundle"]["path"],files["shared_bundle"]["sha256"])
    root=Path(paths["runtime_root"]);phase=sft["phase"]
    expected_ledger=root/"sft-ledger"/(run+".claim")/"state.json"
    if (Path(request["ledger_path"])!=expected_ledger or
        Path(request["terminal_path"])!=root/(run+"."+phase+".terminal-receipt.json") or
        Path(request["supervisor_path"])!=root/(run+"."+phase+".supervisor-result.json")):
        raise ValueError("owned evidence paths")
    ledger=_read(safety,request["ledger_path"],approval["ledger_sha256"])
    terminal=_read(safety,request["terminal_path"],approval["terminal_sha256"])
    status=_read(safety,request["supervisor_path"],approval["supervisor_sha256"])
    ledger_keys={"schema","run_id","identity","gates","status","retries","checkpoint","start_request_sha256"}
    if (not isinstance(ledger,dict) or set(ledger)!=ledger_keys or type(ledger.get("schema")) is not int or ledger.get("schema")!=1 or ledger.get("run_id")!=run or ledger.get("status")!="complete" or
        type(ledger.get("retries")) is not int or ledger["retries"] not in (0,1) or ledger.get("identity")!=identity or ledger.get("gates")!=gates): raise ValueError("incomplete SFT ledger")
    if phase=="start" and ledger.get("start_request_sha256")!=approval["request_sha256"]: raise ValueError("start identity")
    status_keys={"schema","run_id","phase","outcome","reaped","returncode","lease_sha256","request_sha256"}
    if (not isinstance(status,dict) or set(status)!=status_keys or type(status.get("schema")) is not int or status.get("schema")!=1 or status.get("run_id")!=run or status.get("phase")!=phase or
        status.get("outcome")!="complete" or status.get("reaped") is not True or type(status.get("returncode")) is not int or
        status["returncode"]!=0 or status.get("request_sha256")!=approval["request_sha256"] or
        status.get("lease_sha256")!=files["lease"]["sha256"]): raise ValueError("supervisor completion")
    if (not isinstance(terminal,dict) or set(terminal)!={"schema","request_sha256","lease_sha256","receipt"} or terminal["schema"]!=1 or
        terminal["request_sha256"]!=approval["request_sha256"] or terminal["lease_sha256"]!=files["lease"]["sha256"]):
        raise ValueError("terminal evidence")
    cp=Path(paths["checkpoint_root"])/"checkpoint-32";item=ledger.get("checkpoint")
    item_keys={"run_id","step","manifest_sha256","dataset_sha256","sampler_sha256","rng_sha256","kind"}
    if not isinstance(item,dict) or set(item)!=item_keys or type(item.get("step")) is not int or item.get("step")!=32 or item.get("run_id")!=run or item.get("kind")!="sft" or item.get("dataset_sha256")!=identity["dataset"] or item.get("manifest_sha256")!=approval["checkpoint_manifest_sha256"]:
        raise ValueError("final checkpoint")
    capsule=_read(safety,files["capsule"]["path"],files["capsule"]["sha256"])
    if not isinstance(capsule,dict) or type(capsule.get("issued_ns")) is not int or capsule["issued_ns"]>time.time_ns(): raise ValueError("capsule history")
    m["checkpoint_gate"].approved_capsule(files["capsule"]["path"],files["capsule"]["sha256"],run,identity,gates,now_ns=capsule["issued_ns"])
    auth=_read(safety,files["authorization"]["path"],files["authorization"]["sha256"])
    if not isinstance(auth,dict) or type(auth.get("issued_ns")) is not int or auth["issued_ns"]>time.time_ns(): raise ValueError("SFT authorization history")
    auth=safety.check_authorization(files["authorization"]["path"],files["authorization"]["sha256"],run,phase,now_ns=auth["issued_ns"])
    if max(capsule["issued_ns"],auth["issued_ns"])>min(capsule["expires_ns"],auth["expires_ns"]):
        raise ValueError("disjoint SFT admission window")
    profile=auth["profile"]
    if profile.get("determinism")!=safety.DETERMINISTIC_CUDA or safety.profile_digest(profile)!=identity["profile"]: raise ValueError("SFT profile")
    def verify_cp(path):
        if Path(path)!=cp: raise ValueError("checkpoint path")
        m["checkpoint_gate"].verify_full_checkpoint(cp,item,identity,m["checkpoint"].verify,profile_bound=True)
        return item
    result=m["envelope"].receipt_to_single_run(terminal["receipt"],run,verify_cp,RuntimeError,
        profile_sha=identity["profile"],fit_sha=gates["egt17"],authorization_sha=files["authorization"]["sha256"])
    if result["status"]!="complete" or result["checkpoint"]!=item: raise ValueError("terminal checkpoint")
    manifest=_read(safety,files["manifest"]["path"],files["manifest"]["sha256"])
    m["guard"].validate_document(manifest,"single_sft")
    if manifest["run_id"]!=run: raise ValueError("SFT manifest")
    for key in ("dataset","tokenizer","environment"):
        if manifest["inputs"][key]["sha256"]!=identity[key]: raise ValueError("SFT input identity")
    if (manifest["inputs"]["code"]["sha256"]!=files["shared_bundle"]["sha256"] or
        manifest["inputs"]["code"]["path"]!=files["shared_bundle"]["path"] or
        manifest["inputs"]["environment"]["path"]!=files["lock"]["path"] or
        manifest["inputs"]["tokenizer"]["path"]!=str(Path(paths["model_root"])/"tokenizer.json") or
        identity["environment"]!=profile["lock_sha256"] or
        identity["code"]!=hashlib.sha256((files["production_bundle"]["sha256"]+files["shared_bundle"]["sha256"]).encode()).hexdigest()):
        raise ValueError("SFT input provenance")
    for name in gates:
        if manifest["evidence"][name]["sha256"]!=gates[name]: raise ValueError("SFT gate binding")
    lease=_read(safety,files["lease"]["path"],files["lease"]["sha256"])
    m["fit"].verify(manifest,gates,identity,profile,lease,ROOT,safety)
    active=request["active"]
    if (active["run_id"]!=run or active["manifest_sha256"]!=files["manifest"]["sha256"] or
        active["lease_sha256"]!=files["lease"]["sha256"] or active["lease_path"]!=files["lease"]["path"] or
        active["authorization_sha256"]!=trusted_inference_authorization_sha or
        active["model_root"]!=paths["model_root"] or active["runtime_root"]!=paths["runtime_root"]):
        raise ValueError("inference root")
    authorization=safety.check_authorization(active["authorization_path"],active["authorization_sha256"],active["run_id"],"egt09_inference")
    if authorization["profile"]!=profile: raise ValueError("inference profile")
    safety.check_lease(active["lease_path"],active["lease_sha256"],active["run_id"],active["manifest_sha256"],
                       active["runtime_root"],active["model_root"],active["phase_seconds"],active["predicted_bytes"])
    current_lease=_read(safety,active["lease_path"],active["lease_sha256"])
    if (any(current_lease.get(k)!=lease.get(k) or k not in current_lease or k not in lease for k in
            ("wall_start_ns","boot_start_ns","historic_ns","boot_id_sha256")) or
        current_lease.get("roots",{}).get("environment")!=lease.get("roots",{}).get("environment")):
        raise ValueError("inference allocation continuity")
    return {"schema":1,"request":json.loads(json.dumps(request)),"profile":profile,"identity":identity,
            "gates":gates,"checkpoint":str(cp),"checkpoint_item":item,"sft_lock_path":files["lock"]["path"],"modules":m,
            "acceptance_sha256":trusted_acceptance_sha,
            "deadline_ns":started_ns+active["phase_seconds"]*10**9}



def _check_adapter_config(checkpoint):
    path=Path(checkpoint)/"adapter_config.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size>1024*1024: raise ValueError("adapter config")
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise ValueError("duplicate adapter key")
            result[key]=value
        return result
    config=json.loads(path.read_text(),object_pairs_hook=unique)
    if (not isinstance(config,dict) or config.get("peft_type")!="LORA" or config.get("task_type")!="CAUSAL_LM" or
        type(config.get("r")) is not int or config["r"]!=16 or config.get("lora_alpha")!=32 or
        config.get("bias")!="none" or not isinstance(config.get("target_modules"),list) or
        set(config["target_modules"])!={"q_proj","k_proj","v_proj","o_proj"}):
        raise ValueError("adapter recipe")

class _Guard:
    def __init__(self,admission,torch):
        self.data=admission;self.torch=torch;self.model=None;self.tokenizer=None
    def verify_readiness(self,readiness,model,tokenizer):
        if readiness is not self.data or (self.model is not None and model is not self.model) or (self.tokenizer is not None and tokenizer is not self.tokenizer):
            raise ValueError("model identity")
        modules=self.data["modules"];profile=self.data["profile"]
        modules["preflight"]._verify_deterministic_context(self.torch,profile)
        active=self.data["request"]["active"]
        if time.monotonic_ns()>=self.data["deadline_ns"]: raise ValueError("inference phase deadline")
        pinned=modules["safety"]._read_json(active["authorization_path"],active["authorization_sha256"])
        if type(pinned.get("issued_ns")) is not int or pinned["issued_ns"]>time.time_ns(): raise ValueError("inference authorization")
        auth=modules["safety"].check_authorization(active["authorization_path"],active["authorization_sha256"],active["run_id"],"egt09_inference",now_ns=pinned["issued_ns"])
        if auth["profile"]!=profile: raise ValueError("inference profile drift")
        modules["safety"].check_lease(active["lease_path"],active["lease_sha256"],active["run_id"],active["manifest_sha256"],
            active["runtime_root"],active["model_root"],1,active["predicted_bytes"])
        self.verify_active_adapter(model)
    def verify_active_adapter(self,model):
        if (model.training or set(model.peft_config)!={"default"} or model.active_adapter!="default" or
            model.get_model_status().enabled is not True): raise ValueError("active adapter")
        found=False
        for name,param in model.named_parameters():
            if param.requires_grad or param.device.type!="cuda" or param.device.index not in (None,0): raise ValueError("frozen device")
            if "lora_" in name:
                found=True
                if param.is_floating_point() and param.dtype not in (self.torch.bfloat16,self.torch.float32): raise ValueError("adapter dtype")
            elif param.is_floating_point() and param.dtype!=self.torch.bfloat16: raise ValueError("backbone dtype")
        if not found: raise ValueError("adapter missing")
        for _,layer in model.named_modules():
            if getattr(layer,"merged",False): raise ValueError("merged adapter")
    def input_device(self,model):
        self.verify_active_adapter(model)
        return "cuda:0"


def _lock_path(admission):
    return admission["sft_lock_path"]


CUSTODY_KEYS={"schema","panel_commitment","release_sha256","summary_sha256","shot_manifest_sha256",
              "shot_ids","egt02_evidence_sha256","verifier_manifest_sha256"}

def _validate_custody(admission,custody_path,trusted_custody_sha,release,summary,shot_rows,prompt_counter=None):
    """Verify separately pinned public release metadata without opening private panel files."""
    custody=_stdlib_read(custody_path,trusted_custody_sha)
    if (not isinstance(custody,dict) or set(custody)!=CUSTODY_KEYS or type(custody["schema"]) is not int or
        custody["schema"]!=1 or custody["panel_commitment"]!=PANEL_COMMITMENT or
        custody["verifier_manifest_sha256"]!=VERIFIER_SHA or
        custody["egt02_evidence_sha256"]!=admission["gates"]["egt02"] or
        custody["shot_manifest_sha256"]!=admission["identity"]["dataset"] or
        not isinstance(custody["shot_ids"],list) or len(custody["shot_ids"])!=2 or
        any(not isinstance(x,str) or not x for x in custody["shot_ids"]) or len(set(custody["shot_ids"]))!=2):
        raise ValueError("custody identity")
    if admission["modules"]["safety"]._sha(ROOT/"scripts/egt18/manifest.py")!=VERIFIER_SHA:
        raise ValueError("verifier identity")
    if "paired" in sys.modules or "generator" in sys.modules:
        raise ValueError("unclean EGT-09 worker imports")
    paired=_module("experiments/egitim/egt09/paired.py","paired")
    generator=_module("experiments/egitim/egt09/generator.py","generator")
    sys.modules["paired"]=paired;sys.modules["generator"]=generator
    try:
        batch=_module("experiments/egitim/egt09/batch_prepare.py","egt09_trusted_batch")
        evidence={"egt02":admission["gates"]["egt02"],"egt07":admission["gates"]["egt07"],
                  "egt17":admission["gates"]["egt17"],"egt08":admission["acceptance_sha256"]}
        class Guard:
            def verify(self,actual,release_sha,summary_sha,shot_sha):
                return (actual==evidence and
                        release_sha==custody["release_sha256"] and summary_sha==custody["summary_sha256"] and
                        shot_sha==custody["shot_manifest_sha256"])
        class ValidationOnlyCounter:
            def count_user_prompt(self,_prompt): return 1
        if not isinstance(release,dict) or release.get("panel_commitment")!=PANEL_COMMITMENT:
            raise ValueError("release commitment")
        rows=batch.prepare(release,custody["release_sha256"],summary,custody["summary_sha256"],shot_rows,
            custody["shot_ids"],custody["shot_manifest_sha256"],evidence=evidence,readiness_guard=Guard(),
            prompt_counter=prompt_counter if prompt_counter is not None else ValidationOnlyCounter())
    finally:
        del sys.modules["paired"];del sys.modules["generator"]
    return rows

class _PairHandle:
    def __init__(self,pair,rows):
        self._pair=pair;self._tasks={};self._used=set();self._closed=False
        if len(rows)!=80: raise ValueError("paired release size")
        for index in range(0,len(rows),2):
            a,b=rows[index:index+2]
            if a["arm"]!="baseline" or b["arm"]!="sft" or a["task_id"]!=b["task_id"] or a["status"]!=b["status"]:
                raise ValueError("paired release binding")
            if a["status"]=="ready" and a.get("prompt")!=b.get("prompt"): raise ValueError("paired prompt")
            self._tasks[a["task_id"]]=(a["status"],a.get("prompt"))
        if len(self._tasks)!=40: raise ValueError("paired task membership")
    def generate_initial(self,task_id):
        if self._closed or task_id not in self._tasks or task_id in self._used: raise ValueError("unapproved or repeated task")
        status,prompt=self._tasks[task_id];self._used.add(task_id)
        arms=("baseline","sft")
        def failed(): return {arm:{"status":"runtime_failure"} for arm in arms}
        if status!="ready":
            outcome="context_overflow" if status=="context_overflow" else "runtime_failure"
            return {arm:{"status":outcome} for arm in arms}
        result={}
        for arm in arms:
            try:
                self._pair.guard.verify_readiness(self._pair.readiness,self._pair.model,self._pair.tokenizer)
            except Exception:
                return failed()
            try:
                value=self._pair.generate(prompt,arm=arm,do_sample=False,max_new_tokens=384)
                result[arm]={"status":"generated","private_completion":value}
            except Exception:
                result[arm]={"status":"runtime_failure"}
                # A generation error is arm-local only while shared resources,
                # profile and authorization remain valid.
                try: self._pair.guard.verify_readiness(self._pair.readiness,self._pair.model,self._pair.tokenizer)
                except Exception: return failed()
        return result
    def _close(self):
        self._closed=True;self._pair=None;self._tasks.clear()

@contextlib.contextmanager
def _open_admitted_model(admission):
    """Internal guarded model context; caller first authenticates admission."""
    m=admission["modules"];profile=admission["profile"];active=admission["request"]["active"]
    if "torch" in sys.modules or os.environ.get("CUBLAS_WORKSPACE_CONFIG")!=m["safety"].CUBLAS_WORKSPACE or os.environ.get("HF_HUB_OFFLINE")!="1" or os.environ.get("TRANSFORMERS_OFFLINE")!="1":
        raise ValueError("clean offline worker environment")
    if profile.get("determinism")!=m["safety"].DETERMINISTIC_CUDA: raise ValueError("deterministic profile required")
    if time.monotonic_ns()>=admission["deadline_ns"]: raise ValueError("inference phase deadline")
    auth=m["safety"].check_authorization(active["authorization_path"],active["authorization_sha256"],active["run_id"],"egt09_inference")
    if auth["profile"]!=profile: raise ValueError("inference profile drift")
    m["safety"].check_lease(active["lease_path"],active["lease_sha256"],active["run_id"],active["manifest_sha256"],
                            active["runtime_root"],active["model_root"],1,active["predicted_bytes"])
    lease=_read(m["safety"],active["lease_path"],active["lease_sha256"])
    if Path(sys.prefix).resolve()!=Path(lease["roots"]["environment"]): raise ValueError("inference environment root")
    m["guard"].verify_profile_and_model(active["model_root"],_lock_path(admission))
    m["checkpoint_gate"].verify_full_checkpoint(admission["checkpoint"],admission["checkpoint_item"],admission["identity"],
                                                m["checkpoint"].verify,profile_bound=True)
    _check_adapter_config(admission["checkpoint"])
    if time.monotonic_ns()>=admission["deadline_ns"]: raise ValueError("inference phase deadline")
    m["safety"].check_lease(active["lease_path"],active["lease_sha256"],active["run_id"],active["manifest_sha256"],
                            active["runtime_root"],active["model_root"],1,active["predicted_bytes"])
    import torch
    with m["preflight"]._deterministic_context(torch,profile,m["safety"].CUBLAS_WORKSPACE):
        m["preflight"]._verify_deterministic_context(torch,profile)
        if not torch.cuda.is_available() or torch.cuda.device_count()!=1 or not torch.cuda.is_bf16_supported(including_emulation=False):
            raise ValueError("device")
        observed=m["child"].observed_profile(torch,_lock_path(admission),{"profile":profile})
        observed["determinism"]=profile["determinism"]
        if observed!=profile: raise ValueError("observed profile")
        from transformers import AutoModelForCausalLM
        from peft import PeftModel, get_peft_model_state_dict
        from safetensors.torch import load_file
        harness=_module("experiments/egitim/egt04_05/harness.py","egt09_trusted_harness")
        tokenizer=harness.load_tokenizer(active["model_root"])
        base=AutoModelForCausalLM.from_pretrained(active["model_root"],local_files_only=True,trust_remote_code=False,
            torch_dtype=torch.bfloat16,device_map={"":0},attn_implementation="sdpa")
        if type(base).__name__!="MistralForCausalLM" or base.config.model_type!="mistral" or base.config._attn_implementation!="sdpa":
            raise ValueError("Mistral SDPA")
        saved=load_file(str(Path(admission["checkpoint"])/"adapter_model.safetensors"),device="cpu")
        if not saved: raise ValueError("adapter weight set")
        dtypes={value.dtype for value in saved.values()}
        if dtypes=={torch.float32}: autocast=True
        elif dtypes=={torch.bfloat16}: autocast=False
        else: raise ValueError("adapter checkpoint dtype")
        model=PeftModel.from_pretrained(base,admission["checkpoint"],adapter_name="default",is_trainable=False,
                                        autocast_adapter_dtype=autocast,local_files_only=True)
        loaded=get_peft_model_state_dict(model,adapter_name="default")
        if set(saved)!=set(loaded): raise ValueError("adapter weight set")
        for key,value in saved.items():
            actual=loaded[key].detach().cpu()
            if value.dtype!=actual.dtype or value.shape!=actual.shape or not torch.equal(value,actual) or not bool(torch.isfinite(value).all().item()):
                raise ValueError("adapter weight mismatch")
        del saved,loaded,actual,value
        m["checkpoint_gate"].verify_full_checkpoint(admission["checkpoint"],admission["checkpoint_item"],admission["identity"],
                                                    m["checkpoint"].verify,profile_bound=True)
        model.eval();guard=_Guard(admission,torch)
        generator=_module("experiments/egitim/egt09/generator.py","egt09_trusted_generator")
        class GuardedPair(generator.PairedGenerator):
            def generate(self,*args,**kwargs):
                try: return super().generate(*args,**kwargs)
                finally:
                    guard.verify_active_adapter(model)
                    guard.verify_readiness(admission,model,tokenizer)
        pair=GuardedPair(model,tokenizer,torch.tensor,torch.inference_mode,guard,admission)
        guard.model=model;guard.tokenizer=tokenizer
        m["preflight"]._verify_deterministic_context(torch,profile)
        yield pair
        guard.verify_readiness(admission,model,tokenizer)

@contextlib.contextmanager
def open_pair(request, *, acceptance_path, trusted_acceptance_sha, trusted_inference_authorization_sha,
              custody_path, trusted_custody_sha, release, summary, shot_rows):
    """Open the owned paired model only after admission and custody validation."""
    admission=admit(request,acceptance_path=acceptance_path,trusted_acceptance_sha=trusted_acceptance_sha,
                    trusted_inference_authorization_sha=trusted_inference_authorization_sha)
    _validate_custody(admission,custody_path,trusted_custody_sha,release,summary,shot_rows)
    with _open_admitted_model(admission) as pair:
        rows=_validate_custody(admission,custody_path,trusted_custody_sha,release,summary,shot_rows,prompt_counter=pair)
        handle=_PairHandle(pair,rows)
        try: yield handle
        finally: handle._close()



class _ProjectionCallback:
    """Private callback for a future owned IPC, not an authorization channel."""
    def __init__(self, endpoint):
        self._endpoint=endpoint
    def generate(self, projection, *, trusted_projection_sha256, permit=None, trusted_permit_sha256=None):
        if self._endpoint is None: raise ValueError('projection context closed')
        return self._endpoint.generate(projection, trusted_projection_sha256=trusted_projection_sha256,
                                       permit=permit, trusted_permit_sha256=trusted_permit_sha256)
    def _close(self): self._endpoint=None

def _validate_projection_scope(admission,scope,trusted_scope_sha,trusted_acceptance_sha,trusted_projection_source_sha):
    active=admission['request']['active']
    expected={'schema':1,'run':active['run_id'],'profile_sha256':admission['identity']['profile'],
              'lease_sha256':active['lease_sha256'],'authorization_sha256':active['authorization_sha256'],
              'acceptance_sha256':trusted_acceptance_sha,'projection_source_sha256':trusted_projection_source_sha}
    if (not isinstance(scope,dict) or type(scope.get('schema')) is not int or set(scope)!=set(expected) or
        any(not isinstance(scope[k],str) for k in expected if k!='schema') or scope!=expected):
        raise ValueError('projection scope')
    canonical=json.dumps(scope,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
    if not isinstance(trusted_scope_sha,str) or hashlib.sha256(canonical).hexdigest()!=trusted_scope_sha:
        raise ValueError('projection scope')
    path=ROOT/'experiments/egitim/egt09/offline_handoff.py'
    source=path.read_bytes()
    if not isinstance(trusted_projection_source_sha,str) or hashlib.sha256(source).hexdigest()!=trusted_projection_source_sha:
        raise ValueError('projection source pin')
    return None

@contextlib.contextmanager
def _open_owned_projection_callback(request, *, acceptance_path, trusted_acceptance_sha,
                                    trusted_inference_authorization_sha, scope, trusted_scope_sha,
                                    trusted_projection_source_sha):
    """Internal seam only: no IPC, watchdog, custody channel or live owner yet.

    A caller must not expose this as a standalone live entry. All independent
    pins must originate outside this request, and the eventual owner must enforce
    a fixed owned worker, current lease and terminal receipt.
    """
    admission=admit(request,acceptance_path=acceptance_path,trusted_acceptance_sha=trusted_acceptance_sha,
                    trusted_inference_authorization_sha=trusted_inference_authorization_sha)
    _validate_projection_scope(admission,scope,trusted_scope_sha,trusted_acceptance_sha,trusted_projection_source_sha)
    path=ROOT/'experiments/egitim/egt09/offline_handoff.py'
    source=path.read_bytes()
    if hashlib.sha256(source).hexdigest()!=trusted_projection_source_sha: raise ValueError('projection source pin')
    if any(name in sys.modules for name in ('paired','file_handoff','batch_stage')): raise ValueError('unclean projection imports')
    paired=_module('experiments/egitim/egt09/paired.py','paired');sys.modules['paired']=paired
    try:
        fh=_module('experiments/egitim/egt09/file_handoff.py','file_handoff');sys.modules['file_handoff']=fh
        stage=_module('experiments/egitim/egt09/batch_stage.py','batch_stage');sys.modules['batch_stage']=stage
        offline=types.ModuleType('egt09_owned_projection');offline.__file__=str(path)
        exec(compile(source,str(path),'exec'),offline.__dict__)
    finally:
        sys.modules.pop('batch_stage',None);sys.modules.pop('file_handoff',None);sys.modules.pop('paired',None)
    with _open_admitted_model(admission) as pair:
        callback=_ProjectionCallback(offline.ModelEnd(pair,expected_run=scope['run']))
        try: yield callback
        finally: callback._close()


class _CheckBatch:
    """One owner, frozen tasks and a pinned external check-only reply channel."""
    def __init__(self, handle, exchange, batch, stage, handoff, paired, manifest):
        self._handle=handle; self._exchange=exchange; self._batch=batch
        self._stage=stage; self._fh=handoff; self._paired=paired; self._manifest=manifest
        self._closed=False; self._admitted={}
        for row in batch['requests']:
            status,prompt=handle._tasks[row['task_id']]
            if status=='ready' and row['prompt']!=prompt: raise ValueError('frozen prompt drift')

    def _action(self, raw, task):
        def unique(items):
            result={}
            for key,value in items:
                if key in result: raise ValueError('duplicate key')
                result[key]=value
            return result
        action=json.loads(raw,object_pairs_hook=unique,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
        action=self._paired.validate_bound_action(action,task)
        bridge=self._paired.bridge_manifest(action,task)
        self._manifest.apply_manifest(self._paired.canonical(bridge).encode(),task['before'].encode(),task['id'],task['revision'])
        return action

    def initial(self, task_id):
        if self._closed: raise ValueError('closed')
        results=self._handle.generate_initial(task_id)
        for arm in ('baseline','sft'):
            result=results[arm]
            if result['status']=='generated':
                self._stage.submit(self._exchange,self._batch,task_id,arm,result['private_completion'],self._action)
        return None

    def reply(self, task_id, arm, turn, *, trusted_reply_sha256):
        """Digest comes from the separately authenticated custodian channel."""
        if self._closed or not isinstance(trusted_reply_sha256,str) or not self._fh.SHA.fullmatch(trusted_reply_sha256):
            raise ValueError('reply authority')
        pair=self._handle._pair
        try:
            pair.guard.verify_readiness(pair.readiness,pair.model,pair.tokenizer)
        except Exception:
            self._closed=True
            raise ValueError('inference no longer authorized') from None
        req=self._stage._request(self._exchange,task_id,arm,turn)
        path=self._exchange.path(task_id,arm,turn,'reply')
        result=self._stage.accept_reply(self._exchange,task_id,arm,turn,path,trusted_sha256=trusted_reply_sha256)
        if result in ('PASS','FAIL'):
            self._admitted[(task_id,arm,turn)]={'request_sha256':self._fh.digest(req),'status':result}
        return result

    def repair(self, task_id, arm):
        if self._closed: raise ValueError('closed')
        first=self._stage._request(self._exchange,task_id,arm,0)
        if self._admitted.get((task_id,arm,0))!={'request_sha256':self._fh.digest(first),'status':'FAIL'}:
            raise ValueError('authenticated FAIL required')
        request=self._stage.repair_request(self._exchange,self._batch,task_id,arm)
        status,prompt=self._handle._tasks[task_id]
        if status!='ready' or request['prompt']!=prompt+'\ncargo check failed': raise ValueError('repair prompt')
        pair=self._handle._pair
        try:
            pair.guard.verify_readiness(pair.readiness,pair.model,pair.tokenizer)
            completion=pair.generate(request['prompt'],arm=arm,do_sample=False,max_new_tokens=384)
            self._stage.submit_repair(self._exchange,task_id,arm,completion,self._action)
        except Exception:
            # Reservation persists, and no exception or completion is exported.
            return None
        return None

    def finish(self):
        if self._closed: raise ValueError('closed')
        self._closed=True
        self._stage.finish(self._exchange,authorized=self._admitted)
        return None

@contextlib.contextmanager
def _open_check_batch_child(request, *, acceptance_path, trusted_acceptance_sha, trusted_inference_authorization_sha,
                     custody_path, trusted_custody_sha, release, summary, shot_rows):
    """Check-only manager. Reply digests must arrive over a separate authenticated channel.

    The owner supplies a private runtime root, single writer, external verifier
    and watchdog. This entry neither runs the verifier nor authenticates that
    external channel. It opens no private panel or behavior oracle.
    """
    args=dict(acceptance_path=acceptance_path,trusted_acceptance_sha=trusted_acceptance_sha,
              trusted_inference_authorization_sha=trusted_inference_authorization_sha,
              custody_path=custody_path,trusted_custody_sha=trusted_custody_sha,
              release=release,summary=summary,shot_rows=shot_rows)
    with open_pair(request,**args) as handle:
        custody=_stdlib_read(custody_path,trusted_custody_sha)
        if any(name in sys.modules for name in ('paired','file_handoff')): raise ValueError('unclean check worker imports')
        paired=_module('experiments/egitim/egt09/paired.py','paired');sys.modules['paired']=paired
        try:
            fh=_module('experiments/egitim/egt09/file_handoff.py','file_handoff');sys.modules['file_handoff']=fh
            stage=_module('experiments/egitim/egt09/batch_stage.py','egt09_trusted_stage')
        finally:
            sys.modules.pop('file_handoff',None);sys.modules.pop('paired',None)
        manifest=_module('scripts/egt18/manifest.py','egt09_trusted_manifest')
        shots=paired.bind_shots(shot_rows,custody['shot_ids'],custody['shot_manifest_sha256'])
        active=handle._pair.readiness['request']['active']; directory=Path(active['runtime_root'])/'egt09-check-only'
        directory.mkdir(mode=0o700)
        exchange=fh.Exchange(str(directory),active['run_id'],release,custody['release_sha256'],summary,custody['summary_sha256'])
        batch=stage.plan(exchange,shots)
        manager=_CheckBatch(handle,exchange,batch,stage,fh,paired,manifest)
        try: yield manager
        finally: manager._closed=True

@contextlib.contextmanager
def open_check_batch(request, *, acceptance_path, trusted_acceptance_sha, trusted_inference_authorization_sha,
                     custody_path, trusted_custody_sha, release, summary, shot_rows):
    """Owner-controlled worker; custody reply digests remain independently authenticated."""
    args=dict(acceptance_path=acceptance_path,trusted_acceptance_sha=trusted_acceptance_sha,
              trusted_inference_authorization_sha=trusted_inference_authorization_sha,
              custody_path=custody_path,trusted_custody_sha=trusted_custody_sha,
              release=release,summary=summary,shot_rows=shot_rows)
    admission=admit(request,acceptance_path=acceptance_path,trusted_acceptance_sha=trusted_acceptance_sha,
                    trusted_inference_authorization_sha=trusted_inference_authorization_sha)
    _validate_custody(admission,custody_path,trusted_custody_sha,release,summary,shot_rows)
    custody=_stdlib_read(custody_path,trusted_custody_sha)
    admission["custody_release_sha256"]=custody["release_sha256"]
    admission["custody_summary_sha256"]=custody["summary_sha256"]
    supervisor=_module("experiments/egitim/egt09/owned_supervisor.py","egt09_owned_supervisor")
    with supervisor.open_owned(admission,request,args,ROOT) as handle:
        yield handle

def _projection_snapshot(value):
    raw=json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    if len(raw)>262144:raise ValueError('projection input bound')
    def unique(items):
        result={}
        for key,item in items:
            if key in result:raise ValueError('duplicate')
            result[key]=item
        return result
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('constant')))

@contextlib.contextmanager
def open_owned_projection(request, *, acceptance_path, trusted_acceptance_sha,
                          trusted_inference_authorization_sha, scope, trusted_scope_sha,
                          trusted_projection_source_sha):
    """Owned projection worker only; no custody, verifier, export or score."""
    request=_projection_snapshot(request)
    scope=_projection_snapshot(scope)
    admission=admit(request,acceptance_path=acceptance_path,trusted_acceptance_sha=trusted_acceptance_sha,
                    trusted_inference_authorization_sha=trusted_inference_authorization_sha)
    _validate_projection_scope(admission,scope,trusted_scope_sha,trusted_acceptance_sha,trusted_projection_source_sha)
    args=dict(acceptance_path=acceptance_path,trusted_acceptance_sha=trusted_acceptance_sha,
              trusted_inference_authorization_sha=trusted_inference_authorization_sha,scope=scope,
              trusted_scope_sha=trusted_scope_sha,trusted_projection_source_sha=trusted_projection_source_sha)
    supervisor=_module('experiments/egitim/egt09/owned_supervisor.py','egt09_owned_supervisor')
    with supervisor.open_owned_projection(admission,admission['request'],args,ROOT) as owner:
        yield owner
