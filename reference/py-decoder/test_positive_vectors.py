"""Positive-only clean-room vectors: no negative tests or fuzzing."""
import json
from pathlib import Path
import unittest
from prust_decoder import (decode_package, _cst_spans, validate_struct_index,
    validate_macro_arguments, validate_report, validate_cache, validate_symbols,
    validate_scopes, validate_occurrences, _symbols_by_context)
ROOT=Path(__file__).resolve().parents[2] / "docs/spec/vectors"
def load_json(name): return json.loads((ROOT/name).read_text())
def load_hex(name): return bytes.fromhex((ROOT/name).read_text())

class PositiveVectors(unittest.TestCase):
    def test_normal_full_packets(self):
        expected={
          "empty-project.hex": [],
          "empty-rs-l2.hex": [b"e.rs"],
          "raw-dir-symlink.hex": [b"d",b"d/a",b"d/l"],
          "mixed-core-l1.hex": [b"bom.rs",b"comment.rs",b"crlf.rs",b"main.rs",b"x\xff.rs"],
          "positive-prep-multiproject.hex": [b"Cargo.toml",b"src.rs"],
          "positive-prep-manifest-family.hex": [b".cargo",b".cargo/config",b".cargo/config.toml",b"Cargo.lock",b"Cargo.toml",b"rust-toolchain",b"rust-toolchain.toml"],
          "positive-prep-nested-manifest.hex": [b"member",b"member/.cargo",b"member/.cargo/config",b"member/.cargo/config.toml"],
        }
        for name,paths in expected.items():
            with self.subTest(name=name):
                self.assertEqual([e["path"] for e in decode_package(load_hex(name))["entries"]],paths)

    def test_struct_index_positive_classes(self):
        f=load_json("positive-struct-index.json");pool=[b"a"]
        entries=[{"kind":0,"level":2,"path":b"a.rs","content":bytes.fromhex(f["content_hex"])}]
        cst_bytes=bytes.fromhex(f["cst_hex"]);index=bytes.fromhex(f["struct_index_hex"])
        self.assertEqual({r["class"] for r in f["rows"]},set(range(14)))
        cst=_cst_spans(cst_bytes,pool)
        validate_struct_index(index,entries,cst);validate_macro_arguments(index,cst_bytes,cst)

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
        f=load_json("positive-two-context.json");data=lambda k:bytes.fromhex(f[k])
        entries=[{"kind":0,"level":2,"path":b"a.rs","content":b"a"}];pool=[b"a"];contexts=[0,0]
        cst=_cst_spans(data("cst"),pool)
        validate_symbols(data("symbols"),entries,pool,contexts,cst,{})
        symbols=_symbols_by_context(data("symbols"))
        self.assertEqual(symbols,{(0,0):0,(1,0):0})
        validate_scopes(data("scopes"),entries,contexts,symbols)
        validate_occurrences(data("occurrences"),entries,contexts,{0:[(0,1,118)]},symbols)

    def test_unresolved_occurrence_positive(self):
        entries=[{"kind":0,"level":2,"path":b"a.rs","content":b"a"}]
        validate_occurrences(load_hex("positive-unresolved-occurrence.hex"),entries,[0],{0:[(0,1,118)]},{})

if __name__ == "__main__": unittest.main()
