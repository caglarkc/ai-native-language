"""Source-facing Python str adapter for the explicit P 0.2 Unicode profile."""
import keyword
from .codec import fail
from .emit_python_v02 import emit_python
from .schema_v02 import materialize

def _allow_index_error_payloads(instructions):
    pending=[instructions];nodes=[];allowed=set()
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            nodes.append(node)
            if node.get('op')=='exceptionNew':
                if (node.get('name'),tuple(node.get('ancestors',[]))) not in (('python.IndexError',('python.LookupError','python.Exception','python.BaseException')),('python.OverflowError',('python.ArithmeticError','python.Exception','python.BaseException')),('python.ValueError',('python.Exception','python.BaseException'))): fail('UNSUPPORTED_FEATURE','Python exception object adapter')
                allowed.add(node['id'])
            if node.get('op') in ('exceptionMessage','exceptionIs') or 'bind' in node and 'body' in node and 'type' in node: fail('UNSUPPORTED_FEATURE','Python exception object adapter')
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
    for node in nodes:
        if node.get('op')=='throwValue' and node.get('value') not in allowed: fail('UNSUPPORTED_FEATURE','Python exception object adapter')
        for key,value in node.items():
            if key=='id' and node.get('op')=='exceptionNew' or key=='value' and node.get('op')=='throwValue': continue
            stack=[value]
            while stack:
                item=stack.pop()
                if isinstance(item,str) and item in allowed: fail('UNSUPPORTED_FEATURE','Python exception object escape')
                if isinstance(item,dict):
                    if 'op' not in item: stack.extend(item.values())
                elif isinstance(item,list): stack.extend(item)

def emit_python_str(program):
    _,instructions=materialize(program);_allow_index_error_payloads(instructions);name=program.get('entryName')
    if not isinstance(name,str) or not name.isidentifier() or keyword.iskeyword(name) or name in ('_execute','_wrap','_div','_fop','_big_div','bounded_bigint','_text','UnicodeText','Text','Float64','Heap','Type','VMThrow','Completion','ExceptionValue','exception_matches','len','type','int','bool','str','isinstance','ValueError','RuntimeError','IndexError','OverflowError','TypeError','ZeroDivisionError'): fail('UNSUPPORTED_FEATURE','Python entry name')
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
    lines += ['    _result, _, _ = '+internal+'('+', '.join(args)+')', '    if _result.kind == "throw":', '        if isinstance(_result.value, ExceptionValue) and _result.value.type_name == "python.IndexError": raise IndexError(_result.value.message.to_string())', '        if isinstance(_result.value, ExceptionValue) and _result.value.type_name == "python.OverflowError": raise OverflowError(_result.value.message.to_string())', '        if isinstance(_result.value, ExceptionValue) and _result.value.type_name == "python.ValueError": raise ValueError(_result.value.message.to_string())', '        if _result.value == "python.IndexError": raise IndexError()', '        if _result.value == "python.ZeroDivisionError": raise ZeroDivisionError("integer division or modulo by zero")', '        raise RuntimeError(_result.value)', '    if _result.kind != "return": raise RuntimeError("missing return")', '    return _result.value.to_string() if isinstance(_result.value, UnicodeText) else _result.value.to_float() if isinstance(_result.value, Float64) else _result.value']
    return '\n'.join(lines)+'\n'
