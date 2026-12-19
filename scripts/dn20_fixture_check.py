"""Check independent positive source fixtures without compiling fixture contents."""
import hashlib
import json
import pathlib
import subprocess
import sys

CASES = (
    'bytes/bom', 'bytes/bom-crlf', 'bytes/crlf', 'bytes/no-final-newline',
    'comments/line-basic', 'comments/block-basic', 'editions/2015-async-name',
    'editions/2018-async-function', 'editions/2021-gen-identifier',
    'editions/2024-raw-gen', 'items/named-struct',
)
root = pathlib.Path(sys.argv[1]) / 'tests/prust-fixtures'
exe = pathlib.Path(sys.argv[2]).resolve()
for case in CASES:
    base = root / case
    recipe = json.loads((base / 'input/recipe.json').read_text())
    expect = json.loads((base / 'expect.json').read_text())
    assert len(recipe['entries']) == 1
    entry = recipe['entries'][0]
    assert entry['kind'] == 'file' and entry['mode'] == '0644'
    path = bytes.fromhex(entry['path_hex'])
    assert path == b'lib.rs'
    content = bytes.fromhex(entry['content_hex'])
    assert content == bytes.fromhex(expect['expected_content_hex'])
    assert expect['level_expected'] == 'L2'
    edition = expect['edition']
    assert recipe.get('edition', edition) == edition
    assert edition in (2015, 2018, 2021, 2024)
    digest = hashlib.sha256(content).digest()
    assert expect.get('source_sha256', digest.hex()) == digest.hex()
    # v0.2 tree: domain, count, path length/path, file type, executable bits, content hash.
    tree = hashlib.sha256(b'PRUST-TREE-02\0' + b'\x01\x06' + path + b'\x00\x00' + digest).hexdigest()
    subprocess.run([str(exe), str(edition), digest.hex(), tree], input=content, check=True)
    print(f'PASS {case}', flush=True)
