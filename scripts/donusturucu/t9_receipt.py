#!/usr/bin/env python3
"""Check recorded observations without executing or accessing observed paths."""
import argparse
import hashlib
import json
import posixpath
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / 'tests/prust-fixtures/project'
PIN = '8318f3ebb256178e7b7efc6d2d3209683871fa81'
FIXTURES = {
    'roundtrip-package-assertion': (
        '9737738c2d6d8c3528888cc8c4eedc06e13b906b85657fac6b94703e5d8f08e7',
        '6b7b2aa38ae5da02534f1a47afd1d0abbc18d75a332f240b1e9dea3efe7318fe',
        'adds_signed',
    ),
    'roundtrip-workspace-path-dependency': (
        'b67ab024b3e91a397725277aa39746c2dfea7b5454837a3538de3a3aedbfc2d0',
        '31c39041309dbfb3df1710414efdddbcdebe8d70b29420db294cf93fb53fa8f4',
        'calls_producer',
    ),
}


class Blocked(Exception):
    pass


class Reject(Exception):
    pass


def require(obj, key):
    if not isinstance(obj, dict):
        raise Reject('expected object')
    if key not in obj or obj[key] is None:
        raise Blocked('missing ' + key)
    return obj[key]


def check(ok, message):
    if not ok:
        raise Reject(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, 'duplicate JSON key')
        result[key] = value
    return result


def load(path):
    try:
        return json.loads(path.read_text(encoding='utf8'), object_pairs_hook=unique)
    except FileNotFoundError as exc:
        raise Blocked('missing file') from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise Reject('unreadable JSON') from exc


def hash64(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def root(value):
    return (
        isinstance(value, str)
        and value.startswith('/')
        and value != '/'
        and posixpath.normpath(value) == value
    )


def inside(path, tree):
    return path == tree or path.startswith(tree + '/')


def fixture(name):
    check(name in FIXTURES, 'unknown fixture')
    docs = []
    for filename, digest in zip(('input/recipe.json', 'expect.json'), FIXTURES[name][:2]):
        try:
            data = (ROOT / name / filename).read_bytes()
        except OSError as exc:
            raise Blocked('fixture data unavailable') from exc
        check(hashlib.sha256(data).hexdigest() == digest, 'fixture pin mismatch')
        docs.append(json.loads(data, object_pairs_hook=unique))
    recipe, expected = docs
    check(recipe['entries'] == expected['entries'], 'fixture expectations mismatch')
    preimage = bytes.fromhex(expected['tree_digest_preimage_hex'])
    check(hashlib.sha256(preimage).hexdigest() == expected['tree_digest_hex'],
          'fixture digest mismatch')
    return expected


def validate_phase(row, key, binary_path, input_path, output_path, digest):
    phase = require(row, key)
    argv = require(phase, 'argv')
    check(isinstance(argv, list) and len(argv) >= 2, key + ' argv')
    check(all(isinstance(x, str) and x for x in argv), key + ' argv')
    check(argv[0] == binary_path and argv[1] == key, key + ' executable/command')
    for path in (input_path, output_path):
        check(any(x == path or x.endswith('=' + path) for x in argv[2:]),
              key + ' argv paths')
    check(require(phase, 'input') == input_path, key + ' input')
    check(require(phase, 'output') == output_path, key + ' output')
    check(require(phase, 'artifact_sha256') == digest, key + ' artifact')
    exit_code = require(phase, 'exit_code')
    check(type(exit_code) is int and exit_code == 0, key + ' failed')


def validate_cargo(row, export, expected, test_name):
    cargo = require(row, 'cargo')
    check(require(cargo, 'cwd') == export, 'cargo cwd')
    check(require(cargo, 'argv') == [
        'cargo', 'test', '--locked', '--offline', '--workspace'
    ], 'cargo command')
    exit_code = require(cargo, 'exit_code')
    check(type(exit_code) is int and exit_code == 0, 'cargo failed')
    output = require(cargo, 'output')
    check(isinstance(output, str), 'cargo output')
    check(not re.search(r'(?m)^test result: FAILED\.|^test .+ \.\.\. FAILED\s*$', output),
          'cargo failure in output')
    counts = re.findall(r'(?m)^test result: ok\. (\d+) passed; (\d+) failed(?:;|$)', output)
    check(all(int(failed) == 0 for _, failed in counts), 'cargo failure in summary')
    minimum = expected['offline_test_expectation']['minimum_executed_tests']
    check(sum(int(passed) for passed, _ in counts) >= minimum, 'insufficient passed tests')
    pattern = r'(?m)^test (?:[\w:]+::)?' + re.escape(test_name) + r' \.\.\. ok\s*$'
    check(re.search(pattern, output) is not None, 'expected passing test absent')


def validate(report, revision, binary):
    check(isinstance(revision, str) and re.fullmatch(r'[0-9a-f]{40}', revision) is not None,
          'invalid expected revision')
    check(hash64(binary), 'invalid expected binary SHA-256')
    check(require(report, 'schema') == 't9-roundtrip-observation-v1', 'schema')
    check(require(report, 'fixture_commit') == PIN, 'fixture commit')
    check(require(report, 'revision') == revision, 'revision')
    check(require(report, 'binary_sha256') == binary, 'binary identity')
    binary_path = require(report, 'binary_path')
    check(root(binary_path), 'binary path')
    check(require(report, 'toolchain') == '1.100.1', 'toolchain')
    rows = require(report, 'cases')
    check(isinstance(rows, list), 'cases')
    if len(rows) < 2:
        raise Blocked('missing fixture case')
    check(len(rows) == 2, 'unexpected case count')
    seen = set()
    for row in rows:
        name = require(row, 'fixture')
        check(isinstance(name, str) and name in FIXTURES and name not in seen,
              'fixture identity')
        seen.add(name)
        expected = fixture(name)
        check(require(row, 'fixture_hashes') == list(FIXTURES[name][:2]), 'fixture hashes')
        source = require(row, 'source_root')
        export = require(row, 'export_root')
        check(root(source) and root(export), 'roots')
        check(not inside(source, export) and not inside(export, source), 'overlapping roots')
        for key in ('source_tree', 'export_tree'):
            tree = require(row, key)
            check(require(tree, 'entries') == expected['entries'], key + ' entries')
            check(require(tree, 'digest') == expected['tree_digest_hex'], key + ' digest')
        artifact = require(row, 'artifact')
        path = require(artifact, 'path')
        digest = require(artifact, 'sha256')
        check(root(path) and hash64(digest), 'artifact')
        check(not inside(path, source) and not inside(path, export), 'artifact in tree')
        validate_phase(row, 'import', binary_path, source, path, digest)
        validate_phase(row, 'export', binary_path, path, export, digest)
        validate_cargo(row, export, expected, FIXTURES[name][2])
    return 'structurally validated observations; provenance and T9/DN-33 acceptance remain unverified'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', type=Path)
    parser.add_argument('--revision')
    parser.add_argument('--binary-sha256')
    args = parser.parse_args()
    try:
        if not args.receipt or not args.revision or not args.binary_sha256:
            raise Blocked('receipt and independently supplied revision and binary hash required')
        report = load(args.receipt)
        origin = require(report, 'origin')
        if origin == 'synthetic':
            raise Blocked('synthetic origin')
        check(origin == 'recorded', 'unknown origin')
        message = validate(report, args.revision, args.binary_sha256)
    except Blocked as exc:
        print('blocked:', exc)
        return 2
    except (Reject, KeyError, TypeError, ValueError) as exc:
        print('rejected:', exc, file=sys.stderr)
        return 1
    print(message)
    return 0


if __name__ == '__main__':
    sys.exit(main())
