import unittest
import sft
import harness as h
from test_harness import FakeTokenizer

class TestGate(unittest.TestCase):
    def test_gate_requires_exact_named_fingerprints(self):
        good = {name:"a"*64 for name in sft.GATES}
        sft.validate_gate_fingerprints(good)
        with self.assertRaises(ValueError): sft.validate_gate_fingerprints({})
        good["egt02"] = "passed"
        with self.assertRaises(ValueError): sft.validate_gate_fingerprints(good)

    def test_split_duplicate_and_data_mutation_rejected(self):
        train = next(r for r in h._approved_rows().values() if r["split"] == "train")
        dev = next(r for r in h._approved_rows().values() if r["split"] == "dev")
        tok = FakeTokenizer()
        tr = h.encode_training(tok, h.training_example(train, "rev"))
        dv = h.encode_training(tok, h.dev_example(dev, "rev"))
        sft.validate_dataset([tr], [dv], tok)
        with self.assertRaises(ValueError): sft.validate_dataset([dv], [tr], tok)
        with self.assertRaises(ValueError): sft.validate_dataset([tr, tr], [dv], tok)
        bad = {**tr, "input_ids": tr["input_ids"][:-1]}
        with self.assertRaises(ValueError): sft.validate_dataset([bad], [dv], tok)

if __name__ == "__main__": unittest.main()
