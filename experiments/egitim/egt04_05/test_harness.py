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

class TestHarness(unittest.TestCase):
    def test_utf8_offsets(self):
        prompt, answer = h.request({"id":"one", "before":"é", "after":"abc", "instruction":"edit"}, "rev")
        action = json.loads(answer)
        self.assertEqual(action["operations"][0]["end"], 2)
        self.assertIn(action["base_sha256"], prompt)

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

    def test_repair_bound(self):
        self.assertEqual(h.user_turn("a", "warning"), "a\nSanitized cargo check diagnostic:\nwarning")
        with self.assertRaises(ValueError): h.user_turn("a", "x"*4097)

if __name__ == "__main__": unittest.main()
