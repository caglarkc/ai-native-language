"""Construct an authorized synthetic BF16 Trainer; this module never starts training.

It does not yet implement interruption, restart, checkpoint parity, run journal,
or actual throughput capture. EGT-07 remains blocked until those are proven.
"""
import importlib.util
from pathlib import Path

def module_from(relative, name):
    path = Path(__file__).resolve().parent / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def synthetic_rows(updates):
    if type(updates) is not int or not 2 <= updates <= 8:
        raise ValueError("preflight requires 2-8 updates")
    # One partial accumulation group; 1664 prompt + 384 completion tokens.
    ids = [1] + [1082] * 1663 + [1616] * 383 + [2]
    labels = [-100] * 1664 + ids[1664:]
    rows = []
    for index in range(updates * 4 - 1):
        rows.append({"input_ids":ids.copy(), "attention_mask":[1] * 2048,
                     "labels":labels.copy(), "metadata":{"synthetic_id":f"egtsyn-{index:02}"}})
    return rows

def collate_with_ids(values, collate):
    batch = collate(values)
    if "_egtsyn_ids" in batch:
        raise ValueError("reserved synthetic metadata")
    ids = [v["metadata"]["synthetic_id"] for v in values]
    if not ids or any(not isinstance(i, str) for i in ids):
        raise ValueError("invalid synthetic IDs")
    batch["_egtsyn_ids"] = ids
    return batch


def record_consumed(inputs, seen):
    # Metadata travels through loader lookahead, but never reaches the model.
    inputs = dict(inputs)
    ids = inputs.pop("_egtsyn_ids", None)
    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) for i in ids):
        raise ValueError("missing synthetic consumed IDs")
    seen.extend(ids)
    return inputs


def build(manifest_path, manifest_sha256, model_dir, lock_path, output_dir, updates, previous_probe=None, stop_after=None, resource_check=None, deterministic=False):
    # Explicit operator call only. Fingerprints do not authenticate evidence.
    rows = synthetic_rows(updates)
    if Path(output_dir).exists() or Path(output_dir).is_symlink():
        raise ValueError("synthetic output directory already exists")
    guard = module_from("guard.py", "egt05_guard")
    guard.inspect(manifest_path, manifest_sha256, "synthetic_preflight")
    guard.verify_profile_and_model(model_dir, lock_path)
    import torch
    from datasets import Dataset
    from transformers import AutoModelForCausalLM, TrainerCallback, set_seed
    from peft import LoraConfig, TaskType
    from trl import SFTConfig, SFTTrainer
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported(including_emulation=False):
        raise ValueError("native GPU BF16 required")
    harness = module_from("../egt04_05/harness.py", "egt04_harness")
    tokenizer = harness.load_tokenizer(model_dir)
    if resource_check is None:
        raise ValueError('resource watchdog required')
    if stop_after not in (None, 2):
        raise ValueError('invalid interruption point')
    probe = module_from("gradient_probe.py", "egt05_gradient_probe").make_callback(previous_probe, warmup_steps=min(10, updates), total_steps=updates)
    seen = []
    class ResourceGuard(TrainerCallback):
        def on_step_begin(self, args, state, control, **kwargs):
            resource_check()
            return control
        def on_pre_optimizer_step(self, args, state, control, **kwargs):
            resource_check()
            return control
    class StopAfterTwo(TrainerCallback):
        def on_step_end(self, args, state, control, **kwargs):
            if stop_after == 2 and state.global_step == 2:
                control.should_save = True
                control.should_training_stop = True
            return control
    def record_batch(values):
        return collate_with_ids(values, lambda batch: harness.collate(batch, torch.tensor))
    set_seed(3407)

    class OrderedSFTTrainer(SFTTrainer):
        def training_step(self, model, inputs, num_items_in_batch=None):
            inputs = record_consumed(inputs, seen)
            return super().training_step(model, inputs, num_items_in_batch)

        def _get_train_sampler(self, train_dataset=None):
            ds = self.train_dataset if train_dataset is None else train_dataset
            return torch.utils.data.SequentialSampler(ds)

    if type(deterministic) is not bool:
        raise ValueError("deterministic setting")
    model = AutoModelForCausalLM.from_pretrained(model_dir, local_files_only=True,
        trust_remote_code=False, torch_dtype=torch.bfloat16, device_map={"": 0},
        **({"attn_implementation":"sdpa"} if deterministic else {}))
    if deterministic and (model.config.model_type != "mistral" or
                          model.config._attn_implementation != "sdpa" or
                          type(model).__name__ != "MistralForCausalLM"):
        raise ValueError("unexpected Mistral attention implementation")
    model.config.use_cache = False
    for parameter in model.parameters(): parameter.requires_grad_(False)
    targets = ["q_proj", "k_proj", "v_proj", "o_proj"]
    names = [name for name, _ in model.named_modules()]
    if any(not any(name.endswith("." + target) for name in names) for target in targets):
        raise ValueError("missing target modules")
    args = SFTConfig(output_dir=str(output_dir), num_train_epochs=1, max_steps=-1,
        per_device_train_batch_size=1, gradient_accumulation_steps=4, learning_rate=1e-4,
        optim="adamw_torch", weight_decay=0, lr_scheduler_type="linear",
        warmup_steps=min(10, updates), max_grad_norm=1.0, seed=3407, data_seed=3407,
        gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant":False},
        bf16=True, fp16=False, max_length=None, packing=False,
        dataset_kwargs={"skip_prepare_dataset":True}, remove_unused_columns=False,
        save_strategy="steps", save_steps=2, save_total_limit=2, save_only_model=False,
        ignore_data_skip=False, dataloader_drop_last=False, report_to="none",
        push_to_hub=False, load_best_model_at_end=False)
    lora = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules=targets,
                      bias="none", task_type=TaskType.CAUSAL_LM)
    trainer = OrderedSFTTrainer(model=model, args=args, peft_config=lora,
        train_dataset=Dataset.from_list(rows), processing_class=tokenizer,
        data_collator=record_batch, callbacks=[ResourceGuard(), probe, StopAfterTwo()])
    for name, parameter in trainer.model.named_parameters():
        if parameter.requires_grad and "lora_" not in name:
            raise ValueError("unexpected trainable parameter")
    if not any(p.requires_grad for p in trainer.model.parameters()):
        raise ValueError("no trainable adapter")
    order = [row["metadata"]["synthetic_id"] for row in rows]
    return trainer, probe, order, seen
