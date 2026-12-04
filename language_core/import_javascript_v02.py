"""Conservative JavaScript i32/boolean function subset to experimental P/0.2.

Only a closed, whole-file grammar is accepted. The caller supplies the entry
signature and commits to i32 Number inputs (excluding -0) or Boolean inputs.
No JavaScript source is executed. This is not a general JavaScript parser.
"""
import re
import secrets
from .codec import fail
from .schema_v02 import validate

_NAME=r'[A-Za-z_$][A-Za-z0-9_$]*'
_WS=r'[ \t\r\n]*'
_RESERVED=set('await break case catch class const continue debugger default delete do else enum export extends false finally for function if implements import in instanceof interface let new null package private protected public return static super switch this throw true try typeof var void while with yield arguments eval undefined'.split())


def import_javascript(source, *, signature, program_id=None, entry_name=None):
    if not isinstance(source,str): fail('INVALID_FORMAT','JavaScript source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','JavaScript source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    if re.search(r'[^\x20-\x7e\t\r\n]',source): fail('UNSUPPORTED_FEATURE','JavaScript source character')
    if not isinstance(signature,dict) or set(signature)!={'params','returns'} or not isinstance(signature['params'],list) or len(signature['params'])>64 or any(x not in ('i32','bool') for x in signature['params']) or signature['returns'] not in ('i32','bool'): fail('INVALID_FORMAT','JavaScript signature')
    pattern=_WS+r'function[ \t\r\n]+('+_NAME+r')'+_WS+r'\(([^()]*)\)'+_WS+r'\{'+_WS+r'return[ \t]+([^;{}]+)'+_WS+r';'+_WS+r'\}'+_WS
    match=re.fullmatch(pattern,source)
    if not match: fail('UNSUPPORTED_FEATURE','JavaScript closed function grammar')
    name,raw_params,expression=match.groups()
    if expression.lstrip(' \t').startswith(('\n','\r')): fail('UNSUPPORTED_FEATURE','JavaScript return line terminator')
    if name in _RESERVED or entry_name is not None and entry_name!=name: fail('UNRESOLVED_BINDING','JavaScript entry')
    params=[] if not raw_params.strip() else [x.strip() for x in raw_params.split(',')]
    if len(params)!=len(signature['params']) or len(set(params))!=len(params) or any(not re.fullmatch(_NAME,x) or x in _RESERVED for x in params): fail('INVALID_PROGRAM','JavaScript parameters')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident();fid=ident();scope={};parameters=[]
    for name_param,kind in zip(params,signature['params']):
        pid=ident();scope[name_param]=(pid,kind);parameters.append({'id':pid,'type':{'kind':kind}})
    body=[]
    def atom(raw):
        raw=raw.strip()
        if raw in scope: return scope[raw]
        if raw in ('true','false'):
            value=ident();body.append({'op':'const','id':value,'type':{'kind':'bool'},'value':raw=='true'});return value,'bool'
        if re.fullmatch(r'(?:0|[1-9][0-9]*|-[1-9][0-9]*)',raw):
            if len(raw)>11: fail('UNSUPPORTED_FEATURE','JavaScript integer range')
            value_int=int(raw)
            if not -(1<<31)<=value_int<(1<<31): fail('UNSUPPORTED_FEATURE','JavaScript integer range')
            value=ident();body.append({'op':'const','id':value,'type':{'kind':'i32'},'value':str(value_int)});return value,'i32'
        fail('UNSUPPORTED_FEATURE','JavaScript expression atom')
    e=expression.strip();wrapped=re.fullmatch(r'\('+_WS+'('+_NAME+r'|-?(?:0|[1-9][0-9]*))'+_WS+r'([+-])'+_WS+'('+_NAME+r'|-?(?:0|[1-9][0-9]*))'+_WS+r'\)'+_WS+r'\|'+_WS+r'0',e)
    comparison=re.fullmatch('('+_NAME+r'|-?(?:0|[1-9][0-9]*)|true|false)'+_WS+r'(===|<)'+_WS+'('+_NAME+r'|-?(?:0|[1-9][0-9]*)|true|false)',e)
    if wrapped:
        left,lt=atom(wrapped.group(1));right,rt=atom(wrapped.group(3))
        if lt!='i32' or rt!='i32': fail('INVALID_PROGRAM','JavaScript arithmetic type')
        result=ident();body.append({'op':'add' if wrapped.group(2)=='+' else 'sub','id':result,'left':left,'right':right});kind='i32'
    elif comparison:
        left,lt=atom(comparison.group(1));right,rt=atom(comparison.group(3));operator=comparison.group(2)
        if lt!=rt or operator=='<' and lt!='i32': fail('UNSUPPORTED_FEATURE','JavaScript comparison type')
        result=ident();body.append({'op':'eq' if operator=='===' else 'lt','id':result,'left':left,'right':right});kind='bool'
    elif e.startswith('!'):
        value,kind=atom(e[1:])
        if kind!='bool': fail('UNSUPPORTED_FEATURE','JavaScript truthiness')
        result=ident();body.append({'op':'not','id':result,'value':value})
    else: result,kind=atom(e)
    if kind!=signature['returns']: fail('INVALID_PROGRAM','JavaScript return type')
    body.append({'op':'return','value':result});fn={'op':'function','id':fid,'params':parameters,'returns':{'kind':kind},'body':body}
    input_nodes=[{'op':'input','id':ident(),'type':{'kind':t}} for t in signature['params']];out=ident()
    return validate({'programId':program_id,'revision':revision,'entryName':name,'classes':[],'instructions':[fn]+input_nodes+[{'op':'call','id':out,'callee':fid,'args':[x['id'] for x in input_nodes]},{'op':'return','value':out}]})
