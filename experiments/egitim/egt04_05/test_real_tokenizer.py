import os
import unittest
import harness as h

@unittest.skipUnless(os.getenv("EGT04_TOKENIZER_DIR"), "official tokenizer files not configured")
class RealTokenizerTest(unittest.TestCase):
    def test_official_prefix_eos_and_mask(self):
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(os.environ["EGT04_TOKENIZER_DIR"],
                                             local_files_only=True, trust_remote_code=False)
        prompt, completion = h.request({"id":"sample", "before":"fn f() {}",
                        "after":"fn f() { }", "instruction":"edit"}, "fixture-v1")
        result = h.encode(tok, prompt, completion)
        self.assertEqual(result["input_ids"][-1], tok.eos_token_id)
        self.assertEqual(result["labels"][-1], tok.eos_token_id)
        self.assertIn(-100, result["labels"])
        repair = h.user_turn(prompt, "error[E0000]: sample")
        self.assertEqual(h.encode(tok, repair, completion)["labels"][-1], tok.eos_token_id)

if __name__ == "__main__": unittest.main()
