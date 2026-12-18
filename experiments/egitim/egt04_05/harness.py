"""Deterministic version-one editing protocol and completion-only encoding."""
import hashlib
import json

MAX_CONTEXT = 2048
GENERATION_BUDGET = 384

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def request(row, revision):
    required = {"id", "before", "after", "instruction"}
    if not required <= row.keys() or not all(isinstance(row[k], str) and row[k] for k in required):
        raise ValueError("invalid fixture")
    if not isinstance(revision, str) or not revision:
        raise ValueError("missing revision")
    source = row["before"].encode("utf-8")
    base = hashlib.sha256(source).hexdigest()
    action = {"schema_version": 1, "fixture_id": row["id"], "revision": revision,
              "base_sha256": base, "operations": [{"path": "src/lib.rs", "start": 0,
              "end": len(source), "replacement": row["after"]}]}
    prompt = ("Edit the supplied Rust file. Return only one JSON action. "
              "Use schema_version 1 and fields fixture_id, revision, base_sha256, "
              "operations; each operation has path, start, end, replacement. "
              "Offsets are UTF-8 bytes. Use path src/lib.rs.\n" +
              canonical({"fixture_id": row["id"], "revision": revision,
                         "base_sha256": base, "instruction": row["instruction"],
                         "path": "src/lib.rs", "source": row["before"]}))
    return prompt, canonical(action)

def user_turn(prompt, diagnostic=None):
    if diagnostic is None:
        return prompt
    if not isinstance(diagnostic, str) or not diagnostic or len(diagnostic.encode("utf-8")) > 4096:
        raise ValueError("invalid diagnostic")
    # Caller must supply only verifier-approved, sanitized cargo-check diagnostics.
    return prompt + "\nSanitized cargo check diagnostic:\n" + diagnostic

def encode(tokenizer, prompt, completion):
    if tokenizer.pad_token_id != 10 or tokenizer.eos_token_id is None or tokenizer.pad_token_id == tokenizer.eos_token_id:
        raise ValueError("pad/eos mismatch")
    if not isinstance(prompt, str) or not prompt or not isinstance(completion, str) or not completion:
        raise ValueError("empty prompt or completion")
    prefix = list(tokenizer.apply_chat_template([{"role": "user", "content": prompt}], tokenize=True, add_generation_prompt=True))
    full = list(tokenizer.apply_chat_template([{"role": "user", "content": prompt},
                {"role": "assistant", "content": completion}], tokenize=True, add_generation_prompt=False))
    bos, eos = tokenizer.bos_token_id, tokenizer.eos_token_id
    if bos is None or not prefix or prefix[0] != bos or prefix.count(bos) != 1 or full.count(bos) != 1:
        raise ValueError("BOS mismatch")
    if len(full) <= len(prefix) or full[:len(prefix)] != prefix or full[-1] != eos:
        raise ValueError("prefix or terminal EOS mismatch")
    if len(full) > MAX_CONTEXT or len(prefix) + GENERATION_BUDGET > MAX_CONTEXT:
        raise ValueError("context_overflow")
    return {"input_ids": full, "attention_mask": [1] * len(full),
            "labels": [-100] * len(prefix) + full[len(prefix):]}

def collate(rows, tensor_factory):
    if not rows:
        raise ValueError("empty batch")
    width = max(len(row["input_ids"]) for row in rows)
    if width > MAX_CONTEXT:
        raise ValueError("context_overflow")
    output = {"input_ids": [], "attention_mask": [], "labels": []}
    for row in rows:
        if set(row) != set(output) or not (len(row["input_ids"]) == len(row["attention_mask"]) == len(row["labels"])):
            raise ValueError("invalid encoded row")
        if any(x != 1 for x in row["attention_mask"]):
            raise ValueError("unexpected prepadding")
        pad = width - len(row["input_ids"])
        for key, value in (("input_ids", 10), ("attention_mask", 0), ("labels", -100)):
            output[key].append(row[key] + [value] * pad)
    return {key: tensor_factory(value) for key, value in output.items()}
