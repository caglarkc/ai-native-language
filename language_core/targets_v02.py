"""Explicit experimental P/0.2 source-target registry and dispatch.

Availability means only that an emitter exists for the validated region subset;
none of these entries asserts full language support or verified equivalence.
"""
from .codec import fail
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
from .emit_bound_v02 import emit, emit_javascript_bound, emit_typescript_bound, emit_java_bound, emit_go_bound, emit_csharp_bound, emit_rust_bound, emit_c_bound, emit_cpp_bound, emit_kotlin_bound, emit_swift_bound, emit_ruby_bound, emit_dart_bound, emit_php_bound, emit_lua_bound, emit_r_bound, emit_amd64_bound

_TARGETS = {
    'amd64-sysv': (emit_amd64, emit_amd64_bound, 'amd64-sysv-region-c', 'program.s', 'clang'),
    'r': (emit_r, emit_r_bound, 'r-region', 'program.R', 'r'),
    'lua': (emit_lua, emit_lua_bound, 'lua-region', 'program.lua', 'lua'),
    'php': (emit_php, emit_php_bound, 'php-region-primitive', 'program.php', 'php'),
    'dart': (emit_dart, emit_dart_bound, 'dart-region-primitive', 'program.dart', 'dart'),
    'ruby': (emit_ruby, emit_ruby_bound, 'ruby-region', 'program.rb', 'ruby'),
    'swift': (emit_swift, emit_swift_bound, 'swift-region-primitive', 'program.swift', 'swiftc'),
    'kotlin': (emit_kotlin, emit_kotlin_bound, 'kotlin-region-primitive', 'Program.kt', 'java'),
    'c': (emit_c, emit_c_bound, 'c-region-primitive', 'program.c', 'clang'),
    'cpp': (emit_cpp, emit_cpp_bound, 'cpp-region-primitive', 'program.cpp', 'clang'),
    'rust': (emit_rust, emit_rust_bound, 'rust-region-primitive', 'program.rs', 'rustc'),
    'csharp': (emit_csharp, emit_csharp_bound, 'csharp-region-primitive', 'Program.cs', 'dotnet'),
    'go': (emit_go, emit_go_bound, 'go-region-primitive', 'program.go', 'go-toolchain'),
    'java': (emit_java, emit_java_bound, 'java-region-primitive', 'Program.java', 'java'),
    'python': (emit_python, emit, 'python-region', 'program.py', 'language-core-values'),
    'javascript': (emit_javascript, emit_javascript_bound, 'javascript-region', 'program.js', 'node'),
    'typescript': (emit_typescript, emit_typescript_bound, 'typescript-region', 'program.ts', 'node'),
}
_PLANNED = ()


def capabilities():
    """Return a fresh, serializable inventory without implying conformance."""
    result = []
    for target in sorted((*_TARGETS, *_PLANNED)):
        if target in _TARGETS:
            _, _, profile, path, runtime = _TARGETS[target]
            result.append({'target':target, 'semantic':'0.2', 'status':'experimental',
                           'profile':profile, 'artifact':path, 'runtime':runtime,
                           'verified':False})
        else:
            result.append({'target':target, 'semantic':'0.2', 'status':'unavailable',
                           'verified':False})
    return result


def _target(target):
    if not isinstance(target, str) or target not in _TARGETS:
        fail('UNSUPPORTED_FEATURE', 'P 0.2 target unavailable')
    return _TARGETS[target]


def emit_source(program, target, *, effect_manifest=None, global_manifest=None):
    """Generate P source with explicit optional effect and global contracts."""
    emitter, _, _, _, _ = _target(target)
    return emitter(program,effect_manifest=effect_manifest,global_manifest=global_manifest)


def emit_collection_entry_source(collection,module,name,target):
    """Emit one source-bound entry with its declared state/effect contracts.

    This does not execute initializers or bind adapters. The caller must provide
    the returned initial state and the explicitly authorized adapter artifacts.
    """
    from .multi_project_v02 import validate_collection
    from .shared_project_v02 import decode_initial_state
    from .java_build_v02 import effect_manifest_from_build
    validate_collection(collection,allow_initializers=True)
    if collection.get('initializers'): fail('UNSUPPORTED_FEATURE','entry emission requires project initialization')
    matches=[entry for item in collection['modules'] if item['name']==module for entry in item['exports'] if entry['name']==name]
    if len(matches)!=1: fail('UNRESOLVED_BINDING','public entry')
    entry=matches[0];source_manifest=entry.get('sourceManifest',{});effect_manifest=None
    if isinstance(source_manifest,dict) and source_manifest.get('sourceLevel') in (17,21) and 'build' in source_manifest:
        declared=effect_manifest_from_build(source_manifest['build'],entry['program'])
        if declared['effects']: effect_manifest=declared
    global_manifest=None
    if 'state' in collection: global_manifest,_=decode_initial_state(collection['state'])
    source=emit_source(entry['program'],target,effect_manifest=effect_manifest,global_manifest=global_manifest)
    return {'source':source,'target':target,'effectManifest':effect_manifest,'globalManifest':global_manifest,'initialState':collection.get('state'),'status':'unverified'}


def emit_bound(program, target, manifest, core, artifacts, *, runtime_artifact=None):
    """Resolve a target-specific core and dependency artifacts before emission."""
    _, emitter, _, _, _ = _target(target)
    if target == 'python':
        if runtime_artifact is not None: fail('INVALID_FORMAT', 'unexpected runtime artifact')
        return emitter(program, manifest, core, artifacts)
    return emitter(program, manifest, core, artifacts, runtime_artifact=runtime_artifact)
