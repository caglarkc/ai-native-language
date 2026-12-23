"""EGT-08 worker core. Caller must run inside the reviewed owned watchdog process.

Guard authenticates capsule, profile, EGT-02/07/17, source bundles and live lease;
this function does not supply those proofs. No work happens on import.
"""
from pathlib import Path
from types import MethodType

def run(*, guard, builder, bridge, callback_type, sequential_sampler, tokenizer,
        train_rows, dev_rows, model_directory, output_dir, checkpoint_root,
        identity, gates, run_id, resume=None, deterministic=False):
    guard.verify_before_worker(run_id, identity, gates, model_directory, output_dir)
    if len(train_rows) != 128 or len(dev_rows) != 16:
        raise ValueError("exact dataset required")
    order = [r["metadata"]["fixture_id"] for r in train_rows]
    if len(set(order)) != 128 or any(r["metadata"]["split"] != "train" for r in train_rows):
        raise ValueError("train order")
    if any(r["metadata"]["split"] != "dev" for r in dev_rows):
        raise ValueError("dev split")
    dev_order = [r["metadata"]["fixture_id"] for r in dev_rows]
    if len(set(dev_order)) != 16 or set(order) & set(dev_order):
        raise ValueError("dev identity")
    if type(deterministic) is not bool: raise ValueError("deterministic setting")
    seen = []
    prior = []
    if resume is not None:
        info = guard.verify_resume_checkpoint(resume, run_id, identity, order)
        if info["step"] != 16 or info["order_prefix"] != order[:64]:
            raise ValueError("resume checkpoint identity or cursor")
        prior = list(info["order_prefix"])
    # The EGT-04 builder revalidates every encoded row and freezes the BF16 base.
    trainer = builder.build_trainer(model_directory, tokenizer, train_rows, output_dir,
        {k:gates[k] for k in ("egt02", "egt03", "egt04", "egt06", "egt18")}, dev_rows,
        **({"deterministic":True} if deterministic else {}))
    guard.check_live_resources()
    trainer._get_train_sampler = MethodType(lambda self, train_dataset=None:
        sequential_sampler(self.train_dataset if train_dataset is None else train_dataset), trainer)
    original_collator = trainer.data_collator
    approved = {row["metadata"]["fixture_id"]: row for row in train_rows + dev_rows}
    def collator(rows):
        # Training and epoch evaluation share this collator. Reject altered or
        # unknown rows, but record only the actual train stream for checkpoints.
        batch_splits = set()
        batch_train = []
        for row in rows:
            try:
                meta = row["metadata"]
                ident = meta["fixture_id"]
                split = meta["split"]
                if split not in ("train", "dev") or ident not in approved or row != approved[ident]:
                    raise ValueError("unknown or altered collator row")
            except (KeyError, TypeError):
                raise ValueError("invalid collator row") from None
            batch_splits.add(split)
            if split == "train":
                batch_train.append(ident)
        if not rows or len(batch_splits) != 1:
            raise ValueError("empty or mixed collator batch")
        result = original_collator(rows)
        if not isinstance(result, dict) or "_egtrun_ids" in result:
            raise ValueError("invalid collator output")
        if batch_train:
            result["_egtrun_ids"] = batch_train
        return result
    trainer.data_collator = collator
    original_training_step = trainer.training_step
    def training_step(self, model, inputs, *args, **kwargs):
        # A loader can collate ahead; count only batches entering training_step.
        inputs = dict(inputs)
        ids = inputs.pop("_egtrun_ids", None)
        if not isinstance(ids, list) or len(ids) != 1 or any(i not in order for i in ids):
            raise ValueError("missing consumed train ID")
        result = original_training_step(model, inputs, *args, **kwargs)
        seen.extend(ids)
        return result
    trainer.training_step = MethodType(training_step, trainer)
    published = {}
    root = Path(checkpoint_root)
    class Publisher(callback_type):
        def on_step_begin(self, args, state, control, **kwargs):
            guard.check_live_resources()
            return control
        def on_pre_optimizer_step(self, args, state, control, **kwargs):
            guard.check_live_resources()
            return control
        def on_step_end(self, args, state, control, **kwargs):
            guard.check_live_resources()
            return control
        def on_save(self, args, state, control, **kwargs):
            step = state.global_step
            if step not in (16, 32) or step in published:
                raise ValueError("unexpected checkpoint step")
            observed = prior + seen
            if observed != order[:step*4]:
                raise ValueError("actual sampler order mismatch")
            guard.check_resources_before_save(step)
            sampler = {"schema":1, "dataset_sha256":identity["dataset"], "seed":3407,
                       "epoch":0, "order":order, "next_index":step*4}
            destination = root / ("checkpoint-" + str(step))
            checkpoint_identity={"run":run_id, **{k:identity[k] for k in ("dataset", "model", "tokenizer", "environment", "code")}}
            if deterministic: checkpoint_identity["profile"]=identity["profile"]
            bridge.publish(Path(args.output_dir) / ("checkpoint-" + str(step)), destination,
                           checkpoint_identity, sampler)
            published[step] = str(destination)
            return control
    trainer.add_callback(Publisher())
    # BF16, one epoch, accumulation 4, 16-step save and no best-model selection
    # are configured by the pinned EGT-04 builder and checked before training.
    args = trainer.args
    if (args.num_train_epochs != 1 or args.gradient_accumulation_steps != 4 or
        args.per_device_train_batch_size != 1 or args.save_steps != 16 or
        args.save_only_model or args.load_best_model_at_end or not args.bf16 or args.fp16):
        raise ValueError("trainer recipe mismatch")
    trainer.train(resume_from_checkpoint=resume)
    guard.check_live_resources()
    if trainer.state.global_step != 32 or trainer.state.max_steps != 32 or prior + seen != order:
        raise ValueError("incomplete run or sampler mismatch")
    if 32 not in published or (resume is None and 16 not in published):
        raise ValueError("full checkpoints missing")
    guard.verify_final_checkpoint(published[32], run_id, identity, order)
    return {"status":"complete", "global_step":32, "final_checkpoint":published[32]}
