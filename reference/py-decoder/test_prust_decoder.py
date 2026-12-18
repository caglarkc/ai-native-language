import unittest
from prust_decoder import (FormatError, Reader, tree_digest, read_string_pool, read_blob_store, read_file_table, file_table_digest, _read_chunks, framed_records, validate_manifests, validate_struct_index, validate_symbols, validate_project, validate_occurrences, validate_scopes, validate_cache, validate_report)

class ReaderTests(unittest.TestCase):
    def test_values(self):
        for encoded, expected in [(b"\x00", 0), (b"\x7f", 127),
                                  (b"\x80\x01", 128),
                                  (b"\xe5\x8e\x26", 624485),
                                  (b"\xff" * 9 + b"\x01", (1 << 64) - 1)]:
            r = Reader(encoded)
            self.assertEqual(r.u(), expected)
            r.finish()

    def test_invalid(self):
        for encoded in [b"", b"\x80", b"\x80\x00", b"\xff" * 9 + b"\x02", b"\x80" * 10]:
            with self.subTest(encoded=encoded), self.assertRaises(FormatError):
                Reader(encoded).u()

    def test_lengths_utf8_and_trailing(self):
        self.assertEqual(Reader(b"\x01a").text(), "a")
        for encoded in [b"\x02a", b"\x01\xff"]:
            with self.subTest(encoded=encoded), self.assertRaises(FormatError):
                Reader(encoded).text()
        with self.assertRaises(FormatError):
            Reader(b"x").finish()

class TreeTests(unittest.TestCase):
    def test_empty_tree_spec_preimage(self):
        self.assertEqual(tree_digest([]).hex(),
            "870b8d5acf19c4c20441d4d061f3eaa5f97efb5ec0c136bd7619a13ace9ebeaf")

    def test_invalid_order_and_paths(self):
        for entries in [[(b"../a", 1, 0, b"")], [(b"b", 1, 0, b""), (b"a", 1, 0, b"")], [(b"a", 2, 0, b"")]]:
            with self.subTest(entries=entries), self.assertRaises(FormatError):
                tree_digest(entries)

class SectionTests(unittest.TestCase):
    def test_string_pool(self):
        self.assertEqual(read_string_pool(bytes.fromhex("02 00 01 61")), [b"", b"a"])
        for value in ("02 01 61 01 61", "01 01 ff", "01 02 61", "00 00"):
            with self.subTest(value=value), self.assertRaises(FormatError):
                read_string_pool(bytes.fromhex(value))

    def test_empty_blob_and_l0_file(self):
        blob = bytes.fromhex("01 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 00 00")
        blobs = read_blob_store(blob)
        self.assertEqual(blobs, [b""])
        table = bytes.fromhex("01 01 61 00 00 00 00 00 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
        entries = read_file_table(table, blobs)
        self.assertEqual((entries[0]["path"], entries[0]["content"]), (b"a", b""))
        self.assertEqual(len(file_table_digest(entries)), 32)
        with self.assertRaises(FormatError):
            read_blob_store(blob[:-3] + b"\xff" + blob[-2:])
        with self.assertRaises(FormatError):
            read_file_table(table, [])

    def test_directory_and_symlink(self):
        table = bytes.fromhex("02 01 64 01 00 03 64 2f 6c 02 00 04 2e 2e 2f 61")
        entries = read_file_table(table, [])
        self.assertEqual(entries[1]["target"], b"../a")
        with self.assertRaises(FormatError):
            read_file_table(bytes.fromhex("01 03 64 2f 6c 02 00 01 78"), [])

    def test_one_byte_blob(self):
        import hashlib
        # SHA-256(00) is independently specified in the v0.2 example.
        h = bytes.fromhex("6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d")
        blob = b"\x01" + h + b"\x01\x01" + h + b"\x01\x00"
        self.assertEqual(read_blob_store(blob), [b"\x00"])
        with self.assertRaises(FormatError):
            read_blob_store(blob[:-1] + b"\x01")

class ChunkTests(unittest.TestCase):
    def test_l1_and_l2(self):
        import hashlib
        e1 = [{"kind": 0, "level": 1, "content_hash": hashlib.sha256(b"a").digest()}]
        e2 = [{"kind": 0, "level": 2, "content_hash": hashlib.sha256(b"a").digest()}]
        self.assertEqual(_read_chunks(bytes.fromhex("01 00 01 76 00"), [b"a"], e1, 1), {0: b"a"})
        self.assertEqual(_read_chunks(bytes.fromhex("01 00 02 00 8d 02 01 01 76 00"), [b"a"], e2, 2), {0: b"a"})
        for bad in ("01 00 01 01 76 00", "01 00 02 00 8d 02 00 01 76 00", "01 00 01 00 8d 02 01", "01 00 02 00 8d 02 01 01 76 01"):
            with self.subTest(bad=bad), self.assertRaises(FormatError):
                _read_chunks(bytes.fromhex(bad), [b"a"], e2, 2)
        with self.assertRaises(FormatError):
            _read_chunks(bytes.fromhex("01 00 01 76 00"), [b"b"], e1, 1)
        with self.assertRaises(FormatError):
            _read_chunks(bytes.fromhex("00"), [b"a"], e1, 1)

class IndexTests(unittest.TestCase):
    def test_framing_and_manifest(self):
        entries = [{"kind":0, "level":2, "content":b"a"}]
        validate_manifests(bytes.fromhex("01 07 00 00 01 00 00 01 01"), entries, [b"x"])
        for bad in ("01 08 00 00 01 00 00 01 01", "01 07 00 00 01 00 00 02 01", "01 04 00 00 00 ff"):
            with self.subTest(bad=bad), self.assertRaises(FormatError):
                validate_manifests(bytes.fromhex(bad), entries, [b"x"])

    def test_struct_and_symbol(self):
        entries = [{"kind":0, "level":2, "content":b"a"}]
        cst = {0:[(0,0,1),(1,0,1)]}
        validate_struct_index(bytes.fromhex("01 06 00 00 00 01 00 00"), entries, cst)
        validate_symbols(bytes.fromhex("01 0c 00 00 00 00 00 00 00 00 00 00 00 00"), entries, [b"x"], [0], cst, {})
        with self.assertRaises(FormatError):
            validate_struct_index(bytes.fromhex("01 06 00 01 00 01 00 00"), entries, cst)
        with self.assertRaises(FormatError):
            validate_symbols(bytes.fromhex("01 0c 01 00 00 00 00 00 00 00 00 00 00 00"), entries, [b"x"], [0], cst, {})

class ProjectTests(unittest.TestCase):
    def test_project_package_and_target(self):
        entries = [{"kind":0, "level":0, "path":b"Cargo.toml", "content":b""}]
        pool = [b"name"]
        # package(id 0, names 0, file 0, edition 1), target(id 0, package 0, lib)
        data = bytes.fromhex("02 06 00 00 00 00 00 01 07 01 00 00 00 00 00 01")
        self.assertEqual(len(validate_project(data, entries, pool)[1]), 1)
        for bad in ("01 06 00 01 00 00 00 01", "01 07 01 00 00 00 00 00 01"):
            with self.subTest(bad=bad), self.assertRaises(FormatError):
                validate_project(bytes.fromhex(bad), entries, pool)

class SemanticTests(unittest.TestCase):
    def test_occurrence_scope_cache(self):
        entries = [{"kind":0, "level":2, "path":b"a", "content":b"a"}]
        contexts = [0]
        validate_occurrences(bytes.fromhex("01 09 00 00 00 00 01 01 00 10 01"), entries, contexts, {0:[(0,1,118)]}, {})
        validate_scopes(bytes.fromhex("01 09 00 00 00 00 00 01 00 00 00"), entries, contexts, {})
        validate_cache(bytes.fromhex("01 01 06 00 00 00 00 01 00"), entries, [b"a"], contexts)
        validate_cache(bytes.fromhex("02 ff ff"), entries, [], contexts)
        with self.assertRaises(FormatError):
            validate_occurrences(bytes.fromhex("01 09 00 00 00 00 01 00 00 10 01"), entries, contexts, {0:[(0,1,118)]}, {})
        with self.assertRaises(FormatError):
            validate_scopes(bytes.fromhex("01 09 00 00 01 00 00 01 00 00 00"), entries, contexts, {})
        with self.assertRaises(FormatError):
            validate_cache(bytes.fromhex("01 01 06 00 00 00 00 02 00"), entries, [b"a"], contexts)

class ReportTests(unittest.TestCase):
    def test_l0_and_unknown_report(self):
        entries = [{"kind":0, "level":0, "path":b"x.rs", "content":b""}]
        validate_report(bytes.fromhex("01 03 05 00 07"), entries, [], True, set())
        with self.assertRaises(FormatError):
            validate_report(bytes.fromhex("00"), entries, [], True, set())
        with self.assertRaises(FormatError):
            validate_report(bytes.fromhex("01 03 05 00 07"), entries, [], False, set())
        unknown = {(0,2,0,1)}
        validate_report(bytes.fromhex("01 05 06 00 02 00 01"), [], [], False, unknown)
        with self.assertRaises(FormatError):
            validate_report(bytes.fromhex("00"), [], [], False, unknown)

if __name__ == "__main__":
    unittest.main()
