#!/usr/bin/env python3
"""Validate the frozen F00-T02 contract, not any experiment or product result."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
p = json.loads((root / 'docs/contracts/acceptance-policy.json').read_text())
t, b = p['mandatory_thresholds'], p['budget']
assert p['result'] == 'not_run'
assert t['deterministic_pass_fraction'] == 1 and t['known_data_loss_or_silent_corruption_count'] == 0
assert t['pure_p_success_fraction_min'] == .8 and t['timeout_fraction_max_each_arm'] == .05
assert t['paired_success_difference_95ci_lower_min_percentage_points'] == -2
assert t['gpu_seconds_per_success_ratio_95ci_upper_max'] == .85
assert t['wall_time_per_success_ratio_95ci_upper_max'] == .85 and t['completed_task_p95_time_ratio_max'] == 1.05
assert b['new_monetary_spend'] == 0 and b['per_feature_per_arm_wall_seconds_max'] == 1800
assert b['per_feature_per_arm_gpu_seconds_max'] == 600 and b['per_feature_per_arm_tool_calls_max'] == 100
assert b['after_initial_generation_repair_attempts_max'] == 3 and b['transient_infrastructure_retries_max'] == 2
assert b['single_local_experiment_wall_seconds_max'] == 1800 and b['single_local_experiment_gpu_seconds_max'] == 600
assert b['task_owned_reproducible_disk_gib_max'] == 16
assert set(p['comparison']['arms']) == set('ABCDE')
examples = p['accounting']['examples']
assert {e['arm'] for e in examples} >= {'A', 'B', 'E'}
for example in examples:
    successes = example['accepted_intended_successes']
    expected = example['total_cost'] / successes if successes else None
    assert example['cost_per_success'] == expected
assert any(e.get('fallback_cost_included') and e['arm'] == 'E' for e in examples)
assert any(e['arm'] == 'E' and e['accepted_intended_successes'] == 0 for e in examples)
print('PASS: F00-T02 fixed thresholds and resource limits; no experiment or product validation.')
