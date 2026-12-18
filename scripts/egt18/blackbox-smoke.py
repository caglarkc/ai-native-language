"""Public synthetic check and host-custodian final; no model input."""
import hashlib
import json
import sys
from trial import run_blackbox

if len(sys.argv) != 5:
    raise SystemExit('usage: blackbox-smoke.py ASSETS LAUNCHER TRUSTED_BASE_SHA TRUSTED_LAUNCHER_SHA')
assets, launcher, image_sha, launcher_sha = sys.argv[1:]
base = b'pub fn add(a: u32, b: u32) -> u32 { a + b }\n'
base_sha = hashlib.sha256(base).hexdigest()
start = base.index(b'a + b')
def manifest(replacement):
    return json.dumps({'schema_version': 1, 'fixture_id': 'addition-v1', 'revision': '1', 'base_sha256': base_sha,
                       'operations': [{'path': 'src/lib.rs', 'start': start, 'end': start + 5, 'replacement': replacement}]}).encode()
args = (assets, launcher, image_sha, launcher_sha, 'addition-v1', '1', base, base_sha)
for label, replacement, mode, inputs, expected, wanted in (
    ('check', 'b + a', 'check', (), None, ('PASS', 'NOT_RUN')),
    ('correct', 'b + a', 'final', [('case-one', 9, 2)], {'case-one': 11}, ('PASS', 'PASS')),
    ('wrong', 'a.saturating_sub(b)', 'final', [('case-one', 9, 2)], {'case-one': 11}, ('PASS', 'FAIL')),
):
    result = run_blackbox(manifest(replacement), *args, mode, inputs, expected)
    if result != wanted:
        raise SystemExit(f'{label}: unexpected {result}')
    print(f'{label}: {result}', flush=True)
