"""Direct experimental P 0.2 region lowering to Python with explicit runtime."""
from .codec import fail
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type

def emit_python(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False):
    if type(_owned_aggregate) is not bool or _owned_aggregate and global_manifest is None: fail('INVALID_FORMAT','owned aggregate emission')
    if effect_manifest is not None:
        from .effects_v02 import validate_effect_manifest
        from .codec import canonical, parse
        validate_effect_manifest(program,effect_manifest)
        effect_manifest=parse(canonical(effect_manifest))
    if global_manifest is not None:
        from .shared_project_v02 import validate_global_manifest
        from .codec import canonical, parse
        validate_global_manifest(program,global_manifest,allow_constraints=True,allow_unsigned=True,allow_unsigned_slice=True,allow_binary32=True)
        global_manifest=parse(canonical(global_manifest))
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_scalar_handles=global_manifest is not None,allow_object_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_nested_handles=global_manifest is not None,allow_dynamic_ref=True,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind in ('ref','array','address') for op in instructions): fail('UNSUPPORTED_FEATURE','object and array inputs require project-owned handles')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    inputs=[op for op in instructions if op['op']=='input'];input_positions={op['id']:i for i,op in enumerate(inputs)}
    def v(key): return '_v'+key
    pending=[instructions];has_cfg_jump=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op')=='cfgJump': has_cfg_jump=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    lines=['from language_core.values_v02 import Heap, Text, UnicodeText, ByteString, Float64, DynamicValue, ExceptionValue, Type, VMThrow, JSReceiverCallableAccessor, bounded_bigint, Completion, exception_matches, f64_ieee_div, f64_ieee_rem, f64_round_f32, js_to_int32', '', 'def _wrap(x, bits):', '    return (x + (1 << (bits - 1))) % (1 << bits) - (1 << (bits - 1))', '', 'def _text(value):', '    if value is None:', '        raise VMThrow("java.lang.NullPointerException")', '    return value', '', 'def _div(a, b, bits):', '    if b == 0:', '        raise VMThrow("java.lang.ArithmeticException")', '    q = abs(a) // abs(b)', '    return _wrap(-q if (a < 0) != (b < 0) else q, bits)', '', 'def _execute(_heap'+''.join(', _in'+str(i) for i in range(len(inputs)))+'):']
    if has_cfg_jump: lines[-1:-1]=['class _CfgJump(BaseException):', '    def __init__(self, target, args): self.target, self.args_ = target, args', 'class _StateRef:', '    def __init__(self, cell): self.cell = cell', '']
    lines[-1:-1]=['def _fop(a, b, kind):', '    a, b = a.to_float(), b.to_float()', '    if kind == "f64Div" and b == 0.0: raise VMThrow("python.ZeroDivisionError")', '    if kind == "f64DivIEEE": return f64_ieee_div(a, b)', '    if kind == "f64RemIEEE": return f64_ieee_rem(a, b)', '    value = a+b if kind == "f64Add" else a-b if kind == "f64Sub" else a*b if kind == "f64Mul" else a/b if kind == "f64Div" else a==b if kind == "f64Eq" else a<b if kind == "f64Lt" else a<=b if kind == "f64Le" else a>b if kind == "f64Gt" else a>=b', '    return Float64.from_float(value) if kind in ("f64Add","f64Sub","f64Mul","f64Div") else value', '', 'def _big_div(a, b, kind):', '    if b == 0: raise VMThrow("python.ZeroDivisionError")', '    return bounded_bigint(a // b if kind == "floorDiv" else a % b)', '']
    if effect_manifest is not None: lines.insert(1, 'from language_core.effects_v02 import bind_effects')
    if global_manifest is not None: lines.insert(1, 'from language_core.shared_project_v02 import validate_project_state');lines.insert(1, 'from language_core.codec import fail')
    extra=(', _effects' if effect_manifest is not None else '')+(', _state' if global_manifest is not None else '')
    if extra: lines[-1] = lines[-1][:-2] + extra + '):'
    slot_types={}
    def callback(fid):
        if global_manifest is None: return 'lambda *args, _fn=_f'+fid+': _fn(*args).value'
        return 'lambda *args, _heap=_heap, _origin=_graph, _fid='+repr(fid)+': _heap._js_shared_dispatch(*_origin, _fid, args)'
    guard_counter=[0]
    def emit(region,scope,indent):
        if not region: lines.append(indent+'pass');return
        for op in region:
            kind=op['op'];prefix=indent
            if kind=='input': scope[op['id']]=op['type'];lines.append(prefix+v(op['id'])+' = _in'+str(input_positions[op['id']]))
            elif kind=='function': continue
            elif kind=='virtualCall':
                first=next(iter(op['candidates'].values()));scope[op['id']]=functions[first]['returns'];choices='{'+', '.join(repr(name)+': _f'+callee for name,callee in sorted(op['candidates'].items()))+'}'
                lines.append(prefix+v(op['id'])+' = '+choices+'[_heap.object_class('+v(op['receiver'])+')]('+', '.join([v(op['receiver'])]+[v(x) for x in op['args']])+').value')
            elif kind=='call':
                scope[op['id']]=functions[op['callee']]['returns'];lines.append(prefix+v(op['id'])+' = _f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+').value')
            elif kind=='callUnit': lines.append(prefix+'_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')')
            elif kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                scope[op['id']]=op['type'];lines.append(prefix+v(op['id'])+' = _state.read('+repr(op['name'])+', '+repr(op['type'])+', _internal=True)')
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                lines.append(prefix+'_state.write('+repr(op['name'])+', '+repr(op['type'])+', '+v(op['value'])+', _internal=True)')
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                scope[op['id']]=op['type'];lines.append(prefix+v(op['id'])+' = _effects['+repr(op['symbol'])+']('+', '.join(v(x) for x in op['args'])+')')
                lines.append(prefix+'_heap._check('+repr(op['type'])+', '+v(op['id'])+')')
            elif kind=='const': scope[op['id']]=op['type']; lines.append(prefix+v(op['id'])+' = '+repr(op['value']))
            elif kind=='text': scope[op['id']]=Type('text');lines.append(prefix+v(op['id'])+' = Text('+repr(tuple(op['units']))+')')
            elif kind=='not': scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = not '+v(op['value']))
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                left=v(op['left']);right=v(op['right']);t=scope[op['left']]
                if kind=='eq': expr=left+' == '+right;out=Type('bool')
                elif kind=='lt': expr=left+' < '+right;out=Type('bool')
                elif kind=='div': expr='_div('+left+', '+right+', '+t.kind[1:]+')';out=t
                elif kind in ('floorDiv','mod'): expr='_big_div('+left+', '+right+', '+repr(kind)+')';out=t
                elif t.kind=='bigint': expr='bounded_bigint('+left+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+right+')';out=t
                else: expr='_wrap('+left+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+right+', '+t.kind[1:]+')';out=t
                scope[op['id']]=out;lines.append(prefix+v(op['id'])+' = '+expr)
            elif kind=='f64': scope[op['id']]=Type('f64');lines.append(prefix+v(op['id'])+' = Float64('+str(int(op['bits'],16))+')')
            elif kind=='i32ToF64': scope[op['id']]=Type('f64');lines.append(prefix+v(op['id'])+' = Float64.from_float(float('+v(op['value'])+'))')
            elif kind=='f64RoundF32': scope[op['id']]=Type('f64');lines.append(prefix+v(op['id'])+' = f64_round_f32('+v(op['value'])+')')
            elif kind=='f64Neg': scope[op['id']]=Type('f64');lines.append(prefix+v(op['id'])+' = Float64('+v(op['value'])+'.bits ^ (1 << 63))')
            elif kind=='jsToInt32': scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = js_to_int32('+v(op['value'])+')')
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64DivIEEE','f64RemIEEE','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                scope[op['id']]=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');lines.append(prefix+v(op['id'])+' = _fop('+v(op['left'])+', '+v(op['right'])+', '+repr(kind)+')')
            elif kind=='bigintToIndex':
                scope[op['id']]=Type('i32');lines.append(prefix+'if '+v(op['value'])+' < -(1 << 31) or '+v(op['value'])+' >= (1 << 31): raise VMThrow("python.IndexError")');lines.append(prefix+v(op['id'])+' = '+v(op['value']))
            elif kind=='i64ToI32': scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = _wrap('+v(op['value'])+', 32)')
            elif kind=='i32ToI64': scope[op['id']]=Type('i64');lines.append(prefix+v(op['id'])+' = '+v(op['value']))
            elif kind=='i32ToBigint': scope[op['id']]=Type('bigint');lines.append(prefix+v(op['id'])+' = '+v(op['value']))
            elif kind=='unicodeAtBig': scope[op['id']]=Type('unicode');lines.append(prefix+v(op['id'])+' = '+v(op['text'])+'.at('+v(op['index'])+')')
            elif kind=='bytes': scope[op['id']]=Type('bytes');lines.append(prefix+v(op['id'])+' = ByteString('+repr(tuple(op['units']))+')')
            elif kind=='bytesConcat': scope[op['id']]=Type('bytes');lines.append(prefix+v(op['id'])+' = '+v(op['left'])+'.concat('+v(op['right'])+')')
            elif kind=='bytesLength': scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = len('+v(op['text'])+'.units)')
            elif kind=='bytesToUnicode': scope[op['id']]=Type('unicode');lines.append(prefix+v(op['id'])+' = UnicodeText('+v(op['text'])+'.units)')
            elif kind=='unicode': scope[op['id']]=Type('unicode');lines.append(prefix+v(op['id'])+' = UnicodeText('+repr(tuple(op['points']))+')')
            elif kind=='unicodeConcat': scope[op['id']]=Type('unicode');lines.append(prefix+v(op['id'])+' = '+v(op['left'])+'.concat('+v(op['right'])+')')
            elif kind=='unicodeLength': scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = len('+v(op['text'])+'.points)')
            elif kind=='unicodeAt': scope[op['id']]=Type('unicode');lines.append(prefix+v(op['id'])+' = '+v(op['text'])+'.at('+v(op['index'])+')')
            elif kind=='unicodeEquals': scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = '+v(op['left'])+' == '+v(op['right']))
            elif kind=='textOrElse': scope[op['id']]=Type('text');lines.append(prefix+v(op['id'])+' = '+v(op['fallback'])+' if '+v(op['text'])+' is None else '+v(op['text']))
            elif kind=='textEquals': scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = _text('+v(op['left'])+') == '+v(op['right']))
            elif kind=='concat': scope[op['id']]=Type('text');lines.append(prefix+v(op['id'])+' = '+v(op['left'])+'.concat('+v(op['right'])+')')
            elif kind=='length': scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = len(_text('+v(op['text'])+').units)')
            elif kind=='codePointLength': scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = _text('+v(op['text'])+').codepoint_length()')
            elif kind=='codePointAt': scope[op['id']]=Type('text');lines.append(prefix+v(op['id'])+' = _text('+v(op['text'])+').codepoint_at('+v(op['index'])+')')
            elif kind=='charAt': scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = _text('+v(op['text'])+').char_at('+v(op['index'])+')')
            elif kind=='textUnitAt': scope[op['id']]=Type('text');lines.append(prefix+v(op['id'])+' = Text((_text('+v(op['text'])+').char_at('+v(op['index'])+'),))')
            elif kind=='exceptionNew':
                scope[op['id']]=Type('exception');lines.append(prefix+v(op['id'])+' = ExceptionValue('+repr(op['name'])+', '+repr(tuple(op['ancestors']))+', '+v(op['message'])+')')
            elif kind=='exceptionMessage': scope[op['id']]=Type('unicode');lines.append(prefix+v(op['id'])+' = '+v(op['value'])+'.message')
            elif kind=='exceptionIs': scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = exception_matches('+v(op['value'])+', '+repr(op['name'])+')')
            elif kind=='throwValue': lines.append(prefix+'raise VMThrow('+v(op['value'])+')')
            elif kind=='dynamicBox':
                scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = DynamicValue('+repr(scope[op['value']])+', '+v(op['value'])+')')
            elif kind in ('jsUndefined','jsNull'):
                scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = DynamicValue(Type('+repr('jsundefined' if kind=='jsUndefined' else 'jsnull')+'), None)')
            elif kind=='jsToNumber': scope[op['id']]=Type('f64');lines.append(prefix+v(op['id'])+' = _heap.js_to_number('+v(op['value'])+')')
            elif kind=='jsToNumeric': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_to_numeric('+v(op['value'])+')')
            elif kind=='jsToPrimitive': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_to_primitive('+v(op['value'])+')')
            elif kind=='jsToPrimitiveHint': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_to_primitive('+v(op['value'])+', '+repr(op['hint'])+')')
            elif kind=='jsOrdinaryToPrimitive': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_ordinary_to_primitive('+v(op['value'])+', '+repr(op['hint'])+')')
            elif kind=='jsPrimitiveToString': scope[op['id']]=Type('text');lines.append(prefix+v(op['id'])+' = _heap.js_primitive_to_string('+v(op['value'])+')')
            elif kind=='jsRelational': scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = _heap.js_relational('+v(op['left'])+', '+v(op['right'])+', '+repr(op['operator'])+')')
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsAbstractEqual','jsInstanceOf','jsToPropertyKey'):
                scope[op['id']]=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');method={'jsTruthy':'js_truthy','jsTypeof':'js_typeof','jsStrictEqual':'js_strict_equal','jsAbstractEqual':'js_abstract_equal','jsInstanceOf':'js_instanceof','jsToPropertyKey':'js_to_property_key'}[kind];arguments=(v(op['left'])+', '+v(op['right'])) if kind in ('jsStrictEqual','jsAbstractEqual','jsInstanceOf') else v(op['value'])
                lines.append(prefix+v(op['id'])+' = _heap.'+method+'('+arguments+')')
            elif kind in ('jsFunctionNew','jsFunctionNewReceiver','jsFunctionNewObject','jsFunctionNewVariadic'):
                scope[op['id']]=Type('dynamic');captures='('+', '.join(v(x) for x in op['captures'])+(',' if len(op['captures'])==1 else '')+')'
                if kind in ('jsFunctionNewObject','jsFunctionNewVariadic'):
                    lines.append(prefix+v(op['id'])+' = _heap.'+('js_function_new_variadic' if kind=='jsFunctionNewVariadic' else 'js_function_new_object')+'('+str(op['arity'])+', '+callback(op['callee'])+', '+captures+', '+repr(op['thisMode'])+', '+repr(op['name'])+', '+repr(op['constructible'])+')')
                else:
                    lines.append(prefix+v(op['id'])+' = _heap.js_function_new('+str(op['arity'])+', '+callback(op['callee'])+', '+captures+(', '+repr(op['thisMode']) if kind=='jsFunctionNewReceiver' else '')+')')
            elif kind in ('jsFunctionOwnGet','jsFunctionOwnHas','jsFunctionOwnDelete'):
                scope[op['id']]=Type('dynamic' if kind=='jsFunctionOwnGet' else 'bool');method={'jsFunctionOwnGet':'js_function_own_get','jsFunctionOwnHas':'js_function_own_has','jsFunctionOwnDelete':'js_function_own_delete'}[kind];lines.append(prefix+v(op['id'])+' = _heap.'+method+'('+v(op['function'])+', '+v(op['key'])+')')
            elif kind=='jsFunctionOwnSet': scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = _heap.js_function_own_set('+v(op['function'])+', '+v(op['key'])+', '+v(op['value'])+')')
            elif kind=='jsFunctionOwnDefineData': lines.append(prefix+'_heap.js_function_own_define_data('+v(op['function'])+', '+v(op['key'])+', '+v(op['value'])+', '+', '.join(repr(op[x]) for x in ('writable','enumerable','configurable'))+')')
            elif kind=='jsFunctionOwnUpdateAccessor':
                attrs=[mode+'='+v(op[mode]) for mode in ('getter','setter') if op[mode] is not None]
                lines.append(prefix+'_heap.js_function_own_update_accessor('+v(op['function'])+', '+v(op['key'])+', enumerable='+repr(op['enumerable'])+', configurable='+repr(op['configurable'])+', '+', '.join(attrs)+')')
            elif kind=='jsSymbolNew':
                scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_symbol_new('+v(op['description'])+')')
            elif kind=='jsGlobalObject': scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_global_this().value')
            elif kind=='jsNewTarget': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_new_target()')
            elif kind=='jsIntrinsicCallable': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_intrinsic_callable('+repr(op['name'])+')')
            elif kind=='jsPrimitivePrototype': scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap._js_primitive_prototype('+repr(op['category'])+')')
            elif kind=='jsSymbolWellKnown': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_symbol_well_known('+repr(op['name'])+')')
            elif kind=='jsSymbolIterator':
                scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_symbol_iterator()')
            elif kind=='jsToPropertyKeyValue':
                scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_to_property_key_value('+v(op['value'])+')')
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                scope[op['id']]=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'js_object_get_property','jsObjectHasProperty':'js_object_has_property','jsObjectHasOwnProperty':'js_object_has_property','jsObjectDeleteProperty':'js_object_delete_property'}[kind]
                lines.append(prefix+v(op['id'])+' = _heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', own=True' if kind=='jsObjectHasOwnProperty' else '')+')')
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                lines.append(prefix+'_heap.js_object_set_property('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', define=True' if kind=='jsObjectDefinePropertyData' else '')+')')
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                scope[op['id']]=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'js_object_get_symbol','jsObjectHasSymbol':'js_object_has_symbol','jsObjectHasOwnSymbol':'js_object_has_symbol','jsObjectDeleteSymbol':'js_object_delete_symbol'}[kind]
                lines.append(prefix+v(op['id'])+' = _heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', own=True' if kind=='jsObjectHasOwnSymbol' else '')+')')
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                lines.append(prefix+'_heap.js_object_set_symbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', define=True' if kind=='jsObjectDefineSymbolData' else '')+')')
            elif kind in ('jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                captures='('+', '.join(v(x) for x in op['captures'])+(',' if len(op['captures'])==1 else '')+')'
                method='js_object_define_callable_symbol_accessor' if kind=='jsObjectDefineCallableSymbolAccessor' else 'js_object_define_callable_property_accessor'
                lines.append(prefix+'_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+', '+repr(op['mode'])+', '+callback(op['callee'])+', '+captures+')')
            elif kind in ('jsCallBuiltin','jsCall'):
                scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.'+('js_call_builtin' if kind=='jsCallBuiltin' else 'js_call')+'('+v(op['function'])+', '+v(op['receiver'])+', ['+', '.join(v(x) for x in op['args'])+'])')
            elif kind=='jsObjectGetPrototype': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_object_get_prototype('+v(op['object'])+')')
            elif kind=='jsDateConstructor': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_date_constructor()')
            elif kind=='jsConstruct': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_construct('+v(op['function'])+', ['+', '.join(v(x) for x in op['args'])+'])')
            elif kind=='jsDateEnableSetters': scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_date_enable_setters()')
            elif kind=='jsDateParseExtended': scope[op['id']]=Type('f64');lines.append(prefix+v(op['id'])+' = _heap.js_date_parse_extended('+v(op['value'])+')')
            elif kind=='jsDateParseIso': scope[op['id']]=Type('f64');lines.append(prefix+v(op['id'])+' = _heap.js_date_parse_iso('+v(op['value'])+')')
            elif kind=='jsDateSetUTC': scope[op['id']]=Type('f64');lines.append(prefix+v(op['id'])+' = _heap.js_date_set_utc('+v(op['object'])+', '+repr(op['method'])+', ['+', '.join(v(x) for x in op['args'])+'])')
            elif kind=='jsDateNew': scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_date_new('+v(op['value'])+')')
            elif kind=='jsObjectNew':
                scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_object_new()')
            elif kind=='jsArgumentsMap': lines.append(prefix+'_heap.js_arguments_map('+v(op['object'])+', '+v(op['key'])+', '+v(op['cell'])+')')
            elif kind=='jsArgumentsMark': lines.append(prefix+'_heap.js_arguments_mark('+v(op['object'])+')')
            elif kind=='jsArgumentsIterator': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_arguments_iterator()')
            elif kind=='jsArgumentsThrower': scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_arguments_thrower()')
            elif kind=='jsArrayNew':
                scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_array_new()')
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                scope[op['id']]=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');method={'jsObjectGetIteratorSymbol':'js_object_get_iterator_symbol','jsObjectHasIteratorSymbol':'js_object_has_iterator_symbol','jsObjectHasOwnIteratorSymbol':'js_object_has_own_iterator_symbol','jsObjectDeleteIteratorSymbol':'js_object_delete_iterator_symbol'}[kind];lines.append(prefix+v(op['id'])+' = _heap.'+method+'('+v(op['object'])+')')
            elif kind=='jsObjectSetIteratorSymbol': lines.append(prefix+'_heap.js_object_set_iterator_symbol('+v(op['object'])+', '+v(op['value'])+')')
            elif kind=='jsObjectDefineIteratorSymbol': lines.append(prefix+'_heap.js_object_define_iterator_symbol('+v(op['object'])+', '+v(op['value'])+')')
            elif kind=='jsToObject': scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_to_object('+v(op['value'])+')')
            elif kind=='jsPropertyBase': scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_property_base('+v(op['value'])+')')
            elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'): scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.'+('js_primitive_get' if kind=='jsPrimitiveGet' else 'js_primitive_get_receiver')+'('+v(op['value'])+', '+v(op['key'])+')')
            elif kind=='jsPrimitiveSetReceiver': scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = _heap.js_primitive_set_receiver('+v(op['receiver'])+', '+v(op['key'])+', '+v(op['value'])+')')
            elif kind=='jsRequireObject': scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_require_object('+v(op['value'])+')')
            elif kind=='jsIteratorFromObject':
                scope[op['id']]=Type('jsiterator');lines.append(prefix+v(op['id'])+' = _heap.js_iterator_from_object('+v(op['object'])+')')
            elif kind=='jsObjectDefaultPrototype':
                scope[op['id']]=Type('jsobject');lines.append(prefix+v(op['id'])+' = _heap.js_object_default_prototype()')
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                scope[op['id']]=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'js_object_get','jsObjectHas':'js_object_has','jsObjectHasOwn':'js_object_has','jsObjectDelete':'js_object_delete'}[kind]
                lines.append(prefix+v(op['id'])+' = _heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', own=True' if kind=='jsObjectHasOwn' else '')+')')
            elif kind=='jsObjectSet': lines.append(prefix+'_heap.js_object_set('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+')')
            elif kind=='jsObjectUpdateGenericDescriptor': lines.append(prefix+'_heap.js_object_update_generic_descriptor('+v(op['object'])+', '+v(op['key'])+', '+repr(op['enumerable'])+', '+repr(op['configurable'])+')')
            elif kind=='jsObjectUpdatePropertyDataDescriptor': lines.append(prefix+'_heap.js_object_update_property_data_descriptor('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+repr(op['hasValue'])+', '+repr(op['writable'])+', '+repr(op['enumerable'])+', '+repr(op['configurable'])+')')
            elif kind=='jsObjectUpdateDataDescriptor': lines.append(prefix+'_heap.js_object_update_data_descriptor('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+repr(op['hasValue'])+', '+repr(op['writable'])+', '+repr(op['enumerable'])+', '+repr(op['configurable'])+')')
            elif kind=='jsObjectDefineDataDescriptor': lines.append(prefix+'_heap.js_object_define_data_descriptor('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+repr(op['writable'])+', '+repr(op['enumerable'])+', '+repr(op['configurable'])+')')
            elif kind=='jsObjectDefineData': lines.append(prefix+'_heap.js_object_define_data('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+')')
            elif kind=='jsObjectDefineForwardAccessor': lines.append(prefix+'_heap.js_object_define_forward_accessor('+v(op['object'])+', '+v(op['key'])+', '+repr(op['mode'])+', '+v(op['field'])+')')
            elif kind=='jsObjectDefineCallableIteratorAccessor':
                captures='('+', '.join(v(x) for x in op['captures'])+(',' if len(op['captures'])==1 else '')+')'
                lines.append(prefix+'_heap.js_object_define_callable_iterator_accessor('+v(op['object'])+', '+repr(op['mode'])+', '+callback(op['callee'])+', '+captures+')')
            elif kind=='jsObjectDefineFromDescriptor': lines.append(prefix+'_heap.js_object_define_from_descriptor('+v(op['object'])+', '+v(op['key'])+', '+v(op['descriptor'])+')')
            elif kind=='jsObjectUpdateAccessorValueDescriptor':
                attrs=[mode+'='+v(op[mode]) for mode in ('getter','setter') if op[mode] is not None]
                lines.append(prefix+'_heap.js_object_update_accessor_value_descriptor('+v(op['object'])+', '+v(op['key'])+', enumerable='+repr(op['enumerable'])+', configurable='+repr(op['configurable'])+', '+', '.join(attrs)+')')
            elif kind=='jsObjectUpdateAccessorDescriptor':
                attrs=[]
                for mode in ('getter','setter'):
                    spec=op[mode]
                    if spec is None: continue
                    captures='('+', '.join(v(x) for x in spec['captures'])+(',' if len(spec['captures'])==1 else '')+')'
                    attrs.append(mode+'=JSReceiverCallableAccessor('+callback(spec['callee'])+', '+captures+', '+repr(spec['thisMode'])+')')
                lines.append(prefix+'_heap.js_object_update_accessor_descriptor('+v(op['object'])+', '+v(op['key'])+', enumerable='+repr(op['enumerable'])+', configurable='+repr(op['configurable'])+', '+', '.join(attrs)+')')
            elif kind=='jsObjectDefineReceiverPropertyAccessor':
                captures='('+', '.join(v(x) for x in op['captures'])+(',' if len(op['captures'])==1 else '')+')'
                lines.append(prefix+'_heap.js_object_define_receiver_property_accessor('+v(op['object'])+', '+v(op['key'])+', '+repr(op['mode'])+', '+callback(op['callee'])+', '+captures+', '+repr(op['thisMode'])+')')
            elif kind=='jsObjectDefineReceiverAccessor':
                captures='('+', '.join(v(x) for x in op['captures'])+(',' if len(op['captures'])==1 else '')+')'
                lines.append(prefix+'_heap.js_object_define_receiver_accessor('+v(op['object'])+', '+v(op['key'])+', '+repr(op['mode'])+', '+callback(op['callee'])+', '+captures+', '+repr(op['thisMode'])+')')
            elif kind=='jsObjectPropertyIsEnumerable':
                scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = _heap.js_object_property_is_enumerable('+v(op['object'])+', '+v(op['key'])+')')
            elif kind=='jsObjectGetPropertyReceiver':
                scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_object_get_property_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')')
            elif kind=='jsObjectSetPropertyReceiver':
                scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = _heap.js_object_set_property_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')')
            elif kind=='jsObjectGetReceiver':
                scope[op['id']]=Type('dynamic');lines.append(prefix+v(op['id'])+' = _heap.js_object_get_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')')
            elif kind=='jsObjectSetReceiver':
                scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = _heap.js_object_set_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')')
            elif kind=='jsObjectDefineCallableAccessor':
                captures='('+', '.join(v(x) for x in op['captures'])+(',' if len(op['captures'])==1 else '')+')'
                lines.append(prefix+'_heap.js_object_define_callable_accessor('+v(op['object'])+', '+v(op['key'])+', '+repr(op['mode'])+', '+callback(op['callee'])+', '+captures+')')
            elif kind=='jsObjectSetPrototype': lines.append(prefix+'_heap.js_object_set_prototype('+v(op['object'])+', '+v(op['prototype'])+')')
            elif kind=='jsObjectSetLiteralPrototype': lines.append(prefix+'_heap.js_object_set_literal_prototype('+v(op['object'])+', '+v(op['prototype'])+')')
            elif kind=='jsIteratorNewUser':
                scope[op['id']]=Type('jsiterator');captures='('+', '.join(v(x) for x in op['captures'])+(',' if len(op['captures'])==1 else '')+')'
                next_fn=callback(op['nextFunction'])
                close_fn='None' if op['closeFunction'] is None else callback(op['closeFunction'])
                lines.append(prefix+v(op['id'])+' = _heap.js_user_iterator_new('+v(op['receiver'])+', '+next_fn+', '+close_fn+', '+captures+')')
            elif kind=='jsObjectOwnStringKeys': scope[op['id']]=Type('jsiterator');lines.append(prefix+v(op['id'])+' = _heap.js_keys_iterator('+v(op['object'])+', all_keys=True)')
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): scope[op['id']]=Type('jsiterator');lines.append(prefix+v(op['id'])+' = _heap.'+('js_keys_iterator' if kind=='jsObjectKeys' else 'js_symbol_keys_iterator')+'('+v(op['object'])+')')
            elif kind in ('jsIteratorNext','jsIteratorDone'):
                scope[op['id']]=Type('dynamic' if kind=='jsIteratorNext' else 'bool');lines.append(prefix+v(op['id'])+' = _heap.'+('js_iterator_next' if kind=='jsIteratorNext' else 'js_iterator_done')+'('+v(op['iterator'])+')')
            elif kind=='jsIteratorClose': lines.append(prefix+'_heap.js_iterator_close('+v(op['iterator'])+')')
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                source=v(op['value']);condition=source+'.type.kind == "ref" and '+source+'.value is not None and _heap.is_subclass(_heap.object_class('+source+'.value), '+repr(op['type'].nominal)+')'
                if kind=='dynamicRefIs': scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = '+condition)
                else:
                    scope[op['id']]=op['type'];lines.append(prefix+'if not ('+condition+'): raise VMThrow("python.TypeError")');lines.append(prefix+v(op['id'])+' = '+source+'.value')
            elif kind=='dynamicIs':
                scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = '+v(op['value'])+'.type == '+repr(op['type']))
            elif kind=='dynamicUnbox':
                scope[op['id']]=op['type'];lines.append(prefix+'if '+v(op['value'])+'.type != '+repr(op['type'])+': raise VMThrow("python.TypeError")');lines.append(prefix+v(op['id'])+' = '+v(op['value'])+'.value')
            elif kind=='dictNew':
                scope[op['id']]=Type('dict',element=op['element']);lines.append(prefix+v(op['id'])+' = _heap.allocate_dict('+repr(op['element'])+')')
            elif kind=='dictLength':
                scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = _heap.dict_length('+v(op['dict'])+')')
            elif kind=='dictKeyAt':
                scope[op['id']]=Type('unicode');lines.append(prefix+v(op['id'])+' = _heap.dict_key_at('+v(op['dict'])+', '+v(op['index'])+')')
            elif kind=='dictContains':
                scope[op['id']]=Type('bool');lines.append(prefix+v(op['id'])+' = _heap.dict_contains('+v(op['dict'])+', '+v(op['key'])+')')
            elif kind=='dictGet':
                scope[op['id']]=scope[op['dict']].element;lines.append(prefix+v(op['id'])+' = _heap.dict_get('+v(op['dict'])+', '+v(op['key'])+')')
            elif kind=='dictSet': lines.append(prefix+'_heap.dict_set('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+')')
            elif kind=='dictDelete': lines.append(prefix+'_heap.dict_delete('+v(op['dict'])+', '+v(op['key'])+')')
            elif kind=='addressFromArray': scope[op['id']]=Type('address',element=scope[op['array']].element);lines.append(prefix+v(op['id'])+' = _heap.address_array('+v(op['array'])+', '+v(op['index'])+')')
            elif kind=='addressFromField': scope[op['id']]=Type('address',element=classes[scope[op['object']].nominal][op['field']]);lines.append(prefix+v(op['id'])+' = _heap.address_field('+v(op['object'])+', '+repr(op['field'])+')')
            elif kind=='addressAdd': scope[op['id']]=Type('address',element=scope[op['address']].element);lines.append(prefix+v(op['id'])+' = _heap.address_add('+v(op['address'])+', '+v(op['delta'])+')')
            elif kind=='addressLoad': scope[op['id']]=scope[op['address']].element;lines.append(prefix+v(op['id'])+' = _heap.address_load('+v(op['address'])+')')
            elif kind=='addressStore': lines.append(prefix+'_heap.address_store('+v(op['address'])+', '+v(op['value'])+')')
            elif kind in ('addressEq','addressLt','addressDiff'):
                scope[op['id']]=Type('i64' if kind=='addressDiff' else 'bool');lines.append(prefix+v(op['id'])+' = _heap.address_compare('+v(op['left'])+', '+v(op['right'])+', '+repr({'addressEq':'eq','addressLt':'lt','addressDiff':'diff'}[kind])+')')
            elif kind=='addressInvalidate': lines.append(prefix+'_heap.address_invalidate('+v(op['base'])+')')
            elif kind=='arrayNew':
                scope[op['id']]=Type('array',element=op['element']);lines.append(prefix+v(op['id'])+' = _heap.allocate_array('+repr(op['element'])+', '+v(op['length'])+')')
            elif kind=='arrayLength':
                scope[op['id']]=Type('i32');lines.append(prefix+v(op['id'])+' = _heap.array_length('+v(op['array'])+')')
            elif kind=='arrayLoad':
                scope[op['id']]=scope[op['array']].element;lines.append(prefix+v(op['id'])+' = _heap.array_load('+v(op['array'])+', '+v(op['index'])+')')
            elif kind=='arrayStore': lines.append(prefix+'_heap.array_store('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+')')
            elif kind=='arrayAppend': lines.append(prefix+'_heap.array_append('+v(op['array'])+', '+v(op['value'])+')')
            elif kind=='arrayPop': lines.append(prefix+'_heap.array_pop('+v(op['array'])+')')
            elif kind=='alloc':
                scope[op['id']]=Type('ref',op['class']);fields='{'+', '.join(repr(k)+': '+v(x) for k,x in op['fields'].items())+'}'
                lines.append(prefix+v(op['id'])+' = _heap.allocate('+repr(op['class'])+', '+fields+')')
            elif kind=='load':
                t=scope[op['object']];scope[op['id']]=classes[t.nominal][op['field']];lines.append(prefix+v(op['id'])+' = _heap.load('+v(op['object'])+', '+repr(op['field'])+')')
            elif kind=='store': lines.append(prefix+'_heap.store('+v(op['object'])+', '+repr(op['field'])+', '+v(op['value'])+')')
            elif kind=='stateScope':
                for slot in op['slots']: slot_types[slot['id']]=slot['type'];lines.append(prefix+v(slot['id'])+' = ['+v(slot['initial'])+']')
                emit(op['body'],dict(scope),indent)
                for slot in op['slots']: del slot_types[slot['id']]
            elif kind=='stateGet':
                scope[op['id']]=slot_types[op['slot']];lines.append(prefix+v(op['id'])+' = '+v(op['slot'])+'[0]')
            elif kind=='stateSet': lines.append(prefix+v(op['slot'])+'[0] = '+v(op['value']))
            elif kind=='cfgJump':
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=[('_StateRef('+v(refs[i])+')' if i in refs else v(value)) for i,value in enumerate(op['args'])]
                lines.append(prefix+'raise _CfgJump('+repr(op['target'])+', ['+', '.join(args)+'])')
            elif kind=='throw': lines.append(prefix+'raise VMThrow('+repr(op['type'])+')')
            elif kind=='returnUnit': lines.append(prefix+'return Completion.returning()')
            elif kind=='return': lines.append(prefix+'return Completion.returning('+v(op['value'])+')')
            elif kind in ('cfg','cfgUnit'):
                blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])};pc='_pc'+(op['id'] if kind=='cfg' else op['entry'])
                def edge(target,args,level):
                    params=blocks[target]['params']
                    if params: lines.append(level+', '.join(v(x['id']) for x in params)+' = '+', '.join(v(x) for x in args))
                    lines.append(level+pc+' = '+str(numbers[target]));lines.append(level+'continue')
                entry=blocks[op['entry']]
                if entry['params']: lines.append(prefix+', '.join(v(x['id']) for x in entry['params'])+' = '+', '.join(v(x) for x in op['args']))
                lines.append(prefix+pc+' = '+str(numbers[op['entry']]));lines.append(prefix+'while True:')
                if has_cfg_jump: lines.append(indent+'    try:')
                branch_indent=indent+('        ' if has_cfg_jump else '    ')
                for index,block in enumerate(op['blocks']):
                    local=dict(scope);local.update({param['id']:param['type'] for param in block['params']});lines.append(branch_indent+('if' if index==0 else 'elif')+' '+pc+' == '+str(index)+':')
                    emit(block['body'],local,branch_indent+'    ');term=block['term'];level=branch_indent+'    '
                    if term['kind']=='yield': lines.append(level+v(op['id'])+' = '+v(term['value']));lines.append(level+'break')
                    elif term['kind']=='yieldUnit': lines.append(level+'break')
                    elif term['kind']=='jump': edge(term['target'],term['args'],level)
                    else:
                        lines.append(level+'if '+v(term['condition'])+':');edge(term['trueTarget'],term['trueArgs'],level+'    ');lines.append(level+'else:');edge(term['falseTarget'],term['falseArgs'],level+'    ')
                lines.append(branch_indent+'else:');lines.append(branch_indent+'    raise RuntimeError("invalid CFG program counter")')
                if has_cfg_jump:
                    lines.append(indent+'    except _CfgJump as _jump:')
                    for index,block in enumerate(op['blocks']):
                        level=indent+'        ';lines.append(level+('if' if index==0 else 'elif')+' _jump.target == '+repr(block['id'])+':')
                        if block['params']: lines.append(level+'    '+', '.join(v(x['id']) for x in block['params'])+(',' if len(block['params'])==1 else '')+' = [x.cell[0] if isinstance(x, _StateRef) else x for x in _jump.args_]')
                        lines.append(level+'    '+pc+' = '+str(index))
                    lines.append(indent+'        else:');lines.append(indent+'            raise')
                if kind=='cfg': scope[op['id']]=op['type']
            elif kind=='loop':
                loop_scope=dict(scope)
                for item in op['state']:
                    loop_scope[item['id']]=scope[item['initial']];lines.append(prefix+v(item['id'])+' = '+v(item['initial']))
                lines.append(prefix+'while True:');emit(op['condition'],loop_scope,indent+'    ')
                lines.append(indent+'    if not '+v(op['test'])+':');lines.append(indent+'        break')
                emit(op['body'],loop_scope,indent+'    ')
                if len(op['state'])==1: lines.append(indent+'    '+v(op['state'][0]['id'])+' = '+v(op['next'][0]))
                elif op['state']: lines.append(indent+'    '+', '.join(v(x['id']) for x in op['state'])+' = '+', '.join(v(x) for x in op['next']))
                for item in op['state']:
                    scope[item['result']]=loop_scope[item['id']];lines.append(prefix+v(item['result'])+' = '+v(item['id']))
            elif kind=='if':
                lines.append(prefix+'if '+v(op['condition'])+':');emit(op['then'],dict(scope),indent+'    ');lines.append(prefix+'else:');emit(op['else'],dict(scope),indent+'    ')
            elif kind=='jsIteratorGuard':
                guard_counter[0]+=1;uid=str(guard_counter[0]);iterator=v(op['iterator']);name='_iteratorGuard'+uid;pending='_iteratorPending'+uid
                lines.append(prefix+'def '+name+'():');emit(op['body'],dict(scope),indent+'    ');lines.append(indent+'    return Completion.normal()')
                lines.append(prefix+'try:');lines.append(indent+'    '+pending+' = '+name+'()')
                if has_cfg_jump:
                    lines.append(prefix+'except _CfgJump as _iteratorJump'+uid+':');lines.append(indent+'    if _iteratorJump'+uid+'.target != '+repr(op['continueTarget'])+' and not _heap.js_iterator_done('+iterator+'): _heap.js_iterator_close('+iterator+')');lines.append(indent+'    raise')
                lines.append(prefix+'except VMThrow:');lines.append(indent+'    try:');lines.append(indent+'        if not _heap.js_iterator_done('+iterator+'): _heap.js_iterator_close('+iterator+')');lines.append(indent+'    except VMThrow:');lines.append(indent+'        pass');lines.append(indent+'    raise')
                lines.append(prefix+'if '+pending+'.kind == "return":');lines.append(indent+'    if not _heap.js_iterator_done('+iterator+'): _heap.js_iterator_close('+iterator+')');lines.append(indent+'    return '+pending)
            elif kind=='jsIteratorGuardThrow':
                lines.append(prefix+'try:');emit(op['body'],dict(scope),indent+'    ')
                lines.append(prefix+'except VMThrow:');lines.append(indent+'    try:');lines.append(indent+'        if not _heap.js_iterator_done('+v(op['iterator'])+'): _heap.js_iterator_close('+v(op['iterator'])+')');lines.append(indent+'    except VMThrow:');lines.append(indent+'        pass');lines.append(indent+'    raise')
            elif kind=='try':
                lines.append(prefix+'try:');emit(op['body'],dict(scope),indent+'    ')
                if op['handlers']:
                    lines.append(prefix+'except VMThrow as _error:')
                    handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(item['type'],item['body'],True,item.get('bind')) for item in op['handlers']]
                    for index,(name,body,polymorphic,bind) in enumerate(handlers):
                        condition='exception_matches(_error.exception_value or _error.type_name, '+repr(name)+')' if polymorphic else '_error.type_name == '+repr(name)
                        lines.append(indent+'    '+('if' if index==0 else 'elif')+' '+condition+':');local=dict(scope)
                        if bind is not None:
                            local[bind]=Type('exception');lines.append(indent+'        if _error.exception_value is None: raise RuntimeError("exception payload unavailable")');lines.append(indent+'        '+v(bind)+' = _error.exception_value')
                        emit(body,local,indent+'        ')
                    lines.append(indent+'    else:');lines.append(indent+'        raise')
                lines.append(prefix+'finally:');emit(op['finally'],dict(scope),indent+'    ')
            else: fail('UNSUPPORTED_FEATURE','0.2 operation lowering')
    for fn in functions.values():
        lines.append('    def _f'+fn['id']+'('+', '.join(v(x['id']) for x in fn['params'])+'):')
        emit(fn['body'],{x['id']:x['type'] for x in fn['params']},'        ')
    if global_manifest is not None:
        graph=(functions,dict(classes),getattr(classes,'parents',{}))
        lines.append('    _graph = '+repr(graph));lines.append('    _functions = {'+', '.join(repr(fid)+': _f'+fid for fid in functions)+'}')
        lines.append('    def _dispatch(_origin_functions, _origin_classes, _origin_parents, _fid, _args):')
        lines.append('        if (_origin_functions, _origin_classes, _origin_parents) != _graph or _fid not in _functions: fail("UNSUPPORTED_FEATURE", "shared JavaScript callback function graph mismatch")')
        lines.append('        return _functions[_fid](*_args).value');lines.append('    _heap._js_shared_dispatch = _dispatch')
    emit(instructions,{},'    ');lines.append('    return Completion.normal()')
    args=', '.join('_in'+str(i) for i in range(len(inputs)))
    keyword=[]
    if effect_manifest is not None: keyword += ['effect_artifacts','effect_adapters','effect_permissions']
    if global_manifest is not None: keyword += ['project_state']
    if keyword: args+=(', ' if args else '')+'*, '+', '.join(keyword)
    lines += ['', 'def run('+args+'):']
    if global_manifest is not None:
        lines.append('    _state = validate_project_state(project_state, '+repr(global_manifest)+', '+repr(classes)+', '+repr(getattr(classes,'parents',{}))+')')
        lines.append('    _heap = _state.heap; _event_start = len(_heap.events())')
    else: lines.append('    _heap = Heap()')
    if effect_manifest is not None: lines.append('    _effects = bind_effects('+repr(effect_manifest)+', effect_artifacts, effect_adapters, effect_permissions)')
    for index,item in enumerate(inputs):
        name='_in'+str(index);kind=item['type'].kind
        if kind in ('dict','ref','array','address'):
            lines.append('    _state._check_value('+repr(item['type'])+', '+name+')');continue
        if kind=='dynamic':
            lines.append('    '+('_state._check_value' if global_manifest is not None else '_heap._check')+'('+repr(item['type'])+', '+name+')');continue
        if kind=='f64':
            lines.append('    if type('+name+') is not Float64: raise ValueError("invalid input")');continue
        if kind=='bigint':
            lines.append('    bounded_bigint('+name+')');continue
        condition=('type('+name+') is not bool' if kind=='bool' else ('type('+name+') is not '+('Text' if kind=='text' else 'UnicodeText' if kind=='unicode' else 'ByteString') + (' and '+name+' is not None' if item['type'].nullable else '')) if kind in ('text','unicode','bytes') else 'type('+name+') is not int or not -(1 << '+str(int(kind[1:])-1)+') <= '+name+' < (1 << '+str(int(kind[1:])-1)+')')
        lines.append('    if '+condition+': raise ValueError("invalid input")')
    if _owned_aggregate:
        roots=['_in'+str(index) for index,item in enumerate(inputs) if item['type'].kind=='ref' and item['type'].nullable]
        lines.append('    _heap.claim_object_graphs([x for x in ['+', '.join(roots)+'] if x is not None])')
    for name,fields in (classes.items() if global_manifest is None else []): lines.append('    _heap.define_class('+repr(name)+', '+repr(fields)+', '+repr(getattr(classes,'parents',{}).get(name))+')')
    if global_manifest is not None: lines.append('    _state._used=True')
    lines += ['    _previous_callable_active = _heap._js_callable_active; _previous_shared_dispatch = _heap._js_shared_dispatch', '    _heap._js_callable_active = True', '    try:', '        _result = _execute(_heap'+''.join(', _in'+str(i) for i in range(len(inputs)))+(', _effects' if effect_manifest is not None else '')+(', _state' if global_manifest is not None else '')+')', '    except VMThrow as _error:', '        _result = Completion.throwing(_error.exception_value or _error.type_name)', '    finally:', '        _heap._js_callable_active = _previous_callable_active; _heap._js_shared_dispatch = _previous_shared_dispatch', ('    return _result, _heap.events()[_event_start:], _heap' if global_manifest is not None else '    return _result, _heap.events(), _heap')]
    return '\n'.join(lines)+'\n'
