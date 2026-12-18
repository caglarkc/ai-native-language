import unittest
from prust_decoder import FormatError, Reader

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

if __name__ == "__main__":
    unittest.main()
