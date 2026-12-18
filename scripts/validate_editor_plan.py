#!/usr/bin/env python3
"""Limited, stdlib-only editor planning/fixture integrity checks; not a product test."""
import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
folder = root / 'docs/plan/editor'
def read(name):
    return json.loads((folder / name).read_text(encoding='utf-8'))
graph, manifest = read('gorevler.json'), read('fixtures.json')
tasks = graph['tasks']
by_id = {t['id']: t for t in tasks}
assert len(by_id) == len(tasks) and all(k.startswith('EDT-') for k in by_id)
visiting, visited = set(), set()
def visit(key):
    assert key in by_id and key not in visiting, f'bad dependency/cycle: {key}'
    if key in visited: return
    visiting.add(key)
    task = by_id[key]
    assert task['status'] in graph['status_values'] and isinstance(task['evidence'], list)
    assert task['status'] != 'done' or task['evidence'], f'missing evidence: {key}'
    for dep in task['deps']: visit(dep)
    visiting.remove(key); visited.add(key)
for key in by_id: visit(key)
cases = manifest['cases']
assert len({c['id'] for c in cases}) == len(cases) and cases
keys = {'model','ra','baseline','check','test','publish'}
codes = set('ok invalid_json unauthorized target_mismatch context_overflow stale_revision hash_mismatch opaque_boundary unsupported invalid_fragment slot_changed format_outside_span baseline_failed check_failed test_failed verifier_unavailable timeout verifier_mutated cas_conflict already_committed'.split())
for c in cases:
    assert all(c['base'].get(k) for k in ('revision','hash','file','target','op','source','span'))
    assert c['base']['span'] in c['base']['source'] and c['recipe'] and c['action']
    e = c['expect']; calls = e['calls']
    assert e['code'] in codes and e['terminal'] == ('COMMITTED' if e['code']=='ok' else 'REJECTED')
    assert set(calls) == keys and all(type(v) is int and v >= 0 for v in calls.values())
    assert calls['model'] <= 2 and calls['ra'] <= 1 and calls['baseline'] <= 1
    assert calls['check'] <= calls['model'] and calls['test'] <= calls['check']
    assert calls['publish'] == (1 if e['code']=='ok' else 0)
print(f'PASS: {len(tasks)} editor tasks, {len(cases)} fixture records; limited planning integrity only')
