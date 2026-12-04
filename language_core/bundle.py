"""Explicit manifest and dependency artifact matching for deterministic clients."""
import hashlib
import re
from .codec import canonical, fail
from .graph import validate

HASH=re.compile(r'[0-9a-f]{64}\Z')

def _object(v, fields):
    if not isinstance(v,dict) or set(v)!=set(fields): fail('INVALID_FORMAT','manifest fields')
def _text(v):
    if not isinstance(v,str): fail('INVALID_FORMAT','manifest identifier')
    try: size=len(v.encode('utf-8'))
    except UnicodeError: fail('INVALID_FORMAT','manifest identifier Unicode')
    if not 1<=size<=256: fail('INVALID_FORMAT','manifest identifier')
def _hash(v):
    if not isinstance(v,str) or not HASH.fullmatch(v): fail('INVALID_FORMAT','manifest hash')
def core_hash(core):
    _object(core,('manifestVersion','semanticVersion','codecVersion','profile','compiler','runtime','dependencies','createdFrom'))
    if core['manifestVersion']!='0.1': fail('UNSUPPORTED_VERSION','core manifest')
    for key in ('semanticVersion','codecVersion'): _text(core[key])
    _object(core['profile'],('id','version'))
    for v in core['profile'].values(): _text(v)
    for key in ('compiler','runtime'):
        _object(core[key],('id','version','sha256')); _text(core[key]['id']); _text(core[key]['version']); _hash(core[key]['sha256'])
    _object(core['createdFrom'],('repositoryCommit',)); _text(core['createdFrom']['repositoryCommit'])
    if not isinstance(core['dependencies'],list): fail('INVALID_FORMAT','core dependencies')
    names=[]
    for dep in core['dependencies']:
        _object(dep,('name','version','sha256')); _text(dep['name']); _text(dep['version']); _hash(dep['sha256']); names.append(dep['name'])
    if names!=sorted(set(names)): fail('INVALID_FORMAT','dependency order')
    return hashlib.sha256(canonical(core)).hexdigest()

def resolve(manifest, core, artifacts, *, supported_semantic=("0.1",)):
    """Verify supplied bytes and return declared exports for graph validation.

    `artifacts` maps dependency name to exact bytes; no network or model access.
    Compiler/runtime artifacts are verified by the operation that executes them.
    """
    _object(manifest,('format','semantic','profile','bundle','dependencies'))
    if manifest['format']!='0.1' or manifest['semantic'] not in supported_semantic: fail('UNSUPPORTED_VERSION','package semantic version')
    _object(manifest['profile'],('id','version')); _hash(manifest['bundle'])
    if core_hash(core)!=manifest['bundle'] or core['semanticVersion']!=manifest['semantic'] or core['codecVersion']!='0.1' or core['profile']!=manifest['profile']: fail('INCOMPATIBLE_BUNDLE','core mismatch')
    if not isinstance(manifest['dependencies'],list) or not isinstance(artifacts,dict): fail('INVALID_FORMAT','dependencies')
    names=[]; resolved={}; exact=[]
    for dep in manifest['dependencies']:
        _object(dep,('name','version','sha256','exports')); name=dep['name']; _text(name); _text(dep['version']); _hash(dep['sha256']); names.append(name)
        if not isinstance(dep['exports'],list): fail('INVALID_FORMAT','exports')
        raw=artifacts.get(name)
        if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=dep['sha256']: fail('UNRESOLVED_BINDING','dependency artifact mismatch')
        resolved[name]=dep; exact.append({k:dep[k] for k in ('name','version','sha256')})
    if names!=sorted(set(names)): fail('INVALID_FORMAT','dependency order')
    if exact!=core['dependencies']: fail('INCOMPATIBLE_BUNDLE','core dependency mismatch')
    return resolved

def validate_package(program, manifest, core, artifacts):
    return validate(program,resolve(manifest,core,artifacts))
