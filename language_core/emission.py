"""Conservative shared emission boundary and explicit symbol mapping."""
from .codec import fail
from .graph import validate

def validate_emittable(program):
    validate(program)
    if len(program['modules'])!=1: fail('UNSUPPORTED_FEATURE','multi-module lowering not implemented')
    if any(t['kind']=='ref' for t in program['types']): fail('UNSUPPORTED_FEATURE','reference lowering not implemented')
    if any(s['kind']!='function' for s in program['symbols']): fail('UNSUPPORTED_FEATURE','non-function symbol lowering not implemented')
    return program

def export_map(program,target):
    """Return generated identifiers; this does not prove target ABI equivalence."""
    validate_emittable(program)
    supported={'java','python','javascript','typescript','ruby','kotlin','go','swift','dart','c','cpp','rust','csharp','php','lua','r','amd64-sysv'}
    if target not in supported: fail('UNSUPPORTED_FEATURE','target')
    exported=set(program['modules'][0]['exports']); syms={s['id']:s for s in program['symbols']}
    if any(i not in syms or syms[i]['kind']!='function' for i in exported): fail('UNSUPPORTED_FEATURE','non-function export')
    prefix='F' if target in ('go','csharp') else 'f'
    return [{'symbol':sid,'sourceName':syms[sid]['name'],'generatedName':prefix+sid} for sid in sorted(exported)]
