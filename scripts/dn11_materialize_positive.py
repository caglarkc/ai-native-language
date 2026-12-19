"""Evidence-only synthetic tree materializer; not product export or T2."""
import hashlib
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile

root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("independent_decoder", root / "reference/py-decoder/prust_decoder.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

cases = {
 "positive-prep-multiproject": ([(b"Cargo.toml", 0, b"a"), (b"src.rs", 0, b"a")], "598aa688df187d11d5b8c7959aa1fdbd14314a019a8e2ed9969119a5ea5f49c1"),
 "positive-prep-manifest-family": ([(b".cargo", 1, b""), (b".cargo/config", 0, b""), (b".cargo/config.toml", 0, b""), (b"Cargo.lock", 0, b""), (b"Cargo.toml", 0, b""), (b"rust-toolchain", 0, b""), (b"rust-toolchain.toml", 0, b"")], "6bca25763199516c2ba25e48059d84abc6a4446e16758d87464b374298c3bd1a"),
 "positive-prep-nested-manifest": ([(b"member", 1, b""), (b"member/.cargo", 1, b""), (b"member/.cargo/config", 0, b""), (b"member/.cargo/config.toml", 0, b"")], "1b2b07b73fb54d91415ba067d2ffb2992e3012737f7679591aa3edcc051292ad"),
}
def u(n):
    b = bytearray()
    while n >= 128:
        b.append((n & 127) | 128)
        n >>= 7
    b.append(n)
    return bytes(b)

for name, (oracle, expected_digest) in cases.items():
    packet = bytes.fromhex((root / "docs/spec/vectors" / (name + ".hex")).read_text())
    decoded = module.decode_package(packet)
    entries = decoded["entries"]
    assert [(e["path"], e["kind"], e.get("content", b"")) for e in entries] == oracle
    assert all(e["mode"] == 0 for e in entries)
    handles = []
    with tempfile.TemporaryDirectory(prefix="dn11-materialize-") as tmp:
        tmp_bytes = os.fsencode(tmp)
        try:
            for path, kind, data in oracle:
                target = tmp_bytes + b"/" + path
                if kind == 1:
                    os.mkdir(target, 0o700)
                else:
                    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
                    os.write(fd, data)
                    os.close(fd)
            seen = []
            for directory, dirs, files in os.walk(tmp_bytes, followlinks=False):
                for child in dirs + files:
                    full = os.path.join(directory, child)
                    seen.append(os.path.relpath(full, tmp_bytes))
            assert sorted(seen) == [item[0] for item in oracle]
            for path, kind, _ in oracle:
                target = tmp_bytes + b"/" + path
                fd = os.open(target, os.O_RDONLY | (os.O_DIRECTORY if kind == 1 else 0) | os.O_NOFOLLOW)
                handles.append((path, kind, fd))
            # Children first: lstat remains possible before each parent loses search permission.
            for path, kind, fd in reversed(handles):
                os.fchmod(fd, 0)
                st = os.lstat(tmp_bytes + b"/" + path)
                assert stat.S_IMODE(st.st_mode) == 0
                assert stat.S_ISDIR(st.st_mode) if kind == 1 else stat.S_ISREG(st.st_mode)
            preimage = bytearray(b"PRUST-TREE-02\0" + u(len(handles)))
            for (path, kind, fd), (_, _, expected) in zip(handles, oracle):
                st = os.fstat(fd)
                assert stat.S_IMODE(st.st_mode) == 0
                preimage.extend(u(len(path)) + path + u(kind) + u(st.st_mode & 0o111))
                if kind == 0:
                    os.lseek(fd, 0, os.SEEK_SET)
                    data = os.read(fd, len(expected) + 1)
                    assert data == expected
                    preimage.extend(hashlib.sha256(data).digest())
            actual = hashlib.sha256(preimage).hexdigest()
            assert actual == expected_digest == decoded["tree_digest"].hex()
            print(f"{name}: exact paths, types, modes, bytes and digest verified")
        finally:
            # Restore directory permissions before TemporaryDirectory cleanup.
            for _, kind, fd in handles:
                os.fchmod(fd, 0o700 if kind == 1 else 0o600)
                os.close(fd)
