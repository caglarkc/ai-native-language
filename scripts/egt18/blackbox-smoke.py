"""Public synthetic check and host-custodian final; no model input."""
import hashlib
import json
import sys
from trial import run_blackbox
from blackbox import DRIVER, DRIVER_SHA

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
    driver_args = {'driver': DRIVER, 'trusted_driver_sha': DRIVER_SHA} if mode == 'final' else {}
    result = run_blackbox(manifest(replacement), *args, mode, inputs, expected, **driver_args)
    if result != wanted:
        raise SystemExit(f'{label}: unexpected {result}')
    print(f'{label}: {result}', flush=True)

# A second independently pinned trusted driver demonstrates the task boundary.
second = b'pub fn multiply(a: u32, b: u32) -> u32 { a * b }\n'
second_sha = hashlib.sha256(second).hexdigest()
offset = second.index(b'a * b')
driver = DRIVER.replace(b'::add;', b'::multiply;').replace(b'add(a, b)', b'multiply(a, b)')
driver_sha = hashlib.sha256(driver).hexdigest()
if driver_sha != '9c6e3507bdae3f971cefd0e33c07f9873cccb435b1f245665e9b8be0d6d15831':
    raise SystemExit('alternate driver hash mismatch')
doc = {'schema_version': 1, 'fixture_id': 'multiply-v1', 'revision': '1', 'base_sha256': second_sha,
       'operations': [{'path': 'src/lib.rs', 'start': offset, 'end': offset + 5, 'replacement': 'b * a'}]}
result = run_blackbox(json.dumps(doc).encode(), assets, launcher, image_sha, launcher_sha,
                      'multiply-v1', '1', second, second_sha, 'final', [('m', 9, 2)], {'m': 18},
                      driver, driver_sha)
if result != ('PASS', 'PASS'):
    raise SystemExit(f'alternate: unexpected {result}')
print(f'alternate: {result}', flush=True)
