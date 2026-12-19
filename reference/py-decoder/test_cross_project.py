"""Manually selected project records; synthetic files, no Rust oracle."""
import unittest
from prust_decoder import FormatError, validate_project

def hx(s): return bytes.fromhex(s)

class CrossProjectTests(unittest.TestCase):
    def setUp(self):
        self.files=[
            {"kind":0,"path":b"Cargo.toml","content":b"", "level":0},
            {"kind":0,"path":b"src.rs","content":b"mod z", "level":0},
            {"kind":0,"path":b"z/Cargo.toml","content":b"", "level":0},
            {"kind":0,"path":b"z/lib.rs","content":b"", "level":0},
        ]
        self.pool=[b"pkg",b"z"]
        # Tags sorted, each ID contiguous: two packages, two targets, two
        # memberships, then cross-file link F1 -> F3.
        self.data=hx("07 "
            "06 00 00 00 00 00 01 "
            "06 00 01 01 00 02 01 "
            "07 01 00 00 00 00 01 01 "
            "07 01 01 01 00 01 03 01 "
            "05 04 00 01 00 00 "
            "05 04 01 03 01 01 "
            "08 05 00 01 00 05 00 04 01")

    def test_two_packages_cross_file_link(self):
        groups=validate_project(self.data,self.files,self.pool)
        self.assertEqual([len(g) for g in groups],[2,2,0,0,2,1])

    def test_missing_cross_file_and_target(self):
        # Last optional target F3 is encoded 4; 5 points past the file table.
        bad=bytearray(self.data);bad[-2]=5
        with self.assertRaisesRegex(FormatError,"file reference"):
            validate_project(bad,self.files,self.pool)
        # First membership target ID 0 -> 2, which is absent.
        bad=bytearray(self.data);marker=hx("05 04 00 01 00 00");i=bad.index(marker);bad[i+4]=2
        with self.assertRaisesRegex(FormatError,"target reference"):
            validate_project(bad,self.files,self.pool)

if __name__ == "__main__": unittest.main()
