"""Fail closed unless every inventoried mutant has exactly one recorded outcome."""
import collections
import json
import pathlib
import subprocess
import sys

root = pathlib.Path(sys.argv[1])
inventory_file = root / "dn10-mutant-inventory" / "mutant-inventory.txt"
expected = inventory_file.read_text().splitlines() if inventory_file.exists() else []
sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
counts = collections.Counter()
observed = []
missing = []
for i in range(1, 9):
    folder = root / f"dn10-mutation-{i}"
    sha_files = list(folder.rglob("mutation-sha.txt")) if folder.exists() else []
    outcomes = list(folder.rglob("outcomes.json")) if folder.exists() else []
    if len(sha_files) != 1 or sha_files[0].read_text().strip() != sha or len(outcomes) != 1:
        missing.append(i)
        continue
    for name in ("caught", "missed", "timeout", "unviable"):
        path = outcomes[0].parent / f"{name}.txt"
        lines = path.read_text().splitlines() if path.exists() else []
        counts[name] += len(lines)
        observed.extend(lines)
duplicates = len(observed) - len(set(observed))
complete = bool(expected) and not missing and not duplicates and set(expected) == set(observed)
viable = counts["caught"] + counts["missed"]
rate = counts["missed"] / viable if viable else None
passed = complete and counts["timeout"] == 0 and rate is not None and rate <= 0.05
summary = {"sha": sha, "inventory": len(expected), "counts": dict(counts), "missing_shards": missing,
           "duplicates": duplicates, "inventory_only": len(set(expected) - set(observed)),
           "outcomes_only": len(set(observed) - set(expected)), "complete": complete,
           "missed_rate": rate if complete and counts["timeout"] == 0 else None, "passed": passed}
root.mkdir(exist_ok=True)
(root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary, indent=2))
sys.exit(0 if passed else 1)
