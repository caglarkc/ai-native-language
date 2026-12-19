"""Pinned CPU Trainer reproducer; no model download, CUDA, or private data."""
import tempfile
import hashlib
import pickle
import random
import numpy as np
import preflight
import unittest
from pathlib import Path
import torch
from transformers import Trainer, TrainerCallback, TrainingArguments
from peft import LoraConfig, get_peft_model
import synthetic_snapshot
from synthetic_builder import collate_with_ids, record_consumed

class ToyModel(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.linear = torch.nn.Linear(1, 1, bias=False)
        with torch.no_grad():
            self.linear.weight.fill_(0.5)
    def forward(self, input_ids, labels, **kwargs):
        predicted = self.linear(input_ids.float().unsqueeze(-1)).squeeze(-1)
        return {"loss": ((predicted - labels.float()) ** 2).mean()}

class StopAtTwo(TrainerCallback):
    def on_step_end(self, args, state, control, **kwargs):
        if state.global_step == 2:
            control.should_save = True
            control.should_training_stop = True
        return control

class StreamTests(unittest.TestCase):
    def test_actual_trainer_prefetch_and_resume(self):
        rows = [{"input_ids": [i+1], "labels": [i+1],
                 "metadata": {"synthetic_id": f"egtsyn-{i:02}"}} for i in range(15)]
        expected = [r["metadata"]["synthetic_id"] for r in rows]

        def run(root, stop=False, resume=None):
            prefetched, consumed, observations = [], [], {}
            def snapshot(model, optimizer, lr_scheduler):
                adapters = {n:p.detach() for n,p in model.named_parameters() if p.requires_grad}
                return {
                    "adapter": preflight._digest(adapters, torch),
                    "optimizer": preflight._digest(optimizer.state_dict(), torch),
                    "scheduler": preflight._digest(lr_scheduler.state_dict(), torch),
                    "torch_rng": hashlib.sha256(torch.get_rng_state().numpy().tobytes()).hexdigest(),
                    "python_rng": hashlib.sha256(pickle.dumps(random.getstate())).hexdigest(),
                    "numpy_rng": hashlib.sha256(pickle.dumps(np.random.get_state())).hexdigest(),
                }
            class Observe(TrainerCallback):
                def on_step_end(self, args, state, control, **kwargs):
                    if state.global_step == 2:
                        observations["step2_before_save"] = snapshot(kwargs["model"], kwargs["optimizer"], kwargs["lr_scheduler"])
                    return control
                def on_step_begin(self, args, state, control, **kwargs):
                    if resume is not None and state.global_step == 2:
                        observations["resume_before_step"] = snapshot(kwargs["model"], kwargs["optimizer"], kwargs["lr_scheduler"])
                    return control
            def base(values):
                prefetched.extend(v["metadata"]["synthetic_id"] for v in values)
                return {"input_ids": torch.tensor([v["input_ids"] for v in values]),
                        "labels": torch.tensor([v["labels"] for v in values])}
            def collate(values):
                return collate_with_ids(values, base)
            class Ordered(Trainer):
                def _get_train_sampler(self, train_dataset=None):
                    return torch.utils.data.SequentialSampler(self.train_dataset if train_dataset is None else train_dataset)
                def training_step(self, model, inputs, num_items_in_batch=None):
                    return super().training_step(model, record_consumed(inputs, consumed), num_items_in_batch)
            args = TrainingArguments(output_dir=str(root), use_cpu=True,
                num_train_epochs=1, max_steps=-1, per_device_train_batch_size=1,
                gradient_accumulation_steps=4, learning_rate=1e-4, warmup_steps=4,
                save_strategy="steps", save_steps=2, save_total_limit=2,
                remove_unused_columns=False, dataloader_drop_last=False,
                ignore_data_skip=False, report_to="none", disable_tqdm=True,
                seed=3407, data_seed=3407)
            torch.manual_seed(3407)
            model = get_peft_model(ToyModel(), LoraConfig(r=2, lora_alpha=4, target_modules=["linear"], lora_dropout=0.05))
            trainer = Ordered(model=model, args=args, train_dataset=rows,
                              data_collator=collate, callbacks=[Observe()] + ([StopAtTwo()] if stop else []))
            trainer.train(resume_from_checkpoint=str(resume) if resume else None)
            observations["end"] = snapshot(trainer.model, trainer.optimizer, trainer.lr_scheduler)
            return prefetched, consumed, trainer.state.global_step, trainer.state.max_steps, trainer, observations
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prefetched, first, step, maximum, split, split_observations = run(root / "split", stop=True)
            self.assertEqual((step, maximum), (2, 4))
            self.assertEqual(first, expected[:8])
            self.assertEqual(prefetched, expected[:9])  # old collator bookkeeping
            self.assertTrue(split.optimizer.state_dict()["state"])
            source = root / "split/checkpoint-2"
            required = {"adapter_model.safetensors", "adapter_config.json", "optimizer.pt",
                        "scheduler.pt", "trainer_state.json", "rng_state.pth"}
            self.assertTrue(all((source / name).is_file() for name in required))
            identity = {"run":"cpu-repro", "dataset":synthetic_snapshot.dataset_hash(4),
                        "model":"a"*64, "tokenizer":"b"*64, "environment":"c"*64, "code":"d"*64}
            published = root / "published-2"
            synthetic_snapshot.publish(source, published, identity, 4, 2)
            info = synthetic_snapshot.verify_resume(published, identity, 4)
            self.assertEqual((info["global_step"], info["next_index"]), (2, 8))
            _, continuous, step, maximum, continuous_trainer, continuous_observations = run(root / "continuous")
            self.assertEqual((step, maximum), (4, 4))
            self.assertEqual(continuous, expected)
            _, resumed, step, maximum, resumed_trainer, resume_observations = run(root / "resumed", resume=published)
            self.assertEqual((step, maximum), (4, 4))
            self.assertEqual(resumed, expected[8:])
            self.assertEqual(first + resumed, continuous)
            continuous_lora = {n:p.detach().clone() for n,p in continuous_trainer.model.named_parameters() if p.requires_grad}
            resumed_lora = {n:p.detach().clone() for n,p in resumed_trainer.model.named_parameters() if p.requires_grad}
            self.assertTrue(continuous_lora)
            self.assertEqual(continuous_lora.keys(), resumed_lora.keys())
            self.assertTrue(all(torch.equal(continuous_lora[n], resumed_lora[n]) for n in continuous_lora))
            self.assertEqual(continuous_trainer.lr_scheduler.state_dict(), resumed_trainer.lr_scheduler.state_dict())
            self.assertTrue(resumed_trainer.optimizer.state_dict()["state"])
            self.assertIn("step2_before_save", split_observations)
            self.assertIn("step2_before_save", continuous_observations)
            self.assertIn("resume_before_step", resume_observations)
            before = continuous_observations["step2_before_save"]
            split_before = split_observations["step2_before_save"]
            restored = resume_observations["resume_before_step"]
            for key in sorted(before):
                print("CPU_STATE", key, "continuous_vs_split", before[key] == split_before[key],
                      "split_vs_restore", split_before[key] == restored[key],
                      "end_equal", continuous_observations["end"][key] == resume_observations["end"][key])
            (published / "unexpected").write_text("x", encoding="ascii")
            with self.assertRaises(ValueError):
                synthetic_snapshot.verify_resume(published, identity, 4)

    def test_missing_ids_fail_closed(self):
        with self.assertRaises(ValueError): record_consumed({"input_ids": [1]}, [])
        with self.assertRaises(ValueError): collate_with_ids([], lambda _: {"_egtsyn_ids": []})

if __name__ == "__main__":
    unittest.main()
