"""Build the single registered trainer; never runs train() or installs anything.

Caller must first validate EGT-02/03/04/06/18 evidence externally; the fingerprints
below are an acknowledgement, not independent proof of those gates.
"""
import math
import re

GATES = ("egt02", "egt03", "egt04", "egt06", "egt18")
HASH = re.compile(r"^[0-9a-f]{64}$")

def validate_gate_fingerprints(gates):
    if not isinstance(gates, dict) or set(gates) != set(GATES):
        raise ValueError("required gates absent")
    if any(not isinstance(v, str) or not HASH.fullmatch(v) for v in gates.values()):
        raise ValueError("invalid evidence fingerprint")

def build_trainer(model_directory, tokenizer, encoded_rows, output_dir, gates, encoded_dev_rows=None):
    validate_gate_fingerprints(gates)
    if not encoded_rows or len(encoded_rows) > 512:
        raise ValueError("invalid dataset size")
    from datasets import Dataset
    import torch
    from transformers import AutoModelForCausalLM
    from peft import LoraConfig, TaskType
    from trl import SFTConfig, SFTTrainer
    from harness import collate, validate_tokenizer
    validate_tokenizer(tokenizer)

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported(including_emulation=False):
        raise ValueError("native GPU BF16 required")
    if encoded_dev_rows is not None and (not encoded_dev_rows or len(encoded_dev_rows) > 64):
        raise ValueError("invalid dev size")
    for row in list(encoded_rows) + list(encoded_dev_rows or []):
        ids, mask, labels = row["input_ids"], row["attention_mask"], row["labels"]
        if not ids or len(ids) > 2048 or len(mask) != len(ids) or len(labels) != len(ids):
            raise ValueError("invalid encoded row")
        if any(x != 1 for x in mask) or labels[-1] != tokenizer.eos_token_id:
            raise ValueError("invalid labels")
        supervised = False
        for token, label in zip(ids, labels):
            if label != -100:
                supervised = True
                if label != token:
                    raise ValueError("label mismatch")
            elif supervised:
                raise ValueError("noncontiguous completion mask")
        if not supervised or labels[0] != -100:
            raise ValueError("missing completion-only mask")
    model = AutoModelForCausalLM.from_pretrained(
        model_directory, local_files_only=True, trust_remote_code=False,
        torch_dtype=torch.bfloat16, device_map={"": 0})
    model.config.use_cache = False
    for param in model.parameters():
        param.requires_grad_(False)
    targets = ["q_proj", "k_proj", "v_proj", "o_proj"]
    names = [name for name, _ in model.named_modules()]
    if any(not any(name.endswith("." + target) for name in names) for target in targets):
        raise ValueError("missing target modules")
    cfg = SFTConfig(
        output_dir=str(output_dir), num_train_epochs=1, max_steps=-1,
        per_device_train_batch_size=1, gradient_accumulation_steps=4,
        learning_rate=1e-4, optim="adamw_torch", weight_decay=0,
        lr_scheduler_type="linear", warmup_steps=min(10, math.ceil(len(encoded_rows)/4)),
        max_grad_norm=1.0, seed=3407, data_seed=3407,
        gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant":False},
        bf16=True, fp16=False, max_length=None, packing=False,
        dataset_kwargs={"skip_prepare_dataset":True}, remove_unused_columns=False,
        save_strategy="steps", save_steps=16, save_only_model=False,
        ignore_data_skip=False, dataloader_drop_last=False, report_to="none",
        push_to_hub=False, load_best_model_at_end=False,
        eval_strategy="epoch" if encoded_dev_rows else "no", prediction_loss_only=True)
    lora = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
                      target_modules=targets, bias="none", task_type=TaskType.CAUSAL_LM)
    trainer = SFTTrainer(model=model, args=cfg, peft_config=lora,
        train_dataset=Dataset.from_list(encoded_rows),
        eval_dataset=Dataset.from_list(encoded_dev_rows) if encoded_dev_rows else None,
        processing_class=tokenizer,
        data_collator=lambda rows: collate(rows, torch.tensor))
    for name, p in trainer.model.named_parameters():
        if p.requires_grad and "lora_" not in name:
            raise ValueError("unexpected trainable parameter")
    if not any(p.requires_grad for p in trainer.model.parameters()):
        raise ValueError("adapter not trainable")
    return trainer
