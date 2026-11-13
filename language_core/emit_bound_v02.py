"""Hash-bound experimental Python emission for the P 0.2 region profile."""
import base64
import hashlib
from pathlib import Path
from .bundle import resolve
from .codec import canonical, fail
from .emit_python_v02 import emit_python

ROOT=Path(__file__).resolve().parent
RUNTIME=('codec.py','values_v02.py')
COMPILER=('codec.py','emit_python_v02.py','runtime_v02.py','schema_v02.py','values_v02.py')

def local_manifests():
    def manifest(files):
        entries=[]
        for name in files:
            raw=(ROOT/name).read_bytes();entries.append({'path':'language_core/'+name,'sha256':hashlib.sha256(raw).hexdigest()})
        data=canonical({'files':entries});return data,hashlib.sha256(data).hexdigest()
    runtime,runtime_hash=manifest(RUNTIME);compiler,compiler_hash=manifest(COMPILER)
    return {'runtime':runtime,'runtimeHash':runtime_hash,'compiler':compiler,'compilerHash':compiler_hash}

def emit(program,manifest,core,artifacts):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'python-region','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests()
    if core['compiler']!={'id':'python-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    if core['runtime']!={'id':'language-core-values','version':'0.2-dev','sha256':actual['runtimeHash']}: fail('INCOMPATIBLE_BUNDLE','runtime artifact')
    source=emit_python(program).encode('utf-8')
    return {'artifact':{'path':'program.py','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeManifest':base64.b64encode(actual['runtime']).decode('ascii'),'runtimeManifestHash':actual['runtimeHash'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}
