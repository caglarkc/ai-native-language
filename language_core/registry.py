"""Explicit core bundle and migration registry; no inferred compatibility."""
import copy
import hashlib
from .codec import canonical, fail
from .graph import validate
from .transactions import digest
from .bundle import core_hash, _object, _text, _hash

class Registry:
    def __init__(self): self._cores={}; self._migrations={}; self._codebooks={}; self._compatibility=set()
    def register_core(self, manifest):
        key=core_hash(manifest); self._cores[key]=copy.deepcopy(manifest); return key
    def require_core(self, key):
        if key not in self._cores: fail('INCOMPATIBLE_BUNDLE','unknown core bundle')
        return copy.deepcopy(self._cores[key])
    def register_codebook(self, core, event_version, codebook, artifact):
        self.require_core(core)
        if event_version!='0.1': fail('UNSUPPORTED_VERSION','event version')
        _object(codebook,('id','version','sha256')); _text(codebook['id']); _text(codebook['version']); _hash(codebook['sha256'])
        if not isinstance(artifact,bytes) or len(artifact)>128*1024*1024: fail('RESOURCE_LIMIT','codebook artifact')
        if hashlib.sha256(artifact).hexdigest()!=codebook['sha256']: fail('INTEGRITY_FAILURE','codebook artifact hash')
        key=(codebook['id'],codebook['version'])
        if key in self._codebooks and self._codebooks[key]!=codebook: fail('CONFLICT','codebook version reused')
        self._codebooks[key]=copy.deepcopy(codebook); self._compatibility.add((core,event_version,key,codebook['sha256']))
        return copy.deepcopy(codebook)
    def require_codebook(self, core, event_version, codebook):
        self.require_core(core); _object(codebook,('id','version','sha256'))
        _text(codebook['id']); _text(codebook['version']); _hash(codebook['sha256'])
        key=(codebook['id'],codebook['version'])
        if (core,event_version,key,codebook['sha256']) not in self._compatibility or self._codebooks.get(key)!=codebook: fail('INCOMPATIBLE_BUNDLE','unregistered codebook combination')
        return copy.deepcopy(codebook)
    def register_migration(self, source, target, artifact_hash, migrate, *, artifact):
        self.require_core(source); self.require_core(target)
        if not callable(migrate) or not isinstance(artifact_hash,str) or len(artifact_hash)!=64 or any(c not in '0123456789abcdef' for c in artifact_hash): fail('INVALID_FORMAT','migration artifact')
        if not isinstance(artifact,bytes) or hashlib.sha256(artifact).hexdigest()!=artifact_hash: fail('INTEGRITY_FAILURE','migration artifact hash')
        key=(source,target)
        if key in self._migrations: fail('CONFLICT','migration already registered')
        self._migrations[key]=(artifact_hash,migrate)
    def migrate(self, program, source, target):
        self.require_core(source); self.require_core(target); validate(program)
        if (source,target) not in self._migrations: fail('UNSUPPORTED_FEATURE','migration path not registered')
        artifact, fn=self._migrations[(source,target)]; before=digest(program); result=fn(copy.deepcopy(program)); validate(result)
        if result['programId']!=program['programId'] or result['revision']!=program['revision']: fail('INVALID_PROGRAM','migration identity')
        return result, {'source':source,'target':target,'artifact':artifact,'inputHash':before,'outputHash':digest(result)}
