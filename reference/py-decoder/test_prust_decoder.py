import unittest
from prust_decoder import FormatError, Reader, tree_digest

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

if __name__ == "__main__":
    unittest.main()
