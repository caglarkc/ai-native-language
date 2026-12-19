"""Hand-chosen section records, independent of decoder output."""
import unittest
from prust_decoder import (FormatError, _cst_spans, validate_struct_index,
    validate_macro_arguments, validate_project, validate_manifests,
    validate_manifest_coverage, validate_symbols, validate_scopes)

def hx(s): return bytes.fromhex(s)

class NoncoreRecords(unittest.TestCase):
    def setUp(self):
        self.files = [{"path":b"Cargo.toml", "kind":0, "level":2, "content":b"a"}]
        self.pool = [b"a"]
        # SOURCE_FILE -> FN -> IDENT("a"); token is [0,1).
        self.cst_data = hx("01 00 03 00 8d 02 01 00 66 01 01 76 00")
        self.cst = _cst_spans(self.cst_data, self.pool)
        self.index = hx("02 06 00 00 00 01 02 00 06 00 01 00 01 0d 00")
        self.project = hx("02 06 00 00 00 00 00 01 07 01 00 00 00 00 00 01")
        self.manifest = hx("01 07 00 00 01 00 00 01 01")
        self.symbol = hx("01 0c 00 00 00 00 00 01 02 01 00 00 00 00")
        self.scope = hx("01 0a 00 00 00 00 00 01 00 01 00 00")

    def test_positive_7_to_10(self):
        validate_struct_index(self.index, self.files, self.cst)
        validate_macro_arguments(self.index, self.cst_data, self.cst)
        validate_project(self.project, self.files, self.pool)
        validate_manifests(self.manifest, self.files, self.pool)
        validate_manifest_coverage(self.manifest, self.files)
        validate_symbols(self.symbol, self.files, self.pool, [0], self.cst, {})
        validate_scopes(self.scope, self.files, [0], {(0,0):0})

    def test_project_distinct_tags_and_refs(self):
        # Package 0, lib target 0, feature 0, path dependency 0,
        # file/module membership 0, and mod link 0.
        data = hx("06 06 00 00 00 00 00 01 07 01 00 00 00 00 00 01 "
                  "06 02 00 00 00 01 00 06 03 00 00 00 01 00 "
                  "05 04 00 00 00 00 08 05 00 00 00 01 00 01 00")
        groups = validate_project(data,self.files,self.pool)
        self.assertEqual([len(g) for g in groups],[1,1,1,1,1,1])
        # Same tag 4, target 1 rather than existing target 0.
        bad = hx("03 06 00 00 00 00 00 01 07 01 00 00 00 00 00 01 05 04 00 00 01 00")
        with self.assertRaisesRegex(FormatError,"target reference"):
            validate_project(bad,self.files,self.pool)

    def test_manifest_path_variants(self):
        for path, kind in [(b"Cargo.lock",1),(b".cargo/config",2),
                           (b".cargo/config.toml",2),(b"rust-toolchain",3),
                           (b"rust-toolchain.toml",3)]:
            entries=[{"kind":0,"path":path,"level":0,"content":b""}]
            record=bytes([1,3,0,kind,0])
            with self.subTest(path=path):
                validate_manifests(record,entries,self.pool)
                validate_manifest_coverage(record,entries)
                with self.assertRaises(FormatError): validate_manifest_coverage(hx("00"),entries)

    def test_symbol_l1_and_external(self):
        entries=[{"kind":0,"level":1,"path":b"a.rs","content":b"a"}]
        # L1 token ordinal 0, no scope, syntactic origin.
        l1=hx("01 0c 00 00 00 00 00 01 01 00 00 00 00 01")
        # external has no local definition, origin=2.
        external=hx("01 0c 00 01 26 00 00 00 00 00 00 00 00 02")
        validate_symbols(l1,entries,self.pool,[0],{}, {0:1})
        validate_symbols(external,entries,self.pool,[0],{}, {0:1})
        with self.assertRaisesRegex(FormatError,"token definition"):
            validate_symbols(l1,entries,self.pool,[0],{}, {0:0})

    def test_invalid_ancestry(self):
        orphan = hx("01 06 00 01 00 01 0d 00")
        with self.assertRaisesRegex(FormatError, "without owner"):
            validate_macro_arguments(orphan, self.cst_data, self.cst)

    def test_overlapping_macro_arguments(self):
        cst = hx("01 00 04 00 8d 02 01 00 66 01 00 66 01 01 76 00")
        index = hx("03 06 00 00 00 01 02 00 06 00 01 00 01 0d 00 06 00 02 00 01 0d 00")
        with self.assertRaisesRegex(FormatError, "overlapping"):
            validate_macro_arguments(index, cst, _cst_spans(cst, self.pool))

    def test_invalid_manifest_coverage(self):
        for wrong in (hx("00"),hx("01 03 00 01 00")):
            with self.subTest(wrong=wrong), self.assertRaises(FormatError):
                validate_manifest_coverage(wrong, self.files)

    def test_invalid_symbol_location_and_scope(self):
        bad = hx("01 0c 00 00 00 00 00 01 03 01 00 00 00 00")
        with self.assertRaisesRegex(FormatError, "definition is token"):
            validate_symbols(bad, self.files, self.pool, [0], self.cst, {})
        with self.assertRaisesRegex(FormatError, "reciprocity"):
            validate_scopes(hx("00"), self.files, [0], {(0,0):0})

if __name__ == "__main__": unittest.main()
