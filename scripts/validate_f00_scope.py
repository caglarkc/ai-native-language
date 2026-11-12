#!/usr/bin/env python3
"""Check F00-T01 scope references and unverified support claims, not product behavior."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def read(path):
    return json.loads((ROOT / path).read_text())

def main():
    plan = read('docs/plan/ortak-dil-gorev-takibi.json')
    scope = read('docs/contracts/requirements.json')
    matrix = read('docs/contracts/language-platform-matrix.json')
    rows = matrix['targets']
    assert len(rows) == 17 and {r['language'] for r in rows} == set(plan['targets'])
    assert len({r['language'] for r in rows}) == len(rows)
    for row in rows:
        assert row['candidate_version'] and row['candidate_runtime_or_abi']
        assert set(row['capabilities']) == {'import', 'edit', 'emit', 'transfer'}
        assert set(row['capabilities'].values()) == {'unverified'}
    assembly = next(row for row in rows if row['language'] == 'Assembly')
    assert all(part in assembly['candidate_runtime_or_abi'] for part in ('System V', 'Linux', 'ELF', 'GNU as'))
    assert {s['id'] for s in scope['scenarios']} == {'S01', 'S02', 'S03'}
    tasks = {t['id'] for t in plan['tasks']}
    for scenario in scope['scenarios']:
        assert scenario['execution_and_acceptance_tasks']
        assert set(scenario['execution_and_acceptance_tasks']) <= tasks
    for req_id in ('REQ-02', 'REQ-05'):
        req = next(r for r in scope['requirements'] if r['id'] == req_id)
        assert {'F09-T01', 'F10-T01'} <= set(req['future_tasks'])
    tests = set(plan['test_group_ids'])
    requirements = scope['requirements']
    assert len({r['id'] for r in requirements}) == len(requirements)
    for req in requirements:
        assert req['statement'] and req['future_tasks'] and req['future_tests']
        assert set(req['future_tasks']) <= tasks and set(req['future_tests']) <= tests
        assert req['evidence_status'] == 'not_run'
    assert 'R olmadan' in next(r['statement'] for r in requirements if r['id'] == 'REQ-03')
    print('PASS: F00-T01 scope references, scenarios, 17 candidates and unverified capabilities; not product validation.')

if __name__ == '__main__':
    main()
