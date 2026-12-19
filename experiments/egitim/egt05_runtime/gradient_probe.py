"""Synthetic Trainer gradient witnesses, honoring the registered warmup schedule."""
import math

BASE_LR = 1e-4

def _expected_lr(index, warmup, total):
    if index < warmup:
        return BASE_LR * index / max(1, warmup)
    return BASE_LR * max(0.0, (total-index) / max(1, total-warmup))

def validate_transcript(value, count):
    if not isinstance(value, dict) or set(value) != {"schema", "kind", "warmup_steps", "total_steps", "updates"} or value["schema"] != 3 or value["kind"] != "synthetic_gradient_probe":
        raise ValueError("invalid probe transcript")
    warmup = value["warmup_steps"]
    total = value["total_steps"]
    updates = value["updates"]
    if type(total) is not int or not 2 <= total <= 8 or type(warmup) is not int or not 0 <= warmup <= total:
        raise ValueError("invalid schedule")
    if not isinstance(updates, list) or len(updates) != count or not 2 <= count <= total:
        raise ValueError("invalid probe update count")
    for index, update in enumerate(updates):
        if not isinstance(update, dict) or set(update) != {"update", "learning_rate", "nonzero_gradient_elements", "changed_tensors"} or update["update"] != index + 1:
            raise ValueError("invalid probe update")
        lr = update["learning_rate"]
        if type(lr) not in (float, int) or not math.isfinite(lr) or not math.isclose(lr, _expected_lr(index, warmup, total), rel_tol=1e-12, abs_tol=0.0):
            raise ValueError("unexpected learning rate")
        for key in ("nonzero_gradient_elements", "changed_tensors"):
            counts = update[key]
            if not isinstance(counts, dict) or set(counts) != {"A", "B"} or any(type(x) is not int or x < 0 for x in counts.values()):
                raise ValueError("invalid probe counts")
    if not updates[0]["nonzero_gradient_elements"]["B"]:
        raise ValueError("initial B backward evidence absent")
    effective_b = 1 if warmup else 0
    effective_a = effective_b + 1
    if warmup and any(updates[0]["changed_tensors"].values()):
        raise ValueError("zero-LR changed adapter")
    if count > effective_b and (not updates[effective_b]["nonzero_gradient_elements"]["B"] or not updates[effective_b]["changed_tensors"]["B"]):
        raise ValueError("first effective B update evidence absent")
    if count > effective_a and (not updates[effective_a]["nonzero_gradient_elements"]["A"] or not updates[effective_a]["changed_tensors"]["A"]):
        raise ValueError("subsequent effective A update evidence absent")
    if count == total and count <= effective_a:
        raise ValueError("schedule ended before effective A witness")


def make_callback(previous=None, warmup_steps=4, total_steps=4):
    import torch
    from transformers import TrainerCallback
    if type(total_steps) is not int or not 2 <= total_steps <= 8 or type(warmup_steps) is not int or not 0 <= warmup_steps <= total_steps:
        raise ValueError("invalid schedule")

    class GradientProbe(TrainerCallback):
        def __init__(self):
            if previous is None:
                self.steps = []
            else:
                validate_transcript(previous, 2)
                if previous["warmup_steps"] != warmup_steps or previous["total_steps"] != total_steps:
                    raise ValueError("resume schedule mismatch")
                self.steps = list(previous["updates"])
            self.pending = None

        def on_pre_optimizer_step(self, args, state, control, model=None, optimizer=None, **kwargs):
            if self.pending is not None or model is None or optimizer is None or state is None:
                raise ValueError("probe callback order")
            step = len(self.steps)
            if step >= total_steps or state.global_step != step or state.max_steps != total_steps:
                raise ValueError("synthetic step sequence")
            groups = optimizer.param_groups
            if not groups: raise ValueError("optimizer groups missing")
            rates = [group.get("lr") for group in groups]
            if any(type(rate) not in (int,float) or not math.isfinite(rate) or
                   not math.isclose(rate,_expected_lr(step,warmup_steps,total_steps),rel_tol=1e-12,abs_tol=0.0)
                   for rate in rates):
                raise ValueError("optimizer learning rate mismatch")
            counts = {"A":0,"B":0}
            snapshot = {}
            for name, parameter in model.named_parameters():
                grad = parameter.grad
                if not parameter.requires_grad:
                    if grad is not None: raise ValueError("frozen parameter has gradient")
                    continue
                family = "A" if ".lora_A." in name else "B" if ".lora_B." in name else None
                if family is None: raise ValueError("unexpected trainable parameter")
                if grad is not None:
                    if not bool(torch.isfinite(grad).all().item()): raise ValueError("nonfinite adapter gradient")
                    counts[family] += int(torch.count_nonzero(grad).item())
                snapshot[name] = parameter.detach().clone()
            if not snapshot or not any(".lora_A." in n for n in snapshot) or not any(".lora_B." in n for n in snapshot):
                raise ValueError("missing LoRA family")
            b_step = 1 if warmup_steps else 0
            if step in (0,b_step) and counts["B"] == 0: raise ValueError("LoRA B gradient missing")
            if step == b_step+1 and counts["A"] == 0: raise ValueError("effective LoRA A gradient missing")
            self.pending = (snapshot, counts, float(rates[0]))
            return control

        def on_optimizer_step(self, args, state, control, model=None, **kwargs):
            if self.pending is None or model is None or state is None or state.global_step != len(self.steps):
                raise ValueError("probe callback order")
            snapshot, counts, lr = self.pending
            current = dict(model.named_parameters())
            changed = {"A":0,"B":0}
            for name, old in snapshot.items():
                if name not in current: raise ValueError("adapter parameter disappeared")
                family = "A" if ".lora_A." in name else "B"
                if not torch.equal(old,current[name].detach()): changed[family] += 1
            step = len(self.steps)
            b_step = 1 if warmup_steps else 0
            if warmup_steps and step == 0 and any(changed.values()): raise ValueError("zero-LR changed adapter")
            if step == b_step and not changed["B"]: raise ValueError("effective LoRA B update missing")
            if step == b_step+1 and not changed["A"]: raise ValueError("effective LoRA A update missing")
            self.steps.append({"update":step+1, "learning_rate":lr,
                               "nonzero_gradient_elements":counts,"changed_tensors":changed})
            self.pending = None
            return control

        def evidence(self):
            if self.pending is not None or len(self.steps) < 2: raise ValueError("incomplete probe")
            result = {"schema":3,"kind":"synthetic_gradient_probe","warmup_steps":warmup_steps,
                      "total_steps":total_steps,"updates":list(self.steps)}
            validate_transcript(result,len(self.steps))
            return result

    return GradientProbe()
