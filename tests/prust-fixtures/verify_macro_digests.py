#!/usr/bin/env python3
"""Compare independent expected macro bytes with input recipe and hash."""
import hashlib
import json
from pathlib import Path

def check(recipe, expect):
    source = bytes.fromhex(recipe["entries"][0]["content_hex"])
    expected = bytes.fromhex(expect["expected_content_hex"])
    if hashlib.sha256(source).digest() != hashlib.sha256(expected).digest() or source != expected:
        raise ValueError("macro source bytes differ")

try:
    check({"entries": [{"content_hex": "01"}]}, {"expected_content_hex": "00"})
except ValueError:
    pass
else:
    raise AssertionError("injected byte mismatch was not detected")
roots = sorted(Path("tests/prust-fixtures/macros").iterdir())
for root in roots:
    with (root / "input/recipe.json").open(encoding="utf-8") as f:
        recipe = json.load(f)
    with (root / "expect.json").open(encoding="utf-8") as f:
        expect = json.load(f)
    check(recipe, expect)
print(f"PASS: {len(roots)} macro byte/digest comparisons; injected mismatch detected")
