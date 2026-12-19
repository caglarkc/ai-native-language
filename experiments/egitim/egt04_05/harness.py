"""Deterministic version-one editing protocol and completion-only encoding."""
import hashlib
import json
import functools
import importlib.util
from pathlib import Path

MAX_CONTEXT = 2048
GENERATION_BUDGET = 384

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def eval_prompt(fixture, revision):
    """Accept only public task inputs; reference/expected fields are forbidden."""
    if not isinstance(fixture, dict) or set(fixture) != {"id", "before", "instruction"}:
        raise ValueError("evaluation accepts task inputs only")
    if not all(isinstance(fixture[k], str) and fixture[k] for k in fixture):
        raise ValueError("invalid fixture")
    if not isinstance(revision, str) or not revision:
        raise ValueError("missing revision")
    source = fixture["before"].encode("utf-8")
    base = hashlib.sha256(source).hexdigest()
    return ("Edit the supplied Rust file. Return only one JSON action. "
            "Use schema_version 1 and fields fixture_id, revision, base_sha256, "
            "operations; each operation has path, start, end, replacement. "
            "Offsets are UTF-8 bytes. Use path src/lib.rs.\n" +
            canonical({"fixture_id": fixture["id"], "revision": revision,
                       "base_sha256": base, "instruction": fixture["instruction"],
                       "path": "src/lib.rs", "source": fixture["before"]}))

@functools.lru_cache(maxsize=1)
def _approved_rows():
    path = Path(__file__).resolve().parent.parent / "fixtures.py"
    spec = importlib.util.spec_from_file_location("egt01_original_fixtures", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = list(module.records())
    if module.validate(rows) != "40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42":
        raise ValueError("EGT-01 manifest mismatch")
    return {r["id"]: r for r in rows}

def _training_target(fixture_id, revision, before, after):
    raw = before.encode("utf-8")
    return {"schema_version": 1, "fixture_id": fixture_id, "revision": revision,
            "base_sha256": hashlib.sha256(raw).hexdigest(),
            "operations": [{"path": "src/lib.rs", "start": 0,
                            "end": len(raw), "replacement": after}]}

def data_example(row, revision, split):
    required = {"id", "before", "after", "instruction", "split", "family", "lineage", "rights"}
    if split not in ("train", "dev") or not isinstance(row, dict) or set(row) != required or row["split"] != split:
        raise ValueError("split or fixture schema")
    if _approved_rows().get(row["id"]) != row:
        raise ValueError("fixture does not match EGT-01 manifest")
    if any(not isinstance(row[k], str) or not row[k] for k in required):
        raise ValueError("invalid training fixture")
    prompt = eval_prompt({k: row[k] for k in ("id", "before", "instruction")}, revision)
    source = row["before"].encode("utf-8")
    digest = hashlib.sha256(source).hexdigest()
    action = _training_target(row["id"], revision, row["before"], row["after"])
    metadata = {"fixture_id": row["id"], "revision": revision, "source_sha256": digest,
                "family": row["family"], "lineage": row["lineage"], "split": row["split"]}
    return {"prompt": prompt, "completion": canonical(action), "metadata": metadata}

def training_example(row, revision):
    return data_example(row, revision, "train")

def dev_example(row, revision):
    return data_example(row, revision, "dev")

class PromptSession:
    def __init__(self, prompt):
        if not isinstance(prompt, str) or not prompt:
            raise ValueError("empty prompt")
        self.initial = prompt
        self._repaired = False

    def repair(self, status):
        if self._repaired or status != "cargo_check_failed":
            raise ValueError("unrecognized status or repair limit")
        self._repaired = True
        return self.initial + "\ncargo check failed"

def encode_training(tokenizer, example, repair=False):
    prompt = PromptSession(example["prompt"]).repair("cargo_check_failed") if repair else example["prompt"]
    result = encode(tokenizer, prompt, example["completion"])
    result["metadata"] = {**example["metadata"], "turn": "repair" if repair else "initial"}
    return result

def configure_tokenizer(tokenizer):
    """Assign the existing pinned pad token, never add new vocabulary entries."""
    if tokenizer.convert_tokens_to_ids("<pad>") != 10 or tokenizer.convert_ids_to_tokens(10) != "<pad>":
        raise ValueError("missing pinned pad token")
    if tokenizer.eos_token_id is None or tokenizer.eos_token_id == 10:
        raise ValueError("pad/eos mismatch")
    tokenizer.pad_token = "<pad>"
    if tokenizer.pad_token_id != 10:
        raise ValueError("pad assignment failed")
    return tokenizer

VECTORS = (
    ("", []),
    ("Rust", [1082, 1616]),
    ("Turkish: \u0130stanbul", [52019, 1107, 2140, 1058, 61514]),
    ("Japanese: \u65e5\u672c\u8a9e", [56229, 1058, 30367, 15199]),
)

def validate_tokenizer(tokenizer):
    if tokenizer.pad_token_id != 10 or tokenizer.eos_token_id != 2:
        raise ValueError("tokenizer special ID mismatch")
    for text, expected in VECTORS:
        if tokenizer.encode(text, add_special_tokens=False) != expected:
            raise ValueError("tokenizer vector mismatch")

def load_tokenizer(directory):
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True,
        trust_remote_code=False, fix_mistral_regex=False)
    configure_tokenizer(tokenizer)
    validate_tokenizer(tokenizer)
    return tokenizer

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
        if set(row) not in (set(output), set(output) | {"metadata"}) or not (len(row["input_ids"]) == len(row["attention_mask"]) == len(row["labels"])):
            raise ValueError("invalid encoded row")
        if any(x != 1 for x in row["attention_mask"]):
            raise ValueError("unexpected prepadding")
        pad = width - len(row["input_ids"])
        for key, value in (("input_ids", 10), ("attention_mask", 0), ("labels", -100)):
            output[key].append(row[key] + [value] * pad)
    return {key: tensor_factory(value) for key, value in output.items()}
