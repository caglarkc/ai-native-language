"""Experimental R/GMP lowering for P/0.2 regions."""
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_r(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','R shared global type')
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','R address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','R array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
        if effect_manifest is not None: fail('UNSUPPORTED_FEATURE','R shared effect callback context')
    inputs=[op for op in instructions if op['op']=='input']
    def v(key): return '.v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind
    def text(value): return 'rawToChar(as.raw(c('+', '.join(str(x) for x in value.encode('utf-8'))+')))'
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
    pending=[instructions];has_completion=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard') or item.get('op') in ('try','jsIteratorGuardThrow') and contains_return([item]): has_completion=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent):
        nonlocal sequence
        out=[]
        for op in region:
            k=op['op']
            if k=='function': continue
            if k=='input': scope[op['id']]=op['type'];out.append(indent+v(op['id'])+' <- .in'+str(inputs.index(op)));continue
            if k=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];sequence+=1;uid=str(sequence);out.append(indent+'.class'+uid+' <- .object_class('+v(op['receiver'])+')')
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=', '.join(v(x) for x in [op['receiver']]+op['args']);arm=('if' if i==0 else 'else if')+' (identical(.class'+uid+', '+text(nominal)+')) { '+v(op['id'])+' <- .f'+callee+'('+args+') }'
                    if i==0: out.append(indent+arm)
                    else: out[-1]+=' '+arm
                out[-1]+=' else stop("invalid virtual target")';scope[op['id']]=t;continue
            if k=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expr='.global_read('+text(op['name'])+')'
            elif k=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                out.append(indent+'.global_write('+text(op['name'])+', '+v(op['value'])+')');continue
            elif k=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];expr='.effect_value(do.call(.effects[['+text(op['symbol'])+']], list('+', '.join(v(x) for x in op['args'])+')), '+text(t.kind)+')'
            elif k=='const':
                t=op['type'];x=op['value'];expr='NULL' if x is None else 'TRUE' if x is True else 'FALSE' if x is False else 'gmp::as.bigz("'+str(x)+'")'
            elif k in ('text','unicode','bytes'): t=Type(k);a=op['points' if k=='unicode' else 'units'];expr='c('+', '.join(str(x)+'L' for x in a)+')' if a else 'integer(0)'
            elif k=='not': t=Type('bool');expr='!'+v(op['value'])
            elif k in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                a=v(op['left']);b=v(op['right']);operand=scope[op['left']];t=Type('bool') if k in ('eq','lt') else operand
                if k=='eq' and operand.kind in ('text','unicode','bytes','ref','array','dict'): expr='identical('+a+', '+b+')'
                elif k=='div': expr='.div('+a+', '+b+', '+operand.kind[1:]+'L)'
                elif k in ('floorDiv','mod'): expr='.big_div('+a+', '+b+', '+text(k)+')'
                elif k in ('add','sub','mul') and operand.kind=='bigint': expr='.big('+a+' '+{'add':'+','sub':'-','mul':'*'}[k]+' '+b+')'
                elif k in ('add','sub','mul'): expr='.wrap('+a+' '+{'add':'+','sub':'-','mul':'*'}[k]+' '+b+', '+operand.kind[1:]+'L)'
                else: expr='as.logical('+a+' '+{'eq':'==','lt':'<'}[k]+' '+b+')'
            elif k=='f64': t=Type('f64');expr='as.raw(c('+', '.join(str(x)+'L' for x in bytes.fromhex(op['bits']))+'))'
            elif k=='f64Neg': t=Type('f64');expr='.f64_neg('+v(op['value'])+')'
            elif k in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if k in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expr=('.f64_compare' if t.kind=='bool' else '.f64_op')+'('+v(op['left'])+', '+v(op['right'])+', '+text(k)+')'
            elif k=='bigintToIndex': t=Type('i32');expr='.big_index('+v(op['value'])+')'
            elif k=='i64ToI32': t=Type('i32');expr='.wrap('+v(op['value'])+', 32L)'
            elif k=='i32ToI64': t=Type('i64');expr=v(op['value'])
            elif k=='i32ToBigint': t=Type('bigint');expr=v(op['value'])
            elif k=='unicodeAtBig': t=Type('unicode');expr='.unicode_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='concat': t=Type('text');expr='.concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='length': t=Type('i32');expr='gmp::as.bigz(length(.text('+v(op['text'])+')))'
            elif k=='charAt': t=Type('i32');expr='gmp::as.bigz(.char_at('+v(op['text'])+', '+v(op['index'])+'))'
            elif k=='textUnitAt': t=Type('text');expr='as.integer(.char_at('+v(op['text'])+', '+v(op['index'])+'))'
            elif k=='codePointLength': t=Type('i32');expr='gmp::as.bigz(.cp_length('+v(op['text'])+'))'
            elif k=='codePointAt': t=Type('text');expr='.cp_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='textOrElse': t=Type('text');expr='if(is.null('+v(op['text'])+')) '+v(op['fallback'])+' else '+v(op['text'])
            elif k=='textEquals': t=Type('bool');expr='identical(.text('+v(op['left'])+'), '+v(op['right'])+')'
            elif k=='bytesConcat': t=Type('bytes');expr='.concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='bytesLength': t=Type('i32');expr='gmp::as.bigz(length('+v(op['text'])+'))'
            elif k=='bytesToUnicode': t=Type('unicode');expr=v(op['text'])
            elif k=='unicodeConcat': t=Type('unicode');expr='.concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='unicodeLength': t=Type('i32');expr='gmp::as.bigz(length('+v(op['text'])+'))'
            elif k=='unicodeAt': t=Type('unicode');expr='.unicode_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='unicodeEquals': t=Type('bool');expr='identical('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='exceptionNew': t=Type('exception');expr='list(type='+text(op['name'])+', ancestors=c('+', '.join(text(x) for x in op['ancestors'])+'), message=as.integer('+v(op['message'])+'))'
            elif k=='exceptionMessage': t=Type('unicode');expr='as.integer('+v(op['value'])+'$message)'
            elif k=='exceptionIs': t=Type('bool');expr='.matches('+v(op['value'])+', '+text(op['name'])+')'
            elif k=='throwValue': out.append(indent+'.throw_value('+v(op['value'])+')');continue
            elif k=='dynamicBox': t=Type('dynamic');expr='list(tag='+text(repr(scope[op['value']]))+', value='+v(op['value'])+')'
            elif k in ('jsUndefined','jsNull'): t=Type('dynamic');expr='list(tag='+text(repr(Type('jsundefined' if k=='jsUndefined' else 'jsnull')))+',value=NULL)'
            elif k=='jsFunctionNew':
                check='' if global_manifest is None else 'if(!identical(.heap$callback_graph,'+text(graph_id)+')) stop("UNSUPPORTED_FEATURE: shared callback graph mismatch"); '
                sequence+=1;names=[];bindings=[]
                for i,key in enumerate(op['captures']):
                    name='.functionCapture'+str(sequence)+'_'+str(i);bindings.append(name+' <- '+v(key));names.append(name)
                args=', '.join(['.receiver']+['.args[['+str(i+1)+'L]]' for i in range(op['arity'])]+names)
                callback='local({ '+('; '.join(bindings)+'; ' if bindings else '')+'function(.receiver,.args) { '+check+'.f'+op['callee']+'('+args+') } })'
                t=Type('dynamic');expr='.js_function_new('+str(op['arity'])+'L, '+callback+', '+str(len(names))+'L)'
            elif k=='jsSymbolNew': t=Type('dynamic');expr='.js_symbol_new('+v(op['description'])+')'
            elif k=='jsSymbolIterator': t=Type('dynamic');expr='.js_symbol_iterator()'
            elif k=='jsToPropertyKeyValue': t=Type('dynamic');expr='.js_to_property_key_value('+v(op['value'])+')'
            elif k in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if k=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'js_object_get_symbol','jsObjectHasSymbol':'js_object_has_symbol','jsObjectHasOwnSymbol':'js_object_has_symbol','jsObjectDeleteSymbol':'js_object_delete_symbol'}[k];expr='.'+method+'('+v(op['object'])+', '+v(op['key'])+(', TRUE' if k=='jsObjectHasOwnSymbol' else ', FALSE' if k=='jsObjectHasSymbol' else '')+')'
            elif k in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if k=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'js_object_get_property','jsObjectHasProperty':'js_object_has_property','jsObjectHasOwnProperty':'js_object_has_property','jsObjectDeleteProperty':'js_object_delete_property'}[k];expr='.'+method+'('+v(op['object'])+', '+v(op['key'])+(', TRUE' if k=='jsObjectHasOwnProperty' else ', FALSE' if k=='jsObjectHasProperty' else '')+')'
            elif k in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                out.append(indent+'.js_object_set_property('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', TRUE' if k=='jsObjectDefinePropertyData' else ', FALSE')+')');continue
            elif k in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                out.append(indent+'.js_object_set_symbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', TRUE' if k=='jsObjectDefineSymbolData' else ', FALSE')+')');continue
            elif k in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expr='.'+('js_call_builtin' if k=='jsCallBuiltin' else 'js_call')+'('+v(op['function'])+', '+v(op['receiver'])+', list('+', '.join(v(x) for x in op['args'])+'))'
            elif k=='jsObjectGetPrototype': t=Type('dynamic');expr='.js_object_get_prototype('+v(op['object'])+')'
            elif k=='jsObjectNew': t=Type('jsobject');expr='.js_object_new()'
            elif k in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if k=='jsObjectGetIteratorSymbol' else 'bool');method={'jsObjectGetIteratorSymbol':'js_object_get_iterator_symbol','jsObjectHasIteratorSymbol':'js_object_has_iterator_symbol','jsObjectHasOwnIteratorSymbol':'js_object_has_own_iterator_symbol','jsObjectDeleteIteratorSymbol':'js_object_delete_iterator_symbol'}[k];expr='.'+method+'('+v(op['object'])+')'
            elif k=='jsObjectSetIteratorSymbol': out.append(indent+'.js_object_set_iterator_symbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif k=='jsObjectDefineIteratorSymbol': out.append(indent+'.js_object_define_iterator_symbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif k=='jsToObject': t=Type('jsobject');expr='.js_to_object('+v(op['value'])+')'
            elif k=='jsPrimitiveGet': t=Type('dynamic');expr='.js_primitive_get('+v(op['value'])+', '+v(op['key'])+')'
            elif k=='jsRequireObject': t=Type('jsobject');expr='.js_require_object('+v(op['value'])+')'
            elif k=='jsIteratorFromObject':
                t=Type('jsiterator');expr='.js_iterator_from_object('+v(op['object'])+')'
            elif k=='jsObjectDefaultPrototype': t=Type('jsobject');expr='.js_object_default_prototype()'
            elif k in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if k in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if k=='jsStrictEqual' else v(op['value']);expr='.'+{'jsTruthy':'js_truthy','jsTypeof':'js_typeof','jsStrictEqual':'js_strict_equal','jsToPropertyKey':'js_to_property_key'}[k]+'('+args+')'
            elif k in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if k=='jsObjectGet' else 'bool');method={'jsObjectGet':'js_object_get','jsObjectHas':'js_object_has','jsObjectHasOwn':'js_object_has','jsObjectDelete':'js_object_delete'}[k];expr='.'+method+'('+v(op['object'])+', '+v(op['key'])+(', TRUE' if k=='jsObjectHasOwn' else ', FALSE' if k=='jsObjectHas' else '')+')'
            elif k in ('jsObjectSet','jsObjectDefineData'): out.append(indent+'.'+('js_object_set' if k=='jsObjectSet' else 'js_object_define_data')+'('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif k=='jsObjectDefineForwardAccessor': out.append(indent+'.js_object_define_forward_accessor('+v(op['object'])+', '+v(op['key'])+', '+text(op['mode'])+', '+v(op['field'])+')');continue
            elif k in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                check='' if global_manifest is None else 'if(!identical(.heap$callback_graph,'+text(graph_id)+')) stop("UNSUPPORTED_FEATURE: shared callback graph mismatch"); '
                sequence+=1;names=[];bindings=[]
                for i,key in enumerate(op['captures']):
                    name='.accessorCapture'+str(sequence)+'_'+str(i);bindings.append(name+' <- '+v(key));names.append(name)
                args=['.receiver']+(['.value'] if op['mode']=='set' else [])
                callback='local({ '+('; '.join(bindings)+'; ' if bindings else '')+'function('+', '.join(args)+') { '+check+'.f'+op['callee']+'('+', '.join(args+names)+') } })'
                method={'jsObjectDefineCallableIteratorAccessor':'js_object_define_callable_iterator_accessor','jsObjectDefineCallableAccessor':'js_object_define_callable_accessor','jsObjectDefineCallableSymbolAccessor':'js_object_define_callable_symbol_accessor','jsObjectDefineCallablePropertyAccessor':'js_object_define_callable_property_accessor'}[k];key='' if k=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+', ';out.append(indent+'.'+method+'('+v(op['object'])+', '+key+text(op['mode'])+', '+callback+', '+str(len(names))+'L)');continue
            elif k=='jsObjectSetPrototype': out.append(indent+'.js_set_prototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif k=='jsObjectSetLiteralPrototype': out.append(indent+'.js_set_literal_prototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif k=='jsIteratorNewUser':
                check='' if global_manifest is None else 'if(!identical(.heap$callback_graph,'+text(graph_id)+')) stop("UNSUPPORTED_FEATURE: shared callback graph mismatch"); '
                sequence+=1;names=[];bindings=[]
                for i,key in enumerate(op['captures']):
                    name='.iteratorCapture'+str(sequence)+'_'+str(i);bindings.append(name+' <- '+v(key));names.append(name)
                args=', '.join(['.receiver']+names);callback=lambda fid:'local({ '+('; '.join(bindings)+'; ' if bindings else '')+'function(.receiver) { '+check+'.f'+fid+'('+args+') } })'
                close='NULL' if op['closeFunction'] is None else callback(op['closeFunction']);t=Type('jsiterator');expr='.js_user_iterator_new('+v(op['receiver'])+', '+callback(op['nextFunction'])+', '+close+', '+str(len(names))+'L)'
            elif k in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expr='.'+('js_object_keys' if k=='jsObjectKeys' else 'js_object_symbol_keys')+'('+v(op['object'])+')'
            elif k in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if k=='jsIteratorNext' else 'bool');expr='.'+('js_iterator_next' if k=='jsIteratorNext' else 'js_iterator_done')+'('+v(op['iterator'])+')'
            elif k=='jsIteratorClose': out.append(indent+'.js_iterator_close('+v(op['iterator'])+')');continue
            elif k in ('dynamicRefIs','dynamicRefUnbox'):
                source=v(op['value']);tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)];allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                condition='is.list('+source+') && '+source+'$tag %in% c('+', '.join(text(tag) for tag in tags)+') && is.environment('+source+'$value) && identical(.heap$objects[[as.character('+source+'$value$id)]],'+source+'$value) && '+source+'$value$kind %in% c('+', '.join(text(cid) for cid in allowed)+')'
                if k=='dynamicRefIs': t=Type('bool');expr='('+condition+')'
                else: t=op['type'];out.append(indent+'if (!('+condition+')) .throw("python.TypeError")');expr=source+'$value'
            elif k=='dynamicIs': t=Type('bool');expr='identical('+v(op['value'])+'$tag, '+text(repr(op['type']))+')'
            elif k=='dynamicUnbox': t=op['type'];expr='.dynamic_unbox('+v(op['value'])+', '+text(repr(t))+')'
            elif k=='dictNew': t=Type('dict',element=op['element']);expr='.dict_new('+text(dict_kind(op['element']))+')'
            elif k=='dictLength': t=Type('i32');expr='.dict_length('+v(op['dict'])+')'
            elif k=='dictKeyAt': t=Type('unicode');expr='.dict_key_at('+v(op['dict'])+', '+v(op['index'])+')'
            elif k=='dictContains': t=Type('bool');expr='.dict_contains('+v(op['dict'])+', '+v(op['key'])+')'
            elif k=='dictGet': t=scope[op['dict']].element;expr='.dict_get('+v(op['dict'])+', '+v(op['key'])+')'
            elif k=='dictSet': out.append(indent+'.dict_set('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif k=='dictDelete': out.append(indent+'.dict_delete('+v(op['dict'])+', '+v(op['key'])+')');continue
            elif k=='addressFromArray': t=Type('address',element=scope[op['array']].element);expr='.address_array('+v(op['array'])+', '+v(op['index'])+')'
            elif k=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expr='.address_field('+v(op['object'])+', '+text(op['field'])+')'
            elif k=='addressAdd': t=Type('address',element=scope[op['address']].element);expr='.address_add('+v(op['address'])+', '+v(op['delta'])+')'
            elif k=='addressLoad': t=scope[op['address']].element;expr='.address_load('+v(op['address'])+')'
            elif k=='addressStore': out.append(indent+'.address_store('+v(op['address'])+', '+v(op['value'])+')');continue
            elif k in ('addressEq','addressLt','addressDiff'): t=Type('i64' if k=='addressDiff' else 'bool');expr='.address_compare('+v(op['left'])+', '+v(op['right'])+', '+text({'addressEq':'eq','addressLt':'lt','addressDiff':'diff'}[k])+')'
            elif k=='addressInvalidate': out.append(indent+'.address_invalidate('+v(op['base'])+')');continue
            elif k=='arrayNew': t=Type('array',element=op['element']);expr='.array_new('+text(op['element'].kind)+', '+v(op['length'])+')'
            elif k=='arrayLength': t=Type('i32');expr='gmp::as.bigz(.array_length('+v(op['array'])+'))'
            elif k=='arrayLoad': t=scope[op['array']].element;expr='.array_load('+v(op['array'])+', '+v(op['index'])+')'
            elif k=='arrayAppend': out.append(indent+'.array_append('+v(op['array'])+', '+v(op['value'])+')');continue
            elif k=='arrayPop': out.append(indent+'.array_pop('+v(op['array'])+')');continue
            elif k=='arrayStore': out.append(indent+'.array_store('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+')');continue
            elif k=='alloc':
                t=Type('ref',op['class']);keys=', '.join(text(n) for n in op['fields']);vals=', '.join(v(x) for x in op['fields'].values());expr='.allocate('+text(op['class'])+', c('+keys+'), list('+vals+'))'
            elif k=='load': t=classes[scope[op['object']].nominal][op['field']];expr='.load('+v(op['object'])+', '+text(op['field'])+')'
            elif k=='store': out.append(indent+'.store('+v(op['object'])+', '+text(op['field'])+', '+v(op['value'])+')');continue
            elif k in ('call','callUnit'):
                t=functions[op['callee']]['returns'];expr='.f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if k=='callUnit': out.append(indent+expr);continue
            elif k=='return': out.append(indent+('.return_signal('+v(op['value'])+')' if has_completion else 'return('+v(op['value'])+')'));continue
            elif k=='returnUnit': out.append(indent+('.return_signal(NULL)' if has_completion else 'return(NULL)'));continue
            elif k=='stateScope':
                if not has_completion: fail('UNSUPPORTED_FEATURE','R cleanup state without completion')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'.s'+slot['id']+' <- new.env(parent=emptyenv()); .s'+slot['id']+'$value <- '+v(slot['initial']))
                out.extend(lower(op['body'],dict(scope),indent));continue
            elif k=='stateGet': t=slot_types[op['slot']];expr='.s'+op['slot']+'$value'
            elif k=='stateSet': out.append(indent+'.s'+op['slot']+'$value <- '+v(op['value']));continue
            elif k=='cfgJump':
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['structure(list(cell=.s'+refs[i]+'),class="pslotref")' if i in refs else v(x) for i,x in enumerate(op['args'])]
                out.append(indent+'.jump_signal('+text(op['target'])+', list('+', '.join(args)+'))');continue
            elif k=='throw': out.append(indent+'.throw('+text(op['type'])+')');continue
            elif k=='if': out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  '));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  '));out.append(indent+'}');continue
            elif k=='loop':
                sequence+=1;uid=str(sequence);local=dict(scope)
                for item in op['state']: local[item['id']]=scope[item['initial']];out.append(indent+v(item['id'])+' <- '+v(item['initial']))
                out.append(indent+'repeat {');out.extend(lower(op['condition'],local,indent+'  '));out.append(indent+'  if (!'+v(op['test'])+') break');out.extend(lower(op['body'],dict(local),indent+'  '))
                if op['state']:
                    out.append(indent+'  .next'+uid+' <- list('+', '.join(v(x) for x in op['next'])+')')
                    for i,item in enumerate(op['state']): out.append(indent+'  '+v(item['id'])+' <- .next'+uid+'[['+str(i+1)+'L]]')
                out.append(indent+'}')
                for item in op['state']: scope[item['result']]=local[item['id']];out.append(indent+v(item['result'])+' <- '+v(item['id']))
                continue
            elif k in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                def edge(target,args,level):
                    ps=blocks[target]['params'];lines=[]
                    if ps: lines.append(level+'.edge'+uid+' <- list('+', '.join(v(x) for x in args)+')')
                    for i,p in enumerate(ps): lines.append(level+v(p['id'])+' <- .edge'+uid+'[['+str(i+1)+'L]]')
                    lines.append(level+'.pc'+uid+' <- '+str(numbers[target])+'L');
                    if not has_completion: lines.append(level+'next')
                    return lines
                entry=blocks[op['entry']]
                for p,arg in zip(entry['params'],op['args']): out.append(indent+v(p['id'])+' <- '+v(arg))
                out.extend([indent+'.pc'+uid+' <- '+str(numbers[op['entry']])+'L',indent+'.done'+uid+' <- FALSE',indent+'repeat {'])
                if has_completion: out.append(indent+'  .completion'+uid+' <- tryCatch({')
                for j,block in enumerate(op['blocks']):
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'  '+('if' if j==0 else 'else if')+' (.pc'+uid+' == '+str(numbers[block['id']])+'L) {');out.extend(lower(block['body'],local,indent+'    '));term=block['term'];level=indent+'    '
                    if term['kind']=='yield': out.extend([level+v(op['id'])+' <- '+v(term['value']),level+('.done'+uid+' <- TRUE' if has_completion else 'break')])
                    elif term['kind']=='yieldUnit': out.append(level+('.done'+uid+' <- TRUE' if has_completion else 'break'))
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else: out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                    out.append(indent+'  }')
                out.append(indent+'  else stop("invalid CFG program counter")')
                if has_completion:
                    out.extend([indent+'    NULL',indent+'  }, error=function(e) e)',indent+'  if (!is.null(.completion'+uid+')) {',indent+'    if (!inherits(.completion'+uid+', "pjump")) stop(.completion'+uid+')'])
                    for j,block in enumerate(op['blocks']):
                        out.append(indent+'    '+('if' if j==0 else 'else if')+' (identical(.completion'+uid+'$target, '+text(block['id'])+')) {')
                        for i,param in enumerate(block['params']): out.append(indent+'      '+v(param['id'])+' <- .resolve_slot(.completion'+uid+'$args[['+str(i+1)+'L]])')
                        out.append(indent+'      .pc'+uid+' <- '+str(numbers[block['id']])+'L');out.append(indent+'    }')
                    out.extend([indent+'    else stop(.completion'+uid+')',indent+'  }',indent+'  if (.done'+uid+') break'])
                out.append(indent+'}')
                if k=='cfg': scope[op['id']]=op['type']
                continue
            elif k=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);pending='.iteratorError'+uid;out.append(indent+pending+' <- tryCatch({');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'  NULL');out.append(indent+'}, error=function(e) e)');out.append(indent+'if (!is.null('+pending+')) {');out.append(indent+'  if (inherits('+pending+', "pthrow")) {');out.append(indent+'    .closeError'+uid+' <- tryCatch({ if (!.js_iterator_done('+iterator+')) .js_iterator_close('+iterator+'); NULL }, error=function(e) e)');out.append(indent+'    if (!is.null(.closeError'+uid+') && !inherits(.closeError'+uid+', "pthrow")) stop(.closeError'+uid+')');out.append(indent+'  } else if (inherits('+pending+', "preturn") || inherits('+pending+', "pjump") && !identical('+pending+'$target, '+text(op['continueTarget'])+')) {');out.append(indent+'    if (!.js_iterator_done('+iterator+')) .js_iterator_close('+iterator+')');out.append(indent+'  }');out.append(indent+'  stop('+pending+')');out.append(indent+'}');continue
            elif k=='jsIteratorGuardThrow':
                sequence+=1;uid=str(sequence);out.append(indent+'.iteratorError'+uid+' <- tryCatch({');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'  NULL');out.append(indent+'}, error=function(e) e)');out.append(indent+'if (!is.null(.iteratorError'+uid+')) {');out.append(indent+'  if (inherits(.iteratorError'+uid+', "pthrow")) {');out.append(indent+'    .closeError'+uid+' <- tryCatch({ if (!.js_iterator_done('+v(op['iterator'])+')) .js_iterator_close('+v(op['iterator'])+'); NULL }, error=function(e) e)');out.append(indent+'    if (!is.null(.closeError'+uid+') && !inherits(.closeError'+uid+', "pthrow")) stop(.closeError'+uid+')');out.append(indent+'  }');out.append(indent+'  stop(.iteratorError'+uid+')');out.append(indent+'}');continue
            elif k=='try':
                if not has_completion and contains_return([op]): fail('UNSUPPORTED_FEATURE','R return in try region')
                sequence+=1;uid=str(sequence);out.append(indent+'.pending'+uid+' <- tryCatch({');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'  NULL');out.append(indent+'}, error=function(e) e)')
                hs=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                if hs:
                    out.append(indent+'if (inherits(.pending'+uid+', "pthrow")) {')
                    for i,(name,body,poly,bind) in enumerate(hs):
                        test='.matches(if(is.null(.pending'+uid+'$payload)) .pending'+uid+'$kind else .pending'+uid+'$payload, '+text(name)+')' if poly else 'identical(.pending'+uid+'$kind, '+text(name)+')'
                        out.append(indent+'  '+('if' if i==0 else 'else if')+' ('+test+') {');local=dict(scope)
                        if bind is not None:
                            out.append(indent+'    if(is.null(.pending'+uid+'$payload)) stop("exception payload unavailable")');out.append(indent+'    '+v(bind)+' <- .pending'+uid+'$payload');local[bind]=Type('exception')
                        out.append(indent+'    .pending'+uid+' <- tryCatch({');out.extend(lower(body,local,indent+'      '));out.append(indent+'      NULL');out.append(indent+'    }, error=function(e) e)');out.append(indent+'  }')
                    out.append(indent+'}')
                out.append(indent+'.final'+uid+' <- tryCatch({');out.extend(lower(op['finally'],dict(scope),indent+'  '));out.append(indent+'  NULL');out.append(indent+'}, error=function(e) e)');out.append(indent+'if (!is.null(.final'+uid+')) stop(.final'+uid+')');out.append(indent+'if (!is.null(.pending'+uid+')) stop(.pending'+uid+')');continue
            else: fail('UNSUPPORTED_FEATURE','R 0.2 operation '+k)
            scope[op['id']]=t;out.append(indent+v(op['id'])+' <- '+expr)
        return out
    lines=['local({', '  if (!requireNamespace("gmp", quietly=TRUE)) stop("gmp package required")',
           '  .return_signal <- function(value) stop(structure(list(message="return",value=value),class=c("preturn","error","condition")))',
           '  .jump_signal <- function(target,args) stop(structure(list(message="jump",target=target,args=args),class=c("pjump","error","condition")))',
           '  .resolve_slot <- function(value) if(inherits(value,"pslotref")) value$cell$value else value',
           '  .big_index <- function(i) { if(i < gmp::as.bigz("-2147483648") || i > gmp::as.bigz("2147483647")) .throw("python.IndexError"); i }',
           '  .throw <- function(kind) stop(structure(list(message=kind,kind=kind),class=c("pthrow","error","condition")))',
           '  .throw_value <- function(value) stop(structure(list(message=value$type,kind=value$type,payload=value),class=c("pthrow","error","condition")))',
           '  .f64_value <- function(x) readBin(x,"double",n=1L,size=8L,endian="big")',
           '  .f64_neg <- function(a) { a[[1L]] <- as.raw(bitwXor(as.integer(a[[1L]]),128L)); a }',
           '  .f64_op <- function(a,b,k) { x <- .f64_value(a); y <- .f64_value(b); if(k=="f64Div" && !is.na(y) && y==0) .throw("python.ZeroDivisionError"); z <- switch(k,f64Add=x+y,f64Sub=x-y,f64Mul=x*y,f64Div=x/y,stop("INVALID_PROGRAM")); writeBin(z,raw(),size=8L,endian="big") }',
           '  .f64_compare <- function(a,b,k) { x <- .f64_value(a); y <- .f64_value(b); if(is.na(x) || is.na(y)) return(FALSE); switch(k,f64Eq=x==y,f64Lt=x<y,f64Le=x<=y,f64Gt=x>y,f64Ge=x>=y,stop("INVALID_PROGRAM")) }',
           '  .dynamic_unbox <- function(x,tag) { if(!identical(x$tag,tag)) .throw("python.TypeError"); x$value }',
           '  .big <- function(x) { if(!inherits(x,"bigz") || length(x)!=1L || nchar(as.character(abs(x)),type="bytes")>4096L) stop("RESOURCE_LIMIT"); x }',
           '  .big_div <- function(a,b,kind) { if(b==0) .throw("python.ZeroDivisionError"); q <- abs(a) %/% abs(b); r <- abs(a) %% abs(b); if((a<0)!=(b<0)) { q <- -q; if(r!=0) q <- q-1 }; .big(if(kind=="floorDiv") q else a-b*q) }',
           '  .wrap <- function(x,bits) { m <- gmp::as.bigz(2)^bits; h <- gmp::as.bigz(2)^(bits-1L); ((x+h) %% m)-h }',
           '  .div <- function(a,b,bits) { if(b==0) .throw("java.lang.ArithmeticException"); q <- abs(a) %/% abs(b); if((a<0)!=(b<0)) q <- -q; .wrap(q,bits) }',
           '  .text <- function(s) { if(is.null(s)) .throw("java.lang.NullPointerException"); s }',
           '  .concat <- function(a,b) { if(length(a)+length(b)>1000000) stop("RESOURCE_LIMIT"); c(a,b) }',
           '  .char_at <- function(s,i) { s <- .text(s); if(i<0 || i>=length(s)) .throw("java.lang.StringIndexOutOfBoundsException"); s[[as.integer(i)+1L]] }',
           '  .width <- function(s,i) if(s[[i]]>=0xd800 && s[[i]]<=0xdbff && i<length(s) && s[[i+1L]]>=0xdc00 && s[[i+1L]]<=0xdfff) 2L else 1L',
           '  .cp_length <- function(s) { s <- .text(s); i <- 1L; n <- 0L; while(i<=length(s)) { i <- i+.width(s,i); n <- n+1L }; n }',
           '  .cp_at <- function(s,index) { s <- .text(s); i <- 1L; n <- 0L; while(i<=length(s)) { w <- .width(s,i); if(index==n) return(s[i:(i+w-1L)]); i <- i+w; n <- n+1L }; .throw("java.lang.StringIndexOutOfBoundsException") }',
           '  .unicode_at <- function(s,i) { if(i<0) i <- i+length(s); if(i<0 || i>=length(s)) .throw("python.IndexError"); s[as.integer(i)+1L] }',
           '  .matches <- function(t,caught) { if(is.list(t)) return(identical(t$type,caught) || caught %in% t$ancestors); parents <- c("javascript.TypeError"="javascript.Error", "java.lang.ArithmeticException"="java.lang.RuntimeException", "java.lang.NullPointerException"="java.lang.RuntimeException", "java.lang.NegativeArraySizeException"="java.lang.RuntimeException", "java.lang.ArrayIndexOutOfBoundsException"="java.lang.IndexOutOfBoundsException", "java.lang.StringIndexOutOfBoundsException"="java.lang.IndexOutOfBoundsException", "java.lang.IndexOutOfBoundsException"="java.lang.RuntimeException", "java.lang.RuntimeException"="java.lang.Exception", "java.lang.Exception"="java.lang.Throwable"); while(!is.null(t)) { if(identical(t,caught)) return(TRUE); t <- unname(parents[t]); if(is.na(t)) t <- NULL }; FALSE }']
    if effect_manifest is not None:
        lines.append('  if (!requireNamespace("openssl", quietly=TRUE)) stop("openssl package required")')
        lines.append('  .effect_value <- function(x,kind) { if(kind=="bool") { if(!is.logical(x) || length(x)!=1L || is.na(x)) stop("invalid effect result") } else if(kind=="bytes") { if(!is.integer(x) || length(x)>1000000L || anyNA(x) || any(x<0L | x>255L)) stop("invalid effect result") } else { bits <- if(kind=="i32") 32L else 64L; if(!inherits(x,"bigz") || length(x)!=1L || x < -(gmp::as.bigz(2)^(bits-1L)) || x >= gmp::as.bigz(2)^(bits-1L)) stop("invalid effect result") }; x }')
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        lines.append('  .global_check <- function(heap,name,value) {')
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False);lines.append('    if(identical(name,'+name+')) {')
            if nullable: lines.append('      if(is.null(value)) return(NULL)')
            if kind=='dynamic':
                lines.append('      if(!is.list(value) || !is.character(value$tag) || length(value$tag)!=1L) stop("invalid dynamic global"); tag <- value$tag')
                if declaration.get('constraint')=='js-object-or-nullish': lines.append('      if(!(tag %in% c('+', '.join(text(repr(Type(k))) for k in ('jsobject','jsnull','jsundefined'))+'))) stop("JavaScript object global constraint")')
                lines.append('      if(tag %in% c('+text(repr(Type('jsnull')))+','+text(repr(Type('jsundefined')))+')) { if(!is.null(value$value)) stop("invalid global"); return(list(tag=tag,value=NULL)) }')
                lines.append('      if(tag=='+text(repr(Type('jsobject')))+') { o <- value$value; if(!is.environment(o) || is.null(o$id) || !identical(heap$js_objects[[as.character(o$id)]],o)) stop("foreign object"); return(list(tag=tag,value=o)) }')
                lines.append('      if(tag=='+text(repr(Type('jsfunction')))+') { f <- value$value; if(!is.environment(f)) stop("invalid function"); if(isTRUE(f$builtin)) { if(!identical(heap$js_functions[[f$name]],f)) stop("foreign function") } else if(is.null(f$id) || !identical(heap$js_user_functions[[as.character(f$id)]],f)) stop("foreign function"); return(list(tag=tag,value=f)) }')
                lines.append('      if(tag=='+text(repr(Type('text')))+' && is.integer(value$value) && length(value$value)<=1000000L && !anyNA(value$value) && all(value$value>=0L & value$value<=65535L)) return(list(tag=tag,value=as.integer(value$value)))')
                lines.append('      if(tag=='+text(repr(Type('bool')))+' && is.logical(value$value) && length(value$value)==1L && !is.na(value$value)) return(list(tag=tag,value=value$value)); if(tag %in% c('+text(repr(Type('i32')))+','+text(repr(Type('i64')))+') && inherits(value$value,"bigz") && length(value$value)==1L) { bits <- if(tag=='+text(repr(Type('i32')))+') 32L else 64L; if(value$value < -(gmp::as.bigz(2)^ (bits-1L)) || value$value >= gmp::as.bigz(2)^ (bits-1L)) stop("invalid global"); return(list(tag=tag,value=value$value)) }; stop("unsupported dynamic global")')
                lines.append('    }');continue
            elif kind=='f64': condition='!is.raw(value) || length(value)!=8L'
            elif kind=='bigint': condition='!inherits(value,"bigz") || length(value)!=1L || nchar(as.character(abs(value)),type="bytes")>4096L'
            elif kind=='bool': condition='!is.logical(value) || length(value)!=1L || is.na(value)'
            elif kind in ('i32','i64'):
                bits=32 if kind=='i32' else 64;condition='!inherits(value,"bigz") || length(value)!=1L || value < -(gmp::as.bigz(2)^'+str(bits-1)+'L) || value >= gmp::as.bigz(2)^'+str(bits-1)+'L'
            else:
                upper=255 if kind=='bytes' else 65535 if kind=='text' else 1114111;condition='!is.integer(value) || length(value)>1000000L || anyNA(value) || any(value<0L | value>'+str(upper)+'L)'
            lines.extend(['      if('+condition+') stop("invalid global"); return(value)','    }'])
        lines.extend(['    stop("unknown global")','  }', '  .new_project <- function(initial) { if(!is.list(initial) || length(initial)!='+str(len(global_manifest['globals']))+'L) stop("invalid globals"); p <- new.env(parent=emptyenv()); p$contract <- '+text(contract)+'; slots <- new.env(parent=emptyenv()); p$heap <- new.env(parent=emptyenv()); p$heap$sequence <- 0L; p$heap$elements <- 0L; p$heap$key_units <- 0L; p$heap$events <- list(); p$heap$objects <- list(); p$heap$dictionaries <- list(); p$heap$arrays <- list()'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);lines.append('    if(!('+name+' %in% names(initial))) stop("missing global"); assign('+name+',.global_check(p$heap,'+name+',initial[['+name+']]),envir=slots)')
        lines.extend(['    p$read <- function(name) { if(!exists(name,envir=slots,inherits=FALSE)) stop("unknown global"); .global_check(p$heap,name,get(name,envir=slots,inherits=FALSE)) }; p$write <- function(name,value) { if(!exists(name,envir=slots,inherits=FALSE)) stop("unknown global"); value <- .global_check(p$heap,name,value); assign(name,value,envir=slots); invisible(NULL) }', '    p','  }'])
    args=['.in'+str(i) for i in range(len(inputs))]
    run_args=args+(['.project'] if global_manifest is not None else [])+(['.effect_artifacts','.effect_adapters','.effect_permissions'] if effect_manifest is not None else [])
    lines.append('  run <- function('+', '.join(run_args)+') {')
    if effect_manifest is not None:
        lines.append('    if(!is.list(.effect_artifacts) || !is.list(.effect_adapters) || !is.character(.effect_permissions) || length(.effect_artifacts)!='+str(len(effect_manifest['effects']))+'L || length(.effect_adapters)!='+str(len(effect_manifest['effects']))+'L) stop("invalid effect bindings")')
        lines.append('    .effects <- list()')
        for effect in effect_manifest['effects']:
            symbol=text(effect['symbol']);permission=text(effect['permission']);digest=text(effect['artifactSha256'])
            lines.append('    if(!('+permission+' %in% .effect_permissions) || !is.raw(.effect_artifacts[['+symbol+']]) || as.character(openssl::sha256(.effect_artifacts[['+symbol+']]))!='+digest+' || !is.function(.effect_adapters[['+symbol+']])) stop("invalid effect binding"); .effects[['+symbol+']] <- .effect_adapters[['+symbol+']]')
    for i,op in enumerate(inputs):
        t=op['type'];arg=args[i]
        if t.kind in ('ref','dict','array','address'): continue
        if t.kind=='f64': condition='!is.raw('+arg+') || length('+arg+')!=8L'
        elif t.kind=='bigint': condition='!inherits('+arg+', "bigz") || length('+arg+')!=1L || nchar(as.character(abs('+arg+')),type="bytes")>4096L'
        elif t.kind=='bool': condition='!is.logical('+arg+') || length('+arg+')!=1L || is.na('+arg+')'
        elif t.kind in ('i32','i64'):
            bits=int(t.kind[1:]);condition='!inherits('+arg+', "bigz") || length('+arg+')!=1L || '+arg+' < gmp::as.bigz("'+str(-(1<<(bits-1)))+'") || '+arg+' >= gmp::as.bigz("'+str(1<<(bits-1))+'")'
        else:
            upper='65535L' if t.kind=='text' else '255L' if t.kind=='bytes' else '1114111L';condition='!is.integer('+arg+') || length('+arg+')>1000000L || anyNA('+arg+') || any('+arg+'<0L | '+arg+'>'+upper+')'
            if t.nullable: condition='!is.null('+arg+') && ('+condition+')'
        lines.append('    if ('+condition+') stop("invalid input")')
    if global_manifest is not None:
        lines.append('    if(!is.environment(.project) || !identical(.project$contract,'+text(contract)+')) stop("invalid project"); .heap <- .project$heap; .event_start <- length(.heap$events)')
    else: lines.append('    .heap <- new.env(parent=emptyenv()); .heap$sequence <- 0L; .heap$elements <- 0L; .heap$key_units <- 0L; .heap$events <- list(); .heap$objects <- list(); .heap$dictionaries <- list(); .heap$arrays <- list()')
    for i,op in enumerate(inputs):
        t=op['type'];arg=args[i]
        if t.kind=='ref':
            allowed=[cid for cid in classes if t.nominal in classes.mro[cid]]
            lines.append(('    if(!is.null('+arg+')) { ' if t.nullable else '    ')+ 'if(!is.list('+arg+') || !identical('+arg+'$owner,.heap) || !is.environment('+arg+'$value) || !identical(.heap$objects[[as.character('+arg+'$value$id)]],'+arg+'$value) || !('+arg+'$value$kind %in% c('+', '.join(text(cid) for cid in allowed)+'))) stop("invalid object handle"); '+arg+' <- '+arg+'$value'+(' }' if t.nullable else ''))
        elif t.kind=='address':
            lines.append(('    if(!is.null('+arg+')) { ' if t.nullable else '    ')+ 'if(!is.list('+arg+') || !identical('+arg+'$owner,.heap) || !is.environment('+arg+'$value) || is.null(.heap$address_records) || is.null('+arg+'$value$id) || '+arg+'$value$id<1L || '+arg+'$value$id>length(.heap$address_records) || !identical(.heap$address_records[['+arg+'$value$id]]$handle,'+arg+'$value) || !identical(.heap$address_records[['+arg+'$value$id]]$kind,'+text(t.element.kind)+')) stop("invalid address handle"); '+arg+' <- '+arg+'$value'+(' }' if t.nullable else ''))
        elif t.kind=='dict':
            lines.append(('    if(!is.null('+arg+')) { ' if t.nullable else '    ')+ 'if(!is.list('+arg+') || !identical('+arg+'$owner,.heap) || !is.environment('+arg+'$value) || !identical(.heap$dictionaries[[as.character('+arg+'$value$id)]],'+arg+'$value) || !identical('+arg+'$value$kind,'+text(dict_kind(t.element))+')) stop("invalid dictionary handle"); '+arg+' <- '+arg+'$value'+(' }' if t.nullable else ''))
    for i,op in enumerate(inputs):
        if op['type'].kind=='array':
            arg=args[i];lines.append(('    if(!is.null('+arg+')) { ' if op['type'].nullable else '    ')+ 'if(!is.list('+arg+') || !identical('+arg+'$owner,.heap) || !is.environment('+arg+'$value) || !identical(.heap$arrays[[as.character('+arg+'$value$id)]],'+arg+'$value) || !identical('+arg+'$value$kind,'+text(op['type'].element.kind)+')) stop("invalid array handle"); '+arg+' <- '+arg+'$value'+(' }' if op['type'].nullable else ''))
    lines.extend([
           '    .log <- function(e) { if(length(.heap$events)>=100000L) stop("RESOURCE_LIMIT"); .heap$events[[length(.heap$events)+1L]] <- e }',
           '    if(is.null(.heap$js_objects)) { .heap$js_objects <- list(); .heap$js_iterators <- list(); .heap$js_iterator_units <- 0L }',
           '    .js_kind <- function(d) { tags <- setNames(c('+', '.join(text(k) for k in ('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','bigint','text'))+'),c('+', '.join(text(repr(Type(k))) for k in ('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','bigint','text'))+')); if(!is.list(d) || is.null(tags[[d$tag]])) stop("unsupported JavaScript value"); k <- tags[[d$tag]]; if(k=="jsobject" && (!is.environment(d$value) || !identical(.heap$js_objects[[as.character(d$value$id)]],d$value))) stop("foreign JavaScript object"); if(k=="jssymbol" && (!is.environment(d$value) || !identical(.heap$js_symbols[[as.character(d$value$id)]],d$value))) stop("foreign JavaScript symbol"); if(k=="jsfunction") { if(!is.environment(d$value)) stop("invalid JavaScript function"); if(isTRUE(d$value$builtin)) { if(!identical(.heap$js_functions[[d$value$name]],d$value)) stop("foreign JavaScript function") } else if(!identical(.heap$js_user_functions[[as.character(d$value$id)]],d$value)) stop("foreign JavaScript function") }; k }',
           '    .js_truthy <- function(d) { k <- .js_kind(d); x <- d$value; if(k %in% c("jsundefined","jsnull")) return(FALSE); if(k %in% c("jsobject","jsfunction","jssymbol")) return(TRUE); if(k=="bool") return(x); if(k=="text") return(length(x)>0L); if(k=="f64") { n <- .f64_value(x); return(!is.nan(n) && n!=0) }; x!=0 }',
           '    .js_typeof <- function(d) { names <- c(jsundefined="undefined",jsnull="object",jsobject="object",jsfunction="function",jssymbol="symbol",bool="boolean",i32="number",f64="number",bigint="bigint",text="string"); as.integer(utf8ToInt(names[[.js_kind(d)]])) }',
           '    .js_to_property_key <- function(d) { k <- .js_kind(d); if(k=="text") return(d$value); s <- if(k=="jsundefined") "undefined" else if(k=="jsnull") "null" else if(k=="bool") { if(d$value) "true" else "false" } else if(k %in% c("i32","bigint")) as.character(d$value) else stop("unsupported property key conversion"); as.integer(utf8ToInt(s)) }',
           '    .js_strict_equal <- function(a,b) { ak <- .js_kind(a); bk <- .js_kind(b); if(ak %in% c("i32","f64") && bk %in% c("i32","f64")) { x <- if(ak=="i32") as.numeric(a$value) else .f64_value(a$value); y <- if(bk=="i32") as.numeric(b$value) else .f64_value(b$value); return(!is.nan(x) && !is.nan(y) && x==y) }; if(ak!=bk) return(FALSE); if(ak %in% c("jsundefined","jsnull")) return(TRUE); if(ak=="bigint") return(a$value==b$value); identical(a$value,b$value) }',
           '    if(is.null(.heap$js_functions)) .heap$js_functions <- list()', '    if(is.null(.heap$js_user_functions)) { .heap$js_user_functions <- list(); .heap$js_function_units <- 0L }',
           '    if(is.null(.heap$js_accessor_units)) .heap$js_accessor_units <- 0L',
           '    .js_object_new <- function() { if(.heap$sequence>=10000L) stop("RESOURCE_LIMIT"); .heap$sequence <- .heap$sequence+1L; o <- new.env(parent=emptyenv()); o$id <- .heap$sequence; o$properties <- new.env(parent=emptyenv()); o$symbol_properties <- new.env(parent=emptyenv()); o$symbol_count <- 0L; o$symbol_order <- list(); o$non_enumerable <- new.env(parent=emptyenv()); o$order <- list(); .heap$js_objects[[as.character(o$id)]] <- o; .log(list("js_object_new",o$id)); o }',
           '    .js_check <- function(o) { if(!is.environment(o) || !identical(.heap$js_objects[[as.character(o$id)]],o)) stop("invalid JavaScript object") }',
           '    .js_key <- function(key) paste0("k",paste(key,collapse=","))',
           '    .js_function_new <- function(arity,fn,captures) { if(.heap$sequence>=10000L || .heap$js_function_units+1L+captures>1000000L) stop("RESOURCE_LIMIT"); .heap$sequence <- .heap$sequence+1L; f <- new.env(parent=emptyenv()); f$id <- .heap$sequence; f$arity <- arity; f$fn <- fn; .heap$js_user_functions[[as.character(f$id)]] <- f; .heap$js_function_units <- .heap$js_function_units+1L+captures; .log(list("js_function_new",f$id)); list(tag='+text(repr(Type('jsfunction')))+',value=f) }',
           '    .js_call <- function(fn,receiver,args) { if(.js_kind(fn)!="jsfunction") .throw("javascript.TypeError"); if(isTRUE(fn$value$builtin)) return(.js_call_builtin(fn,receiver,args)); if(.js_kind(receiver)!="jsobject") stop("UNSUPPORTED_FEATURE: JavaScript user function receiver"); f <- fn$value; passed <- if(f$arity==0L) list() else args[seq_len(min(f$arity,length(args)))]; while(length(passed)<f$arity) passed[[length(passed)+1L]] <- list(tag='+text(repr(Type('jsundefined')))+',value=NULL); f$fn(receiver$value,passed) }',
           '    if(is.null(.heap$js_primitive_prototypes)) .heap$js_primitive_prototypes <- new.env(parent=emptyenv()); .js_primitive_prototypes <- .heap$js_primitive_prototypes; .js_visible <- function(o) { if(!is.null(o$intrinsic)) stop("UNSUPPORTED_FEATURE: JavaScript primitive prototype property") }; .js_reject_wrapper_mutation <- function(o) { if(!is.null(o$boxed) || !is.null(o$intrinsic)) stop("UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor") }',
           '    .js_visible_key <- function(o,key) { if(is.null(o$intrinsic) || exists(.js_key(key),envir=o$properties,inherits=FALSE)) return(invisible(NULL)); catalog <- list('+', '.join(k+'=c('+', '.join(text(n) for n in v)+')' for k,v in PRIMITIVE_PROTOTYPE_NAMES.items())+'); names <- catalog[[o$intrinsic]]; if(is.null(names) || any(vapply(names,function(n) identical(key,as.integer(utf8ToInt(n))),logical(1)))) stop("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor") }; .js_wrapper_fixed <- function(o,key) { if(is.null(o$boxed) || .js_kind(o$boxed)!="text") return(FALSE); if(identical(key,as.integer(c(108,101,110,103,116,104)))) return(TRUE); if(length(key)==0L || length(key)>7L || length(key)>1L && key[[1L]]==48L || any(key<48L | key>57L)) return(FALSE); as.integer(intToUtf8(key))<length(o$boxed$value) }; .js_check_wrapper_key <- function(o,key) { if(!is.null(o$intrinsic) || .js_wrapper_fixed(o,key)) stop("UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor") }',
           '    .js_to_object <- function(value) { kind <- .js_kind(value); if(kind=="jsobject") return(value$value); if(kind %in% c("jsnull","jsundefined")) .throw("javascript.TypeError"); categories <- c(text="String",bool="Boolean",i32="Number",f64="Number",bigint="BigInt"); if(!(kind %in% names(categories))) stop("UNSUPPORTED_FEATURE: JavaScript primitive wrapper type"); category <- categories[[kind]]; str <- if(kind=="text") value$value else NULL; units <- 0L; if(!is.null(str)) { if(length(str)+1L>1000000L) stop("RESOURCE_LIMIT"); if(length(str)) for(i in seq_len(length(str))-1L) units <- units+nchar(as.character(i)); if(.heap$key_units+units+6L>1000000L) stop("RESOURCE_LIMIT") }; proto <- if(exists(category,envir=.js_primitive_prototypes,inherits=FALSE)) get(category,envir=.js_primitive_prototypes,inherits=FALSE) else NULL; if(is.null(proto)) { root <- .js_object_default_prototype(); if(.heap$key_units+15L>1000000L) stop("RESOURCE_LIMIT"); proto <- .js_object_new(); proto$prototype <- root; proto$intrinsic <- category; for(method in c("toString","valueOf")) { key <- as.integer(utf8ToInt(method)); k <- .js_key(key); f <- new.env(parent=emptyenv()); f$name <- paste0(category,"#",method); f$builtin <- TRUE; .heap$js_functions[[f$name]] <- f; assign(k,list(.builtin=TRUE,value=f),envir=proto$properties); assign(k,TRUE,envir=proto$non_enumerable); proto$order[[length(proto$order)+1L]] <- key }; .heap$key_units <- .heap$key_units+15L; assign(category,proto,envir=.js_primitive_prototypes) }; if(!is.null(str) && .heap$key_units+units+6L>1000000L) stop("RESOURCE_LIMIT"); o <- .js_object_new(); o$prototype <- proto; o$boxed <- value; if(!is.null(str)) { key <- as.integer(c(108,101,110,103,116,104)); k <- .js_key(key); assign(k,list(tag='+text(repr(Type('i32')))+',value=gmp::as.bigz(length(str))),envir=o$properties); assign(k,TRUE,envir=o$non_enumerable); o$order[[length(o$order)+1L]] <- key; if(length(str)) for(i in seq_len(length(str))) { key <- as.integer(utf8ToInt(as.character(i-1L))); k <- .js_key(key); assign(k,list(tag='+text(repr(Type('text')))+',value=as.integer(str[[i]])),envir=o$properties); o$order[[length(o$order)+1L]] <- key }; .heap$key_units <- .heap$key_units+units+6L }; o }',
           '    .js_call_builtin <- function(fn,receiver,args) { fk <- .js_kind(fn); rk <- .js_kind(receiver); if(fk!="jsfunction") .throw("javascript.TypeError"); if(!isTRUE(fn$value$builtin)) stop("UNSUPPORTED_FEATURE: builtin call target"); name <- fn$value$name; arg <- if(length(args)) args[[1L]] else list(tag='+text(repr(Type('jsundefined')))+',value=NULL); boolean <- function(x) list(tag='+text(repr(Type('bool')))+',value=x); if(grepl("#",name,fixed=TRUE)) { parts <- strsplit(name,"#",fixed=TRUE)[[1L]]; category <- parts[[1L]]; method <- parts[[2L]]; actual <- receiver; kind <- rk; if(rk=="jsobject") { o <- receiver$value; if(!is.null(o$intrinsic)) stop("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver"); if(is.null(o$boxed)) .throw("javascript.TypeError"); actual <- o$boxed; kind <- .js_kind(actual) }; expected <- list(String=c("text"),Boolean=c("bool"),Number=c("i32","f64"),BigInt=c("bigint"))[[category]]; if(is.null(expected) || !(kind %in% expected)) .throw("javascript.TypeError"); if(method=="valueOf") return(actual); if(method!="toString") stop("UNSUPPORTED_FEATURE"); if(category %in% c("Number","BigInt") && length(args)>0L) stop("UNSUPPORTED_FEATURE: JavaScript numeric toString radix"); if(kind=="text") return(actual); if(kind=="f64") stop("UNSUPPORTED_FEATURE: JavaScript Number toString f64"); result <- if(kind=="bool") if(actual$value) "true" else "false" else as.character(actual$value); return(list(tag='+text(repr(Type('text')))+',value=as.integer(utf8ToInt(result)))) }; if(name=="isPrototypeOf") { if(.js_kind(arg)!="jsobject") return(boolean(FALSE)); if(rk %in% c("jsnull","jsundefined")) .throw("javascript.TypeError"); if(rk!="jsobject") stop("UNSUPPORTED_FEATURE: primitive receiver boxing"); x <- arg$value$prototype; while(!is.null(x)) { if(identical(x,receiver$value)) return(boolean(TRUE)); x <- x$prototype }; return(boolean(FALSE)) }; if(name=="toString") { if(rk=="jssymbol") stop("UNSUPPORTED_FEATURE: JavaScript symbol builtin receiver"); labels <- c(jsnull="Null",jsundefined="Undefined",jsobject="Object",jsfunction="Function",bool="Boolean",i32="Number",f64="Number",bigint="BigInt",text="String"); label <- labels[[rk]]; if(rk=="jsobject") { o <- receiver$value; label <- if(!is.null(o$intrinsic)) o$intrinsic else if(!is.null(o$boxed)) labels[[.js_kind(o$boxed)]] else "Object" }; return(list(tag='+text(repr(Type('text')))+',value=as.integer(utf8ToInt(paste0("[object ",label,"]"))))) }; if(rk %in% c("jsnull","jsundefined")) .throw("javascript.TypeError"); if(rk!="jsobject") stop("UNSUPPORTED_FEATURE: primitive receiver boxing"); if(name=="valueOf") return(receiver); if(name %in% c("hasOwnProperty","propertyIsEnumerable")) { key <- .js_to_property_key(arg); k <- .js_key(key); o <- receiver$value; .js_visible(o); .log(list("js_property_has",o$id)); found <- exists(k,envir=o$properties,inherits=FALSE) && (name=="hasOwnProperty" || !exists(k,envir=o$non_enumerable,inherits=FALSE)); return(boolean(found)) }; stop("UNSUPPORTED_FEATURE: JavaScript builtin function call") }',
           '    .js_object_default_prototype <- function() { if(!is.null(.heap$js_default_prototype)) return(.heap$js_default_prototype); names <- c("constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"); units <- sum(nchar(names)); if(.heap$key_units+units>1000000L) stop("RESOURCE_LIMIT"); o <- .js_object_new(); for(name in names) { key <- as.integer(utf8ToInt(name)); k <- .js_key(key); if(name=="__proto__") p <- list(.proto_accessor=TRUE) else { f <- new.env(parent=emptyenv()); f$name <- name; f$builtin <- TRUE; .heap$js_functions[[name]] <- f; p <- list(.builtin=TRUE,value=f) }; assign(k,p,envir=o$properties); assign(k,TRUE,envir=o$non_enumerable); o$order[[length(o$order)+1L]] <- key }; .heap$key_units <- .heap$key_units+units; .heap$js_default_prototype <- o; o }',
           '    .js_set_prototype <- function(o,v) { .js_check(o); if(!is.null(o$intrinsic)) stop("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation"); kind <- .js_kind(v); p <- if(kind=="jsnull") NULL else if(kind=="jsobject") v$value else .throw("javascript.TypeError"); if(identical(o,.heap$js_default_prototype) && !identical(p,o$prototype)) .throw("javascript.TypeError"); x <- p; while(!is.null(x)) { if(identical(x,o)) .throw("javascript.TypeError"); x <- x$prototype }; .log(list("js_prototype_set",o$id)); o$prototype <- p; invisible(NULL) }',
           '    .js_set_literal_prototype <- function(o,value) { .js_check(o); k <- .js_kind(value); if(k %in% c("jsobject","jsnull")) .js_set_prototype(o,value); invisible(NULL) }',
           '    .js_target_units <- function(x) if(is.null(x)) 0L else if(is.list(x) && is.function(x$callback)) 1L+x$captures else length(x); .js_accessor_units <- function(p) if(is.list(p) && isTRUE(p$.accessor)) .js_target_units(p$getter)+.js_target_units(p$setter) else 0L',
           '    if(is.null(.heap$js_symbols)) .heap$js_symbols <- new.env(parent=emptyenv()); if(is.null(.heap$js_symbol_units)) .heap$js_symbol_units <- 0L; .js_symbol_new <- function(description) { kind <- .js_kind(description); if(kind=="jssymbol") .throw("javascript.TypeError"); desc <- if(kind=="jsundefined") NULL else .js_to_property_key(description); units <- length(desc); if(.heap$js_symbol_units+units>1000000L || .heap$sequence>=10000L) stop("RESOURCE_LIMIT"); .heap$sequence <- .heap$sequence+1L; symbol <- new.env(parent=emptyenv()); symbol$id <- .heap$sequence; assign(as.character(symbol$id),symbol,envir=.heap$js_symbols); .heap$js_symbol_units <- .heap$js_symbol_units+units; .log(list("js_symbol_new",symbol$id)); list(tag='+text(repr(Type('jssymbol')))+',value=symbol) }; .js_symbol_iterator <- function() { if(is.null(.heap$js_iterator_symbol)) .heap$js_iterator_symbol <- .js_symbol_new(list(tag='+text(repr(Type('text')))+',value=as.integer(utf8ToInt("Symbol.iterator"))))$value; list(tag='+text(repr(Type('jssymbol')))+',value=.heap$js_iterator_symbol) }; .js_to_property_key_value <- function(value) if(.js_kind(value)=="jssymbol") value else list(tag='+text(repr(Type('text')))+',value=.js_to_property_key(value)); .js_symbol_key <- function(key) { if(.js_kind(key)!="jssymbol") stop("invalid symbol key"); key$value }',
           '    .js_object_get_property <- function(o,k) { t <- .js_kind(k); if(t=="jssymbol") return(.js_object_get_symbol(o,k)); if(t=="text") return(.js_object_get(o,k$value)); stop("invalid property key") }; .js_object_has_property <- function(o,k,own) { t <- .js_kind(k); if(t=="jssymbol") return(.js_object_has_symbol(o,k,own)); if(t=="text") return(.js_object_has(o,k$value,own)); stop("invalid property key") }; .js_object_delete_property <- function(o,k) { t <- .js_kind(k); if(t=="jssymbol") return(.js_object_delete_symbol(o,k)); if(t=="text") return(.js_object_delete(o,k$value)); stop("invalid property key") }; .js_object_set_property <- function(o,k,v,define) { t <- .js_kind(k); if(t=="jssymbol") return(.js_object_set_symbol(o,k,v,define)); if(t=="text") { if(define) return(.js_object_define_data(o,k$value,v)); return(.js_object_set(o,k$value,v)) }; stop("invalid property key") }; .js_object_define_callable_property_accessor <- function(o,k,mode,callback,captures) { t <- .js_kind(k); if(t=="jssymbol") return(.js_object_define_callable_symbol_accessor(o,k,mode,callback,captures)); if(t=="text") return(.js_object_define_callable_accessor(o,k$value,mode,callback,captures)); stop("invalid property key") }',
           '    .js_object_get_symbol <- function(o,key) { symbol <- .js_symbol_key(key); if(identical(symbol,.heap$js_iterator_symbol)) return(.js_object_get_iterator_symbol(o)); .js_check(o); k <- as.character(symbol$id); x <- o; while(!is.null(x)) { if(!is.null(x$intrinsic)) stop("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); if(exists(k,envir=x$symbol_properties,inherits=FALSE)) { .log(list("js_symbol_get",o$id,symbol$id)); p <- get(k,envir=x$symbol_properties,inherits=FALSE); if(isTRUE(p$.accessor)) return(if(is.null(p$getter)) list(tag='+text(repr(Type('jsundefined')))+',value=NULL) else p$getter$callback(o)); return(p) }; x <- x$prototype }; .log(list("js_symbol_get",o$id,symbol$id)); list(tag='+text(repr(Type('jsundefined')))+',value=NULL) }; .js_object_has_symbol <- function(o,key,own) { symbol <- .js_symbol_key(key); if(identical(symbol,.heap$js_iterator_symbol)) return(if(own) .js_object_has_own_iterator_symbol(o) else .js_object_has_iterator_symbol(o)); .js_check(o); k <- as.character(symbol$id); x <- o; found <- FALSE; while(!is.null(x)) { if(!is.null(x$intrinsic)) stop("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); if(exists(k,envir=x$symbol_properties,inherits=FALSE)) { found <- TRUE; break }; x <- if(own) NULL else x$prototype }; .log(list("js_symbol_has",o$id,symbol$id,own)); found }',
           '    .js_object_set_symbol <- function(o,key,value,define) { symbol <- .js_symbol_key(key); if(identical(symbol,.heap$js_iterator_symbol)) { if(define) .js_object_define_iterator_symbol(o,value) else .js_object_set_iterator_symbol(o,value); return(invisible(NULL)) }; .js_check(o); .js_reject_wrapper_mutation(o); k <- as.character(symbol$id); if(!define) { x <- o; while(!is.null(x)) { if(!is.null(x$intrinsic)) stop("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); if(exists(k,envir=x$symbol_properties,inherits=FALSE)) { p <- get(k,envir=x$symbol_properties,inherits=FALSE); if(isTRUE(p$.accessor)) { .log(list("js_symbol_set",o$id,symbol$id)); if(!is.null(p$setter)) p$setter$callback(o,value); return(invisible(NULL)) }; break }; x <- x$prototype } }; fresh <- !exists(k,envir=o$symbol_properties,inherits=FALSE); old <- if(fresh) NULL else get(k,envir=o$symbol_properties,inherits=FALSE); if(fresh && (length(o$order)+o$symbol_count+as.integer(!is.null(o$iterator_symbol))>=1000000L || .heap$key_units+1L>1000000L)) stop("RESOURCE_LIMIT"); .log(list(if(define) "js_symbol_define" else "js_symbol_set",o$id,symbol$id)); assign(k,value,envir=o$symbol_properties); if(fresh) { o$symbol_count <- o$symbol_count+1L; o$symbol_order <- c(o$symbol_order,list(symbol)); .heap$key_units <- .heap$key_units+1L } else .heap$js_accessor_units <- .heap$js_accessor_units-.js_accessor_units(old); invisible(NULL) }; .js_object_delete_symbol <- function(o,key) { symbol <- .js_symbol_key(key); if(identical(symbol,.heap$js_iterator_symbol)) return(.js_object_delete_iterator_symbol(o)); .js_check(o); .js_reject_wrapper_mutation(o); .log(list("js_symbol_delete",o$id,symbol$id)); k <- as.character(symbol$id); if(exists(k,envir=o$symbol_properties,inherits=FALSE)) { old <- get(k,envir=o$symbol_properties,inherits=FALSE); rm(list=k,envir=o$symbol_properties); o$symbol_order <- Filter(function(x) !identical(x,symbol),o$symbol_order); o$symbol_count <- o$symbol_count-1L; .heap$key_units <- .heap$key_units-1L; .heap$js_accessor_units <- .heap$js_accessor_units-.js_accessor_units(old) }; TRUE }',
           '    .js_object_define_callable_symbol_accessor <- function(o,key,mode,callback,captures) { symbol <- .js_symbol_key(key); if(identical(symbol,.heap$js_iterator_symbol)) return(.js_object_define_callable_iterator_accessor(o,mode,callback,captures)); .js_check(o); .js_reject_wrapper_mutation(o); k <- as.character(symbol$id); fresh <- !exists(k,envir=o$symbol_properties,inherits=FALSE); old <- if(fresh) NULL else get(k,envir=o$symbol_properties,inherits=FALSE); if(fresh && (length(o$order)+o$symbol_count+as.integer(!is.null(o$iterator_symbol))>=1000000L || .heap$key_units+1L>1000000L)) stop("RESOURCE_LIMIT"); prior <- if(is.list(old) && isTRUE(old$.accessor)) old else list(getter=NULL,setter=NULL); target <- list(callback=callback,captures=captures); nextp <- list(.accessor=TRUE,getter=if(mode=="get") target else prior$getter,setter=if(mode=="set") target else prior$setter); units <- .heap$js_accessor_units-.js_accessor_units(old)+.js_accessor_units(nextp); if(units>1000000L) stop("RESOURCE_LIMIT"); .log(list("js_symbol_accessor",o$id,symbol$id,mode)); assign(k,nextp,envir=o$symbol_properties); if(fresh) { o$symbol_count <- o$symbol_count+1L; o$symbol_order <- c(o$symbol_order,list(symbol)); .heap$key_units <- .heap$key_units+1L }; .heap$js_accessor_units <- units; invisible(NULL) }',
           '    .js_object_get <- function(o,key,depth=0L) { if(depth>128L) stop("RESOURCE_LIMIT"); .js_check(o); k <- .js_key(key); x <- o; while(!is.null(x)) { .js_visible_key(x,key); if(exists(k,envir=x$properties,inherits=FALSE)) { .log(list("js_property_get",o$id)); p <- get(k,envir=x$properties,inherits=FALSE); if(isTRUE(p$.builtin)) return(list(tag='+text(repr(Type('jsfunction')))+',value=p$value)); if(isTRUE(p$.proto_accessor)) return(if(is.null(o$prototype)) list(tag='+text(repr(Type('jsnull')))+',value=NULL) else list(tag='+text(repr(Type('jsobject')))+',value=o$prototype)); if(isTRUE(p$.accessor)) return(if(is.null(p$getter)) list(tag='+text(repr(Type('jsundefined')))+',value=NULL) else if(is.list(p$getter) && is.function(p$getter$callback)) p$getter$callback(o) else .js_object_get(o,p$getter,depth+1L)); return(p) }; x <- x$prototype }; .log(list("js_property_get",o$id)); list(tag='+text(repr(Type('jsundefined')))+',value=NULL) }',
           '    .js_object_has <- function(o,key,own) { .js_check(o); k <- .js_key(key); x <- o; found <- FALSE; while(!is.null(x)) { .js_visible_key(x,key); if(exists(k,envir=x$properties,inherits=FALSE)) { found <- TRUE; break }; x <- if(own) NULL else x$prototype }; .log(list("js_property_has",o$id)); found }',
           '    .js_fresh <- function(o,key) { .js_check(o); .js_check_wrapper_key(o,key); fresh <- !exists(.js_key(key),envir=o$properties,inherits=FALSE); if(fresh && (length(o$order)+o$symbol_count+as.integer(!is.null(o$iterator_symbol))>=1000000L || .heap$key_units+length(key)>1000000L)) stop("RESOURCE_LIMIT"); fresh }',
           '    .js_add_key <- function(o,key,fresh) { if(fresh) { o$order[[length(o$order)+1L]] <- as.integer(key); .heap$key_units <- .heap$key_units+length(key) } }',
           '    .js_object_set <- function(o,key,value,depth=0L) { if(depth>128L) stop("RESOURCE_LIMIT"); .js_check(o); .js_check_wrapper_key(o,key); k <- .js_key(key); x <- o; while(!is.null(x)) { .js_visible_key(x,key); if(exists(k,envir=x$properties,inherits=FALSE)) { p <- get(k,envir=x$properties,inherits=FALSE); if(isTRUE(p$.proto_accessor)) { .log(list("js_property_set",o$id)); kind <- .js_kind(value); if(kind %in% c("jsobject","jsnull")) .js_set_prototype(o,value); return(invisible(NULL)) }; if(isTRUE(p$.accessor)) { .log(list("js_property_set",o$id)); if(is.list(p$setter) && is.function(p$setter$callback)) p$setter$callback(o,value) else if(!is.null(p$setter)) .js_object_set(o,p$setter,value,depth+1L); return(invisible(NULL)) }; break }; x <- x$prototype }; fresh <- .js_fresh(o,key); .log(list("js_property_set",o$id)); assign(k,value,envir=o$properties); .js_add_key(o,key,fresh); invisible(NULL) }',
           '    .js_object_define_data <- function(o,key,value) { fresh <- .js_fresh(o,key); k <- .js_key(key); old <- if(fresh) NULL else get(k,envir=o$properties,inherits=FALSE); .log(list("js_property_define",o$id)); assign(k,value,envir=o$properties); if(exists(k,envir=o$non_enumerable,inherits=FALSE)) rm(list=k,envir=o$non_enumerable); .js_add_key(o,key,fresh); .heap$js_accessor_units <- .heap$js_accessor_units-.js_accessor_units(old); invisible(NULL) }',
           '    .js_object_define_forward_accessor <- function(o,key,mode,field) { fresh <- .js_fresh(o,key); k <- .js_key(key); old <- if(fresh) NULL else get(k,envir=o$properties,inherits=FALSE); prior <- if(is.list(old) && isTRUE(old$.accessor)) old else list(getter=NULL,setter=NULL); nextp <- list(.accessor=TRUE,getter=if(mode=="get") as.integer(field) else prior$getter,setter=if(mode=="set") as.integer(field) else prior$setter); units <- .heap$js_accessor_units-.js_accessor_units(old)+.js_accessor_units(nextp); if(units>1000000L) stop("RESOURCE_LIMIT"); .log(list("js_accessor_define",o$id)); assign(k,nextp,envir=o$properties); if(exists(k,envir=o$non_enumerable,inherits=FALSE)) rm(list=k,envir=o$non_enumerable); .js_add_key(o,key,fresh); .heap$js_accessor_units <- units; invisible(NULL) }',
           '    .js_object_define_callable_accessor <- function(o,key,mode,callback,captures) { fresh <- .js_fresh(o,key); k <- .js_key(key); old <- if(fresh) NULL else get(k,envir=o$properties,inherits=FALSE); prior <- if(is.list(old) && isTRUE(old$.accessor)) old else list(getter=NULL,setter=NULL); target <- list(callback=callback,captures=captures); nextp <- list(.accessor=TRUE,getter=if(mode=="get") target else prior$getter,setter=if(mode=="set") target else prior$setter); units <- .heap$js_accessor_units-.js_accessor_units(old)+.js_accessor_units(nextp); if(units>1000000L) stop("RESOURCE_LIMIT"); .log(list("js_accessor_define",o$id)); assign(k,nextp,envir=o$properties); if(exists(k,envir=o$non_enumerable,inherits=FALSE)) rm(list=k,envir=o$non_enumerable); .js_add_key(o,key,fresh); .heap$js_accessor_units <- units; invisible(NULL) }',
           '    .js_object_delete <- function(o,key) { .js_check(o); if(!is.null(o$intrinsic)) stop("UNSUPPORTED_FEATURE: JavaScript intrinsic descriptor"); k <- .js_key(key); .log(list("js_property_delete",o$id)); if(.js_wrapper_fixed(o,key)) return(FALSE); if(exists(k,envir=o$properties,inherits=FALSE)) { old <- get(k,envir=o$properties,inherits=FALSE); rm(list=k,envir=o$properties); if(exists(k,envir=o$non_enumerable,inherits=FALSE)) rm(list=k,envir=o$non_enumerable); o$order <- Filter(function(x) !identical(x,as.integer(key)),o$order); .heap$key_units <- .heap$key_units-length(key); .heap$js_accessor_units <- .heap$js_accessor_units-.js_accessor_units(old) }; TRUE }',
           '    .js_index <- function(key) { if(length(key)==0L || length(key)>10L || length(key)>1L && key[[1L]]==48L || any(key<48L | key>57L)) return(NA_real_); n <- 0; for(x in key) n <- n*10+x-48; if(n<4294967295) n else NA_real_ }',
           '    .js_object_symbol_keys <- function(o) { .js_check(o); .js_visible(o); keys <- lapply(o$symbol_order,function(symbol) if(is.null(symbol)) .js_symbol_iterator() else list(tag='+text(repr(Type('jssymbol')))+',value=symbol)); if(.heap$sequence>=10000L || .heap$js_iterator_units+length(keys)>1000000L) stop("RESOURCE_LIMIT"); .heap$sequence <- .heap$sequence+1L; it <- new.env(parent=emptyenv()); it$id <- .heap$sequence; it$keys <- keys; it$index <- 1L; it$done <- FALSE; it$symbol_keys <- TRUE; .heap$js_iterators[[as.character(it$id)]] <- it; .heap$js_iterator_units <- .heap$js_iterator_units+length(keys); .log(list("js_symbol_keys_iterator",o$id)); it }',
           '    .js_object_keys <- function(o) { .js_check(o); .js_visible(o); keys0 <- Filter(function(x) !exists(.js_key(x),envir=o$non_enumerable,inherits=FALSE),o$order); units <- sum(vapply(keys0,function(x) length(x)+1L,integer(1L))); if(.heap$sequence>=10000L || .heap$js_iterator_units+units>1000000L) stop("RESOURCE_LIMIT"); indices <- vapply(keys0,.js_index,numeric(1L)); numeric <- which(!is.na(indices)); other <- which(is.na(indices)); keys <- keys0[c(numeric[order(indices[numeric])],other)]; .heap$sequence <- .heap$sequence+1L; it <- new.env(parent=emptyenv()); it$id <- .heap$sequence; it$keys <- keys; it$index <- 1L; it$done <- FALSE; .heap$js_iterators[[as.character(it$id)]] <- it; .heap$js_iterator_units <- .heap$js_iterator_units+units; .log(list("js_keys_iterator",o$id)); it }',
           '    .js_iter_check <- function(it) { if(!is.environment(it) || !identical(.heap$js_iterators[[as.character(it$id)]],it)) stop("invalid iterator") }',
           '    .js_object_get_iterator_symbol <- function(o) { .js_check(o); x <- o; while(!is.null(x)) { .js_visible(x); if(!is.null(x$iterator_symbol)) { .log(list("js_iterator_symbol_get",o$id)); value <- x$iterator_symbol; if(is.list(value) && isTRUE(value$.accessor)) return(if(is.null(value$getter)) list(tag='+text(repr(Type('jsundefined')))+',value=NULL) else value$getter$callback(o)); return(value) }; x <- x$prototype }; .log(list("js_iterator_symbol_get",o$id)); list(tag='+text(repr(Type('jsundefined')))+',value=NULL) }',
           '    .js_object_get_prototype <- function(o) { .js_check(o); .log(list("js_prototype_get",o$id)); if(is.null(o$prototype)) list(tag='+text(repr(Type('jsnull')))+',value=NULL) else list(tag='+text(repr(Type('jsobject')))+',value=o$prototype) }',
           '    .js_object_has_iterator_symbol <- function(o) { .js_check(o); x <- o; found <- FALSE; while(!is.null(x)) { .js_visible(x); if(!is.null(x$iterator_symbol)) { found <- TRUE; break }; x <- x$prototype }; .log(list("js_iterator_symbol_has_inherited",o$id)); found }',
           '    .js_object_has_own_iterator_symbol <- function(o) { .js_check(o); .js_visible(o); .log(list("js_iterator_symbol_has",o$id)); !is.null(o$iterator_symbol) }',
           '    .js_object_set_iterator_symbol <- function(o,value) { .js_check(o); .js_reject_wrapper_mutation(o); x <- o; while(!is.null(x)) { .js_visible(x); descriptor <- x$iterator_symbol; if(is.list(descriptor) && isTRUE(descriptor$.accessor)) { .log(list("js_iterator_symbol_set",o$id)); if(!is.null(descriptor$setter)) descriptor$setter$callback(o,value); return(invisible(NULL)) }; if(!is.null(descriptor)) break; x <- x$prototype }; if(is.null(o$iterator_symbol) && (length(o$order)+o$symbol_count>=1000000L || .heap$key_units+1L>1000000L)) stop("RESOURCE_LIMIT"); .log(list("js_iterator_symbol_set",o$id)); if(is.null(o$iterator_symbol)) { .heap$key_units <- .heap$key_units+1L; o$symbol_order <- c(o$symbol_order,list(NULL)) }; o$iterator_symbol <- value; invisible(NULL) }',
           '    .js_object_delete_iterator_symbol <- function(o) { .js_check(o); .js_reject_wrapper_mutation(o); .log(list("js_iterator_symbol_delete",o$id)); if(!is.null(o$iterator_symbol)) { .heap$js_accessor_units <- .heap$js_accessor_units-.js_accessor_units(o$iterator_symbol); o$iterator_symbol <- NULL; o$symbol_order <- Filter(function(x) !is.null(x),o$symbol_order); .heap$key_units <- .heap$key_units-1L }; TRUE }',
           '    .js_object_define_iterator_symbol <- function(o,value) { .js_check(o); .js_reject_wrapper_mutation(o); old <- o$iterator_symbol; if(is.null(old) && (length(o$order)+o$symbol_count>=1000000L || .heap$key_units+1L>1000000L)) stop("RESOURCE_LIMIT"); .log(list("js_iterator_symbol_define",o$id)); if(is.null(old)) { .heap$key_units <- .heap$key_units+1L; o$symbol_order <- c(o$symbol_order,list(NULL)) }; .heap$js_accessor_units <- .heap$js_accessor_units-.js_accessor_units(old); o$iterator_symbol <- value; invisible(NULL) }',
           '    .js_object_define_callable_iterator_accessor <- function(o,mode,callback,captures) { .js_check(o); .js_reject_wrapper_mutation(o); old <- o$iterator_symbol; fresh <- is.null(old); if(fresh && (length(o$order)+o$symbol_count>=1000000L || .heap$key_units+1L>1000000L)) stop("RESOURCE_LIMIT"); prior <- if(is.list(old) && isTRUE(old$.accessor)) old else list(getter=NULL,setter=NULL); target <- list(callback=callback,captures=captures); nextp <- list(.accessor=TRUE,getter=if(mode=="get") target else prior$getter,setter=if(mode=="set") target else prior$setter); units <- .heap$js_accessor_units-.js_accessor_units(old)+.js_accessor_units(nextp); if(units>1000000L) stop("RESOURCE_LIMIT"); .log(list("js_iterator_symbol_accessor",o$id)); if(fresh) { .heap$key_units <- .heap$key_units+1L; o$symbol_order <- c(o$symbol_order,list(NULL)) }; .heap$js_accessor_units <- units; o$iterator_symbol <- nextp; invisible(NULL) }',
           '    .js_primitive_get <- function(value,key) { kind <- .js_kind(value); if(kind=="jsobject") return(.js_object_get(value$value,key)); if(kind %in% c("jsnull","jsundefined")) .throw("javascript.TypeError"); if(kind %in% c("bool","i32","f64","bigint") && length(key)>0L && length(key)<=7L && all(key>=48L & key<=57L) && (length(key)==1L || key[[1L]]!=48L)) return(.js_primitive_get(list(tag='+text(repr(Type('text')))+',value=integer(0)),key)); if(kind=="text") { str <- value$value; if(identical(key,as.integer(c(108,101,110,103,116,104)))) return(list(tag='+text(repr(Type('i32')))+',value=gmp::as.bigz(length(str)))); if(length(key)>0L && length(key)<=7L && all(key>=48L & key<=57L) && (length(key)==1L || key[[1L]]!=48L)) { index <- as.integer(paste0(intToUtf8(key),collapse="")); if(index<length(str)) return(list(tag='+text(repr(Type('text')))+',value=as.integer(str[[index+1L]]))); if(is.null(.heap$js_default_prototype) || !exists(.js_key(key),envir=.heap$js_default_prototype$properties,inherits=FALSE)) return(list(tag='+text(repr(Type('jsundefined')))+',value=NULL)); inherited <- get(.js_key(key),envir=.heap$js_default_prototype$properties,inherits=FALSE); if(is.list(inherited) && !is.null(inherited$tag)) return(inherited) } }; stop("UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing") }',
           '    .js_require_object <- function(v) { if(.js_kind(v)!="jsobject") .throw("javascript.TypeError"); .js_check(v$value); v$value }',
           '    .js_iterator_from_object <- function(o) { .js_check(o); next_value <- .js_object_get(o,c(110L,101L,120L,116L)); receiver <- function(x) list(tag='+text(repr(Type('jsobject')))+',value=x); .js_user_iterator_new(o,function(x) .js_call(next_value,receiver(x),list()),function(x) { close <- .js_object_get(x,c(114L,101L,116L,117L,114L,110L)); if(.js_kind(close) %in% c("jsundefined","jsnull")) receiver(x) else .js_call(close,receiver(x),list()) },0L) }',
           '    .js_user_iterator_new <- function(receiver,next_fn,close_fn,captures) { .js_check(receiver); if(.heap$sequence>=10000L || .heap$js_iterator_units+1L+captures>1000000L) stop("RESOURCE_LIMIT"); .heap$sequence <- .heap$sequence+1L; it <- new.env(parent=emptyenv()); it$id <- .heap$sequence; it$receiver <- receiver; it$next_fn <- next_fn; it$close_fn <- close_fn; it$done <- FALSE; .heap$js_iterators[[as.character(it$id)]] <- it; .heap$js_iterator_units <- .heap$js_iterator_units+1L+captures; .log(list("js_user_iterator",receiver$id)); it }',
           '    .js_iterator_next <- function(it) { .js_iter_check(it); .log(list("js_iterator_next",it$id)); if(is.function(it$next_fn)) { if(it$done) return(list(tag='+text(repr(Type('jsundefined')))+',value=NULL)); result <- it$next_fn(it$receiver); if(.js_kind(result)!="jsobject") .throw("javascript.TypeError"); obj <- result$value; if(.js_truthy(.js_object_get(obj,as.integer(utf8ToInt("done"))))) { it$done <- TRUE; return(list(tag='+text(repr(Type('jsundefined')))+',value=NULL)) }; return(.js_object_get(obj,as.integer(utf8ToInt("value")))) }; if(it$done || it$index>length(it$keys)) { it$done <- TRUE; return(list(tag='+text(repr(Type('jsundefined')))+',value=NULL)) }; key <- it$keys[[it$index]]; it$index <- it$index+1L; if(isTRUE(it$symbol_keys)) return(key); list(tag='+text(repr(Type('text')))+',value=key) }',
           '    .js_iterator_done <- function(it) { .js_iter_check(it); it$done }',
           '    .js_iterator_close <- function(it) { .js_iter_check(it); .log(list("js_iterator_close",it$id)); was_done <- it$done; it$done <- TRUE; if(!was_done && is.function(it$close_fn)) { result <- it$close_fn(it$receiver); if(.js_kind(result)!="jsobject") .throw("javascript.TypeError") }; it$done <- TRUE; invisible(NULL) }',
           '    .object_class <- function(o) { if(is.null(o)) .throw("java.lang.NullPointerException"); o$kind }',
           '    .allocate <- function(kind,keys,values) { if(.heap$sequence>=10000L) stop("RESOURCE_LIMIT"); .heap$sequence <- .heap$sequence+1L; o <- new.env(parent=emptyenv()); o$id <- .heap$sequence; .heap$objects[[as.character(o$id)]] <- o; o$kind <- kind; o$fields <- new.env(parent=emptyenv()); for(i in seq_along(keys)) assign(keys[[i]],values[[i]],envir=o$fields); .log(list("allocate",o$id,kind)); o }',
           '    .load <- function(o,f) { if(is.null(o)) .throw("java.lang.NullPointerException"); key <- as.character(o$id); if(!is.null(.heap$owned_roots[[key]]) && isTRUE(.heap$address_dead[[key]])) .throw("c.UndefinedBehavior"); .log(list("load",o$id,f)); get(f,envir=o$fields,inherits=FALSE) }',
           '    .store <- function(o,f,v) { if(is.null(o)) .throw("java.lang.NullPointerException"); key <- as.character(o$id); if(!is.null(.heap$owned_roots[[key]]) && isTRUE(.heap$address_dead[[key]])) .throw("c.UndefinedBehavior"); if(f %in% .heap$owned_edges[[key]] && !identical(get(f,envir=o$fields,inherits=FALSE),v)) stop("owned subobject cannot be rebound"); .log(list("store",o$id,f)); assign(f,v,envir=o$fields); invisible(NULL) }',
           '    .dict_key <- function(k) paste0("k",paste(k,collapse=","))',
           '    .dict_new <- function(kind) { if(.heap$sequence>=10000L) stop("RESOURCE_LIMIT"); .heap$sequence <- .heap$sequence+1L; d <- new.env(parent=emptyenv()); d$id <- .heap$sequence; d$kind <- kind; .heap$dictionaries[[as.character(d$id)]] <- d; d$values <- new.env(parent=emptyenv()); d$order <- character(0); d$n <- 0L; .log(list("dict_new",d$id)); d }',
           '    .dict_length <- function(d) { if(is.null(d)) .throw("java.lang.NullPointerException"); .log(list("dict_length",d$id)); gmp::as.bigz(d$n) }',
           '    .dict_key_at <- function(d,i) { if(is.null(d)) .throw("java.lang.NullPointerException"); if(i<0 || i>=d$n) .throw("python.IndexError"); j <- as.integer(i)+1L; .log(list("dict_key_at",d$id,j-1L)); key <- substring(d$order[[j]],2L); if(!nzchar(key)) integer(0) else as.integer(strsplit(key,",",fixed=TRUE)[[1L]]) }',
           '    .dict_contains <- function(d,k) { if(is.null(d)) .throw("java.lang.NullPointerException"); .log(list("dict_contains",d$id,k)); exists(.dict_key(k),envir=d$values,inherits=FALSE) }',
           '    .dict_get <- function(d,k) { if(is.null(d)) .throw("java.lang.NullPointerException"); key <- .dict_key(k); if(!exists(key,envir=d$values,inherits=FALSE)) .throw("python.KeyError"); .log(list("dict_get",d$id,k)); get(key,envir=d$values,inherits=FALSE) }',
           '    .dict_set <- function(d,k,v) { if(is.null(d)) .throw("java.lang.NullPointerException"); key <- .dict_key(k); fresh <- !exists(key,envir=d$values,inherits=FALSE); if(fresh && (.heap$elements>=1000000L || .heap$key_units+length(k)>1000000L)) stop("RESOURCE_LIMIT"); .log(list("dict_set",d$id,k)); assign(key,v,envir=d$values); if(fresh) { d$n <- d$n+1L; d$order <- c(d$order,key); .heap$elements <- .heap$elements+1L; .heap$key_units <- .heap$key_units+length(k) }; invisible(NULL) }',
           '    .dict_delete <- function(d,k) { if(is.null(d)) .throw("java.lang.NullPointerException"); key <- .dict_key(k); if(!exists(key,envir=d$values,inherits=FALSE)) .throw("python.KeyError"); .log(list("dict_delete",d$id,k)); rm(list=key,envir=d$values); d$order <- d$order[d$order!=key]; d$n <- d$n-1L; .heap$elements <- .heap$elements-1L; .heap$key_units <- .heap$key_units-length(k); invisible(NULL) }',
           '    .array_new <- function(kind,n) { if(n<0) .throw("java.lang.NegativeArraySizeException"); if(n>1000000 || .heap$elements+as.integer(n)>1000000 || .heap$sequence>=10000L) stop("RESOURCE_LIMIT"); n <- as.integer(n); value <- if(kind=="bool") FALSE else if(kind=="dynamic") list(tag='+text(repr(Type('bool')))+',value=FALSE) else if(kind=="f64") raw(8L) else if(kind=="i32" || kind=="i64" || kind=="bigint") gmp::as.bigz(0) else NULL; .heap$sequence <- .heap$sequence+1L; .heap$elements <- .heap$elements+n; a <- new.env(parent=emptyenv()); a$id <- .heap$sequence; a$kind <- kind; .heap$arrays[[as.character(a$id)]] <- a; a$values <- rep(list(value),n); .log(list("array_new",a$id,n)); a }',
           '    .array_length <- function(a) { if(is.null(a)) .throw("java.lang.NullPointerException"); .log(list("array_length",a$id)); length(a$values) }',
           '    .check <- function(a,i) { if(is.null(a)) .throw("java.lang.NullPointerException"); if(i<0 || i>=length(a$values)) .throw("java.lang.ArrayIndexOutOfBoundsException"); as.integer(i)+1L }',
           '    .array_load <- function(a,i) { j <- .check(a,i); .log(list("array_load",a$id,j-1L)); a$values[[j]] }',
           '    .addr_init <- function() { if(is.null(.heap$address_records)) { .heap$address_records <- list(); .heap$address_epoch <- list(); .heap$address_dead <- list() } }',
           '    .addr_mint <- function(base,field,offset,kind) { .addr_init(); key <- as.character(base$id); if(isTRUE(.heap$address_dead[[key]])) .throw("c.UndefinedBehavior"); if(length(.heap$address_records)>=10000L) stop("RESOURCE_LIMIT"); p <- new.env(parent=emptyenv()); p$id <- length(.heap$address_records)+1L; .heap$address_records[[p$id]] <- list(handle=p,base=base,field=field,offset=offset,kind=kind,epoch=if(is.null(.heap$address_epoch[[key]])) 0L else .heap$address_epoch[[key]]); p }',
           '    .addr_check <- function(p) { .addr_init(); if(is.null(p)) .throw("c.UndefinedBehavior"); if(!is.environment(p) || is.null(p$id) || p$id<1L || p$id>length(.heap$address_records)) stop("invalid address"); a <- .heap$address_records[[p$id]]; if(!identical(a$handle,p)) stop("invalid address"); key <- as.character(a$base$id); epoch <- if(is.null(.heap$address_epoch[[key]])) 0L else .heap$address_epoch[[key]]; if(isTRUE(.heap$address_dead[[key]]) || epoch!=a$epoch) .throw("c.UndefinedBehavior"); n <- if(is.null(a$field)) length(a$base$values) else 1L; if(a$offset<0 || a$offset>n) .throw("c.UndefinedBehavior"); list(a=a,n=n) }',
           '    .address_array <- function(a,i) { if(is.null(a)) .throw("c.UndefinedBehavior"); if(!is.environment(a) || !identical(.heap$arrays[[as.character(a$id)]],a)) stop("foreign array"); if(i<0 || i>length(a$values)) .throw("c.UndefinedBehavior"); .addr_mint(a,NULL,as.integer(i),a$kind) }',
           '    .addr_field_kind <- function(nominal,field) { '+''.join('if(identical(nominal,'+text(cid)+') && identical(field,'+text(name)+')) return('+text(t.kind)+'); ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'stop("unsupported address field") }',
           '    .address_field <- function(o,f) { if(is.null(o)) .throw("c.UndefinedBehavior"); if(!is.environment(o) || !identical(.heap$objects[[as.character(o$id)]],o) || !exists(f,envir=o$fields,inherits=FALSE)) stop("invalid field"); .addr_mint(o,f,0L,.addr_field_kind(o$kind,f)) }',
           '    .address_add <- function(p,d) { x <- .addr_check(p); if(d < -x$a$offset || d > x$n-x$a$offset) .throw("c.UndefinedBehavior"); .addr_mint(x$a$base,x$a$field,x$a$offset+as.integer(d),x$a$kind) }',
           '    .address_load <- function(p) { x <- .addr_check(p); if(x$a$offset==x$n) .throw("c.UndefinedBehavior"); if(is.null(x$a$field)) .array_load(x$a$base,gmp::as.bigz(x$a$offset)) else .load(x$a$base,x$a$field) }',
           '    .address_store <- function(p,v) { x <- .addr_check(p); if(x$a$offset==x$n) .throw("c.UndefinedBehavior"); if(is.null(x$a$field)) .array_store(x$a$base,gmp::as.bigz(x$a$offset),v) else .store(x$a$base,x$a$field,v) }',
           '    .address_compare <- function(p,q,op) { if(op=="eq" && (is.null(p) || is.null(q))) return(is.null(p) && is.null(q)); a <- .addr_check(p)$a; b <- .addr_check(q)$a; if(!identical(a$base,b$base) || !identical(a$field,b$field)) .throw("c.UnsupportedPointerComparison"); if(op=="eq") a$offset==b$offset else if(op=="lt") a$offset<b$offset else gmp::as.bigz(a$offset-b$offset) }',
           '    .address_invalidate <- function(base) { .addr_init(); if(!is.environment(base) || !(identical(.heap$arrays[[as.character(base$id)]],base) || identical(.heap$objects[[as.character(base$id)]],base))) stop("invalid address base"); key <- as.character(base$id); owner <- .heap$owned_roots[[key]]; if(!is.null(owner)) { if(!identical(owner,key)) stop("cannot invalidate owned subobject"); for(id in .heap$owned_graphs[[key]]) .heap$address_dead[[id]] <- TRUE } else .heap$address_dead[[key]] <- TRUE; invisible(NULL) }',
           '    .address_resize <- function(base) { .addr_init(); key <- as.character(base$id); .heap$address_epoch[[key]] <- if(is.null(.heap$address_epoch[[key]])) 1L else .heap$address_epoch[[key]]+1L }',
           '    .array_append <- function(a,v) { if(is.null(a)) .throw("java.lang.NullPointerException"); if(length(a$values)>=1000000L || .heap$elements>=1000000L) stop("RESOURCE_LIMIT"); .log(list("array_append",a$id,length(a$values))); a$values[length(a$values)+1L] <- list(v); .heap$elements <- .heap$elements+1L; .address_resize(a); invisible(NULL) }',
           '    .array_pop <- function(a) { if(is.null(a)) .throw("java.lang.NullPointerException"); n <- length(a$values); if(n==0L) .throw("java.lang.ArrayIndexOutOfBoundsException"); .log(list("array_pop",a$id,n-1L)); a$values[n] <- NULL; .heap$elements <- .heap$elements-1L; .address_resize(a) }',
           '    .array_store <- function(a,i,v) { j <- .check(a,i); .log(list("array_store",a$id,j-1L)); a$values[j] <- list(v); invisible(NULL) }'])
    if global_manifest is not None:
        lines.append('    .global_read <- function(name) { value <- .project$read(name); .log(list("global_load",name)); value }')
        lines.append('    .global_write <- function(name,value) { value <- .global_check(.heap,name,value); .log(list("global_store",name)); .project$write(name,value); invisible(NULL) }')
    for fn in functions.values():
        params=[v(p['id']) for p in fn['params']];scope={p['id']:p['type'] for p in fn['params']}
        lines.append('    .f'+fn['id']+' <- function('+', '.join(params)+') {')
        if has_completion: lines.append('      tryCatch({')
        lines.extend(lower(fn['body'],scope,'        ' if has_completion else '      '));lines.append('      NULL')
        if has_completion: lines.append('      }, preturn=function(e) e$value)')
        lines.append('    }')
    if _owned_aggregate:
        layouts=[(cid,[name for name,t in fields.items() if t.kind=='ref']) for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values())]
        keys=', '.join(text(cid) for cid,_ in layouts);values=', '.join('c('+', '.join(text(name) for name in fields)+')' if fields else 'character(0)' for _,fields in layouts)
        roots=[args[i] for i,op in enumerate(inputs) if op['type'].kind=='ref' and op['type'].nullable]
        lines.append('    .addr_init(); if(is.null(.heap$owned_roots)) { .heap$owned_roots <- list(); .heap$owned_graphs <- list(); .heap$owned_edges <- list() }; .layouts <- setNames(list('+values+'),c('+keys+'))')
        lines.append('    .claim_owned <- function(roots) { plans <- list(); owners <- list(); edges <- list(); for(root in roots) { if(is.null(root)) next; rid <- as.character(root$id); if(!is.null(plans[[rid]])) next; pending <- list(root); nodes <- character(0); while(length(pending)>0L) { o <- pending[[length(pending)]]; pending <- pending[-length(pending)]; if(!is.environment(o) || !identical(.heap$objects[[as.character(o$id)]],o)) stop("invalid owned object"); id <- as.character(o$id); if(isTRUE(.heap$address_dead[[id]])) .throw("c.UndefinedBehavior"); if(id %in% nodes) stop("aliased subobject"); owner <- .heap$owned_roots[[id]]; if(is.null(owner)) owner <- owners[[id]]; if(!is.null(owner) && !identical(owner,rid)) stop("subobject already owned"); nodes <- c(nodes,id); owners[[id]] <- rid; if(!(o$kind %in% names(.layouts))) stop("unsupported owned layout"); for(f in .layouts[[o$kind]]) { child <- get(f,envir=o$fields,inherits=FALSE); if(!is.environment(child) || !identical(.heap$objects[[as.character(child$id)]],child)) stop("invalid owned subobject"); edges[[id]] <- union(edges[[id]],f); pending[[length(pending)+1L]] <- child } }; old <- .heap$owned_graphs[[rid]]; if(!is.null(old) && !setequal(old,nodes)) stop("owned graph changed"); plans[[rid]] <- nodes }; for(id in names(owners)) .heap$owned_roots[[id]] <- owners[[id]]; for(id in names(plans)) .heap$owned_graphs[[id]] <- plans[[id]]; for(id in names(edges)) .heap$owned_edges[[id]] <- union(.heap$owned_edges[[id]],edges[[id]]) }')
        lines.append('    .claim_owned(list('+', '.join(roots)+'))')
    lines.append('    .execute <- function() {')
    if has_completion: lines.append('      tryCatch({')
    lines.extend(lower(instructions,{},'        ' if has_completion else '      '));lines.append('      NULL')
    if has_completion: lines.append('      }, preturn=function(e) e$value)')
    lines.append('    }')
    if global_manifest is not None: lines.append('    .previous_graph <- .heap$callback_graph; .heap$callback_graph <- '+text(graph_id)+'; on.exit({ .heap$callback_graph <- .previous_graph },add=TRUE)')
    lines.extend(['    result <- tryCatch(list(kind="return",value=.execute()), pthrow=function(e) list(kind="throw",value=if(is.null(e$payload)) e$kind else e$payload))', ('    if(result$kind=="return" && is.environment(result$value) && ((!is.null(.heap$address_records) && !is.null(result$value$id) && result$value$id>=1L && result$value$id<=length(.heap$address_records) && identical(.heap$address_records[[result$value$id]]$handle,result$value)) || (!is.null(result$value$id) && identical(.heap$objects[[as.character(result$value$id)]],result$value)) || (!is.null(result$value$id) && identical(.heap$dictionaries[[as.character(result$value$id)]],result$value)) || (!is.null(result$value$id) && identical(.heap$arrays[[as.character(result$value$id)]],result$value)))) result$value <- list(owner=.heap,value=result$value)' if global_manifest is not None else '    # no project handles'), '    result$events <- .heap$events; result', '  }', '  list(run=run)', '})'])
    if global_manifest is not None:
        lines=[line.replace('result$events <- .heap$events; result', 'result$events <- if(.event_start < length(.heap$events)) .heap$events[seq.int(.event_start+1L,length(.heap$events))] else list(); result').replace('list(run=run)', 'list(run=run,newProject=.new_project)') for line in lines]
    import re
    return re.sub(r'}\n\s*else', '} else', '\n'.join(lines)+'\n')
