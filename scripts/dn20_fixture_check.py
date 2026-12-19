"""Check independent positive source fixtures without compiling fixture contents."""
import hashlib
import json
import pathlib
import subprocess
import sys

CASES = (pathlib.Path(__file__).with_name('dn20_fixture_allowlist.txt').read_text().splitlines())
root = pathlib.Path(sys.argv[1]) / 'tests/prust-fixtures'
exe = pathlib.Path(sys.argv[2]).resolve()
failures = []
counts = {}
for case in CASES:
    edition = 'unknown'
    try:
        base = root / case
        recipe = json.loads((base / 'input/recipe.json').read_text())
        expect = json.loads((base / 'expect.json').read_text())
        if case == 'comments/doc-include':
            entries = [entry for entry in recipe['entries']
                       if bytes.fromhex(entry['path_hex']) == b'lib.rs']
            assert len(entries) == 1
            entry = entries[0]
        else:
            assert len(recipe['entries']) == 1
            entry = recipe['entries'][0]
        assert entry['kind'] == 'file' and entry['mode'] == '0644'
        path = bytes.fromhex(entry['path_hex'])
        assert path == b'lib.rs'
        content = bytes.fromhex(entry['content_hex'])
        expected = bytes.fromhex(expect['expected_content_hex'])
        assert content == expected
        assert expect['level_expected'] == 'L2'
        edition = expect['edition']
        assert recipe.get('edition', edition) == edition
        assert edition in (2015, 2018, 2021, 2024)
        digest = hashlib.sha256(expected).digest()
        assert expect.get('source_sha256', digest.hex()) == digest.hex()
        # v0.2 tree: domain, count, path length/path, file type, executable bits, content hash.
        tree = hashlib.sha256(b'PRUST-TREE-02\0' + b'\x01\x06' + path + b'\x00\x00' + digest).hexdigest()
        subprocess.run([str(exe), str(edition), digest.hex(), tree], input=content, check=True)
        print(f'PASS {case} edition={edition}', flush=True)
    except Exception as error:
        failures.append(case)
        print(f'FAIL {case} edition={edition}: {error}', flush=True)
    counts[edition] = counts.get(edition, 0) + 1
print(f'TOTAL {len(CASES)} PASS {len(CASES)-len(failures)} FAIL {len(failures)} editions {counts}', flush=True)
if failures:
    sys.exit(1)
