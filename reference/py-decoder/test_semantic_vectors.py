"""Hand-chosen 11–14 section records; not complete package goldens."""
import unittest
from prust_decoder import FormatError, validate_occurrences, validate_scopes, validate_cache, validate_report

def hx(s): return bytes.fromhex(s)

class SemanticRecordVectors(unittest.TestCase):
    def setUp(self):
        self.files = [
            {"kind":0,"level":2,"path":b"A","content":b"a"},
            {"kind":0,"level":2,"path":b"a","content":b"a"},
            {"kind":0,"level":0,"path":b"x.rs","content":b""},
        ]
        self.contexts = [0]
        self.tokens = {0:[(0,1,118)],1:[(0,1,118)]}

    def test_occurrences_bound_and_unresolved(self):
        # Context, file, token, span, tag, binding, role, flags.
        bound = hx("01 09 00 00 00 00 01 00 00 01 00")
        unresolved = hx("01 09 00 00 00 00 01 01 00 10 01")
        validate_occurrences(bound,self.files,self.contexts,self.tokens,{(0,0):None})
        validate_occurrences(unresolved,self.files,self.contexts,self.tokens,{})
        with self.assertRaisesRegex(FormatError,"binding"):
            validate_occurrences(bound,self.files,self.contexts,self.tokens,{})
        bad_span = hx("01 09 00 00 00 00 02 01 00 10 01")
        with self.assertRaises(FormatError):
            validate_occurrences(bad_span,self.files,self.contexts,self.tokens,{})

    def test_scope_cross_file_and_order(self):
        # Root F0, child F1: span containment is not compared across files.
        records = hx("02 0a 00 00 00 00 00 01 00 01 00 00 0a 00 01 01 01 00 01 03 01 01 00")
        validate_scopes(records,self.files,self.contexts,{(0,0):0,(0,1):1})
        # Roots sorted in reverse path order (a before A).
        reverse = hx("02 09 00 00 00 01 00 01 00 00 00 09 00 01 00 00 00 01 00 00 00")
        with self.assertRaisesRegex(FormatError,"sibling order"):
            validate_scopes(reverse,self.files,self.contexts,{})
        # Child must follow its parent and stay within same-file parent span.
        bad_parent = hx("01 09 00 00 01 00 00 01 00 00 00")
        with self.assertRaises(FormatError):
            validate_scopes(bad_parent,self.files,self.contexts,{})

    def test_occurrence_l1_context_isolation(self):
        files=[{"kind":0,"level":1,"path":b"a.rs","content":b"a"}]
        bound=hx("01 09 01 00 00 00 01 00 00 01 00")
        validate_occurrences(bound,files,[0,0],{0:[(0,1,118)]},{(1,0):None})
        with self.assertRaisesRegex(FormatError,"binding"):
            validate_occurrences(bound,files,[0,0],{0:[(0,1,118)]},{(0,0):None})

    def test_scope_same_file_and_preorder(self):
        files=[{"kind":0,"level":2,"path":b"a", "content":b"abcd"}]
        # Root [0,1), same-file child [0,2) violates containment.
        bad_span=hx("02 09 00 00 00 00 00 01 00 00 00 09 00 01 01 00 00 02 03 00 00")
        with self.assertRaisesRegex(FormatError,"scope span"):
            validate_scopes(bad_span,files,self.contexts,{})
        # root, its sibling root, then first root child violates preorder.
        bad_order=hx("03 09 00 00 00 00 00 04 00 00 00 09 00 01 00 00 01 04 00 00 00 09 00 02 01 00 00 01 03 00 00")
        with self.assertRaisesRegex(FormatError,"scope preorder"):
            validate_scopes(bad_order,files,self.contexts,{})

    def test_cache_tags_and_unknown(self):
        data = hx("01 04 06 00 00 00 00 01 00 06 00 01 00 00 01 00 06 00 02 00 00 01 00 06 00 03 00 00 01 00")
        validate_cache(data,self.files,[b"value"],self.contexts)
        validate_cache(hx("02 ff ff"),self.files,[],self.contexts)
        with self.assertRaises(FormatError):
            validate_cache(hx("01 01 06 00 04 00 00 01 00"),self.files,[b"value"],self.contexts)

    def test_report_all_tags(self):
        # tags 0..6: downgrade, FIFO, unresolved count, version, ASCII case,
        # L0 Rust file, unknown kind; report order is logical numeric tag order.
        data = hx("07 06 00 00 02 01 01 00 04 01 01 78 00 03 02 00 01 03 03 00 00 03 04 00 01 03 05 02 07 05 06 00 02 00 00")
        validate_report(data,self.files,[b"tool"],True,{(0,2,0,0)})
        with self.assertRaisesRegex(FormatError,"missing import report"):
            validate_report(hx("00"),self.files,[b"tool"],True,{(0,2,0,0)})
        with self.assertRaises(FormatError):
            validate_report(hx("01 03 05 02 07"),self.files,[b"tool"],False,set())
        with self.assertRaises(FormatError):
            validate_report(hx("01 05 06 00 02 00 01"),self.files,[b"tool"],False,set())

if __name__ == "__main__": unittest.main()
