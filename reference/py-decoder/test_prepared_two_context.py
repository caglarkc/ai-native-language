"""Manual two-context symbols/scopes/occurrences section records."""
import json
from pathlib import Path
import unittest
from prust_decoder import FormatError, _cst_spans, validate_symbols, validate_scopes, validate_occurrences, _symbols_by_context
ROOT=Path(__file__).resolve().parents[2]
def fixture():return json.loads((ROOT / "docs/spec/vectors/prep-two-context.json").read_text())
class TwoContextRecords(unittest.TestCase):
    def test_context_links_and_typed_negatives(self):
        f=fixture(); data=lambda k:bytes.fromhex(f[k]); pool=[b"a"]
        entries=[{"kind":0,"level":2,"path":b"a.rs","content":b"a"}]
        contexts=[0,0]; cst=_cst_spans(data("cst"),pool); tokens={0:[(0,1,118)]}
        validate_symbols(data("symbols"),entries,pool,contexts,cst,{})
        symbols=_symbols_by_context(data("symbols"))
        self.assertEqual(symbols,{(0,0):0,(1,0):0})
        validate_scopes(data("scopes"),entries,contexts,symbols)
        validate_occurrences(data("occurrences"),entries,contexts,tokens,symbols)
        missing=dict(symbols);del missing[(1,0)]
        with self.assertRaisesRegex(FormatError,"occurrence binding"):
            validate_occurrences(data("occurrences"),entries,contexts,tokens,missing)
        with self.assertRaisesRegex(FormatError,"scope membership"):
            validate_scopes(data("scopes"),entries,contexts,missing)
        # Second context scope omits reciprocal member while preserving framing.
        missing_member=bytes.fromhex("02 0a 00 00 00 00 00 01 00 01 00 00 09 01 00 00 00 00 01 00 00 00")
        with self.assertRaisesRegex(FormatError,"reciprocity"):
            validate_scopes(missing_member,entries,contexts,symbols)
if __name__ == "__main__":unittest.main()
