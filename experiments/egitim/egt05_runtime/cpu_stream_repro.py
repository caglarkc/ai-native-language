"""Pinned CPU Trainer reproducer; no model download, CUDA, or private data."""
import tempfile
import unittest
from pathlib import Path
import torch
from transformers import Trainer, TrainerCallback, TrainingArguments
from synthetic_builder import collate_with_ids, record_consumed

class ToyModel(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.weight = torch.nn.Parameter(torch.tensor(0.5))
    def forward(self, input_ids, labels):
        return {"loss": ((self.weight * input_ids.float() - labels.float()) ** 2).mean()}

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
            prefetched, consumed = [], []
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
            trainer = Ordered(model=ToyModel(), args=args, train_dataset=rows,
                              data_collator=collate, callbacks=[StopAtTwo()] if stop else [])
            trainer.train(resume_from_checkpoint=str(resume) if resume else None)
            return prefetched, consumed, trainer.state.global_step, trainer.state.max_steps
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prefetched, first, step, maximum = run(root / "split", stop=True)
            self.assertEqual((step, maximum), (2, 4))
            self.assertEqual(first, expected[:8])
            self.assertEqual(prefetched, expected[:9])  # old collator bookkeeping
            _, continuous, step, maximum = run(root / "continuous")
            self.assertEqual((step, maximum), (4, 4))
            self.assertEqual(continuous, expected)
            _, resumed, step, maximum = run(root / "resumed", resume=root / "split/checkpoint-2")
            self.assertEqual((step, maximum), (4, 4))
            self.assertEqual(resumed, expected[8:])
            self.assertEqual(first + resumed, continuous)

    def test_missing_ids_fail_closed(self):
        with self.assertRaises(ValueError): record_consumed({"input_ids": [1]}, [])
        with self.assertRaises(ValueError): collate_with_ids([], lambda _: {"_egtsyn_ids": []})

if __name__ == "__main__":
    unittest.main()
