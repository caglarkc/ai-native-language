#!/usr/bin/env python3
"""Verify split rights, timestamps, materialized bytes, and an opaque seal."""
import hashlib
import json
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_record(record, base):
    if record.get('fork') is not False or not record.get('rights_decision_time') or not record.get('materialization_time') or not record.get('rights_scope'):
        raise ValueError('rights or source evidence missing')
    if record['rights_decision_time'] > record['materialization_time']:
        raise ValueError('rights decision after materialization')
    if record.get('commit_time', '') < '2025-01-01T00:00:00Z':
        raise ValueError('final time window')
    if len(record.get('revision', '')) != 40 or record.get('license') != 'Apache-2.0' or not record.get('license_sha256'):
        raise ValueError('revision or license missing')
    license_file = Path(base) / record['id'] / 'license'
    if digest(license_file.read_bytes()) != record['license_sha256']:
        raise ValueError('license integrity')
    files = record.get('files', [])
    if len(files) < 4:
        raise ValueError('insufficient files')
    for file in files:
        locator = Path(file['locator'])
        if locator.is_absolute() or '..' in locator.parts:
            raise ValueError('invalid locator')
        data = (Path(base) / locator).read_bytes()
        if len(data) != file.get('bytes') or not file.get('sha256') or digest(data) != file['sha256']:
            raise ValueError('content integrity')


def verify_manifest(manifest, base, excluded_upstreams=()):
    records = manifest['records']
    names = {r['upstream'].lower() for r in records}
    if len(records) < 3 or len(names) != len(records) or names & {name.lower() for name in excluded_upstreams}:
        raise ValueError('family uniqueness or count')
    reviews = manifest.get('lineage_review', [])
    if {r.get('id') for r in reviews} != {r['id'] for r in records} or any(r.get('error') or r.get('fork') or r.get('parent_present') or r.get('description_crossref') for r in reviews):
        raise ValueError('lineage review missing')
    for record in records:
        verify_record(record, base)


def make_seal(manifest_bytes, manifest):
    rows = sorted((f['id'], f['bytes'], f['sha256']) for r in manifest['records'] for f in r['files'])
    canonical = json.dumps(rows, separators=(',', ':'), ensure_ascii=True).encode()
    return {'manifest_sha256': digest(manifest_bytes), 'materialized_inventory_sha256': digest(canonical), 'file_count': len(rows)}


def verify_seal(seal, manifest_bytes, manifest):
    if seal != make_seal(manifest_bytes, manifest):
        raise ValueError('seal integrity')
