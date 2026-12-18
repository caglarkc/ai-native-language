import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import gzip
from manifest import apply_manifest
from overlay import build_overlay
from result import parse_result
from runner import run_trusted
from trial import run_trial


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.base = 'aébc'.encode()
        self.doc = {'schema_version': 1, 'fixture_id': 'fixed', 'revision': 'v1',
                    'base_sha256': hashlib.sha256(self.base).hexdigest(),
                    'operations': [{'path': 'src/lib.rs', 'start': 1, 'end': 3, 'replacement': 'X'}]}

    def apply(self, doc):
        return apply_manifest(json.dumps(doc).encode(), self.base, 'fixed', 'v1')

    def test_valid_utf8_bytes(self):
        self.assertEqual(self.apply(self.doc), b'aXbc')
        self.assertEqual(self.base, 'aébc'.encode())

    def test_rejections_are_atomic(self):
        for change in ('hash', 'revision', 'path', 'split_utf8', 'overlap', 'boolean'):
            d = json.loads(json.dumps(self.doc))
            if change == 'hash': d['base_sha256'] = '0' * 64
            if change == 'revision': d['revision'] = 'wrong'
            if change == 'path': d['operations'][0]['path'] = '../lib.rs'
            if change == 'split_utf8': d['operations'][0]['start'] = 2
            if change == 'overlap': d['operations'].append(dict(d['operations'][0]))
            if change == 'boolean': d['operations'][0]['start'] = True
            with self.subTest(change=change), self.assertRaises((ValueError, UnicodeError)):
                self.apply(d)
            self.assertEqual(self.base, 'aébc'.encode())

    def test_duplicate_keys_and_truncation(self):
        for raw in (b'{"schema_version":1,"schema_version":1}', b'{"schema_version":'):
            with self.assertRaises(ValueError):
                apply_manifest(raw, self.base, 'fixed', 'v1')

    def test_finite_bounded_result(self):
        nonce = 'a' * 32
        line = b'EGT18_RESULT:' + nonce.encode() + b':PASS:PASS\n'
        self.assertEqual(parse_result(b'noise\n' + line, nonce), ('PASS', 'PASS'))
        for data in (b'', line + line, line[:-1], line[:-5], line.replace(b'PASS:PASS', b'PASS:MAYBE'), b'x' * (128 * 1024 + 1)):
            with self.assertRaises(ValueError):
                parse_result(data, nonce)

    def test_oracle_separate_and_hash_checked_before_start(self):
        raw = json.dumps(self.doc).encode()
        oracle = b'#[test] fn oracle() {}\n'
        overlay = gzip.decompress(build_overlay(raw, 'a' * 32, 'fixed', 'v1', self.base, oracle))
        self.assertIn(b'input/oracle.rs\0', overlay)
        self.assertIn(oracle, overlay)
        with patch('trial.run_trusted') as start:
            with self.assertRaises(ValueError):
                run_trial(raw, '/nonexistent', '/nonexistent', '', '', 'fixed', 'v1', self.base, oracle,
                          hashlib.sha256(self.base).hexdigest(), '0' * 64)
            start.assert_not_called()

    def test_runner_fail_closed(self):
        nonce = 'a' * 32
        with tempfile.TemporaryDirectory() as directory:
            launcher = Path(directory) / 'stub'
            for body, expected in (
                (f'print("EGT18_RESULT:{nonce}:PASS:PASS")', ('PASS', 'PASS')),
                (f'print("EGT18_RESULT:{nonce}:PASS:PASS\\nEGT18_RESULT:{nonce}:PASS:PASS")', None),
                ('print("x" * 140000)', None),
                ('import time; time.sleep(3)', None),
            ):
                launcher.write_text('#!/usr/bin/python3\n' + body + '\n')
                os.chmod(launcher, 0o700)
                if expected:
                    self.assertEqual(run_trusted(launcher, 'unused', 'unused', nonce, timeout=1), expected)
                else:
                    with self.assertRaises(ValueError):
                        run_trusted(launcher, 'unused', 'unused', nonce, timeout=1)


if __name__ == '__main__':
    unittest.main()
