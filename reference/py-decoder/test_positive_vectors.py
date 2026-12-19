"""Positive-only clean-room vectors: no negative tests or fuzzing."""
import hashlib
import json
from pathlib import Path
import unittest
from prust_decoder import (
    _cst_spans,
    _symbols_by_context,
    decode_package,
    validate_cache,
    validate_macro_arguments,
    validate_occurrences,
    validate_report,
    validate_scopes,
    validate_struct_index,
    validate_symbols,
)
ROOT=Path(__file__).resolve().parents[2] / "docs/spec/vectors"
def load_json(name):
    return json.loads((ROOT / name).read_text())


def load_hex(name):
    return bytes.fromhex((ROOT / name).read_text())


def sha(data):
    return hashlib.sha256(data).digest()
def u(n):
    out = []
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    return bytes(out + [n])
def field(data):
    return u(len(data)) + data

def large_packet(n):
    content = b"x" * n
    digest = sha(content)
    chunks = [content[:1048576]] + ([content[1048576:]] if n > 1048576 else [])
    sections = {i:b"\0" for i in list(range(2,13)) + [14]}
    sections[3] = b"\x01" + digest + u(n) + u(len(chunks)) + b"".join(sha(c) + field(c) for c in chunks)
    sections[4] = b"\x01" + field(b"large.bin") + b"\0" * 5 + digest
    tree_preimage = b"PRUST-TREE-02\0\x01" + field(b"large.bin") + b"\0\0" + digest
    ids = sorted(sections)
    prefix = (b"PRUST02\0\0\x02" + field(b"1") + field(b"1") + b"\x01" + sha(tree_preimage)
              + b"\0\x01" + field(b"x86_64-unknown-linux-gnu") + b"\0\0\0" + u(len(ids)))
    start = 0
    while True:
        offset = start
        directory = b""
        for kind in ids:
            value = sections[kind]
            directory += u(kind) + b"\x01" + u(offset) + u(len(value)) + sha(value)
            offset += len(value)
        new = len(prefix) + len(directory)
        if new == start:
            break
        start = new
    return prefix + directory + b"".join(sections[k] for k in ids)


class PositiveVectors(unittest.TestCase):
    def test_normal_full_packets(self):
        expected={
          "empty-project.hex": [],
          "linked-noncore.hex": [b"a.rs"],
          "empty-rs-l2.hex": [b"e.rs"],
          "raw-dir-symlink.hex": [b"d",b"d/a",b"d/l"],
          "mixed-core-l1.hex": [b"bom.rs",b"comment.rs",b"crlf.rs",b"main.rs",b"x\xff.rs"],
          "positive-prep-multiproject.hex": [b"Cargo.toml",b"src.rs"],
          "positive-prep-manifest-family.hex": [b".cargo",b".cargo/config",b".cargo/config.toml",b"Cargo.lock",b"Cargo.toml",b"rust-toolchain",b"rust-toolchain.toml"],
          "positive-prep-nested-manifest.hex": [b"member",b"member/.cargo",b"member/.cargo/config",b"member/.cargo/config.toml"],
        }
        for name,paths in expected.items():
            with self.subTest(name=name):
                entries = decode_package(load_hex(name))["entries"]
                self.assertEqual([entry["path"] for entry in entries], paths)
                if name == "linked-noncore.hex":
                    self.assertEqual(entries[0]["content"], b"a")

    def test_large_positive_recipes(self):
        expected = [
            (1048576, 1049240, "cca0462980cad0d75fa6a06c385724999ccec4359083a035e5a6acc59742fa3c", "7b91d3f6fb3680512805d77e049351693c0d6b0506111479b7f32a5c1f16cb5c"),
            (1048577, 1049274, "ba8e88a50b37949de16b294f6d3b0dc6770a72ed56709c88d6a64253c15a42f6", "1c2a147f6f4edb610c4d143e3aa1da94389143be902ccdcda813b0faf3bb22c7"),
        ]
        for size, packet_length, packet_sha, tree_sha in expected:
            with self.subTest(size=size):
                packet = large_packet(size)
                self.assertEqual((len(packet), sha(packet).hex()), (packet_length, packet_sha))
                result = decode_package(packet)
                self.assertEqual(result["tree_digest"].hex(), tree_sha)
                self.assertEqual(result["entries"][0]["content"], b"x" * size)

    def test_struct_index_positive_classes(self):
        profile = load_json("positive-struct-index.json")
        pool = [b"a"]
        entries=[{"kind":0,"level":2,"path":b"a.rs","content":bytes.fromhex(profile["content_hex"])}]
        cst_bytes = bytes.fromhex(profile["cst_hex"])
        index = bytes.fromhex(profile["struct_index_hex"])
        self.assertEqual({row["class"] for row in profile["rows"]},set(range(14)))
        cst=_cst_spans(cst_bytes,pool)
        validate_struct_index(index, entries, cst)
        validate_macro_arguments(index, cst_bytes, cst)

    def test_import_report_positive_tags(self):
        entries=[{"kind":0,"level":2,"path":b"A","content":b"a"},
                 {"kind":0,"level":2,"path":b"a","content":b"a"},
                 {"kind":0,"level":0,"path":b"x.rs","content":b""}]
        rows=load_json("positive-import-report.json")
        self.assertEqual([r["tag"] for r in rows],list(range(7)))
        for row in rows:
            tag=row["tag"]
            with self.subTest(tag=tag):
                validate_report(bytes.fromhex(row["positive_hex"]),entries,[b"tool"],tag==5,{(0,2,0,0)} if tag==6 else set())

    def test_cache_positive_tags(self):
        entries=[{"kind":0,"level":0,"path":b"a.rs","content":b"a"}]
        validate_cache(bytes.fromhex(load_json("positive-semantic-cache.json")["valid_v1_hex"]),entries,[b"a",b"b",b"c",b"d"],[0])

    def test_two_context_symbol_scope_occurrence(self):
        profile = load_json("positive-two-context.json")
        def data(key):
            return bytes.fromhex(profile[key])
        entries = [{"kind": 0, "level": 2, "path": b"a.rs", "content": b"a"}]
        pool = [b"a"]
        contexts = [0, 0]
        cst=_cst_spans(data("cst"),pool)
        validate_symbols(data("symbols"),entries,pool,contexts,cst,{})
        symbols=_symbols_by_context(data("symbols"))
        self.assertEqual(symbols,{(0,0):0,(1,0):0})
        validate_scopes(data("scopes"),entries,contexts,symbols)
        validate_occurrences(data("occurrences"),entries,contexts,{0:[(0,1,118)]},symbols)

    def test_unresolved_occurrence_positive(self):
        entries=[{"kind":0,"level":2,"path":b"a.rs","content":b"a"}]
        validate_occurrences(load_hex("positive-unresolved-occurrence.hex"),entries,[0],{0:[(0,1,118)]},{})

if __name__ == "__main__":
    unittest.main()
