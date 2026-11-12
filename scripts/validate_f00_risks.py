#!/usr/bin/env python3
"""Validate risk/decision coverage, not the resolution of risks or G00 itself."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
r = json.loads((root / 'docs/contracts/risk-register.json').read_text())
p = json.loads((root / 'docs/plan/ortak-dil-gorev-takibi.json').read_text())
tasks = {t['id'] for t in p['tasks']}
assert len({risk['id'] for risk in r['risks']}) == len(r['risks'])
for risk in r['risks']:
    assert risk['risk'] and risk['mitigation'] and risk['status'] == 'open'
    assert risk.get('owner_role') or risk.get('owner_task') in tasks
owners = r['research_decision_ownership']
assert set(owners) <= tasks
assigned = [decision for group in owners.values() for decision in group]
assert len(assigned) == len(set(assigned)) and set(assigned) == set(p['decision_ids'])
print('PASS: open risk ownership and D01–D12 assignments; G00 not assessed.')
