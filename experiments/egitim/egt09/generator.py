"""Manager-provided paired inference adapter; no imports load or run a model."""
from contextlib import nullcontext

MAX_CONTEXT = 2048
MAX_NEW = 384

class PairedGenerator:
    def __init__(self, model, tokenizer, tensor_factory, inference_context, guard, readiness):
        # Guard must independently authenticate frozen backbone, adapter and gates.
        guard.verify_readiness(readiness, model, tokenizer)
        self.model = model
        self.tokenizer = tokenizer
        self.tensor_factory = tensor_factory
        self.inference_context = inference_context
        self.guard = guard
        self.readiness = readiness
        if tokenizer.eos_token_id != 2 or tokenizer.pad_token_id != 10:
            raise ValueError("tokenizer special IDs")

    def _prefix(self, prompt):
        if not isinstance(prompt, str) or not prompt:
            raise ValueError("empty prompt")
        ids = list(self.tokenizer.apply_chat_template([{"role":"user", "content":prompt}],
                   tokenize=True, add_generation_prompt=True))
        if not ids or ids[0] != self.tokenizer.bos_token_id or ids.count(self.tokenizer.bos_token_id) != 1:
            raise ValueError("BOS or template mismatch")
        if len(ids) + MAX_NEW > MAX_CONTEXT:
            raise ValueError("context_overflow")
        return ids

    def count_user_prompt(self, prompt):
        return len(self._prefix(prompt))

    def generate(self, prompt, *, arm, do_sample, max_new_tokens):
        if arm not in ("baseline", "sft") or do_sample is not False or max_new_tokens != MAX_NEW:
            raise ValueError("decode contract")
        self.guard.verify_readiness(self.readiness, self.model, self.tokenizer)
        self.guard.verify_active_adapter(self.model)
        ids = self._prefix(prompt)
        input_ids = self.tensor_factory([ids], device=self.guard.input_device(self.model))
        mask = self.tensor_factory([[1] * len(ids)], device=self.guard.input_device(self.model))
        self.model.eval()
        scope = self.model.disable_adapter() if arm == "baseline" else nullcontext()
        with scope, self.inference_context():
            output = self.model.generate(input_ids=input_ids, attention_mask=mask,
                do_sample=False, num_beams=1, max_new_tokens=MAX_NEW,
                eos_token_id=2, pad_token_id=10)
        tokens = output.tolist()
        if not isinstance(tokens, list) or len(tokens) != 1 or not isinstance(tokens[0], list):
            raise ValueError("invalid generation shape")
        result = tokens[0]
        if result[:len(ids)] != ids:
            raise ValueError("prompt prefix mismatch")
        completion = result[len(ids):]
        if not completion or len(completion) > MAX_NEW or completion[-1] != 2 or completion.count(2) != 1 or 10 in completion:
            raise ValueError("incomplete or trailing generation")
        text = self.tokenizer.decode(completion[:-1], skip_special_tokens=False)
        if not isinstance(text, str) or not text:
            raise ValueError("empty generation")
        return text
