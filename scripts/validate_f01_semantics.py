#!/usr/bin/env python3
"""Validate research inventory traceability; never claims language conformance."""
import json
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
def read(path):
    return json.loads((ROOT / path).read_text())

def main():
    plan = read('docs/plan/ortak-dil-gorev-takibi.json')
    source = read('docs/contracts/language-platform-matrix.json')
    matrix = read('docs/contracts/capability-matrix.json')
    targets = plan['targets']
    assert len(targets) == len(set(targets)) == 17
    domains = {'values_numbers', 'text_data', 'types', 'names_modules', 'control_functions', 'object_model', 'memory_resources', 'errors_effects', 'concurrency', 'metaprogramming', 'external_build', 'source_tools'}
    assert len(matrix['domains']) == 12 and {x['id'] for x in matrix['domains']} == domains
    source_rows = {x['language']: x for x in source['targets']}
    rows = matrix['targets']
    assert len(rows) == 17 and {x['language'] for x in rows} == set(targets)
    for row in rows:
        original = source_rows[row['language']]
        assert row['candidate_version'] == original['candidate_version']
        assert row['candidate_runtime_or_abi'] == original['candidate_runtime_or_abi']
        assert row['capabilities'] == dict.fromkeys(('import', 'edit', 'emit', 'transfer'), 'unverified')
        assert len(row['cells']) == 12 and {c['domain'] for c in row['cells']} == domains
        for cell in row['cells']:
            assert cell['classification'] in {'common_core', 'profile', 'runtime_bridge', 'open_unsupported'}
            assert cell['status'] == 'unverified'
            assert all(cell[key].strip() for key in ('rationale', 'reference_scope', 'expected_test_oracle'))
            assert cell['references'] and all(urlparse(u).scheme == 'https' and urlparse(u).netloc for u in cell['references'])
    transfers = matrix['transfers']
    assert len(transfers) == 289
    assert {(x['source'], x['target']) for x in transfers} == {(a,b) for a in targets for b in targets}
    assert all(x['status'] == 'not_assessed' and x['scope'].strip() for x in transfers)
    assert matrix['status'] == 'research_candidates_unverified'
    print('PASS: 204 research cells, four unverified capabilities and 289 unassessed directed transfers; no product conformance claim.')

if __name__ == '__main__':
    main()
