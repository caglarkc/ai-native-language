import copy
import tempfile
import unittest
from pathlib import Path
import integration_harness as h

class ReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = h.load(h.FIXTURES)
    def row(self, case):
        tree = case["tree"]
        result = h.effective_tree(case)
        raw = tree[case["binding"]["file"]].encode()
        target = case["binding"]["target_unique_utf8"].encode()
        start = raw.find(target)
        return {"id":case["id"], "terminal":case["expected"]["terminal"], "last_stage":case["expected"]["last_stage"], "publications":case["expected"]["publications"], "base_tree":tree, "original_after":tree, "result_tree":result, "target_span":[start,start+len(target)], "base_digest":h.tree_digest(tree), "result_digest":h.tree_digest(result), "group":case.get("observations")}
    def test_all_synthetic_receipts_still_blocked(self):
        report={"pins":{name:"a"*64 for name in h.PINS}, "observations":[self.row(c) for c in self.fixtures["cases"]]}
        self.assertEqual(h.validate_report(self.fixtures,report),"blocked")
    def test_missing_is_blocked(self):
        self.assertEqual(h.validate_report(self.fixtures,{"pins":{},"observations":[]}),"blocked")
    def test_altered_output_and_boolean_publications(self):
        case=self.fixtures["cases"][0]; row=copy.deepcopy(self.row(case)); row["result_tree"]["src/lib.rs"] += "x"
        with self.assertRaises(h.Invalid): h.validate_case(case,row)
        row=copy.deepcopy(self.row(case)); row["publications"]=True
        with self.assertRaises(h.Invalid): h.validate_case(case,row)
    def test_extra_file_wrong_digest_and_span(self):
        case=self.fixtures["cases"][0]
        for field,value in [("base_digest","0"*64),("target_span",[0,1])]:
            row=copy.deepcopy(self.row(case)); row[field]=value
            with self.assertRaises(h.Invalid): h.validate_case(case,row)
        row=copy.deepcopy(self.row(case)); row["result_tree"]["extra"]="x"
        with self.assertRaises(h.Invalid): h.validate_case(case,row)
    def test_group_and_duplicate_case(self):
        case=next(c for c in self.fixtures["cases"] if c["id"]=="race"); row=self.row(case); row["group"]={}
        with self.assertRaises(h.Invalid): h.validate_case(case,row)
        row=self.row(self.fixtures["cases"][0])
        with self.assertRaises(h.Invalid): h.validate_report(self.fixtures,{"pins":{},"observations":[row,row]})
    def test_group_bool_and_rollback_are_rejected(self):
        case=next(c for c in self.fixtures["cases"] if c["id"]=="race")
        row=copy.deepcopy(self.row(case)); row["group"]["group_publications"]=True
        with self.assertRaises(h.Invalid): h.validate_case(case,row)
        for ident in ("race", "replay"):
            case=next(c for c in self.fixtures["cases"] if c["id"]==ident)
            row=copy.deepcopy(self.row(case)); row["result_tree"]=case["tree"]; row["result_digest"]=h.tree_digest(case["tree"])
            with self.assertRaises(h.Invalid): h.validate_case(case,row)
    def test_duplicate_json_and_bad_pins(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"r.json"; path.write_text('{"x":1,"x":2}',encoding="utf-8")
            with self.assertRaises(h.Invalid): h.load(path)
        with self.assertRaises(h.Invalid): h.validate_report(self.fixtures,{"pins":{"codec":"bad"},"observations":[]})

if __name__ == "__main__": unittest.main()
