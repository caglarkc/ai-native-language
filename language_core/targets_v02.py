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


def emit_source(program, target):
    """Generate unbound source from P alone; dependency validation is separate."""
    emitter, _, _, _, _ = _target(target)
    return emitter(program)


def emit_bound(program, target, manifest, core, artifacts, *, runtime_artifact=None):
    """Resolve a target-specific core and dependency artifacts before emission."""
    _, emitter, _, _, _ = _target(target)
    if target == 'python':
        if runtime_artifact is not None: fail('INVALID_FORMAT', 'unexpected runtime artifact')
        return emitter(program, manifest, core, artifacts)
    return emitter(program, manifest, core, artifacts, runtime_artifact=runtime_artifact)
