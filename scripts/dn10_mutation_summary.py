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
inventory_sha = root / "dn10-mutant-inventory" / "inventory-sha.txt"
inventory_valid = inventory_sha.exists() and inventory_sha.read_text().strip() == sha
counts = collections.Counter()
observed = []
missing = []
for i in range(0, 8):
    folder = root / f"dn10-mutation-{i}"
    sha_files = list(folder.rglob("mutation-sha.txt")) if folder.exists() else []
    outcomes = list(folder.rglob("outcomes.json")) if folder.exists() else []
    exits = list(folder.rglob("mutation-exit.txt")) if folder.exists() else []
    if (len(sha_files) != 1 or sha_files[0].read_text().strip() != sha or len(outcomes) != 1
            or len(exits) != 1 or exits[0].read_text().strip() not in {"0", "2", "3"}):
        missing.append(i)
        continue
    try:
        result = json.loads(outcomes[0].read_text())
        shard_counts = {}
        shard_lines = []
        for name in ("caught", "missed", "timeout", "unviable"):
            path = outcomes[0].parent / f"{name}.txt"
            lines = path.read_text().splitlines() if path.exists() else []
            shard_counts[name] = len(lines)
            shard_lines.extend(lines)
        if any(result[name] != shard_counts[name] for name in shard_counts) or result["total_mutants"] != len(shard_lines):
            raise ValueError("outcome lists do not match JSON")
        counts.update(shard_counts)
        observed.extend(shard_lines)
    except (ValueError, KeyError, OSError, TypeError):
        missing.append(i)
duplicates = len(observed) - len(set(observed))
complete = bool(expected) and inventory_valid and not missing and not duplicates and set(expected) == set(observed)
viable = counts["caught"] + counts["missed"] + counts["timeout"]
rate = (counts["missed"] + counts["timeout"]) / viable if viable else None
passed = complete and rate is not None and rate <= 0.05
summary = {"sha": sha, "inventory": len(expected), "counts": dict(counts), "missing_shards": missing,
           "duplicates": duplicates, "inventory_only": len(set(expected) - set(observed)),
           "outcomes_only": len(set(observed) - set(expected)), "complete": complete,
           "survivor_rate_including_timeouts": rate if complete else None, "passed": passed}
root.mkdir(exist_ok=True)
(root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary, indent=2))
sys.exit(0 if passed else 1)
