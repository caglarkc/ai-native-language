"""Experimental Lua 5.3+ 64-bit integer lowering for P/0.2 regions."""
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .region_inventory_v02 import inventory
from .values_v02 import Type


def emit_lua(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
    if type(_owned_aggregate) is not bool or _owned_aggregate and global_manifest is None: fail('INVALID_FORMAT','owned aggregate emission')
    if effect_manifest is not None:
        from .effects_v02 import validate_effect_manifest
        from .codec import canonical, parse
        validate_effect_manifest(program,effect_manifest)
        effect_manifest=parse(canonical(effect_manifest))
    if global_manifest is not None:
        from .shared_project_v02 import validate_global_manifest
        from .codec import canonical, parse
        validate_global_manifest(program,global_manifest,allow_constraints=True)
        global_manifest=parse(canonical(global_manifest))
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') or x['type'].get('nullable',False) for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','Lua shared global type')
    import json
    has_bigint='"bigint"' in json.dumps(program,sort_keys=True) or global_manifest is not None and any(x['type']['kind']=='bigint' for x in global_manifest['globals'])
    pending=[program];has_js=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if isinstance(item.get('op'),str) and item['op'].startswith('js'): has_js=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    if has_js and has_bigint and (global_manifest is not None or effect_manifest is not None): fail('UNSUPPORTED_FEATURE','Lua JavaScript bigint shared-project or effect ABI')
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','Lua address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','Lua array input ABI')
    summary=inventory(program)
    if sum(summary['operations'].values())+2*summary['operations'].get('try',0)+2*(summary['operations'].get('cfg',0)+summary['operations'].get('cfgUnit',0))+summary['functions']+summary['blocks']>120: fail('RESOURCE_LIMIT','Lua conservative local limit')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
        if effect_manifest is not None: fail('UNSUPPORTED_FEATURE','Lua shared effect callback context')
    inputs=[op for op in instructions if op['op']=='input']
    def v(key): return '_v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind
    def text(value): return '"'+''.join('\\%03d'%x for x in value.encode('utf-8'))+'"'
    def contains_return(region):
        for op in region:
            k=op['op']
            if k in ('return','returnUnit'): return True
            if k in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard') and contains_return(op['body']): return True
            if k=='if' and (contains_return(op['then']) or contains_return(op['else'])): return True
            if k=='loop' and (contains_return(op['condition']) or contains_return(op['body'])): return True
            if k in ('cfg','cfgUnit') and any(contains_return(b['body']) for b in op['blocks']): return True
            if k=='try':
                hs=op['handlers'].values() if isinstance(op['handlers'],dict) else (h['body'] for h in op['handlers'])
                if contains_return(op['body']) or contains_return(op['finally']) or any(contains_return(h) for h in hs): return True
        return False
    pending=[instructions];has_cfg_jump=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard') or item.get('op') in ('try','jsIteratorGuardThrow') and contains_return([item]): has_cfg_jump=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False):
        nonlocal sequence
        out=[]
        for op in region:
            k=op['op']
            if k=='function': continue
            if k=='input': scope[op['id']]=op['type'];out.append(indent+'local '+v(op['id'])+' = _in'+str(inputs.index(op)));continue
            if k=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];sequence+=1;uid=str(sequence);out.append(indent+'local _class'+uid+' = _heap:object_class('+v(op['receiver'])+')');out.append(indent+'local '+v(op['id']))
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=', '.join(v(x) for x in [op['receiver']]+op['args']);out.append(indent+('if' if i==0 else 'elseif')+' _class'+uid+' == '+text(nominal)+' then '+v(op['id'])+' = _f'+callee+'('+args+')')
                out.extend([indent+'else error("invalid virtual target")',indent+'end']);scope[op['id']]=t;continue
            if k=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expr='_state:read('+text(op['name'])+')'
            elif k=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                out.append(indent+'_state:write('+text(op['name'])+', '+v(op['value'])+')');continue
            elif k=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];args=['_effect_value('+v(arg)+', "bytes")' if param.kind=='bytes' else v(arg) for arg,param in zip(op['args'],op['params'])];expr='_effect_value(_effects['+text(op['symbol'])+']('+', '.join(args)+'), '+text(t.kind)+')'
            elif k=='const':
                t=op['type'];x=op['value'];expr='_big_parse('+text(str(x))+')' if t.kind=='bigint' else 'nil' if x is None else 'true' if x is True else 'false' if x is False else 'math.mininteger' if x==-(1<<63) else str(x)
            elif k in ('text','unicode','bytes'): t=Type(k);expr='{'+', '.join(str(x) for x in op['points' if k=='unicode' else 'units'])+'}'
            elif k=='not': t=Type('bool');expr='not '+v(op['value'])
            elif k in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                a=v(op['left']);b=v(op['right']);operand=scope[op['left']];t=Type('bool') if k in ('eq','lt') else operand
                if k=='eq' and operand.kind in ('text','unicode','bytes'): expr='_equal('+a+', '+b+')'
                elif k=='div': expr='_div('+a+', '+b+', '+operand.kind[1:]+')'
                elif k in ('floorDiv','mod'): expr='_big_div('+a+', '+b+', '+text(k)+')'
                elif operand.kind=='bigint' and k in ('add','sub','mul'): expr='_big_check('+a+' '+{'add':'+','sub':'-','mul':'*'}[k]+' '+b+')'
                else:
                    expr='('+a+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[k]+' '+b+')'
                    if k in ('add','sub','mul') and operand.kind=='i32': expr='_wrap32('+expr+')'
            elif k=='f64': t=Type('f64');expr='string.char('+', '.join(str(x) for x in bytes.fromhex(op['bits']))+')'
            elif k=='f64Neg': t=Type('f64');expr='_f64_neg('+v(op['value'])+')'
            elif k in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if k in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expr=('_f64_compare' if t.kind=='bool' else '_f64_op')+'('+v(op['left'])+', '+v(op['right'])+', '+text(k)+')'
            elif k=='bigintToIndex': t=Type('i32');expr='_big_index('+v(op['value'])+')'
            elif k=='i64ToI32': t=Type('i32');expr='_wrap32('+v(op['value'])+')'
            elif k=='i32ToI64': t=Type('i64');expr=v(op['value'])
            elif k=='i32ToBigint': t=Type('bigint');expr='_bint.frominteger('+v(op['value'])+')'
            elif k=='unicodeAtBig': t=Type('unicode');expr='_unicode_at_big('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='concat': t=Type('text');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='length': t=Type('i32');expr='#_text('+v(op['text'])+')'
            elif k=='charAt': t=Type('i32');expr='_char_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='textUnitAt': t=Type('text');expr='{_char_at('+v(op['text'])+', '+v(op['index'])+')}'
            elif k=='codePointLength': t=Type('i32');expr='_cp_length('+v(op['text'])+')'
            elif k=='codePointAt': t=Type('text');expr='_cp_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='textOrElse': t=Type('text');expr='('+v(op['text'])+' or '+v(op['fallback'])+')'
            elif k=='textEquals': t=Type('bool');expr='_equal(_text('+v(op['left'])+'), '+v(op['right'])+')'
            elif k=='bytesConcat': t=Type('bytes');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='bytesLength': t=Type('i32');expr='#'+v(op['text'])
            elif k=='bytesToUnicode': t=Type('unicode');expr=v(op['text'])
            elif k=='unicodeConcat': t=Type('unicode');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='unicodeLength': t=Type('i32');expr='#'+v(op['text'])
            elif k=='unicodeAt': t=Type('unicode');expr='_unicode_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='unicodeEquals': t=Type('bool');expr='_equal('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='exceptionNew': t=Type('exception');expr='{type='+text(op['name'])+',ancestors={'+', '.join(text(x) for x in op['ancestors'])+'},message=_copy_list('+v(op['message'])+')}'
            elif k=='exceptionMessage': t=Type('unicode');expr='_copy_list('+v(op['value'])+'.message)'
            elif k=='exceptionIs': t=Type('bool');expr='_matches('+v(op['value'])+', '+text(op['name'])+')'
            elif k=='throwValue': out.append(indent+'_throw_value('+v(op['value'])+')');continue
            elif k=='dynamicBox': t=Type('dynamic');expr='{tag='+text(repr(scope[op['value']]))+',value='+v(op['value'])+'}'
            elif k in ('jsUndefined','jsNull'): t=Type('dynamic');expr='{tag='+text(repr(Type('jsundefined' if k=='jsUndefined' else 'jsnull')))+'}'
            elif k=='jsFunctionNew':
                check='' if global_manifest is None else 'if _heap.callback_graph~='+text(graph_id)+' then error("UNSUPPORTED_FEATURE: shared callback graph mismatch") end; '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_functionCapture'+str(sequence)+'_'+str(i);out.append(indent+'local '+name+' = '+v(key));names.append(name)
                args=', '.join(['_receiver']+['_args['+str(i+1)+']' for i in range(op['arity'])]+names)
                t=Type('dynamic');expr='_heap:js_function_new('+str(op['arity'])+', function(_receiver,_args) '+check+'return _f'+op['callee']+'('+args+') end, '+str(len(names))+')'
            elif k=='jsSymbolNew': t=Type('dynamic');expr='_heap:js_symbol_new('+v(op['description'])+')'
            elif k=='jsSymbolIterator': t=Type('dynamic');expr='_heap:js_symbol_iterator()'
            elif k=='jsToPropertyKeyValue': t=Type('dynamic');expr='_heap:js_to_property_key_value('+v(op['value'])+')'
            elif k in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if k=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'js_object_get_symbol','jsObjectHasSymbol':'js_object_has_symbol','jsObjectHasOwnSymbol':'js_object_has_symbol','jsObjectDeleteSymbol':'js_object_delete_symbol'}[k];expr='_heap:'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if k=='jsObjectHasOwnSymbol' else ', false' if k=='jsObjectHasSymbol' else '')+')'
            elif k in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if k=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'js_object_get_property','jsObjectHasProperty':'js_object_has_property','jsObjectHasOwnProperty':'js_object_has_property','jsObjectDeleteProperty':'js_object_delete_property'}[k];expr='_heap:'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if k=='jsObjectHasOwnProperty' else ', false' if k=='jsObjectHasProperty' else '')+')'
            elif k in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                out.append(indent+'_heap:js_object_set_property('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if k=='jsObjectDefinePropertyData' else ', false')+')');continue
            elif k in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                out.append(indent+'_heap:js_object_set_symbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if k=='jsObjectDefineSymbolData' else ', false')+')');continue
            elif k in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expr='_heap:'+('js_call_builtin' if k=='jsCallBuiltin' else 'js_call')+'('+v(op['function'])+', '+v(op['receiver'])+', {'+', '.join(v(x) for x in op['args'])+'})'
            elif k=='jsObjectGetPrototype': t=Type('dynamic');expr='_heap:js_object_get_prototype('+v(op['object'])+')'
            elif k=='jsObjectNew': t=Type('jsobject');expr='_heap:js_object_new()'
            elif k in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if k=='jsObjectGetIteratorSymbol' else 'bool');method={'jsObjectGetIteratorSymbol':'js_object_get_iterator_symbol','jsObjectHasIteratorSymbol':'js_object_has_iterator_symbol','jsObjectHasOwnIteratorSymbol':'js_object_has_own_iterator_symbol','jsObjectDeleteIteratorSymbol':'js_object_delete_iterator_symbol'}[k];expr='_heap:'+method+'('+v(op['object'])+')'
            elif k=='jsObjectSetIteratorSymbol': out.append(indent+'_heap:js_object_set_iterator_symbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif k=='jsObjectDefineIteratorSymbol': out.append(indent+'_heap:js_object_define_iterator_symbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif k=='jsToObject': t=Type('jsobject');expr='_heap:js_to_object('+v(op['value'])+')'
            elif k=='jsPrimitiveGet': t=Type('dynamic');expr='_heap:js_primitive_get('+v(op['value'])+', '+v(op['key'])+')'
            elif k=='jsPrimitiveGetReceiver': t=Type('dynamic');expr='_heap:js_primitive_get_receiver('+v(op['value'])+', '+v(op['key'])+')'
            elif k=='jsPrimitiveSetReceiver': t=Type('bool');expr='_heap:js_primitive_set_receiver('+v(op['receiver'])+', '+v(op['key'])+', '+v(op['value'])+')'
            elif k=='jsRequireObject': t=Type('jsobject');expr='_heap:js_require_object('+v(op['value'])+')'
            elif k=='jsIteratorFromObject':
                t=Type('jsiterator');expr='_heap:js_iterator_from_object('+v(op['object'])+')'
            elif k=='jsObjectDefaultPrototype': t=Type('jsobject');expr='_heap:js_object_default_prototype()'
            elif k in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if k in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if k=='jsStrictEqual' else v(op['value']);expr='_heap:'+{'jsTruthy':'js_truthy','jsTypeof':'js_typeof','jsStrictEqual':'js_strict_equal','jsToPropertyKey':'js_to_property_key'}[k]+'('+args+')'
            elif k in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if k=='jsObjectGet' else 'bool');method={'jsObjectGet':'js_object_get','jsObjectHas':'js_object_has','jsObjectHasOwn':'js_object_has','jsObjectDelete':'js_object_delete'}[k];expr='_heap:'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if k=='jsObjectHasOwn' else ', false' if k=='jsObjectHas' else '')+')'
            elif k in ('jsObjectSet','jsObjectDefineData'): out.append(indent+'_heap:'+('js_object_set' if k=='jsObjectSet' else 'js_object_define_data')+'('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif k=='jsObjectGetPropertyReceiver': t=Type('dynamic');expr='_heap:js_object_get_property_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif k=='jsObjectSetPropertyReceiver': t=Type('bool');expr='_heap:js_object_set_property_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif k=='jsObjectGetReceiver': t=Type('dynamic');expr='_heap:js_object_get_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif k=='jsObjectSetReceiver': t=Type('bool');expr='_heap:js_object_set_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif k=='jsObjectDefineReceiverAccessor':
                check='' if global_manifest is None else 'if _heap.callback_graph~='+text(graph_id)+' then error("UNSUPPORTED_FEATURE: shared callback graph mismatch") end; '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'local '+name+' = '+v(key));names.append(name)
                args=['_receiver']+(['_value'] if op['mode']=='set' else [])
                callback='function('+', '.join(args)+') '+check+'return _f'+op['callee']+'('+', '.join(args+names)+') end'
                out.append(indent+'_heap:js_object_define_receiver_accessor('+v(op['object'])+', '+v(op['key'])+', '+text(op['mode'])+', '+callback+', '+str(len(names))+', '+text(op['thisMode'])+')');continue
            elif k=='jsObjectDefineForwardAccessor': out.append(indent+'_heap:js_object_define_forward_accessor('+v(op['object'])+', '+v(op['key'])+', '+text(op['mode'])+', '+v(op['field'])+')');continue
            elif k in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                check='' if global_manifest is None else 'if _heap.callback_graph~='+text(graph_id)+' then error("UNSUPPORTED_FEATURE: shared callback graph mismatch") end; '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'local '+name+' = '+v(key));names.append(name)
                args=['_receiver']+(['_value'] if op['mode']=='set' else []);call=args+names
                callback='function('+', '.join(args)+') '+check+'return _f'+op['callee']+'('+', '.join(call)+') end'
                method={'jsObjectDefineCallableIteratorAccessor':'js_object_define_callable_iterator_accessor','jsObjectDefineCallableAccessor':'js_object_define_callable_accessor','jsObjectDefineCallableSymbolAccessor':'js_object_define_callable_symbol_accessor','jsObjectDefineCallablePropertyAccessor':'js_object_define_callable_property_accessor'}[k];key='' if k=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+', ';out.append(indent+'_heap:'+method+'('+v(op['object'])+', '+key+text(op['mode'])+', '+callback+', '+str(len(names))+')');continue
            elif k=='jsObjectSetPrototype': out.append(indent+'_heap:js_set_prototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif k=='jsObjectSetLiteralPrototype': out.append(indent+'_heap:js_set_literal_prototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif k=='jsIteratorNewUser':
                check='' if global_manifest is None else 'if _heap.callback_graph~='+text(graph_id)+' then error("UNSUPPORTED_FEATURE: shared callback graph mismatch") end; '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_iteratorCapture'+str(sequence)+'_'+str(i);out.append(indent+'local '+name+' = '+v(key));names.append(name)
                args=', '.join(['_receiver']+names);callback=lambda fid:'function(_receiver) '+check+'return _f'+fid+'('+args+') end';close='nil' if op['closeFunction'] is None else callback(op['closeFunction']);t=Type('jsiterator');expr='_heap:js_user_iterator_new('+v(op['receiver'])+', '+callback(op['nextFunction'])+', '+close+', '+str(len(names))+')'
            elif k in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expr='_heap:'+('js_object_keys' if k=='jsObjectKeys' else 'js_object_symbol_keys')+'('+v(op['object'])+')'
            elif k in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if k=='jsIteratorNext' else 'bool');expr='_heap:'+('js_iterator_next' if k=='jsIteratorNext' else 'js_iterator_done')+'('+v(op['iterator'])+')'
            elif k=='jsIteratorClose': out.append(indent+'_heap:js_iterator_close('+v(op['iterator'])+')');continue
            elif k in ('dynamicRefIs','dynamicRefUnbox'):
                source=v(op['value']);tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)];allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                tagcheck=' or '.join(source+'.tag=='+text(tag) for tag in tags) or 'false';classcheck=' or '.join(source+'.value.kind=='+text(cid) for cid in allowed) or 'false'
                condition='type('+source+')=="table" and ('+tagcheck+') and _heap.objects['+source+'.value] and ('+classcheck+')'
                if k=='dynamicRefIs': t=Type('bool');expr='not not ('+condition+')'
                else: t=op['type'];out.append(indent+'if not ('+condition+') then _throw("python.TypeError") end');expr=source+'.value'
            elif k=='dynamicIs': t=Type('bool');expr=v(op['value'])+'.tag == '+text(repr(op['type']))
            elif k=='dynamicUnbox': t=op['type'];expr='_dynamic_unbox('+v(op['value'])+', '+text(repr(t))+')'
            elif k=='dictNew': t=Type('dict',element=op['element']);expr='_heap:dict_new('+text(dict_kind(op['element']))+')'
            elif k=='dictLength': t=Type('i32');expr='_heap:dict_length('+v(op['dict'])+')'
            elif k=='dictKeyAt': t=Type('unicode');expr='_heap:dict_key_at('+v(op['dict'])+', '+v(op['index'])+')'
            elif k=='dictContains': t=Type('bool');expr='_heap:dict_contains('+v(op['dict'])+', '+v(op['key'])+')'
            elif k=='dictGet': t=scope[op['dict']].element;expr='_heap:dict_get('+v(op['dict'])+', '+v(op['key'])+')'
            elif k=='dictSet': out.append(indent+'_heap:dict_set('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif k=='dictDelete': out.append(indent+'_heap:dict_delete('+v(op['dict'])+', '+v(op['key'])+')');continue
            elif k=='addressFromArray': t=Type('address',element=scope[op['array']].element);expr='_heap:address_array('+v(op['array'])+', '+v(op['index'])+')'
            elif k=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expr='_heap:address_field('+v(op['object'])+', '+text(op['field'])+')'
            elif k=='addressAdd': t=Type('address',element=scope[op['address']].element);expr='_heap:address_add('+v(op['address'])+', '+v(op['delta'])+')'
            elif k=='addressLoad': t=scope[op['address']].element;expr='_heap:address_load('+v(op['address'])+')'
            elif k=='addressStore': out.append(indent+'_heap:address_store('+v(op['address'])+', '+v(op['value'])+')');continue
            elif k in ('addressEq','addressLt','addressDiff'): t=Type('i64' if k=='addressDiff' else 'bool');expr='_heap:address_compare('+v(op['left'])+', '+v(op['right'])+', '+text({'addressEq':'eq','addressLt':'lt','addressDiff':'diff'}[k])+')'
            elif k=='addressInvalidate': out.append(indent+'_heap:address_invalidate('+v(op['base'])+')');continue
            elif k=='arrayNew': t=Type('array',element=op['element']);expr='_heap:array_new('+text(op['element'].kind)+', '+v(op['length'])+')'
            elif k=='arrayLength': t=Type('i32');expr='_heap:array_length('+v(op['array'])+')'
            elif k=='arrayLoad': t=scope[op['array']].element;expr='_heap:array_load('+v(op['array'])+', '+v(op['index'])+')'
            elif k=='arrayAppend': out.append(indent+'_heap:array_append('+v(op['array'])+', '+v(op['value'])+')');continue
            elif k=='arrayPop': out.append(indent+'_heap:array_pop('+v(op['array'])+')');continue
            elif k=='arrayStore': out.append(indent+'_heap:array_store('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+')');continue
            elif k=='alloc': t=Type('ref',op['class']);expr='_heap:allocate('+text(op['class'])+', {'+', '.join('['+text(n)+']='+v(x) for n,x in op['fields'].items())+'})'
            elif k=='load': t=classes[scope[op['object']].nominal][op['field']];expr='_heap:load('+v(op['object'])+', '+text(op['field'])+')'
            elif k=='store': out.append(indent+'_heap:store('+v(op['object'])+', '+text(op['field'])+', '+v(op['value'])+')');continue
            elif k in ('call','callUnit'):
                t=functions[op['callee']]['returns'];expr='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if k=='callUnit': out.append(indent+expr);continue
            elif k=='return': out.append(indent+('_return('+v(op['value'])+')' if has_cfg_jump else 'do return '+v(op['value'])+' end'));continue
            elif k=='returnUnit': out.append(indent+('_return(nil)' if has_cfg_jump else 'do return nil end'));continue
            elif k=='stateScope':
                if not has_cfg_jump: fail('UNSUPPORTED_FEATURE','Lua cleanup state without CFG jump')
                out.append(indent+'do')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'  local _s'+slot['id']+' = {value='+v(slot['initial'])+'}')
                out.extend(lower(op['body'],dict(scope),indent+'  ',top=top));out.append(indent+'end');continue
            elif k=='stateGet': t=slot_types[op['slot']];expr='_s'+op['slot']+'.value'
            elif k=='stateSet': out.append(indent+'_s'+op['slot']+'.value = '+v(op['value']));continue
            elif k=='cfgJump':
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['{tag=_slotTag,cell=_s'+refs[i]+'}' if i in refs else v(x) for i,x in enumerate(op['args'])]
                out.append(indent+'error({tag=_jumpTag,target='+text(op['target'])+',args={'+', '.join(args)+'}},0)');continue
            elif k=='throw': out.append(indent+'_throw('+text(op['type'])+')');continue
            elif k=='if': out.append(indent+'if '+v(op['condition'])+' then');out.extend(lower(op['then'],dict(scope),indent+'  '));out.append(indent+'else');out.extend(lower(op['else'],dict(scope),indent+'  '));out.append(indent+'end');continue
            elif k=='loop':
                local=dict(scope)
                for item in op['state']: local[item['id']]=scope[item['initial']];out.append(indent+'local '+v(item['id'])+' = '+v(item['initial']))
                out.append(indent+'while true do');out.extend(lower(op['condition'],local,indent+'  '));out.append(indent+'  if not '+v(op['test'])+' then break end');out.extend(lower(op['body'],dict(local),indent+'  '))
                if op['state']: out.append(indent+'  '+', '.join(v(x['id']) for x in op['state'])+' = '+', '.join(v(x) for x in op['next']))
                out.append(indent+'end')
                for item in op['state']: scope[item['result']]=local[item['id']];out.append(indent+'local '+v(item['result'])+' = '+v(item['id']))
                continue
            elif k in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                params=[p for b in op['blocks'] for p in b['params']]
                if params: out.append(indent+'local '+', '.join(v(p['id']) for p in params))
                if k=='cfg': out.append(indent+'local '+v(op['id']))
                def edge(target,args,level):
                    ps=blocks[target]['params'];lines=[]
                    if ps: lines.append(level+', '.join(v(p['id']) for p in ps)+' = '+', '.join(v(x) for x in args))
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target]),level+'break']);return lines
                entry=blocks[op['entry']]
                if entry['params']: out.append(indent+', '.join(v(p['id']) for p in entry['params'])+' = '+', '.join(v(x) for x in op['args']))
                out.extend([indent+'local _pc'+uid+' = '+str(numbers[op['entry']]),indent+'local _done'+uid+' = false',indent+'while not _done'+uid+' do'])
                if has_cfg_jump: out.append(indent+'  local _cfg_ok'+uid+', _cfg_error'+uid+' = pcall(function()')
                out.append(indent+'  repeat')
                for j,block in enumerate(op['blocks']):
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'    '+('if' if j==0 else 'elseif')+' _pc'+uid+' == '+str(numbers[block['id']])+' then');out.extend(lower(block['body'],local,indent+'      '));term=block['term'];level=indent+'      '
                    if term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value']),level+'_done'+uid+' = true',level+'break'])
                    elif term['kind']=='yieldUnit': out.extend([level+'_done'+uid+' = true',level+'break'])
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else: out.append(level+'if '+v(term['condition'])+' then');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'else');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'end')
                out.extend([indent+'    else error("invalid CFG program counter") end',indent+'  until true'])
                if has_cfg_jump:
                    out.append(indent+'  end)');out.append(indent+'  if not _cfg_ok'+uid+' then');out.append(indent+'    local _jump'+uid+' = _cfg_error'+uid)
                    out.append(indent+'    if type(_jump'+uid+') ~= "table" or _jump'+uid+'.tag ~= _jumpTag then error(_jump'+uid+',0) end')
                    for j,block in enumerate(op['blocks']):
                        out.append(indent+'    '+('if' if j==0 else 'elseif')+' _jump'+uid+'.target == '+text(block['id'])+' then')
                        for i,param in enumerate(block['params']): out.append(indent+'      '+v(param['id'])+' = _resolve_slot(_jump'+uid+'.args['+str(i+1)+'])')
                        out.append(indent+'      _pc'+uid+' = '+str(numbers[block['id']]))
                    out.append(indent+'    else error(_jump'+uid+',0) end');out.append(indent+'  end')
                out.append(indent+'end')
                if k=='cfg': scope[op['id']]=op['type']
                continue
            elif k=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);out.append(indent+'local _iteratorOk'+uid+', _iteratorError'+uid+' = pcall(function()');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'end)');out.append(indent+'if not _iteratorOk'+uid+' then');out.append(indent+'  if type(_iteratorError'+uid+') == "table" and _iteratorError'+uid+'.kind then');out.append(indent+'    local _closeOk'+uid+', _closeError'+uid+' = pcall(function() if not _heap:js_iterator_done('+iterator+') then _heap:js_iterator_close('+iterator+') end end)');out.append(indent+'    if not _closeOk'+uid+' and not (type(_closeError'+uid+') == "table" and _closeError'+uid+'.kind) then error(_closeError'+uid+',0) end');out.append(indent+'  elseif type(_iteratorError'+uid+') == "table" and (_iteratorError'+uid+'.tag == _returnTag or _iteratorError'+uid+'.tag == _jumpTag and _iteratorError'+uid+'.target ~= '+text(op['continueTarget'])+') then');out.append(indent+'    if not _heap:js_iterator_done('+iterator+') then _heap:js_iterator_close('+iterator+') end');out.append(indent+'  end');out.append(indent+'  error(_iteratorError'+uid+',0)');out.append(indent+'end');continue
            elif k=='jsIteratorGuardThrow':
                sequence+=1;uid=str(sequence);out.append(indent+'local _iteratorOk'+uid+', _iteratorError'+uid+' = pcall(function()');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'end)');out.append(indent+'if not _iteratorOk'+uid+' then');out.append(indent+'  if type(_iteratorError'+uid+') == "table" and _iteratorError'+uid+'.kind then');out.append(indent+'    local _closeOk'+uid+', _closeError'+uid+' = pcall(function() if not _heap:js_iterator_done('+v(op['iterator'])+') then _heap:js_iterator_close('+v(op['iterator'])+') end end)');out.append(indent+'    if not _closeOk'+uid+' and not (type(_closeError'+uid+') == "table" and _closeError'+uid+'.kind) then error(_closeError'+uid+',0) end');out.append(indent+'  end');out.append(indent+'  error(_iteratorError'+uid+',0)');out.append(indent+'end');continue
            elif k=='try':
                if not has_cfg_jump and contains_return([op]): fail('UNSUPPORTED_FEATURE','Lua return in try region')
                sequence+=1;uid=str(sequence);out.append(indent+'local _ok'+uid+', _error'+uid+' = pcall(function()');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'end)')
                handlers=[(n,b,False,None) for n,b in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                if handlers:
                    out.append(indent+'if not _ok'+uid+' and type(_error'+uid+') == "table" and _error'+uid+'.kind then')
                    for i,(name,body,poly,bind) in enumerate(handlers):
                        test='_matches(_error'+uid+'.payload or _error'+uid+'.kind, '+text(name)+')' if poly else '_error'+uid+'.kind == '+text(name)
                        out.append(indent+'  '+('if' if i==0 else 'elseif')+' '+test+' then');local=dict(scope)
                        if bind is not None:
                            out.append(indent+'    if not _error'+uid+'.payload then error("exception payload unavailable") end');out.append(indent+'    local '+v(bind)+' = _error'+uid+'.payload');local[bind]=Type('exception')
                        out.append(indent+'    _ok'+uid+', _error'+uid+' = pcall(function()');out.extend(lower(body,local,indent+'      '));out.append(indent+'    end)')
                    out.extend([indent+'  end',indent+'end'])
                out.append(indent+'local _final_ok'+uid+', _final_error'+uid+' = pcall(function()');out.extend(lower(op['finally'],dict(scope),indent+'  '));out.append(indent+'end)');out.append(indent+'if not _final_ok'+uid+' then error(_final_error'+uid+',0) end');out.append(indent+'if not _ok'+uid+' then error(_error'+uid+',0) end');continue
            else: fail('UNSUPPORTED_FEATURE','Lua 0.2 operation '+k)
            scope[op['id']]=t;out.append(indent+'local '+v(op['id'])+' = '+expr)
        return out

    lines=(['local _jumpTag, _returnTag, _slotTag = {}, {}, {}','local function _return(value) error({tag=_returnTag,value=value},0) end','local function _resolve_slot(value) if type(value)=="table" and value.tag==_slotTag then return value.cell.value end; return value end'] if has_cfg_jump else [])+['if math.maxinteger ~= 9223372036854775807 then error("64-bit Lua integers required") end',
           'local function _throw(kind) error({kind=kind},0) end',
           'local function _throw_value(value) error({kind=value.type,payload=value},0) end',
           'local function _copy_list(value) local out={}; for i,x in ipairs(value) do out[i]=x end; return out end',
           'if string.packsize(">d")~=8 then error("IEEE binary64 required") end',
           'local function _f64_neg(a) return string.char(a:byte(1) ~ 128)..a:sub(2) end',
           'local function _f64_op(a,b,k) local x=string.unpack(">d",a); local y=string.unpack(">d",b); if k=="f64Div" and y==0 then _throw("python.ZeroDivisionError") end; local z; if k=="f64Add" then z=x+y elseif k=="f64Sub" then z=x-y elseif k=="f64Mul" then z=x*y elseif k=="f64Div" then z=x/y else error("INVALID_PROGRAM") end; return string.pack(">d",z) end',
           'local function _f64_compare(a,b,k) local x=string.unpack(">d",a); local y=string.unpack(">d",b); if k=="f64Eq" then return x==y elseif k=="f64Lt" then return x<y elseif k=="f64Le" then return x<=y elseif k=="f64Gt" then return x>y elseif k=="f64Ge" then return x>=y else error("INVALID_PROGRAM") end end',
           'local function _dynamic_unbox(x,tag) if x.tag~=tag then _throw("python.TypeError") end; return x.value end',
           'local function _wrap32(x) return ((x + 0x80000000) & 0xffffffff) - 0x80000000 end',
           'local function _div(a,b,bits) if b==0 then _throw("java.lang.ArithmeticException") end; if a==math.mininteger and b==-1 then return a end; local q=a//b; if a%b~=0 and ((a<0)~=(b<0)) then q=q+1 end; return bits==32 and _wrap32(q) or q end',
           'local function _text(s) if s==nil then _throw("java.lang.NullPointerException") end; return s end',
           'local function _equal(a,b) if a==nil or b==nil then return a==b end; if #a~=#b then return false end; for i=1,#a do if a[i]~=b[i] then return false end end; return true end',
           'local function _concat(a,b) if #a+#b>1000000 then error("RESOURCE_LIMIT") end; local r={}; for _,x in ipairs(a) do r[#r+1]=x end; for _,x in ipairs(b) do r[#r+1]=x end; return r end',
           'local function _char_at(s,i) s=_text(s); if i<0 or i>=#s then _throw("java.lang.StringIndexOutOfBoundsException") end; return s[i+1] end',
           'local function _width(s,i) return s[i]>=0xd800 and s[i]<=0xdbff and i<#s and s[i+1]>=0xdc00 and s[i+1]<=0xdfff and 2 or 1 end',
           'local function _cp_length(s) s=_text(s); local i,n=1,0; while i<=#s do i=i+_width(s,i); n=n+1 end; return n end',
           'local function _cp_at(s,index) s=_text(s); local i,n=1,0; while i<=#s do local w=_width(s,i); if n==index then local r={s[i]}; if w==2 then r[2]=s[i+1] end; return r end; i=i+w; n=n+1 end; _throw("java.lang.StringIndexOutOfBoundsException") end',
           'local function _unicode_at(s,i) if i<0 then i=i+#s end; if i<0 or i>=#s then _throw("python.IndexError") end; return {s[i+1]} end',
           'local function _matches(t,c) if type(t)=="table" then if t.type==c then return true end; for _,x in ipairs(t.ancestors) do if x==c then return true end end; return false end; local p={ ["javascript.TypeError"]="javascript.Error", ["java.lang.ArithmeticException"]="java.lang.RuntimeException", ["java.lang.NullPointerException"]="java.lang.RuntimeException", ["java.lang.NegativeArraySizeException"]="java.lang.RuntimeException", ["java.lang.ArrayIndexOutOfBoundsException"]="java.lang.IndexOutOfBoundsException", ["java.lang.StringIndexOutOfBoundsException"]="java.lang.IndexOutOfBoundsException", ["java.lang.IndexOutOfBoundsException"]="java.lang.RuntimeException", ["java.lang.RuntimeException"]="java.lang.Exception", ["java.lang.Exception"]="java.lang.Throwable" }; while t do if t==c then return true end; t=p[t] end; return false end',
           'local function _new_heap() local h={sequence=0,elements=0,key_units=0,events={},objects={},dictionaries={},arrays={}}',
           '  local addresses, address_epoch, address_dead, address_count = {}, {}, {}, 0',
           '  local js_objects,js_iterators,js_functions,js_symbols={},{},{},{}; local js_iterator_units,js_accessor_units,js_function_units,js_symbol_units=0,0,0,0; local js_default_prototype,js_iterator_symbol=nil,nil',
           '  function h:js_kind(d) local tags={'+', '.join('['+text(repr(Type(k)))+']='+text(k) for k in ('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','text')+(('bigint',) if has_bigint else ()))+'}; if type(d)~="table" or not tags[d.tag] then error("unsupported JavaScript value") end; local k=tags[d.tag]; if k=="jsobject" and not js_objects[d.value] then error("foreign JavaScript object") end; if k=="jsfunction" and not js_functions[d.value] then error("foreign JavaScript function") end; if k=="jssymbol" and not js_symbols[d.value] then error("foreign JavaScript symbol") end; return k end',
           '  function h:js_truthy(d) local k=self:js_kind(d); if k=="jsundefined" or k=="jsnull" then return false elseif k=="jsobject" or k=="jsfunction" or k=="jssymbol" then return true elseif k=="bool" then return d.value elseif k=="text" then return #d.value>0 elseif k=="f64" then local x=string.unpack(">d",d.value); return x~=0 and x==x else return d.value~=0 end end',
           '  function h:js_typeof(d) local names={jsundefined="undefined",jsnull="object",jsobject="object",jsfunction="function",jssymbol="symbol",bool="boolean",i32="number",f64="number",text="string"}; local x=names[self:js_kind(d)]; local out={}; for i=1,#x do out[i]=string.byte(x,i) end; return out end',
           '  function h:js_to_property_key(d) local k=self:js_kind(d); if k=="text" then return d.value end; local s; if k=="jsundefined" then s="undefined" elseif k=="jsnull" then s="null" elseif k=="bool" then s=d.value and "true" or "false" elseif k=="i32" then s=tostring(d.value) else error("unsupported property key conversion") end; local out={}; for i=1,#s do out[i]=string.byte(s,i) end; return out end',
           '  function h:js_strict_equal(a,b) local ak,bk=self:js_kind(a),self:js_kind(b); if (ak=="i32" or ak=="f64") and (bk=="i32" or bk=="f64") then local x=ak=="f64" and string.unpack(">d",a.value) or a.value; local y=bk=="f64" and string.unpack(">d",b.value) or b.value; return x==y end; if ak~=bk then return false end; if ak=="jsundefined" or ak=="jsnull" then return true end; if ak=="text" then return _equal(a.value,b.value) end; return a.value==b.value end',
           '  function h:js_object_new() if self.sequence>=10000 then error("RESOURCE_LIMIT") end; self.sequence=self.sequence+1; local o={id=self.sequence,properties={},symbol_properties={},symbol_order={},symbol_count=0,order={},prototype=nil}; js_objects[o]=true; self:log({"js_object_new",o.id}); return o end',
           '  local function js_copy(key) local out={}; for i,x in ipairs(key) do out[i]=x end; return out end',
           '  local function js_key(key) local chunks={}; for i,x in ipairs(key) do chunks[i]=string.pack(">I2",x) end; return table.concat(chunks) end',
           '  function h:js_function_new(arity,fn,captures) if self.sequence>=10000 or js_function_units+1+captures>1000000 then error("RESOURCE_LIMIT") end; self.sequence=self.sequence+1; local f={arity=arity,fn=fn}; js_functions[f]=true; js_function_units=js_function_units+1+captures; self:log({"js_function_new",self.sequence}); return {tag='+text(repr(Type('jsfunction')))+',value=f} end',
           '  function h:js_call(fn,receiver,args) if self:js_kind(fn)~="jsfunction" then _throw("javascript.TypeError") end; if fn.value.builtin then return self:js_call_builtin(fn,receiver,args) end; if self:js_kind(receiver)~="jsobject" then error("UNSUPPORTED_FEATURE: JavaScript user function receiver") end; local f=fn.value; local passed={}; for i=1,f.arity do passed[i]=args[i] or {tag='+text(repr(Type('jsundefined')))+'} end; return f.fn(receiver.value,passed) end',
           '  local js_primitive_prototypes={}; local function js_visible(o) if o.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript primitive prototype property") end end; local function js_reject_wrapper_mutation(o) if o.boxed or o.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor") end end',
           '  function h:js_call_builtin(fn,receiver,args) local fk,rk=self:js_kind(fn),self:js_kind(receiver); if fk~="jsfunction" then _throw("javascript.TypeError") end; if not fn.value.builtin then error("UNSUPPORTED_FEATURE: builtin call target") end; local name=fn.value.name; local arg=args[1] or {tag='+text(repr(Type('jsundefined')))+'}; local function boolean(x) return {tag='+text(repr(Type('bool')))+',value=x} end; local sep=string.find(name,"#",1,true); if sep then local category,method=string.sub(name,1,sep-1),string.sub(name,sep+1); local actual,kind=receiver,rk; if rk=="jsobject" then local o=receiver.value; if o.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver") end; if not o.boxed then _throw("javascript.TypeError") end; actual=o.boxed; kind=self:js_kind(actual) end; local matches=category=="String" and kind=="text" or category=="Boolean" and kind=="bool" or category=="Number" and (kind=="i32" or kind=="f64"); if not matches then _throw("javascript.TypeError") end; if method=="valueOf" then return actual end; if method~="toString" then error("UNSUPPORTED_FEATURE") end; if category=="Number" and #args>0 then error("UNSUPPORTED_FEATURE: JavaScript numeric toString radix") end; if kind=="text" then return actual end; if kind=="f64" then error("UNSUPPORTED_FEATURE: JavaScript Number toString f64") end; local result=kind=="bool" and (actual.value and "true" or "false") or tostring(actual.value); local out={}; for i=1,#result do out[i]=string.byte(result,i) end; return {tag='+text(repr(Type('text')))+',value=out} end; if name=="isPrototypeOf" then if self:js_kind(arg)~="jsobject" then return boolean(false) end; if rk=="jsnull" or rk=="jsundefined" then _throw("javascript.TypeError") end; if rk~="jsobject" then error("UNSUPPORTED_FEATURE: primitive receiver boxing") end; local x=arg.value.prototype; while x do if x==receiver.value then return boolean(true) end; x=x.prototype end; return boolean(false) end; if name=="toString" then if rk=="jssymbol" then error("UNSUPPORTED_FEATURE: JavaScript symbol builtin receiver") end; local labels={jsnull="Null",jsundefined="Undefined",jsobject="Object",jsfunction="Function",bool="Boolean",i32="Number",f64="Number",text="String"}; local label=labels[rk]; if rk=="jsobject" then local o=receiver.value; label=o.intrinsic or (o.boxed and labels[self:js_kind(o.boxed)]) or "Object" end; local str="[object "..label.."]"; local out={}; for i=1,#str do out[i]=string.byte(str,i) end; return {tag='+text(repr(Type('text')))+',value=out} end; if rk=="jsnull" or rk=="jsundefined" then _throw("javascript.TypeError") end; if rk~="jsobject" then error("UNSUPPORTED_FEATURE: primitive receiver boxing") end; if name=="valueOf" then return receiver end; if name=="hasOwnProperty" or name=="propertyIsEnumerable" then local key=self:js_to_property_key(arg); local o=receiver.value; js_visible(o); local p=o.properties[js_key(key)]; self:log({"js_property_has",o.id}); return boolean(p~=nil and (name=="hasOwnProperty" or not p.non_enumerable)) end; error("UNSUPPORTED_FEATURE: JavaScript builtin function call") end',
           '  local js_intrinsic_names={'+', '.join('['+text(k)+']={'+', '.join('['+text(','.join(str(ord(c)) for c in n))+']=true' for n in v)+'}' for k,v in PRIMITIVE_PROTOTYPE_NAMES.items())+'}; local function js_visible_key(o,key) if not o.intrinsic or o.properties[js_key(key)] then return end; local names=js_intrinsic_names[o.intrinsic]; if not names or names[table.concat(key,",")] then error("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor") end end; local function js_wrapper_fixed(o,key) if not o.boxed or h:js_kind(o.boxed)~="text" then return false end; if table.concat(key,",")=="108,101,110,103,116,104" then return true end; if #key==0 or #key>7 or #key>1 and key[1]==48 then return false end; local index=0; for _,c in ipairs(key) do if c<48 or c>57 then return false end; index=index*10+c-48 end; return index<#o.boxed.value end; local function js_check_wrapper_key(o,key) if o.intrinsic or js_wrapper_fixed(o,key) then error("UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor") end end',
           '  function h:js_to_object(value) local kind=self:js_kind(value); if kind=="jsobject" then return value.value end; if kind=="jsnull" or kind=="jsundefined" then _throw("javascript.TypeError") end; local category=({text="String",bool="Boolean",i32="Number",f64="Number"})[kind]; if not category then error("UNSUPPORTED_FEATURE: JavaScript primitive wrapper type") end; local str=kind=="text" and value.value or nil; local units=0; if str then if #str+1>1000000 then error("RESOURCE_LIMIT") end; for i=0,#str-1 do units=units+#tostring(i) end; if self.key_units+units+6>1000000 then error("RESOURCE_LIMIT") end end; local proto=self:js_primitive_prototype(category); if str and self.key_units+units+6>1000000 then error("RESOURCE_LIMIT") end; local o=self:js_object_new(); o.prototype=proto; o.boxed=value; if str then local key={108,101,110,103,116,104}; local id=js_key(key); o.order[#o.order+1]=id; o.properties[id]={key=key,value={tag='+text(repr(Type('i32')))+',value=#str},non_enumerable=true}; for i=1,#str do local name=tostring(i-1); key={}; for j=1,#name do key[j]=string.byte(name,j) end; id=js_key(key); o.order[#o.order+1]=id; o.properties[id]={key=key,value={tag='+text(repr(Type('text')))+',value={str[i]}}} end; self.key_units=self.key_units+units+6 end; return o end',
           '  function h:js_object_default_prototype() if js_default_prototype then return js_default_prototype end; local names={"constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"}; local units=0; for _,name in ipairs(names) do units=units+#name end; if self.key_units+units>1000000 then error("RESOURCE_LIMIT") end; local o=self:js_object_new(); for _,name in ipairs(names) do local key={}; for i=1,#name do key[i]=string.byte(name,i) end; local id=js_key(key); o.order[#o.order+1]=id; local fn=name~="__proto__" and {name=name,builtin=true} or nil; if fn then js_functions[fn]=true end; o.properties[id]={key=key,non_enumerable=true,builtin=fn,proto_accessor=name=="__proto__"} end; self.key_units=self.key_units+units; js_default_prototype=o; return o end',
           '  function h:js_set_prototype(o,v) if not js_objects[o] then error("invalid object") end; if o.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation") end; local k=self:js_kind(v); local p; if k=="jsnull" then p=nil elseif k=="jsobject" then p=v.value else _throw("javascript.TypeError") end; if o==js_default_prototype and p~=o.prototype then _throw("javascript.TypeError") end; local x=p; while x do if x==o then _throw("javascript.TypeError") end; x=x.prototype end; self:log({"js_prototype_set",o.id}); o.prototype=p end',
           '  function h:js_set_literal_prototype(o,value) if not js_objects[o] then error("invalid object") end; local k=self:js_kind(value); if k=="jsobject" or k=="jsnull" then self:js_set_prototype(o,value) end end',
           '  local function accessor_units(p) return p and p.accessor and ((p.getter and (p.getter.callback and 1+p.getter.captures or #p.getter) or 0)+(p.setter and (p.setter.callback and 1+p.setter.captures or #p.setter) or 0)) or 0 end',
           '  function h:js_symbol_new(description) local kind=self:js_kind(description); if kind=="jssymbol" then _throw("javascript.TypeError") end; local desc=nil; if kind~="jsundefined" then desc=self:js_to_property_key(description) end; local units=desc and #desc or 0; if self.sequence>=10000 or js_symbol_units+units>1000000 then error("RESOURCE_LIMIT") end; self.sequence=self.sequence+1; local symbol={id=self.sequence}; js_symbols[symbol]=true; js_symbol_units=js_symbol_units+units; self:log({"js_symbol_new",symbol.id}); return {tag='+text(repr(Type('jssymbol')))+',value=symbol} end; function h:js_symbol_iterator() if not js_iterator_symbol then local value=self:js_symbol_new({tag='+text(repr(Type('text')))+',value={83,121,109,98,111,108,46,105,116,101,114,97,116,111,114}}); js_iterator_symbol=value.value end; return {tag='+text(repr(Type('jssymbol')))+',value=js_iterator_symbol} end; function h:js_to_property_key_value(value) if self:js_kind(value)=="jssymbol" then return value end; return {tag='+text(repr(Type('text')))+',value=self:js_to_property_key(value)} end; local function js_symbol_key(key) if h:js_kind(key)~="jssymbol" then error("invalid symbol key") end; return key.value end',
           '  function h:js_object_get_property(o,k) local t=self:js_kind(k); if t=="jssymbol" then return self:js_object_get_symbol(o,k) elseif t=="text" then return self:js_object_get(o,k.value) end; error("invalid property key") end; function h:js_object_has_property(o,k,own) local t=self:js_kind(k); if t=="jssymbol" then return self:js_object_has_symbol(o,k,own) elseif t=="text" then return self:js_object_has(o,k.value,own) end; error("invalid property key") end; function h:js_object_delete_property(o,k) local t=self:js_kind(k); if t=="jssymbol" then return self:js_object_delete_symbol(o,k) elseif t=="text" then return self:js_object_delete(o,k.value) end; error("invalid property key") end; function h:js_object_set_property(o,k,v,define) local t=self:js_kind(k); if t=="jssymbol" then return self:js_object_set_symbol(o,k,v,define) elseif t=="text" then if define then return self:js_object_define_data(o,k.value,v) else return self:js_object_set(o,k.value,v) end end; error("invalid property key") end; function h:js_object_define_callable_property_accessor(o,k,mode,callback,captures) local t=self:js_kind(k); if t=="jssymbol" then return self:js_object_define_callable_symbol_accessor(o,k,mode,callback,captures) elseif t=="text" then return self:js_object_define_callable_accessor(o,k.value,mode,callback,captures) end; error("invalid property key") end',
           '  function h:js_object_get_symbol(o,key) local symbol=js_symbol_key(key); if symbol==js_iterator_symbol then return self:js_object_get_iterator_symbol(o) end; if not js_objects[o] then error("invalid object") end; local x=o; while x do if x.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") end; local p=x.symbol_properties[symbol]; if p then self:log({"js_symbol_get",o.id,symbol.id}); if p.accessor then if p.getter then return p.getter.callback(o) end; return {tag='+text(repr(Type('jsundefined')))+'} end; return p.value end; x=x.prototype end; self:log({"js_symbol_get",o.id,symbol.id}); return {tag='+text(repr(Type('jsundefined')))+'} end; function h:js_object_has_symbol(o,key,own) local symbol=js_symbol_key(key); if symbol==js_iterator_symbol then if own then return self:js_object_has_own_iterator_symbol(o) end; return self:js_object_has_iterator_symbol(o) end; if not js_objects[o] then error("invalid object") end; local x=o; local found=false; while x do if x.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") end; if x.symbol_properties[symbol] then found=true; break end; if own then break end; x=x.prototype end; self:log({"js_symbol_has",o.id,symbol.id,own}); return found end',
           '  function h:js_object_set_symbol(o,key,value,define) local symbol=js_symbol_key(key); if symbol==js_iterator_symbol then if define then self:js_object_define_iterator_symbol(o,value) else self:js_object_set_iterator_symbol(o,value) end; return end; if not js_objects[o] then error("invalid object") end; js_reject_wrapper_mutation(o); if not define then local x=o; while x do if x.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") end; local p=x.symbol_properties[symbol]; if p then if p.accessor then self:log({"js_symbol_set",o.id,symbol.id}); if p.setter then p.setter.callback(o,value) end; return end; break end; x=x.prototype end end; local old=o.symbol_properties[symbol]; local fresh=not old; if fresh and (#o.order+o.symbol_count+(o.iterator_symbol and 1 or 0)>=1000000 or self.key_units+1>1000000) then error("RESOURCE_LIMIT") end; self:log({define and "js_symbol_define" or "js_symbol_set",o.id,symbol.id}); o.symbol_properties[symbol]={value=value}; if fresh then self.key_units=self.key_units+1; o.symbol_count=o.symbol_count+1; table.insert(o.symbol_order,symbol) else js_accessor_units=js_accessor_units-accessor_units(old) end end; function h:js_object_delete_symbol(o,key) local symbol=js_symbol_key(key); if symbol==js_iterator_symbol then return self:js_object_delete_iterator_symbol(o) end; if not js_objects[o] then error("invalid object") end; js_reject_wrapper_mutation(o); self:log({"js_symbol_delete",o.id,symbol.id}); local old=o.symbol_properties[symbol]; if old then o.symbol_properties[symbol]=nil; for i,x in ipairs(o.symbol_order) do if x==symbol then table.remove(o.symbol_order,i); break end end; o.symbol_count=o.symbol_count-1; self.key_units=self.key_units-1; js_accessor_units=js_accessor_units-accessor_units(old) end; return true end',
           '  function h:js_object_define_callable_symbol_accessor(o,key,mode,callback,captures) local symbol=js_symbol_key(key); if symbol==js_iterator_symbol then self:js_object_define_callable_iterator_accessor(o,mode,callback,captures); return end; if not js_objects[o] then error("invalid object") end; js_reject_wrapper_mutation(o); local old=o.symbol_properties[symbol]; local fresh=not old; if fresh and (#o.order+o.symbol_count+(o.iterator_symbol and 1 or 0)>=1000000 or self.key_units+1>1000000) then error("RESOURCE_LIMIT") end; local p={accessor=true,getter=old and old.accessor and old.getter or nil,setter=old and old.accessor and old.setter or nil}; local target={callback=callback,captures=captures}; if mode=="get" then p.getter=target else p.setter=target end; local units=js_accessor_units-accessor_units(old)+accessor_units(p); if units>1000000 then error("RESOURCE_LIMIT") end; self:log({"js_symbol_accessor",o.id,symbol.id,mode}); o.symbol_properties[symbol]=p; if fresh then self.key_units=self.key_units+1; o.symbol_count=o.symbol_count+1; table.insert(o.symbol_order,symbol) end; js_accessor_units=units end',
           '  function h:js_object_get(o,key,depth) depth=depth or 0; if depth>128 then error("RESOURCE_LIMIT") end; if not js_objects[o] then error("invalid object") end; local id=js_key(key); local x=o; while x do js_visible_key(x,key); local p=x.properties[id]; if p then self:log({"js_property_get",o.id}); if p.builtin then return {tag='+text(repr(Type('jsfunction')))+',value=p.builtin} end; if p.proto_accessor then if o.prototype then return {tag='+text(repr(Type('jsobject')))+',value=o.prototype} end; return {tag='+text(repr(Type('jsnull')))+'} end; if p.accessor then if p.getter then if p.getter.callback then return self:js_receiver_get(p.getter,{tag='+text(repr(Type('jsobject')))+',value=o}) end; return self:js_object_get(o,p.getter,depth+1) end; return {tag='+text(repr(Type('jsundefined')))+'} end; return p.value end; x=x.prototype end; self:log({"js_property_get",o.id}); return {tag='+text(repr(Type('jsundefined')))+'} end',
           '  function h:js_object_has(o,key,own) if not js_objects[o] then error("invalid object") end; local id=js_key(key); local x=o; local found=false; while x do js_visible_key(x,key); if x.properties[id] then found=true; break end; if own then break end; x=x.prototype end; self:log({"js_property_has",o.id}); return found end',
           '  local function fresh_property(o,key) if not js_objects[o] then error("invalid object") end; js_check_wrapper_key(o,key); local id=js_key(key); local fresh=not o.properties[id]; if fresh and (#o.order+o.symbol_count+(o.iterator_symbol and 1 or 0)>=1000000 or h.key_units+#key>1000000) then error("RESOURCE_LIMIT") end; return id,fresh end',
           '  local function add_property(o,key,id,fresh) if fresh then o.order[#o.order+1]=id; h.key_units=h.key_units+#key end end',
           '  function h:js_object_get_property_receiver(o,key,receiver) local kk=self:js_kind(key); if kk=="text" then return self:js_object_get_receiver(o,key.value,receiver) end; local symbol=js_symbol_key(key); if not js_objects[o] then error("invalid object") end; local kind=self:js_kind(receiver); local x=o; while x do if x.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") end; local p; if symbol==js_iterator_symbol then p=x.iterator_symbol else p=x.symbol_properties[symbol] end; if p then self:log({"js_symbol_get",o.id,symbol.id}); if p.accessor then if not p.getter then return {tag='+text(repr(Type('jsundefined')))+'} end; if p.getter.callback then return self:js_receiver_get(p.getter,receiver) end; if kind~="jsobject" then error("UNSUPPORTED_FEATURE: legacy primitive receiver") end; return self:js_object_get(receiver.value,p.getter) end; if symbol==js_iterator_symbol then return p else return p.value end end; x=x.prototype end; self:log({"js_symbol_get",o.id,symbol.id}); return {tag='+text(repr(Type('jsundefined')))+'} end',
           '  function h:js_object_set_property_receiver(o,key,value,receiver) local kk=self:js_kind(key); if kk=="text" then return self:js_object_set_receiver(o,key.value,value,receiver) end; local symbol=js_symbol_key(key); if not js_objects[o] then error("invalid object") end; local kind=self:js_kind(receiver); self:js_kind(value); local x=o; while x do if x.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") end; local p; if symbol==js_iterator_symbol then p=x.iterator_symbol else p=x.symbol_properties[symbol] end; if p then if p.accessor then self:log({"js_symbol_set",o.id,symbol.id}); if not p.setter then return false end; if p.setter.callback then self:js_receiver_set(p.setter,receiver,value) else if kind~="jsobject" then error("UNSUPPORTED_FEATURE: legacy primitive receiver") end; self:js_object_set(receiver.value,p.setter,value) end; return true end; break end; x=x.prototype end; if kind~="jsobject" then return false end; local target=receiver.value; local prior; if symbol==js_iterator_symbol then prior=target.iterator_symbol else prior=target.symbol_properties[symbol] end; if prior and prior.accessor then return false end; self:js_object_set_symbol(target,key,value,true); return true end',
           '  function h:js_primitive_prototype(category) local proto=js_primitive_prototypes[category]; if not proto then local root=self:js_object_default_prototype(); if self.key_units+15>1000000 then error("RESOURCE_LIMIT") end; proto=self:js_object_new(); proto.prototype=root; proto.intrinsic=category; for _,method in ipairs({"toString","valueOf"}) do local key={}; for i=1,#method do key[i]=string.byte(method,i) end; local id=js_key(key); local fn={name=category.."#"..method,builtin=true}; js_functions[fn]=true; proto.order[#proto.order+1]=id; proto.properties[id]={key=key,builtin=fn,non_enumerable=true} end; self.key_units=self.key_units+15; js_primitive_prototypes[category]=proto end; return proto end',
           '  function h:js_receiver_this(callback,receiver) local kind=self:js_kind(receiver); if callback.this_mode=="sloppy" and kind~="jsobject" then if kind=="jsnull" or kind=="jsundefined" then error("UNSUPPORTED_FEATURE: sloppy global this") end; return {tag='+text(repr(Type('jsobject')))+',value=self:js_to_object(receiver)} end; return receiver end',
           '  function h:js_receiver_get(callback,receiver) if callback.this_mode then return callback.callback(self:js_receiver_this(callback,receiver)) end; if self:js_kind(receiver)~="jsobject" then error("UNSUPPORTED_FEATURE: legacy primitive receiver") end; return callback.callback(receiver.value) end',
           '  function h:js_receiver_set(callback,receiver,value) if callback.this_mode then return callback.callback(self:js_receiver_this(callback,receiver),value) end; if self:js_kind(receiver)~="jsobject" then error("UNSUPPORTED_FEATURE: legacy primitive receiver") end; return callback.callback(receiver.value,value) end',
           '  function h:js_object_define_receiver_accessor(o,key,mode,callback,captures,this_mode) local id,fresh=fresh_property(o,key); local old=o.properties[id]; local p={key=js_copy(key),accessor=true,getter=old and old.accessor and old.getter or nil,setter=old and old.accessor and old.setter or nil}; local target={callback=callback,captures=captures,this_mode=this_mode}; if mode=="get" then p.getter=target else p.setter=target end; local units=js_accessor_units-accessor_units(old)+accessor_units(p); if units>1000000 then error("RESOURCE_LIMIT") end; self:log({"js_accessor_define",o.id}); add_property(o,key,id,fresh); o.properties[id]=p; js_accessor_units=units end',
           '  function h:js_object_get_receiver(o,key,receiver) if not js_objects[o] then error("invalid object") end; local kind=self:js_kind(receiver); local id=js_key(key); local x=o; while x do js_visible_key(x,key); local p=x.properties[id]; if p then self:log({"js_property_get",o.id}); if p.builtin then return {tag='+text(repr(Type('jsfunction')))+',value=p.builtin} end; if p.proto_accessor then if kind~="jsobject" then error("UNSUPPORTED_FEATURE: primitive prototype receiver") end; local parent=receiver.value.prototype; if parent then return {tag='+text(repr(Type('jsobject')))+',value=parent} end; return {tag='+text(repr(Type('jsnull')))+'} end; if p.accessor then if not p.getter then return {tag='+text(repr(Type('jsundefined')))+'} end; if p.getter.callback then return self:js_receiver_get(p.getter,receiver) end; if kind~="jsobject" then error("UNSUPPORTED_FEATURE: legacy primitive receiver") end; return self:js_object_get(receiver.value,p.getter) end; return p.value end; x=x.prototype end; self:log({"js_property_get",o.id}); return {tag='+text(repr(Type('jsundefined')))+'} end',
           '  function h:js_object_set_receiver(o,key,value,receiver) if not js_objects[o] then error("invalid object") end; local kind=self:js_kind(receiver); self:js_kind(value); local id=js_key(key); local x=o; while x do js_visible_key(x,key); local p=x.properties[id]; if p then if p.proto_accessor then error("UNSUPPORTED_FEATURE: prototype receiver") end; if p.accessor then self:log({"js_property_set",o.id}); if not p.setter then return false end; if p.setter.callback then self:js_receiver_set(p.setter,receiver,value) else if kind~="jsobject" then error("UNSUPPORTED_FEATURE: legacy primitive receiver") end; self:js_object_set(receiver.value,p.setter,value) end; return true end; break end; x=x.prototype end; if kind~="jsobject" then return false end; local target=receiver.value; local prior=target.properties[id]; if prior and (prior.accessor or prior.proto_accessor) then return false end; if prior and prior.builtin then error("UNSUPPORTED_FEATURE: builtin descriptor") end; local non_enumerable=prior and prior.non_enumerable; self:js_object_define_data(target,key,value); if non_enumerable then target.properties[id].non_enumerable=true end; return true end',
           '  function h:js_primitive_fixed(value,key) if self:js_kind(value)~="text" then return false end; local str=value.value; if #key==6 and table.concat(key,",")=="108,101,110,103,116,104" then return true end; if #key==0 or #key>7 or (#key>1 and key[1]==48) then return false end; local index=0; for _,x in ipairs(key) do if x<48 or x>57 then return false end; index=index*10+x-48 end; return index<#str end',
           '  function h:js_primitive_category(kind) local category=({text="String",bool="Boolean",i32="Number",f64="Number",bigint="BigInt"})[kind]; if not category then error("UNSUPPORTED_FEATURE: primitive prototype") end; return category end',
           '  function h:js_primitive_get_receiver(value,key) local kind=self:js_kind(value); if kind=="jsobject" then return self:js_object_get(value.value,key) end; if kind=="jsnull" or kind=="jsundefined" then _throw("javascript.TypeError") end; if self:js_primitive_fixed(value,key) then if #key==6 and table.concat(key,",")=="108,101,110,103,116,104" then return {tag='+text(repr(Type('i32')))+',value=#value.value} end; local index=0; for _,x in ipairs(key) do index=index*10+x-48 end; return {tag='+text(repr(Type('text')))+',value={value.value[index+1]}} end; return self:js_object_get_receiver(self:js_primitive_prototype(self:js_primitive_category(kind)),key,value) end',
           '  function h:js_primitive_set_receiver(receiver,key,value) local kind=self:js_kind(receiver); self:js_kind(value); if kind=="jsobject" then return self:js_object_set_receiver(receiver.value,key,value,receiver) end; if kind=="jsnull" or kind=="jsundefined" then _throw("javascript.TypeError") end; if self:js_primitive_fixed(receiver,key) then return false end; return self:js_object_set_receiver(self:js_primitive_prototype(self:js_primitive_category(kind)),key,value,receiver) end',
           '  function h:js_object_set(o,key,value,depth) depth=depth or 0; if depth>128 then error("RESOURCE_LIMIT") end; if not js_objects[o] then error("invalid object") end; js_check_wrapper_key(o,key); local id=js_key(key); local x=o; while x do js_visible_key(x,key); local p=x.properties[id]; if p then if p.proto_accessor then self:log({"js_property_set",o.id}); local kind=self:js_kind(value); if kind=="jsobject" or kind=="jsnull" then self:js_set_prototype(o,value) end; return end; if p.accessor then self:log({"js_property_set",o.id}); if p.setter then if p.setter.callback then self:js_receiver_set(p.setter,{tag='+text(repr(Type('jsobject')))+',value=o},value) else self:js_object_set(o,p.setter,value,depth+1) end end; return end; break end; x=x.prototype end; local _,fresh=fresh_property(o,key); self:log({"js_property_set",o.id}); add_property(o,key,id,fresh); local old=o.properties[id]; o.properties[id]={key=js_copy(key),value=value,non_enumerable=old and old.non_enumerable} end',
           '  function h:js_object_define_data(o,key,value) local id,fresh=fresh_property(o,key); local old=o.properties[id]; self:log({"js_property_define",o.id}); add_property(o,key,id,fresh); o.properties[id]={key=js_copy(key),value=value}; js_accessor_units=js_accessor_units-accessor_units(old) end',
           '  function h:js_object_define_forward_accessor(o,key,mode,field) local id,fresh=fresh_property(o,key); local old=o.properties[id]; local p={key=js_copy(key),accessor=true,getter=old and old.accessor and old.getter or nil,setter=old and old.accessor and old.setter or nil}; if mode=="get" then p.getter=js_copy(field) else p.setter=js_copy(field) end; local units=js_accessor_units-accessor_units(old)+accessor_units(p); if units>1000000 then error("RESOURCE_LIMIT") end; self:log({"js_accessor_define",o.id}); add_property(o,key,id,fresh); o.properties[id]=p; js_accessor_units=units end',
           '  function h:js_object_define_callable_accessor(o,key,mode,callback,captures) local id,fresh=fresh_property(o,key); local old=o.properties[id]; local p={key=js_copy(key),accessor=true,getter=old and old.accessor and old.getter or nil,setter=old and old.accessor and old.setter or nil}; local target={callback=callback,captures=captures}; if mode=="get" then p.getter=target else p.setter=target end; local units=js_accessor_units-accessor_units(old)+accessor_units(p); if units>1000000 then error("RESOURCE_LIMIT") end; self:log({"js_accessor_define",o.id}); add_property(o,key,id,fresh); o.properties[id]=p; js_accessor_units=units end',
           '  function h:js_object_delete(o,key) if not js_objects[o] then error("invalid object") end; if o.intrinsic then error("UNSUPPORTED_FEATURE: JavaScript intrinsic descriptor") end; local id=js_key(key); self:log({"js_property_delete",o.id}); if js_wrapper_fixed(o,key) then return false end; local old=o.properties[id]; if old then js_accessor_units=js_accessor_units-accessor_units(old); o.properties[id]=nil; self.key_units=self.key_units-#key; for i,x in ipairs(o.order) do if x==id then table.remove(o.order,i); break end end end; return true end',
           '  local function js_index(key) if #key==0 or #key>10 or (#key>1 and key[1]==48) then return nil end; local n=0; for _,x in ipairs(key) do if x<48 or x>57 then return nil end; n=n*10+x-48 end; if n>=4294967295 then return nil end; return n end',
           '  function h:js_object_symbol_keys(o) if not js_objects[o] then error("invalid object") end; js_visible(o); local keys={}; for _,symbol in ipairs(o.symbol_order) do if symbol==false then keys[#keys+1]=self:js_symbol_iterator() else keys[#keys+1]={tag='+text(repr(Type('jssymbol')))+',value=symbol} end end; if self.sequence>=10000 or js_iterator_units+#keys>1000000 then error("RESOURCE_LIMIT") end; self.sequence=self.sequence+1; local it={id=self.sequence,keys=keys,index=1,done=false,symbol_keys=true}; js_iterators[it]=true; js_iterator_units=js_iterator_units+#keys; self:log({"js_symbol_keys_iterator",o.id}); return it end',
           '  function h:js_object_keys(o) if not js_objects[o] then error("invalid object") end; js_visible(o); local numeric,other={},{}; local units=0; for _,id in ipairs(o.order) do local p=o.properties[id]; if not p.non_enumerable then local key=p.key; units=units+#key+1; local n=js_index(key); if n then numeric[#numeric+1]={n=n,key=key} else other[#other+1]=key end end end; if self.sequence>=10000 or js_iterator_units+units>1000000 then error("RESOURCE_LIMIT") end; table.sort(numeric,function(a,b) return a.n<b.n end); local keys={}; for _,x in ipairs(numeric) do keys[#keys+1]=js_copy(x.key) end; for _,key in ipairs(other) do keys[#keys+1]=js_copy(key) end; self.sequence=self.sequence+1; local it={id=self.sequence,keys=keys,index=1,done=false}; js_iterators[it]=true; js_iterator_units=js_iterator_units+units; self:log({"js_keys_iterator",o.id}); return it end',
           '  function h:js_object_get_iterator_symbol(o) if not js_objects[o] then error("invalid object") end; local x=o; while x do js_visible(x); if x.iterator_symbol then self:log({"js_iterator_symbol_get",o.id}); local value=x.iterator_symbol; if value.accessor then if value.getter then return value.getter.callback(o) end; return {tag='+text(repr(Type('jsundefined')))+'} end; return value end; x=x.prototype end; self:log({"js_iterator_symbol_get",o.id}); return {tag='+text(repr(Type('jsundefined')))+'} end',
           '  function h:js_object_get_prototype(o) if not js_objects[o] then error("invalid object") end; self:log({"js_prototype_get",o.id}); if o.prototype then return {tag='+text(repr(Type('jsobject')))+',value=o.prototype} end; return {tag='+text(repr(Type('jsnull')))+'} end',
           '  function h:js_object_has_iterator_symbol(o) if not js_objects[o] then error("invalid object") end; local x=o; local found=false; while x do js_visible(x); if x.iterator_symbol then found=true; break end; x=x.prototype end; self:log({"js_iterator_symbol_has_inherited",o.id}); return found end',
           '  function h:js_object_has_own_iterator_symbol(o) if not js_objects[o] then error("invalid object") end; js_visible(o); self:log({"js_iterator_symbol_has",o.id}); return o.iterator_symbol~=nil end',
           '  function h:js_object_set_iterator_symbol(o,v) if not js_objects[o] then error("invalid object") end; js_reject_wrapper_mutation(o); local x=o; while x do js_visible(x); local descriptor=x.iterator_symbol; if descriptor and descriptor.accessor then self:log({"js_iterator_symbol_set",o.id}); if descriptor.setter then descriptor.setter.callback(o,v) end; return end; if descriptor then break end; x=x.prototype end; if not o.iterator_symbol and (#o.order+o.symbol_count>=1000000 or self.key_units+1>1000000) then error("RESOURCE_LIMIT") end; self:log({"js_iterator_symbol_set",o.id}); if not o.iterator_symbol then self.key_units=self.key_units+1; table.insert(o.symbol_order,false) end; o.iterator_symbol=v end',
           '  function h:js_object_delete_iterator_symbol(o) if not js_objects[o] then error("invalid object") end; js_reject_wrapper_mutation(o); self:log({"js_iterator_symbol_delete",o.id}); if o.iterator_symbol then js_accessor_units=js_accessor_units-accessor_units(o.iterator_symbol); o.iterator_symbol=nil; for i,x in ipairs(o.symbol_order) do if x==false then table.remove(o.symbol_order,i); break end end; self.key_units=self.key_units-1 end; return true end',
           '  function h:js_object_define_iterator_symbol(o,v) if not js_objects[o] then error("invalid object") end; js_reject_wrapper_mutation(o); local old=o.iterator_symbol; if not old and (#o.order+o.symbol_count>=1000000 or self.key_units+1>1000000) then error("RESOURCE_LIMIT") end; self:log({"js_iterator_symbol_define",o.id}); if not old then self.key_units=self.key_units+1; table.insert(o.symbol_order,false) end; js_accessor_units=js_accessor_units-accessor_units(old); o.iterator_symbol=v end',
           '  function h:js_object_define_callable_iterator_accessor(o,mode,callback,captures) if not js_objects[o] then error("invalid object") end; js_reject_wrapper_mutation(o); local old=o.iterator_symbol; local fresh=not old; if fresh and (#o.order+o.symbol_count>=1000000 or self.key_units+1>1000000) then error("RESOURCE_LIMIT") end; local p={accessor=true,getter=old and old.accessor and old.getter or nil,setter=old and old.accessor and old.setter or nil}; local target={callback=callback,captures=captures}; if mode=="get" then p.getter=target else p.setter=target end; local units=js_accessor_units-accessor_units(old)+accessor_units(p); if units>1000000 then error("RESOURCE_LIMIT") end; self:log({"js_iterator_symbol_accessor",o.id}); if fresh then self.key_units=self.key_units+1; table.insert(o.symbol_order,false) end; js_accessor_units=units; o.iterator_symbol=p end',
           '  function h:js_primitive_get(value,key) local kind=self:js_kind(value); if kind=="jsobject" then return self:js_object_get(value.value,key) end; if kind=="jsnull" or kind=="jsundefined" then _throw("javascript.TypeError") end; if (kind=="bool" or kind=="i32" or kind=="f64") and #key>0 and #key<=7 and (#key==1 or key[1]~=48) then local digits=true; for _,x in ipairs(key) do if x<48 or x>57 then digits=false end end; if digits then return self:js_primitive_get({tag='+text(repr(Type('text')))+',value={}},key) end end; if kind=="text" then local str=value.value; if #key==6 and table.concat(key,",")=="108,101,110,103,116,104" then return {tag='+text(repr(Type('i32')))+',value=#str} end; if #key>0 and #key<=7 and (#key==1 or key[1]~=48) then local index=0; local valid=true; for _,x in ipairs(key) do if x<48 or x>57 then valid=false; break end; index=index*10+x-48 end; if valid and index<#str then return {tag='+text(repr(Type('text')))+',value={str[index+1]}} end; if valid and (not js_default_prototype or not js_default_prototype.properties[js_key(key)]) then return {tag='+text(repr(Type('jsundefined')))+'} end; if valid then local p=js_default_prototype.properties[js_key(key)]; if p and not p.accessor and not p.builtin and not p.proto_accessor and p.value then return p.value end end end end; error("UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing") end',
           '  function h:js_require_object(v) if self:js_kind(v)~="jsobject" then _throw("javascript.TypeError") end; if not js_objects[v.value] then error("invalid object") end; return v.value end',
           '  function h:js_iterator_from_object(o) if not js_objects[o] then error("invalid object") end; local next_value=self:js_object_get(o,{110,101,120,116}); local function receiver(x) return {tag='+text(repr(Type('jsobject')))+',value=x} end; return self:js_user_iterator_new(o,function(x) return self:js_call(next_value,receiver(x),{}) end,function(x) local close=self:js_object_get(x,{114,101,116,117,114,110}); local kind=self:js_kind(close); if kind=="jsundefined" or kind=="jsnull" then return receiver(x) end; return self:js_call(close,receiver(x),{}) end,0) end',
           '  function h:js_user_iterator_new(receiver,next_fn,close_fn,captures) if not js_objects[receiver] then error("invalid object") end; if self.sequence>=10000 or js_iterator_units+1+captures>1000000 then error("RESOURCE_LIMIT") end; self.sequence=self.sequence+1; local it={id=self.sequence,receiver=receiver,next_fn=next_fn,close_fn=close_fn,done=false}; js_iterators[it]=true; js_iterator_units=js_iterator_units+1+captures; self:log({"js_user_iterator",receiver.id}); return it end',
           '  function h:js_iterator_next(it) if not js_iterators[it] then error("invalid iterator") end; self:log({"js_iterator_next",it.id}); if it.next_fn then if it.done then return {tag='+text(repr(Type('jsundefined')))+'} end; local result=it.next_fn(it.receiver); if self:js_kind(result)~="jsobject" then _throw("javascript.TypeError") end; local obj=result.value; if self:js_truthy(self:js_object_get(obj,{100,111,110,101})) then it.done=true; return {tag='+text(repr(Type('jsundefined')))+'} end; return self:js_object_get(obj,{118,97,108,117,101}) end; if it.done or it.index>#it.keys then it.done=true; return {tag='+text(repr(Type('jsundefined')))+'} end; local key=it.keys[it.index]; it.index=it.index+1; if it.symbol_keys then return key end; return {tag='+text(repr(Type('text')))+',value=key} end',
           '  function h:js_iterator_done(it) if not js_iterators[it] then error("invalid iterator") end; return it.done end',
           '  function h:js_iterator_close(it) if not js_iterators[it] then error("invalid iterator") end; self:log({"js_iterator_close",it.id}); local was_done=it.done; it.done=true; if not was_done and it.close_fn then local result=it.close_fn(it.receiver); if self:js_kind(result)~="jsobject" then _throw("javascript.TypeError") end end; it.done=true end',
           '  local field_types={'+', '.join('['+text(cid)+']={'+', '.join('['+text(name)+']='+text(t.kind) for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'}' for cid,fields in classes.items())+'}',
           '  local owned_roots,owned_graphs,owned_edges={},{},{}; local owned_layouts={'+', '.join('['+text(cid)+']={'+', '.join(text(name) for name,t in fields.items() if t.kind=='ref')+'}' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'}',
           '  function h:check_owned_alive(o) if owned_roots[o] and address_dead[o] then _throw("c.UndefinedBehavior") end end',
           '  function h:claim_owned(roots) local plans,owners,edges={},{},{}; for _,root in ipairs(roots) do if not plans[root] then local pending,nodes={root},{}; while #pending>0 do local o=table.remove(pending); if not self.objects[o] then error("invalid owned object") end; if address_dead[o] then _throw("c.UndefinedBehavior") end; if nodes[o] then error("aliased subobject") end; local owner=owned_roots[o] or owners[o]; if owner and owner~=root then error("subobject already owned") end; nodes[o]=true; owners[o]=root; local fields=owned_layouts[o.kind]; if not fields then error("unsupported owned layout") end; for _,field in ipairs(fields) do local child=o.fields[field]; if not self.objects[child] then error("invalid owned subobject") end; edges[o]=edges[o] or {}; edges[o][field]=true; pending[#pending+1]=child end end; local old=owned_graphs[root]; if old then for o in pairs(old) do if not nodes[o] then error("owned graph changed") end end; for o in pairs(nodes) do if not old[o] then error("owned graph changed") end end end; plans[root]=nodes end end; for o,root in pairs(owners) do owned_roots[o]=root end; for root,nodes in pairs(plans) do owned_graphs[root]=nodes end; for o,fields in pairs(edges) do owned_edges[o]=owned_edges[o] or {}; for f in pairs(fields) do owned_edges[o][f]=true end end end',
           '  function h:log(e) if #self.events>=100000 then error("RESOURCE_LIMIT") end; self.events[#self.events+1]=e end',
           '  function h:object_class(o) if not o then _throw("java.lang.NullPointerException") end; return o.kind end',
           '  function h:allocate(kind,fields) if self.sequence>=10000 then error("RESOURCE_LIMIT") end; self.sequence=self.sequence+1; local o={id=self.sequence,kind=kind,fields=fields}; self.objects[o]=true; self:log({"allocate",o.id,kind}); return o end',
           '  function h:load(o,f) if not o then _throw("java.lang.NullPointerException") end; self:check_owned_alive(o); self:log({"load",o.id,f}); return o.fields[f] end',
           '  function h:store(o,f,v) if not o then _throw("java.lang.NullPointerException") end; self:check_owned_alive(o); if owned_edges[o] and owned_edges[o][f] and o.fields[f]~=v then error("owned subobject cannot be rebound") end; self:log({"store",o.id,f}); o.fields[f]=v end',
           '  function h:dict_new(kind) if self.sequence>=10000 then error("RESOURCE_LIMIT") end; self.sequence=self.sequence+1; local d={id=self.sequence,kind=kind,values={},present={},keys={},order={},n=0}; self.dictionaries[d]=true; self:log({"dict_new",d.id}); return d end',
           '  function h:dict_length(d) if not d then _throw("java.lang.NullPointerException") end; self:log({"dict_length",d.id}); return d.n end',
           '  function h:dict_key_at(d,i) if not d then _throw("java.lang.NullPointerException") end; if i<0 or i>=d.n then _throw("python.IndexError") end; self:log({"dict_key_at",d.id,i}); local result={}; for j,x in ipairs(d.keys[d.order[i+1]]) do result[j]=x end; return result end',
           '  function h:dict_contains(d,k) if not d then _throw("java.lang.NullPointerException") end; self:log({"dict_contains",d.id,k}); return not not d.present[table.concat(k,",")] end',
           '  function h:dict_get(d,k) if not d then _throw("java.lang.NullPointerException") end; local key=table.concat(k,","); if not d.present[key] then _throw("python.KeyError") end; self:log({"dict_get",d.id,k}); return d.values[key] end',
           '  function h:dict_set(d,k,v) if not d then _throw("java.lang.NullPointerException") end; local key=table.concat(k,","); local fresh=not d.present[key]; if fresh and (self.elements>=1000000 or self.key_units+#k>1000000) then error("RESOURCE_LIMIT") end; self:log({"dict_set",d.id,k}); d.values[key]=v; d.present[key]=true; if fresh then d.n=d.n+1; d.order[d.n]=key; d.keys[key]={table.unpack(k)}; self.elements=self.elements+1; self.key_units=self.key_units+#k end end',
           '  function h:dict_delete(d,k) if not d then _throw("java.lang.NullPointerException") end; local key=table.concat(k,","); if not d.present[key] then _throw("python.KeyError") end; self:log({"dict_delete",d.id,k}); d.values[key]=nil; d.present[key]=nil; d.keys[key]=nil; for i,x in ipairs(d.order) do if x==key then table.remove(d.order,i); break end end; d.n=d.n-1; self.elements=self.elements-1; self.key_units=self.key_units-#k end',
           '  function h:array_new(kind,n) if n<0 then _throw("java.lang.NegativeArraySizeException") end; if n>1000000 or self.elements+n>1000000 or self.sequence>=10000 then error("RESOURCE_LIMIT") end; local value=nil; if kind=="bool" then value=false elseif kind=="i32" or kind=="i64" then value=0 elseif kind=="f64" then value=string.rep(string.char(0),8) elseif kind=="dynamic" then value={tag='+text(repr(Type('bool')))+',value=false} end; self.sequence=self.sequence+1; self.elements=self.elements+n; local a={id=self.sequence,kind=kind,n=n,values={}}; self.arrays[a]=true; for i=1,n do a.values[i]=value end; self:log({"array_new",a.id,n}); return a end',
           '  function h:array_length(a) if not a then _throw("java.lang.NullPointerException") end; self:log({"array_length",a.id}); return a.n end',
           '  function h:check(a,i) if not a then _throw("java.lang.NullPointerException") end; if i<0 or i>=a.n then _throw("java.lang.ArrayIndexOutOfBoundsException") end end',
           '  function h:array_load(a,i) self:check(a,i); self:log({"array_load",a.id,i}); return a.values[i+1] end',
           '  local function address_mint(base,field,offset,kind) if address_dead[base] then _throw("c.UndefinedBehavior") end; if address_count>=10000 then error("RESOURCE_LIMIT") end; local p={}; addresses[p]={base=base,field=field,offset=offset,kind=kind,epoch=address_epoch[base] or 0}; address_count=address_count+1; return p end',
           '  function h:address_known(p) return addresses[p]~=nil end',
           '  function h:address_is(p,kind) local a=addresses[p]; return a~=nil and a.kind==kind end',
           '  function h:address_check(p) if not p then _throw("c.UndefinedBehavior") end; local a=addresses[p]; if not a then error("invalid address") end; if address_dead[a.base] or (address_epoch[a.base] or 0)~=a.epoch then _throw("c.UndefinedBehavior") end; local n=a.field and 1 or a.base.n; if a.offset<0 or a.offset>n then _throw("c.UndefinedBehavior") end; return {base=a.base,field=a.field,offset=a.offset,kind=a.kind,epoch=a.epoch},n end',
           '  function h:address_array(a,i) if not a then _throw("c.UndefinedBehavior") end; if not self.arrays[a] then error("foreign array") end; if i<0 or i>a.n then _throw("c.UndefinedBehavior") end; return address_mint(a,nil,i,a.kind) end',
           '  function h:address_field(o,f) if not o then _throw("c.UndefinedBehavior") end; if not self.objects[o] or not field_types[o.kind] or not field_types[o.kind][f] then error("invalid address field") end; return address_mint(o,f,0,field_types[o.kind][f]) end',
           '  function h:address_add(p,d) local a,n=self:address_check(p); if d < -a.offset or d > n-a.offset then _throw("c.UndefinedBehavior") end; return address_mint(a.base,a.field,a.offset+d,a.kind) end',
           '  local function address_value(v,kind) if kind=="bool" then if type(v)~="boolean" then error("invalid address value") end elseif kind=="i32" or kind=="i64" then if math.type(v)~="integer" or (kind=="i32" and (v < -2147483648 or v > 2147483647)) then error("invalid address value") end else error("invalid address kind") end; return v end',
           '  function h:address_load(p) local a,n=self:address_check(p); if a.offset==n then _throw("c.UndefinedBehavior") end; if a.field then return address_value(self:load(a.base,a.field),a.kind) end; return address_value(self:array_load(a.base,a.offset),a.kind) end',
           '  function h:address_store(p,v) local a,n=self:address_check(p); if a.offset==n then _throw("c.UndefinedBehavior") end; v=address_value(v,a.kind); if a.field then self:store(a.base,a.field,v) else self:array_store(a.base,a.offset,v) end end',
           '  function h:address_compare(p,q,op) if op=="eq" and (not p or not q) then return p==q end; local a=self:address_check(p); local b=self:address_check(q); if a.base~=b.base or a.field~=b.field then _throw("c.UnsupportedPointerComparison") end; if op=="eq" then return a.offset==b.offset elseif op=="lt" then return a.offset<b.offset end; return a.offset-b.offset end',
           '  function h:address_invalidate(base) if not self.arrays[base] and not self.objects[base] then error("invalid address base") end; local owner=owned_roots[base]; if owner then if owner~=base then error("cannot invalidate owned subobject") end; for o in pairs(owned_graphs[base]) do address_dead[o]=true end else address_dead[base]=true end end',
           '  function h:array_append(a,v) if not a then _throw("java.lang.NullPointerException") end; if a.n>=1000000 or self.elements>=1000000 then error("RESOURCE_LIMIT") end; self:log({"array_append",a.id,a.n}); a.n=a.n+1; a.values[a.n]=v; self.elements=self.elements+1; address_epoch[a]=(address_epoch[a] or 0)+1 end',
           '  function h:array_pop(a) if not a then _throw("java.lang.NullPointerException") end; if a.n==0 then _throw("java.lang.ArrayIndexOutOfBoundsException") end; self:log({"array_pop",a.id,a.n-1}); a.values[a.n]=nil; a.n=a.n-1; self.elements=self.elements-1; address_epoch[a]=(address_epoch[a] or 0)+1 end',
           '  function h:array_store(a,i,v) self:check(a,i); self:log({"array_store",a.id,i}); a.values[i+1]=v end',
           '  return h end',
           'local function run(...)', '  local args={...}; local _heap=_new_heap()']
    if has_bigint:
        lines.insert(0,'local _bint=require("bint")(32768)')
        at=next(i for i,x in enumerate(lines) if x.startswith('local function _new_heap()'))
        lines[at:at]=['local function _big_check(x) if not _bint.isbint(x) then error("invalid bigint") end; local s=tostring(x); if s:sub(1,1)=="-" then s=s:sub(2) end; if #s>4096 then error("RESOURCE_LIMIT") end; return x end',
          'local function _big_parse(x) if _bint.isbint(x) then return _bint.tobint(_big_check(x),true) end; if type(x)~="string" or not x:match("^%-?%d+$") or x=="-0" then error("invalid bigint") end; local d=x:sub(1,1)=="-" and x:sub(2) or x; if #d>4096 or (#d>1 and d:sub(1,1)=="0") then error("invalid bigint") end; return _big_check(_bint(x)) end',
          'local function _big_div(a,b,kind) if _bint.iszero(b) then _throw("python.ZeroDivisionError") end; if kind=="floorDiv" then return _big_check(a//b) else return _big_check(a%b) end end',
          'local function _big_index(i) if i<_bint(-2147483648) or i>_bint(2147483647) then _throw("python.IndexError") end; return _bint.tointeger(i) end',
          'local function _unicode_at_big(s,i) if i<_bint(-2147483648) or i>_bint(2147483647) then _throw("python.IndexError") end; return _unicode_at(s,_bint.tointeger(i)) end']
        lines=[line.replace('elseif kind=="f64" then value=string.rep(string.char(0),8) elseif kind=="dynamic" then value={tag='+text(repr(Type('bool')))+',value=false} end;', 'elseif kind=="f64" then value=string.rep(string.char(0),8) elseif kind=="dynamic" then value={tag='+text(repr(Type('bool')))+',value=false} elseif kind=="bigint" then value=_bint(0) end;') for line in lines]
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        insert_at=next(i for i,x in enumerate(lines) if x=='local function run(...)')
        helper=['local function _global_check(heap,name,value)']
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False);helper.append('  if name=='+name+' then')
            if nullable: helper.append('    if value==nil then return nil end')
            if kind=='dynamic':
                if declaration.get('constraint')=='js-object-or-nullish': helper.append('    if type(value)~="table" or (value.tag~='+text(repr(Type('jsobject')))+' and value.tag~='+text(repr(Type('jsnull')))+' and value.tag~='+text(repr(Type('jsundefined')))+') then error("JavaScript object global constraint") end')
                helper.append('    if type(value)~="table" then error("invalid dynamic global") end; local tag=value.tag; if tag=='+text(repr(Type('jsnull')))+' or tag=='+text(repr(Type('jsundefined')))+' then if value.value~=nil then error("invalid nullish global") end; return {tag=tag} end')
                helper.append('    if tag=='+text(repr(Type('jsobject')))+' or tag=='+text(repr(Type('jsfunction')))+' or tag=='+text(repr(Type('jssymbol')))+' then heap:js_kind(value); return {tag=tag,value=value.value} end')
                helper.append('    if tag=='+text(repr(Type('text')))+' then local v=value.value; if type(v)~="table" or #v>1000000 then error("invalid dynamic text") end; local out={}; local count=0; for k,x in pairs(v) do if math.type(k)~="integer" or k<1 or k>#v or math.type(x)~="integer" or x<0 or x>65535 then error("invalid dynamic text") end; out[k]=x; count=count+1 end; if count~=#v then error("invalid dynamic text") end; return {tag=tag,value=out} end')
                helper.append('    if tag=='+text(repr(Type('bool')))+' and type(value.value)=="boolean" or tag=='+text(repr(Type('i32')))+' and math.type(value.value)=="integer" and value.value>=-2147483648 and value.value<=2147483647 or tag=='+text(repr(Type('i64')))+' and math.type(value.value)=="integer" or tag=='+text(repr(Type('f64')))+' and type(value.value)=="string" and #value.value==8 then return {tag=tag,value=value.value} end; error("unsupported dynamic global")')
            elif kind=='f64': helper.append('    if type(value)~="string" or #value~=8 then error("invalid global") end; return value')
            elif kind=='bigint': helper.append('    return _big_parse(value)')
            elif kind=='bool': helper.append('    if type(value)~="boolean" then error("invalid global") end; return value')
            elif kind in ('i32','i64'): helper.append('    if math.type(value)~="integer"'+(' or value < -2147483648 or value > 2147483647' if kind=='i32' else '')+' then error("invalid global") end; return value')
            else:
                upper=255 if kind=='bytes' else 65535 if kind=='text' else 1114111;helper.append('    if type(value)~="table" or #value>1000000 then error("invalid global") end; local out={}; local count=0; for k,v in pairs(value) do if math.type(k)~="integer" or k<1 or k>#value or math.type(v)~="integer" or v<0 or v>'+str(upper)+' then error("invalid global") end; out[k]=v; count=count+1 end; if count~=#value then error("invalid global") end; return out')
            helper.append('  end')
        helper.extend(['  error("unknown global")','end', 'local function newProject(initial) if type(initial)~="table" then error("invalid globals") end; local n=0; for _ in pairs(initial) do n=n+1 end; if n~='+str(len(global_manifest['globals']))+' then error("invalid globals") end; local slots={}; local state={heap=_new_heap(),contract='+text(contract)+'}'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);helper.append('  if initial['+name+']==nil then error("missing global") end; slots['+name+']=_global_check(state.heap,'+name+',initial['+name+'])')
        helper.extend(['  function state:read(name) if slots[name]==nil then error("unknown global") end; self.heap:log({"global_load",name}); return _global_check(self.heap,name,slots[name]) end', '  function state:write(name,value) value=_global_check(self.heap,name,value); self.heap:log({"global_store",name}); slots[name]=value end', '  return state','end'])
        lines[insert_at:insert_at]=helper
    if effect_manifest is not None:
        lines.insert(0,'local _digest = require("openssl.digest")')
        insert_at=next(i for i,x in enumerate(lines) if x=='local function run(...)')
        lines.insert(insert_at,'local function _effect_value(x,kind) if kind=="bool" then if type(x)~="boolean" then error("invalid effect result") end; return x elseif kind=="bytes" then if type(x)~="table" or #x>1000000 then error("invalid effect result") end; local out={}; local count=0; for k,v in pairs(x) do if math.type(k)~="integer" or k<1 or k>#x or math.type(v)~="integer" or v<0 or v>255 then error("invalid effect result") end; out[k]=v; count=count+1 end; if count~=#x then error("invalid effect result") end; return out else if math.type(x)~="integer" or (kind=="i32" and (x < -2147483648 or x > 2147483647)) then error("invalid effect result") end; return x end end')
    lines.append('  if select("#",...) ~= '+str(len(inputs)+(1 if global_manifest is not None else 0)+(3 if effect_manifest is not None else 0))+' then error("invalid input arity") end')
    if effect_manifest is not None:
        lines.append('  local artifacts,adapters,permissions=args['+str(len(inputs)+1+(1 if global_manifest is not None else 0))+'],args['+str(len(inputs)+2+(1 if global_manifest is not None else 0))+'],args['+str(len(inputs)+3+(1 if global_manifest is not None else 0))+']; if type(artifacts)~="table" or type(adapters)~="table" or type(permissions)~="table" then error("invalid effect bindings") end; local ac,dc=0,0; for _ in pairs(artifacts) do ac=ac+1 end; for _ in pairs(adapters) do dc=dc+1 end; if ac~='+str(len(effect_manifest['effects']))+' or dc~='+str(len(effect_manifest['effects']))+' then error("invalid effect bindings") end; local _effects={}')
        for effect in effect_manifest['effects']:
            symbol=text(effect['symbol']);permission=text(effect['permission']);digest=text(effect['artifactSha256'])
            lines.append('  if permissions['+permission+']~=true or type(artifacts['+symbol+'])~="string" or type(adapters['+symbol+'])~="function" then error("invalid effect binding") end; local hash=_digest.new("sha256"):final(artifacts['+symbol+']); hash=(hash:gsub(".",function(c) return string.format("%02x",string.byte(c)) end)); if hash~='+digest+' then error("invalid effect binding") end; _effects['+symbol+']=adapters['+symbol+']')

    if global_manifest is not None:
        lines.append('  local _state=args['+str(len(inputs)+1)+']; if type(_state)~="table" or _state.contract~='+text(contract)+' or type(_state.heap)~="table" then error("invalid project state") end; _heap=_state.heap; local eventStart=#_heap.events')
    for i,op in enumerate(inputs):
        t=op['type'];arg='_in'+str(i);lines.append('  local '+arg+' = args['+str(i+1)+']')
        if t.kind=='ref':
            allowed=[cid for cid in classes if t.nominal in classes.mro[cid]];tests=' and '.join(arg+'.value.kind~='+text(cid) for cid in allowed)
            lines.append(('  if '+arg+'~=nil then ' if t.nullable else '  ')+ 'if type('+arg+')~="table" or '+arg+'.owner~=_heap or not _heap.objects['+arg+'.value] or ('+tests+') then error("invalid object handle") end; '+arg+'='+arg+'.value'+(' end' if t.nullable else ''));continue
        if t.kind=='dict':
            lines.append(('  if '+arg+'~=nil then ' if t.nullable else '  ')+ 'if type('+arg+')~="table" or '+arg+'.owner~=_heap or not _heap.dictionaries['+arg+'.value] or '+arg+'.value.kind~='+text(dict_kind(t.element))+' then error("invalid dictionary handle") end; '+arg+'='+arg+'.value'+(' end' if t.nullable else ''));continue
        if t.kind=='address':
            lines.append(('  if '+arg+'~=nil then ' if t.nullable else '  ')+ 'if type('+arg+')~="table" or '+arg+'.owner~=_heap or not _heap:address_is('+arg+'.value,'+text(t.element.kind)+') then error("invalid address handle") end; '+arg+'='+arg+'.value'+(' end' if t.nullable else ''));continue
        if t.kind=='array':
            lines.append(('  if '+arg+'~=nil then ' if t.nullable else '  ')+ 'if type('+arg+')~="table" or '+arg+'.owner~=_heap or not _heap.arrays['+arg+'.value] or '+arg+'.value.kind~='+text(t.element.kind)+' then error("invalid array handle") end; '+arg+'='+arg+'.value'+(' end' if t.nullable else ''));continue
        if t.kind=='bigint':
            lines.append('  '+arg+' = _big_parse('+arg+')');continue
        if t.kind=='f64': condition='type('+arg+') ~= "string" or #'+arg+' ~= 8'
        elif t.kind=='bool': condition='type('+arg+') ~= "boolean"'
        elif t.kind in ('i32','i64'):
            condition='math.type('+arg+') ~= "integer"'
            if t.kind=='i32': condition+=' or '+arg+' < -2147483648 or '+arg+' > 2147483647'
        else:
            upper='65535' if t.kind=='text' else '255' if t.kind=='bytes' else '1114111';condition='type('+arg+') ~= "table"'
            if t.nullable: condition=arg+' ~= nil and ('+condition+')'
        lines.append('  if '+condition+' then error("invalid input") end')
        if t.kind in ('text','unicode','bytes'):
            lines.append('  if '+arg+' ~= nil then local copy={}; local count=0; if #'+arg+'>1000000 then error("invalid input") end; for k,x in pairs('+arg+') do if math.type(k)~="integer" or k<1 or k>#'+arg+' or math.type(x)~="integer" or x<0 or x>'+upper+' then error("invalid input") end; count=count+1; copy[k]=x end; if count~=#'+arg+' then error("invalid input") end; '+arg+'=copy end')
    if _owned_aggregate:
        roots=['_in'+str(i) for i,op in enumerate(inputs) if op['type'].kind=='ref' and op['type'].nullable]
        lines.append('  do local roots={}; '+''.join('if '+root+'~=nil then roots[#roots+1]='+root+' end; ' for root in roots)+'_heap:claim_owned(roots) end')
    if functions: lines.append('  local '+', '.join('_f'+x for x in functions))
    for fn in functions.values():
        lines.append('  _f'+fn['id']+' = function('+', '.join(v(p['id']) for p in fn['params'])+')')
        if has_cfg_jump: lines.append('    local _ok,_value = pcall(function()')
        lines.extend(lower(fn['body'],{p['id']:p['type'] for p in fn['params']},'      ' if has_cfg_jump else '    '))
        if has_cfg_jump: lines.extend(['    end)','    if not _ok then if type(_value)=="table" and _value.tag==_returnTag then return _value.value end; error(_value,0) end','    return nil'])
        else: lines.append('    return nil')
        lines.append('  end')
    lines.append('  local function _execute()');lines.extend(lower(instructions,{},'    ',top=True));lines.append('    return nil');lines.append('  end')
    if global_manifest is not None: lines.append('  local previousGraph=_heap.callback_graph; _heap.callback_graph='+text(graph_id))
    lines.append('  local ok,value=pcall(_execute)')
    if global_manifest is not None: lines.append('  _heap.callback_graph=previousGraph')
    if has_cfg_jump: lines.append('  if not ok and type(value)=="table" and value.tag==_returnTag then ok=true; value=value.value end')
    lines.extend([ ('  if ok then if _heap.objects[value] or _heap.dictionaries[value] or _heap.arrays[value] or _heap:address_known(value) then value={owner=_heap,value=value} end; return {kind="return",value=value,events=_heap.events} end' if global_manifest is not None else '  if ok then return {kind="return",value=value,events=_heap.events} end'), '  if type(value)=="table" and value.kind then return {kind="throw",value=value.payload or value.kind,events=_heap.events} end', '  error(value,0)', 'end', 'return {run=run}'])
    if global_manifest is not None:
        lines=[line.replace('events=_heap.events}', 'events={table.unpack(_heap.events,eventStart+1)}}') for line in lines]
        lines[-1]='return {run=run,newProject=newProject}'
    if has_js and has_bigint:
        for i,line in enumerate(lines):
            if 'function h:js_kind(' in line: line=line.replace('return k end','if k=="bigint" then _big_check(d.value) end; return k end',1)
            if 'function h:js_truthy(' in line: line=line.replace('elseif k=="f64" then', 'elseif k=="bigint" then return not _bint.iszero(d.value) elseif k=="f64" then',1)
            if 'function h:js_typeof(' in line: line=line.replace('f64="number",text="string"','f64="number",bigint="bigint",text="string"',1)
            if 'function h:js_to_property_key(' in line: line=line.replace('elseif k=="i32" then s=tostring(d.value)', 'elseif k=="i32" or k=="bigint" then s=tostring(d.value)',1)
            if 'function h:js_call_builtin(' in line:
                line=line.replace('category=="Number" and (kind=="i32" or kind=="f64")', 'category=="Number" and (kind=="i32" or kind=="f64") or category=="BigInt" and kind=="bigint"',1)
                line=line.replace('if category=="Number" and #args>0', 'if (category=="Number" or category=="BigInt") and #args>0',1)
                line=line.replace('f64="Number",text="String"', 'f64="Number",bigint="BigInt",text="String"',1)
            if 'function h:js_to_object(' in line: line=line.replace('i32="Number",f64="Number"})[kind]', 'i32="Number",f64="Number",bigint="BigInt"})[kind]',1)
            if 'function h:js_primitive_get(' in line: line=line.replace('kind=="bool" or kind=="i32" or kind=="f64"', 'kind=="bool" or kind=="i32" or kind=="f64" or kind=="bigint"',1)
            lines[i]=line
    return '\n'.join(lines)+'\n'
