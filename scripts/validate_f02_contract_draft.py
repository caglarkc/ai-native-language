#!/usr/bin/env python3
"""Check proposed fixture framing and target coverage; not product conformance."""
import hashlib
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
fixture = ROOT / 'docs/spec/fixtures'
raw = bytes.fromhex((fixture / 'minimal-package.hex').read_text())
assert len(raw) <= 256 * 1024 * 1024 and raw[:8] == b'AIPRG01\n'
assert struct.unpack_from('<HHI', raw, 8) == (0, 1, 2)
pos = 16
payloads = []
for expected_kind in (1, 2):
    kind, flags, size = struct.unpack_from('<HHQ', raw, pos)
    pos += 12
    digest, pos = raw[pos:pos + 32], pos + 32
    assert (kind, flags) == (expected_kind, 1) and size <= 128 * 1024 * 1024
    payload, pos = raw[pos:pos + size], pos + size
    assert len(payload) == size and hashlib.sha256(payload).digest() == digest
    parsed = json.loads(payload)
    assert json.dumps(parsed, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode() == payload
    payloads.append(parsed)
assert struct.unpack_from('<Q', raw, pos)[0] == len(raw)
pos += 8
assert raw[pos:] == hashlib.sha256(raw[:pos]).digest()
assert payloads[1] == json.loads((fixture / 'minimal-p.json').read_text())
program = payloads[1]
assert len({x['id'] for x in program['operations']}) == len(program['operations'])
assert {x['opcode'] for x in program['operations']} == {'const', 'return'}
assert program['literals'][0]['value'] == '42'
plan = json.loads((ROOT / 'docs/plan/ortak-dil-gorev-takibi.json').read_text())
matrix = json.loads((ROOT / 'docs/contracts/language-platform-matrix.json').read_text())
assert {r['language'] for r in matrix['targets']} == set(plan['targets'])
for row in matrix['targets']:
    proposal = row['F02_T03_proposal']
    assert all(proposal[k] for k in ('language_version', 'toolchain_runtime', 'target_os', 'target_arch', 'source'))
    assert proposal['capability_evidence'] == 'not_run'
    assert set(row['capabilities'].values()) == {'unverified'}
print('PASS: proposal target coverage and fixture framing/hashes only; not product conformance.')
