"""Run three separately reported source projections, without project traversal."""
import hashlib
import json
import pathlib
import subprocess
import sys

root = pathlib.Path(sys.argv[1]) / 'tests/prust-fixtures'
exe = pathlib.Path(sys.argv[2]).resolve()
cases = (('conditional', 'bytes/bare-cr'), ('conditional', 'bytes/mixed-newlines'),
         ('nominal-project-source', 'project/virtual-workspace'))
counts = {}
failures = 0
for group, case in cases:
    try:
        base = root / case
        recipe = json.loads((base / 'input/recipe.json').read_text())
        expect = json.loads((base / 'expect.json').read_text())
        project = group == 'nominal-project-source'
        path = '6170702f7372632f6c69622e7273' if project else '6c69622e7273'
        entries = [e for e in recipe['entries'] if e['path_hex'] == path]
        assert len(entries) == 1
        entry = entries[0]
        assert entry['kind'] == 'file' and entry['mode'] == '0644'
        content = bytes.fromhex(entry['content_hex'])
        if project:
            expected_entries = [e for e in expect['entries'] if e['path_hex'] == path]
            profiles = [e for e in expect['file_expectations'] if e['path_hex'] == path]
            assert len(expected_entries) == len(profiles) == 1
            expected_entry = expected_entries[0]
            assert expected_entry['kind'] == 'file' and expected_entry['mode'] == '0644'
            expected = bytes.fromhex(expected_entry['content_hex'])
            assert profiles[0]['level_expected'] == 'L2'
            assert 'edition 2021' in profiles[0]['analysis_profile']
            edition = 2021
        else:
            assert len(recipe['entries']) == 1
            expected = bytes.fromhex(expect['expected_content_hex'])
            assert expect['edition'] == 2024 and expect['level_expected'].startswith('L2 if')
            assert recipe.get('edition', 2024) == 2024
            edition = 2024
        assert content == expected
        expected.decode('utf-8')
        digest = hashlib.sha256(expected).digest()
        if not project:
            assert expect['source_sha256'] == digest.hex()
        # Single lib.rs projection, not the original project path or full tree.
        tree = hashlib.sha256(b'PRUST-TREE-02\0' + b'\x01\x06lib.rs\x00\x00' + digest).hexdigest()
        subprocess.run([str(exe), str(edition), digest.hex(), tree], input=content, check=True)
        print(f'PASS {group} {case} edition={edition}', flush=True)
        counts[group] = counts.get(group, [0, 0])
        counts[group][0] += 1
    except Exception as error:
        print(f'FAIL {group} {case}: {error}', flush=True)
        counts[group] = counts.get(group, [0, 0])
        counts[group][1] += 1
        failures += 1
for group, (passed, failed) in counts.items():
    print(f'PROJECTION {group} total={passed + failed} pass={passed} fail={failed}', flush=True)
if failures:
    sys.exit(1)
