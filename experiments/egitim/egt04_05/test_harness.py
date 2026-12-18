import json
import unittest
import harness as h

class FakeTokenizer:
    bos_token_id, eos_token_id, pad_token_id = 1, 2, 10
    def apply_chat_template(self, messages, tokenize, add_generation_prompt):
        ids = [1] + [100 + ord(c) for c in messages[0]["content"]] + [3]
        if len(messages) == 2:
            ids += [100 + ord(c) for c in messages[1]["content"]] + [2]
        return ids

def fixture():
    return dict(next(row for row in h._approved_rows().values() if row["split"] == "train"))

class TestHarness(unittest.TestCase):
    def test_utf8_offsets_and_metadata(self):
        row = fixture()
        example = h.training_example(row, "rev")
        action = json.loads(example["completion"])
        self.assertEqual(action["operations"][0]["end"], len(row["before"].encode("utf-8")))
        self.assertIn(action["base_sha256"], example["prompt"])
        self.assertEqual(example["metadata"]["family"], row["family"])
        raw = row["before"].encode()
        op = action["operations"][0]
        self.assertEqual((raw[:op["start"]] + op["replacement"].encode() + raw[op["end"]:]).decode(), row["after"])
        self.assertEqual(example["prompt"], h.eval_prompt({k:row[k] for k in ("id","before","instruction")}, "rev"))

    def test_eval_ref_and_dev_training_rejected(self):
        row = fixture()
        with self.assertRaises(ValueError): h.eval_prompt(row, "rev")
        dev = dict(next(r for r in h._approved_rows().values() if r["split"] == "dev"))
        with self.assertRaises(ValueError): h.training_example(dev, "rev")
        self.assertEqual(h.dev_example(dev, "rev")["metadata"]["split"], "dev")
        row["before"] += "x"
        with self.assertRaises(ValueError): h.training_example(row, "rev")
        unicode_prompt = h.eval_prompt({"id":"unicode", "before":"\\u00e9", "instruction":"edit"}, "rev")
        self.assertTrue(unicode_prompt)
        self.assertEqual(h._training_target("u", "rev", chr(0xE9), "x")["operations"][0]["end"], 2)

    def test_mask_and_padding(self):
        tok = FakeTokenizer()
        a = h.encode(tok, "abc", "def")
        b = h.encode(tok, "a", "b")
        out = h.collate([a, b], lambda x:x)
        self.assertEqual(a["labels"][-1], 2)
        self.assertEqual(a["labels"][:5], [-100]*5)
        self.assertEqual(out["labels"][1][-1], -100)
        self.assertEqual(out["input_ids"][1][-1], 10)

    def test_context_overflow_and_bad_pad(self):
        tok = FakeTokenizer()
        with self.assertRaises(ValueError): h.encode(tok, "x"*1700, "a")
        tok.pad_token_id = 2
        with self.assertRaises(ValueError): h.encode(tok, "x", "a")

    def test_prefix_mismatch_rejected(self):
        tok = FakeTokenizer()
        original = tok.apply_chat_template
        def bad(messages, **kwargs):
            data = original(messages, **kwargs)
            if len(messages) == 2: data[1] = 99
            return data
        tok.apply_chat_template = bad
        with self.assertRaises(ValueError): h.encode(tok, "x", "a")

    def test_repair_is_fixed_status_only(self):
        session = h.PromptSession("a")
        with self.assertRaises(ValueError): session.repair("hidden test failed")
        self.assertEqual(session.repair("cargo_check_failed"), "a\ncargo check failed")
        with self.assertRaises(ValueError): session.repair("cargo_check_failed")

if __name__ == "__main__": unittest.main()
