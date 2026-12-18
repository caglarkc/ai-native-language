import unittest
import sft

class TestGate(unittest.TestCase):
    def test_gate_requires_exact_named_fingerprints(self):
        good = {name:"a"*64 for name in sft.GATES}
        sft.validate_gate_fingerprints(good)
        with self.assertRaises(ValueError): sft.validate_gate_fingerprints({})
        good["egt02"] = "passed"
        with self.assertRaises(ValueError): sft.validate_gate_fingerprints(good)

if __name__ == "__main__": unittest.main()
