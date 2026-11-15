"""Closed-world, explicit P/0.2 pure-function linker (experimental).

Bindings replace calls to caller-local stub functions with target functions.
The link is static, not a shared heap, module loader, or foreign-effect ABI.
"""
import copy
from .codec import fail
from .multi_project_v02 import validate_collection, _revision
from .schema_v02 import validate

_PURE={'input','function','const','bytes','bytesConcat','bytesLength','text','unicode','unicodeConcat','unicodeLength','unicodeAt','unicodeEquals','textEquals','concat','length','charAt','codePointLength','codePointAt','not','add','sub','mul','div','eq','lt','call','return','if','cfg'}

def _functions(program):
    return {x['id']:x for x in program['instructions'] if x['op']=='function'}

def _walk(value):
    stack=[value]
    while stack:
        x=stack.pop()
        if isinstance(x,dict):
            if 'op' in x:
                if x['op'] not in _PURE: fail('UNSUPPORTED_FEATURE','linker pure operation subset')
                yield x
            stack.extend(x.values())
        elif isinstance(x,list): stack.extend(x)

def _signature(fn):
    return ([p['type'] for p in fn['params']],fn['returns'])

def link_collection(collection,bindings):
    """Return a linked snapshot and its explicit bindings, preserving source origins.

    Bindings are `{fromModule,fromEntry,stub,toModule,toEntry,symbol}`. Each
    ID names a function in the corresponding entry. Every stub call is replaced;
    signatures must agree. Input snapshots remain unchanged.
    """
    validate_collection(collection)
    if not isinstance(bindings,list) or not bindings or len(bindings)>1000: fail('INVALID_FORMAT','link bindings')
    entries={(m['name'],e['name']):e for m in collection['modules'] for e in m['exports']}
    funcs={};seen=set()
    for key,entry in entries.items():
        p=entry['program']
        if p['classes']: fail('UNSUPPORTED_FEATURE','linked shared heap or class')
        for _ in _walk(p['instructions']): pass
        funcs[key]=_functions(p)
        for fid in funcs[key]:
            if fid in seen: fail('CONFLICT','function identities collide across modules')
            seen.add(fid)
    replacements={};records=[]
    for b in bindings:
        if not isinstance(b,dict) or set(b)!={'fromModule','fromEntry','stub','toModule','toEntry','symbol'}: fail('INVALID_FORMAT','link binding fields')
        src=(b['fromModule'],b['fromEntry']);dst=(b['toModule'],b['toEntry'])
        try: stub=funcs[src][b['stub']];target=funcs[dst][b['symbol']]
        except (KeyError,TypeError): fail('UNRESOLVED_BINDING','link function')
        if src==dst or _signature(stub)!=_signature(target): fail('INCOMPATIBLE_BUNDLE','link function signature')
        if not any(op['op']=='call' and op['callee']==b['stub'] for op in _walk(entries[src]['program']['instructions'])): fail('UNRESOLVED_BINDING','stub has no calls')
        if b['stub'] in replacements: fail('CONFLICT','duplicate link stub')
        replacements[b['stub']]=b['symbol'];records.append(copy.deepcopy(b))
    if any(v in replacements for v in replacements.values()): fail('UNSUPPORTED_FEATURE','link to another stub')
    all_functions=[]
    for key in sorted(funcs):
        for fid in sorted(funcs[key]):
            if fid not in replacements: all_functions.append(copy.deepcopy(funcs[key][fid]))
    for fn in all_functions:
        for op in _walk(fn):
            if op['op']=='call' and op['callee'] in replacements: op['callee']=replacements[op['callee']]
    linked=copy.deepcopy(collection)
    for module in linked['modules']:
        for entry in module['exports']:
            program=entry['program'];root=[op for op in program['instructions'] if op['op']!='function']
            for op in _walk(root):
                if op['op']=='call' and op['callee'] in replacements: op['callee']=replacements[op['callee']]
            program['instructions']=copy.deepcopy(all_functions)+root;program['revision']=_revision();validate(program)
    linked['revision']=_revision();validate_collection(linked)
    return {'collection':linked,'bindings':records,'status':'unverified'}
