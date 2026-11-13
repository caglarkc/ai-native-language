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
            assert cell['classification'] == 'open_unsupported' and cell['references'] == []
    # Independently enumerate the plan's exact §4 subitems; do not derive expected coverage from the inventory itself.
    expected = {
        'values_numbers': ['bit genişliği', 'işaret', 'overflow', 'bölüm', 'arbitrary precision', 'float/NaN/signed zero', 'literal türü'],
        'text_data': ['encoding', 'code unit/code point', 'dizi', 'liste', 'map', 'sıralama', 'eşitlik', 'hashing', 'mutability'],
        'types': ['nominal/yapısal/dinamik tip', 'generic', 'variance', 'union', 'nullability', 'dönüşüm', 'overload'],
        'names_modules': ['scope', 'shadowing', 'import/export', 'paket', 'çözümleme', 'sembol kimliği', 'yeni bildirim'],
        'control_functions': ['değerlendirme sırası', 'kısa devre', 'döngü', 'recursion', 'closure/capture', 'generator', 'dönüş'],
        'object_model': ['nesne kimliği', 'inheritance/composition', 'interface', 'dispatch', 'property/descriptors'],
        'memory_resources': ['ownership/borrowing', 'GC/ARC', 'alias', 'pointer', 'layout/alignment', 'destructor/finalizer', 'kaynak kapatma'],
        'errors_effects': ['exception/result/panic', 'cleanup sırası', 'mutasyon', 'IO', 'dış çağrı', 'callback', 'reflection'],
        'concurrency': ['async/await', 'thread/task', 'atomic', 'cancellation', 'happens-before', 'görünürlük'],
        'metaprogramming': ['macro', 'annotation', 'decorator', 'code generation', 'eval/dynamic load', 'aşama ayrımı'],
        'external_build': ['ABI/FFI', 'runtime/std library', 'dependency manifest', 'build script', 'config', 'asset'],
        'source_tools': ['provenance', 'trace map', 'okunabilir görünüm', 'Git diff/merge', 'dış kaynak düzenlemesini yeniden alma'],
    }
    expected_items = {(f'{domain}.{n:02}', domain, label) for domain, labels in expected.items() for n, label in enumerate(labels, 1)}
    catalog = matrix['requirement_catalog']
    assert len(catalog) == len(expected_items) == 79
    assert {(x['id'], x['domain'], x['name']) for x in catalog} == expected_items
    ids = {x[0] for x in expected_items}
    for row in rows:
        requirements = row['requirements']
        assert len(requirements) == len(ids) and {x['requirement_id'] for x in requirements} == ids
        for item in requirements:
            assert item['classification'] in {'common_core', 'profile', 'runtime_bridge', 'open_unsupported'}
            assert item['status'] == 'unverified'
            assert item['applicability'] in {'unresolved', 'applicable_candidate'}
            assert all(item[k].strip() for k in ('rationale', 'source_gap', 'gap_owner', 'next_test_oracle'))
            assert all(urlparse(u).scheme == 'https' and urlparse(u).netloc for u in item['references'])
            if not item['references']:
                assert item['classification'] == 'open_unsupported' and item['applicability'] == 'unresolved'
            if item['classification'] != 'open_unsupported':
                assert item['references'] and item['applicability'] == 'applicable_candidate'
        if row['language'] in {'C', 'C++'}:
            assert all('UB' in x['next_test_oracle'] for x in requirements)
    transfers = matrix['transfers']
    assert len(transfers) == 289
    assert {(x['source'], x['target']) for x in transfers} == {(a,b) for a in targets for b in targets}
    assert all(x['status'] == 'not_assessed' and x['scope'].strip() for x in transfers)
    assert matrix['status'] == 'research_candidates_unverified'
    print('PASS: 204 domain summaries, 1343 requirement cells, four unverified capabilities and 289 unassessed directed transfers; no product conformance claim.')

if __name__ == '__main__':
    main()
