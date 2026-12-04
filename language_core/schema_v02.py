"""Experimental persisted P 0.2 region schema and strict materialization.

0.2 is a development schema, not a replacement for the 0.1 contract. Its single
region has no functions, general CFG, inheritance or foreign calls yet.
"""
import copy
import re
from .codec import fail
from .runtime_v02 import evaluate
from .values_v02 import Type

ID=re.compile(r'(?!0{32}$)[0-9a-f]{32}\Z')
DEC=re.compile(r'(?:0|-[1-9][0-9]*|[1-9][0-9]*)\Z')

def _id(value):
    if not isinstance(value,str) or not ID.fullmatch(value): fail('INVALID_PROGRAM','0.2 ID')
    return value

def _type(value,depth=0):
    if depth>32: fail('RESOURCE_LIMIT','array type depth')
    if not isinstance(value,dict) or not isinstance(value.get('kind'),str): fail('INVALID_PROGRAM','0.2 type')
    kind=value['kind']
    if kind in ('bool','i32','i64','bytes','bigint','f64','dynamic','exception','unit','jsobject','jsiterator','jsundefined','jsnull','jsprivate') and set(value)=={'kind'}: return Type(kind)
    if kind in ('text','unicode') and set(value)=={'kind','nullable'}: return Type(kind,nullable=value['nullable'])
    if kind=='ref' and set(value)=={'kind','nominal','nullable'}: return Type(kind,_id(value['nominal']),value['nullable'])
    if kind in ('array','dict','address') and set(value)=={'kind','element','nullable'}: return Type(kind,nullable=value['nullable'],element=_type(value['element'],depth+1))
    fail('UNSUPPORTED_FEATURE','0.2 type shape')

class ClassTable(dict):
    def __init__(self): super().__init__();self.parents={};self.mro={}


def materialize(program):
    if not isinstance(program,dict) or set(program) not in ({'programId','revision','classes','instructions'},{'programId','revision','classes','instructions','entryName'}): fail('INVALID_PROGRAM','0.2 program fields')
    _id(program['programId']);_id(program['revision'])
    if 'entryName' in program and (not isinstance(program['entryName'],str) or not program['entryName'] or len(program['entryName'].encode('utf-8'))>4096): fail('INVALID_PROGRAM','0.2 entry name')
    if not isinstance(program['classes'],list) or not isinstance(program['instructions'],list): fail('INVALID_PROGRAM','0.2 tables')
    if len(program['classes'])>10000: fail('RESOURCE_LIMIT','0.2 class count')
    classes=ClassTable(); class_ids=[]; class_names=set(); field_count=0
    for cls in program['classes']:
        if not isinstance(cls,dict) or set(cls) not in ({'id','fields'},{'id','name','fields'},{'id','fields','parent'},{'id','name','fields','parent'},{'id','fields','parents'},{'id','name','fields','parents'}) or not isinstance(cls['fields'],list): fail('INVALID_PROGRAM','0.2 class')
        if 'name' in cls and (not isinstance(cls['name'],str) or not cls['name'] or len(cls['name'].encode('utf-8'))>4096): fail('INVALID_PROGRAM','0.2 class name')
        if 'name' in cls:
            if cls['name'] in class_names: fail('INVALID_PROGRAM','duplicate 0.2 class name')
            class_names.add(cls['name'])
        cid=_id(cls['id']);class_ids.append(cid); fields={}; names=[]
        field_count+=len(cls['fields'])
        if field_count>1000000: fail('RESOURCE_LIMIT','0.2 field count')
        for field in cls['fields']:
            if not isinstance(field,dict) or set(field)!={'name','type'}: fail('INVALID_PROGRAM','0.2 field')
            name=field['name']
            if not isinstance(name,str) or not name or len(name.encode('utf-8'))>4096: fail('INVALID_PROGRAM','0.2 field name')
            names.append(name);fields[name]=_type(field['type'])
        if names!=sorted(set(names)): fail('INVALID_PROGRAM','0.2 field ordering')
        classes[cid]=fields
        if 'parent' in cls: classes.parents[cid]=(_id(cls['parent']),)
        if 'parents' in cls:
            if not isinstance(cls['parents'],list) or not 1<=len(cls['parents'])<=32: fail('INVALID_PROGRAM','parent classes')
            parents=tuple(_id(x) for x in cls['parents'])
            if len(set(parents))!=len(parents): fail('INVALID_PROGRAM','duplicate parent class')
            classes.parents[cid]=parents
    for child,parents in classes.parents.items():
        for parent in parents:
            if parent not in classes or child==parent: fail('UNRESOLVED_BINDING','parent class')
            for field,t in classes[parent].items():
                if classes[child].get(field)!=t: fail('INVALID_PROGRAM','inherited field layout')
    visiting=set()
    def linearize(child,depth=0):
        if child in classes.mro: return classes.mro[child]
        if child in visiting: fail('INVALID_PROGRAM','class inheritance cycle')
        if depth>128: fail('RESOURCE_LIMIT','class inheritance depth')
        visiting.add(child);parents=classes.parents.get(child,());sequences=[list(linearize(parent,depth+1)) for parent in parents]+[list(parents)];order=[child]
        while any(sequences):
            sequences=[x for x in sequences if x];candidate=next((x[0] for x in sequences if all(x[0] not in y[1:] for y in sequences)),None)
            if candidate is None: fail('INVALID_PROGRAM','inconsistent class method resolution order')
            order.append(candidate)
            for sequence in sequences:
                if sequence and sequence[0]==candidate: sequence.pop(0)
        visiting.remove(child);classes.mro[child]=tuple(order);return classes.mro[child]
    for name in classes: linearize(name)
    if class_ids!=sorted(set(class_ids)): fail('INVALID_PROGRAM','0.2 class ordering')
    def region(items,depth=0):
        if not isinstance(items,list) or depth>128: fail('RESOURCE_LIMIT','0.2 region depth')
        result=[]
        for node in items:
            if not isinstance(node,dict): fail('INVALID_PROGRAM','0.2 instruction')
            out=copy.copy(node)
            if node.get('op')=='input': out['type']=_type(node.get('type'))
            elif node.get('op')=='function':
                params=node.get('params')
                if not isinstance(params,list): fail('INVALID_PROGRAM','0.2 function parameters')
                out['params']=[]
                for param in params:
                    if not isinstance(param,dict) or set(param)!={'id','type'}: fail('INVALID_PROGRAM','0.2 function parameter')
                    out['params'].append({'id':param['id'],'type':_type(param['type'])})
                out['returns']=_type(node.get('returns'));out['body']=region(node.get('body'),depth+1)
            elif node.get('op') in ('cfg','cfgUnit'):
                if node['op']=='cfg': out['type']=_type(node.get('type'))
                blocks=node.get('blocks')
                if not isinstance(blocks,list): fail('INVALID_PROGRAM','0.2 CFG blocks')
                out['blocks']=[]
                for block in blocks:
                    if not isinstance(block,dict) or set(block)!={'id','params','body','term'} or not isinstance(block['params'],list): fail('INVALID_PROGRAM','0.2 CFG block')
                    params=[]
                    for param in block['params']:
                        if not isinstance(param,dict) or set(param)!={'id','type'}: fail('INVALID_PROGRAM','0.2 CFG parameter')
                        params.append({'id':param['id'],'type':_type(param['type'])})
                    out['blocks'].append({'id':block['id'],'params':params,'body':region(block['body'],depth+1),'term':block['term']})
            elif node.get('op') in ('globalLoad','globalStore'): out['type']=_type(node.get('type'))
            elif node.get('op')=='effectCall':
                out['type']=_type(node.get('type')); params=node.get('params')
                if not isinstance(params,list): fail('INVALID_PROGRAM','effect parameters')
                out['params']=[_type(t) for t in params]
            elif node.get('op') in ('arrayNew','dictNew'): out['element']=_type(node.get('element'))
            elif node.get('op') in ('dynamicIs','dynamicUnbox','dynamicRefIs','dynamicRefUnbox'): out['type']=_type(node.get('type'))
            elif node.get('op')=='const':
                out['type']=_type(node.get('type')); t=out['type'];v=node.get('value')
                if t.kind in ('i32','i64','bigint'):
                    limit=4097 if t.kind=='bigint' else 20
                    if not isinstance(v,str) or len(v)>limit or not DEC.fullmatch(v): fail('INVALID_PROGRAM','0.2 integer')
                    out['value']=int(v)
            elif node.get('op')=='stateScope':
                slots=node.get('slots')
                if not isinstance(slots,list): fail('INVALID_PROGRAM','state slots')
                out['slots']=[]
                for slot in slots:
                    if not isinstance(slot,dict) or set(slot)!={'id','type','initial'}: fail('INVALID_PROGRAM','state slot')
                    out['slots'].append({'id':slot['id'],'type':_type(slot['type']),'initial':slot['initial']})
                out['body']=region(node.get('body'),depth+1)
            elif node.get('op') in ('jsIteratorGuardThrow','jsIteratorGuard'): out['body']=region(node.get('body'),depth+1)
            elif node.get('op')=='jsTry':
                out['body']=region(node.get('body'),depth+1)
                out['catch']=region(node.get('catch'),depth+1)
                out['finally']=region(node.get('finally'),depth+1)
            elif node.get('op')=='try':
                out['body']=region(node.get('body'),depth+1); handlers=node.get('handlers')
                if isinstance(handlers,dict): out['handlers']={k:region(v,depth+1) for k,v in handlers.items()}
                elif isinstance(handlers,list):
                    out['handlers']=[]
                    for handler in handlers:
                        if not isinstance(handler,dict) or set(handler) not in ({'type','body'},{'type','body','bind'}): fail('INVALID_PROGRAM','0.2 handler')
                        out['handlers'].append({**({'bind':handler['bind']} if 'bind' in handler else {}),'type':handler['type'],'body':region(handler['body'],depth+1)})
                else: fail('INVALID_PROGRAM','0.2 handlers')
                out['finally']=region(node.get('finally'),depth+1)
            elif node.get('op')=='if': out['then']=region(node.get('then'),depth+1);out['else']=region(node.get('else'),depth+1)
            elif node.get('op')=='loop': out['condition']=region(node.get('condition'),depth+1);out['body']=region(node.get('body'),depth+1)
            result.append(out)
        return result
    instructions=region(program['instructions']);evaluate(classes,instructions,validate_only=True)
    return classes,instructions

def validate(program):
    try: materialize(program)
    except (KeyError,TypeError,UnicodeError,RecursionError,OverflowError) as exc:
        from .codec import CoreError
        raise CoreError('INVALID_PROGRAM','malformed 0.2 program') from exc
    return program

def run(program, *, max_steps=100000,max_objects=10000,return_heap=False,arguments=None,max_bigint_digits=4096):
    try: classes,instructions=materialize(program)
    except (KeyError,TypeError,UnicodeError,RecursionError,OverflowError) as exc:
        from .codec import CoreError
        raise CoreError('INVALID_PROGRAM','malformed 0.2 program') from exc
    return evaluate(classes,instructions,max_steps=max_steps,max_objects=max_objects,return_heap=return_heap,arguments=arguments,max_bigint_digits=max_bigint_digits)


def reject_dynamic_inputs(instructions):
    if any(op.get('op')=='input' and op['type'].kind=='dynamic' for op in instructions):
        fail('UNSUPPORTED_FEATURE','dynamic input ABI is not implemented for this target')


def reject_byte_strings(program):
    """Fail closed until a target has implemented byte string semantics."""
    stack=[program]
    while stack:
        item=stack.pop()
        if isinstance(item,dict):
            if item.get('kind')=='bytes' or item.get('op') in ('bytes','bytesConcat','bytesLength','bytesToUnicode'): fail('UNSUPPORTED_FEATURE','byte strings unsupported by target')
            stack.extend(item.values())
        elif isinstance(item,list): stack.extend(item)


def reject_bigints(program):
    stack=[program]
    while stack:
        item=stack.pop()
        if isinstance(item,dict):
            if item.get('kind')=='bigint' or item.get('op') in ('floorDiv','mod','i32ToBigint','unicodeAtBig'): fail('UNSUPPORTED_FEATURE','bigint unsupported by target')
            stack.extend(item.values())
        elif isinstance(item,list): stack.extend(item)


def reject_f64(program):
    stack=[program]
    while stack:
        item=stack.pop()
        if isinstance(item,dict):
            if item.get('kind')=='f64' or item.get('op') in ('f64','i32ToF64','f64RoundF32','f64Neg','f64Add','f64Sub','f64Mul','f64Div','f64DivIEEE','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'): fail('UNSUPPORTED_FEATURE','binary64 unsupported by target')
            stack.extend(item.values())
        elif isinstance(item,list): stack.extend(item)


def reject_dict_abi(instructions, *, allow_scalar_handles=False, allow_object_handles=False, allow_dynamic_handles=False, allow_nested_handles=False, allow_dynamic_ref=False, allow_ref_handles=False, allow_address=False):
    """Reject boundary values until target-owned handles exist."""
    if not allow_address:
        pending=[instructions]
        while pending:
            node=pending.pop()
            if isinstance(node,Type):
                if node.kind=='address': fail('UNSUPPORTED_FEATURE','native address lowering unavailable')
                if node.element is not None: pending.append(node.element)
            if isinstance(node,dict):
                if str(node.get('op','')).startswith('address'): fail('UNSUPPORTED_FEATURE','native address lowering unavailable')
                pending.extend(node.values())
            elif isinstance(node,list): pending.extend(node)
    if not allow_dynamic_ref:
        pending=[instructions]
        while pending:
            node=pending.pop()
            if isinstance(node,dict):
                if node.get('op') in ('dynamicRefIs','dynamicRefUnbox'): fail('UNSUPPORTED_FEATURE','dynamic reference lowering unavailable')
                pending.extend(node.values())
            elif isinstance(node,list): pending.extend(node)
    if not allow_object_handles and any(op['op']=='input' and op['type'].kind in ('ref','array') for op in instructions): fail('UNSUPPORTED_FEATURE','object and array inputs require target-owned handles')
    types=[op['type'] for op in instructions if op['op']=='input' and op['type'].kind=='dict']+[op['returns'] for op in instructions if op['op']=='function' and op['returns'].kind=='dict']
    if types and (not allow_scalar_handles or any(not allow_nested_handles and not (allow_ref_handles and t.element.kind=='ref' and not t.element.nullable) and (t.element.kind not in (('bool','i32','i64','bigint','f64','unicode','dynamic') if allow_dynamic_handles else ('bool','i32','i64','bigint','f64','unicode')) or t.element.nullable) for t in types)):
        fail('UNSUPPORTED_FEATURE','dictionary public ABI requires target-owned scalar handles')
    outputs={op['id'] for op in instructions if op.get('op')=='dictNew'}
    if not allow_scalar_handles and any(op.get('op')=='return' and op.get('value') in outputs for op in instructions):
        fail('UNSUPPORTED_FEATURE','dictionary public ABI requires target-owned handles')


def reject_exception_objects(instructions):
    """Targets must opt in before emitting payload-bearing exceptions."""
    pending=[instructions]
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if node.get('op') in ('exceptionNew','exceptionMessage','exceptionIs','throwValue') or 'bind' in node and 'body' in node and 'type' in node:
                fail('UNSUPPORTED_FEATURE','exception object lowering unavailable')
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)


def reject_virtual_calls(instructions):
    pending=[instructions]
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if node.get('op')=='virtualCall': fail('UNSUPPORTED_FEATURE','virtual dispatch lowering unavailable')
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
