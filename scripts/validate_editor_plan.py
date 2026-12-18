#!/usr/bin/env python3
"""Limited stdlib planning integrity check; not a product or JSON Schema validator."""
import json
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / 'docs/plan/editor'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(name):
    return json.loads((FOLDER / name).read_text(encoding='utf-8'))


graph = read('gorevler.json')
manifest = read('fixtures.json')
tasks = graph['tasks']
by_id = {task['id']: task for task in tasks}
require(len(by_id) == len(tasks), 'duplicate task id')
require(all(key.startswith('EDT-') for key in by_id), 'invalid task id')
visiting = set()
visited = set()


def visit(key):
    require(key in by_id, f'{key}: unknown dependency')
    require(key not in visiting, f'{key}: dependency cycle')
    if key in visited:
        return
    visiting.add(key)
    task = by_id[key]
    require(task['status'] in graph['status_values'], f'{key}: invalid status')
    require(isinstance(task['evidence'], list), f'{key}: invalid evidence')
    require(task['status'] != 'done' or task['evidence'], f'{key}: missing evidence')
    for dep in task['deps']:
        visit(dep)
    visiting.remove(key)
    visited.add(key)


for key in by_id:
    visit(key)
cases = manifest['cases']
require(bool(cases), 'empty fixture manifest')
require(len({case['id'] for case in cases}) == len(cases), 'duplicate fixture id')
keys = {'model', 'ra', 'baseline', 'check', 'test', 'publish'}
codes = set('ok adapter_ok invalid_json unauthorized target_mismatch context_overflow stale_revision hash_mismatch opaque_boundary unsupported invalid_fragment slot_changed format_outside_span baseline_failed check_failed test_failed verifier_unavailable timeout verifier_mutated cas_conflict already_committed'.split())
for case in cases:
    name = case['id']
    base = case['base']
    require(all(base.get(k) for k in ('revision', 'hash', 'file', 'target', 'op', 'source', 'span')), f'{name}: incomplete base')
    require(base['source'].count(base['span']) == 1, f'{name}: target span must be unique')
    require(bool(case['recipe']) and bool(case['action']), f'{name}: missing recipe or action')
    expect = case['expect']
    calls = expect['calls']
    code = expect['code']
    require(code in codes, f'{name}: invalid code')
    terminal = 'COMMITTED' if code == 'ok' else 'ADAPTER_ACCEPTED' if code == 'adapter_ok' else 'REJECTED'
    require(expect['terminal'] == terminal, f'{name}: terminal/code mismatch')
    require(set(calls) == keys, f'{name}: invalid counters')
    require(all(type(value) is int and value >= 0 for value in calls.values()), f'{name}: invalid counter value')
    require(calls['model'] <= 2 and calls['ra'] <= 1 and calls['baseline'] <= 1, f'{name}: counter limit exceeded')
    require(calls['check'] <= calls['model'] and calls['test'] <= calls['check'], f'{name}: invalid verifier counts')
    require(calls['publish'] == (1 if code == 'ok' else 0), f'{name}: invalid publish count')
    if code == 'adapter_ok':
        require(not any(calls[k] for k in ('baseline', 'check', 'test', 'publish')), f'{name}: adapter-only case ran downstream')
print(f'PASS: {len(tasks)} editor tasks, {len(cases)} fixture records; limited planning integrity only')
