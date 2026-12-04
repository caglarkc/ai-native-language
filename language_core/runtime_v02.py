"""Experimental typed 0.2 value/effect regions, not the 0.1 P wire schema.

The caller supplies Type descriptors and closed instruction dictionaries.
Graph-level serialization, migration, effect proofs and target lowering remain
separate work. External callbacks require an explicitly validated adapter binding.
"""
import re
from .javascript_intrinsics_v02 import JS_WELL_KNOWN_SYMBOL_NAMES
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .values_v02 import Completion, Heap, Ref, Text, UnicodeText, ByteString, Float64, DynamicValue, ExceptionValue, Type, VMThrow, JSReceiverCallableAccessor, bounded_bigint, exception_matches, f64_ieee_div, f64_ieee_rem, f64_round_f32, js_to_int32

ID=re.compile(r'(?!0{32}$)[0-9a-f]{32}\Z')

def evaluate(classes, instructions, *, max_steps=100000, max_objects=10000, validate_only=False, return_heap=False, arguments=None, effect_handlers=None, _shared_state=None, max_bigint_digits=4096):
    if type(max_bigint_digits) is not int or not 1<=max_bigint_digits<=4096: fail('RESOURCE_LIMIT','bigint digit policy')
    if not isinstance(classes,dict) or not isinstance(instructions,list): fail('INVALID_PROGRAM','region input')
    if type(max_steps) is not int or not 0<=max_steps<=1000000: fail('RESOURCE_LIMIT','step limit')
    for name,fields in classes.items():
        if not isinstance(name,str) or not name or not isinstance(fields,dict) or any(not isinstance(k,str) or not isinstance(t,Type) or t.kind=='unit' for k,t in fields.items()): fail('INVALID_PROGRAM','class schema')
    def check_nominal(t):
        if t.kind=='ref' and t.nominal not in classes: fail('UNRESOLVED_BINDING','nominal class')
        if t.kind in ('array','dict','address'): check_nominal(t.element)
    for fields in classes.values():
        for t in fields.values(): check_nominal(t)
    issued=set(); value_types={}; functions={}; input_types=[]; count=0
    def record(op,keys):
        if not isinstance(op,dict) or set(op)!=set(keys): fail('INVALID_PROGRAM','operation fields')
    def new_id(value):
        if not isinstance(value,str) or not ID.fullmatch(value) or value in issued: fail('INVALID_PROGRAM','value identity')
        issued.add(value)
    def resolve(scope,key):
        if not isinstance(key,str) or key not in scope: fail('UNRESOLVED_BINDING','region value')
        return scope[key]
    parents=getattr(classes,'parents',{})
    def is_subclass(child,parent):
        seen=set();pending=[child]
        while pending:
            child=pending.pop()
            if child==parent: return True
            if child in seen: continue
            seen.add(child);pending.extend(parents.get(child,()))
        return False
    def compatible(actual,expected):
        if actual==expected: return True
        if actual.kind=='ref' and expected.kind=='ref': return (not actual.nullable or expected.nullable) and is_subclass(actual.nominal,expected.nominal)
        return actual.kind in ('text','unicode','array','dict','address') and actual.kind==expected.kind and actual.element==expected.element and not actual.nullable and expected.nullable
    def handler_items(handlers):
        if isinstance(handlers,dict):
            if any(not isinstance(k,str) or not k for k in handlers): fail('INVALID_PROGRAM','handlers')
            return [(name,body,False,None) for name,body in handlers.items()]
        if not isinstance(handlers,list): fail('INVALID_PROGRAM','handlers')
        result=[];seen=set()
        for entry in handlers:
            record(entry,('type','body','bind') if 'bind' in entry else ('type','body'));name=entry['type']
            if not isinstance(name,str) or not name or name in seen: fail('INVALID_PROGRAM','handler type')
            seen.add(name);result.append((name,entry['body'],True,entry.get('bind')))
        return result
    cfg_stack=[];state_stack=[];await_region_depth=[0];yield_region_depth=[0];async_generator_region_depth=[0]
    def check(region,scope,depth=0,expected_return=None):
        nonlocal count
        if not isinstance(region,list) or depth>128: fail('RESOURCE_LIMIT','region depth')
        for op in region:
            count+=1
            if count>1000000: fail('RESOURCE_LIMIT','region nodes')
            if not isinstance(op,dict) or not isinstance(op.get('op'),str): fail('INVALID_PROGRAM','operation')
            kind=op['op']
            if kind=='input':
                if depth!=0: fail('INVALID_PROGRAM','nested input')
                record(op,('op','id','type'));t=op['type']
                if not isinstance(t,Type) or t.kind not in ('bool','i32','i64','text','unicode','bytes','bigint','f64','dict','ref','array','address','dynamic'): fail('UNSUPPORTED_FEATURE','input type')
                new_id(op['id']);scope[op['id']]=t;input_types.append(t)
            elif kind=='function':
                if depth!=0 or op['id'] not in functions: fail('INVALID_PROGRAM','nested function')
                continue
            elif kind=='const':
                record(op,('op','id','type','value')); t=op['type'];v=op['value']
                if not isinstance(t,Type): fail('INVALID_PROGRAM','constant type')
                check_nominal(t)
                if t.kind=='bool': valid=type(v) is bool
                elif t.kind=='bigint':
                    valid=type(v) is int
                    if valid: bounded_bigint(v)
                elif t.kind in ('i32','i64'): valid=type(v) is int and -(1<<(int(t.kind[1:])-1))<=v<(1<<(int(t.kind[1:])-1))
                elif t.kind in ('ref','text','unicode','array','address'): valid=t.nullable and v is None
                else: valid=False
                if not valid: fail('INVALID_PROGRAM','constant value')
                new_id(op['id']);scope[op['id']]=t
            elif kind=='text':
                record(op,('op','id','units'))
                if not isinstance(op['units'],list): fail('INVALID_PROGRAM','text units')
                if len(op['units'])>1000000: fail('RESOURCE_LIMIT','text limit')
                Text(tuple(op['units']));new_id(op['id']);scope[op['id']]=Type('text')
            elif kind=='virtualCall':
                record(op,('op','id','receiver','candidates','args'));receiver=resolve(scope,op['receiver']);candidates=op['candidates']
                if receiver.kind!='ref' or not isinstance(candidates,dict) or not isinstance(op['args'],list): fail('INVALID_PROGRAM','virtual call receiver')
                required={name for name in classes if is_subclass(name,receiver.nominal)}
                if set(candidates)!=required: fail('UNRESOLVED_BINDING','virtual call candidates')
                returns=None
                for nominal,callee in candidates.items():
                    if callee not in functions: fail('UNRESOLVED_BINDING','virtual call function')
                    fn=functions[callee];params=fn['params']
                    if not params or params[0]['type']!=Type('ref',nominal) or len(op['args'])!=len(params)-1 or any(not compatible(resolve(scope,arg),param['type']) for arg,param in zip(op['args'],params[1:])): fail('INVALID_PROGRAM','virtual call signature')
                    if fn['returns'].kind=='unit' or returns is not None and returns!=fn['returns']: fail('INVALID_PROGRAM','virtual call return')
                    returns=fn['returns']
                if returns is None: fail('INVALID_PROGRAM','empty virtual call')
                new_id(op['id']);scope[op['id']]=returns
            elif kind in ('call','callUnit'):
                record(op,('op','id','callee','args') if kind=='call' else ('op','callee','args'))
                if not isinstance(op['callee'],str) or op['callee'] not in functions or not isinstance(op['args'],list): fail('UNRESOLVED_BINDING','function call')
                fn=functions[op['callee']]
                if len(op['args'])!=len(fn['params']) or any(not compatible(resolve(scope,arg),param['type']) for arg,param in zip(op['args'],fn['params'])): fail('INVALID_PROGRAM','call signature')
                if kind=='callUnit':
                    if fn['returns']!=Type('unit'): fail('INVALID_PROGRAM','unit call return')
                else:
                    if fn['returns']==Type('unit'): fail('INVALID_PROGRAM','unit value')
                    new_id(op['id']);scope[op['id']]=fn['returns']
            elif kind in ('globalLoad','globalStore'):
                record(op,('op','id','name','type') if kind=='globalLoad' else ('op','name','type','value'))
                if not isinstance(op['name'],str) or not op['name'] or len(op['name'].encode('utf-8'))>4096 or not isinstance(op['type'],Type) or op['type'].kind=='unit': fail('INVALID_PROGRAM','global operation')
                check_nominal(op['type'])
                if kind=='globalLoad': new_id(op['id']);scope[op['id']]=op['type']
                elif not compatible(resolve(scope,op['value']),op['type']): fail('INVALID_PROGRAM','global store type')
            elif kind=='effectCall':
                record(op,('op','id','symbol','args','params','type'))
                if not isinstance(op['symbol'],str) or not op['symbol'] or len(op['symbol'].encode('utf-8'))>4096 or not isinstance(op['args'],list) or len(op['args'])>64: fail('INVALID_PROGRAM','effect call')
                if not isinstance(op['type'],Type) or op['type'].kind not in ('bool','i32','i64','bytes'): fail('UNSUPPORTED_FEATURE','effect return type')
                if not isinstance(op['params'],list) or len(op['params'])!=len(op['args']) or any(not isinstance(t,Type) or t.kind not in ('bool','i32','i64','bytes') for t in op['params']): fail('UNSUPPORTED_FEATURE','effect parameter types')
                if any(resolve(scope,arg)!=t for arg,t in zip(op['args'],op['params'])): fail('INVALID_PROGRAM','effect argument type')
                new_id(op['id']);scope[op['id']]=op['type']
            elif kind=='not':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('bool'): fail('INVALID_PROGRAM','boolean operand')
                new_id(op['id']);scope[op['id']]=Type('bool')
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                record(op,('op','id','left','right')); left=resolve(scope,op['left']);right=resolve(scope,op['right'])
                if left!=right: fail('INVALID_PROGRAM','binary operand types')
                if kind in ('add','sub','mul','lt') and left.kind not in ('i32','i64','bigint'): fail('INVALID_PROGRAM','integer operands')
                if kind=='div' and left.kind not in ('i32','i64'): fail('INVALID_PROGRAM','integer division operands')
                if kind in ('floorDiv','mod') and left.kind!='bigint': fail('INVALID_PROGRAM','bigint division operands')
                if kind=='eq' and left.kind not in ('bool','i32','i64','text','unicode','bytes','bigint','ref','array','dict'): fail('INVALID_PROGRAM','equality operands')
                new_id(op['id']);scope[op['id']]=Type('bool') if kind in ('eq','lt') else left
            elif kind=='f64':
                record(op,('op','id','bits'))
                if not isinstance(op['bits'],str) or not re.fullmatch(r'[0-9a-f]{16}',op['bits']): fail('INVALID_PROGRAM','binary64 bits')
                new_id(op['id']);scope[op['id']]=Type('f64')
            elif kind=='i32ToF64':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('i32'): fail('INVALID_PROGRAM','binary64 conversion operand')
                new_id(op['id']);scope[op['id']]=Type('f64')
            elif kind=='f64RoundF32':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('f64'): fail('INVALID_PROGRAM','binary32 rounding operand')
                new_id(op['id']);scope[op['id']]=Type('f64')
            elif kind=='jsToInt32':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('f64'): fail('INVALID_PROGRAM','JavaScript ToInt32 operand')
                new_id(op['id']);scope[op['id']]=Type('i32')
            elif kind=='f64Neg':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('f64'): fail('INVALID_PROGRAM','binary64 operand')
                new_id(op['id']);scope[op['id']]=Type('f64')
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64DivIEEE','f64RemIEEE','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                record(op,('op','id','left','right'))
                if resolve(scope,op['left'])!=Type('f64') or resolve(scope,op['right'])!=Type('f64'): fail('INVALID_PROGRAM','binary64 operands')
                new_id(op['id']);scope[op['id']]=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64')
            elif kind=='i64ToI32':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('i64'): fail('INVALID_PROGRAM','integer narrowing input')
                new_id(op['id']);scope[op['id']]=Type('i32')
            elif kind=='i32ToI64':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('i32'): fail('INVALID_PROGRAM','integer widening input')
                new_id(op['id']);scope[op['id']]=Type('i64')
            elif kind=='i32ToBigint':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('i32'): fail('INVALID_PROGRAM','bigint conversion')
                new_id(op['id']);scope[op['id']]=Type('bigint')
            elif kind=='bigintToIndex':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('bigint'): fail('INVALID_PROGRAM','bigint index conversion')
                new_id(op['id']);scope[op['id']]=Type('i32')
            elif kind=='unicodeAtBig':
                record(op,('op','id','text','index'))
                if resolve(scope,op['text'])!=Type('unicode') or resolve(scope,op['index'])!=Type('bigint'): fail('INVALID_PROGRAM','Unicode bigint index')
                new_id(op['id']);scope[op['id']]=Type('unicode')
            elif kind=='bytes':
                record(op,('op','id','units'))
                if not isinstance(op['units'],list): fail('INVALID_PROGRAM','byte string units')
                if len(op['units'])>1000000: fail('RESOURCE_LIMIT','byte string limit')
                ByteString(tuple(op['units']));new_id(op['id']);scope[op['id']]=Type('bytes')
            elif kind in ('bytesConcat','bytesLength'):
                record(op,('op','id','left','right') if kind=='bytesConcat' else ('op','id','text'))
                values=[op['left'],op['right']] if kind=='bytesConcat' else [op['text']]
                if any(resolve(scope,x)!=Type('bytes') for x in values): fail('INVALID_PROGRAM','byte string input')
                new_id(op['id']);scope[op['id']]=Type('bytes' if kind=='bytesConcat' else 'i32')
            elif kind=='bytesToUnicode':
                record(op,('op','id','text'))
                if resolve(scope,op['text'])!=Type('bytes'): fail('INVALID_PROGRAM','byte conversion input')
                new_id(op['id']);scope[op['id']]=Type('unicode')
            elif kind=='unicode':
                record(op,('op','id','points'))
                if not isinstance(op['points'],list): fail('INVALID_PROGRAM','Unicode points')
                if len(op['points'])>1000000: fail('RESOURCE_LIMIT','Unicode limit')
                UnicodeText(tuple(op['points']));new_id(op['id']);scope[op['id']]=Type('unicode')
            elif kind in ('unicodeConcat','unicodeLength','unicodeAt','unicodeEquals'):
                fields=('op','id','left','right') if kind in ('unicodeConcat','unicodeEquals') else ('op','id','text','index') if kind=='unicodeAt' else ('op','id','text')
                record(op,fields);values=[op['left'],op['right']] if kind in ('unicodeConcat','unicodeEquals') else [op['text']]
                if any(resolve(scope,x).kind!='unicode' or resolve(scope,x).nullable for x in values): fail('INVALID_PROGRAM','Unicode input')
                if kind=='unicodeAt' and resolve(scope,op['index'])!=Type('i32'): fail('INVALID_PROGRAM','Unicode index')
                new_id(op['id']);scope[op['id']]=Type('bool' if kind=='unicodeEquals' else 'i32' if kind=='unicodeLength' else 'unicode')
            elif kind=='textOrElse':
                record(op,('op','id','text','fallback'))
                if resolve(scope,op['text']).kind!='text' or resolve(scope,op['fallback'])!=Type('text'): fail('INVALID_PROGRAM','text fallback input')
                new_id(op['id']);scope[op['id']]=Type('text')
            elif kind=='textEquals':
                record(op,('op','id','left','right'))
                if resolve(scope,op['left']).kind!='text' or resolve(scope,op['right']).kind!='text': fail('INVALID_PROGRAM','text equality input')
                new_id(op['id']);scope[op['id']]=Type('bool')
            elif kind in ('concat','length','charAt','textUnitAt','codePointLength','codePointAt'):
                fields=('op','id','left','right') if kind=='concat' else ('op','id','text','index') if kind in ('charAt','textUnitAt','codePointAt') else ('op','id','text')
                record(op,fields); textids=[op['left'],op['right']] if kind=='concat' else [op['text']]
                if any(resolve(scope,i).kind!='text' or kind=='concat' and resolve(scope,i).nullable for i in textids): fail('INVALID_PROGRAM','text input')
                if kind in ('charAt','textUnitAt','codePointAt') and resolve(scope,op['index']).kind!='i32': fail('INVALID_PROGRAM','index type')
                new_id(op['id']);scope[op['id']]=Type('text' if kind in ('concat','textUnitAt','codePointAt') else 'i32')
            elif kind in ('addressFromArray','addressFromField'):
                record(op,('op','id','array','index') if kind=='addressFromArray' else ('op','id','object','field'))
                if kind=='addressFromArray':
                    base=resolve(scope,op['array'])
                    if base.kind!='array' or resolve(scope,op['index'])!=Type('i64'): fail('INVALID_PROGRAM','address array operand')
                    element=base.element
                else:
                    base=resolve(scope,op['object']);field=op['field']
                    if base.kind!='ref' or base.nominal not in classes or not isinstance(field,str) or field not in classes[base.nominal]: fail('UNRESOLVED_BINDING','address field')
                    element=classes[base.nominal][field]
                if element.kind not in ('bool','i32','i64','f64'): fail('UNSUPPORTED_FEATURE','address element type')
                new_id(op['id']);scope[op['id']]=Type('address',element=element)
            elif kind=='addressAdd':
                record(op,('op','id','address','delta'));pointer=resolve(scope,op['address'])
                if pointer.kind!='address' or resolve(scope,op['delta'])!=Type('i64'): fail('INVALID_PROGRAM','address arithmetic')
                new_id(op['id']);scope[op['id']]=Type('address',element=pointer.element)
            elif kind in ('addressLoad','addressStore'):
                record(op,('op','id','address') if kind=='addressLoad' else ('op','address','value'));pointer=resolve(scope,op['address'])
                if pointer.kind!='address': fail('INVALID_PROGRAM','address operand')
                if kind=='addressLoad': new_id(op['id']);scope[op['id']]=pointer.element
                elif not compatible(resolve(scope,op['value']),pointer.element): fail('INVALID_PROGRAM','address store type')
            elif kind in ('addressEq','addressLt','addressDiff'):
                record(op,('op','id','left','right'));left=resolve(scope,op['left']);right=resolve(scope,op['right'])
                if left.kind!='address' or right.kind!='address' or left.element!=right.element: fail('INVALID_PROGRAM','address comparison')
                new_id(op['id']);scope[op['id']]=Type('i64' if kind=='addressDiff' else 'bool')
            elif kind=='addressInvalidate':
                record(op,('op','base'));base=resolve(scope,op['base'])
                if base.kind not in ('array','ref'): fail('INVALID_PROGRAM','address lifetime base')
            elif kind=='arrayNew':
                record(op,('op','id','element','length'));element=op['element']
                if not isinstance(element,Type) or resolve(scope,op['length'])!=Type('i32'): fail('INVALID_PROGRAM','array allocation type')
                check_nominal(element)
                if element.kind in ('ref','text','unicode','array','address') and not element.nullable: fail('UNSUPPORTED_FEATURE','array reference element nullability')
                new_id(op['id']);scope[op['id']]=Type('array',element=element)
            elif kind in ('arrayLength','arrayLoad','arrayStore'):
                record(op,('op','id','array') if kind=='arrayLength' else ('op','id','array','index') if kind=='arrayLoad' else ('op','array','index','value'))
                array=resolve(scope,op['array'])
                if array.kind!='array': fail('INVALID_PROGRAM','array operand')
                if kind!='arrayLength' and resolve(scope,op['index'])!=Type('i32'): fail('INVALID_PROGRAM','array index type')
                if kind=='arrayStore':
                    if not compatible(resolve(scope,op['value']),array.element): fail('INVALID_PROGRAM','array element type')
                else: new_id(op['id']);scope[op['id']]=Type('i32') if kind=='arrayLength' else array.element
            elif kind=='exceptionNew':
                record(op,('op','id','name','ancestors','message'));names=[op['name']]+op['ancestors'] if isinstance(op['ancestors'],list) else []
                if not names or len(names)>64 or any(not isinstance(x,str) or not x or len(x)>4096 for x in names) or len(set(names))!=len(names) or resolve(scope,op['message'])!=Type('unicode'): fail('INVALID_PROGRAM','exception construction')
                new_id(op['id']);scope[op['id']]=Type('exception')
            elif kind in ('exceptionMessage','exceptionIs'):
                record(op,('op','id','value','name') if kind=='exceptionIs' else ('op','id','value'))
                if resolve(scope,op['value'])!=Type('exception') or kind=='exceptionIs' and (not isinstance(op['name'],str) or not op['name']): fail('INVALID_PROGRAM','exception operand')
                new_id(op['id']);scope[op['id']]=Type('bool') if kind=='exceptionIs' else Type('unicode')
            elif kind=='throwValue':
                record(op,('op','value'))
                if resolve(scope,op['value'])!=Type('exception'): fail('INVALID_PROGRAM','exception throw')
            elif kind=='jsThrow':
                record(op,('op','value'))
                if resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript throw value')
            elif kind=='dynamicBox':
                record(op,('op','id','value'));t=resolve(scope,op['value'])
                if t.kind in ('dynamic','unit','jsprivate'): fail('INVALID_PROGRAM','dynamic box type')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsDateConstructor':
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsTemplateObject':
                record(op,('op','id','site','raw','cooked'))
                if not isinstance(op['site'],str) or not ID.fullmatch(op['site']) or not isinstance(op['raw'],list) or not isinstance(op['cooked'],list) or not op['raw'] or len(op['raw'])!=len(op['cooked']): fail('INVALID_PROGRAM','JavaScript template schema')
                def template_part(value): return isinstance(value,list) and all(type(unit) is int and 0<=unit<=65535 for unit in value)
                if any(not template_part(part) for part in op['raw']) or any(part is not None and not template_part(part) for part in op['cooked']): fail('INVALID_PROGRAM','JavaScript template text')
                if len(op['raw'])>1000000 or sum(len(part) for part in op['raw'])+sum(len(part) for part in op['cooked'] if part is not None)>1000000: fail('RESOURCE_LIMIT','JavaScript template limit')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsSetFunctionName':
                record(op,('op','function','key','prefix'))
                if resolve(scope,op['function'])!=Type('dynamic') or resolve(scope,op['key'])!=Type('dynamic') or op['prefix'] not in ('','get','set'): fail('INVALID_PROGRAM','JavaScript function name operands')
            elif kind in ('jsGeneratorContinue','jsAsyncGeneratorContinue'):
                record(op,('op','callee','args'))
                if depth!=1+(async_generator_region_depth[0] if kind=='jsAsyncGeneratorContinue' else yield_region_depth[0]) or expected_return!=Type('dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript generator continuation control context')
                if not isinstance(op['callee'],str) or op['callee'] not in functions or not isinstance(op['args'],list) or len(op['args'])>64: fail('INVALID_PROGRAM','JavaScript generator continuation operands')
                fn=functions[op['callee']];expected=[resolve(scope,x) for x in op['args']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript generator continuation signature')

            elif kind in ('jsGeneratorYield','jsGeneratorYieldStar','jsAsyncGeneratorYield','jsAsyncGeneratorYieldStar'):
                record(op,('op','value','callee','captures'))
                if depth!=1+(async_generator_region_depth[0] if kind in ('jsAsyncGeneratorYield','jsAsyncGeneratorYieldStar') else yield_region_depth[0]) or expected_return!=Type('dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript yield control context')
                if resolve(scope,op['value'])!=Type('dynamic') or not isinstance(op['callee'],str) or op['callee'] not in functions or not isinstance(op['captures'],list) or len(op['captures'])>64: fail('INVALID_PROGRAM','JavaScript yield operands')
                fn=functions[op['callee']];expected=[Type('dynamic'),Type('i32')]+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript yield continuation signature')
            elif kind=='jsAsyncContinue':
                record(op,('op','callee','args'))
                if depth!=1+await_region_depth[0] or expected_return!=Type('dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript async continuation control context')
                if not isinstance(op['callee'],str) or op['callee'] not in functions or not isinstance(op['args'],list) or len(op['args'])>64: fail('INVALID_PROGRAM','JavaScript async continuation operands')
                fn=functions[op['callee']];expected=[resolve(scope,x) for x in op['args']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript async continuation signature')
            elif kind=='jsAsyncGeneratorAwait':
                record(op,('op','value','callee','captures'))
                if depth!=1+async_generator_region_depth[0] or expected_return!=Type('dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript async generator await control context')
                if resolve(scope,op['value'])!=Type('dynamic') or not isinstance(op['callee'],str) or op['callee'] not in functions or not isinstance(op['captures'],list) or len(op['captures'])>64: fail('INVALID_PROGRAM','JavaScript async generator await operands')
                fn=functions[op['callee']];expected=[Type('dynamic'),Type('bool')]+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript async generator await signature')
            elif kind=='jsAsyncAwait':
                record(op,('op','value','callee','captures'))
                if depth!=1+await_region_depth[0] or expected_return!=Type('dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript await control context')
                if resolve(scope,op['value'])!=Type('dynamic') or not isinstance(op['callee'],str) or op['callee'] not in functions or not isinstance(op['captures'],list) or len(op['captures'])>64: fail('INVALID_PROGRAM','JavaScript await operands')
                fn=functions[op['callee']];expected=[Type('dynamic'),Type('bool')]+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript await continuation signature')
            elif kind=='jsPromiseDrain':
                record(op,('op','id','limit'))
                if type(op['limit']) is not int or not 0<=op['limit']<=1000000: fail('INVALID_PROGRAM','JavaScript Promise drain limit')
                new_id(op['id']);scope[op['id']]=Type('i32')
            elif kind=='jsMathObject':
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsRegExpNew':
                record(op,('op','id','pattern','flags'))
                if not isinstance(op['pattern'],list) or any(type(unit) is not int or not 0<=unit<=65535 for unit in op['pattern']) or not isinstance(op['flags'],str): fail('INVALID_PROGRAM','JavaScript RegExp literal')
                if len(op['pattern'])>1000000 or len(op['flags'])>1000000: fail('RESOURCE_LIMIT','JavaScript RegExp literal size')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsPrivateName':
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('jsprivate')
            elif kind=='jsPrivateAccessorDefine':
                record(op,('op','object','name','getter','setter'))
                if resolve(scope,op['object'])!=Type('dynamic') or resolve(scope,op['name'])!=Type('jsprivate') or any(resolve(scope,op[key])!=Type('dynamic') for key in ('getter','setter')): fail('INVALID_PROGRAM','JavaScript private accessor operands')
            elif kind in ('jsPrivateDefine','jsPrivateGet','jsPrivateSet','jsPrivateHas'):
                keys=('op','object','name','value','kind') if kind=='jsPrivateDefine' else ('op','object','name','value') if kind=='jsPrivateSet' else ('op','id','object','name')
                record(op,keys)
                if resolve(scope,op['object'])!=Type('dynamic') or resolve(scope,op['name'])!=Type('jsprivate') or kind in ('jsPrivateDefine','jsPrivateSet') and resolve(scope,op['value'])!=Type('dynamic') or kind=='jsPrivateDefine' and op['kind'] not in ('field','method'): fail('INVALID_PROGRAM','JavaScript private operands')
                if kind in ('jsPrivateGet','jsPrivateHas'): new_id(op['id']);scope[op['id']]=Type('dynamic' if kind=='jsPrivateGet' else 'bool')
            elif kind=='jsClassNew':
                record(op,('op','id','constructor','base'))
                if resolve(scope,op['constructor'])!=Type('dynamic') or resolve(scope,op['base'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript class operands')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsClassThis':
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsSuperForward':
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsSuperPrepare':
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsSuperConstructSpread':
                record(op,('op','id','constructor','args'))
                if resolve(scope,op['constructor'])!=Type('dynamic') or resolve(scope,op['args'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript spread super arguments')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind in ('jsSuperGet','jsSuperSet'):
                record(op,('op','id','home','receiver','key','value') if kind=='jsSuperSet' else ('op','id','home','receiver','key'))
                if resolve(scope,op['home'])!=Type('jsobject') or resolve(scope,op['receiver'])!=Type('dynamic') or resolve(scope,op['key'])!=Type('dynamic') or kind=='jsSuperSet' and resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript super property operands')
                new_id(op['id']);scope[op['id']]=Type('bool' if kind=='jsSuperSet' else 'dynamic')
            elif kind=='jsSuperConstruct':
                record(op,('op','id','args'))
                if not isinstance(op['args'],list) or len(op['args'])>64 or any(resolve(scope,arg)!=Type('dynamic') for arg in op['args']): fail('INVALID_PROGRAM','JavaScript super arguments')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsConstruct':
                record(op,('op','id','function','args'))
                if resolve(scope,op['function'])!=Type('dynamic') or not isinstance(op['args'],list) or len(op['args'])>64 or any(resolve(scope,arg)!=Type('dynamic') for arg in op['args']): fail('INVALID_PROGRAM','JavaScript constructor')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsDateEnableSetters':
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('jsobject')
            elif kind in ('jsDateParseIso','jsDateParseExtended'):
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('text'): fail('INVALID_PROGRAM','JavaScript Date ISO text')
                new_id(op['id']);scope[op['id']]=Type('f64')
            elif kind=='jsDateSetUTC':
                from .javascript_date_v02 import UTC_SETTERS
                record(op,('op','id','object','method','args'))
                method=op['method'];args=op['args']
                if not isinstance(method,str) or method not in UTC_SETTERS or not isinstance(args,list) or len(args)>UTC_SETTERS[method] or resolve(scope,op['object'])!=Type('jsobject') or any(resolve(scope,arg)!=Type('f64') for arg in args): fail('INVALID_PROGRAM','JavaScript Date UTC setter')
                new_id(op['id']);scope[op['id']]=Type('f64')
            elif kind=='jsDateNew':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('f64'): fail('INVALID_PROGRAM','JavaScript Date timestamp')
                new_id(op['id']);scope[op['id']]=Type('jsobject')
            elif kind in ('jsUndefined','jsNull','jsObjectNew','jsObjectDefaultPrototype','jsArrayNew'):
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('jsobject' if kind in ('jsObjectNew','jsObjectDefaultPrototype','jsArrayNew') else 'dynamic')
            elif kind in ('jsArgumentsIterator','jsArgumentsThrower'):
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsArgumentsMark':
                record(op,('op','object'))
                if resolve(scope,op['object'])!=Type('jsobject'): fail('INVALID_PROGRAM','JavaScript arguments object')
            elif kind=='jsArgumentsMap':
                record(op,('op','object','key','cell'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('text') or resolve(scope,op['cell'])!=Type('array',element=Type('dynamic')): fail('INVALID_PROGRAM','JavaScript arguments mapping')
            elif kind=='jsOrdinaryToPrimitive':
                record(op,('op','id','value','hint'))
                if op['hint'] not in ('number','string') or resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','ordinary JavaScript primitive hint')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsToPrimitiveHint':
                record(op,('op','id','value','hint'))
                if op['hint'] not in ('default','number','string') or resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript primitive hint')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsNumberToF64':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript Number operand')
                new_id(op['id']);scope[op['id']]=Type('f64')
            elif kind=='jsExponentiate':
                record(op,('op','id','left','right'))
                if resolve(scope,op['left'])!=Type('dynamic') or resolve(scope,op['right'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript exponent operands')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind in ('jsToNumber','jsToNumeric','jsToPrimitive','jsPrimitiveToString'):
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript numeric coercion operand')
                new_id(op['id']);scope[op['id']]=Type('f64' if kind=='jsToNumber' else 'text' if kind=='jsPrimitiveToString' else 'dynamic')
            elif kind=='jsRelational':
                record(op,('op','id','left','right','operator'))
                if op['operator'] not in ('<','<=','>','>=') or resolve(scope,op['left'])!=Type('dynamic') or resolve(scope,op['right'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript relational operands')
                new_id(op['id']);scope[op['id']]=Type('bool')
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsAbstractEqual','jsInstanceOf','jsToPropertyKey'):
                record(op,('op','id','left','right') if kind in ('jsStrictEqual','jsAbstractEqual','jsInstanceOf') else ('op','id','value'))
                if kind in ('jsStrictEqual','jsAbstractEqual','jsInstanceOf'):
                    if resolve(scope,op['left'])!=Type('dynamic') or resolve(scope,op['right'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript equality operands')
                elif resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript value operand')
                new_id(op['id']);scope[op['id']]=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool')
            elif kind in ('jsFunctionNew','jsFunctionNewReceiver','jsFunctionNewObject','jsFunctionNewVariadic','jsAsyncFunctionNew','jsAsyncFunctionNewVariadic','jsGeneratorFunctionNew','jsGeneratorFunctionNewVariadic','jsGeneratorFunctionNewPrepared','jsAsyncGeneratorFunctionNew','jsAsyncGeneratorFunctionNewPrepared'):
                record(op,('op','id','callee','arity','captures','thisMode','name') if kind in ('jsAsyncFunctionNew','jsAsyncFunctionNewVariadic','jsGeneratorFunctionNew','jsGeneratorFunctionNewVariadic','jsGeneratorFunctionNewPrepared','jsAsyncGeneratorFunctionNew','jsAsyncGeneratorFunctionNewPrepared') else ('op','id','callee','arity','captures','thisMode','name','constructible') if kind in ('jsFunctionNewObject','jsFunctionNewVariadic') else ('op','id','callee','arity','captures','thisMode') if kind=='jsFunctionNewReceiver' else ('op','id','callee','arity','captures'))
                if kind!='jsFunctionNew' and op['thisMode'] not in ('strict','sloppy'): fail('INVALID_PROGRAM','JavaScript function this mode')
                if kind in ('jsAsyncFunctionNew','jsAsyncFunctionNewVariadic','jsGeneratorFunctionNew','jsGeneratorFunctionNewVariadic','jsGeneratorFunctionNewPrepared','jsAsyncGeneratorFunctionNew','jsAsyncGeneratorFunctionNewPrepared') and (not isinstance(op['name'],str) or len(op['name'])>4096): fail('INVALID_PROGRAM','JavaScript async function metadata')
                if kind in ('jsFunctionNewObject','jsFunctionNewVariadic') and (not isinstance(op['name'],str) or len(op['name'])>4096 or type(op['constructible']) is not bool): fail('INVALID_PROGRAM','JavaScript function object metadata')
                if not isinstance(op['callee'],str) or op['callee'] not in functions or type(op['arity']) is not int or not 0<=op['arity']<=64 or not isinstance(op['captures'],list) or len(op['captures'])>64: fail('INVALID_PROGRAM','JavaScript function descriptor')
                fn=functions[op['callee']];expected=[Type('dynamic' if kind!='jsFunctionNew' else 'jsobject')]+([Type('array',element=Type('dynamic'))] if kind in ('jsFunctionNewVariadic','jsAsyncFunctionNewVariadic','jsGeneratorFunctionNewVariadic','jsGeneratorFunctionNewPrepared','jsAsyncGeneratorFunctionNewPrepared') else [Type('dynamic')]*op['arity'])+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript function signature')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsGeneratorBodyNew':
                record(op,('op','id','callee','captures'))
                if not isinstance(op['callee'],str) or op['callee'] not in functions or not isinstance(op['captures'],list) or len(op['captures'])>64: fail('INVALID_PROGRAM','JavaScript generator body descriptor')
                fn=functions[op['callee']];expected=[Type('dynamic')]+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript generator body signature')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind in ('jsFunctionOwnGet','jsFunctionOwnHas','jsFunctionOwnDelete','jsFunctionOwnSet','jsFunctionOwnDefineData'):
                fields=('op','function','key','value','writable','enumerable','configurable') if kind=='jsFunctionOwnDefineData' else ('op','id','function','key','value') if kind=='jsFunctionOwnSet' else ('op','id','function','key')
                record(op,fields)
                if resolve(scope,op['function'])!=Type('dynamic') or resolve(scope,op['key'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript function property')
                if kind in ('jsFunctionOwnSet','jsFunctionOwnDefineData') and resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript function property value')
                if kind=='jsFunctionOwnDefineData' and any(type(op[x]) is not bool for x in ('writable','enumerable','configurable')): fail('INVALID_PROGRAM','JavaScript function property descriptor')
                if kind!='jsFunctionOwnDefineData': new_id(op['id']);scope[op['id']]=Type('dynamic' if kind=='jsFunctionOwnGet' else 'bool')
            elif kind=='jsFunctionOwnUpdateAccessor':
                record(op,('op','function','key','getter','setter','enumerable','configurable'))
                if resolve(scope,op['function'])!=Type('dynamic') or resolve(scope,op['key'])!=Type('dynamic') or any(op[x] is not None and type(op[x]) is not bool for x in ('enumerable','configurable')): fail('INVALID_PROGRAM','JavaScript function accessor descriptor')
                if op['getter'] is None and op['setter'] is None: fail('INVALID_PROGRAM','empty function accessor descriptor')
                if any(op[x] is not None and resolve(scope,op[x])!=Type('dynamic') for x in ('getter','setter')): fail('INVALID_PROGRAM','JavaScript function accessor value')
            elif kind=='jsSymbolNew':
                record(op,('op','id','description'))
                if resolve(scope,op['description'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript symbol description')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsStandaloneTimezoneRulesBind':
                record(op,('op','utcToLocal'))
                if not isinstance(op['utcToLocal'],str) or op['utcToLocal'] not in functions: fail('INVALID_PROGRAM','JavaScript timezone function')
                timezone_fn=functions[op['utcToLocal']]
                if len(timezone_fn['params'])!=1 or timezone_fn['params'][0]['type']!=Type('i64') or timezone_fn['returns']!=Type('i64'): fail('INVALID_PROGRAM','JavaScript timezone function signature')

            elif kind=='jsStandaloneTimezoneBind':
                record(op,('op','localToUtc','utcToLocal','offsetMinutes'))
                if type(op['offsetMinutes']) is not int or not -1439<=op['offsetMinutes']<=1439: fail('INVALID_PROGRAM','JavaScript fixed timezone offset')
                for name in ('localToUtc','utcToLocal'):
                    if not isinstance(op[name],str) or op[name] not in functions: fail('INVALID_PROGRAM','JavaScript timezone function')
                    timezone_fn=functions[op[name]]
                    if len(timezone_fn['params'])!=1 or timezone_fn['params'][0]['type']!=Type('i64') or timezone_fn['returns']!=Type('i64'): fail('INVALID_PROGRAM','JavaScript timezone function signature')

            elif kind=='jsStandaloneClockBind':
                record(op,('op','callee'))
                if not isinstance(op['callee'],str) or op['callee'] not in functions: fail('INVALID_PROGRAM','JavaScript clock function')
                clock_fn=functions[op['callee']]
                if clock_fn['params'] or clock_fn['returns']!=Type('i64'): fail('INVALID_PROGRAM','JavaScript clock function signature')
            elif kind in ('jsGlobalObject','jsStandaloneRealm'):
                record(op,('op','id'))
                new_id(op['id']);scope[op['id']]=Type('jsobject')
            elif kind=='jsNewTarget':
                record(op,('op','id'))
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsIntrinsicCallable':
                record(op,('op','id','name'))
                if op['name'] not in ('Promise','Promise.resolve','Promise.reject', 'Math.round','Math.sqrt','Math.pow','Math.fround','Math.hypot', 'Math.abs','Math.floor','Math.ceil','Math.trunc','Math.sign','Math.min','Math.max','Math.imul','Math.clz32', 'Object', 'Symbol', 'Array', 'String', 'Number', 'Boolean', 'BigInt', 'RegExp', 'parseInt', 'parseFloat', 'Map', 'Set', 'JSON.parse', 'JSON.stringify', 'Error', 'TypeError', 'RangeError', 'ReferenceError', 'SyntaxError', 'URIError', 'EvalError', 'AggregateError', 'Reflect.apply', 'Reflect.construct', 'Reflect.defineProperty', 'Reflect.deleteProperty', 'Reflect.get', 'Reflect.getOwnPropertyDescriptor', 'Reflect.getPrototypeOf', 'Reflect.has', 'Reflect.isExtensible', 'Reflect.ownKeys', 'Reflect.preventExtensions', 'Reflect.set', 'Reflect.setPrototypeOf'): fail('UNSUPPORTED_FEATURE','JavaScript intrinsic callable')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsPrimitivePrototype':
                record(op,('op','id','category'))
                if op['category']!='Symbol': fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype category')
                new_id(op['id']);scope[op['id']]=Type('jsobject')
            elif kind=='jsSymbolWellKnown':
                record(op,('op','id','name'))
                if op['name'] not in JS_WELL_KNOWN_SYMBOL_NAMES: fail('INVALID_PROGRAM','JavaScript well-known symbol')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsSymbolIterator':
                record(op,('op','id'));new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsToPropertyKeyValue':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript property key value')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsObjectPropertyIsEnumerable':
                record(op,('op','id','object','key'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript property enumerable check')
                new_id(op['id']);scope[op['id']]=Type('bool')
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                record(op,('op','id','object','key'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript property key value')
                new_id(op['id']);scope[op['id']]=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool')
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                record(op,('op','object','key','value'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript property assignment')
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                record(op,('op','id','object','key'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript symbol property')
                new_id(op['id']);scope[op['id']]=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool')
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                record(op,('op','object','key','value'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript symbol property assignment')
            elif kind in ('jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                record(op,('op','object','key','mode','callee','captures'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or op['mode'] not in ('get','set') or not isinstance(op['captures'],list) or len(op['captures'])>64 or not isinstance(op['callee'],str) or op['callee'] not in functions: fail('INVALID_PROGRAM','JavaScript symbol accessor')
                fn=functions[op['callee']];expected=[Type('jsobject')]+([Type('dynamic')] if op['mode']=='set' else [])+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic' if op['mode']=='get' else 'unit'): fail('INVALID_PROGRAM','JavaScript symbol accessor signature')
            elif kind in ('jsCallBuiltin','jsCall'):
                record(op,('op','id','function','receiver','args'))
                if resolve(scope,op['function'])!=Type('dynamic') or resolve(scope,op['receiver'])!=Type('dynamic') or not isinstance(op['args'],list) or len(op['args'])>64 or any(resolve(scope,arg)!=Type('dynamic') for arg in op['args']): fail('INVALID_PROGRAM','JavaScript builtin call')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsObjectGetPrototype':
                record(op,('op','id','object'))
                if resolve(scope,op['object'])!=Type('jsobject'): fail('INVALID_PROGRAM','JavaScript object prototype')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                record(op,('op','id','object'))
                if resolve(scope,op['object'])!=Type('jsobject'): fail('INVALID_PROGRAM','JavaScript symbol receiver')
                new_id(op['id']);scope[op['id']]=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool')
            elif kind in ('jsObjectSetIteratorSymbol','jsObjectDefineIteratorSymbol'):
                record(op,('op','object','value'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript symbol assignment')
            elif kind=='jsObjectDefineCallableIteratorAccessor':
                record(op,('op','object','mode','callee','captures'))
                if resolve(scope,op['object'])!=Type('jsobject') or op['mode'] not in ('get','set') or not isinstance(op['captures'],list) or len(op['captures'])>64 or not isinstance(op['callee'],str) or op['callee'] not in functions: fail('INVALID_PROGRAM','JavaScript symbol accessor descriptor')
                fn=functions[op['callee']];expected=[Type('jsobject')]+([Type('dynamic')] if op['mode']=='set' else [])+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic' if op['mode']=='get' else 'unit'): fail('INVALID_PROGRAM','JavaScript symbol accessor signature')
            elif kind in ('jsToObject','jsPropertyBase'):
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript ToObject value')
                new_id(op['id']);scope[op['id']]=Type('jsobject')
            elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'):
                record(op,('op','id','value','key'))
                if resolve(scope,op['value'])!=Type('dynamic') or resolve(scope,op['key'])!=Type('text'): fail('INVALID_PROGRAM','JavaScript primitive property')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsPrimitiveSetReceiver':
                record(op,('op','id','receiver','key','value'))
                if resolve(scope,op['receiver'])!=Type('dynamic') or resolve(scope,op['key'])!=Type('text') or resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript primitive property assignment')
                new_id(op['id']);scope[op['id']]=Type('bool')
            elif kind=='jsRequireObject':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript object coercion')
                new_id(op['id']);scope[op['id']]=Type('jsobject')
            elif kind=='jsIteratorFromObject':
                record(op,('op','id','object'))
                if resolve(scope,op['object'])!=Type('jsobject'): fail('INVALID_PROGRAM','JavaScript iterator receiver')
                new_id(op['id']);scope[op['id']]=Type('jsiterator')
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                record(op,('op','id','object','key'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('text'): fail('INVALID_PROGRAM','JavaScript object operand')
                new_id(op['id']);scope[op['id']]=Type('dynamic' if kind=='jsObjectGet' else 'bool')
            elif kind=='jsObjectUpdateGenericDescriptor':
                record(op,('op','object','key','enumerable','configurable'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or any(op[x] is not None and type(op[x]) is not bool for x in ('enumerable','configurable')): fail('INVALID_PROGRAM','JavaScript generic descriptor')
            elif kind=='jsObjectUpdatePropertyDataDescriptor':
                record(op,('op','object','key','value','hasValue','writable','enumerable','configurable'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or resolve(scope,op['value'])!=Type('dynamic') or type(op['hasValue']) is not bool or not op['hasValue'] and op['writable'] is None or any(op[x] is not None and type(op[x]) is not bool for x in ('writable','enumerable','configurable')): fail('INVALID_PROGRAM','JavaScript partial property data descriptor')
            elif kind=='jsObjectUpdateDataDescriptor':
                record(op,('op','object','key','value','hasValue','writable','enumerable','configurable'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('text') or resolve(scope,op['value'])!=Type('dynamic') or type(op['hasValue']) is not bool or not op['hasValue'] and op['writable'] is None or any(op[x] is not None and type(op[x]) is not bool for x in ('writable','enumerable','configurable')): fail('INVALID_PROGRAM','JavaScript partial data descriptor')
            elif kind=='jsObjectDefineDataDescriptor':
                record(op,('op','object','key','value','writable','enumerable','configurable'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('text') or resolve(scope,op['value'])!=Type('dynamic') or any(type(op[x]) is not bool for x in ('writable','enumerable','configurable')): fail('INVALID_PROGRAM','JavaScript data descriptor')
            elif kind in ('jsObjectSet','jsObjectDefineData'):
                record(op,('op','object','key','value'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('text') or resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript object assignment')
            elif kind=='jsObjectDefineForwardAccessor':
                record(op,('op','object','key','mode','field'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('text') or resolve(scope,op['field'])!=Type('text') or op['mode'] not in ('get','set'): fail('INVALID_PROGRAM','JavaScript accessor descriptor')
            elif kind=='jsObjectDefineFromDescriptor':
                record(op,('op','object','key','descriptor'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or resolve(scope,op['descriptor'])!=Type('jsobject'): fail('INVALID_PROGRAM','JavaScript descriptor object')
            elif kind=='jsObjectUpdateAccessorValueDescriptor':
                record(op,('op','object','key','getter','setter','enumerable','configurable'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or any(op[x] is not None and type(op[x]) is not bool for x in ('enumerable','configurable')): fail('INVALID_PROGRAM','JavaScript accessor value descriptor')
                if op['getter'] is None and op['setter'] is None: fail('INVALID_PROGRAM','empty accessor descriptor')
                if any(op[x] is not None and resolve(scope,op[x])!=Type('dynamic') for x in ('getter','setter')): fail('INVALID_PROGRAM','JavaScript accessor value')
            elif kind=='jsObjectUpdateAccessorDescriptor':
                record(op,('op','object','key','getter','setter','enumerable','configurable'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or any(op[x] is not None and type(op[x]) is not bool for x in ('enumerable','configurable')): fail('INVALID_PROGRAM','JavaScript accessor descriptor')
                for mode in ('getter','setter'):
                    spec=op[mode]
                    if spec is None: continue
                    record(spec,('callee','captures','thisMode'))
                    if spec['thisMode'] not in ('strict','sloppy') or not isinstance(spec['captures'],list) or len(spec['captures'])>64 or not isinstance(spec['callee'],str) or spec['callee'] not in functions: fail('INVALID_PROGRAM','JavaScript accessor descriptor callback')
                    fn=functions[spec['callee']];expected=[Type('dynamic')]+([Type('dynamic')] if mode=='setter' else [])+[resolve(scope,x) for x in spec['captures']]
                    if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic' if mode=='getter' else 'unit'): fail('INVALID_PROGRAM','JavaScript accessor descriptor signature')
                if op['getter'] is None and op['setter'] is None: fail('INVALID_PROGRAM','empty accessor descriptor')
            elif kind in ('jsObjectDefineReceiverAccessor','jsObjectDefineReceiverPropertyAccessor'):
                record(op,('op','object','key','mode','callee','captures','thisMode'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic' if kind=='jsObjectDefineReceiverPropertyAccessor' else 'text') or op['mode'] not in ('get','set') or op['thisMode'] not in ('strict','sloppy') or not isinstance(op['captures'],list) or len(op['captures'])>64 or not isinstance(op['callee'],str) or op['callee'] not in functions: fail('INVALID_PROGRAM','JavaScript receiver accessor descriptor')
                fn=functions[op['callee']];expected=[Type('dynamic')]+([Type('dynamic')] if op['mode']=='set' else [])+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic' if op['mode']=='get' else 'unit'): fail('INVALID_PROGRAM','JavaScript receiver accessor signature')
            elif kind in ('jsObjectGetPropertyReceiver','jsObjectSetPropertyReceiver'):
                record(op,('op','id','object','key','receiver') if kind=='jsObjectGetPropertyReceiver' else ('op','id','object','key','value','receiver'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('dynamic') or resolve(scope,op['receiver'])!=Type('dynamic') or kind=='jsObjectSetPropertyReceiver' and resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript explicit property receiver')
                new_id(op['id']);scope[op['id']]=Type('dynamic' if kind=='jsObjectGetPropertyReceiver' else 'bool')
            elif kind in ('jsObjectGetReceiver','jsObjectSetReceiver'):
                record(op,('op','id','object','key','receiver') if kind=='jsObjectGetReceiver' else ('op','id','object','key','value','receiver'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('text') or resolve(scope,op['receiver'])!=Type('dynamic') or kind=='jsObjectSetReceiver' and resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript explicit receiver')
                new_id(op['id']);scope[op['id']]=Type('dynamic' if kind=='jsObjectGetReceiver' else 'bool')
            elif kind=='jsObjectDefineCallableAccessor':
                record(op,('op','object','key','mode','callee','captures'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['key'])!=Type('text') or op['mode'] not in ('get','set') or not isinstance(op['captures'],list) or len(op['captures'])>64 or not isinstance(op['callee'],str) or op['callee'] not in functions: fail('INVALID_PROGRAM','JavaScript callable accessor descriptor')
                fn=functions[op['callee']];expected=[Type('jsobject')]+([Type('dynamic')] if op['mode']=='set' else [])+[resolve(scope,x) for x in op['captures']]
                if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic' if op['mode']=='get' else 'unit'): fail('INVALID_PROGRAM','JavaScript callable accessor signature')
            elif kind in ('jsObjectSetPrototype','jsObjectSetLiteralPrototype'):
                record(op,('op','object','prototype'))
                if resolve(scope,op['object'])!=Type('jsobject') or resolve(scope,op['prototype'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript object prototype')
            elif kind=='jsAsyncIteratorOpen':
                record(op,('op','id','value'))
                if resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript async iterator iterable')
                new_id(op['id']);scope[op['id']]=Type('jsiterator')
            elif kind=='jsAsyncIteratorNext':
                record(op,('op','id','iterator'))
                if resolve(scope,op['iterator'])!=Type('jsiterator'): fail('INVALID_PROGRAM','JavaScript async iterator')
                new_id(op['id']);scope[op['id']]=Type('dynamic')
            elif kind=='jsAsyncIteratorUnpack':
                record(op,('op','id','done','iterator','result'))
                if resolve(scope,op['iterator'])!=Type('jsiterator') or resolve(scope,op['result'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript async iterator result')
                new_id(op['id']);new_id(op['done']);scope[op['id']]=Type('dynamic');scope[op['done']]=Type('bool')
            elif kind=='jsAsyncIteratorMarkDone':
                record(op,('op','iterator'))
                if resolve(scope,op['iterator'])!=Type('jsiterator'): fail('INVALID_PROGRAM','JavaScript async iterator')
            elif kind=='jsAsyncIteratorClose':
                record(op,('op','id','present','iterator'))
                if resolve(scope,op['iterator'])!=Type('jsiterator'): fail('INVALID_PROGRAM','JavaScript async iterator')
                new_id(op['id']);new_id(op['present']);scope[op['id']]=Type('dynamic');scope[op['present']]=Type('bool')
            elif kind=='jsAsyncIteratorCloseValidate':
                record(op,('op','value'))
                if resolve(scope,op['value'])!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript async iterator close result')

            elif kind=='jsIteratorNewUser':
                record(op,('op','id','receiver','nextFunction','closeFunction','captures'))
                if resolve(scope,op['receiver'])!=Type('jsobject') or not isinstance(op['captures'],list) or len(op['captures'])>64: fail('INVALID_PROGRAM','JavaScript user iterator')
                expected=[Type('jsobject')]+[resolve(scope,x) for x in op['captures']]
                for index,callee in enumerate((op['nextFunction'],op['closeFunction'])):
                    if index==1 and callee is None: continue
                    if not isinstance(callee,str) or callee not in functions: fail('UNRESOLVED_BINDING','JavaScript iterator function')
                    fn=functions[callee]
                    if len(fn['params'])!=len(expected) or any(not compatible(t,p['type']) for t,p in zip(expected,fn['params'])) or fn['returns']!=Type('dynamic'): fail('INVALID_PROGRAM','JavaScript iterator function signature')
                new_id(op['id']);scope[op['id']]=Type('jsiterator')
            elif kind in ('jsObjectKeys','jsObjectOwnStringKeys','jsObjectSymbolKeys'):
                record(op,('op','id','object'))
                if resolve(scope,op['object'])!=Type('jsobject'): fail('INVALID_PROGRAM','JavaScript object operand')
                new_id(op['id']);scope[op['id']]=Type('jsiterator')
            elif kind in ('jsIteratorNext','jsIteratorDone','jsIteratorClose'):
                record(op,('op','iterator') if kind=='jsIteratorClose' else ('op','id','iterator'))
                if resolve(scope,op['iterator'])!=Type('jsiterator'): fail('INVALID_PROGRAM','JavaScript iterator operand')
                if kind!='jsIteratorClose': new_id(op['id']);scope[op['id']]=Type('bool' if kind=='jsIteratorDone' else 'dynamic')
            elif kind in ('dynamicIs','dynamicUnbox','dynamicRefIs','dynamicRefUnbox'):
                record(op,('op','id','value','type'));t=op['type']
                if resolve(scope,op['value'])!=Type('dynamic') or not isinstance(t,Type) or t.kind in ('dynamic','unit'): fail('INVALID_PROGRAM','dynamic operation type')
                if kind in ('dynamicRefIs','dynamicRefUnbox') and (t.kind!='ref' or t.nullable): fail('INVALID_PROGRAM','dynamic reference type')
                check_nominal(t);new_id(op['id']);scope[op['id']]=Type('bool') if kind in ('dynamicIs','dynamicRefIs') else t
            elif kind=='dictNew':
                record(op,('op','id','element'));element=op['element']
                if not isinstance(element,Type): fail('INVALID_PROGRAM','dictionary element type')
                check_nominal(element);new_id(op['id']);scope[op['id']]=Type('dict',element=element)
            elif kind=='dictKeyAt':
                record(op,('op','id','dict','index'));dictionary=resolve(scope,op['dict'])
                if dictionary.kind!='dict' or resolve(scope,op['index'])!=Type('i32'): fail('INVALID_PROGRAM','dictionary index type')
                new_id(op['id']);scope[op['id']]=Type('unicode')
            elif kind in ('dictLength','dictGet','dictSet','dictDelete','dictContains'):
                record(op,('op','id','dict') if kind=='dictLength' else ('op','id','dict','key') if kind=='dictGet' else ('op','dict','key','value') if kind=='dictSet' else ('op','id','dict','key') if kind=='dictContains' else ('op','dict','key'))
                dictionary=resolve(scope,op['dict'])
                if dictionary.kind!='dict': fail('INVALID_PROGRAM','dictionary operand')
                if kind!='dictLength' and resolve(scope,op['key'])!=Type('unicode'): fail('INVALID_PROGRAM','dictionary key type')
                if kind=='dictSet':
                    if not compatible(resolve(scope,op['value']),dictionary.element): fail('INVALID_PROGRAM','dictionary value type')
                elif kind in ('dictLength','dictGet','dictContains'): new_id(op['id']);scope[op['id']]=Type('i32') if kind=='dictLength' else Type('bool') if kind=='dictContains' else dictionary.element
            elif kind=='arrayAppend':
                record(op,('op','array','value'));array=resolve(scope,op['array'])
                if array.kind!='array' or not compatible(resolve(scope,op['value']),array.element): fail('INVALID_PROGRAM','array append type')
            elif kind=='arrayPop':
                record(op,('op','array'));array=resolve(scope,op['array'])
                if array.kind!='array': fail('INVALID_PROGRAM','array pop type')
            elif kind=='alloc':
                record(op,('op','id','class','fields')); name=op['class']; fields=op['fields']
                if not isinstance(name,str) or name not in classes or not isinstance(fields,dict) or set(fields)!=set(classes[name]): fail('UNRESOLVED_BINDING','class fields')
                for key,t in classes[name].items():
                    if not compatible(resolve(scope,fields[key]),t): fail('INVALID_PROGRAM','field type')
                new_id(op['id']);scope[op['id']]=Type('ref',name)
            elif kind in ('load','store'):
                record(op,('op','id','object','field') if kind=='load' else ('op','object','field','value'))
                owner=resolve(scope,op['object']);field=op['field']
                if owner.kind!='ref' or owner.nominal not in classes or not isinstance(field,str) or field not in classes[owner.nominal]: fail('UNRESOLVED_BINDING','object field')
                t=classes[owner.nominal][field]
                if kind=='store':
                    if not compatible(resolve(scope,op['value']),t): fail('INVALID_PROGRAM','field type')
                else: new_id(op['id']);scope[op['id']]=t
            elif kind in ('cfg','cfgUnit'):
                record(op,('op','id','type','entry','args','blocks') if kind=='cfg' else ('op','entry','args','blocks'))
                result_type=op['type'] if kind=='cfg' else Type('unit')
                if not isinstance(result_type,Type) or kind=='cfg' and result_type.kind=='unit' or not isinstance(op['args'],list) or not isinstance(op['blocks'],list): fail('INVALID_PROGRAM','CFG fields')
                check_nominal(result_type); blocks={}
                if len(op['blocks'])>1024: fail('RESOURCE_LIMIT','CFG block limit')
                param_count=0
                for block in op['blocks']:
                    record(block,('id','params','body','term'));new_id(block['id'])
                    if not isinstance(block['params'],list): fail('INVALID_PROGRAM','CFG parameters')
                    param_count+=len(block['params'])
                    if param_count>100000: fail('RESOURCE_LIMIT','CFG parameter limit')
                    for param in block['params']:
                        record(param,('id','type'));new_id(param['id'])
                        if not isinstance(param['type'],Type): fail('INVALID_PROGRAM','CFG parameter type')
                        check_nominal(param['type'])
                    blocks[block['id']]=block
                if [b['id'] for b in op['blocks']]!=sorted(blocks): fail('INVALID_PROGRAM','CFG block order')
                if not isinstance(op['entry'],str) or op['entry'] not in blocks: fail('UNRESOLVED_BINDING','CFG entry')
                def edge(target,args,local):
                    if not isinstance(target,str) or target not in blocks or not isinstance(args,list): fail('UNRESOLVED_BINDING','CFG target')
                    expected=blocks[target]['params']
                    if len(args)!=len(expected) or any(not compatible(resolve(local,arg),param['type']) for arg,param in zip(args,expected)): fail('INVALID_PROGRAM','CFG branch signature')
                edge(op['entry'],op['args'],scope)
                cfg_stack.append(blocks)
                try:
                    for block in op['blocks']:
                        local=TypeScope(scope)
                        for param in block['params']: local[param['id']]=param['type']
                        check(block['body'],local,depth+1,expected_return);term=block['term']
                        if not isinstance(term,dict): fail('INVALID_PROGRAM','CFG terminator')
                        if term.get('kind')=='yield':
                            record(term,('kind','value'))
                            if kind=='cfgUnit' or not compatible(resolve(local,term['value']),result_type): fail('INVALID_PROGRAM','CFG result type')
                        elif term.get('kind')=='yieldUnit':
                            record(term,('kind',))
                            if kind!='cfgUnit': fail('INVALID_PROGRAM','CFG unit result')
                        elif term.get('kind')=='jump': record(term,('kind','target','args'));edge(term['target'],term['args'],local)
                        elif term.get('kind')=='branch':
                            record(term,('kind','condition','trueTarget','trueArgs','falseTarget','falseArgs'))
                            if resolve(local,term['condition'])!=Type('bool'): fail('INVALID_PROGRAM','CFG condition')
                            edge(term['trueTarget'],term['trueArgs'],local);edge(term['falseTarget'],term['falseArgs'],local)
                        else: fail('UNSUPPORTED_FEATURE','CFG terminator')
                finally: cfg_stack.pop()
                if kind=='cfg': new_id(op['id']);scope[op['id']]=result_type
            elif kind=='loop':
                record(op,('op','state','condition','test','body','next'));state=op['state'];next_values=op['next']
                if not isinstance(state,list) or not isinstance(next_values,list) or len(state)!=len(next_values): fail('INVALID_PROGRAM','loop state')
                loop_scope=TypeScope(scope);result_types=[]
                for item in state:
                    record(item,('id','initial','result'));t=resolve(scope,item['initial']);new_id(item['id']);new_id(item['result']);loop_scope[item['id']]=t;result_types.append(t)
                check(op['condition'],loop_scope,depth+1,expected_return)
                if resolve(loop_scope,op['test'])!=Type('bool'): fail('INVALID_PROGRAM','loop condition')
                body_scope=TypeScope(loop_scope);await_region_depth[0]+=1;yield_region_depth[0]+=1;async_generator_region_depth[0]+=1
                try: check(op['body'],body_scope,depth+1,expected_return)
                finally: await_region_depth[0]-=1;yield_region_depth[0]-=1;async_generator_region_depth[0]-=1
                for key,t in zip(next_values,result_types):
                    if not compatible(resolve(body_scope,key),t): fail('INVALID_PROGRAM','loop next type')
                for item,t in zip(state,result_types): scope[item['result']]=t
            elif kind=='if':
                record(op,('op','condition','then','else'))
                if resolve(scope,op['condition'])!=Type('bool'): fail('INVALID_PROGRAM','condition type')
                await_region_depth[0]+=1;yield_region_depth[0]+=1;async_generator_region_depth[0]+=1
                try:
                    check(op['then'],TypeScope(scope),depth+1,expected_return);check(op['else'],TypeScope(scope),depth+1,expected_return)
                finally: await_region_depth[0]-=1;yield_region_depth[0]-=1;async_generator_region_depth[0]-=1
            elif kind=='jsIteratorGuard':
                record(op,('op','iterator','continueTarget','body'))
                if resolve(scope,op['iterator'])!=Type('jsiterator') or not isinstance(op['continueTarget'],str) or not any(op['continueTarget'] in blocks for blocks in cfg_stack): fail('INVALID_PROGRAM','JavaScript iterator completion guard')
                check(op['body'],TypeScope(scope),depth+1,expected_return)
            elif kind=='jsIteratorGuardThrow':
                record(op,('op','iterator','body'))
                if resolve(scope,op['iterator'])!=Type('jsiterator'): fail('INVALID_PROGRAM','JavaScript iterator guard')
                check(op['body'],TypeScope(scope),depth+1,expected_return)
            elif kind=='jsTry':
                record(op,('op','body','catchId','catch','finally'))
                check(op['body'],TypeScope(scope),depth+1,expected_return)
                local=TypeScope(scope);new_id(op['catchId']);local[op['catchId']]=Type('dynamic')
                if op['finally']==[]: await_region_depth[0]+=1;yield_region_depth[0]+=1;async_generator_region_depth[0]+=1
                try: check(op['catch'],local,depth+1,expected_return)
                finally:
                    if op['finally']==[]: await_region_depth[0]-=1;yield_region_depth[0]-=1;async_generator_region_depth[0]-=1
                check(op['finally'],TypeScope(scope),depth+1,expected_return)
            elif kind=='try':
                record(op,('op','body','handlers','finally')); handlers=op['handlers']
                checked=handler_items(handlers)
                check(op['body'],TypeScope(scope),depth+1,expected_return)
                for _,body,_,bind in checked:
                    local=TypeScope(scope)
                    if bind is not None: new_id(bind);local[bind]=Type('exception')
                    check(body,local,depth+1,expected_return)
                check(op['finally'],TypeScope(scope),depth+1,expected_return)
            elif kind=='stateScope':
                record(op,('op','slots','body'))
                if not isinstance(op['slots'],list) or len(op['slots'])>10000: fail('INVALID_PROGRAM','state slots')
                slots={}
                for slot in op['slots']:
                    record(slot,('id','type','initial'));new_id(slot['id']);t=slot['type']
                    if not isinstance(t,Type) or t.kind=='unit' or not compatible(resolve(scope,slot['initial']),t): fail('INVALID_PROGRAM','state slot type')
                    check_nominal(t);slots[slot['id']]=t
                state_stack.append(slots)
                try: check(op['body'],TypeScope(scope),depth+1,expected_return)
                finally: state_stack.pop()
            elif kind=='stateGet':
                record(op,('op','id','slot'))
                t=next((slots[op['slot']] for slots in reversed(state_stack) if op['slot'] in slots),None)
                if t is None: fail('UNRESOLVED_BINDING','state slot')
                new_id(op['id']);scope[op['id']]=t
            elif kind=='stateSet':
                record(op,('op','slot','value'))
                t=next((slots[op['slot']] for slots in reversed(state_stack) if op['slot'] in slots),None)
                if t is None or not compatible(resolve(scope,op['value']),t): fail('UNRESOLVED_BINDING','state assignment')
            elif kind=='cfgJump':
                record(op,('op','target','args','slotArgs') if 'slotArgs' in op else ('op','target','args'))
                target=next((blocks[op['target']] for blocks in reversed(cfg_stack) if isinstance(op['target'],str) and op['target'] in blocks),None)
                if target is None or not isinstance(op['args'],list) or len(op['args'])!=len(target['params']) or any(not compatible(resolve(scope,arg),param['type']) for arg,param in zip(op['args'],target['params'])): fail('UNRESOLVED_BINDING','CFG abrupt jump target')
                seen=set()
                if not isinstance(op.get('slotArgs',[]),list): fail('INVALID_PROGRAM','CFG state arguments')
                for item in op.get('slotArgs',[]):
                    record(item,('index','slot'));index=item['index']
                    t=next((slots[item['slot']] for slots in reversed(state_stack) if item['slot'] in slots),None)
                    if type(index) is not int or index<0 or index>=len(target['params']) or index in seen or t is None or not compatible(t,target['params'][index]['type']): fail('INVALID_PROGRAM','CFG state argument')
                    seen.add(index)
            elif kind=='throw':
                record(op,('op','type'))
                if not isinstance(op['type'],str) or not op['type']: fail('INVALID_PROGRAM','exception type')
            elif kind=='returnUnit':
                record(op,('op',))
                if expected_return is not None and expected_return!=Type('unit'): fail('INVALID_PROGRAM','unit return type')
            elif kind=='return':
                record(op,('op','value'));returned=resolve(scope,op['value'])
                if expected_return is not None and not compatible(returned,expected_return): fail('INVALID_PROGRAM','function return type')
            else: fail('UNSUPPORTED_FEATURE','0.2 region operation')
    # Each ID is globally unique; capture inferred types as validation proceeds.
    class TypeScope(dict):
        def __setitem__(self,key,value):
            value_types[key]=value
            super().__setitem__(key,value)
    # Function signatures are registered before bodies so recursion is bound.
    for op in instructions:
        if isinstance(op,dict) and op.get('op')=='function':
            record(op,('op','id','params','returns','body'));new_id(op['id'])
            if not isinstance(op['params'],list) or not isinstance(op['returns'],Type): fail('INVALID_PROGRAM','function signature')
            check_nominal(op['returns'])
            for param in op['params']:
                record(param,('id','type'));new_id(param['id'])
                if not isinstance(param['type'],Type) or param['type'].kind=='unit': fail('INVALID_PROGRAM','parameter type')
                check_nominal(param['type'])
            functions[op['id']]=op
    # Await-bearing bodies may only be entered through an async function or
    # an await continuation.  Legacy accessor/iterator callbacks execute
    # directly, so admitting those aliases would suspend an unrelated frame.
    def contains_await(body):
        pending=[body]
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('op') in ('jsAsyncAwait','jsAsyncContinue'): return True
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        return False
    await_functions={fid for fid,fn in functions.items() if contains_await(fn['body'])}
    if await_functions:
        allowed=set();pending=list(instructions)
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                for key,value in item.items():
                    if isinstance(value,str) and value in await_functions:
                        if key=='id' and item.get('op')=='function': continue
                        if key=='callee' and item.get('op') in ('jsAsyncFunctionNew','jsAsyncFunctionNewVariadic','jsAsyncAwait','jsAsyncContinue'):
                            allowed.add(value);continue
                        fail('UNSUPPORTED_FEATURE','JavaScript await function alias')
                    pending.append(value)
            elif isinstance(item,list): pending.extend(item)
            elif isinstance(item,str) and item in await_functions: fail('UNSUPPORTED_FEATURE','JavaScript await function alias')
    def contains_yield(body):
        pending=[body]
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('op') in ('jsGeneratorYield','jsGeneratorYieldStar','jsGeneratorContinue'): return True
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        return False
    yield_functions={fid for fid,fn in functions.items() if contains_yield(fn['body'])}
    if yield_functions:
        pending=list(instructions)
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                for key,value in item.items():
                    if isinstance(value,str) and value in yield_functions:
                        if key=='id' and item.get('op')=='function': continue
                        if key=='callee' and item.get('op') in ('jsGeneratorFunctionNew','jsGeneratorFunctionNewVariadic','jsGeneratorBodyNew','jsGeneratorYield','jsGeneratorYieldStar','jsGeneratorContinue'): continue
                        fail('UNSUPPORTED_FEATURE','JavaScript yield function alias')
                    pending.append(value)
            elif isinstance(item,list): pending.extend(item)
            elif isinstance(item,str) and item in yield_functions: fail('UNSUPPORTED_FEATURE','JavaScript yield function alias')
    def contains_async_generator_yield(body):
        pending=[body]
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('op') in ('jsAsyncGeneratorYield','jsAsyncGeneratorYieldStar','jsAsyncGeneratorAwait','jsAsyncGeneratorContinue'): return True
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        return False
    async_generator_functions={fid for fid,fn in functions.items() if contains_async_generator_yield(fn['body'])}
    if async_generator_functions:
        pending=list(instructions)
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                for key,value in item.items():
                    if isinstance(value,str) and value in async_generator_functions:
                        if key=='id' and item.get('op')=='function': continue
                        if key=='callee' and item.get('op') in ('jsAsyncGeneratorFunctionNew','jsAsyncGeneratorFunctionNewPrepared','jsGeneratorBodyNew','jsAsyncGeneratorYield','jsAsyncGeneratorYieldStar','jsAsyncGeneratorAwait','jsAsyncGeneratorContinue'): continue
                        fail('UNSUPPORTED_FEATURE','JavaScript async generator function alias')
                    pending.append(value)
            elif isinstance(item,list): pending.extend(item)
            elif isinstance(item,str) and item in async_generator_functions: fail('UNSUPPORTED_FEATURE','JavaScript async generator function alias')
    def terminates(region):
        for op in region:
            if op.get('op') in ('return','returnUnit','throw','throwValue','jsThrow','jsAsyncAwait','jsAsyncContinue','jsGeneratorYield','jsGeneratorYieldStar','jsGeneratorContinue','jsAsyncGeneratorYield','jsAsyncGeneratorYieldStar','jsAsyncGeneratorAwait','jsAsyncGeneratorContinue','cfgJump'): return True
            if op.get('op')=='if' and terminates(op['then']) and terminates(op['else']): return True
            if op.get('op') in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard') and terminates(op['body']): return True
            if op.get('op')=='jsTry' and (terminates(op['finally']) or terminates(op['body']) and terminates(op['catch'])): return True
            if op.get('op')=='try' and (terminates(op['finally']) or terminates(op['body']) and all(terminates(body) for _,body,_,_ in handler_items(op['handlers']))): return True
            if op.get('op')=='cfgUnit' and cfg_terminates(op,terminates): return True
        return False
    for fn in functions.values():
        local=TypeScope()
        for param in fn['params']: local[param['id']]=param['type']
        check(fn['body'],local,1,fn['returns'])
        if not terminates(fn['body']): fail('INVALID_PROGRAM','function may complete without return')
    check(instructions,TypeScope())
    if validate_only: return None
    if arguments is None: arguments=[]
    if not isinstance(arguments,list) or len(arguments)!=len(input_types): fail('INVALID_PROGRAM','input arity')
    if _shared_state is None:
        heap=Heap(max_objects=max_objects)
        for name,fields in classes.items(): heap.define_class(name,fields,parents.get(name))
    else: heap=_shared_state.heap
    heap._js_bigint_limit=max_bigint_digits
    for t,value in zip(input_types,arguments):
        if t.kind=='dynamic':
            if _shared_state is not None: _shared_state._check_value(t,value)
            else:
                heap._check(t,value)
                if isinstance(value,DynamicValue) and value.type.kind=='bigint': bounded_bigint(value.value,max_bigint_digits)
            valid=True
        elif t.kind in ('dict','ref','array','address'):
            if _shared_state is None: fail('UNSUPPORTED_FEATURE','reference input requires shared project')
            _shared_state._check_value(t,value);valid=True
        elif t.kind=='bool': valid=type(value) is bool
        elif t.kind=='text': valid=type(value) is Text or t.nullable and value is None
        elif t.kind=='unicode': valid=type(value) is UnicodeText or t.nullable and value is None
        elif t.kind=='bytes': valid=type(value) is ByteString
        elif t.kind=='f64': valid=type(value) is Float64
        elif t.kind=='bigint':
            valid=type(value) is int
            if valid: bounded_bigint(value,max_bigint_digits)
        else:
            bits=int(t.kind[1:]);valid=type(value) is int and -(1<<(bits-1))<=value<(1<<(bits-1))
        if not valid: fail('INVALID_PROGRAM','input type')
    remaining=max_steps; input_index=0
    callback_depth=[0];active_depth=[]
    def shared_callback(fid):
        origin_functions=functions;origin_classes=classes;origin_parents=parents
        def callback(*args):
            dispatch=heap._js_shared_dispatch
            if dispatch is None: fail('UNSUPPORTED_FEATURE','inactive shared JavaScript callback')
            return dispatch(origin_functions,origin_classes,origin_parents,fid,args)
        return callback
    class _StateCell:
        def __init__(self,value): self.value=value
    class _StateRef:
        def __init__(self,cell): self.cell=cell
    class _CfgJump:
        kind='jump'
        def __init__(self,target,args): self.target=target;self.args=args
    def execute(region,scope,depth=0):
        active_depth.append(depth)
        try: return execute_region(region,scope,depth)
        finally: active_depth.pop()
    def execute_region(region,scope,depth=0):
        nonlocal remaining,input_index
        if depth>128: fail('RESOURCE_LIMIT','call or region depth')
        for op in region:
            if remaining<=0: fail('RESOURCE_LIMIT','step limit')
            remaining-=1; kind=op['op']
            try:
                if kind=='input': scope[op['id']]=arguments[input_index];input_index+=1
                elif kind=='function': continue
                elif kind=='virtualCall':
                    receiver=scope[op['receiver']];nominal=heap.object_class(receiver);fn=functions[op['candidates'][nominal]];local={'__types__':value_types,fn['params'][0]['id']:receiver}
                    for param,arg in zip(fn['params'][1:],op['args']): local[param['id']]=scope[arg]
                    outcome=execute(fn['body'],local,depth+1)
                    if outcome.kind=='throw': return outcome
                    if outcome.kind!='return': fail('INVALID_PROGRAM','function did not return')
                    scope[op['id']]=outcome.value
                elif kind in ('call','callUnit'):
                    fn=functions[op['callee']];local={'__types__':value_types}
                    for param,arg in zip(fn['params'],op['args']): local[param['id']]=scope[arg]
                    outcome=execute(fn['body'],local,depth+1)
                    if outcome.kind=='throw': return outcome
                    if outcome.kind!='return': fail('INVALID_PROGRAM','function did not return')
                    if kind=='call': scope[op['id']]=outcome.value
                elif kind=='globalLoad':
                    if _shared_state is None: fail('UNSUPPORTED_FEATURE','global state unavailable')
                    scope[op['id']]=_shared_state.read(op['name'],op['type'],_internal=True)
                    if op['type'].kind=='bigint': bounded_bigint(scope[op['id']],max_bigint_digits)
                elif kind=='globalStore':
                    if _shared_state is None: fail('UNSUPPORTED_FEATURE','global state unavailable')
                    if op['type'].kind=='bigint': bounded_bigint(scope[op['value']],max_bigint_digits)
                    _shared_state.write(op['name'],op['type'],scope[op['value']],_internal=True)
                elif kind=='effectCall':
                    if effect_handlers is None or op['id'] not in effect_handlers: fail('UNSUPPORTED_FEATURE','effect not authorized')
                    value=effect_handlers[op['id']](*[scope[x] for x in op['args']]);heap._check(op['type'],value);scope[op['id']]=value
                elif kind=='const':
                    scope[op['id']]=bounded_bigint(op['value'],max_bigint_digits) if op['type'].kind=='bigint' else op['value']
                elif kind=='not': scope[op['id']]=not scope[op['value']]
                elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                    a=scope[op['left']];b=scope[op['right']]
                    if kind=='eq': result=a==b
                    elif kind=='lt': result=a<b
                    else:
                        if kind in ('div','floorDiv','mod') and b==0: raise VMThrow('python.ZeroDivisionError' if kind in ('floorDiv','mod') else 'java.lang.ArithmeticException')
                        result=a+b if kind=='add' else a-b if kind=='sub' else a*b if kind=='mul' else a//b if kind=='floorDiv' else a%b if kind=='mod' else (abs(a)//abs(b))*(-1 if (a<0)!=(b<0) else 1)
                        t=scope['__types__'][op['left']]
                        if t.kind=='bigint': result=bounded_bigint(result,max_bigint_digits)
                        else:
                            bits=int(t.kind[1:]);result=(result+(1<<(bits-1)))%(1<<bits)-(1<<(bits-1))
                    scope[op['id']]=result
                elif kind=='text': scope[op['id']]=Text(tuple(op['units']))
                elif kind=='f64': scope[op['id']]=Float64(int(op['bits'],16))
                elif kind=='i32ToF64': scope[op['id']]=Float64.from_float(float(scope[op['value']]))
                elif kind=='f64RoundF32': scope[op['id']]=f64_round_f32(scope[op['value']])
                elif kind=='f64Neg': scope[op['id']]=Float64(scope[op['value']].bits ^ (1<<63))
                elif kind=='jsToInt32': scope[op['id']]=js_to_int32(scope[op['value']])
                elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64DivIEEE','f64RemIEEE','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                    a=scope[op['left']].to_float();b=scope[op['right']].to_float()
                    if kind=='f64Div' and b==0.0: raise VMThrow('python.ZeroDivisionError')
                    if kind in ('f64DivIEEE','f64RemIEEE'):
                        scope[op['id']]=(f64_ieee_div if kind=='f64DivIEEE' else f64_ieee_rem)(a,b); continue
                    result=a+b if kind=='f64Add' else a-b if kind=='f64Sub' else a*b if kind=='f64Mul' else a/b if kind=='f64Div' else a==b if kind=='f64Eq' else a<b if kind=='f64Lt' else a<=b if kind=='f64Le' else a>b if kind=='f64Gt' else a>=b
                    scope[op['id']]=Float64.from_float(result) if kind in ('f64Add','f64Sub','f64Mul','f64Div') else result
                elif kind=='i64ToI32': scope[op['id']]=(scope[op['value']]+(1<<31))%(1<<32)-(1<<31)
                elif kind=='i32ToI64': scope[op['id']]=scope[op['value']]
                elif kind=='i32ToBigint': scope[op['id']]=scope[op['value']]
                elif kind=='bigintToIndex':
                    value=scope[op['value']]
                    if value < -(1<<31) or value >= (1<<31): raise VMThrow('python.IndexError')
                    scope[op['id']]=value
                elif kind=='unicodeAtBig': scope[op['id']]=scope[op['text']].at(scope[op['index']])
                elif kind=='bytes': scope[op['id']]=ByteString(tuple(op['units']))
                elif kind=='bytesConcat': scope[op['id']]=scope[op['left']].concat(scope[op['right']])
                elif kind=='bytesLength': scope[op['id']]=len(scope[op['text']].units)
                elif kind=='bytesToUnicode': scope[op['id']]=UnicodeText(scope[op['text']].units)
                elif kind=='unicode': scope[op['id']]=UnicodeText(tuple(op['points']))
                elif kind=='unicodeConcat': scope[op['id']]=scope[op['left']].concat(scope[op['right']])
                elif kind=='unicodeLength': scope[op['id']]=len(scope[op['text']].points)
                elif kind=='unicodeAt': scope[op['id']]=scope[op['text']].at(scope[op['index']])
                elif kind=='unicodeEquals': scope[op['id']]=scope[op['left']]==scope[op['right']]
                elif kind=='textOrElse': scope[op['id']]=scope[op['fallback']] if scope[op['text']] is None else scope[op['text']]
                elif kind=='textEquals':
                    if scope[op['left']] is None: raise VMThrow('java.lang.NullPointerException')
                    scope[op['id']]=scope[op['left']]==scope[op['right']]
                elif kind=='concat': scope[op['id']]=scope[op['left']].concat(scope[op['right']])
                elif kind=='length':
                    if scope[op['text']] is None: raise VMThrow('java.lang.NullPointerException')
                    scope[op['id']]=len(scope[op['text']].units)
                elif kind=='codePointLength':
                    if scope[op['text']] is None: raise VMThrow('java.lang.NullPointerException')
                    scope[op['id']]=scope[op['text']].codepoint_length()
                elif kind=='codePointAt':
                    if scope[op['text']] is None: raise VMThrow('java.lang.NullPointerException')
                    scope[op['id']]=scope[op['text']].codepoint_at(scope[op['index']])
                elif kind=='charAt':
                    if scope[op['text']] is None: raise VMThrow('java.lang.NullPointerException')
                    scope[op['id']]=scope[op['text']].char_at(scope[op['index']])
                elif kind=='textUnitAt':
                    if scope[op['text']] is None: raise VMThrow('java.lang.NullPointerException')
                    scope[op['id']]=Text((scope[op['text']].char_at(scope[op['index']]),))
                elif kind=='exceptionNew': scope[op['id']]=ExceptionValue(op['name'],tuple(op['ancestors']),scope[op['message']])
                elif kind=='exceptionMessage': scope[op['id']]=scope[op['value']].message
                elif kind=='exceptionIs': scope[op['id']]=exception_matches(scope[op['value']],op['name'])
                elif kind=='throwValue': return Completion.throwing(scope[op['value']])
                elif kind=='jsThrow':
                    value=scope[op['value']];heap._js_value(value)
                    return Completion.throwing(value)
                elif kind=='dynamicBox': scope[op['id']]=DynamicValue(value_types[op['value']],scope[op['value']])
                elif kind in ('jsUndefined','jsNull'): scope[op['id']]=DynamicValue(Type('jsundefined' if kind=='jsUndefined' else 'jsnull'),None)
                elif kind=='jsTruthy': scope[op['id']]=heap.js_truthy(scope[op['value']])
                elif kind=='jsTypeof': scope[op['id']]=heap.js_typeof(scope[op['value']])
                elif kind=='jsNumberToF64': scope[op['id']]=heap.js_number_to_f64(scope[op['value']])
                elif kind=='jsToNumber': scope[op['id']]=heap.js_to_number(scope[op['value']])
                elif kind=='jsToNumeric': scope[op['id']]=heap.js_to_numeric(scope[op['value']])
                elif kind=='jsExponentiate': scope[op['id']]=heap.js_exponentiate(scope[op['left']],scope[op['right']])
                elif kind=='jsToPrimitive': scope[op['id']]=heap.js_to_primitive(scope[op['value']])
                elif kind=='jsToPrimitiveHint': scope[op['id']]=heap.js_to_primitive(scope[op['value']],op['hint'])
                elif kind=='jsOrdinaryToPrimitive': scope[op['id']]=heap.js_ordinary_to_primitive(scope[op['value']],op['hint'])
                elif kind=='jsPrimitiveToString': scope[op['id']]=heap.js_primitive_to_string(scope[op['value']])
                elif kind=='jsToPropertyKey': scope[op['id']]=heap.js_to_property_key(scope[op['value']])
                elif kind=='jsStrictEqual': scope[op['id']]=heap.js_strict_equal(scope[op['left']],scope[op['right']])
                elif kind=='jsInstanceOf': scope[op['id']]=heap.js_instanceof(scope[op['left']],scope[op['right']])
                elif kind=='jsAbstractEqual': scope[op['id']]=heap.js_abstract_equal(scope[op['left']],scope[op['right']])
                elif kind=='jsRelational': scope[op['id']]=heap.js_relational(scope[op['left']],scope[op['right']],op['operator'])
                elif kind in ('jsFunctionNew','jsFunctionNewReceiver','jsFunctionNewObject','jsFunctionNewVariadic','jsAsyncFunctionNew','jsAsyncFunctionNewVariadic','jsGeneratorFunctionNew','jsGeneratorFunctionNewVariadic','jsGeneratorFunctionNewPrepared','jsAsyncGeneratorFunctionNew','jsAsyncGeneratorFunctionNewPrepared'):
                    fn=functions[op['callee']]
                    def make_function(fn,call_depth):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','function did not return')
                            return outcome.value
                        return callback
                    callback=shared_callback(op['callee']) if _shared_state is not None else make_function(fn,depth)
                    captures=tuple(scope[x] for x in op['captures'])
                    if kind in ('jsAsyncGeneratorFunctionNew','jsAsyncGeneratorFunctionNewPrepared'): scope[op['id']]=heap.js_async_generator_function_new(op['arity'],callback,captures,op['thisMode'],op['name'],prepared=kind=='jsAsyncGeneratorFunctionNewPrepared')
                    elif kind in ('jsGeneratorFunctionNew','jsGeneratorFunctionNewVariadic','jsGeneratorFunctionNewPrepared'): scope[op['id']]=heap.js_generator_function_new(op['arity'],callback,captures,op['thisMode'],op['name'],variadic=kind!='jsGeneratorFunctionNew',prepared=kind=='jsGeneratorFunctionNewPrepared')
                    elif kind in ('jsAsyncFunctionNew','jsAsyncFunctionNewVariadic'): scope[op['id']]=heap.js_async_function_new(op['arity'],callback,captures,op['thisMode'],op['name'],variadic=kind=='jsAsyncFunctionNewVariadic')
                    elif kind in ('jsFunctionNewObject','jsFunctionNewVariadic'): scope[op['id']]=(heap.js_function_new_variadic if kind=='jsFunctionNewVariadic' else heap.js_function_new_object)(op['arity'],callback,captures,op['thisMode'],op['name'],op['constructible'])
                    else: scope[op['id']]=heap.js_function_new(op['arity'],callback,captures,op['thisMode'] if kind=='jsFunctionNewReceiver' else None)
                elif kind=='jsGeneratorBodyNew':
                    fn=functions[op['callee']]
                    def make_generator_body(fn):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','generator body did not return')
                            return outcome.value
                        return callback
                    callback=shared_callback(op['callee']) if _shared_state is not None else make_generator_body(fn)
                    sync_body=op['callee'] in yield_functions;async_body=op['callee'] in async_generator_functions
                    if sync_body and async_body: fail('UNSUPPORTED_FEATURE','mixed generator body suspension')
                    scope[op['id']]=heap.js_generator_body_new(callback,tuple(scope[x] for x in op['captures']),flavor='async' if async_body else 'sync' if sync_body else 'neutral')
                elif kind in ('jsFunctionOwnGet','jsFunctionOwnHas','jsFunctionOwnDelete'):
                    method={'jsFunctionOwnGet':heap.js_function_own_get,'jsFunctionOwnHas':heap.js_function_own_has,'jsFunctionOwnDelete':heap.js_function_own_delete}[kind]
                    scope[op['id']]=method(scope[op['function']],scope[op['key']])
                elif kind=='jsFunctionOwnSet': scope[op['id']]=heap.js_function_own_set(scope[op['function']],scope[op['key']],scope[op['value']])
                elif kind=='jsFunctionOwnDefineData': heap.js_function_own_define_data(scope[op['function']],scope[op['key']],scope[op['value']],op['writable'],op['enumerable'],op['configurable'])
                elif kind=='jsFunctionOwnUpdateAccessor':
                    attrs={mode:scope[op[mode]] for mode in ('getter','setter') if op[mode] is not None}
                    heap.js_function_own_update_accessor(scope[op['function']],scope[op['key']],enumerable=op['enumerable'],configurable=op['configurable'],**attrs)
                elif kind in ('jsCallBuiltin','jsCall'):
                    call=heap.js_call_builtin if kind=='jsCallBuiltin' else heap.js_call
                    scope[op['id']]=call(scope[op['function']],scope[op['receiver']],[scope[x] for x in op['args']])
                elif kind=='jsObjectGetPrototype': scope[op['id']]=heap.js_object_get_prototype(scope[op['object']])
                elif kind=='jsObjectGetIteratorSymbol': scope[op['id']]=heap.js_object_get_iterator_symbol(scope[op['object']])
                elif kind=='jsObjectHasIteratorSymbol': scope[op['id']]=heap.js_object_has_iterator_symbol(scope[op['object']])
                elif kind=='jsObjectHasOwnIteratorSymbol': scope[op['id']]=heap.js_object_has_own_iterator_symbol(scope[op['object']])
                elif kind=='jsObjectDeleteIteratorSymbol': scope[op['id']]=heap.js_object_delete_iterator_symbol(scope[op['object']])
                elif kind=='jsObjectSetIteratorSymbol': heap.js_object_set_iterator_symbol(scope[op['object']],scope[op['value']])
                elif kind=='jsObjectDefineIteratorSymbol': heap.js_object_define_iterator_symbol(scope[op['object']],scope[op['value']])
                elif kind=='jsSymbolNew': scope[op['id']]=heap.js_symbol_new(scope[op['description']])
                elif kind=='jsStandaloneTimezoneRulesBind':
                    if _shared_state is not None: fail('UNSUPPORTED_FEATURE','standalone JavaScript timezone in shared project')
                    heap.js_global_this()
                    if heap._js_timezone_adapter is not None or heap._js_timezone_to_local_adapter is not None or heap._js_timezone_name_adapter is not None: fail('CONFLICT','JavaScript timezone already configured')
                    timezone_fn=functions[op['utcToLocal']]
                    def timezone_rules_callback(value,fn=timezone_fn):
                        if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript timezone frame')
                        heap._check(Type('i64'),value);callback_depth[0]+=1
                        try:
                            if callback_depth[0]>128: fail('RESOURCE_LIMIT','JavaScript timezone callback depth')
                            local={'__types__':value_types,fn['params'][0]['id']:value}
                            outcome=execute(fn['body'],local,max(callback_depth[0],(active_depth[-1] if active_depth else 0)+1))
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','JavaScript timezone function did not return')
                            heap._check(Type('i64'),outcome.value)
                            if abs(outcome.value-value)>=86400000: fail('UNSUPPORTED_FEATURE','JavaScript timezone offset outside supported range')
                            return outcome.value
                        finally: callback_depth[0]-=1
                    heap._js_timezone_to_local_adapter=timezone_rules_callback

                elif kind=='jsStandaloneTimezoneBind':
                    if _shared_state is not None: fail('UNSUPPORTED_FEATURE','standalone JavaScript timezone in shared project')
                    heap.js_global_this()
                    if heap._js_timezone_adapter is not None or heap._js_timezone_to_local_adapter is not None or heap._js_timezone_name_adapter is not None: fail('CONFLICT','JavaScript timezone already configured')
                    offset=op['offsetMinutes']*60000
                    def timezone_callback(fn,delta):
                        def callback(value):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript timezone frame')
                            heap._check(Type('i64'),value);callback_depth[0]+=1
                            try:
                                if callback_depth[0]>128: fail('RESOURCE_LIMIT','JavaScript timezone callback depth')
                                local={'__types__':value_types,fn['params'][0]['id']:value}
                                outcome=execute(fn['body'],local,max(callback_depth[0],(active_depth[-1] if active_depth else 0)+1))
                                if outcome.kind=='throw': raise VMThrow(outcome.value)
                                if outcome.kind!='return': fail('INVALID_PROGRAM','JavaScript timezone function did not return')
                                heap._check(Type('i64'),outcome.value)
                                if outcome.value!=value+delta: fail('UNSUPPORTED_FEATURE','JavaScript timezone fixed offset mismatch')
                                return outcome.value
                            finally: callback_depth[0]-=1
                        return callback
                    heap._js_timezone_adapter=timezone_callback(functions[op['localToUtc']],-offset)
                    heap._js_timezone_to_local_adapter=timezone_callback(functions[op['utcToLocal']],offset)

                elif kind=='jsStandaloneClockBind':
                    if _shared_state is not None: fail('UNSUPPORTED_FEATURE','standalone JavaScript clock in shared project')
                    heap.js_global_this()
                    if heap._js_clock_adapter is not None: fail('CONFLICT','JavaScript clock already configured')
                    clock_fn=functions[op['callee']]
                    def clock_callback(clock_fn=clock_fn):
                        if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript clock frame')
                        callback_depth[0]+=1
                        try:
                            if callback_depth[0]>128: fail('RESOURCE_LIMIT','JavaScript clock callback depth')
                            outcome=execute(clock_fn['body'],{'__types__':value_types},max(callback_depth[0],(active_depth[-1] if active_depth else 0)+1))
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','JavaScript clock function did not return')
                            heap._check(Type('i64'),outcome.value)
                            return outcome.value
                        finally: callback_depth[0]-=1
                    heap._js_clock_adapter=clock_callback
                elif kind=='jsGlobalObject': scope[op['id']]=heap.js_global_this().value
                elif kind=='jsStandaloneRealm':
                    if _shared_state is not None: fail('UNSUPPORTED_FEATURE','standalone JavaScript realm in shared project')
                    scope[op['id']]=heap.js_standalone_realm()
                elif kind=='jsNewTarget': scope[op['id']]=heap.js_new_target()
                elif kind=='jsIntrinsicCallable': scope[op['id']]=heap.js_intrinsic_callable(op['name'])
                elif kind=='jsPrimitivePrototype': scope[op['id']]=heap._js_primitive_prototype(op['category'])
                elif kind=='jsSymbolWellKnown': scope[op['id']]=heap.js_symbol_well_known(op['name'])
                elif kind=='jsSymbolIterator': scope[op['id']]=heap.js_symbol_iterator()
                elif kind=='jsToPropertyKeyValue': scope[op['id']]=heap.js_to_property_key_value(scope[op['value']])
                elif kind=='jsObjectPropertyIsEnumerable': scope[op['id']]=heap.js_object_property_is_enumerable(scope[op['object']],scope[op['key']])
                elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                    obj,key=scope[op['object']],scope[op['key']]
                    scope[op['id']]=heap.js_object_get_property(obj,key) if kind=='jsObjectGetProperty' else heap.js_object_has_property(obj,key,own=kind=='jsObjectHasOwnProperty') if kind in ('jsObjectHasProperty','jsObjectHasOwnProperty') else heap.js_object_delete_property(obj,key)
                elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'): heap.js_object_set_property(scope[op['object']],scope[op['key']],scope[op['value']],define=kind=='jsObjectDefinePropertyData')
                elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                    obj,key=scope[op['object']],scope[op['key']]
                    scope[op['id']]=heap.js_object_get_symbol(obj,key) if kind=='jsObjectGetSymbol' else heap.js_object_has_symbol(obj,key,own=kind=='jsObjectHasOwnSymbol') if kind in ('jsObjectHasSymbol','jsObjectHasOwnSymbol') else heap.js_object_delete_symbol(obj,key)
                elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'): heap.js_object_set_symbol(scope[op['object']],scope[op['key']],scope[op['value']],define=kind=='jsObjectDefineSymbolData')
                elif kind=='jsToObject': scope[op['id']]=heap.js_to_object(scope[op['value']])
                elif kind=='jsPropertyBase': scope[op['id']]=heap.js_property_base(scope[op['value']])
                elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'): scope[op['id']]=(heap.js_primitive_get if kind=='jsPrimitiveGet' else heap.js_primitive_get_receiver)(scope[op['value']],scope[op['key']])
                elif kind=='jsPrimitiveSetReceiver': scope[op['id']]=heap.js_primitive_set_receiver(scope[op['receiver']],scope[op['key']],scope[op['value']])
                elif kind=='jsRequireObject': scope[op['id']]=heap.js_require_object(scope[op['value']])
                elif kind=='jsIteratorFromObject':
                    scope[op['id']]=heap.js_iterator_from_object(scope[op['object']])
                elif kind=='jsObjectNew': scope[op['id']]=heap.js_object_new()
                elif kind=='jsArgumentsMap': heap.js_arguments_map(scope[op['object']],scope[op['key']],scope[op['cell']])
                elif kind=='jsArgumentsMark': heap.js_arguments_mark(scope[op['object']])
                elif kind=='jsArgumentsIterator': scope[op['id']]=heap.js_arguments_iterator()
                elif kind=='jsArgumentsThrower': scope[op['id']]=heap.js_arguments_thrower()
                elif kind=='jsDateConstructor': scope[op['id']]=heap.js_date_constructor()
                elif kind=='jsTemplateObject': scope[op['id']]=heap.js_template_object(op['site'],op['raw'],op['cooked'])
                elif kind=='jsSetFunctionName': heap.js_set_function_name(scope[op['function']],scope[op['key']],op['prefix'])
                elif kind in ('jsGeneratorContinue','jsAsyncGeneratorContinue'):
                    fn=functions[op['callee']]
                    def make_generator_continue_callback(fn):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','generator continuation did not return')
                            return outcome.value
                        return callback
                    callback=shared_callback(op['callee']) if _shared_state is not None else make_generator_continue_callback(fn)
                    heap.js_generator_continue(callback,tuple(scope[x] for x in op['args']))

                elif kind in ('jsGeneratorYield','jsGeneratorYieldStar','jsAsyncGeneratorYield','jsAsyncGeneratorYieldStar'):
                    fn=functions[op['callee']]
                    def make_generator_callback(fn):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','generator continuation did not return')
                            return outcome.value
                        return callback
                    callback=shared_callback(op['callee']) if _shared_state is not None else make_generator_callback(fn)
                    (heap.js_async_generator_yield_star if kind=='jsAsyncGeneratorYieldStar' else heap.js_generator_yield_star if kind=='jsGeneratorYieldStar' else heap.js_generator_yield)(scope[op['value']],callback,tuple(scope[x] for x in op['captures']))
                elif kind=='jsAsyncContinue':
                    fn=functions[op['callee']]
                    def make_continue_callback(fn,call_depth):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','async continuation did not return')
                            return outcome.value
                        return callback
                    callback=shared_callback(op['callee']) if _shared_state is not None else make_continue_callback(fn,0)
                    heap.js_async_continue(callback,tuple(scope[x] for x in op['args']))
                elif kind=='jsAsyncGeneratorAwait':
                    fn=functions[op['callee']]
                    def make_async_generator_await_callback(fn):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','async generator await continuation did not return')
                            return outcome.value
                        return callback
                    callback=shared_callback(op['callee']) if _shared_state is not None else make_async_generator_await_callback(fn)
                    heap.js_async_generator_await_suspend(scope[op['value']],callback,tuple(scope[x] for x in op['captures']))

                elif kind=='jsAsyncAwait':
                    fn=functions[op['callee']]
                    def make_await_callback(fn,call_depth):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','await continuation did not return')
                            return outcome.value
                        return callback
                    callback=shared_callback(op['callee']) if _shared_state is not None else make_await_callback(fn,0)
                    heap.js_async_await(scope[op['value']],callback,tuple(scope[x] for x in op['captures']))
                elif kind=='jsPromiseDrain': scope[op['id']]=heap.js_promise_drain(op['limit'])
                elif kind=='jsMathObject': scope[op['id']]=heap.js_math_object()
                elif kind=='jsRegExpNew': scope[op['id']]=heap.js_regexp_create(Text(tuple(op['pattern'])),op['flags'])
                elif kind=='jsPrivateName': scope[op['id']]=heap.js_private_name()
                elif kind=='jsPrivateAccessorDefine': heap.js_private_accessor_define(scope[op['object']],scope[op['name']],scope[op['getter']],scope[op['setter']])
                elif kind=='jsPrivateDefine': heap.js_private_define(scope[op['object']],scope[op['name']],scope[op['value']],op['kind'])
                elif kind=='jsPrivateGet': scope[op['id']]=heap.js_private_get(scope[op['object']],scope[op['name']])
                elif kind=='jsPrivateSet': heap.js_private_set(scope[op['object']],scope[op['name']],scope[op['value']])
                elif kind=='jsPrivateHas': scope[op['id']]=heap.js_private_has(scope[op['object']],scope[op['name']])
                elif kind=='jsClassNew': scope[op['id']]=heap.js_class_new(scope[op['constructor']],scope[op['base']])
                elif kind=='jsClassThis': scope[op['id']]=heap.js_class_this()
                elif kind=='jsSuperForward': scope[op['id']]=heap.js_super_forward()
                elif kind=='jsSuperPrepare': scope[op['id']]=heap.js_super_prepare()
                elif kind=='jsSuperConstructSpread': scope[op['id']]=heap.js_super_construct_spread(scope[op['constructor']],scope[op['args']])
                elif kind=='jsSuperGet': scope[op['id']]=heap.js_super_get(scope[op['home']],scope[op['receiver']],scope[op['key']])
                elif kind=='jsSuperSet': scope[op['id']]=heap.js_super_set(scope[op['home']],scope[op['receiver']],scope[op['key']],scope[op['value']])
                elif kind=='jsSuperConstruct': scope[op['id']]=heap.js_super_construct([scope[x] for x in op['args']])
                elif kind=='jsConstruct': scope[op['id']]=heap.js_construct(scope[op['function']],[scope[x] for x in op['args']])
                elif kind=='jsDateEnableSetters': scope[op['id']]=heap.js_date_enable_setters()
                elif kind=='jsDateParseExtended': scope[op['id']]=heap.js_date_parse_extended(scope[op['value']])
                elif kind=='jsDateParseIso': scope[op['id']]=heap.js_date_parse_iso(scope[op['value']])
                elif kind=='jsDateSetUTC': scope[op['id']]=heap.js_date_set_utc(scope[op['object']],op['method'],[scope[x] for x in op['args']])
                elif kind=='jsDateNew': scope[op['id']]=heap.js_date_new(scope[op['value']])
                elif kind=='jsArrayNew': scope[op['id']]=heap.js_array_new()
                elif kind=='jsObjectDefaultPrototype': scope[op['id']]=heap.js_object_default_prototype()
                elif kind=='jsObjectGet': scope[op['id']]=heap.js_object_get(scope[op['object']],scope[op['key']])
                elif kind in ('jsObjectHas','jsObjectHasOwn'): scope[op['id']]=heap.js_object_has(scope[op['object']],scope[op['key']],own=kind=='jsObjectHasOwn')
                elif kind=='jsObjectSet': heap.js_object_set(scope[op['object']],scope[op['key']],scope[op['value']])
                elif kind=='jsObjectUpdateGenericDescriptor': heap.js_object_update_generic_descriptor(scope[op['object']],scope[op['key']],op['enumerable'],op['configurable'])
                elif kind=='jsObjectUpdatePropertyDataDescriptor': heap.js_object_update_property_data_descriptor(scope[op['object']],scope[op['key']],scope[op['value']],op['hasValue'],op['writable'],op['enumerable'],op['configurable'])
                elif kind=='jsObjectUpdateDataDescriptor': heap.js_object_update_data_descriptor(scope[op['object']],scope[op['key']],scope[op['value']],op['hasValue'],op['writable'],op['enumerable'],op['configurable'])
                elif kind=='jsObjectDefineDataDescriptor': heap.js_object_define_data_descriptor(scope[op['object']],scope[op['key']],scope[op['value']],op['writable'],op['enumerable'],op['configurable'])
                elif kind=='jsObjectDefineData': heap.js_object_define_data(scope[op['object']],scope[op['key']],scope[op['value']])
                elif kind=='jsObjectDefineForwardAccessor': heap.js_object_define_forward_accessor(scope[op['object']],scope[op['key']],op['mode'],scope[op['field']])
                elif kind=='jsObjectDefineFromDescriptor': heap.js_object_define_from_descriptor(scope[op['object']],scope[op['key']],scope[op['descriptor']])
                elif kind=='jsObjectUpdateAccessorValueDescriptor':
                    attrs={mode:scope[op[mode]] for mode in ('getter','setter') if op[mode] is not None}
                    heap.js_object_update_accessor_value_descriptor(scope[op['object']],scope[op['key']],enumerable=op['enumerable'],configurable=op['configurable'],**attrs)
                elif kind=='jsObjectUpdateAccessorDescriptor':
                    attrs={}
                    for mode in ('getter','setter'):
                        spec=op[mode]
                        if spec is None: continue
                        fn=functions[spec['callee']]
                        def make_descriptor_callback(fn,call_depth):
                            def callback(*args):
                                if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                                local={'__types__':value_types}
                                for param,arg in zip(fn['params'],args): local[param['id']]=arg
                                outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                                if outcome.kind=='throw': raise VMThrow(outcome.value)
                                if outcome.kind!='return': fail('INVALID_PROGRAM','accessor did not return')
                                return outcome.value
                            return callback
                        callback=shared_callback(spec['callee']) if _shared_state is not None else make_descriptor_callback(fn,depth)
                        attrs[mode]=JSReceiverCallableAccessor(callback,tuple(scope[x] for x in spec['captures']),spec['thisMode'])
                    heap.js_object_update_accessor_descriptor(scope[op['object']],scope[op['key']],enumerable=op['enumerable'],configurable=op['configurable'],**attrs)
                elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor','jsObjectDefineReceiverAccessor','jsObjectDefineReceiverPropertyAccessor'):
                    fn=functions[op['callee']]
                    def make_accessor(fn,call_depth):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','accessor did not return')
                            return outcome.value
                        return callback
                    callback=shared_callback(op['callee']) if _shared_state is not None else make_accessor(fn,depth)
                    if kind=='jsObjectDefineReceiverPropertyAccessor': heap.js_object_define_receiver_property_accessor(scope[op['object']],scope[op['key']],op['mode'],callback,tuple(scope[x] for x in op['captures']),op['thisMode'])
                    elif kind=='jsObjectDefineReceiverAccessor': heap.js_object_define_receiver_accessor(scope[op['object']],scope[op['key']],op['mode'],callback,tuple(scope[x] for x in op['captures']),op['thisMode'])
                    elif kind=='jsObjectDefineCallableIteratorAccessor': heap.js_object_define_callable_iterator_accessor(scope[op['object']],op['mode'],callback,tuple(scope[x] for x in op['captures']))
                    elif kind=='jsObjectDefineCallableSymbolAccessor': heap.js_object_define_callable_symbol_accessor(scope[op['object']],scope[op['key']],op['mode'],callback,tuple(scope[x] for x in op['captures']))
                    elif kind=='jsObjectDefineCallablePropertyAccessor': heap.js_object_define_callable_property_accessor(scope[op['object']],scope[op['key']],op['mode'],callback,tuple(scope[x] for x in op['captures']))
                    else: heap.js_object_define_callable_accessor(scope[op['object']],scope[op['key']],op['mode'],callback,tuple(scope[x] for x in op['captures']))
                elif kind=='jsObjectGetPropertyReceiver': scope[op['id']]=heap.js_object_get_property_receiver(scope[op['object']],scope[op['key']],scope[op['receiver']])
                elif kind=='jsObjectSetPropertyReceiver': scope[op['id']]=heap.js_object_set_property_receiver(scope[op['object']],scope[op['key']],scope[op['value']],scope[op['receiver']])
                elif kind=='jsObjectGetReceiver': scope[op['id']]=heap.js_object_get_receiver(scope[op['object']],scope[op['key']],scope[op['receiver']])
                elif kind=='jsObjectSetReceiver': scope[op['id']]=heap.js_object_set_receiver(scope[op['object']],scope[op['key']],scope[op['value']],scope[op['receiver']])
                elif kind=='jsObjectDelete': scope[op['id']]=heap.js_object_delete(scope[op['object']],scope[op['key']])
                elif kind=='jsObjectSetPrototype': heap.js_object_set_prototype(scope[op['object']],scope[op['prototype']])
                elif kind=='jsObjectSetLiteralPrototype': heap.js_object_set_literal_prototype(scope[op['object']],scope[op['prototype']])
                elif kind=='jsAsyncIteratorOpen': scope[op['id']]=heap.js_async_iterator_open(scope[op['value']])
                elif kind=='jsAsyncIteratorNext': scope[op['id']]=heap.js_async_iterator_next(scope[op['iterator']])
                elif kind=='jsAsyncIteratorUnpack': scope[op['id']],scope[op['done']]=heap.js_async_iterator_unpack(scope[op['iterator']],scope[op['result']])
                elif kind=='jsAsyncIteratorMarkDone': heap.js_async_iterator_mark_done(scope[op['iterator']])
                elif kind=='jsAsyncIteratorClose': scope[op['id']],scope[op['present']]=heap.js_async_iterator_close(scope[op['iterator']])
                elif kind=='jsAsyncIteratorCloseValidate': heap.js_async_iterator_close_validate(scope[op['value']])

                elif kind=='jsIteratorNewUser':
                    def make_iterator(fn,call_depth):
                        def callback(*args):
                            if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript callback frame')
                            local={'__types__':value_types}
                            for param,arg in zip(fn['params'],args): local[param['id']]=arg
                            outcome=execute(fn['body'],local,(active_depth[-1] if active_depth else 0)+1)
                            if outcome.kind=='throw': raise VMThrow(outcome.value)
                            if outcome.kind!='return': fail('INVALID_PROGRAM','iterator function did not return')
                            return outcome.value
                        return callback
                    if _shared_state is not None:
                        next_fn=shared_callback(op['nextFunction']);close_fn=shared_callback(op['closeFunction']) if op['closeFunction'] is not None else None
                    else:
                        next_fn=make_iterator(functions[op['nextFunction']],depth);close_fn=make_iterator(functions[op['closeFunction']],depth) if op['closeFunction'] is not None else None
                    scope[op['id']]=heap.js_user_iterator_new(scope[op['receiver']],next_fn,close_fn,tuple(scope[x] for x in op['captures']))
                elif kind in ('jsObjectKeys','jsObjectOwnStringKeys','jsObjectSymbolKeys'): scope[op['id']]=heap.js_symbol_keys_iterator(scope[op['object']]) if kind=='jsObjectSymbolKeys' else heap.js_keys_iterator(scope[op['object']],all_keys=kind=='jsObjectOwnStringKeys')
                elif kind=='jsIteratorNext': scope[op['id']]=heap.js_iterator_next(scope[op['iterator']])
                elif kind=='jsIteratorDone': scope[op['id']]=heap.js_iterator_done(scope[op['iterator']])
                elif kind=='jsIteratorClose': heap.js_iterator_close(scope[op['iterator']])
                elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                    value=scope[op['value']];matches=value.type.kind=='ref' and value.value is not None and heap.is_subclass(heap.object_class(value.value),op['type'].nominal)
                    if kind=='dynamicRefIs': scope[op['id']]=matches
                    elif matches: scope[op['id']]=value.value
                    else: raise VMThrow('python.TypeError')
                elif kind=='dynamicIs': scope[op['id']]=scope[op['value']].type==op['type']
                elif kind=='dynamicUnbox':
                    value=scope[op['value']]
                    if value.type!=op['type']: raise VMThrow('python.TypeError')
                    scope[op['id']]=value.value
                elif kind=='dictNew': scope[op['id']]=heap.allocate_dict(op['element'])
                elif kind=='dictLength': scope[op['id']]=heap.dict_length(scope[op['dict']])
                elif kind=='dictKeyAt': scope[op['id']]=heap.dict_key_at(scope[op['dict']],scope[op['index']])
                elif kind=='dictContains': scope[op['id']]=heap.dict_contains(scope[op['dict']],scope[op['key']])
                elif kind=='dictGet': scope[op['id']]=heap.dict_get(scope[op['dict']],scope[op['key']])
                elif kind=='dictSet': heap.dict_set(scope[op['dict']],scope[op['key']],scope[op['value']])
                elif kind=='dictDelete': heap.dict_delete(scope[op['dict']],scope[op['key']])
                elif kind=='addressFromArray': scope[op['id']]=heap.address_array(scope[op['array']],scope[op['index']])
                elif kind=='addressFromField': scope[op['id']]=heap.address_field(scope[op['object']],op['field'])
                elif kind=='addressAdd': scope[op['id']]=heap.address_add(scope[op['address']],scope[op['delta']])
                elif kind=='addressLoad': scope[op['id']]=heap.address_load(scope[op['address']])
                elif kind=='addressStore': heap.address_store(scope[op['address']],scope[op['value']])
                elif kind in ('addressEq','addressLt','addressDiff'): scope[op['id']]=heap.address_compare(scope[op['left']],scope[op['right']],{'addressEq':'eq','addressLt':'lt','addressDiff':'diff'}[kind])
                elif kind=='addressInvalidate': heap.address_invalidate(scope[op['base']])
                elif kind=='arrayNew': scope[op['id']]=heap.allocate_array(op['element'],scope[op['length']])
                elif kind=='arrayLength': scope[op['id']]=heap.array_length(scope[op['array']])
                elif kind=='arrayLoad': scope[op['id']]=heap.array_load(scope[op['array']],scope[op['index']])
                elif kind=='arrayStore': heap.array_store(scope[op['array']],scope[op['index']],scope[op['value']])
                elif kind=='arrayAppend': heap.array_append(scope[op['array']],scope[op['value']])
                elif kind=='arrayPop': heap.array_pop(scope[op['array']])
                elif kind=='alloc': scope[op['id']]=heap.allocate(op['class'],{k:scope[v] for k,v in op['fields'].items()})
                elif kind=='load': scope[op['id']]=heap.load(scope[op['object']],op['field'])
                elif kind=='store': heap.store(scope[op['object']],op['field'],scope[op['value']])
                elif kind=='stateScope':
                    local=dict(scope);slots=dict(scope.get('__slots__',{}))
                    for item in op['slots']: slots[item['id']]=_StateCell(scope[item['initial']])
                    local['__slots__']=slots;outcome=execute(op['body'],local,depth+1)
                    if outcome.kind!='normal': return outcome
                elif kind=='stateGet': scope[op['id']]=scope['__slots__'][op['slot']].value
                elif kind=='stateSet': scope['__slots__'][op['slot']].value=scope[op['value']]
                elif kind=='cfgJump':
                    args=[scope[x] for x in op['args']]
                    for item in op.get('slotArgs',[]): args[item['index']]=_StateRef(scope['__slots__'][item['slot']])
                    return _CfgJump(op['target'],args)
                elif kind=='throw': return Completion.throwing(op['type'])
                elif kind=='returnUnit': return Completion.returning()
                elif kind=='return': return Completion.returning(scope[op['value']])
                elif kind in ('cfg','cfgUnit'):
                    blocks={block['id']:block for block in op['blocks']};current=op['entry'];args=[scope[x] for x in op['args']]
                    while True:
                        if remaining<=0: fail('RESOURCE_LIMIT','step limit')
                        remaining-=1;block=blocks[current];local=dict(scope)
                        for param,value in zip(block['params'],args): local[param['id']]=value
                        outcome=execute(block['body'],local,depth+1)
                        if isinstance(outcome,_CfgJump):
                            if outcome.target not in blocks: return outcome
                            current=outcome.target;args=[x.cell.value if isinstance(x,_StateRef) else x for x in outcome.args];continue
                        if outcome.kind!='normal': return outcome
                        term=block['term']
                        if term['kind']=='yield': scope[op['id']]=local[term['value']];break
                        if term['kind']=='yieldUnit': break
                        if term['kind']=='jump': current=term['target'];args=[local[x] for x in term['args']]
                        else:
                            yes=local[term['condition']];current=term['trueTarget'] if yes else term['falseTarget'];args=[local[x] for x in (term['trueArgs'] if yes else term['falseArgs'])]
                elif kind=='loop':
                    state_values=[scope[item['initial']] for item in op['state']]
                    while True:
                        if remaining<=0: fail('RESOURCE_LIMIT','step limit')
                        remaining-=1;local=dict(scope)
                        for item,value in zip(op['state'],state_values): local[item['id']]=value
                        outcome=execute(op['condition'],local,depth+1)
                        if outcome.kind!='normal': return outcome
                        if not local[op['test']]: break
                        outcome=execute(op['body'],local,depth+1)
                        if outcome.kind!='normal': return outcome
                        state_values=[local[key] for key in op['next']]
                    for item,value in zip(op['state'],state_values): scope[item['result']]=value
                elif kind=='if':
                    branch=execute(op['then'] if scope[op['condition']] else op['else'],dict(scope),depth+1)
                    if branch.kind!='normal': return branch
                elif kind=='jsIteratorGuard':
                    pending=execute(op['body'],dict(scope),depth+1)
                    should_close=pending.kind in ('throw','return') or pending.kind=='jump' and pending.target!=op['continueTarget']
                    if should_close and not heap.js_iterator_done(scope[op['iterator']]):
                        try: heap.js_iterator_close(scope[op['iterator']])
                        except VMThrow as error:
                            if pending.kind!='throw': pending=Completion.throwing(error.exception_value or error.type_name)
                    if pending.kind!='normal': return pending
                elif kind=='jsIteratorGuardThrow':
                    pending=execute(op['body'],dict(scope),depth+1)
                    if pending.kind=='throw' and not heap.js_iterator_done(scope[op['iterator']]):
                        try: heap.js_iterator_close(scope[op['iterator']])
                        except VMThrow: pass
                    if pending.kind!='normal': return pending
                elif kind=='jsTry':
                    pending=execute(op['body'],dict(scope),depth+1)
                    thrown_type=pending.value.type_name if isinstance(pending.value,ExceptionValue) else pending.value
                    missing_js_error=pending.kind=='throw' and isinstance(thrown_type,str) and thrown_type.startswith('javascript.')
                    if missing_js_error: pending=Completion.throwing(heap.js_error_from_throw(pending.value))
                    if pending.kind=='throw' and isinstance(pending.value,DynamicValue):
                        local=dict(scope);local[op['catchId']]=pending.value
                        pending=execute(op['catch'],local,depth+1)
                    final=execute(op['finally'],dict(scope),depth+1)
                    if final.kind!='normal': return final
                    if pending.kind!='normal': return pending
                elif kind=='try':
                    pending=execute(op['body'],dict(scope),depth+1)
                    if pending.kind=='throw' and not isinstance(pending.value,DynamicValue):
                        for name,body,polymorphic,bind in handler_items(op['handlers']):
                            if exception_matches(pending.value,name) if polymorphic else (pending.value.type_name if isinstance(pending.value,ExceptionValue) else pending.value)==name:
                                local=dict(scope)
                                if bind is not None:
                                    if not isinstance(pending.value,ExceptionValue): fail('UNSUPPORTED_FEATURE','exception payload unavailable')
                                    local[bind]=pending.value
                                pending=execute(body,local,depth+1);break
                    final=execute(op['finally'],dict(scope),depth+1)
                    if final.kind!='normal': return final
                    if pending.kind!='normal': return pending
            except VMThrow as error: return Completion.throwing(error.exception_value or error.type_name)
        return Completion.normal()
    def dispatch_shared(origin_functions,origin_classes,origin_parents,fid,args):
        if origin_functions!=functions or origin_classes!=classes or origin_parents!=parents or fid not in functions: fail('UNSUPPORTED_FEATURE','shared JavaScript callback function graph mismatch')
        fn=functions[fid]
        if len(args)!=len(fn['params']): fail('INVALID_PROGRAM','shared JavaScript callback arguments')
        callback_depth[0]+=1
        try:
            if callback_depth[0]>128: fail('RESOURCE_LIMIT','shared callback depth')
            local={'__types__':value_types}
            for param,arg in zip(fn['params'],args): local[param['id']]=arg
            outcome=execute(fn['body'],local,max(callback_depth[0],(active_depth[-1] if active_depth else 0)+1))
            if outcome.kind=='throw': raise VMThrow(outcome.value)
            if outcome.kind!='return': fail('INVALID_PROGRAM','shared JavaScript callback did not return')
            return outcome.value
        finally: callback_depth[0]-=1
    if _shared_state is not None: _shared_state._used=True
    previous_active=heap._js_callable_active;previous_dispatch=heap._js_shared_dispatch
    heap._js_callable_active=True
    if _shared_state is not None: heap._js_shared_dispatch=dispatch_shared
    try:
        try: result=execute(instructions,{'__types__':value_types})
        except RecursionError: fail('RESOURCE_LIMIT','call or region depth')
    finally: heap._js_callable_active=previous_active;heap._js_shared_dispatch=previous_dispatch
    return (result,heap.events(),heap) if return_heap else (result,heap.events())
