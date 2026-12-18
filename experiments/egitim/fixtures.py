#!/usr/bin/env python3
"""Original train/dev Rust edit fixtures; no evaluation examples live here."""
import hashlib
import json

# Different operations and source structures by split. Indices change identifiers
# and constants, never a family's split assignment.
FAMILIES = {
    'train': {
        'add_constant': lambda i: (f'pub fn v{i}() -> i32 {{ {i} }}', f'pub fn v{i}() -> i32 {{ {i} + 1 }}'),
        'invert_bool': lambda i: (f'pub fn flag{i}(x: bool) -> bool {{ x }}', f'pub fn flag{i}(x: bool) -> bool {{ !x }}'),
    },
    'dev': {
        'sum_pair': lambda i: (f'pub fn pair{i}(a: i32, b: i32) -> i32 {{ a - b }}', f'pub fn pair{i}(a: i32, b: i32) -> i32 {{ a + b }}'),
        'empty_check': lambda i: (f'pub fn text{i}(s: &str) -> bool {{ !s.is_empty() }}', f'pub fn text{i}(s: &str) -> bool {{ s.is_empty() }}'),
    },
}

def records():
    for split, families in FAMILIES.items():
        for family, make in families.items():
            for i in range(16):
                before, after = make(i)
                yield {'id': f'{family}-{i:02}', 'split': split, 'family': family,
                       'instruction': family, 'before': before, 'after': after,
                       'origin': 'project-original-template-v1'}

def validate(rows):
    owners, exact, normalized = {}, {}, {}
    import re
    for row in rows:
        split, family = row['split'], row['family']
        assert owners.setdefault(family, split) == split
        assert row['before'] != row['after']
        for field in ('before', 'after'):
            content = row[field]
            digest = hashlib.sha256(content.encode()).hexdigest()
            assert exact.setdefault(digest, split) == split, 'cross-split exact overlap'
            key = re.sub(r'\d+', '#', content)
            assert normalized.setdefault(key, split) == split, 'cross-split normalized overlap'
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

if __name__ == '__main__':
    data = list(records())
    print(json.dumps({'count': len(data), 'train': sum(r['split'] == 'train' for r in data),
                      'dev': sum(r['split'] == 'dev' for r in data), 'sha256': validate(data)}, sort_keys=True))
