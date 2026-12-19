"""Independently fixed section vectors for STRUCT_INDEX classes."""
import json
from pathlib import Path
import unittest
from prust_decoder import FormatError, _cst_spans, validate_struct_index, validate_macro_arguments
ROOT=Path(__file__).resolve().parents[2]
def read_fixture():return json.loads((ROOT / "docs/spec/vectors/prep-struct-index.json").read_text())
class StructIndexVectors(unittest.TestCase):
    def test_classes_and_typed_negatives(self):
        f=read_fixture(); cst_data=bytes.fromhex(f["cst_hex"]); pool=[b"a"]
        entries=[{"kind":0,"level":2,"path":b"a.rs","content":bytes.fromhex(f["content_hex"])}]
        cst=_cst_spans(cst_data,pool);index=bytes.fromhex(f["struct_index_hex"])
        self.assertEqual({x["class"] for x in f["rows"]},set(range(14)))
        validate_struct_index(index,entries,cst);validate_macro_arguments(index,cst_data,cst)
        with self.assertRaisesRegex(FormatError,"struct flags"):
            validate_struct_index(bytes.fromhex(f["bad_flags_hex"]),entries,cst)
        orphan=bytes.fromhex(f["orphan_hex"])
        validate_struct_index(orphan,entries,cst)
        with self.assertRaisesRegex(FormatError,"without owner"):
            validate_macro_arguments(orphan,cst_data,cst)
if __name__ == "__main__":unittest.main()
