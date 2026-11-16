"""Experimental Ruby lowering for P/0.2 regions, without source/provenance."""
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_ruby(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','Ruby shared global type')
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_scalar_handles=global_manifest is not None,allow_object_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','Ruby address input requires project state')
    if any(op['op']=='function' and op['returns'].kind=='dict' for op in instructions): fail('UNSUPPORTED_FEATURE','Ruby dictionary return ABI')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','Ruby array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs=[op for op in instructions if op['op']=='input']
    def v(key): return '_v'+key
    def text(value): return '['+', '.join(str(x) for x in value.encode('utf-8'))+'].pack("C*").force_encoding("UTF-8")'
    def callback(fid): return 'method(:_f'+fid+')' if global_manifest is None else '@heap.shared_callback('+text(graph_id)+', :_f'+fid+')'
    pending=[instructions];has_cfg_jump=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard'): has_cfg_jump=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False):
        nonlocal sequence
        out=[]
        for op in region:
            kind=op['op']
            if kind=='function': continue
            if kind=='input': scope[op['id']]=op['type'];out.append(indent+v(op['id'])+' = _in'+str(inputs.index(op)));continue
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];out.append(indent+'case @heap.object_class('+v(op['receiver'])+')')
                for nominal,callee in sorted(op['candidates'].items()): out.append(indent+'when '+text(nominal));out.append(indent+'  '+v(op['id'])+' = _f'+callee+'('+', '.join([v(op['receiver'])]+[v(x) for x in op['args']])+')')
                out.extend([indent+'else',indent+'  raise "invalid virtual target"',indent+'end']);scope[op['id']]=t;continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expr='@project_state.read('+text(op['name'])+')'
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                out.append(indent+'@project_state.write('+text(op['name'])+', '+v(op['value'])+')');continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];expr='_effect_value(@effects.fetch('+text(op['symbol'])+').call('+', '.join(v(x) for x in op['args'])+'), '+text(t.kind)+')'
            elif kind=='const':
                t=op['type'];value=op['value'];expr='nil' if value is None else 'true' if value is True else 'false' if value is False else str(value)
            elif kind in ('text','unicode','bytes'):
                t=Type(kind);expr='['+', '.join(str(x) for x in op['points' if kind=='unicode' else 'units'])+'].freeze'
            elif kind=='not': t=Type('bool');expr='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                a=v(op['left']);b=v(op['right']);operand=scope[op['left']];t=Type('bool') if kind in ('eq','lt') else operand
                if kind=='eq' and operand.kind in ('ref','array','dict'): expr=a+'.equal?('+b+')'
                elif kind=='div': expr='_div('+a+', '+b+', '+operand.kind[1:]+')'
                elif kind in ('floorDiv','mod'): expr='_big_div('+a+', '+b+', '+text(kind)+')'
                elif kind in ('add','sub','mul') and operand.kind=='bigint': expr='_big('+a+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+b+')'
                elif kind in ('add','sub','mul'): expr='_wrap('+a+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+b+', '+operand.kind[1:]+')'
                else: expr=a+' '+{'eq':'==','lt':'<'}[kind]+' '+b
            elif kind=='f64': t=Type('f64');expr='FloatValue.new('+str(int(op['bits'],16))+')'
            elif kind=='f64Neg': t=Type('f64');expr='FloatValue.new('+v(op['value'])+'.bits ^ (1 << 63))'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expr='_float_op('+v(op['left'])+', '+v(op['right'])+', '+text(kind)+')'
            elif kind=='bigintToIndex': t=Type('i32');expr='('+v(op['value'])+' < -2147483648 || '+v(op['value'])+' > 2147483647 ? (raise VMThrow.new("python.IndexError")) : '+v(op['value'])+')'
            elif kind=='i64ToI32': t=Type('i32');expr='_wrap('+v(op['value'])+', 32)'
            elif kind=='i32ToI64': t=Type('i64');expr=v(op['value'])
            elif kind=='i32ToBigint': t=Type('bigint');expr=v(op['value'])
            elif kind=='unicodeAtBig': t=Type('unicode');expr='_unicode_at('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='concat': t=Type('text');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');expr='_text('+v(op['text'])+').length'
            elif kind=='charAt': t=Type('i32');expr='_char_at('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textUnitAt': t=Type('text');expr='[_char_at('+v(op['text'])+', '+v(op['index'])+')].freeze'
            elif kind=='codePointLength': t=Type('i32');expr='_cp_length('+v(op['text'])+')'
            elif kind=='codePointAt': t=Type('text');expr='_cp_at('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textOrElse': t=Type('text');expr='('+v(op['text'])+'.nil? ? '+v(op['fallback'])+' : '+v(op['text'])+')'
            elif kind=='textEquals': t=Type('bool');expr='_text('+v(op['left'])+') == '+v(op['right'])
            elif kind=='bytesConcat': t=Type('bytes');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='bytesLength': t=Type('i32');expr=v(op['text'])+'.length'
            elif kind=='bytesToUnicode': t=Type('unicode');expr=v(op['text'])+'.dup'
            elif kind=='unicodeConcat': t=Type('unicode');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='unicodeLength': t=Type('i32');expr=v(op['text'])+'.length'
            elif kind=='unicodeAt': t=Type('unicode');expr='_unicode_at('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='unicodeEquals': t=Type('bool');expr=v(op['left'])+' == '+v(op['right'])
            elif kind=='exceptionNew': t=Type('exception');expr='PException.new('+text(op['name'])+', ['+', '.join(text(x) for x in op['ancestors'])+'], '+v(op['message'])+')'
            elif kind=='exceptionMessage': t=Type('unicode');expr=v(op['value'])+'.message.dup'
            elif kind=='exceptionIs': t=Type('bool');expr='_matches('+v(op['value'])+', '+text(op['name'])+')'
            elif kind=='throwValue': out.append(indent+'raise VMThrow.new('+v(op['value'])+')');continue
            elif kind=='dynamicBox': t=Type('dynamic');expr='Dynamic.new('+text(repr(scope[op['value']]))+', '+v(op['value'])+').freeze'
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');expr='Dynamic.new('+text(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+', nil).freeze'
            elif kind=='jsFunctionNew':
                t=Type('dynamic');expr='@heap.js_function_new('+str(op['arity'])+', '+callback(op['callee'])+', ['+', '.join(v(x) for x in op['captures'])+'])'
            elif kind=='jsSymbolNew': t=Type('dynamic');expr='@heap.js_symbol_new('+v(op['description'])+')'
            elif kind=='jsSymbolIterator': t=Type('dynamic');expr='@heap.js_symbol_iterator'
            elif kind=='jsToPropertyKeyValue': t=Type('dynamic');expr='@heap.js_to_property_key_value('+v(op['value'])+')'
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'js_object_get_symbol','jsObjectHasSymbol':'js_object_has_symbol','jsObjectHasOwnSymbol':'js_object_has_symbol','jsObjectDeleteSymbol':'js_object_delete_symbol'}[kind];expr='@heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnSymbol' else ', false' if kind=='jsObjectHasSymbol' else '')+')'
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'js_object_get_property','jsObjectHasProperty':'js_object_has_property','jsObjectHasOwnProperty':'js_object_has_property','jsObjectDeleteProperty':'js_object_delete_property'}[kind];expr='@heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnProperty' else ', false' if kind=='jsObjectHasProperty' else '')+')'
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                out.append(indent+'@heap.js_object_set_property('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefinePropertyData' else ', false')+')');continue
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                out.append(indent+'@heap.js_object_set_symbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefineSymbolData' else ', false')+')');continue
            elif kind in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expr='@heap.'+('js_call_builtin' if kind=='jsCallBuiltin' else 'js_call')+'('+v(op['function'])+', '+v(op['receiver'])+', ['+', '.join(v(x) for x in op['args'])+'])'
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');expr='@heap.js_object_get_prototype('+v(op['object'])+')'
            elif kind=='jsObjectNew': t=Type('jsobject');expr='@heap.js_object_new'
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');method={'jsObjectGetIteratorSymbol':'js_object_get_iterator_symbol','jsObjectHasIteratorSymbol':'js_object_has_iterator_symbol','jsObjectHasOwnIteratorSymbol':'js_object_has_own_iterator_symbol','jsObjectDeleteIteratorSymbol':'js_object_delete_iterator_symbol'}[kind];expr='@heap.'+method+'('+v(op['object'])+')'
            elif kind=='jsObjectSetIteratorSymbol': out.append(indent+'@heap.js_object_set_iterator_symbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif kind=='jsObjectDefineIteratorSymbol': out.append(indent+'@heap.js_object_define_iterator_symbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif kind=='jsToObject': t=Type('jsobject');expr='@heap.js_to_object('+v(op['value'])+')'
            elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'): t=Type('dynamic');expr='@heap.'+('js_primitive_get' if kind=='jsPrimitiveGet' else 'js_primitive_get_receiver')+'('+v(op['value'])+', '+v(op['key'])+')'
            elif kind=='jsPrimitiveSetReceiver': t=Type('bool');expr='@heap.js_primitive_set_receiver('+v(op['receiver'])+', '+v(op['key'])+', '+v(op['value'])+')'
            elif kind=='jsRequireObject': t=Type('jsobject');expr='@heap.js_require_object('+v(op['value'])+')'
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');expr='@heap.js_iterator_from_object('+v(op['object'])+')'
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');expr='@heap.js_object_default_prototype'
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if kind=='jsStrictEqual' else v(op['value']);expr='@heap.'+{'jsTruthy':'js_truthy','jsTypeof':'js_typeof','jsStrictEqual':'js_strict_equal','jsToPropertyKey':'js_to_property_key'}[kind]+'('+args+')'
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'js_object_get','jsObjectHas':'js_object_has','jsObjectHasOwn':'js_object_has','jsObjectDelete':'js_object_delete'}[kind];expr='@heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwn' else ', false' if kind=='jsObjectHas' else '')+')'
            elif kind in ('jsObjectSet','jsObjectDefineData'): out.append(indent+'@heap.'+('js_object_set' if kind=='jsObjectSet' else 'js_object_define_data')+'('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif kind=='jsObjectGetReceiver': t=Type('dynamic');expr='@heap.js_object_get_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetReceiver': t=Type('bool');expr='@heap.js_object_set_receiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectDefineReceiverAccessor':
                out.append(indent+'@heap.js_object_define_receiver_accessor('+v(op['object'])+', '+v(op['key'])+', '+text(op['mode'])+', '+callback(op['callee'])+', ['+', '.join(v(x) for x in op['captures'])+'], '+text(op['thisMode'])+')');continue
            elif kind=='jsObjectDefineForwardAccessor': out.append(indent+'@heap.js_object_define_forward_accessor('+v(op['object'])+', '+v(op['key'])+', '+text(op['mode'])+', '+v(op['field'])+')');continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                method={'jsObjectDefineCallableIteratorAccessor':'js_object_define_callable_iterator_accessor','jsObjectDefineCallableAccessor':'js_object_define_callable_accessor','jsObjectDefineCallableSymbolAccessor':'js_object_define_callable_symbol_accessor','jsObjectDefineCallablePropertyAccessor':'js_object_define_callable_property_accessor'}[kind];key='' if kind=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+', ';out.append(indent+'@heap.'+method+'('+v(op['object'])+', '+key+text(op['mode'])+', '+callback(op['callee'])+', ['+', '.join(v(x) for x in op['captures'])+'])');continue
            elif kind=='jsObjectSetPrototype': out.append(indent+'@heap.js_set_prototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif kind=='jsObjectSetLiteralPrototype': out.append(indent+'@heap.js_set_literal_prototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif kind=='jsIteratorNewUser':
                t=Type('jsiterator');close='nil' if op['closeFunction'] is None else callback(op['closeFunction']);expr='@heap.js_user_iterator_new('+v(op['receiver'])+', '+callback(op['nextFunction'])+', '+close+', ['+', '.join(v(x) for x in op['captures'])+'])'
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expr='@heap.'+('js_object_keys' if kind=='jsObjectKeys' else 'js_object_symbol_keys')+'('+v(op['object'])+')'
            elif kind in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');expr='@heap.'+('js_iterator_next' if kind=='jsIteratorNext' else 'js_iterator_done')+'('+v(op['iterator'])+')'
            elif kind=='jsIteratorClose': out.append(indent+'@heap.js_iterator_close('+v(op['iterator'])+')');continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)];allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                arguments=v(op['value'])+', ['+', '.join(text(x) for x in tags)+'], ['+', '.join(text(x) for x in allowed)+']'
                if kind=='dynamicRefIs': t=Type('bool');expr='_dynamic_ref_is('+arguments+')'
                else: t=op['type'];expr='_dynamic_ref_unbox('+arguments+')'
            elif kind=='dynamicIs': t=Type('bool');expr=v(op['value'])+'.tag == '+text(repr(op['type']))
            elif kind=='dynamicUnbox': t=op['type'];expr='_dynamic_unbox('+v(op['value'])+', '+text(repr(op['type']))+')'
            elif kind=='dictNew': t=Type('dict',element=op['element']);expr='@heap.dict_new'
            elif kind=='dictLength': t=Type('i32');expr='@heap.dict_length('+v(op['dict'])+')'
            elif kind=='dictKeyAt': t=Type('unicode');expr='@heap.dict_key_at('+v(op['dict'])+', '+v(op['index'])+')'
            elif kind=='dictContains': t=Type('bool');expr='@heap.dict_contains('+v(op['dict'])+', '+v(op['key'])+')'
            elif kind=='dictGet': t=scope[op['dict']].element;expr='@heap.dict_get('+v(op['dict'])+', '+v(op['key'])+')'
            elif kind=='dictSet': out.append(indent+'@heap.dict_set('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif kind=='dictDelete': out.append(indent+'@heap.dict_delete('+v(op['dict'])+', '+v(op['key'])+')');continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);expr='@heap.address_array('+v(op['array'])+', '+v(op['index'])+')'
            elif kind=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expr='@heap.address_field('+v(op['object'])+', '+text(op['field'])+', '+text(t.element.kind)+')'
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);expr='@heap.address_add('+v(op['address'])+', '+v(op['delta'])+')'
            elif kind=='addressLoad': t=scope[op['address']].element;expr='@heap.address_load('+v(op['address'])+')'
            elif kind=='addressStore': out.append(indent+'@heap.address_store('+v(op['address'])+', '+v(op['value'])+')');continue
            elif kind in ('addressEq','addressLt','addressDiff'): t=Type('i64' if kind=='addressDiff' else 'bool');expr='@heap.address_compare('+v(op['left'])+', '+v(op['right'])+', '+text({'addressEq':'eq','addressLt':'lt','addressDiff':'diff'}[kind])+')'
            elif kind=='addressInvalidate': out.append(indent+'@heap.address_invalidate('+v(op['base'])+')');continue
            elif kind=='arrayNew': t=Type('array',element=op['element']);expr='@heap.array_new('+text(op['element'].kind)+', '+v(op['length'])+')'
            elif kind=='arrayLength': t=Type('i32');expr='@heap.array_length('+v(op['array'])+')'
            elif kind=='arrayLoad': t=scope[op['array']].element;expr='@heap.array_load('+v(op['array'])+', '+v(op['index'])+')'
            elif kind=='arrayAppend': out.append(indent+'@heap.array_append('+v(op['array'])+', '+v(op['value'])+')');continue
            elif kind=='arrayPop': out.append(indent+'@heap.array_pop('+v(op['array'])+')');continue
            elif kind=='arrayStore': out.append(indent+'@heap.array_store('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+')');continue
            elif kind=='alloc':
                t=Type('ref',op['class']);fields=', '.join(text(k)+' => '+v(x) for k,x in op['fields'].items());expr='@heap.allocate('+text(op['class'])+', {'+fields+'})'
            elif kind=='load': t=classes[scope[op['object']].nominal][op['field']];expr='@heap.load('+v(op['object'])+', '+text(op['field'])+')'
            elif kind=='store': out.append(indent+'@heap.store('+v(op['object'])+', '+text(op['field'])+', '+v(op['value'])+')');continue
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];expr='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if kind=='callUnit': out.append(indent+expr);continue
            elif kind=='return': out.append(indent+'return '+v(op['value']));continue
            elif kind=='returnUnit': out.append(indent+'return nil');continue
            elif kind=='stateScope':
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'_s'+slot['id']+' = ['+v(slot['initial'])+']')
                out.extend(lower(op['body'],dict(scope),indent,top=top));continue
            elif kind=='stateGet': t=slot_types[op['slot']];expr='_s'+op['slot']+'[0]'
            elif kind=='stateSet': out.append(indent+'_s'+op['slot']+'[0] = '+v(op['value']));continue
            elif kind=='cfgJump':
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['StateRefInternal.new(_s'+refs[i]+')' if i in refs else v(x) for i,x in enumerate(op['args'])]
                out.append(indent+'raise CfgJumpInternal.new('+text(op['target'])+', ['+', '.join(args)+'])');continue
            elif kind=='throw': out.append(indent+'raise VMThrow.new('+text(op['type'])+')');continue
            elif kind=='if':
                out.append(indent+'if '+v(op['condition']));out.extend(lower(op['then'],dict(scope),indent+'  '));out.append(indent+'else');out.extend(lower(op['else'],dict(scope),indent+'  '));out.append(indent+'end');continue
            elif kind=='loop':
                local=dict(scope)
                for item in op['state']: local[item['id']]=scope[item['initial']];out.append(indent+v(item['id'])+' = '+v(item['initial']))
                out.append(indent+'loop do');out.extend(lower(op['condition'],local,indent+'  '));out.append(indent+'  break unless '+v(op['test']));out.extend(lower(op['body'],dict(local),indent+'  '))
                if op['state']: out.append(indent+'  '+', '.join(v(x['id']) for x in op['state'])+' = '+', '.join(v(x) for x in op['next']))
                out.append(indent+'end')
                for item in op['state']: scope[item['result']]=local[item['id']];out.append(indent+v(item['result'])+' = '+v(item['id']))
                continue
            elif kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    if params: lines.append(level+', '.join(v(p['id']) for p in params)+' = '+', '.join(v(x) for x in args))
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target]),level+'next']);return lines
                entry=blocks[op['entry']]
                for block in op['blocks']:
                    for param in block['params']: out.append(indent+v(param['id'])+' = nil')
                if kind=='cfg': out.append(indent+v(op['id'])+' = nil')
                if entry['params']: out.append(indent+', '.join(v(p['id']) for p in entry['params'])+' = '+', '.join(v(x) for x in op['args']))
                out.extend([indent+'_pc'+uid+' = '+str(numbers[op['entry']]),indent+'loop do'])
                if has_cfg_jump: out.append(indent+'  begin')
                case_indent=indent+('    ' if has_cfg_jump else '  ')
                out.append(case_indent+'case _pc'+uid)
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(case_indent+'when '+str(numbers[block['id']]));out.extend(lower(block['body'],local,case_indent+'  '));term=block['term'];level=case_indent+'  '
                    if term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value']),level+'break'])
                    elif term['kind']=='yieldUnit': out.append(level+'break')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if '+v(term['condition']));out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'else');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'end')
                out.extend([case_indent+'else',case_indent+'  raise "invalid CFG program counter"',case_indent+'end'])
                if has_cfg_jump:
                    out.append(indent+'  rescue CfgJumpInternal => _jump'+uid)
                    for index,block in enumerate(op['blocks']):
                        level=indent+'    ';out.append(level+('if' if index==0 else 'elsif')+' _jump'+uid+'.target == '+text(block['id']))
                        for i,param in enumerate(block['params']): out.append(level+'  '+v(param['id'])+' = StateRefInternal.resolve(_jump'+uid+'.args['+str(i)+'])')
                        out.append(level+'  _pc'+uid+' = '+str(index))
                    out.extend([indent+'    else',indent+'      raise',indent+'    end',indent+'  end'])
                out.append(indent+'end')
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            elif kind=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);flag='_iteratorClose'+uid;error='_iteratorError'+uid
                out.append(indent+flag+' = true');out.append(indent+'begin');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'  '+flag+' = false');out.append(indent+'rescue CfgJumpInternal => _iteratorJump'+uid);out.append(indent+'  '+flag+' = false if _iteratorJump'+uid+'.target == '+text(op['continueTarget']));out.append(indent+'  raise');out.append(indent+'rescue VMThrow => '+error);out.append(indent+'  '+flag+' = false');out.append(indent+'  begin');out.append(indent+'    @heap.js_iterator_close('+iterator+') unless @heap.js_iterator_done('+iterator+')');out.append(indent+'  rescue VMThrow');out.append(indent+'  end');out.append(indent+'  raise '+error);out.append(indent+'rescue Exception');out.append(indent+'  '+flag+' = false');out.append(indent+'  raise');out.append(indent+'ensure');out.append(indent+'  @heap.js_iterator_close('+iterator+') if '+flag+' && !@heap.js_iterator_done('+iterator+')');out.append(indent+'end');continue
            elif kind=='jsIteratorGuardThrow':
                out.append(indent+'begin');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'rescue VMThrow');out.append(indent+'  begin');out.append(indent+'    @heap.js_iterator_close('+v(op['iterator'])+') unless @heap.js_iterator_done('+v(op['iterator'])+')');out.append(indent+'  rescue VMThrow');out.append(indent+'  end');out.append(indent+'  raise');out.append(indent+'end');continue
            elif kind=='try':
                sequence+=1;uid=str(sequence);out.append(indent+'begin');out.extend(lower(op['body'],dict(scope),indent+'  '))
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                if handlers:
                    out.append(indent+'rescue VMThrow => _error'+uid)
                    for i,(name,body,poly,bind) in enumerate(handlers):
                        test='_matches(_error'+uid+'.payload || _error'+uid+'.type, '+text(name)+')' if poly else '_error'+uid+'.type == '+text(name)
                        out.append(indent+'  '+('if' if i==0 else 'elsif')+' '+test);local=dict(scope)
                        if bind is not None:
                            out.append(indent+'    raise "exception payload unavailable" unless _error'+uid+'.payload');out.append(indent+'    '+v(bind)+' = _error'+uid+'.payload');local[bind]=Type('exception')
                        out.extend(lower(body,local,indent+'    '))
                    out.extend([indent+'  else',indent+'    raise',indent+'  end'])
                out.append(indent+'ensure');out.extend(lower(op['finally'],dict(scope),indent+'  '));out.append(indent+'end');continue
            else: fail('UNSUPPORTED_FEATURE','Ruby 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+v(op['id'])+' = '+expr)
        return out
    lines=(['class CfgJumpInternal < Exception; attr_reader :target, :args; def initialize(target,args); @target=target; @args=args; end; end','class StateRefInternal; def initialize(cell); @cell=cell; end; def self.resolve(value); value.is_a?(StateRefInternal) ? value.instance_variable_get(:@cell)[0] : value; end; end'] if has_cfg_jump else [])+['class FloatValue; attr_reader :bits; def initialize(bits); raise ArgumentError unless bits.instance_of?(Integer) && bits>=0 && bits<(1 << 64); @bits=bits; freeze; end; end', 'class PException; attr_reader :type, :ancestors, :message; def initialize(type,ancestors,message); @type=type.freeze; @ancestors=ancestors.map(&:freeze).freeze; @message=message.dup.freeze; freeze; end; end', 'class VMThrow < StandardError', '  attr_reader :type, :payload', '  def initialize(value); @payload=value.is_a?(PException) ? value : nil; @type=@payload ? @payload.type : value; super(@type); end', 'end',
           'Dynamic = Struct.new(:tag, :value)', 'class Program',
           '  Obj = Struct.new(:id, :kind, :fields)', '  Arr = Struct.new(:id, :kind, :values)', '  Addr = Struct.new(:base, :field, :offset, :epoch, :kind)', '  Dict = Struct.new(:id, :values)', '  JSSymbol = Struct.new(:id); JSObj = Struct.new(:id,:properties,:prototype,:non_enumerable,:iterator_symbol,:boxed,:intrinsic,:symbol_properties,:symbol_order)', '  JSBuiltin = Struct.new(:name)', '  JSUserFunction = Struct.new(:fn,:arity,:captures)', '  JSProtoAccessor = Class.new', '  JSIter = Struct.new(:id,:keys,:index,:done,:receiver,:next_fn,:close_fn,:captures,:symbol_keys)', '  JSCallback = Struct.new(:fn,:captures,:this_mode) do; def length; 1+captures.length; end; end', '  JSAccessor = Struct.new(:getter,:setter) do; def units; (getter ? getter.length : 0)+(setter ? setter.length : 0); end; end',
           '  class Heap', '    attr_reader :events', '    attr_accessor :callback_dispatch', '    def shared_callback(graph,name); ->(*args) { raise "UNSUPPORTED_FEATURE: inactive callback" unless @callback_dispatch; @callback_dispatch.call(graph,name,args) }; end', '    def initialize; @sequence=0; @elements=0; @key_units=0; @js_iterator_units=0; @js_accessor_units=0; @js_default_prototype=nil; @js_primitive_prototypes={}; @js_symbols={}; @js_symbol_units=0; @js_iterator_symbol=nil; @js_builtin_functions={}; @js_user_functions={}; @js_function_units=0; @events=[]; @objects={}; @dicts={}; @arrays={}; @js_objects={}; @js_iterators={}; @addresses={}; @address_epoch=Hash.new(0); @address_dead={}; @owned_roots={}; @owned_graphs={}; @owned_edges={}; end',
           '    def js_kind(d); tags={'+', '.join(text(repr(Type(k)))+'=>'+text(k) for k in ('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','bigint','text'))+'}; raise ArgumentError unless d.is_a?(Dynamic) && tags.key?(d.tag); k=tags[d.tag]; raise ArgumentError if k=="jsobject" && !@js_objects[d.value.object_id].equal?(d.value); raise ArgumentError if k=="jsfunction" && !@js_builtin_functions[d.value.object_id].equal?(d.value) && !@js_user_functions[d.value.object_id].equal?(d.value); raise ArgumentError if k=="jssymbol" && !@js_symbols[d.value.object_id].equal?(d.value); k; end',
           '    def js_truthy(d); k=js_kind(d); v=d.value; return false if ["jsnull","jsundefined"].include?(k); return true if ["jsobject","jsfunction"].include?(k); return !v.empty? if k=="text"; if k=="f64"; n=[v.bits].pack("Q>").unpack1("G"); return n!=0 && !n.nan?; end; k=="bool" ? v : v!=0; end',
           '    def js_typeof(d); names={"jsundefined"=>"undefined","jsnull"=>"object","jsobject"=>"object","jsfunction"=>"function","jssymbol"=>"symbol","bool"=>"boolean","i32"=>"number","f64"=>"number","bigint"=>"bigint","text"=>"string"}; names.fetch(js_kind(d)).bytes.freeze; end',
           '    def js_to_property_key(d); k=js_kind(d); return d.value if k=="text"; s=case k; when "jsundefined" then "undefined"; when "jsnull" then "null"; when "bool" then d.value ? "true" : "false"; when "i32", "bigint" then d.value.to_s; else raise ArgumentError, "unsupported property key conversion"; end; s.bytes.freeze; end',
           '    def js_strict_equal(a,b); ak=js_kind(a); bk=js_kind(b); if ["i32","f64"].include?(ak) && ["i32","f64"].include?(bk); x=ak=="f64" ? [a.value.bits].pack("Q>").unpack1("G") : a.value; y=bk=="f64" ? [b.value.bits].pack("Q>").unpack1("G") : b.value; return x==y; end; return false unless ak==bk; return true if ["jsnull","jsundefined"].include?(ak); ["jsobject","jsfunction","jssymbol"].include?(ak) ? a.value.equal?(b.value) : a.value==b.value; end',
           '    def js_function_new(arity,fn,captures); units=1+captures.length; raise "RESOURCE_LIMIT" if @sequence>=10000 || @js_function_units+units>1000000; @sequence+=1; f=JSUserFunction.new(fn,arity,captures.dup.freeze); @js_user_functions[f.object_id]=f; @js_function_units+=units; log("js_function_new",@sequence); Dynamic.new('+text(repr(Type('jsfunction')))+',f).freeze; end',
           '    def js_call(fn,receiver,args); raise VMThrow.new("javascript.TypeError") unless js_kind(fn)=="jsfunction"; return js_call_builtin(fn,receiver,args) if fn.value.is_a?(JSBuiltin); raise "UNSUPPORTED_FEATURE: JavaScript user function receiver" unless js_kind(receiver)=="jsobject"; f=fn.value; passed=args.first(f.arity); passed << Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze while passed.length<f.arity; f.fn.call(receiver.value,*passed,*f.captures); end',
           '    def js_call_builtin(fn,receiver,args); fk=js_kind(fn); rk=js_kind(receiver); raise VMThrow.new("javascript.TypeError") unless fk=="jsfunction"; raise "UNSUPPORTED_FEATURE: builtin call target" unless fn.value.is_a?(JSBuiltin); name=fn.value.name; arg=args[0] || Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; bool=lambda { |x| Dynamic.new('+text(repr(Type('bool')))+',x).freeze }; if name.include?("#"); category,method=name.split("#",2); actual=receiver; kind=rk; if rk=="jsobject"; o=receiver.value; raise "UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver" if o.intrinsic; raise VMThrow.new("javascript.TypeError") unless o.boxed; actual=o.boxed; kind=js_kind(actual); end; expected={"String"=>["text"],"Boolean"=>["bool"],"Number"=>["i32","f64"],"BigInt"=>["bigint"]}[category]; raise VMThrow.new("javascript.TypeError") unless expected && expected.include?(kind); return actual if method=="valueOf"; raise "UNSUPPORTED_FEATURE" unless method=="toString"; raise "UNSUPPORTED_FEATURE: JavaScript numeric toString radix" if ["Number","BigInt"].include?(category) && !args.empty?; return actual if kind=="text"; raise "UNSUPPORTED_FEATURE: JavaScript Number toString f64" if kind=="f64"; result=kind=="bool" ? (actual.value ? "true" : "false") : actual.value.to_s; return Dynamic.new('+text(repr(Type('text')))+',result.bytes.freeze).freeze; end; if name=="isPrototypeOf"; return bool.call(false) unless js_kind(arg)=="jsobject"; raise VMThrow.new("javascript.TypeError") if ["jsnull","jsundefined"].include?(rk); raise "UNSUPPORTED_FEATURE: primitive receiver boxing" unless rk=="jsobject"; x=arg.value.prototype; while x; return bool.call(true) if x.equal?(receiver.value); x=x.prototype; end; return bool.call(false); end; if name=="toString"; raise "UNSUPPORTED_FEATURE: JavaScript symbol builtin receiver" if rk=="jssymbol"; labels={"jsnull"=>"Null","jsundefined"=>"Undefined","jsobject"=>"Object","jsfunction"=>"Function","bool"=>"Boolean","i32"=>"Number","f64"=>"Number","bigint"=>"BigInt","text"=>"String"}; return Dynamic.new('+text(repr(Type('text')))+',("[object "+labels.fetch(rk)+"]").bytes.freeze).freeze; end; raise VMThrow.new("javascript.TypeError") if ["jsnull","jsundefined"].include?(rk); raise "UNSUPPORTED_FEATURE: primitive receiver boxing" unless rk=="jsobject"; return receiver if name=="valueOf"; if ["hasOwnProperty","propertyIsEnumerable"].include?(name); key=js_to_property_key(arg); o=receiver.value; log("js_property_has",o.id); return bool.call(o.properties.key?(key) && (name=="hasOwnProperty" || !o.non_enumerable.key?(key))); end; raise "UNSUPPORTED_FEATURE: JavaScript builtin function call"; end',
           '    def js_reject_wrapper(o); raise "UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor" if o.boxed || o.intrinsic; end; def js_visible(o); raise "UNSUPPORTED_FEATURE: JavaScript primitive prototype property" if o.intrinsic; end',
           '    def js_visible_key(o,key); return unless o.intrinsic; return if o.properties.key?(key); names={'+', '.join(text(k)+'=>['+', '.join(text(n)+'.bytes' for n in names)+']' for k,names in PRIMITIVE_PROTOTYPE_NAMES.items())+'}[o.intrinsic]; raise "UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor" if !names || names.include?(key); end; def js_wrapper_fixed(o,key); return false unless o.boxed && js_kind(o.boxed)=="text"; return true if key=="length".bytes; return false if key.empty? || key.length>7 || key.length>1 && key[0]==48 || key.any? { |c| c<48 || c>57 }; key.pack("C*").to_i<o.boxed.value.length; end; def js_check_wrapper_key(o,key); raise "UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor" if o.intrinsic || js_wrapper_fixed(o,key); end',
           '    def js_symbol_new(description); kind=js_kind(description); raise VMThrow.new("javascript.TypeError") if kind=="jssymbol"; desc=kind=="jsundefined" ? nil : js_to_property_key(description); units=desc ? desc.length : 0; raise "RESOURCE_LIMIT" if @sequence>=10000 || @js_symbol_units+units>1000000; @sequence+=1; symbol=JSSymbol.new(@sequence).freeze; @js_symbols[symbol.object_id]=symbol; @js_symbol_units+=units; log("js_symbol_new",symbol.id); Dynamic.new('+text(repr(Type('jssymbol')))+',symbol).freeze; end; def js_symbol_iterator; @js_iterator_symbol ||= js_symbol_new(Dynamic.new('+text(repr(Type('text')))+',"Symbol.iterator".bytes.freeze).freeze).value; Dynamic.new('+text(repr(Type('jssymbol')))+',@js_iterator_symbol).freeze; end; def js_to_property_key_value(value); js_kind(value)=="jssymbol" ? value : Dynamic.new('+text(repr(Type('text')))+',js_to_property_key(value)).freeze; end; def js_symbol_key(key); raise ArgumentError unless js_kind(key)=="jssymbol"; key.value; end',
           '    def js_object_get_property(o,k); case js_kind(k); when "jssymbol" then js_object_get_symbol(o,k); when "text" then js_object_get(o,k.value); else raise ArgumentError; end; end; def js_object_has_property(o,k,own); case js_kind(k); when "jssymbol" then js_object_has_symbol(o,k,own); when "text" then js_object_has(o,k.value,own); else raise ArgumentError; end; end; def js_object_delete_property(o,k); case js_kind(k); when "jssymbol" then js_object_delete_symbol(o,k); when "text" then js_object_delete(o,k.value); else raise ArgumentError; end; end; def js_object_set_property(o,k,v,define); case js_kind(k); when "jssymbol" then js_object_set_symbol(o,k,v,define); when "text" then define ? js_object_define_data(o,k.value,v) : js_object_set(o,k.value,v); else raise ArgumentError; end; end; def js_object_define_callable_property_accessor(o,k,mode,fn,captures); case js_kind(k); when "jssymbol" then js_object_define_callable_symbol_accessor(o,k,mode,fn,captures); when "text" then js_object_define_callable_accessor(o,k.value,mode,fn,captures); else raise ArgumentError; end; end',
           '    def js_object_get_symbol(o,key); symbol=js_symbol_key(key); return js_object_get_iterator_symbol(o) if symbol.equal?(@js_iterator_symbol); js_check(o); x=o; while x; raise "UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol" if x.intrinsic; p=x.symbol_properties[symbol.object_id]; if p; log("js_symbol_get",o.id,symbol.id); if p.is_a?(JSAccessor); return p.getter ? p.getter.fn.call(o,*p.getter.captures) : Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; end; return p; end; x=x.prototype; end; log("js_symbol_get",o.id,symbol.id); Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; end; def js_object_has_symbol(o,key,own=false); symbol=js_symbol_key(key); return own ? js_object_has_own_iterator_symbol(o) : js_object_has_iterator_symbol(o) if symbol.equal?(@js_iterator_symbol); js_check(o); x=o; found=false; while x; raise "UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol" if x.intrinsic; if x.symbol_properties.key?(symbol.object_id); found=true; break; end; x=own ? nil : x.prototype; end; log("js_symbol_has",o.id,symbol.id,own); found; end',
           '    def js_object_set_symbol(o,key,value,define=false); symbol=js_symbol_key(key); if symbol.equal?(@js_iterator_symbol); return define ? js_object_define_iterator_symbol(o,value) : js_object_set_iterator_symbol(o,value); end; js_check(o); js_reject_wrapper(o); unless define; x=o; while x; raise "UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol" if x.intrinsic; p=x.symbol_properties[symbol.object_id]; if p.is_a?(JSAccessor); log("js_symbol_set",o.id,symbol.id); p.setter.fn.call(o,value,*p.setter.captures) if p.setter; return; end; break if p; x=x.prototype; end; end; old=o.symbol_properties[symbol.object_id]; fresh=old.nil?; raise "RESOURCE_LIMIT" if fresh && (o.properties.length+o.symbol_properties.length+(o.iterator_symbol.nil? ? 0 : 1)>=1000000 || @key_units+1>1000000); log(define ? "js_symbol_define" : "js_symbol_set",o.id,symbol.id); o.symbol_properties[symbol.object_id]=value; if fresh; @key_units+=1; o.symbol_order << symbol; elsif old.is_a?(JSAccessor); @js_accessor_units-=old.units; end; end; def js_object_delete_symbol(o,key); symbol=js_symbol_key(key); return js_object_delete_iterator_symbol(o) if symbol.equal?(@js_iterator_symbol); js_check(o); js_reject_wrapper(o); log("js_symbol_delete",o.id,symbol.id); old=o.symbol_properties.delete(symbol.object_id); if old; o.symbol_order.delete(symbol); @key_units-=1; @js_accessor_units-=old.units if old.is_a?(JSAccessor); end; true; end',
           '    def js_object_define_callable_symbol_accessor(o,key,mode,fn,captures); symbol=js_symbol_key(key); return js_object_define_callable_iterator_accessor(o,mode,fn,captures) if symbol.equal?(@js_iterator_symbol); js_check(o); js_reject_wrapper(o); old=o.symbol_properties[symbol.object_id]; fresh=old.nil?; raise "RESOURCE_LIMIT" if fresh && (o.properties.length+o.symbol_properties.length+(o.iterator_symbol.nil? ? 0 : 1)>=1000000 || @key_units+1>1000000); prior=old.is_a?(JSAccessor) ? old : JSAccessor.new(nil,nil); target=JSCallback.new(fn,captures.dup.freeze); value=JSAccessor.new(mode=="get" ? target : prior.getter,mode=="set" ? target : prior.setter); raise "RESOURCE_LIMIT" if @js_accessor_units-prior.units+value.units>1000000; log("js_symbol_accessor",o.id,symbol.id,mode); o.symbol_properties[symbol.object_id]=value; if fresh; @key_units+=1; o.symbol_order << symbol; end; @js_accessor_units+=value.units-prior.units; end',
           '    def js_primitive_prototype(category); proto=@js_primitive_prototypes[category]; unless proto; root=js_object_default_prototype; raise "RESOURCE_LIMIT" if @key_units+15>1000000; proto=js_object_new; proto.prototype=root; proto.intrinsic=category; ["toString","valueOf"].each { |method| key=method.bytes.freeze; fn=JSBuiltin.new(category+"#"+method).freeze; @js_builtin_functions[fn.object_id]=fn; proto.properties[key]=fn; proto.non_enumerable[key]=true }; @key_units+=15; @js_primitive_prototypes[category]=proto; end; proto; end; def js_primitive_get_receiver(v,key); kind=js_kind(v); return js_object_get(v.value,key) if kind=="jsobject"; raise VMThrow.new("javascript.TypeError") if ["jsnull","jsundefined"].include?(kind); category={"text"=>"String","bool"=>"Boolean","i32"=>"Number","f64"=>"Number","bigint"=>"BigInt"}[kind]; raise "UNSUPPORTED_FEATURE: primitive prototype" unless category; if kind=="text"; str=v.value; return Dynamic.new('+text(repr(Type('i32')))+',str.length).freeze if key=="length".bytes; if !key.empty? && key.length<=7 && key.all? { |c| (48..57).cover?(c) } && (key.length==1 || key[0]!=48); index=key.pack("C*").to_i; return Dynamic.new('+text(repr(Type('text')))+',[str[index]].freeze).freeze if index<str.length; end; end; js_object_get_receiver(js_primitive_prototype(category),key,v); end',
           '    def js_primitive_set_receiver(receiver,key,value); kind=js_kind(receiver); js_kind(value); return js_object_set_receiver(receiver.value,key,value,receiver) if kind=="jsobject"; raise VMThrow.new("javascript.TypeError") if ["jsnull","jsundefined"].include?(kind); category={"text"=>"String","bool"=>"Boolean","i32"=>"Number","f64"=>"Number","bigint"=>"BigInt"}[kind]; raise "UNSUPPORTED_FEATURE: primitive prototype" unless category; if kind=="text"; str=receiver.value; return false if key=="length".bytes; if !key.empty? && key.length<=7 && (key.length==1 || key[0]!=48) && key.all? { |c| (48..57).cover?(c) } && key.pack("C*").to_i<str.length; return false; end; end; js_object_set_receiver(js_primitive_prototype(category),key,value,receiver); end',
           '    def js_to_object(value); kind=js_kind(value); return value.value if kind=="jsobject"; raise VMThrow.new("javascript.TypeError") if ["jsnull","jsundefined"].include?(kind); category={"text"=>"String","bool"=>"Boolean","i32"=>"Number","f64"=>"Number","bigint"=>"BigInt"}[kind]; raise "UNSUPPORTED_FEATURE: JavaScript primitive wrapper type" unless category; str=kind=="text" ? value.value : nil; units=0; if str; raise "RESOURCE_LIMIT" if str.length+1>1000000; str.length.times { |i| units+=i.to_s.length }; raise "RESOURCE_LIMIT" if @key_units+units+6>1000000; end; proto=js_primitive_prototype(category); raise "RESOURCE_LIMIT" if str && @key_units+units+6>1000000; o=js_object_new; o.prototype=proto; o.boxed=value; if str; key="length".bytes.freeze; o.properties[key]=Dynamic.new('+text(repr(Type('i32')))+',str.length).freeze; o.non_enumerable[key]=true; str.each_with_index { |unit,i| k=i.to_s.bytes.freeze; o.properties[k]=Dynamic.new('+text(repr(Type('text')))+',[unit].freeze).freeze }; @key_units+=units+6; end; o; end',
           '    def js_object_new; raise "RESOURCE_LIMIT" if @sequence>=10000; @sequence+=1; o=JSObj.new(@sequence,{},nil,{}); o.symbol_properties={}; o.symbol_order=[]; @js_objects[o.object_id]=o; log("js_object_new",o.id); o; end',
           '    def js_object_default_prototype; return @js_default_prototype if @js_default_prototype; names=%w[constructor __defineGetter__ __defineSetter__ hasOwnProperty __lookupGetter__ __lookupSetter__ isPrototypeOf propertyIsEnumerable toString valueOf __proto__ toLocaleString]; units=names.sum(&:length); raise "RESOURCE_LIMIT" if @key_units+units>1000000; o=js_object_new; names.each { |name| key=name.bytes.freeze; value=name=="__proto__" ? JSProtoAccessor.new : JSBuiltin.new(name); @js_builtin_functions[value.object_id]=value if value.is_a?(JSBuiltin); o.properties[key]=value; o.non_enumerable[key]=true }; @key_units+=units; @js_default_prototype=o; o; end',
           '    def js_check(o); raise ArgumentError unless o && @js_objects[o.object_id].equal?(o); end',
           '    def js_set_prototype(o,v); js_check(o); k=js_kind(v); p=k=="jsnull" ? nil : k=="jsobject" ? v.value : (raise VMThrow.new("javascript.TypeError")); raise VMThrow.new("javascript.TypeError") if o.equal?(@js_default_prototype) && !p.equal?(o.prototype); x=p; while x; raise VMThrow.new("javascript.TypeError") if x.equal?(o); x=x.prototype; end; log("js_prototype_set",o.id); o.prototype=p; end',
           '    def js_set_literal_prototype(o,value); js_check(o); k=js_kind(value); js_set_prototype(o,value) if ["jsobject","jsnull"].include?(k); end',
           '    def js_object_get(o,key,depth=0); raise "RESOURCE_LIMIT" if depth>128; js_check(o); x=o; while x; if x.properties.key?(key); log("js_property_get",o.id); value=x.properties[key]; return Dynamic.new('+text(repr(Type('jsfunction')))+',value).freeze if value.is_a?(JSBuiltin); return o.prototype ? Dynamic.new('+text(repr(Type('jsobject')))+',o.prototype).freeze : Dynamic.new('+text(repr(Type('jsnull')))+',nil).freeze if value.is_a?(JSProtoAccessor); return value.getter.is_a?(JSCallback) ? js_invoke_receiver(value.getter,Dynamic.new('+text(repr(Type('jsobject')))+',o).freeze) : value.getter ? js_object_get(o,value.getter,depth+1) : Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze if value.is_a?(JSAccessor); return value; end; x=x.prototype; end; log("js_property_get",o.id); Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; end',
           '    def js_object_has(o,key,own=false); js_check(o); x=o; found=false; while x; if x.properties.key?(key); found=true; break; end; x=own ? nil : x.prototype; end; log("js_property_has",o.id); found; end',
           '    def js_property_fresh(o,key); js_check(o); fresh=!o.properties.key?(key); raise "RESOURCE_LIMIT" if fresh && (o.properties.length+o.symbol_properties.length+(o.iterator_symbol.nil? ? 0 : 1)>=1000000 || @key_units+key.length>1000000); fresh; end',
           '    def js_object_set(o,key,v,depth=0); raise "RESOURCE_LIMIT" if depth>128; js_check(o); x=o; while x; if x.properties.key?(key); value=x.properties[key]; if value.is_a?(JSProtoAccessor); log("js_property_set",o.id); k=js_kind(v); js_set_prototype(o,v) if ["jsobject","jsnull"].include?(k); return; end; if value.is_a?(JSAccessor); log("js_property_set",o.id); if value.setter.is_a?(JSCallback); js_invoke_receiver(value.setter,Dynamic.new('+text(repr(Type('jsobject')))+',o).freeze,v); elsif value.setter; js_object_set(o,value.setter,v,depth+1); end; return; end; break; end; x=x.prototype; end; fresh=js_property_fresh(o,key); log("js_property_set",o.id); o.properties[key.dup.freeze]=v; @key_units+=key.length if fresh; end',
           '    def js_object_define_data(o,key,v); fresh=js_property_fresh(o,key); old=o.properties[key]; log("js_property_define",o.id); o.properties[key.dup.freeze]=v; o.non_enumerable.delete(key); @key_units+=key.length if fresh; @js_accessor_units-=old.units if old.is_a?(JSAccessor); end',
           '    def js_object_define_forward_accessor(o,key,mode,field); fresh=js_property_fresh(o,key); old=o.properties[key]; prior=old.is_a?(JSAccessor) ? old : JSAccessor.new(nil,nil); value=JSAccessor.new(mode=="get" ? field.dup.freeze : prior.getter,mode=="set" ? field.dup.freeze : prior.setter); raise "RESOURCE_LIMIT" if @js_accessor_units-prior.units+value.units>1000000; log("js_accessor_define",o.id); o.properties[key.dup.freeze]=value; o.non_enumerable.delete(key); @key_units+=key.length if fresh; @js_accessor_units+=value.units-prior.units; end',
           '    def js_invoke_receiver(callback,receiver,*args); k=js_kind(receiver); if callback.this_mode; if callback.this_mode=="sloppy" && k!="jsobject"; raise "UNSUPPORTED_FEATURE: sloppy global this" if ["jsnull","jsundefined"].include?(k); receiver=Dynamic.new('+text(repr(Type('jsobject')))+',js_to_object(receiver)).freeze; end; callback.fn.call(receiver,*args,*callback.captures); else; raise "UNSUPPORTED_FEATURE: legacy primitive receiver" unless k=="jsobject"; callback.fn.call(receiver.value,*args,*callback.captures); end; end; def js_object_define_receiver_accessor(o,key,mode,fn,captures,this_mode); raise ArgumentError unless ["strict","sloppy"].include?(this_mode); fresh=js_property_fresh(o,key); old=o.properties[key]; prior=old.is_a?(JSAccessor) ? old : JSAccessor.new(nil,nil); target=JSCallback.new(fn,captures.dup.freeze,this_mode); value=JSAccessor.new(mode=="get" ? target : prior.getter,mode=="set" ? target : prior.setter); raise "RESOURCE_LIMIT" if @js_accessor_units-prior.units+value.units>1000000; log("js_accessor_define",o.id); o.properties[key.dup.freeze]=value; o.non_enumerable.delete(key); @key_units+=key.length if fresh; @js_accessor_units+=value.units-prior.units; end; def js_object_get_receiver(o,key,receiver); js_check(o); kind=js_kind(receiver); x=o; while x; js_visible_key(x,key); if x.properties.key?(key); p=x.properties[key]; log("js_property_get",o.id); return Dynamic.new('+text(repr(Type('jsfunction')))+',p).freeze if p.is_a?(JSBuiltin); if p.is_a?(JSProtoAccessor); raise "UNSUPPORTED_FEATURE: primitive prototype receiver" unless kind=="jsobject"; parent=receiver.value.prototype; return parent ? Dynamic.new('+text(repr(Type('jsobject')))+',parent).freeze : Dynamic.new('+text(repr(Type('jsnull')))+',nil).freeze; end; if p.is_a?(JSAccessor); return Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze unless p.getter; return js_invoke_receiver(p.getter,receiver) if p.getter.is_a?(JSCallback); raise "UNSUPPORTED_FEATURE: legacy primitive receiver" unless kind=="jsobject"; return js_object_get(receiver.value,p.getter); end; return p; end; x=x.prototype; end; log("js_property_get",o.id); Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; end; def js_object_set_receiver(o,key,value,receiver); js_check(o); kind=js_kind(receiver); js_kind(value); x=o; while x; js_visible_key(x,key); if x.properties.key?(key); p=x.properties[key]; raise "UNSUPPORTED_FEATURE: prototype receiver" if p.is_a?(JSProtoAccessor); if p.is_a?(JSAccessor); log("js_property_set",o.id); return false unless p.setter; if p.setter.is_a?(JSCallback); js_invoke_receiver(p.setter,receiver,value); else; raise "UNSUPPORTED_FEATURE: legacy primitive receiver" unless kind=="jsobject"; js_object_set(receiver.value,p.setter,value); end; return true; end; break; end; x=x.prototype; end; return false unless kind=="jsobject"; target=receiver.value; prior=target.properties[key]; return false if prior.is_a?(JSAccessor) || prior.is_a?(JSProtoAccessor); raise "UNSUPPORTED_FEATURE: builtin descriptor" if prior.is_a?(JSBuiltin); non_enumerable=target.non_enumerable.key?(key); js_object_define_data(target,key,value); target.non_enumerable[key]=true if non_enumerable; true; end',
           '    def js_object_define_callable_accessor(o,key,mode,fn,captures); fresh=js_property_fresh(o,key); old=o.properties[key]; prior=old.is_a?(JSAccessor) ? old : JSAccessor.new(nil,nil); target=JSCallback.new(fn,captures.dup.freeze); value=JSAccessor.new(mode=="get" ? target : prior.getter,mode=="set" ? target : prior.setter); raise "RESOURCE_LIMIT" if @js_accessor_units-prior.units+value.units>1000000; log("js_accessor_define",o.id); o.properties[key.dup.freeze]=value; o.non_enumerable.delete(key); @key_units+=key.length if fresh; @js_accessor_units+=value.units-prior.units; end',
           '    def js_object_delete(o,key); js_check(o); log("js_property_delete",o.id); if o.properties.key?(key); old=o.properties.delete(key); o.non_enumerable.delete(key); @key_units-=key.length; @js_accessor_units-=old.units if old.is_a?(JSAccessor); end; true; end',
           '    def js_object_symbol_keys(o); js_check(o); js_visible(o); keys=o.symbol_order.map { |symbol| symbol.nil? ? js_symbol_iterator : Dynamic.new('+text(repr(Type('jssymbol')))+',symbol).freeze }; raise "RESOURCE_LIMIT" if @sequence>=10000 || @js_iterator_units+keys.length>1000000; @sequence+=1; it=JSIter.new(@sequence,keys,0,false); it.symbol_keys=true; @js_iterators[it.object_id]=it; @js_iterator_units+=keys.length; log("js_symbol_keys_iterator",o.id); it; end',
           '    def js_object_keys(o); js_check(o); index=lambda { |k| if k.empty? || k.length>10 || k.any? { |x| x<48 || x>57 } || k.length>1 && k[0]==48; nil; else; n=k.pack("U*").to_i; n<4294967295 ? n : nil; end }; keys=o.properties.keys.reject { |k| o.non_enumerable.key?(k) }; numeric=keys.select { |k| !index.call(k).nil? }.sort_by { |k| index.call(k) }; ordered=numeric+keys.select { |k| index.call(k).nil? }; units=ordered.sum { |k| k.length+1 }; raise "RESOURCE_LIMIT" if @sequence>=10000 || @js_iterator_units+units>1000000; @sequence+=1; it=JSIter.new(@sequence,ordered.map(&:dup),0,false); @js_iterators[it.object_id]=it; @js_iterator_units+=units; log("js_keys_iterator",o.id); it; end',
           '    def js_object_get_iterator_symbol(o); js_check(o); x=o; while x; unless x.iterator_symbol.nil?; log("js_iterator_symbol_get",o.id); value=x.iterator_symbol; if value.is_a?(JSAccessor); return value.getter ? value.getter.fn.call(o,*value.getter.captures) : Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; end; return value; end; x=x.prototype; end; log("js_iterator_symbol_get",o.id); Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; end',
           '    def js_object_get_prototype(o); js_check(o); log("js_prototype_get",o.id); o.prototype ? Dynamic.new('+text(repr(Type('jsobject')))+',o.prototype).freeze : Dynamic.new('+text(repr(Type('jsnull')))+',nil).freeze; end',
           '    def js_object_has_iterator_symbol(o); js_check(o); x=o; found=false; while x; unless x.iterator_symbol.nil?; found=true; break; end; x=x.prototype; end; log("js_iterator_symbol_has_inherited",o.id); found; end',
           '    def js_object_has_own_iterator_symbol(o); js_check(o); log("js_iterator_symbol_has",o.id); !o.iterator_symbol.nil?; end',
           '    def js_object_set_iterator_symbol(o,v); js_check(o); x=o; while x; value=x.iterator_symbol; if value.is_a?(JSAccessor); log("js_iterator_symbol_set",o.id); value.setter.fn.call(o,v,*value.setter.captures) if value.setter; return; end; break unless value.nil?; x=x.prototype; end; raise "RESOURCE_LIMIT" if o.iterator_symbol.nil? && (o.properties.length+o.symbol_properties.length>=1000000 || @key_units+1>1000000); log("js_iterator_symbol_set",o.id); if o.iterator_symbol.nil?; @key_units+=1; o.symbol_order << nil; end; o.iterator_symbol=v; end',
           '    def js_object_delete_iterator_symbol(o); js_check(o); log("js_iterator_symbol_delete",o.id); unless o.iterator_symbol.nil?; old=o.iterator_symbol; o.iterator_symbol=nil; o.symbol_order.delete(nil); @key_units-=1; @js_accessor_units-=old.units if old.is_a?(JSAccessor); end; true; end',
           '    def js_object_define_iterator_symbol(o,v); js_check(o); old=o.iterator_symbol; raise "RESOURCE_LIMIT" if old.nil? && (o.properties.length+o.symbol_properties.length>=1000000 || @key_units+1>1000000); log("js_iterator_symbol_define",o.id); if old.nil?; @key_units+=1; o.symbol_order << nil; end; @js_accessor_units-=old.units if old.is_a?(JSAccessor); o.iterator_symbol=v; end',
           '    def js_object_define_callable_iterator_accessor(o,mode,fn,captures); js_check(o); old=o.iterator_symbol; fresh=old.nil?; raise "RESOURCE_LIMIT" if fresh && (o.properties.length+o.symbol_properties.length>=1000000 || @key_units+1>1000000); prior=old.is_a?(JSAccessor) ? old : JSAccessor.new(nil,nil); target=JSCallback.new(fn,captures.dup.freeze); value=JSAccessor.new(mode=="get" ? target : prior.getter,mode=="set" ? target : prior.setter); raise "RESOURCE_LIMIT" if @js_accessor_units-prior.units+value.units>1000000; log("js_iterator_symbol_accessor",o.id,mode); if fresh; @key_units+=1; o.symbol_order << nil; end; @js_accessor_units+=value.units-prior.units; o.iterator_symbol=value; end',
           '    def js_primitive_get(v,key); k=js_kind(v); return js_object_get(v.value,key) if k=="jsobject"; raise VMThrow.new("javascript.TypeError") if ["jsnull","jsundefined"].include?(k); if ["bool","i32","f64","bigint"].include?(k) && !key.empty? && key.length<=7 && key.all? { |c| (48..57).cover?(c) } && (key.length==1 || key[0]!=48); return js_primitive_get(Dynamic.new('+text(repr(Type('text')))+', [].freeze),key); end; if k=="text"; return Dynamic.new('+text(repr(Type('i32')))+',v.value.length).freeze if key=="length".bytes; if !key.empty? && key.length<=7 && key.all? { |c| (48..57).cover?(c) } && (key.length==1 || key[0]!=48); index=key.pack("C*").to_i; return Dynamic.new('+text(repr(Type('text')))+',[v.value[index]].freeze).freeze if index<v.value.length; return Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze if @js_default_prototype.nil? || !@js_default_prototype.properties.key?(key); inherited=@js_default_prototype.properties[key]; return inherited if inherited.is_a?(Dynamic); end; end; raise "UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing"; end',
           '    def js_require_object(v); raise VMThrow.new("javascript.TypeError") unless js_kind(v)=="jsobject"; js_check(v.value); v.value; end',
           '    def js_iterator_from_object(o); js_check(o); next_value=js_object_get(o,"next".bytes); receiver_value=->(receiver) { Dynamic.new('+text(repr(Type('jsobject')))+',receiver).freeze }; next_fn=->(receiver) { js_call(next_value,receiver_value.call(receiver),[]) }; close_fn=->(receiver) { close=js_object_get(receiver,"return".bytes); %w[jsundefined jsnull].include?(js_kind(close)) ? receiver_value.call(receiver) : js_call(close,receiver_value.call(receiver),[]) }; js_user_iterator_new(o,next_fn,close_fn,[]); end',
           '    def js_user_iterator_new(receiver,next_fn,close_fn,captures); js_check(receiver); units=1+captures.length; raise "RESOURCE_LIMIT" if @sequence>=10000 || @js_iterator_units+units>1000000; @sequence+=1; it=JSIter.new(@sequence,nil,0,false,receiver,next_fn,close_fn,captures.dup.freeze); @js_iterators[it.object_id]=it; @js_iterator_units+=units; log("js_user_iterator",receiver.id); it; end',
           '    def js_iterator_next(it); raise ArgumentError unless @js_iterators[it.object_id].equal?(it); log("js_iterator_next",it.id); if it.next_fn; return Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze if it.done; result=it.next_fn.call(it.receiver,*it.captures); raise VMThrow.new("javascript.TypeError") unless js_kind(result)=="jsobject"; obj=result.value; if js_truthy(js_object_get(obj,"done".bytes)); it.done=true; return Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; end; return js_object_get(obj,"value".bytes); end; if it.done || it.index>=it.keys.length; it.done=true; return Dynamic.new('+text(repr(Type('jsundefined')))+',nil).freeze; end; key=it.keys[it.index]; it.index+=1; return key if it.symbol_keys; Dynamic.new('+text(repr(Type('text')))+',key.freeze).freeze; end',
           '    def js_iterator_done(it); raise ArgumentError unless @js_iterators[it.object_id].equal?(it); it.done; end',
           '    def js_iterator_close(it); raise ArgumentError unless @js_iterators[it.object_id].equal?(it); log("js_iterator_close",it.id); was_done=it.done; it.done=true; if !was_done && it.close_fn; result=it.close_fn.call(it.receiver,*it.captures); raise VMThrow.new("javascript.TypeError") unless js_kind(result)=="jsobject"; end; it.done=true; end',
           '    def check_owned_alive(o); raise VMThrow.new("c.UndefinedBehavior") if @owned_roots.key?(o.object_id) && @address_dead[o.object_id]; end',
           '    def claim_owned(roots); layouts={'+', '.join(text(cid)+'=>['+', '.join(text(name) for name,t in fields.items() if t.kind=='ref')+']' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'}; plans={}; owners={}; edges={}; roots.compact.each do |root|; next if plans.key?(root.object_id); pending=[root]; nodes={}; until pending.empty?; o=pending.pop; raise ArgumentError unless owns_object?(o); raise VMThrow.new("c.UndefinedBehavior") if @address_dead[o.object_id]; raise ArgumentError, "aliased subobject" if nodes.key?(o.object_id); owner=@owned_roots[o.object_id] || owners[o.object_id]; raise ArgumentError, "subobject already owned" if owner && !owner.equal?(root); nodes[o.object_id]=o; owners[o.object_id]=root; fields=layouts.fetch(o.kind); fields.each do |f|; child=o.fields.fetch(f); raise ArgumentError unless owns_object?(child); (edges[o.object_id]||={})[f]=true; pending << child; end; end; old=@owned_graphs[root.object_id]; raise ArgumentError, "owned graph changed" if old && old.keys.sort!=nodes.keys.sort; plans[root.object_id]=nodes; end; @owned_roots.merge!(owners); @owned_graphs.merge!(plans); edges.each { |id,fields| (@owned_edges[id]||={}).merge!(fields) }; end',
           '    def log(*e); raise "RESOURCE_LIMIT" if @events.length>=100000; @events << e; end',
           '    def owns_object?(o); o && @objects[o.object_id].equal?(o); end', '    def object_class(o); raise VMThrow.new("java.lang.NullPointerException") if o.nil?; o.kind; end',
           '    def allocate(kind,fields); raise "RESOURCE_LIMIT" if @sequence>=10000; @sequence+=1; o=Obj.new(@sequence,kind,fields.dup); @objects[o.object_id]=o; log("allocate",o.id,kind); o; end',
           '    def load(o,f); raise VMThrow.new("java.lang.NullPointerException") if o.nil?; check_owned_alive(o); log("load",o.id,f); o.fields.fetch(f); end',
           '    def store(o,f,v); raise VMThrow.new("java.lang.NullPointerException") if o.nil?; check_owned_alive(o); raise ArgumentError, "owned subobject cannot be rebound" if @owned_edges.dig(o.object_id,f) && !o.fields[f].equal?(v); log("store",o.id,f); o.fields[f]=v; end',
           '    def dict_new; raise "RESOURCE_LIMIT" if @sequence>=10000; @sequence+=1; d=Dict.new(@sequence,{}); @dicts[d.object_id]=d; log("dict_new",d.id); d; end',
           '    def owns_array?(a); a && @arrays[a.object_id].equal?(a); end', '    def owns_dict?(d); d && @dicts[d.object_id].equal?(d); end', '    def dict_length(d); raise VMThrow.new("java.lang.NullPointerException") if d.nil?; log("dict_length",d.id); d.values.length; end',
           '    def dict_key_at(d,i); raise VMThrow.new("java.lang.NullPointerException") if d.nil?; raise VMThrow.new("python.IndexError") if i<0 || i>=d.values.length; log("dict_key_at",d.id,i); d.values.keys[i].dup; end',
           '    def dict_contains(d,k); raise VMThrow.new("java.lang.NullPointerException") if d.nil?; log("dict_contains",d.id,k.dup); d.values.key?(k); end',
           '    def dict_get(d,k); raise VMThrow.new("java.lang.NullPointerException") if d.nil?; raise VMThrow.new("python.KeyError") unless d.values.key?(k); log("dict_get",d.id,k.dup); d.values.fetch(k); end',
           '    def dict_set(d,k,v); raise VMThrow.new("java.lang.NullPointerException") if d.nil?; fresh=!d.values.key?(k); raise "RESOURCE_LIMIT" if fresh && (@elements>=1000000 || @key_units+k.length>1000000); log("dict_set",d.id,k.dup); d.values[k.dup.freeze]=v; if fresh; @elements+=1; @key_units+=k.length; end; end',
           '    def dict_delete(d,k); raise VMThrow.new("java.lang.NullPointerException") if d.nil?; raise VMThrow.new("python.KeyError") unless d.values.key?(k); log("dict_delete",d.id,k.dup); d.values.delete(k); @elements-=1; @key_units-=k.length; end',
           '    def array_new(kind,n); raise VMThrow.new("java.lang.NegativeArraySizeException") if n<0; raise "RESOURCE_LIMIT" if n>1000000 || @elements+n>1000000 || @sequence>=10000; x=kind=="bool" ? false : (kind=="i32" || kind=="i64" || kind=="bigint") ? 0 : kind=="f64" ? FloatValue.new(0) : kind=="dynamic" ? Dynamic.new('+text(repr(Type('bool')))+',false).freeze : nil; @sequence+=1; @elements+=n; a=Arr.new(@sequence,kind,Array.new(n,x)); @arrays[a.object_id]=a; log("array_new",a.id,n); a; end',
           '    def array_length(a); raise VMThrow.new("java.lang.NullPointerException") if a.nil?; log("array_length",a.id); a.values.length; end',
           '    def check(a,i); raise VMThrow.new("java.lang.NullPointerException") if a.nil?; raise VMThrow.new("java.lang.ArrayIndexOutOfBoundsException") if i<0 || i>=a.values.length; end',
           '    def array_load(a,i); check(a,i); log("array_load",a.id,i); a.values[i]; end',
           '    def owns_address?(p); p && @addresses[p.object_id].equal?(p); end',
           '    def address_mint(base,field,offset,kind); raise VMThrow.new("c.UndefinedBehavior") if @address_dead[base.object_id]; raise "RESOURCE_LIMIT" if @addresses.length>=10000; p=Addr.new(base,field,offset,@address_epoch[base.object_id],kind).freeze; @addresses[p.object_id]=p; p; end',
           '    def address_check(p); raise VMThrow.new("c.UndefinedBehavior") if p.nil?; raise "invalid address" unless @addresses[p.object_id].equal?(p); raise VMThrow.new("c.UndefinedBehavior") if @address_dead[p.base.object_id] || @address_epoch[p.base.object_id]!=p.epoch; n=p.field.nil? ? p.base.values.length : 1; raise VMThrow.new("c.UndefinedBehavior") unless p.offset.between?(0,n); n; end',
           '    def address_array(a,i); raise VMThrow.new("c.UndefinedBehavior") if a.nil?; raise "foreign array" unless owns_array?(a); raise VMThrow.new("c.UndefinedBehavior") unless i.between?(0,a.values.length); address_mint(a,nil,i,a.kind); end',
           '    def address_field(o,f,kind); raise VMThrow.new("c.UndefinedBehavior") if o.nil?; raise "invalid field" unless owns_object?(o) && o.fields.key?(f); address_mint(o,f,0,kind); end',
           '    def address_add(p,d); n=address_check(p); offset=p.offset+d; raise VMThrow.new("c.UndefinedBehavior") unless offset.between?(0,n); address_mint(p.base,p.field,offset,p.kind); end',
           '    def address_value(v,kind); if kind=="bool"; raise ArgumentError unless v.equal?(true) || v.equal?(false); else; bits=kind=="i32" ? 32 : 64; raise ArgumentError unless ["i32","i64"].include?(kind) && v.instance_of?(Integer) && v>=-(1 << (bits-1)) && v<(1 << (bits-1)); end; v; end',
           '    def address_load(p); n=address_check(p); raise VMThrow.new("c.UndefinedBehavior") if p.offset==n; address_value(p.field.nil? ? array_load(p.base,p.offset) : load(p.base,p.field),p.kind); end',
           '    def address_store(p,v); n=address_check(p); raise VMThrow.new("c.UndefinedBehavior") if p.offset==n; v=address_value(v,p.kind); p.field.nil? ? array_store(p.base,p.offset,v) : store(p.base,p.field,v); end',
           '    def address_compare(a,b,op); return a.nil? && b.nil? if op=="eq" && (a.nil? || b.nil?); address_check(a); address_check(b); raise VMThrow.new("c.UnsupportedPointerComparison") unless a.base.equal?(b.base) && a.field==b.field; op=="eq" ? a.offset==b.offset : op=="lt" ? a.offset<b.offset : a.offset-b.offset; end',
           '    def address_invalidate(base); raise "invalid address base" unless owns_array?(base) || owns_object?(base); owner=@owned_roots[base.object_id]; raise ArgumentError, "cannot invalidate owned subobject" if owner && !owner.equal?(base); if owner; @owned_graphs.fetch(base.object_id).each_key { |id| @address_dead[id]=true }; else; @address_dead[base.object_id]=true; end; end',
           '    private :address_mint',
           '    def array_append(a,v); raise VMThrow.new("java.lang.NullPointerException") if a.nil?; raise "RESOURCE_LIMIT" if a.values.length>=1000000 || @elements>=1000000; log("array_append",a.id,a.values.length); a.values << v; @elements+=1; @address_epoch[a.object_id]+=1; end',
           '    def array_pop(a); raise VMThrow.new("java.lang.NullPointerException") if a.nil?; raise VMThrow.new("java.lang.ArrayIndexOutOfBoundsException") if a.values.empty?; log("array_pop",a.id,a.values.length-1); a.values.pop; @elements-=1; @address_epoch[a.object_id]+=1; end',
           '    def array_store(a,i,v); check(a,i); log("array_store",a.id,i); a.values[i]=v; end', '  end',
           '  def _dynamic_ref_is(x,tags,allowed); x.instance_of?(Dynamic) && tags.include?(x.tag) && @heap.owns_object?(x.value) && allowed.include?(x.value.kind); end',
           '  def _dynamic_ref_unbox(x,tags,allowed); raise VMThrow.new("python.TypeError") unless _dynamic_ref_is(x,tags,allowed); x.value; end',
           '  def _dynamic_unbox(x,tag); raise VMThrow.new("python.TypeError") unless x.tag==tag; x.value; end',
           '  def _float_value(x); raise ArgumentError unless x.instance_of?(FloatValue); FloatValue.new(x.bits); end',
           '  def _float_number(x); [_float_value(x).bits].pack("Q>").unpack1("G"); end',
           '  def _float_from(x); FloatValue.new([x].pack("G").unpack1("Q>")); end',
           '  def _float_op(a,b,k); a=_float_number(a); b=_float_number(b); raise VMThrow.new("python.ZeroDivisionError") if k=="f64Div" && b==0.0; return a==b if k=="f64Eq"; return a<b if k=="f64Lt"; return a<=b if k=="f64Le"; return a>b if k=="f64Gt"; return a>=b if k=="f64Ge"; _float_from(k=="f64Add" ? a+b : k=="f64Sub" ? a-b : k=="f64Mul" ? a*b : a/b); end',
           '  def _big(x); raise "RESOURCE_LIMIT" unless x.instance_of?(Integer) && x.abs.to_s.length<=4096; x; end',
           '  def _big_div(a,b,kind); raise VMThrow.new("python.ZeroDivisionError") if b==0; _big(kind=="floorDiv" ? a.div(b) : a % b); end',
           '  def _wrap(x,b); (x+(1 << (b-1))) % (1 << b) - (1 << (b-1)); end',
           '  def _div(a,b,bits); raise VMThrow.new("java.lang.ArithmeticException") if b==0; q=a.abs / b.abs; _wrap((a<0) != (b<0) ? -q : q,bits); end',
           '  def _text(s); raise VMThrow.new("java.lang.NullPointerException") if s.nil?; s; end',
           '  def _concat(a,b); raise "RESOURCE_LIMIT" if a.length+b.length>1000000; (a+b).freeze; end',
           '  def _char_at(s,i); s=_text(s); raise VMThrow.new("java.lang.StringIndexOutOfBoundsException") if i<0 || i>=s.length; s[i]; end',
           '  def _width(s,i); (0xd800..0xdbff).cover?(s[i]) && i+1<s.length && (0xdc00..0xdfff).cover?(s[i+1]) ? 2 : 1; end',
           '  def _cp_length(s); s=_text(s); i=0; n=0; while i<s.length; i+=_width(s,i); n+=1; end; n; end',
           '  def _cp_at(s,index); s=_text(s); i=0; n=0; while i<s.length; w=_width(s,i); return s[i,w].freeze if n==index; i+=w; n+=1; end; raise VMThrow.new("java.lang.StringIndexOutOfBoundsException"); end',
           '  def _unicode_at(s,i); i+=s.length if i<0; raise VMThrow.new("python.IndexError") if i<0 || i>=s.length; [s[i]].freeze; end',
           '  def _matches(t,c); return t.type==c || t.ancestors.include?(c) if t.is_a?(PException); parents={"javascript.TypeError"=>"javascript.Error", "java.lang.ArithmeticException"=>"java.lang.RuntimeException", "java.lang.NullPointerException"=>"java.lang.RuntimeException", "java.lang.NegativeArraySizeException"=>"java.lang.RuntimeException", "java.lang.ArrayIndexOutOfBoundsException"=>"java.lang.IndexOutOfBoundsException", "java.lang.StringIndexOutOfBoundsException"=>"java.lang.IndexOutOfBoundsException", "java.lang.IndexOutOfBoundsException"=>"java.lang.RuntimeException", "java.lang.RuntimeException"=>"java.lang.Exception", "java.lang.Exception"=>"java.lang.Throwable"}; while t; return true if t==c; t=parents[t]; end; false; end']
    if effect_manifest is not None:
        lines.insert(0,'require "digest"')
        lines.append('  def _effect_value(x,kind); if kind=="bool"; raise ArgumentError unless x.equal?(true) || x.equal?(false); elsif kind=="bytes"; raise ArgumentError unless x.instance_of?(Array) && x.length<=1000000 && x.all? { |v| v.instance_of?(Integer) && v>=0 && v<=255 }; x=x.dup.freeze; else; bits=kind=="i32" ? 32 : 64; raise ArgumentError unless x.instance_of?(Integer) && x>=-(1 << (bits-1)) && x<(1 << (bits-1)); end; x; end')
        lines.append('  def _bind_effects(artifacts,adapters,permissions)')
        lines.append('    raise ArgumentError unless artifacts.instance_of?(Hash) && adapters.instance_of?(Hash) && permissions.instance_of?(Array) && artifacts.length=='+str(len(effect_manifest['effects']))+' && adapters.length=='+str(len(effect_manifest['effects'])))
        lines.append('    result={}')
        for effect in effect_manifest['effects']:
            symbol=text(effect['symbol']);permission=text(effect['permission']);digest=text(effect['artifactSha256'])
            lines.append('    raise ArgumentError unless permissions.include?('+permission+')')
            lines.append('    raise ArgumentError unless artifacts['+symbol+'].instance_of?(String) && Digest::SHA256.hexdigest(artifacts['+symbol+'])=='+digest)
            lines.append('    raise ArgumentError unless adapters['+symbol+'].respond_to?(:call); result['+symbol+']=adapters['+symbol+']')
        lines.extend(['    result.freeze','  end'])
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        ref_tags=', '.join(text(repr(Type('ref',cid,nullable)))+'=>['+', '.join(text(child) for child in classes if cid in classes.mro[child])+']' for cid in classes for nullable in (False,True))
        lines.extend(['  class ProjectState', '    attr_reader :heap, :contract', '    def initialize(heap,contract,types,slots); @heap=heap; @contract=contract; @types=types; @slots=slots; @handles=ObjectSpace::WeakMap.new; @dict_handles=ObjectSpace::WeakMap.new; @array_handles=ObjectSpace::WeakMap.new; @address_handles=ObjectSpace::WeakMap.new; end',
          '    def check(value,t); kind=t[0]; nullable=t[1]; return nil if value.nil? && nullable; if kind=="dynamic"; if t[2]=="js-object-or-nullish" && (!value.instance_of?(Dynamic) || !['+text(repr(Type('jsobject')))+', '+text(repr(Type('jsnull')))+', '+text(repr(Type('jsundefined')))+'].include?(value.tag)); raise ArgumentError, "JavaScript object global constraint"; end; if value.instance_of?(Dynamic) && ['+text(repr(Type('jsnull')))+', '+text(repr(Type('jsundefined')))+'].include?(value.tag); raise ArgumentError unless value.value.nil?; return value; end; if value.instance_of?(Dynamic) && ['+text(repr(Type('jsobject')))+', '+text(repr(Type('jsfunction')))+', '+text(repr(Type('jssymbol')))+'].include?(value.tag); @heap.js_kind(value); return value; end; refs={'+ref_tags+'}; if value.instance_of?(Dynamic) && refs.key?(value.tag); raise ArgumentError unless @heap.owns_object?(value.value) && refs[value.tag].include?(value.value.kind); return Dynamic.new(value.tag,value.value).freeze; end; tags={'+', '.join(text(repr(Type(k)))+'=>'+text(k) for k in ('bool','i32','i64','bigint','f64','text','unicode'))+'}; raise ArgumentError unless value.instance_of?(Dynamic) && tags.key?(value.tag); return Dynamic.new(value.tag,check(value.value,[tags.fetch(value.tag),false])).freeze; elsif kind=="bool"; raise ArgumentError unless value.equal?(true) || value.equal?(false); elsif kind=="f64"; raise ArgumentError unless value.instance_of?(FloatValue); value=FloatValue.new(value.bits); elsif kind=="bigint"; raise ArgumentError unless value.instance_of?(Integer) && value.abs.to_s.length<=4096; elsif kind=="i32" || kind=="i64"; bits=kind=="i32" ? 32 : 64; raise ArgumentError unless value.instance_of?(Integer) && value>=-(1 << (bits-1)) && value<(1 << (bits-1)); else; upper=kind=="bytes" ? 255 : kind=="text" ? 65535 : 1114111; raise ArgumentError unless value.instance_of?(Array) && value.length<=1000000 && value.all? { |x| x.instance_of?(Integer) && x>=0 && x<=upper }; value=value.dup.freeze; end; value; end',
          '    def wrap_object(value); raise ArgumentError unless @heap.owns_object?(value); token=Object.new; @handles[token]=value; token; end',
          '    def resolve_object(token,allowed); value=@handles[token]; raise ArgumentError unless @heap.owns_object?(value) && allowed.include?(value.kind); value; end',
          '    def wrap_dict(value,kind); raise ArgumentError unless @heap.owns_dict?(value); token=Object.new; @dict_handles[token]=[value,kind]; token; end',
          '    def resolve_dict(token,kind); record=@dict_handles[token]; raise ArgumentError unless record && record[1]==kind && @heap.owns_dict?(record[0]); record[0]; end',
          '    def wrap_array(value); raise ArgumentError unless @heap.owns_array?(value); token=Object.new; @array_handles[token]=value; token; end',
          '    def resolve_array(token,kind); value=@array_handles[token]; raise ArgumentError unless @heap.owns_array?(value) && value.kind==kind; value; end',
          '    def wrap_address(value); raise ArgumentError unless @heap.owns_address?(value); token=Object.new; @address_handles[token]=[value]; token; end',
          '    def resolve_address(token,kind); record=@address_handles[token]; value=record && record[0]; raise ArgumentError unless @heap.owns_address?(value) && value.kind==kind; value; end',
          '    def read(name); raise ArgumentError unless @types.key?(name); @heap.log("global_load",name); @slots.fetch(name); end',
          '    def write(name,value); raise ArgumentError unless @types.key?(name); value=check(value,@types.fetch(name)); @heap.log("global_store",name); @slots[name]=value; end', '  end',
          '  def create_project_state(initial)', '    raise ArgumentError unless initial.instance_of?(Hash) && initial.length=='+str(len(global_manifest['globals'])), '    types={}'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);kind=text(declaration['type']['kind']);nullable='true' if declaration['type'].get('nullable',False) else 'false';lines.append('    types['+name+']=['+kind+', '+nullable+', '+(text(declaration['constraint']) if 'constraint' in declaration else 'nil')+']')
        lines.extend(['    state=ProjectState.new(Heap.new,'+text(contract)+',types,{})', '    types.each { |name,t| raise ArgumentError unless initial.key?(name); state.instance_variable_get(:@slots)[name]=state.check(initial[name],t) }', '    state','  end'])
    for fn in functions.values():
        params=[v(p['id']) for p in fn['params']];scope={p['id']:p['type'] for p in fn['params']}
        lines.append('  def _f'+fn['id']+'('+', '.join(params)+')');lines.extend(lower(fn['body'],scope,'    '));lines.append('  end')
    args=['_in'+str(i) for i in range(len(inputs))]
    lines.append('  def _execute('+', '.join(args)+')');lines.extend(lower(instructions,{},'    ',top=True));lines.append('    nil');lines.append('  end')
    run_args=args+(['effect_artifacts:', 'effect_adapters:', 'effect_permissions:'] if effect_manifest is not None else [])+(['project_state:'] if global_manifest is not None else [])
    lines.append('  def run('+', '.join(run_args)+')')
    if global_manifest is not None: lines.append('    raise "UNSUPPORTED_FEATURE: reentrant Ruby program instance" if @_running')
    if effect_manifest is not None: lines.append('    @effects=_bind_effects(effect_artifacts,effect_adapters,effect_permissions)')
    for i,op in enumerate(inputs):
        name=args[i];t=op['type'];kind=t.kind
        if kind in ('ref','dict','array','address'): continue
        if kind=='f64': condition='!'+name+'.instance_of?(FloatValue)'
        elif kind=='bool': condition='!('+name+' == true || '+name+' == false)'
        elif kind=='bigint': condition='!'+name+'.instance_of?(Integer) || '+name+'.abs.to_s.length>4096'
        elif kind in ('i32','i64'): condition='!'+name+'.instance_of?(Integer) || '+name+' < -(1 << '+str(int(kind[1:])-1)+') || '+name+' >= (1 << '+str(int(kind[1:])-1)+')'
        else:
            upper='65535' if kind=='text' else '255' if kind=='bytes' else '1114111';condition='!'+name+'.instance_of?(Array) || '+name+'.length>1000000 || '+name+'.any? { |x| !x.instance_of?(Integer) || x<0 || x>'+upper+' }'
            if t.nullable: condition=name+' != nil && ('+condition+')'
        lines.append('    raise ArgumentError, "invalid input" if '+condition)
        if kind in ('text','unicode','bytes'): lines.append('    '+name+' = '+name+'.dup.freeze unless '+name+'.nil?')
    if global_manifest is not None:
        lines.append('    raise ArgumentError unless project_state.respond_to?(:contract) && project_state.contract=='+text(contract)+' && project_state.respond_to?(:heap) && project_state.respond_to?(:read) && project_state.respond_to?(:write)')
        lines.append('    @project_state=project_state; @heap=project_state.heap; _event_start=@heap.events.length')
        for i,op in enumerate(inputs):
            if op['type'].kind=='ref':
                allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                lines.append('    '+args[i]+'=project_state.resolve_object('+args[i]+', ['+', '.join(text(cid) for cid in allowed)+'])'+(' unless '+args[i]+'.nil?' if op['type'].nullable else ''))
            elif op['type'].kind=='dict':
                lines.append('    '+args[i]+'=project_state.resolve_dict('+args[i]+', '+text(repr(op['type'].element) if op['type'].element.kind=='ref' else op['type'].element.kind)+')'+(' unless '+args[i]+'.nil?' if op['type'].nullable else ''))
            elif op['type'].kind=='array':
                lines.append('    '+args[i]+'=project_state.resolve_array('+args[i]+', '+text(op['type'].element.kind)+')'+(' unless '+args[i]+'.nil?' if op['type'].nullable else ''))
            elif op['type'].kind=='address':
                lines.append('    '+args[i]+'=project_state.resolve_address('+args[i]+', '+text(op['type'].element.kind)+')'+(' unless '+args[i]+'.nil?' if op['type'].nullable else ''))
    else: lines.append('    @heap=Heap.new')
    if _owned_aggregate:
        roots=[args[i] for i,op in enumerate(inputs) if op['type'].kind=='ref' and op['type'].nullable]
        lines.append('    @heap.claim_owned(['+', '.join(roots)+'])')
    if global_manifest is not None:
        lines.append('    @_running=true; _previous_dispatch=@heap.callback_dispatch; _callback_heap=@heap; _callback_heap.callback_dispatch=->(origin,name,values) { raise "UNSUPPORTED_FEATURE: shared JavaScript callback function graph mismatch" unless origin=='+text(graph_id)+'; method(name).call(*values) }')
    lines.extend(['    begin', '      value=_execute('+', '.join(args)+')', ('      value=project_state.wrap_object(value) if @heap.owns_object?(value); value=project_state.wrap_array(value) if @heap.owns_array?(value); value=project_state.wrap_address(value) if @heap.owns_address?(value)' if global_manifest is not None else '      # no project handles'), ('      {kind:"return", value:value, events:@heap.events[_event_start..]}' if global_manifest is not None else '      {kind:"return", value:value, events:@heap.events}'), '    rescue VMThrow => e', ('      {kind:"throw", value:(e.payload || e.type), events:@heap.events[_event_start..]}' if global_manifest is not None else '      {kind:"throw", value:(e.payload || e.type), events:@heap.events}'), *(['    ensure', '      _callback_heap.callback_dispatch=_previous_dispatch; @_running=false'] if global_manifest is not None else []), '    end', '  end', 'end'])
    for i,line in enumerate(lines):
        if 'def js_set_prototype(' in line: line=line.replace('js_check(o);','js_check(o); raise "UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation" if o.intrinsic;',1)
        if any(x in line for x in ('def js_object_get(o,key,', 'def js_object_has(o,key,', 'def js_object_set(o,key,')): line=line.replace('while x;', 'while x; js_visible_key(x,key);',1)
        if any(x in line for x in ('def js_object_get_iterator_symbol(', 'def js_object_has_iterator_symbol(', 'def js_object_set_iterator_symbol(')): line=line.replace('while x;', 'while x; js_visible(x);',1)
        if any(x in line for x in ('def js_object_set(o,key,','def js_property_fresh(')): line=line.replace('js_check(o);','js_check(o); js_check_wrapper_key(o,key);',1)
        if 'def js_object_delete(o,key)' in line: line=line.replace('js_check(o); log("js_property_delete",o.id);','js_check(o); raise "UNSUPPORTED_FEATURE: JavaScript intrinsic descriptor" if o.intrinsic; log("js_property_delete",o.id); return false if js_wrapper_fixed(o,key);',1)
        if any(x in line for x in ('def js_object_set_iterator_symbol(', 'def js_object_delete_iterator_symbol(', 'def js_object_define_iterator_symbol(', 'def js_object_define_callable_iterator_accessor(')): line=line.replace('js_check(o);','js_check(o); js_reject_wrapper(o);',1)
        if 'def js_object_has_own_iterator_symbol(' in line or 'def js_object_keys(' in line: line=line.replace('js_check(o);','js_check(o); js_visible(o);',1)
        if 'def js_call_builtin(' in line:
            line=line.replace('return Dynamic.new('+text(repr(Type('text')))+',("[object "+labels.fetch(rk)+"]").bytes.freeze).freeze;', 'label=labels.fetch(rk); if rk=="jsobject"; o=receiver.value; label=o.intrinsic || (o.boxed ? labels.fetch(js_kind(o.boxed)) : label); end; return Dynamic.new('+text(repr(Type('text')))+',("[object "+label+"]").bytes.freeze).freeze;',1)
            line=line.replace('o=receiver.value; log("js_property_has",o.id);', 'o=receiver.value; js_visible(o); log("js_property_has",o.id);',1)
        lines[i]=line
    return '\n'.join(lines)+'\n'
