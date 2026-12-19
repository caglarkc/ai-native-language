import copy
import sys
import types
import unittest
from unittest.mock import patch
import gradient_probe as g

class Scalar:
    def __init__(self, value): self.value=value
    def all(self): return self
    def item(self): return self.value

class Tensor:
    def __init__(self, value): self.value=value
    def detach(self): return self
    def clone(self): return Tensor(self.value)

class Parameter(Tensor):
    def __init__(self, value, grad, trainable):
        super().__init__(value); self.grad=grad; self.requires_grad=trainable

class Model:
    def __init__(self):
        self.a=Parameter(0,Tensor(0),True)
        self.b=Parameter(0,Tensor(1),True)
        self.frozen=Parameter(1,None,False)
    def named_parameters(self):
        return iter([("x.lora_A.weight",self.a),("x.lora_B.weight",self.b),("base.weight",self.frozen)])

fake_torch=types.SimpleNamespace(isfinite=lambda x:Scalar(x.value!="nan"),
    count_nonzero=lambda x:Scalar(int(bool(x.value))),equal=lambda a,b:a.value==b.value)
fake_transformers=types.SimpleNamespace(TrainerCallback=type("TrainerCallback",(),{}))

class TestGradientProbe(unittest.TestCase):
    def step(self,probe,model,index,warmup,change=None):
        state=types.SimpleNamespace(global_step=index,max_steps=4)
        rates=([0.0,0.000025,0.00005,0.000075] if warmup else [0.0001,0.000075,0.00005,0.000025])
        optimizer=types.SimpleNamespace(param_groups=[{"lr":rates[index]}])
        probe.on_pre_optimizer_step(None,state,None,model=model,optimizer=optimizer)
        if change=="A": model.a.value+=1
        if change=="B": model.b.value+=1
        probe.on_optimizer_step(None,state,None,model=model)

    def test_warmup_prefix_and_resume(self):
        with patch.dict(sys.modules,{"torch":fake_torch,"transformers":fake_transformers}):
            model=Model(); probe=g.make_callback(warmup_steps=4,total_steps=4)
            self.step(probe,model,0,4)
            self.step(probe,model,1,4,"B")
            prefix=probe.evidence()
            self.assertEqual(prefix["updates"][0]["learning_rate"],0)
            self.assertEqual(prefix["updates"][0]["changed_tensors"],{"A":0,"B":0})
            resumed=g.make_callback(previous=prefix,warmup_steps=4,total_steps=4)
            model.a.grad.value=1
            self.step(resumed,model,2,4,"A")
            self.step(resumed,model,3,4,"B")
            g.validate_transcript(resumed.evidence(),4)
            corrupt=copy.deepcopy(prefix); corrupt["updates"][0]["changed_tensors"]["B"]=1
            with self.assertRaises(ValueError): g.make_callback(previous=corrupt,warmup_steps=4,total_steps=4)
            corrupt=copy.deepcopy(prefix); corrupt["updates"][1]["learning_rate"]=0.0
            with self.assertRaises(ValueError): g.make_callback(previous=corrupt,warmup_steps=4,total_steps=4)
            corrupt=copy.deepcopy(resumed.evidence()); corrupt["updates"][2]["changed_tensors"]["A"]=0
            with self.assertRaises(ValueError): g.validate_transcript(corrupt,4)

    def test_no_warmup_effective_first(self):
        with patch.dict(sys.modules,{"torch":fake_torch,"transformers":fake_transformers}):
            model=Model(); probe=g.make_callback(warmup_steps=0,total_steps=4)
            self.step(probe,model,0,0,"B")
            model.a.grad.value=1
            self.step(probe,model,1,0,"A")
            g.validate_transcript(probe.evidence(),2)

    def test_missing_or_fake_delta_and_wrong_lr(self):
        with patch.dict(sys.modules,{"torch":fake_torch,"transformers":fake_transformers}):
            model=Model(); probe=g.make_callback(warmup_steps=4,total_steps=4)
            self.step(probe,model,0,4)
            with self.assertRaises(ValueError): self.step(probe,model,1,4)
            p=g.make_callback(warmup_steps=0,total_steps=4)
            state=types.SimpleNamespace(global_step=0,max_steps=4)
            with self.assertRaises(ValueError):
                p.on_pre_optimizer_step(None,state,None,model=Model(),optimizer=types.SimpleNamespace(param_groups=[{"lr":0.0}]))

    def test_frozen_and_nonfinite_rejected(self):
        with patch.dict(sys.modules,{"torch":fake_torch,"transformers":fake_transformers}):
            state=types.SimpleNamespace(global_step=0,max_steps=4)
            opt=types.SimpleNamespace(param_groups=[{"lr":0.0}])
            model=Model(); model.frozen.grad=Tensor(1)
            with self.assertRaises(ValueError): g.make_callback().on_pre_optimizer_step(None,state,None,model=model,optimizer=opt)
            model.frozen.grad=None; model.b.grad=Tensor("nan")
            with self.assertRaises(ValueError): g.make_callback().on_pre_optimizer_step(None,state,None,model=model,optimizer=opt)

    def test_unused_adapter_gradient_allowed(self):
        with patch.dict(sys.modules,{"torch":fake_torch,"transformers":fake_transformers}):
            model=Model(); original=model.named_parameters
            model.named_parameters=lambda:iter(list(original())+[("unused.lora_B.weight",Parameter(0,None,True))])
            probe=g.make_callback()
            self.step(probe,model,0,4)
            self.step(probe,model,1,4,"B")
            probe.evidence()

if __name__=="__main__": unittest.main()
