import copy
import unittest
from unittest.mock import patch

import t9_receipt as v

REV = 'a' * 40
BINARY = 'b' * 64
BINARY_PATH = '/build/prust'


def fake():
    rows = []
    for i, name in enumerate(v.FIXTURES):
        expected = v.fixture(name)
        source = f'/case{i}/source'
        export = f'/case{i}/export'
        artifact = f'/case{i}/result.prust'
        digest = 'c' * 64

        def phase(cmd, inp, out):
            return {
                'argv': [BINARY_PATH, cmd, inp, out],
                'input': inp,
                'output': out,
                'artifact_sha256': digest,
                'exit_code': 0,
            }

        rows.append({
            'fixture': name,
            'fixture_hashes': list(v.FIXTURES[name][:2]),
            'source_root': source,
            'export_root': export,
            'source_tree': {'entries': expected['entries'], 'digest': expected['tree_digest_hex']},
            'export_tree': {'entries': copy.deepcopy(expected['entries']),
                            'digest': expected['tree_digest_hex']},
            'artifact': {'path': artifact, 'sha256': digest},
            'import': phase('import', source, artifact),
            'export': phase('export', artifact, export),
            'cargo': {
                'cwd': export,
                'argv': ['cargo', 'test', '--locked', '--offline', '--workspace'],
                'exit_code': 0,
                'output': (f'test tests::{v.FIXTURES[name][2]} ... ok\n'
                           'test result: ok. 1 passed; 0 failed'),
            },
        })
    return {
        'origin': 'synthetic',
        'schema': 't9-roundtrip-observation-v1',
        'fixture_commit': v.PIN,
        'revision': REV,
        'binary_sha256': BINARY,
        'binary_path': BINARY_PATH,
        'toolchain': '1.100.1',
        'cases': rows,
    }


class Contract(unittest.TestCase):
    def setUp(self):
        self.r = fake()

    def valid(self):
        return v.validate(self.r, REV, BINARY)

    def cli(self):
        argv = ['t9_receipt', '--receipt', 'fake.json', '--revision', REV,
                '--binary-sha256', BINARY]
        with patch.object(v, 'load', return_value=self.r), patch('sys.argv', argv):
            return v.main()

    def test_fake_structure_only(self):
        self.assertIn('provenance', self.valid())

    def test_cli_blocks_synthetic(self):
        self.assertEqual(self.cli(), 2)

    def test_cli_rejects_unknown_origin(self):
        self.r['origin'] = 'unknown'
        self.assertEqual(self.cli(), 1)

    def test_missing(self):
        del self.r['cases'][0]['cargo']
        with self.assertRaises(v.Blocked):
            self.valid()

    def test_tree_bytes(self):
        self.r['cases'][0]['export_tree']['entries'][0]['content_hex'] = '00'
        with self.assertRaises(v.Reject):
            self.valid()

    def test_digest(self):
        self.r['cases'][0]['source_tree']['digest'] = '0' * 64
        with self.assertRaises(v.Reject):
            self.valid()

    def test_roots(self):
        self.r['cases'][0]['export_root'] = self.r['cases'][0]['source_root']
        with self.assertRaises(v.Reject):
            self.valid()

    def test_artifact_link(self):
        self.r['cases'][0]['export']['artifact_sha256'] = 'd' * 64
        with self.assertRaises(v.Reject):
            self.valid()

    def test_artifact_in_tree(self):
        for tree in ('source_root', 'export_root'):
            for suffix in ('', '/result.prust'):
                with self.subTest(tree=tree, suffix=suffix):
                    self.r = fake()
                    row = self.r['cases'][0]
                    row['artifact']['path'] = row[tree] + suffix
                    with self.assertRaises(v.Reject):
                        self.valid()

    def test_both_phase_executables(self):
        for phase in ('import', 'export'):
            with self.subTest(phase=phase):
                self.r = fake()
                self.r['cases'][0][phase]['argv'][0] = '/other/prust'
                with self.assertRaises(v.Reject):
                    self.valid()

    def test_exit_failure(self):
        self.r['cases'][0]['import']['exit_code'] = 1
        with self.assertRaises(v.Reject):
            self.valid()

    def test_cargo_cwd(self):
        self.r['cases'][0]['cargo']['cwd'] = self.r['cases'][0]['source_root']
        with self.assertRaises(v.Reject):
            self.valid()

    def test_zero_cargo(self):
        self.r['cases'][0]['cargo']['output'] = 'test result: ok. 0 passed; 0 failed'
        with self.assertRaises(v.Reject):
            self.valid()

    def test_unanchored_summary(self):
        output = self.r['cases'][0]['cargo']['output']
        self.r['cases'][0]['cargo']['output'] = output.replace('test result:', 'fake test result:')
        with self.assertRaises(v.Reject):
            self.valid()

    def test_cargo_failure_output(self):
        for failure in ('test other ... FAILED', 'test result: FAILED. 1 passed; 1 failed',
                        'test result: ok. 1 passed; 1 failed'):
            with self.subTest(failure=failure):
                self.r = fake()
                self.r['cases'][0]['cargo']['output'] += '\n' + failure
                with self.assertRaises(v.Reject):
                    self.valid()

    def test_revision(self):
        with self.assertRaises(v.Reject):
            v.validate(self.r, 'd' * 40, BINARY)

    def test_duplicate(self):
        with self.assertRaises(v.Reject):
            v.json.loads('{"x":1,"x":2}', object_pairs_hook=v.unique)

    def test_missing_case(self):
        self.r['cases'].pop()
        with self.assertRaises(v.Blocked):
            self.valid()


if __name__ == '__main__':
    unittest.main()
