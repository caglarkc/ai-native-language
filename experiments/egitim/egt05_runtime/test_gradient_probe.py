import sys
import types
import unittest
from unittest.mock import patch
import gradient_probe

class Scalar:
    def __init__(self, value): self.value = value
    def all(self): return self
    def item(self): return self.value

class Tensor:
    def __init__(self, value): self.value = value
    def detach(self): return self
    def clone(self): return Tensor(self.value)

class Parameter(Tensor):
    def __init__(self, value, grad, trainable):
        super().__init__(value)
        self.grad = grad
        self.requires_grad = trainable

class Model:
    def __init__(self):
        self.a = Parameter(0, Tensor(0), True)
        self.b = Parameter(0, Tensor(1), True)
        self.frozen = Parameter(1, None, False)
    def named_parameters(self):
        return iter([("x.lora_A.weight", self.a), ("x.lora_B.weight", self.b),
                     ("base.weight", self.frozen)])

fake_torch = types.SimpleNamespace(
    isfinite=lambda value: Scalar(value.value != "nan"),
    count_nonzero=lambda value: Scalar(int(bool(value.value))),
    equal=lambda a,b: a.value == b.value)
fake_transformers = types.SimpleNamespace(TrainerCallback=type("TrainerCallback", (), {}))

class TestGradientProbe(unittest.TestCase):
    def test_two_update_proof(self):
        with patch.dict(sys.modules, {"torch":fake_torch, "transformers":fake_transformers}):
            probe = gradient_probe.make_callback()
            model = Model()
            probe.on_pre_optimizer_step(None,None,None,model=model)
            model.b.value = 1
            probe.on_optimizer_step(None,None,None,model=model)
            model.a.grad.value = 1
            probe.on_pre_optimizer_step(None,None,None,model=model)
            model.a.value = 1
            probe.on_optimizer_step(None,None,None,model=model)
            self.assertEqual(len(probe.evidence()["updates"]), 2)

    def test_unused_adapter_gradient_allowed(self):
        with patch.dict(sys.modules, {"torch":fake_torch, "transformers":fake_transformers}):
            model = Model()
            original = model.named_parameters
            model.named_parameters = lambda: iter(list(original()) + [
                ("unused.lora_B.weight", Parameter(0, None, True))])
            probe = gradient_probe.make_callback()
            probe.on_pre_optimizer_step(None,None,None,model=model)
            model.b.value = 1
            probe.on_optimizer_step(None,None,None,model=model)

    def test_frozen_or_missing_gradient_rejected(self):
        with patch.dict(sys.modules, {"torch":fake_torch, "transformers":fake_transformers}):
            model = Model()
            model.frozen.grad = Tensor(1)
            with self.assertRaises(ValueError):
                gradient_probe.make_callback().on_pre_optimizer_step(None,None,None,model=model)
            model.frozen.grad = None
            model.b.grad = None
            with self.assertRaises(ValueError):
                gradient_probe.make_callback().on_pre_optimizer_step(None,None,None,model=model)

if __name__ == "__main__": unittest.main()
