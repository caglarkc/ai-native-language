"""Fetch only pinned public tokenizer metadata for isolated CI; no weights."""
import hashlib
import os
from pathlib import Path
import urllib.request

BASE = "https://huggingface.co/mistralai/Mistral-Nemo-Instruct-2407/resolve/04d8a90549d23fc6bd7f642064003592df51e9b3/"
DIGESTS = {
    "config.json":"8a42669219f4caadedb891be88c34712572573d42b3d02d665d527f92d94ddfe",
    "special_tokens_map.json":"6fa06efa2785e450051989a6f8fb4416b10149ded485ddd3f127a40734f5cfd0",
    "tokenizer_config.json":"67f3aeef765b7d78012a081dba98efd4900cd2bac24eac182296841c7e2aef2a",
    "tokenizer.json":"e11c71726323d33da7b8d6f6f269f1988931c0a52b7122bcdd8c05042974e0db",
}

def main():
    root = Path(os.environ["EGT04_TOKENIZER_DIR"])
    root.mkdir(parents=True, exist_ok=True)
    for name, digest in DIGESTS.items():
        with urllib.request.urlopen(BASE + name, timeout=60) as response:
            data = response.read(12 * 1024 * 1024 + 1)
        if len(data) > 12 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("tokenizer digest or size mismatch: " + name)
        (root / name).write_bytes(data)

if __name__ == "__main__": main()
