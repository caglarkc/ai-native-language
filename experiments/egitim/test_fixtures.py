import copy
import os
import subprocess
import sys
import unittest
import fixtures

class FixtureTests(unittest.TestCase):
    def test_pinned_manifest(self):
        rows = list(fixtures.records())
        self.assertEqual(len(rows), 144)
        self.assertEqual(fixtures.validate(rows), '40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42')

    def test_reject_family_leakage(self):
        rows = list(fixtures.records())
        leaked = copy.deepcopy(rows[0])
        leaked.update(split='dev', id='leaked')
        with self.assertRaises(ValueError):
            fixtures.validate(rows + [leaked])

    def test_reject_normalized_cross_split_leakage(self):
        rows = list(fixtures.records())
        leaked = copy.deepcopy(rows[0])
        leaked.update(split='dev', family='different', id='leaked', lineage='project-original-v2/different')
        with self.assertRaises(ValueError):
            fixtures.validate(rows + [leaked])

    def test_reject_noop_and_rights(self):
        rows = list(fixtures.records())
        rows[0]['after'] = rows[0]['before']
        with self.assertRaises(ValueError):
            fixtures.validate(rows)
        rows = list(fixtures.records())
        rows[0]['rights'] = 'unknown'
        with self.assertRaises(ValueError):
            fixtures.validate(rows)

    def test_optimized_python_still_rejects(self):
        script = "import fixtures; r=list(fixtures.records()); r[0]['after']=r[0]['before']; fixtures.validate(r)"
        result = subprocess.run([sys.executable, '-O', '-c', script], cwd=os.path.dirname(__file__), capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ValueError', result.stderr)

if __name__ == '__main__':
    unittest.main()
