#!/usr/bin/env python3
"""Check F00 rights-policy completeness, not legal clearance of any source."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
p = json.loads((root / 'docs/contracts/data-policy.json').read_text())
for artifact in p['selected_external_artifacts']:
    assert set(p['source_record_required_fields']) <= set(artifact)
    assert set(artifact['permissions']) == set(p['permission_operations'])
    assert all(v['status'] in p['permission_values'] and v['scope'] for v in artifact['permissions'].values())
assert set(p['permission_operations']) == {'local_download', 'local_inference', 'train', 'evaluate', 'third_party_transfer', 'redistribution', 'weight_publication'}
assert set(p['permission_values']) == {'allowed', 'pending', 'denied'}
assert {'immutable_revision', 'artifact_file_sha256', 'same_revision_license_url_and_sha256', 'reviewer_date_and_evidence', 'permissions'} <= set(p['source_record_required_fields'])
assert len({c['name'] for c in p['research_candidate_inventory']}) == len(p['research_candidate_inventory'])
assert all(c['state'] == 'candidate_pending_revision_and_rights_review' and c['source'].startswith('https://') for c in p['research_candidate_inventory'])
print('PASS: F00-T03 policy fields, separate operations and pending inventory; no source clearance.')
