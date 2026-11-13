#!/usr/bin/env python3
"""Verify split rights, timestamps, materialized bytes, and an opaque seal."""
import datetime
import hashlib
import json
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def utc_time(value):
    if not isinstance(value, str):
        raise ValueError('timestamp missing')
    try:
        result = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as exc:
        raise ValueError('invalid timestamp') from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError('naive timestamp')
    return result.astimezone(datetime.timezone.utc)


def verify_record(record, base):
    if record.get('fork') is not False:
        raise ValueError('source evidence missing')
    if record.get('permissions') != {'local_download': 'allowed', 'evaluate': 'allowed'}:
        raise ValueError('required rights not explicitly allowed')
    rights_time = utc_time(record.get('rights_decision_time'))
    materialization_time = utc_time(record.get('materialization_time'))
    if rights_time > materialization_time:
        raise ValueError('rights decision after materialization')
    if utc_time(record.get('commit_time')) < datetime.datetime(2025, 1, 1, tzinfo=datetime.timezone.utc):
        raise ValueError('final time window')
    revision = record.get('revision', '')
    if len(revision) != 40 or any(c not in '0123456789abcdef' for c in revision) or record.get('license') != 'Apache-2.0' or not record.get('license_sha256'):
        raise ValueError('revision or license missing')
    license_file = Path(base) / record['id'] / 'license'
    if digest(license_file.read_bytes()) != record['license_sha256']:
        raise ValueError('license integrity')
    files = record.get('files', [])
    if len(files) < 4:
        raise ValueError('insufficient files')
    for file in files:
        review_started = utc_time(file.get('review_started_at'))
        if file.get('review_completion_evidence') != 'f02_collector_sequential_execution':
            raise ValueError('review completion evidence missing or unsupported')
        review_completed_by = utc_time(file.get('review_completed_no_later_than'))
        if review_started > review_completed_by or review_completed_by > rights_time:
            raise ValueError('file review after rights decision')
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
    ids = [r.get('id') for r in records]
    files = [f for r in records for f in r.get('files', [])]
    if None in ids or len(set(ids)) != len(ids) or len(files) < 12:
        raise ValueError('family identifiers or count')
    for key in ('id', 'locator', 'sha256'):
        values = [f.get(key) for f in files]
        if any(not isinstance(value, str) or not value for value in values) or len(set(values)) != len(values):
            raise ValueError('file identifier, locator, or content not unique')
    reviews = manifest.get('lineage_review', [])
    if {r.get('id') for r in reviews} != set(ids) or any(r.get('error') or r.get('fork') or r.get('parent_present') or r.get('description_crossref') for r in reviews):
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
