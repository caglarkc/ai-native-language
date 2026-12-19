"""Manual IMPORT_REPORT vectors; independent of Rust and decoder output."""
import json
from pathlib import Path
import unittest
from prust_decoder import FormatError, validate_report
ROOT=Path(__file__).resolve().parents[2]
def read_fixture():
    return json.loads((ROOT / "docs/spec/vectors/prep-import-report.json").read_text())
class ImportReportVectors(unittest.TestCase):
    def test_all_tags_and_typed_negatives(self):
        entries=[{"kind":0,"level":2,"path":b"A","content":b"a"},
                 {"kind":0,"level":2,"path":b"a","content":b"a"},
                 {"kind":0,"level":0,"path":b"x.rs","content":b""}]
        rows=read_fixture()
        self.assertEqual([r["tag"] for r in rows],list(range(7)))
        for row in rows:
            tag=row["tag"];sema=(tag==5);unknown={(0,2,0,0)} if tag==6 else set()
            with self.subTest(tag=tag,case="positive"):
                validate_report(bytes.fromhex(row["positive_hex"]),entries,[b"tool"],sema,unknown)
            with self.subTest(tag=tag,case="negative"), self.assertRaisesRegex(FormatError,row["error"]):
                validate_report(bytes.fromhex(row["negative_hex"]),entries,[b"tool"],sema,unknown)
if __name__ == "__main__":unittest.main()
