"""Isolated synthetic CPU diagnostic. No model downloads or GPU."""
import hashlib
import json
import os
import pickle
import random
import subprocess
import sys
import tempfile
from pathlib import Path
import numpy as np
import torch
from peft import LoraConfig, get_peft_model
from transformers import Trainer, TrainerCallback, TrainingArguments
import preflight
import synthetic_snapshot
from synthetic_builder import collate_with_ids, record_consumed

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

class Tiny(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.linear = torch.nn.Linear(1, 1, bias=False)
        with torch.no_grad(): self.linear.weight.fill_(0.5)
    def forward(self, input_ids, labels, **kwargs):
        logits = self.linear(input_ids.float().unsqueeze(-1)).squeeze(-1)
        return {"loss": ((logits-labels.float())**2).mean(), "logits": logits}

class Halt(TrainerCallback):
    def on_step_end(self, args, state, control, **kwargs):
        if state.global_step == 2:
            control.should_save = True
            control.should_training_stop = True
        return control

def child(mode, root, diagnostic=False):
    root = Path(root)
    ids = [f"egtsyn-{i:02}" for i in range(15)]
    rows = [{"input_ids":[i+1], "labels":[i+1], "metadata":{"synthetic_id":ids[i]}} for i in range(15)]
    seen, observations = [], {}
    identity = {"run":"cpu-process", "dataset":synthetic_snapshot.dataset_hash(4),
                "model":"a"*64, "tokenizer":"b"*64, "environment":"c"*64, "code":"d"*64}
    if os.environ.get("EGT07_CPU_DETERMINISTIC_TEST") == "1": identity["profile"] = "e"*64
    checkpoint = root / "published-2"
    if mode == "resume":
        info = synthetic_snapshot.verify_resume(checkpoint, identity, 4)
        require((info["global_step"], info["next_index"]) == (2, 8), "checkpoint cursor")
    def collate(values):
        def inner(v):
            return {"input_ids":torch.tensor([x["input_ids"] for x in v]),
                    "labels":torch.tensor([x["labels"] for x in v])}
        return collate_with_ids(values, inner)
    def snapshot(model, optimizer, scheduler):
        params = {n:p.detach() for n,p in model.named_parameters() if p.requires_grad}
        training = model.training
        model.eval()
        with torch.no_grad():
            logits = model(input_ids=torch.tensor([[1]]), labels=torch.tensor([[1]]))["logits"]
        model.train(training)
        return {"adapter":preflight._digest(params,torch),
                "optimizer":preflight._digest(optimizer.state_dict(),torch),
                "scheduler":preflight._digest(scheduler.state_dict(),torch),
                "torch_rng":hashlib.sha256(torch.get_rng_state().numpy().tobytes()).hexdigest(),
                "python_rng":hashlib.sha256(pickle.dumps(random.getstate())).hexdigest(),
                "numpy_rng":hashlib.sha256(pickle.dumps(np.random.get_state())).hexdigest(),
                "logits":preflight._digest(logits,torch)}
    class Observe(TrainerCallback):
        def on_step_end(self, args, state, control, **kw):
            if state.global_step == 2:
                observations["step2"] = snapshot(kw["model"],kw["optimizer"],kw["lr_scheduler"])
            return control
        def on_step_begin(self, args, state, control, **kw):
            if mode == "resume" and state.global_step == 2:
                observations["restore"] = snapshot(kw["model"],kw["optimizer"],kw["lr_scheduler"])
            return control
    class Ordered(Trainer):
        def _get_train_sampler(self, train_dataset=None):
            return torch.utils.data.SequentialSampler(self.train_dataset if train_dataset is None else train_dataset)
        def training_step(self, model, inputs, num_items_in_batch=None):
            return super().training_step(model, record_consumed(inputs,seen), num_items_in_batch)
    args = TrainingArguments(output_dir=str(root/mode),use_cpu=True,num_train_epochs=1,
        max_steps=-1,per_device_train_batch_size=1,gradient_accumulation_steps=4,
        learning_rate=1e-4,warmup_steps=4,save_strategy="steps",save_steps=2,
        save_total_limit=2,remove_unused_columns=False,dataloader_drop_last=False,
        ignore_data_skip=False,report_to="none",disable_tqdm=True,seed=3407,data_seed=3407)
    torch.manual_seed(3407)
    model = get_peft_model(Tiny(),LoraConfig(r=2,lora_alpha=4,target_modules=["linear"],lora_dropout=0.05))
    trainer = Ordered(model=model,args=args,train_dataset=rows,data_collator=collate,
                      callbacks=[Observe()]+([Halt()] if mode=="split" else []))
    diagnostics = preflight.install_diagnostics(trainer, mode, seen, torch, lambda: None) if diagnostic else None
    trainer.train(resume_from_checkpoint=str(checkpoint) if mode=="resume" else None)
    require(trainer.state.max_steps==4, "schedule")
    require(trainer.state.global_step==(2 if mode=="split" else 4), "step")
    observations["end"]=snapshot(trainer.model,trainer.optimizer,trainer.lr_scheduler)
    if mode=="split":
        synthetic_snapshot.publish(root/mode/"checkpoint-2",checkpoint,identity,4,2)
        synthetic_snapshot.verify_resume(checkpoint,identity,4)
        if "profile" in identity:
            try: synthetic_snapshot.verify_resume(checkpoint,{k:v for k,v in identity.items() if k!="profile"},4)
            except ValueError: pass
            else: raise ValueError("cross-profile checkpoint accepted")
        if diagnostic:
            class HashGuard:
                @staticmethod
                def sha_file(path): return hashlib.sha256(path.read_bytes()).hexdigest()
            diagnostics["published"] = preflight.diagnostic_publication(synthetic_snapshot,checkpoint,identity,HashGuard)
    if diagnostic:
        phase = "split_first" if mode == "split" else "resume" if mode == "resume" else "continuous"
        mock = {"run_id":"cpu", "phase":phase, "manifest_sha256":"a"*64,
                "lease_sha256":"b"*64, "bundle_sha256":"c"*64, "profile_sha256":"d"*64}
        if phase == "split_first": mock["checkpoint_manifest_sha256"] = diagnostics["published"]["manifest_sha256"]
        checkpoint_hash = mock.get("checkpoint_manifest_sha256")
        prior_hash = None
        if phase == "resume":
            checkpoint_hash = hashlib.sha256((checkpoint / "manifest.json").read_bytes()).hexdigest()
            prior_hash = "f" * 64
        envelope = preflight.diagnostic_envelope(mock,diagnostics,prior_hash,checkpoint_hash)
        require(preflight.verify_diagnostics(mock,envelope,prior_hash,checkpoint_hash),"diagnostic envelope")
        broken = dict(envelope); broken["result_sha256"] = "0"*64
        try: preflight.verify_diagnostics(mock,broken,prior_hash,checkpoint_hash)
        except ValueError: pass
        else: raise ValueError("bad envelope accepted")
    print("CPU_RECEIPT="+json.dumps({"pid":os.getpid(),"seen":seen,"states":observations,"diagnostics":diagnostics},sort_keys=True))

def main():
    if len(sys.argv)==5 and sys.argv[1]=="--child":
        if os.environ.get("EGT07_CPU_DETERMINISTIC_TEST") == "1":
            selected={"determinism":"cuda-deterministic-math-v1"}
            with preflight._deterministic_context(torch,selected):
                preflight._verify_deterministic_context(torch,selected)
                child(sys.argv[2],sys.argv[3],sys.argv[4]=="on")
                preflight._verify_deterministic_context(torch,selected)
        else:
            child(sys.argv[2],sys.argv[3],sys.argv[4]=="on")
        return
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        def run(mode, diagnostic=False, directory=None):
            target = directory or root
            p=subprocess.run([sys.executable,"-B",__file__,"--child",mode,str(target),"on" if diagnostic else "off"],
                             capture_output=True,text=True,timeout=120,check=True)
            rows=[line[12:] for line in p.stdout.splitlines() if line.startswith("CPU_RECEIPT=")]
            require(len(rows)==1,"receipt")
            return json.loads(rows[0])
        expected=synthetic_snapshot.stream_order(4)
        first=run("continuous-a"); second=run("continuous-b")
        require(first["pid"]!=second["pid"],"baseline process identities")
        require(first["seen"]==expected and second["seen"]==expected,"baseline order")
        require(first["states"]==second["states"],"baseline state divergence; stop")
        split=run("split")
        require(split["pid"] not in (first["pid"],second["pid"]),"split process identity")
        require(split["seen"]==expected[:8],"split order")
        require(split["states"]["step2"]==first["states"]["step2"],"step2 mismatch")
        resumed=run("resume")
        require(resumed["pid"] not in (first["pid"],second["pid"],split["pid"]),"resume process identity")
        require(resumed["states"]["restore"]==split["states"]["step2"],"restore state mismatch")
        require(resumed["seen"]==expected[8:] and split["seen"]+resumed["seen"]==expected,"resume order")
        require(resumed["states"]["end"]==first["states"]["end"],"final state mismatch")
        extra=root/"observer-on"; extra.mkdir()
        observed=run("continuous-a",True,extra)
        require(observed["seen"]==first["seen"] and observed["states"]==first["states"],"observer changed run")
        require(observed["diagnostics"]["first_backward"]["microbatches"]==1,"first microbatch")
        observed_split=run("split",True,extra)
        observed_resume=run("resume",True,extra)
        require(observed_split["seen"]==split["seen"] and observed_split["states"]==split["states"],"observer changed split")
        require(observed_resume["seen"]==resumed["seen"] and observed_resume["states"]==resumed["states"],"observer changed resume")
        for key in ("adapter","optimizer","scheduler","torch_rng","python_rng","numpy_rng"):
            require(observed_split["diagnostics"]["step2"][key]==observed_resume["diagnostics"]["restore_pre_forward"][key],"restore diagnostic mismatch")
        require(observed["diagnostics"]["run_start"]["cuda_rng"] is None,"CPU initialized CUDA")
        print("fresh CPU processes and observer equivalence passed")

if __name__=="__main__": main()
