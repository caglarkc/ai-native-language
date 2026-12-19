#!/usr/bin/env python3
"""Validate the byte spans in independently written semantic expectations."""
import json
from pathlib import Path

def check(source, records):
    for rec in records:
        start, end = rec["byte_span"]
        if not (0 <= start < end <= len(source)) or source[start:end] != rec["spelling"].encode():
            raise ValueError("annotation span does not match expected spelling")
try:
    check(b"x", [{"byte_span":[0,1], "spelling":"y"}])
except ValueError:
    pass
else:
    raise AssertionError("injected incorrect span was not caught")
roots = sorted(Path("tests/prust-fixtures/semantic").iterdir())
for root in roots:
    with (root / "expect.json").open(encoding="utf-8") as f:
        expect = json.load(f)
    check(bytes.fromhex(expect["expected_content_hex"]), expect["annotations"])
print(f"PASS: {len(roots)} semantic annotation byte-span sets; injected mismatch caught")
