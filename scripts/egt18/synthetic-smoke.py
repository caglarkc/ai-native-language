"""Public, fixed smoke only; never loads sealed panel or model output."""
import hashlib
import json
import sys
from pathlib import Path
from trial import run_trial

if len(sys.argv) != 5:
    raise SystemExit('usage: synthetic-smoke.py ASSETS LAUNCHER TRUSTED_BASE_SHA TRUSTED_LAUNCHER_SHA')
assets, launcher, base_sha, launcher_sha = sys.argv[1:]
source = b'pub fn add(a: u32, b: u32) -> u32 { a + b }\n'
oracle = b'use egt18_trusted_smoke::add;\n#[test] fn fixed_addition() { assert_eq!(add(2, 3), 5); }\n'
source_sha = hashlib.sha256(source).hexdigest()
oracle_sha = hashlib.sha256(oracle).hexdigest()
start = source.index(b'a + b')
for replacement, expected in [('b + a', ('PASS', 'PASS')), ('a - b', ('PASS', 'FAIL'))]:
    doc = {'schema_version': 1, 'fixture_id': 'addition-v1', 'revision': '1', 'base_sha256': source_sha,
           'operations': [{'path': 'src/lib.rs', 'start': start, 'end': start + 5, 'replacement': replacement}]}
    result = run_trial(json.dumps(doc).encode(), Path(assets), Path(launcher), base_sha, launcher_sha,
                       'addition-v1', '1', source, oracle, source_sha, oracle_sha)
    if result != expected:
        raise SystemExit(f'Unexpected result: {result}')
    print(f'{replacement}: {result}')
