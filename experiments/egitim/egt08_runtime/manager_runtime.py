"""Manager-side binding of SingleRun, pinned supervisor, and verified receipts.

No model or GPU work on import. The operator must independently authenticate
and approve all capsules/gate evidence before invoking these APIs.
"""
import json
import importlib.util
import time
from pathlib import Path

DATASET = "40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42"
CHILD = "experiments/egitim/egt08_runtime/child.py"

class Runtime:
    def __init__(self, request_path, request_sha, envelope, safety, checkpoint_gate,
                 prod_bundle, shared_guard, checkpoint_verifier, fixtures, supervisor, single_run):
        self.request_path=Path(request_path); self.request_sha=request_sha
        self.envelope=envelope; self.safety=safety; self.checkpoint_gate=checkpoint_gate
        self.prod_bundle=prod_bundle; self.shared_guard=shared_guard
        self.checkpoint_verifier=checkpoint_verifier; self.fixtures=fixtures
        self.supervisor=supervisor; self.single_run=single_run
        if self.request_path.is_symlink() or not self.request_path.is_file() or self.checkpoint_gate.digest_file(self.request_path)!=request_sha:
            raise ValueError("request fingerprint")
        self.request=json.loads(self.request_path.read_text(),object_pairs_hook=envelope._unique)
        self.root=self.request_path.parent
        self.config=envelope.validate(self.request,self.root)
        self.phase=self.request["phase"]
        self.files=self.config["files"]; self.paths=self.config["paths"]

    def verify_authorization(self,run_id,gates,identity):
        if run_id!=self.config["run_id"] or gates!=self.config["gates"] or identity!=self.config["identity"]:
            raise ValueError("operator identity")
        self.prod_bundle.verify(self.paths["repo_root"],self.files["production_bundle"]["path"],
            self.files["production_bundle"]["sha256"],self.safety,
            self.files["shared_bundle"]["path"],self.files["shared_bundle"]["sha256"])
        self.checkpoint_gate.approved_capsule(self.files["capsule"]["path"],self.files["capsule"]["sha256"],run_id,identity,gates)
        manifest=self.shared_guard.inspect(self.files["manifest"]["path"],self.files["manifest"]["sha256"],"single_sft")
        if manifest["run_id"]!=run_id: raise ValueError("manifest run")
        auth=self.safety.check_authorization(self.files["authorization"]["path"],self.files["authorization"]["sha256"],run_id,self.phase)
        if self.safety.profile_digest(auth["profile"])!=identity["profile"]:
            raise ValueError("profile authorization binding")
        if "determinism" in auth["profile"]:
            spec=importlib.util.spec_from_file_location("egt08_manager_fit_gate",Path(__file__).with_name("fit_gate.py"))
            fit=importlib.util.module_from_spec(spec);spec.loader.exec_module(fit)
            lease=self.safety._read_json(self.files["lease"]["path"],self.files["lease"]["sha256"])
            fit.verify(manifest,gates,identity,auth["profile"],lease,self.paths["repo_root"],self.safety)
        self.safety.check_lease(self.files["lease"]["path"],self.files["lease"]["sha256"],run_id,
            self.files["manifest"]["sha256"],self.root,self.paths["model_root"],
            self.config["phase_seconds"],self.config["predicted_bytes"])

    def verify_dataset(self,identity):
        rows=list(self.fixtures.records())
        if identity["dataset"]!=DATASET or self.fixtures.validate(rows)!=DATASET:
            raise ValueError("fixture manifest mismatch")
        return (sum(r["split"]=="train" for r in rows),sum(r["split"]=="dev" for r in rows))

    def _checkpoint(self,path,identity,run_id,step):
        path=Path(path)
        if step not in (16,32) or path.parent!=Path(self.paths["checkpoint_root"]) or path.name!="checkpoint-"+str(step):
            raise ValueError("checkpoint path")
        item={"run_id":run_id,"step":step,"manifest_sha256":self.checkpoint_gate.digest_file(path/"manifest.json"),
              "dataset_sha256":identity["dataset"],"sampler_sha256":self.checkpoint_gate.digest_file(path/"sampler.json"),
              "rng_sha256":self.checkpoint_gate.digest_file(path/"rng_state.pth"),"kind":"sft"}
        auth_file=self.files["authorization"]
        pinned=self.safety._read_json(auth_file["path"],auth_file["sha256"])
        if not isinstance(pinned,dict) or type(pinned.get("issued_ns")) is not int or pinned["issued_ns"]>time.time_ns():
            raise ValueError("checkpoint authorization")
        # Completion may happen after admission TTL. Recheck immutable approval at
        # its issue time rather than treating an expired capsule as a new launch.
        auth=self.safety.check_authorization(auth_file["path"],auth_file["sha256"],run_id,self.phase,now_ns=pinned["issued_ns"])
        if self.safety.profile_digest(auth["profile"])!=identity["profile"]: raise ValueError("checkpoint profile")
        self.checkpoint_gate.verify_full_checkpoint(path,item,identity,self.checkpoint_verifier,
                                                     profile_bound="determinism" in auth["profile"])
        expected=[r["id"] for r in self.fixtures.records() if r["split"]=="train"]
        if json.loads((path/"sampler.json").read_text())["order"]!=expected:
            raise ValueError("checkpoint sample order")
        return item

    def verify_checkpoint(self,item,identity):
        expected=self._checkpoint(Path(self.paths["checkpoint_root"])/("checkpoint-"+str(item["step"])),
                                  identity,self.config["run_id"],item["step"])
        if item!=expected: raise ValueError("checkpoint fingerprint mismatch")

    def verify_interruption(self,witness,run_id,identity,start_request_sha):
        if self.phase!="resume" or not isinstance(witness,dict) or set(witness)!={"path","sha256"}:
            raise ValueError("separate resume witness required")
        path=Path(witness["path"])
        if not path.is_absolute() or path.is_symlink() or path.resolve()!=path or path.parent!=self.root or not path.is_file() or path.stat().st_size>65536:
            raise ValueError("unsafe witness")
        if self.checkpoint_gate.digest_file(path)!=witness["sha256"]:
            raise ValueError("witness fingerprint")
        data=json.loads(path.read_text(),object_pairs_hook=self.envelope._unique)
        fields={"schema","run_id","reason","issued_ns","expires_ns","approved",
                "profile_sha256","lease_sha256","supervisor_sha256","checkpoint_manifest_sha256"}
        if not isinstance(data,dict) or set(data)!=fields or data["schema"]!=1 or data["run_id"]!=run_id or data["approved"] is not True:
            raise ValueError("witness scope")
        if data["reason"] not in ("watchdog_timeout","runtime_preempted","transport_lost"):
            raise ValueError("unapproved environmental classification")
        now=time.time_ns()
        if type(data["issued_ns"]) is not int or type(data["expires_ns"]) is not int or not data["issued_ns"]<=now<=data["expires_ns"] or not 0<data["expires_ns"]-data["issued_ns"]<=300_000_000_000:
            raise ValueError("stale witness")
        if data["profile_sha256"]!=identity["profile"] or data["lease_sha256"]!=self.files["lease"]["sha256"]:
            raise ValueError("witness identity")
        auth=self.safety.check_authorization(self.files["authorization"]["path"],self.files["authorization"]["sha256"],run_id,"resume")
        if self.safety.profile_digest(auth["profile"])!=identity["profile"]:
            raise ValueError("resume profile identity")
        status_path=self.root/(run_id+".start.supervisor-result.json")
        if self.checkpoint_gate.digest_file(status_path)!=data["supervisor_sha256"]:
            raise ValueError("supervisor witness mismatch")
        status=json.loads(status_path.read_text(),object_pairs_hook=self.envelope._unique)
        status_fields={"schema","run_id","phase","outcome","reaped","returncode","lease_sha256","request_sha256"}
        if not isinstance(status,dict) or set(status)!=status_fields or status["schema"]!=1 or status["run_id"]!=run_id or status["phase"]!="start" or status["reaped"] is not True or type(status["returncode"]) is not int or status["returncode"]==0 or status["lease_sha256"]!=data["lease_sha256"] or status["request_sha256"]!=start_request_sha:
            raise ValueError("owned worker not proven stopped")
        if status["outcome"] not in ("failure","watchdog_timeout") or (data["reason"]=="watchdog_timeout" and status["outcome"]!="watchdog_timeout"):
            raise ValueError("supervisor outcome mismatch")
        checkpoint_root=Path(self.paths["checkpoint_root"])
        if (checkpoint_root/"checkpoint-32").exists() or (checkpoint_root/"checkpoint-32").is_symlink():
            raise ValueError("later completed checkpoint exists")
        checkpoint=checkpoint_root/"checkpoint-16"
        if self.request["resume"]!=str(checkpoint): raise ValueError("resume request checkpoint")
        item=self._checkpoint(checkpoint,identity,run_id,16)
        if item["manifest_sha256"]!=data["checkpoint_manifest_sha256"]:
            raise ValueError("witness checkpoint mismatch")
        return item

    def execute_owned_phase(self,run_id,identity,checkpoint):
        self.verify_authorization(run_id,self.config["gates"],identity)
        if checkpoint is None:
            if self.phase!="start" or self.request["resume"] is not None: raise ValueError("start request")
        else:
            self.verify_checkpoint(checkpoint,identity)
            expected=Path(self.paths["checkpoint_root"])/"checkpoint-16"
            if self.phase!="resume" or checkpoint["step"]!=16 or self.request["resume"]!=str(expected):
                raise ValueError("explicit same-run resume required")
        manifest=json.loads(Path(self.files["production_bundle"]["path"]).read_text())
        worker=Path(self.paths["repo_root"])/CHILD
        worker_sha=manifest["files"][CHILD]
        def verify_bundles():
            self.prod_bundle.verify(self.paths["repo_root"],self.files["production_bundle"]["path"],
                self.files["production_bundle"]["sha256"],self.safety,
                self.files["shared_bundle"]["path"],self.files["shared_bundle"]["sha256"])
        def verify_capsule():
            self.verify_authorization(run_id,self.config["gates"],identity)
        def verify_receipt(receipt,request):
            step=32 if receipt.get("status")=="complete" else 16
            self._checkpoint(receipt["checkpoint"],identity,run_id,step)
        receipt=self.supervisor.launch(phase=self.phase,run_id=run_id,root=self.root,
            model_dir=self.paths["model_root"],lease_path=self.files["lease"]["path"],
            lease_sha=self.files["lease"]["sha256"],manifest_sha=self.files["manifest"]["sha256"],
            authorization_path=self.files["authorization"]["path"],authorization_sha=self.files["authorization"]["sha256"],
            phase_seconds=self.config["phase_seconds"],predicted_bytes=self.config["predicted_bytes"],
            worker_path=worker,worker_sha=worker_sha,request_path=self.request_path,request_sha=self.request_sha,
            safety=self.safety,verify_bundles=verify_bundles,verify_capsule=verify_capsule,verify_receipt=verify_receipt)
        step=32 if receipt.get("status")=="complete" else 16
        auth=self.safety._read_json(self.files["authorization"]["path"],self.files["authorization"]["sha256"])
        if self.safety.profile_digest(auth["profile"])!=identity["profile"]: raise ValueError("terminal profile")
        alternate="determinism" in auth["profile"]
        return self.envelope.receipt_to_single_run(receipt,run_id,
            lambda path:self._checkpoint(path,identity,run_id,step),self.single_run.EnvironmentalInterruption,
            **({"profile_sha":identity["profile"],"fit_sha":self.config["gates"]["egt17"],
                 "authorization_sha":self.files["authorization"]["sha256"]} if alternate else {}))

def start(run_root, run_id, gates, identity, runtime, single_run):
    if runtime.phase!="start": raise ValueError("start approval required")
    if Path(run_root)!=Path(runtime.paths["runtime_root"])/"sft-ledger": raise ValueError("ledger root")
    run=single_run.SingleRun(run_root,run_id)
    run.begin(gates,identity,runtime)
    return run.execute(runtime)

def resume(run_root, run_id, runtime, single_run):
    if runtime.phase!="resume": raise ValueError("separate resume approval required")
    if Path(run_root)!=Path(runtime.paths["runtime_root"])/"sft-ledger": raise ValueError("ledger root")
    return single_run.SingleRun(run_root,run_id).execute(runtime)

def authorize_resume(run_root, run_id, runtime, witness, single_run):
    if runtime.phase!="resume": raise ValueError("separate resume approval required")
    if Path(run_root)!=Path(runtime.paths["runtime_root"])/"sft-ledger": raise ValueError("ledger root")
    return single_run.SingleRun(run_root,run_id).accept_interruption(witness,runtime)
