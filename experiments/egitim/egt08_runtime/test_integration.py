import unittest
from pathlib import Path
from unittest.mock import Mock
import integration

class Harness:
    def training_example(self,row,revision): return (row,revision)
    def dev_example(self,row,revision): return (row,revision)
    def encode_training(self,tokenizer,example): return example
class Tests(unittest.TestCase):
    def test_exact_data_and_validator(self):
        rows=[{"split":"train"} for _ in range(128)]+[{"split":"dev"} for _ in range(16)]
        sft=Mock(); a,b=integration.prepare_data(rows,None,Harness(),sft,"v")
        self.assertEqual((len(a),len(b)),(128,16)); sft.validate_dataset.assert_called_once()
        rows[0]={"split":"dev"}
        with self.assertRaises(ValueError): integration.prepare_data(rows,None,Harness(),sft,"v")
    def test_missing_runtime_is_fail_closed(self):
        with self.assertRaises(integration.IntegrationUnavailable): integration.start_production()
        with self.assertRaises(ValueError): integration.validate_prerequisites(Path("relative"),None,None,None,None,None,None,None,Mock(),Mock())
if __name__ == "__main__": unittest.main()
