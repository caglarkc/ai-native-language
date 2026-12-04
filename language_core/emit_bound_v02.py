"""Hash-bound experimental Python emission for the P 0.2 region profile."""
import base64
import hashlib
from pathlib import Path
from .bundle import resolve
from .codec import canonical, fail
from .emit_python_v02 import emit_python
from .emit_javascript_v02 import emit_javascript
from .emit_typescript_v02 import emit_typescript
from .emit_java_v02 import emit_java
from .emit_go_v02 import emit_go
from .emit_csharp_v02 import emit_csharp
from .emit_rust_v02 import emit_rust
from .emit_c_v02 import emit_c, emit_cpp
from .emit_kotlin_v02 import emit_kotlin
from .emit_swift_v02 import emit_swift
from .emit_ruby_v02 import emit_ruby
from .emit_dart_v02 import emit_dart
from .emit_php_v02 import emit_php
from .emit_lua_v02 import emit_lua
from .emit_r_v02 import emit_r
from .emit_amd64_v02 import emit_amd64

ROOT=Path(__file__).resolve().parent
RUNTIME=('codec.py','values_v02.py')
COMPILER=('codec.py','emit_python_v02.py','runtime_v02.py','schema_v02.py','values_v02.py')
JS_COMPILER=('codec.py','emit_javascript_v02.py','runtime_v02.py','schema_v02.py','values_v02.py')

def local_manifests(target="python"):
    def manifest(files):
        entries=[]
        for name in files:
            raw=(ROOT/name).read_bytes();entries.append({'path':'language_core/'+name,'sha256':hashlib.sha256(raw).hexdigest()})
        data=canonical({'files':entries});return data,hashlib.sha256(data).hexdigest()
    if target not in ('python','javascript','typescript','java','go','csharp','rust','c','cpp','kotlin','swift','ruby','dart','php','lua','r','amd64-sysv'): fail('UNSUPPORTED_FEATURE','target')
    runtime,runtime_hash=manifest(RUNTIME);compiler,compiler_hash=manifest(('codec.py','emit_amd64_v02.py','emit_c_v02.py','runtime_v02.py','schema_v02.py','values_v02.py') if target=='amd64-sysv' else COMPILER if target=='python' else ('codec.py','emit_'+('c' if target=='cpp' else target)+'_v02.py','runtime_v02.py','schema_v02.py','values_v02.py') if target in ('java','go','csharp','rust','c','cpp','kotlin','swift','ruby','dart','php','lua','r','amd64-sysv') else JS_COMPILER+('emit_typescript_v02.py',) if target=='typescript' else JS_COMPILER)
    return {'runtime':runtime,'runtimeHash':runtime_hash,'compiler':compiler,'compilerHash':compiler_hash}

def emit(program,manifest,core,artifacts):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'python-region','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests()
    if core['compiler']!={'id':'python-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    if core['runtime']!={'id':'language-core-values','version':'0.2-dev','sha256':actual['runtimeHash']}: fail('INCOMPATIBLE_BUNDLE','runtime artifact')
    source=emit_python(program).encode('utf-8')
    return {'artifact':{'path':'program.py','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeManifest':base64.b64encode(actual['runtime']).decode('ascii'),'runtimeManifestHash':actual['runtimeHash'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_javascript_bound(program,manifest,core,artifacts,*,runtime_artifact):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'javascript-region','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('javascript')
    if core['compiler']!={'id':'javascript-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='node' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Node runtime artifact')
    source=emit_javascript(program).encode('utf-8')
    return {'artifact':{'path':'program.js','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_typescript_bound(program,manifest,core,artifacts,*,runtime_artifact):
    """Bind generated TypeScript and Node runtime; transpiler is caller-managed.

    The TypeScript compiler and transpilation options are not yet bound, so the
    returned source and its eventual executable remain unverified.
    """
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'typescript-region','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('typescript')
    if core['compiler']!={'id':'typescript-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='node' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Node runtime artifact')
    source=emit_typescript(program).encode('utf-8')
    return {'artifact':{'path':'program.ts','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_java_bound(program,manifest,core,artifacts,*,runtime_artifact):
    """Bind Java source emitter and runtime binary; javac remains caller-managed."""
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'java-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('java')
    if core['compiler']!={'id':'java-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='java' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Java runtime artifact')
    source=emit_java(program).encode('utf-8')
    return {'artifact':{'path':'Program.java','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_go_bound(program,manifest,core,artifacts,*,runtime_artifact):
    """Bind Go emitter and supplied go executable; toolchain/stdlib remain unbound."""
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'go-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('go')
    if core['compiler']!={'id':'go-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='go-toolchain' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Go executable artifact')
    source=emit_go(program).encode('utf-8')
    return {'artifact':{'path':'program.go','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_csharp_bound(program,manifest,core,artifacts,*,runtime_artifact):
    """Bind source emitter and supplied dotnet executable; SDK remains unbound."""
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'csharp-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('csharp')
    if core['compiler']!={'id':'csharp-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='dotnet' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','dotnet executable artifact')
    source=emit_csharp(program).encode('utf-8')
    return {'artifact':{'path':'Program.cs','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_rust_bound(program,manifest,core,artifacts,*,runtime_artifact):
    """Bind source emitter and supplied rustc executable; toolchain remains unbound."""
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'rust-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('rust')
    if core['compiler']!={'id':'rust-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='rustc' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','rustc executable artifact')
    source=emit_rust(program).encode('utf-8')
    return {'artifact':{'path':'program.rs','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def _emit_c_family_bound(program,manifest,core,artifacts,runtime_artifact,target):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':target+'-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests(target)
    if core['compiler']!={'id':target+'-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='clang' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','clang executable artifact')
    source=(emit_c(program) if target=='c' else emit_cpp(program)).encode('utf-8')
    return {'artifact':{'path':'program.'+('c' if target=='c' else 'cpp'),'sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_c_bound(program,manifest,core,artifacts,*,runtime_artifact):
    return _emit_c_family_bound(program,manifest,core,artifacts,runtime_artifact,'c')


def emit_cpp_bound(program,manifest,core,artifacts,*,runtime_artifact):
    return _emit_c_family_bound(program,manifest,core,artifacts,runtime_artifact,'cpp')


def emit_kotlin_bound(program,manifest,core,artifacts,*,runtime_artifact):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'kotlin-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('kotlin')
    if core['compiler']!={'id':'kotlin-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='java' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Java runtime artifact')
    source=emit_kotlin(program).encode('utf-8')
    return {'artifact':{'path':'Program.kt','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_swift_bound(program,manifest,core,artifacts,*,runtime_artifact):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'swift-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('swift')
    if core['compiler']!={'id':'swift-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='swiftc' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Swift compiler artifact')
    source=emit_swift(program).encode('utf-8')
    return {'artifact':{'path':'program.swift','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_ruby_bound(program,manifest,core,artifacts,*,runtime_artifact):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'ruby-region','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('ruby')
    if core['compiler']!={'id':'ruby-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='ruby' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Ruby runtime artifact')
    source=emit_ruby(program).encode('utf-8')
    return {'artifact':{'path':'program.rb','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_dart_bound(program,manifest,core,artifacts,*,runtime_artifact):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'dart-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('dart')
    if core['compiler']!={'id':'dart-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='dart' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Dart executable artifact')
    source=emit_dart(program).encode('utf-8')
    return {'artifact':{'path':'program.dart','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_php_bound(program,manifest,core,artifacts,*,runtime_artifact):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'php-region-primitive','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('php')
    if core['compiler']!={'id':'php-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='php' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','PHP executable artifact')
    source=emit_php(program).encode('utf-8')
    return {'artifact':{'path':'program.php','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_lua_bound(program,manifest,core,artifacts,*,runtime_artifact):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'lua-region','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('lua')
    if core['compiler']!={'id':'lua-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='lua' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','Lua executable artifact')
    source=emit_lua(program).encode('utf-8')
    return {'artifact':{'path':'program.lua','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_r_bound(program,manifest,core,artifacts,*,runtime_artifact):
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'r-region','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('r')
    if core['compiler']!={'id':'r-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','runtime artifact')
    if runtime['id']!='r' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','R executable artifact')
    source=emit_r(program).encode('utf-8')
    return {'artifact':{'path':'program.R','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':runtime['sha256'],'compilerManifestHash':actual['compilerHash'],'status':'unverified'}


def emit_amd64_bound(program,manifest,core,artifacts,*,runtime_artifact):
    """Bind both compiler driver bytes and source lowering manifest."""
    import shutil
    resolve(manifest,core,artifacts,supported_semantic=('0.2',))
    if core['profile']!={'id':'amd64-sysv-region-c','version':'0.2-dev'}: fail('INCOMPATIBLE_BUNDLE','target profile')
    actual=local_manifests('amd64-sysv')
    if core['compiler']!={'id':'amd64-sysv-region-emitter','version':'0.2-dev','sha256':actual['compilerHash']}: fail('INCOMPATIBLE_BUNDLE','compiler artifact')
    runtime=core['runtime']
    if not isinstance(runtime_artifact,bytes) or len(runtime_artifact)>256*1024*1024: fail('RESOURCE_LIMIT','compiler artifact')
    compiler=shutil.which('clang')
    if not compiler: fail('UNSUPPORTED_FEATURE','clang unavailable')
    try:
        with open(compiler,'rb') as f: binary=f.read(256*1024*1024+1)
    except OSError: fail('UNSUPPORTED_FEATURE','clang unavailable')
    if len(binary)>256*1024*1024: fail('RESOURCE_LIMIT','compiler executable')
    digest=hashlib.sha256(binary).hexdigest()
    if runtime['id']!='clang' or hashlib.sha256(runtime_artifact).hexdigest()!=runtime['sha256'] or digest!=runtime['sha256']: fail('INCOMPATIBLE_BUNDLE','clang executable artifact')
    source=emit_amd64(program,compiler=compiler).encode('utf-8')
    return {'artifact':{'path':'program.s','sha256':hashlib.sha256(source).hexdigest(),'bytes':base64.b64encode(source).decode('ascii')},'runtimeHash':digest,'compilerManifestHash':actual['compilerHash'],'status':'unverified'}
