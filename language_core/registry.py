"""Explicit core bundle and migration registry; no inferred compatibility."""
import copy
from .codec import canonical, fail
from .graph import validate
from .transactions import digest

class Registry:
    def __init__(self): self._cores={}; self._migrations={}
    def register_core(self, manifest):
        if not isinstance(manifest,dict) or set(manifest)!={'manifestVersion','semanticVersion','codecVersion','profile','compiler','runtime','dependencies','createdFrom'} or manifest['manifestVersion']!='0.1': fail('INCOMPATIBLE_BUNDLE','invalid core manifest')
        key=digest(manifest); self._cores[key]=copy.deepcopy(manifest); return key
    def require_core(self, key):
        if key not in self._cores: fail('INCOMPATIBLE_BUNDLE','unknown core bundle')
        return copy.deepcopy(self._cores[key])
    def register_migration(self, source, target, artifact_hash, migrate):
        self.require_core(source); self.require_core(target)
        if not callable(migrate) or not isinstance(artifact_hash,str) or len(artifact_hash)!=64 or any(c not in '0123456789abcdef' for c in artifact_hash): fail('INVALID_FORMAT','migration artifact')
        key=(source,target)
        if key in self._migrations: fail('CONFLICT','migration already registered')
        self._migrations[key]=(artifact_hash,migrate)
    def migrate(self, program, source, target):
        self.require_core(source); self.require_core(target); validate(program)
        if (source,target) not in self._migrations: fail('UNSUPPORTED_FEATURE','migration path not registered')
        artifact, fn=self._migrations[(source,target)]; before=digest(program); result=fn(copy.deepcopy(program)); validate(result)
        if result['programId']!=program['programId'] or result['revision']!=program['revision']: fail('INVALID_PROGRAM','migration identity')
        return result, {'source':source,'target':target,'artifact':artifact,'inputHash':before,'outputHash':digest(result)}
