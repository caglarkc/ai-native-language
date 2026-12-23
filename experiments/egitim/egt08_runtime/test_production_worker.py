import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
import production_worker as w

def rows(split,n): return [{"metadata":{"fixture_id":f"{split}-{i}","split":split}} for i in range(n)]
class Trainer:
    def __init__(self, data, dev=None):
        self.dev_dataset=dev or rows("dev",16)
        self.train_dataset=data; self.data_collator=lambda batch: {"tokens": batch}
        self.args=SimpleNamespace(num_train_epochs=1,gradient_accumulation_steps=4,per_device_train_batch_size=1,save_steps=16,save_only_model=False,load_best_model_at_end=False,bf16=True,fp16=False,output_dir="/fake")
        self.state=SimpleNamespace(global_step=0,max_steps=32); self.cb=None; self.resume=None
    def add_callback(self,cb): self.cb=cb
    def training_step(self, model, inputs):
        if "_egtrun_ids" in inputs: raise ValueError("metadata reached model")
    def train(self,resume_from_checkpoint=None):
        self.resume=resume_from_checkpoint
        start=64 if self.resume else 0
        pending = self.data_collator([self.train_dataset[start]])
        for i in range(start,128):
            following = self.data_collator([self.train_dataset[i+1]]) if i+1 < 128 else None
            self.training_step(None, pending)
            if (i+1)%64==0:
                self.state.global_step=(i+1)//4; self.cb.on_save(self.args,self.state,None)
            pending = following
        # Epoch evaluation uses the same collator, after the last save.
        for row in self.dev_dataset: self.data_collator([row])
class Tests(unittest.TestCase):
    def test_train_and_resume_call(self):
        for resume in (None,"/same-run-checkpoint"):
            train=rows("train",128); dev=rows("dev",16); trainer=Trainer(train); guard=Mock()
            guard.verify_resume_checkpoint.return_value={"step":16,"order_prefix":[r["metadata"]["fixture_id"] for r in train[:64]]}
            builder=Mock(); builder.build_trainer.return_value=trainer; bridge=Mock(); ident={k:"a"*64 for k in ("dataset","model","tokenizer","environment","code")}
            gates={k:"b"*64 for k in ("egt02","egt03","egt04","egt06","egt18")}
            with tempfile.TemporaryDirectory() as root:
                result=w.run(guard=guard,builder=builder,bridge=bridge,callback_type=object,sequential_sampler=lambda x:x,tokenizer=None,train_rows=train,dev_rows=dev,model_directory="/model",output_dir="/out",checkpoint_root=root,identity=ident,gates=gates,run_id="r",resume=resume)
            self.assertEqual(result["global_step"],32); self.assertEqual(trainer.resume,resume)
            with self.assertRaises(ValueError): trainer.data_collator([{"metadata":{"fixture_id":"other","split":"dev"}}])
            with self.assertRaises(ValueError): trainer.data_collator([{"metadata":{"fixture_id":"dev-0","split":"train"}}])
            with self.assertRaises(ValueError): trainer.data_collator([train[0],dev[0]])
            with self.assertRaises(ValueError): trainer.data_collator([])
            with self.assertRaises(ValueError): trainer.training_step(None, {"tokens": []})
            with self.assertRaises(ValueError): trainer.training_step(None, {"_egtrun_ids": ["dev-0"]})
            self.assertEqual(bridge.publish.call_count,1 if resume else 2)
            trainer.cb.on_step_begin(trainer.args,trainer.state,None)
            trainer.cb.on_pre_optimizer_step(trainer.args,trainer.state,None)
            trainer.cb.on_step_end(trainer.args,trainer.state,None)
            self.assertEqual(guard.check_live_resources.call_count,5)
            guard.check_live_resources.side_effect=ValueError("resource bound")
            with self.assertRaises(ValueError): trainer.cb.on_step_begin(trainer.args,trainer.state,None)
    def test_alternate_publishes_bound_profile_and_selects_sdpa(self):
        train=rows("train",128);trainer=Trainer(train);guard=Mock();builder=Mock();builder.build_trainer.return_value=trainer
        bridge=Mock();identity={k:"a"*64 for k in ("dataset","model","tokenizer","environment","code","profile")}
        gates={k:"b"*64 for k in ("egt02","egt03","egt04","egt06","egt18")}
        with tempfile.TemporaryDirectory() as root:
            w.run(guard=guard,builder=builder,bridge=bridge,callback_type=object,sequential_sampler=lambda x:x,
                tokenizer=None,train_rows=train,dev_rows=rows("dev",16),model_directory="/model",output_dir="/out",
                checkpoint_root=root,identity=identity,gates=gates,run_id="r",deterministic=True)
        self.assertTrue(builder.build_trainer.call_args.kwargs["deterministic"])
        self.assertTrue(all(call.args[2]["profile"]==identity["profile"] for call in bridge.publish.call_args_list))

    def test_bad_resume_stops_before_train(self):
        train=rows("train",128); trainer=Trainer(train); builder=Mock(); builder.build_trainer.return_value=trainer; guard=Mock()
        guard.verify_resume_checkpoint.return_value={"step":16,"order_prefix":[]}
        ident={k:"a"*64 for k in ("dataset","model","tokenizer","environment","code")}; gates={k:"b"*64 for k in ("egt02","egt03","egt04","egt06","egt18")}
        with self.assertRaises(ValueError): w.run(guard=guard,builder=builder,bridge=Mock(),callback_type=object,sequential_sampler=lambda x:x,tokenizer=None,train_rows=train,dev_rows=rows("dev",16),model_directory="/model",output_dir="/out",checkpoint_root="/fake",identity=ident,gates=gates,run_id="r",resume="/bad")
        self.assertIsNone(trainer.resume)
        builder.build_trainer.assert_not_called()
if __name__ == "__main__": unittest.main()
