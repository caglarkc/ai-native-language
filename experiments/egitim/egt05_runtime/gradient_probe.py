"""Trainer callback instrumentation only; import causes no model/GPU work.

Attach the returned callback to an authorized synthetic Trainer. Evidence is
incomplete until real EGT-07 execution, checkpoint and fresh-process parity.
"""

def validate_transcript(value, count):
    if not isinstance(value, dict) or set(value) != {"schema", "kind", "updates"} or value["schema"] != 1 or value["kind"] != "synthetic_gradient_probe":
        raise ValueError("invalid probe transcript")
    updates = value["updates"]
    if not isinstance(updates, list) or len(updates) != count or not 2 <= count <= 8:
        raise ValueError("invalid probe update count")
    for index, update in enumerate(updates, 1):
        if not isinstance(update, dict) or set(update) != {"update", "nonzero_gradient_elements", "changed_tensors"} or update["update"] != index:
            raise ValueError("invalid probe update")
        for key in ("nonzero_gradient_elements", "changed_tensors"):
            counts = update[key]
            if not isinstance(counts, dict) or set(counts) != {"A", "B"} or any(type(x) is not int or x < 0 for x in counts.values()):
                raise ValueError("invalid probe counts")
    if not updates[0]["nonzero_gradient_elements"]["B"] or not updates[0]["changed_tensors"]["B"]:
        raise ValueError("first B evidence absent")
    if not updates[1]["nonzero_gradient_elements"]["A"] or not updates[1]["changed_tensors"]["A"]:
        raise ValueError("second A evidence absent")

def make_callback(previous=None):
    import torch
    from transformers import TrainerCallback

    class GradientProbe(TrainerCallback):
        def __init__(self):
            if previous is None:
                self.steps = []
            else:
                validate_transcript(previous, 2)
                self.steps = list(previous["updates"])
            self.pending = None

        def on_pre_optimizer_step(self, args, state, control, model=None, **kwargs):
            if self.pending is not None or model is None:
                raise ValueError("probe callback order")
            if len(self.steps) >= 8:
                raise ValueError("synthetic update limit")
            counts = {"A": 0, "B": 0}
            snapshot = {}
            for name, parameter in model.named_parameters():
                grad = parameter.grad
                if not parameter.requires_grad:
                    if grad is not None:
                        raise ValueError("frozen parameter has gradient")
                    continue
                family = "A" if ".lora_A." in name else "B" if ".lora_B." in name else None
                if family is None:
                    raise ValueError("unexpected trainable parameter")
                if grad is not None:
                    if not bool(torch.isfinite(grad).all().item()):
                        raise ValueError("nonfinite adapter gradient")
                    counts[family] += int(torch.count_nonzero(grad).item())
                snapshot[name] = parameter.detach().clone()
            if not snapshot or not any(".lora_A." in n for n in snapshot) or not any(".lora_B." in n for n in snapshot):
                raise ValueError("missing LoRA family")
            step = len(self.steps)
            if step == 0 and counts["B"] == 0:
                raise ValueError("first LoRA B gradient is zero")
            if step == 1 and counts["A"] == 0:
                raise ValueError("second LoRA A gradient is zero")
            self.pending = (snapshot, counts)
            return control

        def on_optimizer_step(self, args, state, control, model=None, **kwargs):
            if self.pending is None or model is None:
                raise ValueError("probe callback order")
            snapshot, counts = self.pending
            current = dict(model.named_parameters())
            changed = {"A": 0, "B": 0}
            for name, old in snapshot.items():
                if name not in current:
                    raise ValueError("adapter parameter disappeared")
                family = "A" if ".lora_A." in name else "B"
                if not torch.equal(old, current[name].detach()):
                    changed[family] += 1
            step = len(self.steps)
            if step == 0 and changed["B"] == 0:
                raise ValueError("first LoRA B update missing")
            if step == 1 and changed["A"] == 0:
                raise ValueError("second LoRA A update missing")
            self.steps.append({"update": step + 1, "nonzero_gradient_elements": counts,
                               "changed_tensors": changed})
            self.pending = None
            return control

        def evidence(self):
            if self.pending is not None or not 2 <= len(self.steps) <= 8:
                raise ValueError("incomplete synthetic update evidence")
            return {"schema": 1, "kind": "synthetic_gradient_probe",
                    "updates": list(self.steps)}

    return GradientProbe()
