#!/usr/bin/env python3
"""Check manually stated project tree expectations against fixture recipes."""
import json
from pathlib import Path

def validate(recipe, expected):
    excluded = [bytes.fromhex(p) for p in expected.get("excluded_paths_hex", [])]
    def retained(entry):
        p = bytes.fromhex(entry["path_hex"])
        return not any(p == x or p.startswith(x + b"/") for x in excluded)
    entries = [e for e in recipe["entries"] if retained(e)]
    if entries != expected["entries"]:
        raise ValueError("recipe after exclusions differs from expected entries")

negative_recipe = {"entries": [{"path_hex": "61", "kind": "file", "content_hex": "00"}]}
try:
    validate(negative_recipe, {"entries": []})
except ValueError:
    pass
else:
    raise AssertionError("injected mismatch was not detected")

roots = sorted(Path("tests/prust-fixtures/project").iterdir())
for root in roots:
    if not root.is_dir():
        continue
    with (root / "input/recipe.json").open(encoding="utf-8") as f:
        recipe = json.load(f)
    with (root / "expect.json").open(encoding="utf-8") as f:
        expected = json.load(f)
    validate(recipe, expected)
print(f"PASS: {len(roots)} project recipe/expect trees; injected mismatch detected")
