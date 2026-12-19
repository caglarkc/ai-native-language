"""Real pinned CPU Trainer lookahead and resume, synthetic only."""
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
import torch
from transformers import Trainer, TrainerCallback, TrainingArguments
import production_worker as w

class Model(torch.nn.Module):
    def __init__(self):
        super().__init__(); self.weight = torch.nn.Parameter(torch.tensor(0.5))
    def forward(self, input_ids, labels):
        return {"loss": ((self.weight * input_ids.float() - labels.float())**2).mean()}

def rows(split,n):
    return [{"metadata":{"fixture_id":f"{split}-{i}","split":split},"input_ids":[i+1],"labels":[i+1]} for i in range(n)]

with tempfile.TemporaryDirectory() as root:
    train=rows("train",128); dev=rows("dev",16); order=[r["metadata"]["fixture_id"] for r in train]
    prefetched=[]; consumed=[]
    def collate(batch):
        prefetched.extend(r["metadata"]["fixture_id"] for r in batch if r["metadata"]["split"]=="train")
        return {k:torch.tensor([r[k] for r in batch]) for k in ("input_ids","labels")}
    def run(resume=None):
        args=TrainingArguments(output_dir=root, use_cpu=True, num_train_epochs=1, max_steps=-1,
            per_device_train_batch_size=1, gradient_accumulation_steps=4, save_steps=16,
            save_strategy="steps", save_only_model=False, load_best_model_at_end=False,
            remove_unused_columns=False, dataloader_drop_last=False, ignore_data_skip=False,
            eval_strategy="epoch", prediction_loss_only=True, report_to="none", disable_tqdm=True)
        trainer=Trainer(model=Model(),args=args,train_dataset=train,eval_dataset=dev,data_collator=collate)
        # Production contract validates BF16; CPU toy forward does not test BF16.
        trainer.args.bf16=True
        guard=Mock(); guard.verify_resume_checkpoint.return_value={"step":16,"order_prefix":order[:64]}
        bridge=Mock()
        def publish(src,dst,identity,sampler):
            if sampler["next_index"]==64: assert len(prefetched)==65, len(prefetched)
        bridge.publish.side_effect=publish
        builder=Mock(); builder.build_trainer.return_value=trainer
        identity={k:"a"*64 for k in ("dataset","model","tokenizer","environment","code")}
        gates={k:"b"*64 for k in ("egt02","egt03","egt04","egt06","egt18")}
        result=w.run(guard=guard,builder=builder,bridge=bridge,callback_type=TrainerCallback,
            sequential_sampler=torch.utils.data.SequentialSampler,tokenizer=None,train_rows=train,dev_rows=dev,
            model_directory="/fake",output_dir=root,checkpoint_root=root+"/published",identity=identity,gates=gates,run_id="r",resume=resume)
        assert result["global_step"]==32
    run()
    prefetched.clear()
    run(root+"/checkpoint-16")
print("real CPU Trainer lookahead and resume passed; not BF16 or GPU evidence")
