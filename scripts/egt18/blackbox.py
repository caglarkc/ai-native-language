"""Host-only case comparison; expected values are never placed in a guest."""
import gzip
import hashlib
import re
from manifest import apply_manifest
from overlay import _entry
from result import parse_result

DRIVER = b'''use egt18_trusted_smoke::add;
fn main() {
    let s = std::fs::read_to_string("/input/cases").unwrap();
    for line in s.lines() {
        let mut p = line.split(',');
        let id = p.next().unwrap();
        let a: u32 = p.next().unwrap().parse().unwrap();
        let b: u32 = p.next().unwrap().parse().unwrap();
        assert!(p.next().is_none());
        println!("{}:{}", id, add(a, b));
    }
}
'''
DRIVER_SHA = 'a6c43bd9ab45bc2bd796ac7230ba3d858451fc5eab32478ac1c4dd6fc44017e9'


def make_overlay(raw, nonce, fixture, revision, base, mode, inputs, driver=None, driver_sha=None):
    if not re.fullmatch(r'[0-9a-f]{32}', nonce) or mode not in ('check', 'final'):
        raise ValueError('nonce or mode')
    edited = apply_manifest(raw, base, fixture, revision)
    entries = _entry('input', b'', 0o040755, 1)
    entries += _entry('input/lib.rs', edited, 0o100444, 2)
    entries += _entry('input/nonce', nonce.encode(), 0o100444, 3)
    entries += _entry('input/mode', mode.encode(), 0o100444, 4)
    if mode == 'check':
        if inputs or driver is not None or driver_sha is not None:
            raise ValueError('check cannot contain cases or driver')
    else:
        if not isinstance(driver, bytes) or not 0 < len(driver) <= 32768:
            raise ValueError('driver size')
        driver.decode('utf-8', 'strict')
        if not isinstance(driver_sha, str) or not re.fullmatch(r'[0-9a-f]{64}', driver_sha) or hashlib.sha256(driver).hexdigest() != driver_sha:
            raise ValueError('driver hash')
        if not 1 <= len(inputs) <= 32:
            raise ValueError('case count')
        ids, lines = set(), []
        for ident, a, b in inputs:
            if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,24}', ident) or ident in ids:
                raise ValueError('case ID')
            if any(type(x) is not int or not 0 <= x <= 4294967295 for x in (a, b)):
                raise ValueError('case value')
            ids.add(ident)
            lines.append(f'{ident},{a},{b}\n')
        entries += _entry('input/driver.rs', driver, 0o100444, 5)
        entries += _entry('input/cases', ''.join(lines).encode(), 0o100444, 6)
    return gzip.compress(entries + _entry('TRAILER!!!', b'', 0, 7), mtime=0)


def compare_output(data, nonce, expected):
    status = parse_result(data, nonce)
    if status != ('PASS', 'PASS'):
        return ('FAIL', 'FAIL')
    if not isinstance(expected, dict) or not 1 <= len(expected) <= 32:
        raise ValueError('expected cases')
    prefix = b'EGT18_CASE:' + nonce.encode() + b':'
    lines = [line for line in data.splitlines() if line.startswith(b'EGT18_CASE:')]
    observed = {}
    for line in lines:
        if not line.startswith(prefix):
            raise ValueError('case nonce')
        match = re.fullmatch(rb'([A-Za-z0-9_-]{1,24}):([0-9]{1,10})', line[len(prefix):])
        if not match:
            raise ValueError('malformed case')
        ident, number = match[1].decode(), int(match[2])
        if ident in observed or number > 4294967295:
            raise ValueError('duplicate or range')
        observed[ident] = number
    if set(observed) != set(expected):
        raise ValueError('missing or extra cases')
    return ('PASS', 'PASS' if observed == expected else 'FAIL')


def parse_check(data, nonce):
    status = parse_result(data, nonce)
    if status not in (('PASS', 'NOT_RUN'), ('FAIL', 'NOT_RUN')):
        raise ValueError('invalid check-only status')
    return status
