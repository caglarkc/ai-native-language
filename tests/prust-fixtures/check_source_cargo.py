#!/usr/bin/env python3
"""Offline execution of two hand-authored fixtures, separate from converter tests."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def u(n):
    result = bytearray()
    while n >= 128:
        result.append((n & 127) | 128)
        n >>= 7
    result.append(n)
    return bytes(result)


def run(name):
    base = Path("tests/prust-fixtures/project") / name
    recipe = json.loads((base / "input/recipe.json").read_text())
    expected = json.loads((base / "expect.json").read_text())
    entries = recipe["entries"]
    assert entries == expected["entries"]
    with tempfile.TemporaryDirectory(prefix="dn23-source-") as tmp:
        source = Path(tmp) / "source"
        source.mkdir()
        for e in sorted(entries, key=lambda x: bytes.fromhex(x["path_hex"]).count(b"/")):
            p = source / bytes.fromhex(e["path_hex"]).decode("utf-8")
            if e["kind"] == "directory":
                p.mkdir()
            else:
                assert e["kind"] == "file"
                p.write_bytes(bytes.fromhex(e["content_hex"]))
            p.chmod(int(e["mode"], 8))
        pre = bytearray(b"PRUST-TREE-02\0" + u(len(entries)))
        for e in entries:
            rawpath = bytes.fromhex(e["path_hex"])
            p = source / rawpath.decode("utf-8")
            st = p.lstat()
            pre.extend(u(len(rawpath)) + rawpath + u(0 if e["kind"] == "file" else 1) + u(st.st_mode & 0o111))
            if e["kind"] == "file":
                pre.extend(hashlib.sha256(p.read_bytes()).digest())
        assert pre.hex() == expected["tree_digest_preimage_hex"]
        assert hashlib.sha256(pre).hexdigest() == expected["tree_digest_hex"]
        env = os.environ.copy()
        env["CARGO_TARGET_DIR"] = str(Path(tmp) / "target")
        env["CARGO_NET_OFFLINE"] = "true"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "--workspace"], cwd=source, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True)
        print(result.stdout, end="")
        passed = sum(int(x) for x in re.findall(r"test result: ok\. (\d+) passed", result.stdout))
        if passed < 1:
            raise AssertionError("zero executed tests")
        print(f"PASS {name}: {passed} tests; source tree digest verified before cargo")

for fixture in ("roundtrip-package-assertion", "roundtrip-workspace-path-dependency"):
    run(fixture)
