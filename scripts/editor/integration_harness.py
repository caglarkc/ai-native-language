#!/usr/bin/env python3
"""Validate observations only; no guest, adapter, or model is launched."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[2] / "docs/plan/editor/integration-fixtures.json"
PINS = {"spec", "codec", "toolchain", "verifier", "facade"}
FIELDS = {"id", "terminal", "last_stage", "publications", "base_tree", "original_after", "result_tree", "target_span", "base_digest", "result_digest", "group"}
class Invalid(ValueError):
    pass

def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise Invalid("duplicate key")
        out[key] = value
    return out

def load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise Invalid("invalid JSON") from exc

def tree_digest(tree):
    # Transport integrity only; not a D14 canonical hash.
    raw = json.dumps(tree, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def effective_tree(case):
    expected = case["expected"]
    if "tree" in expected:
        return expected["tree"]
    if case["id"] in {"race", "replay"}:
        result = dict(case["tree"])
        file = case["binding"]["file"]
        result[file] = result[file].replace(case["binding"]["target_unique_utf8"], case["replacement"], 1)
        return result
    return case["tree"]

def validate_case(case, row):
    if not isinstance(row, dict) or set(row) != FIELDS:
        raise Invalid("observation fields")
    expected = case["expected"]
    if row["id"] != case["id"] or row["terminal"] != expected["terminal"] or row["last_stage"] != expected["last_stage"] or type(row["publications"]) is not int or row["publications"] != expected["publications"]:
        raise Invalid("outcome mismatch")
    original = case["tree"]
    result = effective_tree(case)
    if row["base_tree"] != original or row["original_after"] != original or row["result_tree"] != result:
        raise Invalid("snapshot or output mismatch")
    if row["base_digest"] != tree_digest(original) or row["result_digest"] != tree_digest(result):
        raise Invalid("transport digest mismatch")
    binding = case["binding"]
    raw = original[binding["file"]].encode("utf-8")
    target = binding["target_unique_utf8"].encode("utf-8")
    if not target or raw.count(target) != 1:
        raise Invalid("ambiguous target")
    start = raw.find(target)
    if row["target_span"] != [start, start + len(target)] or any(type(n) is not int for n in row["target_span"]):
        raise Invalid("target span mismatch")
    if expected["terminal"] == "committed":
        after = result[binding["file"]].encode("utf-8")
        if after != raw[:start] + case["replacement"].encode("utf-8") + raw[start + len(target):]:
            raise Invalid("outside span changed")
    if json.dumps(row["group"], sort_keys=True) != json.dumps(case.get("observations"), sort_keys=True):
        raise Invalid("group mismatch")

def validate_report(fixtures, report):
    if not isinstance(report, dict) or set(report) != {"pins", "observations"}:
        raise Invalid("report fields")
    pins = report["pins"]
    if not isinstance(pins, dict) or not set(pins).issubset(PINS):
        raise Invalid("pin fields")
    for value in pins.values():
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise Invalid("invalid pin")
    rows = report["observations"]
    if not isinstance(rows, list):
        raise Invalid("observation list")
    cases = {case["id"]: case for case in fixtures["cases"]}
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] not in cases or row["id"] in seen:
            raise Invalid("unknown or duplicate case")
        seen.add(row["id"])
        validate_case(cases[row["id"]], row)
    # Self-attested receipt pins cannot authenticate a real adapter or its provenance.
    return "blocked"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        fixtures = load(FIXTURES)
        report = load(args.report) if args.report else {"pins": {}, "observations": []}
        status = validate_report(fixtures, report)
    except (Invalid, KeyError, TypeError, ValueError) as exc:
        print(f"invalid receipt: {exc}", file=sys.stderr)
        return 1
    print(f"{status}: real adapter and authenticated provenance are not wired")
    return 2

if __name__ == "__main__":
    sys.exit(main())
