"""Source-facing Python str adapter for the explicit P 0.2 Unicode profile."""
import keyword
from .codec import fail
from .emit_python_v02 import emit_python
from .schema_v02 import materialize, reject_exception_objects

def emit_python_str(program):
    _,instructions=materialize(program);reject_exception_objects(instructions);name=program.get('entryName')
    if not isinstance(name,str) or not name.isidentifier() or keyword.iskeyword(name) or name in ('_execute','_wrap','_div','_fop','_big_div','bounded_bigint','_text','UnicodeText','Text','Float64','Heap','Type','VMThrow','Completion','exception_matches','len','type','int','bool','str','isinstance','ValueError','RuntimeError','IndexError','TypeError','ZeroDivisionError'): fail('UNSUPPORTED_FEATURE','Python entry name')
    inputs=[op for op in instructions if op['op']=='input']
    if any(op['type'].kind not in ('unicode','i32','bigint','f64','bool') or op['type'].nullable for op in inputs): fail('UNSUPPORTED_FEATURE','Python string adapter inputs')
    internal='__p_'+program['programId']
    if name==internal: fail('CONFLICT','Python entry name')
    generated=emit_python(program).replace('\ndef run(', '\ndef '+internal+'(', 1)
    names=['_arg'+str(i) for i in range(len(inputs))];lines=[generated,'', 'def '+name+'('+', '.join(names)+'):']
    for n,op in zip(names,inputs):
        if op['type'].kind=='f64': lines.append('    if type('+n+') is not float: raise TypeError("float input required")')
        if op['type'].kind=='unicode': lines.append('    if type('+n+') is not str: raise TypeError("str input required")')
    args=['UnicodeText.from_string('+n+')' if op['type'].kind=='unicode' else 'Float64.from_float('+n+')' if op['type'].kind=='f64' else n for n,op in zip(names,inputs)]
    lines += ['    _result, _, _ = '+internal+'('+', '.join(args)+')', '    if _result.kind == "throw":', '        if _result.value == "python.IndexError": raise IndexError("string index out of range")', '        if _result.value == "python.ZeroDivisionError": raise ZeroDivisionError("integer division or modulo by zero")', '        raise RuntimeError(_result.value)', '    if _result.kind != "return": raise RuntimeError("missing return")', '    return _result.value.to_string() if isinstance(_result.value, UnicodeText) else _result.value.to_float() if isinstance(_result.value, Float64) else _result.value']
    return '\n'.join(lines)+'\n'
