import copy
import unittest
import fixtures

class FixtureTests(unittest.TestCase):
    def test_pinned_manifest(self):
        rows = list(fixtures.records())
        self.assertEqual(len(rows), 64)
        self.assertEqual(fixtures.validate(rows), 'e50d6da02d62e63c69a9817f5224363f86e602a21fb053577b401be5340aeb50')

    def test_reject_family_leakage(self):
        rows = list(fixtures.records())
        leaked = copy.deepcopy(rows[0])
        leaked['split'] = 'dev'
        with self.assertRaises(AssertionError):
            fixtures.validate(rows + [leaked])

    def test_reject_normalized_cross_split_leakage(self):
        rows = list(fixtures.records())
        leaked = copy.deepcopy(rows[0])
        leaked.update(split='dev', family='different', before=rows[1]['before'])
        with self.assertRaises(AssertionError):
            fixtures.validate(rows + [leaked])

    def test_reject_noop(self):
        rows = list(fixtures.records())
        rows[0]['after'] = rows[0]['before']
        with self.assertRaises(AssertionError):
            fixtures.validate(rows)

if __name__ == '__main__':
    unittest.main()
