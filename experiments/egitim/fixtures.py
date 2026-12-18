#!/usr/bin/env python3
"""Project-original deterministic Rust edit fixture manifest, not a sealed panel."""
import hashlib
import json
import re
from difflib import SequenceMatcher

# family, instruction, before, after: each family remains in one split.
TRAIN = [
('increment', 'Increase the returned integer by one.', 'fn f{i}() -> i32 {{ 10 }}', 'fn f{i}() -> i32 {{ 11 }}'),
('negate_flag', 'Return the opposite boolean value.', 'fn f{i}(x: bool) -> bool {{ x }}', 'fn f{i}(x: bool) -> bool {{ !x }}'),
('multiply', 'Multiply the two numbers instead of adding them.', 'fn f{i}(a: i32, b: i32) -> i32 {{ a + b }}', 'fn f{i}(a: i32, b: i32) -> i32 {{ a * b }}'),
('maximum', 'Return the larger of the two values.', 'fn f{i}(a: i32, b: i32) -> i32 {{ a.min(b) }}', 'fn f{i}(a: i32, b: i32) -> i32 {{ a.max(b) }}'),
('absolute', 'Return the absolute value.', 'fn f{i}(x: i32) -> i32 {{ x }}', 'fn f{i}(x: i32) -> i32 {{ x.abs() }}'),
('reverse', 'Reverse the vector in place.', 'fn f{i}(v: &mut Vec<i32>) {{ v.sort(); }}', 'fn f{i}(v: &mut Vec<i32>) {{ v.reverse(); }}'),
('length', 'Return the number of bytes in the string.', 'fn f{i}(s: &str) -> usize {{ s.capacity() }}', 'fn f{i}(s: &str) -> usize {{ s.len() }}'),
('upper', 'Convert the ASCII string to uppercase.', 'fn f{i}(s: &str) -> String {{ s.to_ascii_lowercase() }}', 'fn f{i}(s: &str) -> String {{ s.to_ascii_uppercase() }}'),
('append', 'Append an exclamation mark to the string.', 'fn f{i}(s: &mut String) {{ s.push(\'?\'); }}', 'fn f{i}(s: &mut String) {{ s.push(\'!\'); }}'),
('first', 'Return the first vector element if present.', 'fn f{i}(v: &[i32]) -> Option<&i32> {{ v.last() }}', 'fn f{i}(v: &[i32]) -> Option<&i32> {{ v.first() }}'),
('positive', 'Check whether the value is strictly positive.', 'fn f{i}(x: i32) -> bool {{ x >= 0 }}', 'fn f{i}(x: i32) -> bool {{ x > 0 }}'),
('even', 'Check whether the value is even.', 'fn f{i}(x: i32) -> bool {{ x % 2 != 0 }}', 'fn f{i}(x: i32) -> bool {{ x % 2 == 0 }}'),
('clamp_low', 'Clamp the value to a minimum of zero.', 'fn f{i}(x: i32) -> i32 {{ x.min(0) }}', 'fn f{i}(x: i32) -> i32 {{ x.max(0) }}'),
('clear', 'Remove every element from the vector.', 'fn f{i}(v: &mut Vec<i32>) {{ v.pop(); }}', 'fn f{i}(v: &mut Vec<i32>) {{ v.clear(); }}'),
('contains', 'Check whether the slice contains zero.', 'fn f{i}(v: &[i32]) -> bool {{ v.contains(&1) }}', 'fn f{i}(v: &[i32]) -> bool {{ v.contains(&0) }}'),
('prefix', 'Check whether the string starts with the given prefix.', 'fn f{i}(s: &str, p: &str) -> bool {{ s.ends_with(p) }}', 'fn f{i}(s: &str, p: &str) -> bool {{ s.starts_with(p) }}'),
]
DEV = [
('sum_loop', 'Sum the integers in the slice.', 'fn d{i}(v: &[i32]) -> i32 {{ v.iter().product() }}', 'fn d{i}(v: &[i32]) -> i32 {{ v.iter().sum() }}'),
('trim', 'Remove whitespace from both ends.', 'fn d{i}(s: &str) -> &str {{ s.trim_start() }}', 'fn d{i}(s: &str) -> &str {{ s.trim() }}'),
('replace', 'Replace commas with semicolons.', 'fn d{i}(s: &str) -> String {{ s.replace(\',\', ":") }}', 'fn d{i}(s: &str) -> String {{ s.replace(\',\', ";") }}'),
('fallback', 'Use zero when the optional value is absent.', 'fn d{i}(x: Option<i32>) -> i32 {{ x.unwrap_or(1) }}', 'fn d{i}(x: Option<i32>) -> i32 {{ x.unwrap_or(0) }}'),
]

def records():
    for split, families, count in [('train', TRAIN, 8), ('dev', DEV, 4)]:
        for family, instruction, before, after in families:
            for i in range(count):
                yield {'id': f'{split}-{family}-{i:02}', 'split': split, 'family': family,
                       'lineage': f'project-original-v2/{family}', 'instruction': instruction,
                       'before': before.format(i=i), 'after': after.format(i=i),
                       'rights': 'project-demo-colab-v1'}

def tokens(value):
    return re.findall(r'[A-Za-z_]+|\d+|[^\sA-Za-z_\d]', re.sub(r'\b[fd]\d+\b', 'FUNCTION', value))

def validate(rows):
    owners, ids, seen = {}, set(), []
    for row in rows:
        split, family = row['split'], row['family']
        if split not in ('train', 'dev') or row['rights'] != 'project-demo-colab-v1':
            raise ValueError('split or rights')
        if row['id'] in ids or owners.setdefault(family, split) != split:
            raise ValueError('duplicate ID or family leakage')
        ids.add(row['id'])
        if row['lineage'] != f'project-original-v2/{family}' or row['before'] == row['after']:
            raise ValueError('lineage or no-op')
        # Compare full edit pairs. Normalized sequence ratio >= 0.90 is rejected across splits.
        pair = tokens(row['before'] + '\n' + row['after'])
        for other_split, other in seen:
            if other_split != split and SequenceMatcher(None, pair, other, autojunk=False).ratio() >= .90:
                raise ValueError('cross-split normalized token near-duplicate')
        seen.append((split, pair))
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

if __name__ == '__main__':
    data = list(records())
    print(json.dumps({'count': len(data), 'train': sum(r['split'] == 'train' for r in data),
                      'dev': sum(r['split'] == 'dev' for r in data), 'sha256': validate(data)}, sort_keys=True))
