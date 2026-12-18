#!/usr/bin/env python3
"""Validate the training task graph and explicit promotion gate."""
import argparse
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / 'docs/plan/egitim/gorevler.json'
STATES = {'planned', 'in_progress', 'in_review', 'blocked', 'done'}
ROLES = {'manager', 'implementer', 'tester', 'data', 'protocol', 'reviewer'}
ACTIVE = {'in_progress', 'in_review', 'done'}


def validate(data):
    errors = []
    if data.get('schema_version') != '1.0' or data.get('plan') != 'docs/plan/egitim/PLAN.md':
        errors.append('invalid schema or plan')
    if set(data.get('roles', [])) != ROLES or set(data.get('status_values', [])) != STATES:
        errors.append('invalid role/state catalog')
    tasks = data.get('tasks')
    if not isinstance(tasks, list):
        return ['tasks must be a list']
    indexed = {}
    for task in tasks:
        if not isinstance(task, dict):
            errors.append('invalid task')
            continue
        ident = task.get('id')
        if not isinstance(ident, str) or not ident.startswith('EGT-') or not ident[4:].isdigit() or len(ident) != 6 or ident in indexed:
            errors.append(f'invalid or duplicate ID: {ident}')
            continue
        indexed[ident] = task
        if task.get('role') not in ROLES or task.get('status') not in STATES:
            errors.append(f'{ident}: invalid role or status')
        for key in ('title',):
            if not isinstance(task.get(key), str) or not task[key].strip():
                errors.append(f'{ident}: missing {key}')
        for key in ('deps', 'evidence', 'outputs', 'acceptance'):
            value = task.get(key)
            if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
                errors.append(f'{ident}: invalid {key}')
        if not task.get('outputs') or not task.get('acceptance'):
            errors.append(f'{ident}: outputs and acceptance required')
        evidence = task.get('evidence')
        if task.get('status') == 'done' and (not isinstance(evidence, list) or not evidence):
            errors.append(f'{ident}: done requires evidence')
        if isinstance(evidence, list):
            for path in evidence:
                if not isinstance(path, str):
                    continue
                full = (ROOT / path).resolve()
                if not full.is_relative_to(ROOT) or not full.is_file():
                    errors.append(f'{ident}: missing evidence {path}')
    if errors:
        return errors
    visited, visiting = set(), set()
    def visit(ident):
        if ident in visiting:
            errors.append(f'cycle: {ident}')
            return
        if ident in visited or ident not in indexed:
            return
        visiting.add(ident)
        deps = indexed[ident].get('deps')
        for dep in deps if isinstance(deps, list) else []:
            if dep not in indexed:
                errors.append(f'{ident}: missing dependency {dep}')
                continue
            visit(dep)
            if indexed[ident].get('status') in ACTIVE and indexed[dep].get('status') != 'done':
                errors.append(f'{ident}: active with unmet dependency {dep}')
        visiting.remove(ident)
        visited.add(ident)
    for ident in indexed:
        visit(ident)
    review = indexed.get('EGT-10', {})
    if review.get('outcome') not in {'pending', 'pass', 'fail', 'inconclusive'}:
        errors.append('EGT-10: invalid outcome')
    if review.get('status') == 'done' and review.get('outcome') not in {'pass', 'fail', 'inconclusive'}:
        errors.append('EGT-10: done requires a declared outcome')
    if review.get('outcome') == 'pass' and (review.get('status') != 'done' or not review.get('evidence')):
        errors.append('EGT-10: pass requires done and evidence')
    promotion = indexed.get('EGT-12', {})
    if promotion.get('requires_outcomes') != {'EGT-10': 'pass'}:
        errors.append('EGT-12: missing pass gate')
    if promotion.get('status') in ACTIVE and (review.get('status') != 'done' or review.get('outcome') != 'pass'):
        errors.append('EGT-12: review must pass')
    required_edges = {
        'EGT-02': {'EGT-01', 'EGT-18'},
        'EGT-04': {'EGT-00', 'EGT-01', 'EGT-02'},
        'EGT-07': {'EGT-04', 'EGT-06', 'EGT-18'},
        'EGT-08': {'EGT-07', 'EGT-17', 'EGT-18'},
        'EGT-09': {'EGT-08', 'EGT-18'},
        'EGT-12': {'EGT-10', 'EGT-11'},
        'EGT-13': {'EGT-12', 'EGT-16'},
        'EGT-14': {'EGT-13', 'EGT-19'},
        'EGT-17': {'EGT-07'},
        'EGT-19': {'EGT-01', 'EGT-04', 'EGT-11'},
    }
    for ident, required in required_edges.items():
        deps = indexed.get(ident, {}).get('deps', [])
        if not isinstance(deps, list) or not required.issubset(deps):
            errors.append(f'{ident}: required safety gate missing')
    return errors


def negative_tests(data):
    cases = []
    bad = copy.deepcopy(data)
    bad['tasks'][0]['deps'] = ['EGT-00']
    cases.append(('cycle', bad, 'cycle:'))
    bad = copy.deepcopy(data)
    bad['tasks'][0]['status'] = 'done'
    bad['tasks'][0]['evidence'] = []
    cases.append(('missing evidence', bad, 'done requires evidence'))
    bad = copy.deepcopy(data)
    by_id = {t['id']: t for t in bad['tasks']}
    for ident in ('EGT-10', 'EGT-11'):
        by_id[ident]['status'] = 'done'
        by_id[ident]['evidence'] = ['docs/operations/2026-12-18-colab-donanim-gozlemi.md']
    by_id['EGT-10']['outcome'] = 'fail'
    by_id['EGT-12']['status'] = 'in_progress'
    cases.append(('failed review blocks promotion', bad, 'EGT-12: review must pass'))
    bad = copy.deepcopy(data)
    next(t for t in bad['tasks'] if t['id'] == 'EGT-12')['status'] = 'in_progress'
    cases.append(('incomplete review blocks promotion', bad, 'EGT-12: review must pass'))
    bad = copy.deepcopy(data)
    next(t for t in bad['tasks'] if t['id'] == 'EGT-08')['status'] = 'in_progress'
    cases.append(('short preflight cannot authorize training', bad, 'EGT-08: active with unmet dependency EGT-17'))
    bad = copy.deepcopy(data)
    by_id = {t['id']: t for t in bad['tasks']}
    by_id['EGT-18']['status'] = 'blocked'
    by_id['EGT-02']['status'] = 'in_progress'
    cases.append(('isolation blocked', bad, 'EGT-02: active with unmet dependency EGT-18'))
    bad = copy.deepcopy(data)
    bad['tasks'][0]['deps'] = [[]]
    cases.append(('malformed dependency', bad, 'invalid deps'))
    for name, case, expected in cases:
        errors = validate(case)
        if not any(expected in error for error in errors):
            raise AssertionError(f'negative case not detected: {name}')
    print(f'PASS: {len(cases)} negative cases')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    data = json.loads(PLAN.read_text(encoding='utf-8'))
    errors = validate(data)
    if errors:
        raise SystemExit('\n'.join(errors))
    print(f"PASS: {len(data['tasks'])} training tasks and promotion gate")
    if args.self_test:
        negative_tests(data)


if __name__ == '__main__':
    main()
