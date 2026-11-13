#!/usr/bin/env python3
"""Check narrow examples only; not an event validator or product conformance test."""
import copy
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
def reconstruct(events):
    result = {name: [] for name in ('modules', 'types', 'symbols', 'literals', 'regions', 'blocks', 'operations')}
    names = {'module': 'modules', 'type': 'types', 'symbol': 'symbols', 'literal': 'literals', 'region': 'regions', 'block': 'blocks'}
    literal_records = {}
    cursor = 0
    while cursor < len(events):
        event = events[cursor]
        assert event['position'] == cursor
        payload = event['payload']
        if event['fieldKind'] == 'record':
            table, record = payload['table'], payload['record']
            if table == 'program':
                result.update(record)
            else:
                result[names[table]].append(record)
                if table == 'literal':
                    literal_records[record['id']] = record
            cursor += 1
            continue
        assert event['fieldKind'] == 'opcode'
        op = {k: payload[k] for k in ('id', 'opcode', 'result', 'attributes', 'regions')}
        cursor += 1
        op['inputs'] = []
        for index in range(payload['inputCount']):
            ref = events[cursor]
            assert ref['fieldKind'] == 'ref' and ref['payload']['field'] == f'input[{index}]'
            op['inputs'].append(ref['semanticId'])
            cursor += 1
        if op['opcode'] == 'const':
            ref, value = events[cursor:cursor + 2]
            assert ref['fieldKind'] == 'ref' and ref['payload']['field'] == 'attributes.literal'
            assert ref['semanticId'] == op['attributes']['literal']
            lit = literal_records[ref['semanticId']]
            assert value['fieldKind'] == 'literal-value'
            assert value['payload'] == {'literalId': lit['id'], 'type': lit['type'], 'canonicalValue': json.dumps(lit['value'], separators=(',', ':'))}
            cursor += 2
        result['operations'].append(op)
    for name in names.values():
        result[name].sort(key=lambda x: x['id'])
    result['operations'].sort(key=lambda x: x['id'])
    return result

samples = [json.loads((fixture / f'minimal-events-{suffix}.json').read_text()) for suffix in ('a', 'b')]
for sample in samples:
    assert reconstruct(sample['events']) == sample['program']
assert samples[0]['events'] != samples[1]['events']
assert samples[0]['program'] != samples[1]['program']
broken = copy.deepcopy(samples[0]['events'])
ref = next(e for e in broken if e['fieldKind'] == 'ref' and e['payload']['field'] == 'attributes.literal')
ref['semanticId'] = 'f' * 32
try:
    reconstruct(broken)
except AssertionError:
    pass
else:
    raise AssertionError('Conflicting literal reference accepted')
profiles = (ROOT / 'docs/profiles/F02-T03-target-profiles-v0.1.md').read_text()
for target in plan['targets']:
    assert f'| {target} [' in profiles, f'Missing profile: {target}'
def transaction_hash(payload):
    obj = {'projectId': '1' * 32, 'operation': 'rollback', 'payload': payload}
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
assert transaction_hash({'program': '2' * 32, 'targetRevision': '3' * 32}) != transaction_hash({'program': '2' * 32, 'targetRevision': '4' * 32})
print('PASS: fixture framing, two sample reconstructions, one attribute negative, rollback hash difference and profile coverage only; not event validation or product conformance.')
