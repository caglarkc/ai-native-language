"""Bounded declarative single-file edits. Never executes the edited bytes."""
import hashlib
import json

MAX_MANIFEST = 32 * 1024
MAX_SOURCE = 64 * 1024
MAX_EDITS = 32


def apply_manifest(raw, base, expected_fixture, expected_revision):
    if len(raw) > MAX_MANIFEST or len(base) > MAX_SOURCE:
        raise ValueError('size')
    base.decode('utf-8', 'strict')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate key')
            result[key] = value
        return result
    doc = json.loads(raw.decode('utf-8', 'strict'), object_pairs_hook=pairs)
    if not isinstance(doc, dict) or set(doc) != {'schema_version', 'fixture_id', 'revision', 'base_sha256', 'operations'}:
        raise ValueError('schema')
    if type(doc['schema_version']) is not int or doc['schema_version'] != 1 or doc['fixture_id'] != expected_fixture or doc['revision'] != expected_revision or doc['base_sha256'] != hashlib.sha256(base).hexdigest():
        raise ValueError('revision or hash')
    if not isinstance(doc['operations'], list) or not 1 <= len(doc['operations']) <= MAX_EDITS:
        raise ValueError('operations')
    edits = []
    for edit in doc['operations']:
        if not isinstance(edit, dict) or set(edit) != {'path', 'start', 'end', 'replacement'} or edit['path'] != 'src/lib.rs':
            raise ValueError('edit schema')
        start, end, text = edit['start'], edit['end'], edit['replacement']
        if type(start) is not int or type(end) is not int or not isinstance(text, str) or not 0 <= start <= end <= len(base):
            raise ValueError('edit fields')
        base[:start].decode('utf-8', 'strict')
        base[:end].decode('utf-8', 'strict')
        edits.append((start, end, text.encode('utf-8', 'strict')))
    edits.sort(key=lambda e: (e[0], e[1]))
    for left, right in zip(edits, edits[1:]):
        if left[1] > right[0] or left[0] == right[0]:
            raise ValueError('overlap or ambiguous insertion')
    result = base
    for start, end, text in reversed(edits):
        result = result[:start] + text + result[end:]
        if len(result) > MAX_SOURCE:
            raise ValueError('result size')
    result.decode('utf-8', 'strict')
    return result
