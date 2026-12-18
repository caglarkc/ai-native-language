import json
import os
import sys
import unittest
from pathlib import Path
import harness as h
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fixtures

@unittest.skipUnless(os.getenv("EGT04_TOKENIZER_DIR"), "official tokenizer files not configured")
class RealTokenizerTest(unittest.TestCase):
    def test_all_train_rows_and_repair(self):
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(os.environ["EGT04_TOKENIZER_DIR"],
                                             local_files_only=True, trust_remote_code=False, fix_mistral_regex=False)
        h.configure_tokenizer(tok)
        for value in ("", "Rust", "Turkish: \u0130stanbul", "Japanese: \u65e5\u672c\u8a9e"):
            print("TOKEN_VECTOR", repr(value), tok.encode(value, add_special_tokens=False))
        with self.assertRaises(ValueError):
            h.encode(tok, "task", "")
        rows = [row for row in fixtures.records() if row["split"] == "train"]
        accepted, rejected = 0, []
        for row in rows:
            example = h.training_example(row, "fixture-v1")
            action = json.loads(example["completion"])
            op = action["operations"][0]
            before = row["before"].encode("utf-8")
            after = before[:op["start"]] + op["replacement"].encode("utf-8") + before[op["end"]:]
            self.assertEqual(after.decode("utf-8"), row["after"])
            for repair in (False, True):
                try:
                    result = h.encode_training(tok, example, repair=repair)
                except ValueError as error:
                    rejected.append((row["id"], repair, str(error)))
                    continue
                self.assertEqual(result["labels"][-1], tok.eos_token_id)
                self.assertEqual(result["metadata"], example["metadata"])
                accepted += 1
        print("EGT01 train rows:", len(rows), "encoded turns:", accepted, "rejected:", rejected)
        self.assertEqual(len(rows), 128)
        self.assertEqual(rejected, [])
        self.assertEqual(accepted, 256)

if __name__ == "__main__": unittest.main()
