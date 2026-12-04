"""Experimental project-source dispatch; target profiles remain partial."""
from importlib import import_module
from .codec import fail

_PROJECT_TARGETS={
    'python':('python','emit_python_project',{}),
    'javascript':('javascript','emit_javascript_project',{}),
    'typescript':('javascript','emit_javascript_project',{'typescript':True}),
    'java':('java','emit_java_project',{}),
    'go':('go','emit_go_project',{}),
    'csharp':('csharp','emit_csharp_project',{}),
    'rust':('rust','emit_rust_project',{}),
    'c':('c','emit_c_project',{}),
    'cpp':('c','emit_c_project',{'cpp':True}),
    'kotlin':('kotlin','emit_kotlin_project',{}),
    'swift':('swift','emit_swift_project',{}),
    'ruby':('ruby','emit_ruby_project',{}),
    'dart':('dart','emit_dart_project',{}),
    'php':('php','emit_php_project',{}),
    'lua':('lua','emit_lua_project',{}),
    'r':('r','emit_r_project',{}),
    'amd64-sysv':('amd64','emit_amd64_project',{}),
}


def emit_project_source(collection,target):
    if not isinstance(target,str) or target not in _PROJECT_TARGETS: fail('UNSUPPORTED_FEATURE','P 0.2 project target unavailable')
    module,method,options=_PROJECT_TARGETS[target]
    return getattr(import_module('.emit_'+module+'_project_v02',__package__),method)(collection,**options)
