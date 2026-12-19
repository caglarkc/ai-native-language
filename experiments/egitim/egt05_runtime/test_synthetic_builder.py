import unittest
import synthetic_builder as s

class TestSynthetic(unittest.TestCase):
    def test_representative_context_and_partial_batch(self):
        for updates in range(2, 9):
            rows = s.synthetic_rows(updates)
            self.assertEqual(len(rows), updates * 4 - 1)
            self.assertEqual(len(rows[0]["input_ids"]), 2048)
            self.assertEqual(rows[0]["labels"][:1664], [-100] * 1664)
            self.assertEqual(rows[0]["labels"][-1], 2)
            self.assertEqual(len({r["metadata"]["synthetic_id"] for r in rows}), len(rows))

    def test_limits(self):
        for value in (0, 1, 9, True, "2"):
            with self.assertRaises(ValueError): s.synthetic_rows(value)

if __name__ == "__main__": unittest.main()
