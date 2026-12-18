"""Pinned publisher digests; verification reads local files and never downloads."""
import hashlib
import json
import stat
from pathlib import Path

REPOSITORY = "mistralai/Mistral-Nemo-Instruct-2407"
REVISION = "04d8a90549d23fc6bd7f642064003592df51e9b3"
DIGESTS = {
    "config.json": "8a42669219f4caadedb891be88c34712572573d42b3d02d665d527f92d94ddfe",
    "generation_config.json": "c052c7f6082ca59fbee5478371f6dd18cbd9ec059b657f8081ff165deb9ea0fa",
    "special_tokens_map.json": "6fa06efa2785e450051989a6f8fb4416b10149ded485ddd3f127a40734f5cfd0",
    "tokenizer_config.json": "67f3aeef765b7d78012a081dba98efd4900cd2bac24eac182296841c7e2aef2a",
    "tokenizer.json": "e11c71726323d33da7b8d6f6f269f1988931c0a52b7122bcdd8c05042974e0db",
    "model.safetensors.index.json": "f14ac27ce39aa8652e83b8e3a9c59babba2831711e5b31512c1f96bfeeee09cf",
}
SHARDS = dict(zip(
    [f"model-{i:05d}-of-00005.safetensors" for i in range(1, 6)],
    ["37597b50c825674e56ff1b058f0d148b57dcbc1c39727b641a87ffbf247886ec",
     "cec7e36f1451270477569401d5c06af9df8f12da341ff446322796979a30d88b",
     "fd68cdd7584ed9bdb5d891cd72fe05abbb50b6ad2860d147786d27a15f764aaa",
     "02a05716064ca298c767b7accf9aed9153f9e090eff4605b871de005ce7ce3a9",
     "f41f0dd6989345ad1f29d6ab341cbf965bec0954bd90884913ff4cb1b8cc8402"]))
DIGESTS.update(SHARDS)

def verify(directory, revision):
    if revision != REVISION:
        raise ValueError("revision mismatch")
    root = Path(directory)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("invalid root")
    entries = {p.name: p for p in root.iterdir()}
    if set(entries) != set(DIGESTS):
        raise ValueError("file set mismatch")
    for name, expected in DIGESTS.items():
        path = entries[name]
        if path.is_symlink() or not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode):
            raise ValueError("invalid file")
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        if h.hexdigest() != expected:
            raise ValueError("hash mismatch: " + name)
    index = json.loads(entries["model.safetensors.index.json"].read_text())
    if set(index["weight_map"].values()) != set(SHARDS):
        raise ValueError("index shard mismatch")
    return True
