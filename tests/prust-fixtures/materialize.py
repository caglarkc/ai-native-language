#!/usr/bin/env python3
"""Materialize recipe inputs in an isolated temp tree; never run project code."""
import json
import os
import stat
import sys
import tempfile

class Unsupported(Exception):
    pass

def validate(entries):
    seen = {}
    for entry in entries:
        path = bytes.fromhex(entry["path_hex"])
        parts = path.split(b"/")
        if not path or any(part in (b"", b".", b"..") or b"\0" in part for part in parts):
            raise ValueError("invalid path")
        if path in seen:
            raise ValueError("duplicate path")
        if entry["kind"] not in ("directory", "file", "symlink"):
            raise ValueError("unknown kind")
        seen[path] = entry["kind"]
    for path in seen:
        parts = path.split(b"/")
        for i in range(1, len(parts)):
            if seen.get(b"/".join(parts[:i])) != "directory":
                raise ValueError("missing or non-directory parent")
    return seen

def content(entry):
    if "content_hex" in entry:
        return bytes.fromhex(entry["content_hex"])
    parts = entry["content_parts"]
    result = bytearray()
    for part in parts:
        raw = bytes.fromhex(part["hex"])
        count = part["repeat"]
        if not isinstance(count, int) or count < 0 or len(raw) * count > 11000000 - len(result):
            raise ValueError("fixture exceeds materialization bound")
        result.extend(raw * count)
    return bytes(result)

def run(recipe):
    entries = recipe["entries"]
    validate(entries)
    with tempfile.TemporaryDirectory(prefix="prust-fixture-") as tmp:
        root = os.fsencode(tmp)
        ordered = sorted(entries, key=lambda e: (bytes.fromhex(e["path_hex"]).count(b"/"), bytes.fromhex(e["path_hex"])))
        try:
            for entry in ordered:
                path = os.path.join(root, bytes.fromhex(entry["path_hex"]))
                kind = entry["kind"]
                if kind == "directory":
                    os.mkdir(path, 0o700)
                elif kind == "file":
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                    with os.fdopen(fd, "wb") as out:
                        out.write(content(entry))
                else:
                    os.symlink(bytes.fromhex(entry["target_hex"]), path)
            for entry in reversed(ordered):
                if entry["kind"] != "symlink" and "mode" in entry:
                    os.chmod(os.path.join(root, bytes.fromhex(entry["path_hex"])), int(entry["mode"], 8))
            for entry in ordered:
                path = os.path.join(root, bytes.fromhex(entry["path_hex"]))
                st = os.lstat(path)
                kind = entry["kind"]
                assert {"file":stat.S_ISREG,"directory":stat.S_ISDIR,"symlink":stat.S_ISLNK}[kind](st.st_mode)
                if "mode" in entry:
                    assert stat.S_IMODE(st.st_mode) == int(entry["mode"], 8)
                if kind == "file":
                    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
                    with os.fdopen(fd, "rb") as inp:
                        assert inp.read() == content(entry)
                elif kind == "symlink":
                    assert os.readlink(path) == bytes.fromhex(entry["target_hex"])
        except (OSError, NotImplementedError) as exc:
            raise Unsupported(str(exc)) from exc

def main():
    try:
        validate([{"path_hex":"2e2e2f78", "kind":"file"}])
    except ValueError:
        pass
    else:
        raise AssertionError("negative traversal check failed")
    for recipe_path in sys.argv[1:]:
        with open(recipe_path, encoding="utf-8") as src:
            recipe = json.load(src)
        try:
            run(recipe)
        except Unsupported as exc:
            print(f"UNSUPPORTED {recipe_path}: {exc}")
            continue
        print(f"PASS {recipe_path}")

if __name__ == "__main__":
    main()
