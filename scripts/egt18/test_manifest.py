import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
from unittest.mock import patch
import gzip
from blackbox import compare_output, make_overlay, parse_check, DRIVER, DRIVER_SHA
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

    def test_blackbox_boundary_and_cardinality(self):
        raw = json.dumps(self.doc).encode()
        nonce = 'b' * 32
        check = gzip.decompress(make_overlay(raw, nonce, 'fixed', 'v1', self.base, 'check', ()))
        self.assertNotIn(b'input/cases\0', check)
        self.assertNotIn(b'input/driver.rs\0', check)
        final = gzip.decompress(make_overlay(raw, nonce, 'fixed', 'v1', self.base, 'final', [('one', 2, 3)], DRIVER, DRIVER_SHA))
        self.assertIn(b'one,2,3\n', final)
        self.assertNotIn(b'secret-expected-canary', final)
        self.assertNotIn(b'4294967279', final)
        with self.assertRaises(ValueError):
            make_overlay(raw, nonce, 'fixed', 'v1', self.base, 'final', [('one', 2, 3)], DRIVER, '0' * 64)
        with self.assertRaises(ValueError):
            make_overlay(raw, nonce, 'fixed', 'v1', self.base, 'check', (), DRIVER, DRIVER_SHA)
        prefix = b'EGT18_CASE:' + nonce.encode() + b':one:5\n'
        status = b'EGT18_RESULT:' + nonce.encode() + b':PASS:PASS\n'
        self.assertEqual(compare_output(prefix + status, nonce, {'one': 5}), ('PASS', 'PASS'))
        self.assertEqual(compare_output(prefix + status, nonce, {'one': 7}), ('PASS', 'FAIL'))
        check_status = b'EGT18_RESULT:' + nonce.encode() + b':PASS:NOT_RUN\n'
        self.assertEqual(parse_result(check_status, nonce), ('PASS', 'NOT_RUN'))
        self.assertEqual(parse_check(check_status, nonce), ('PASS', 'NOT_RUN'))
        with self.assertRaises(ValueError):
            parse_check(status, nonce)
        self.assertEqual(compare_output(check_status, nonce, {'one': 5}), ('FAIL', 'FAIL'))
        for output in (status, prefix + prefix + status, prefix.replace(b'one', b'other') + status):
            with self.assertRaises(ValueError):
                compare_output(output, nonce, {'one': 5})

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

    def test_optimized_mode_rejects_invalid_kernel_and_budget(self):
        directory = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            source, output = Path(tmp) / 'invalid', Path(tmp) / 'Image'
            source.write_bytes(b'not a kernel')
            bad_kernel = subprocess.run([sys.executable, '-O', str(directory / 'unpack-kernel.py'), str(source), str(output)], capture_output=True)
            self.assertNotEqual(bad_kernel.returncode, 0)
            self.assertFalse(output.exists())
            bad_budget = subprocess.run([sys.executable, '-O', str(directory / 'disk_budget.py'), 'bytes', str(5 * 1024**3)], capture_output=True)
            self.assertNotEqual(bad_budget.returncode, 0)


if __name__ == '__main__':
    unittest.main()
