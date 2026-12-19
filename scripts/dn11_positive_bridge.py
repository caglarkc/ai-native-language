"""Convert pinned positive JSON fields to named hex inputs for the Rust evidence example."""
import json
from pathlib import Path
import sys

source, dest = map(Path, sys.argv[1:3])
dest.mkdir(parents=True, exist_ok=False)
def emit(name, value):
    raw = bytes.fromhex(value)
    (dest / (name + ".hex")).write_text(raw.hex(" ") + "\n", encoding="ascii")
def read(name):
    return json.loads((source / name).read_text(encoding="utf-8"))
struct = read("positive-struct-index.json")
emit("struct-cst", struct["cst_hex"])
emit("struct-index", struct["struct_index_hex"])
emit("struct-content", struct["content_hex"])
reports = read("positive-import-report.json")
assert sorted(r["tag"] for r in reports) == list(range(7))
for record in reports:
    emit("report-" + str(record["tag"]), record["positive_hex"])
cache = read("positive-semantic-cache.json")
emit("cache-v1", cache["valid_v1_hex"])
context = read("positive-two-context.json")
for key in ("symbols", "scopes", "occurrences", "cst"):
    emit("context-" + key, context[key])
emit("unresolved", (source / "positive-unresolved-occurrence.hex").read_text(encoding="ascii"))
print("positive section bridge: 16 named inputs")
