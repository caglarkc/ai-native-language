"""Validation of optional R and trace records; never used as P semantics."""
import base64
import binascii
import hashlib
import re
from .codec import fail
from .graph import validate

HASH=re.compile(r'[0-9a-f]{64}\Z')

def _object(value, fields):
    if not isinstance(value,dict) or set(value)!=set(fields): fail('INVALID_FORMAT','provenance record')

def validate_r(program, r):
    validate(program); _object(r,('revision','files'))
    if r['revision']!=program['revision']: fail('STALE_REVISION','provenance revision')
    if not isinstance(r['files'],list): fail('INVALID_FORMAT','provenance files')
    paths=set(); sources={}; total=0
    if len(r['files'])>1000000: fail('RESOURCE_LIMIT','source count')
    for f in r['files']:
        _object(f,('path','sourceHash','bytesBase64','encoding','lineEnding'))
        path=f['path']
        if not isinstance(path,str) or not path or '\\' in path or path.startswith('/') or any(x in ('','.','..') for x in path.split('/')) or ':' in path: fail('INVALID_FORMAT','source path')
        if path in paths: fail('INVALID_FORMAT','duplicate source path')
        paths.add(path); h=f['sourceHash']; text=f['bytesBase64']
        if not isinstance(h,str) or not HASH.fullmatch(h) or not isinstance(text,str): fail('INVALID_FORMAT','source hash or encoding')
        if f['encoding']!='UTF-8' or f['lineEnding'] not in ('LF','CRLF','mixed'): fail('UNSUPPORTED_FEATURE','source encoding')
        if len(text)>((128*1024*1024+2)//3)*4: fail('RESOURCE_LIMIT','source bytes')
        total+=len(text)
        if total>256*1024*1024: fail('RESOURCE_LIMIT','provenance bytes')
        try:
            raw=base64.b64decode(text,validate=True)
            if base64.b64encode(raw).decode('ascii')!=text: fail('INVALID_FORMAT','noncanonical base64')
            raw.decode('utf-8')
        except (ValueError,UnicodeError,binascii.Error) as e: fail('INVALID_FORMAT','source bytes')
        if hashlib.sha256(raw).hexdigest()!=h: fail('INTEGRITY_FAILURE','source digest')
        sources[h]=raw
    return sources

def validate_trace(program, trace, sources):
    validate(program); _object(trace,('revision','entries'))
    if trace['revision']!=program['revision']: fail('STALE_REVISION','trace revision')
    if not isinstance(trace['entries'],list) or not isinstance(sources,dict): fail('INVALID_FORMAT','trace entries or sources')
    if len(trace['entries'])>1000000: fail('RESOURCE_LIMIT','trace entries')
    nodes={program['programId']}
    for name in ('modules','types','symbols','literals','operations','regions','blocks'):
        for record in program[name]:
            nodes.add(record['id'])
            if name=='blocks': nodes.update(q['id'] for q in record['parameters'])
            if name=='operations' and record['result']: nodes.add(record['result']['id'])
    for entry in trace['entries']:
        _object(entry,('node','sourceHash','start','end')); node=entry['node']; h=entry['sourceHash']; start=entry['start']; end=entry['end']
        if not isinstance(node,str) or node not in nodes: fail('INVALID_PROGRAM','trace node')
        if not isinstance(h,str) or not HASH.fullmatch(h) or h not in sources: fail('UNRESOLVED_BINDING','trace source')
        raw=sources[h]
        if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=h: fail('INTEGRITY_FAILURE','trace source digest')
        if type(start) is not int or type(end) is not int or not 0<=start<=end<=len(raw): fail('INVALID_FORMAT','trace range')
    return trace
