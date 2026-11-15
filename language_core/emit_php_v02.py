"""Experimental PHP/GMP lowering of P/0.2 regions."""
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_php(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','PHP shared global type')
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','PHP address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','PHP array input ABI')
    functions={x['id']:x for x in instructions if x['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs=[x for x in instructions if x['op']=='input']
    def v(key): return '$_v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind
    def text(value): return "hex2bin('"+value.encode('utf-8').hex()+"')"
    def check(t):
        if t.kind not in ('bool','i32','i64','bigint','f64','text','unicode','bytes','ref','array','dict','address','dynamic','exception','unit','jsobject','jsiterator','jsundefined','jsnull'): fail('UNSUPPORTED_FEATURE','PHP 0.2 type')
    pending=[instructions];has_cfg_jump=False;has_state=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard'): has_cfg_jump=True
            if item.get('op')=='stateScope': has_state=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent):
        nonlocal sequence
        out=[]
        for op in region:
            k=op['op']
            if k=='function': continue
            if k=='input': scope[op['id']]=op['type'];check(op['type']);out.append(indent+v(op['id'])+' = $_in'+str(inputs.index(op))+';');continue
            if k=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];check(t);sequence+=1;uid=str(sequence);out.append(indent+'$_class'+uid+' = $_heap->objectClass('+v(op['receiver'])+');')
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=''.join(', '+v(x) for x in [op['receiver']]+op['args']);out.append(indent+('if' if i==0 else 'elseif')+' ($_class'+uid+' === '+text(nominal)+') { '+v(op['id'])+' = _f'+callee+'($_heap'+args+'); }')
                out.append(indent+'else { throw new RuntimeException("invalid virtual target"); }');scope[op['id']]=t;continue
            if k=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expr='_global_read($_heap, '+text(op['name'])+')'
            elif k=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                out.append(indent+'_global_write($_heap, '+text(op['name'])+', '+v(op['value'])+');');continue
            elif k=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];expr='_effect_value(($_heap->effects['+text(op['symbol'])+'])('+', '.join(v(x) for x in op['args'])+'), '+text(t.kind)+')'
            elif k=='const':
                t=op['type'];check(t);x=op['value'];expr='null' if x is None else ('true' if x else 'false') if t.kind=='bool' else "gmp_init('"+str(x)+"',10)"
            elif k in ('text','unicode','bytes'): t=Type(k);expr='['+', '.join(str(x) for x in op['points' if k=='unicode' else 'units'])+']'
            elif k=='f64': t=Type('f64');expr="new F64(hex2bin('"+op['bits']+"'))"
            elif k=='f64Neg': t=Type('f64');expr='_f64_neg('+v(op['value'])+')'
            elif k in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if k in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expr=('_f64_compare' if t.kind=='bool' else '_f64_op')+'('+v(op['left'])+', '+v(op['right'])+', '+text(k)+')'
            elif k=='bigintToIndex': t=Type('i32');expr='_big_index('+v(op['value'])+')'
            elif k=='i64ToI32': t=Type('i32');expr='_wrap('+v(op['value'])+', 32)'
            elif k=='i32ToI64': t=Type('i64');expr=v(op['value'])
            elif k=='i32ToBigint': t=Type('bigint');expr=v(op['value'])
            elif k=='unicodeAtBig': t=Type('unicode');expr='_unicode_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='concat': t=Type('text');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='length': t=Type('i32');expr='gmp_init(count(_text('+v(op['text'])+')),10)'
            elif k=='charAt': t=Type('i32');expr='gmp_init(_char_at('+v(op['text'])+', '+v(op['index'])+'),10)'
            elif k=='textUnitAt': t=Type('text');expr='[_char_at('+v(op['text'])+', '+v(op['index'])+')]'
            elif k=='codePointLength': t=Type('i32');expr='gmp_init(_cp_length('+v(op['text'])+'),10)'
            elif k=='codePointAt': t=Type('text');expr='_cp_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='textOrElse': t=Type('text');expr='('+v(op['text'])+' ?? '+v(op['fallback'])+')'
            elif k=='textEquals': t=Type('bool');expr='_text('+v(op['left'])+') === '+v(op['right'])
            elif k=='bytesConcat': t=Type('bytes');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='bytesLength': t=Type('i32');expr='gmp_init(count('+v(op['text'])+'),10)'
            elif k=='bytesToUnicode': t=Type('unicode');expr=v(op['text'])
            elif k=='unicodeConcat': t=Type('unicode');expr='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif k=='unicodeLength': t=Type('i32');expr='gmp_init(count('+v(op['text'])+'),10)'
            elif k=='unicodeAt': t=Type('unicode');expr='_unicode_at('+v(op['text'])+', '+v(op['index'])+')'
            elif k=='unicodeEquals': t=Type('bool');expr=v(op['left'])+' === '+v(op['right'])
            elif k=='exceptionNew': t=Type('exception');expr='new PException('+text(op['name'])+', ['+', '.join(text(x) for x in op['ancestors'])+'], '+v(op['message'])+')'
            elif k=='exceptionMessage': t=Type('unicode');expr=v(op['value'])+'->message()'
            elif k=='exceptionIs': t=Type('bool');expr='_matches_exception('+v(op['value'])+', '+text(op['name'])+')'
            elif k=='throwValue': out.append(indent+'throw new VMThrow('+v(op['value'])+');');continue
            elif k=='dynamicBox': t=Type('dynamic');expr='new Dynamic('+text(repr(scope[op['value']]))+', '+v(op['value'])+')'
            elif k in ('jsUndefined','jsNull'): t=Type('dynamic');expr='new Dynamic('+text(repr(Type('jsundefined' if k=='jsUndefined' else 'jsnull')))+', null)'
            elif k=='jsFunctionNew':
                callback_check='' if global_manifest is None else '$_heap->requireCallbackGraph('+text(graph_id)+'); '
                captures=[v(x) for x in op['captures']];used=list(dict.fromkeys(['$_heap']+captures));args=', '.join(['$_heap','$_receiver']+['$_args['+str(i)+']' for i in range(op['arity'])]+captures)
                callback='function($_receiver,$_args) use ('+', '.join(used)+') { '+callback_check+'return _f'+op['callee']+'('+args+'); }'
                t=Type('dynamic');expr='$_heap->jsFunctionNew('+str(op['arity'])+', '+callback+', '+str(len(captures))+')'
            elif k in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expr='$_heap->'+('jsCallBuiltin' if k=='jsCallBuiltin' else 'jsCall')+'('+v(op['function'])+', '+v(op['receiver'])+', ['+', '.join(v(x) for x in op['args'])+'])'
            elif k=='jsObjectGetPrototype': t=Type('dynamic');expr='$_heap->jsObjectGetPrototype('+v(op['object'])+')'
            elif k=='jsObjectNew': t=Type('jsobject');expr='$_heap->jsObjectNew()'
            elif k in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if k=='jsObjectGetIteratorSymbol' else 'bool');expr='$_heap->'+k+'('+v(op['object'])+')'
            elif k=='jsObjectSetIteratorSymbol': out.append(indent+'$_heap->jsObjectSetIteratorSymbol('+v(op['object'])+', '+v(op['value'])+');');continue
            elif k=='jsObjectDefineIteratorSymbol': out.append(indent+'$_heap->jsObjectDefineIteratorSymbol('+v(op['object'])+', '+v(op['value'])+');');continue
            elif k=='jsToObject': t=Type('jsobject');expr='$_heap->jsToObject('+v(op['value'])+')'
            elif k=='jsPrimitiveGet': t=Type('dynamic');expr='$_heap->jsPrimitiveGet('+v(op['value'])+', '+v(op['key'])+')'
            elif k=='jsRequireObject': t=Type('jsobject');expr='$_heap->jsRequireObject('+v(op['value'])+')'
            elif k=='jsIteratorFromObject':
                t=Type('jsiterator');expr='$_heap->jsIteratorFromObject('+v(op['object'])+')'
            elif k=='jsObjectDefaultPrototype': t=Type('jsobject');expr='$_heap->jsObjectDefaultPrototype()'
            elif k in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if k in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if k=='jsStrictEqual' else v(op['value']);expr='$_heap->'+{'jsTruthy':'jsTruthy','jsTypeof':'jsTypeof','jsStrictEqual':'jsStrictEqual','jsToPropertyKey':'jsToPropertyKey'}[k]+'('+args+')'
            elif k in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if k=='jsObjectGet' else 'bool');method={'jsObjectGet':'jsObjectGet','jsObjectHas':'jsObjectHas','jsObjectHasOwn':'jsObjectHas','jsObjectDelete':'jsObjectDelete'}[k];expr='$_heap->'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if k=='jsObjectHasOwn' else ', false' if k=='jsObjectHas' else '')+')'
            elif k in ('jsObjectSet','jsObjectDefineData'): out.append(indent+'$_heap->'+k+'('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+');');continue
            elif k=='jsObjectDefineForwardAccessor': out.append(indent+'$_heap->jsObjectDefineForwardAccessor('+v(op['object'])+', '+v(op['key'])+', '+text(op['mode'])+', '+v(op['field'])+');');continue
            elif k in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor'):
                callback_check='' if global_manifest is None else '$_heap->requireCallbackGraph('+text(graph_id)+'); '
                args=['$_receiver']+(['$_value'] if op['mode']=='set' else [])
                call=['$_heap']+args+[v(x) for x in op['captures']]
                used=list(dict.fromkeys(['$_heap']+[v(x) for x in op['captures']]))
                callback='function('+', '.join(args)+') use ('+', '.join(used)+') { '+callback_check+'return _f'+op['callee']+'('+', '.join(call)+'); }'
                method='jsObjectDefineCallableIteratorAccessor' if k=='jsObjectDefineCallableIteratorAccessor' else 'jsObjectDefineCallableAccessor';key='' if k=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+', ';out.append(indent+'$_heap->'+method+'('+v(op['object'])+', '+key+text(op['mode'])+', new JSCallback('+callback+', '+str(len(op['captures']))+'));');continue
            elif k=='jsObjectSetPrototype': out.append(indent+'$_heap->jsSetPrototype('+v(op['object'])+', '+v(op['prototype'])+');');continue
            elif k=='jsObjectSetLiteralPrototype': out.append(indent+'$_heap->jsSetLiteralPrototype('+v(op['object'])+', '+v(op['prototype'])+');');continue
            elif k=='jsIteratorNewUser':
                callback_check='' if global_manifest is None else '$_heap->requireCallbackGraph('+text(graph_id)+'); '
                captures=[v(x) for x in op['captures']];used=list(dict.fromkeys(['$_heap']+captures));args=', '.join(['$_heap','$_receiver']+captures)
                callback=lambda fid: 'function($_receiver) use ('+', '.join(used)+') { '+callback_check+'return _f'+fid+'('+args+'); }'
                close='null' if op['closeFunction'] is None else callback(op['closeFunction']);t=Type('jsiterator');expr='$_heap->jsUserIteratorNew('+v(op['receiver'])+', '+callback(op['nextFunction'])+', '+close+', '+str(len(captures))+')'
            elif k=='jsObjectKeys': t=Type('jsiterator');expr='$_heap->jsObjectKeys('+v(op['object'])+')'
            elif k in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if k=='jsIteratorNext' else 'bool');expr='$_heap->'+('jsIteratorNext' if k=='jsIteratorNext' else 'jsIteratorDone')+'('+v(op['iterator'])+')'
            elif k=='jsIteratorClose': out.append(indent+'$_heap->jsIteratorClose('+v(op['iterator'])+');');continue
            elif k in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)];allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                arguments='$_heap, '+v(op['value'])+', ['+', '.join(text(x) for x in tags)+'], ['+', '.join(text(x) for x in allowed)+']'
                if k=='dynamicRefIs': t=Type('bool');expr='_dynamic_ref_is('+arguments+')'
                else: t=op['type'];expr='_dynamic_ref_unbox('+arguments+')'
            elif k=='dynamicIs': t=Type('bool');expr=v(op['value'])+'->tag() === '+text(repr(op['type']))
            elif k=='dynamicUnbox': t=op['type'];expr='_dynamic_unbox('+v(op['value'])+', '+text(repr(t))+')'
            elif k=='dictNew': t=Type('dict',element=op['element']);expr='$_heap->dictNew('+text(dict_kind(op['element']))+')'
            elif k=='dictLength': t=Type('i32');expr='gmp_init($_heap->dictLength('+v(op['dict'])+'))'
            elif k=='dictKeyAt': t=Type('unicode');expr='$_heap->dictKeyAt('+v(op['dict'])+', '+v(op['index'])+')'
            elif k=='dictContains': t=Type('bool');expr='$_heap->dictContains('+v(op['dict'])+', '+v(op['key'])+')'
            elif k=='dictGet': t=scope[op['dict']].element;expr='$_heap->dictGet('+v(op['dict'])+', '+v(op['key'])+')'
            elif k=='dictSet': out.append(indent+'$_heap->dictSet('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+');');continue
            elif k=='dictDelete': out.append(indent+'$_heap->dictDelete('+v(op['dict'])+', '+v(op['key'])+');');continue
            elif k=='addressFromArray': t=Type('address',element=scope[op['array']].element);expr='$_heap->addressArray('+v(op['array'])+', '+v(op['index'])+')'
            elif k=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expr='$_heap->addressField('+v(op['object'])+', '+text(op['field'])+')'
            elif k=='addressAdd': t=Type('address',element=scope[op['address']].element);expr='$_heap->addressAdd('+v(op['address'])+', '+v(op['delta'])+')'
            elif k=='addressLoad': t=scope[op['address']].element;expr='$_heap->addressLoad('+v(op['address'])+')'
            elif k=='addressStore': out.append(indent+'$_heap->addressStore('+v(op['address'])+', '+v(op['value'])+');');continue
            elif k in ('addressEq','addressLt','addressDiff'): t=Type('i64' if k=='addressDiff' else 'bool');expr='$_heap->addressCompare('+v(op['left'])+', '+v(op['right'])+', '+text({'addressEq':'eq','addressLt':'lt','addressDiff':'diff'}[k])+')'
            elif k=='addressInvalidate': out.append(indent+'$_heap->addressInvalidate('+v(op['base'])+');');continue
            elif k=='arrayNew': t=Type('array',element=op['element']);expr='$_heap->arrayNew('+text(op['element'].kind)+', '+v(op['length'])+')'
            elif k=='arrayLength': t=Type('i32');expr='gmp_init($_heap->arrayLength('+v(op['array'])+'),10)'
            elif k=='arrayLoad': t=scope[op['array']].element;expr='$_heap->arrayLoad('+v(op['array'])+', '+v(op['index'])+')'
            elif k=='arrayAppend': out.append(indent+'$_heap->arrayAppend('+v(op['array'])+', '+v(op['value'])+');');continue
            elif k=='arrayPop': out.append(indent+'$_heap->arrayPop('+v(op['array'])+');');continue
            elif k=='arrayStore': out.append(indent+'$_heap->arrayStore('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+');');continue
            elif k=='alloc': t=Type('ref',op['class']);expr='$_heap->allocate('+text(op['class'])+', ['+', '.join(text(n)+'=>'+v(x) for n,x in op['fields'].items())+'])'
            elif k=='load': t=classes[scope[op['object']].nominal][op['field']];expr='$_heap->load('+v(op['object'])+', '+text(op['field'])+')'
            elif k=='store': out.append(indent+'$_heap->store('+v(op['object'])+', '+text(op['field'])+', '+v(op['value'])+');');continue
            elif k=='not': t=Type('bool');expr='!'+v(op['value'])
            elif k in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                a=v(op['left']);b=v(op['right']);operand=scope[op['left']];check(operand);t=Type('bool') if k in ('eq','lt') else operand
                if k=='eq' and operand.kind in ('bool','text','unicode','bytes','ref','array','dict'): expr=a+' === '+b
                elif k in ('eq','lt'): expr='gmp_cmp('+a+', '+b+') '+('=== 0' if k=='eq' else '< 0')
                elif k=='div': expr='_div('+a+', '+b+', '+operand.kind[1:]+')'
                elif k in ('floorDiv','mod'): expr='_big_div('+a+', '+b+', '+text(k)+')'
                elif operand.kind=='bigint': expr='_big(gmp_'+{'add':'add','sub':'sub','mul':'mul'}[k]+'('+a+', '+b+'))'
                else: expr='_wrap(gmp_'+{'add':'add','sub':'sub','mul':'mul'}[k]+'('+a+', '+b+'), '+operand.kind[1:]+')'
            elif k in ('call','callUnit'):
                t=functions[op['callee']]['returns'];check(t);expr='_f'+op['callee']+'($_heap'+''.join(', '+v(x) for x in op['args'])+')'
                if k=='callUnit': out.append(indent+expr+';');continue
            elif k=='return': out.append(indent+'return '+v(op['value'])+';');continue
            elif k=='returnUnit': out.append(indent+'return null;');continue
            elif k=='stateScope':
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'$_s'+slot['id']+' = new _StateCell('+v(slot['initial'])+');')
                out.extend(lower(op['body'],dict(scope),indent));continue
            elif k=='stateGet': t=slot_types[op['slot']];expr='$_s'+op['slot']+'->value'
            elif k=='stateSet': out.append(indent+'$_s'+op['slot']+'->value = '+v(op['value'])+';');continue
            elif k=='cfgJump':
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['$_s'+refs[i] if i in refs else v(x) for i,x in enumerate(op['args'])]
                out.append(indent+'throw new _CfgJump('+text(op['target'])+', ['+', '.join(args)+']);');continue
            elif k=='throw': out.append(indent+'throw new VMThrow('+text(op['type'])+');');continue
            elif k=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);flag='$_iteratorClose'+uid;out.append(indent+flag+' = true;');out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'  '+flag+' = false;');out.append(indent+'} catch (_CfgJump $_iteratorJump'+uid+') {');out.append(indent+'  if ($_iteratorJump'+uid+'->target === '+text(op['continueTarget'])+') '+flag+' = false;');out.append(indent+'  throw $_iteratorJump'+uid+';');out.append(indent+'} catch (VMThrow $_iteratorError'+uid+') {');out.append(indent+'  '+flag+' = false;');out.append(indent+'  try { if (!$_heap->jsIteratorDone('+iterator+')) $_heap->jsIteratorClose('+iterator+'); } catch (VMThrow $_closeError'+uid+') {}');out.append(indent+'  throw $_iteratorError'+uid+';');out.append(indent+'} catch (Throwable $_hostError'+uid+') {');out.append(indent+'  '+flag+' = false;');out.append(indent+'  throw $_hostError'+uid+';');out.append(indent+'} finally {');out.append(indent+'  if ('+flag+' && !$_heap->jsIteratorDone('+iterator+')) $_heap->jsIteratorClose('+iterator+');');out.append(indent+'}');continue
            elif k=='jsIteratorGuardThrow':
                sequence+=1;uid=str(sequence);out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'} catch (VMThrow $_iteratorError'+uid+') {');out.append(indent+'  try { if (!$_heap->jsIteratorDone('+v(op['iterator'])+')) $_heap->jsIteratorClose('+v(op['iterator'])+'); } catch (VMThrow $_closeError'+uid+') {}');out.append(indent+'  throw $_iteratorError'+uid+';');out.append(indent+'}');continue
            elif k=='try':
                sequence+=1;uid=str(sequence);out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  '));out.append(indent+'}')
                hs=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                if hs:
                    out.append(indent+'catch (VMThrow $_error'+uid+') {')
                    for j,(name,body,poly,bind) in enumerate(hs):
                        test='_matches_throw($_error'+uid+', '+text(name)+')' if poly else '$_error'+uid+'->kind === '+text(name)
                        out.append(indent+'  '+('if' if j==0 else 'elseif')+' ('+test+') {');local=dict(scope)
                        if bind is not None:
                            out.append(indent+'    if($_error'+uid+'->payload===null) throw new RuntimeException("exception payload unavailable");');out.append(indent+'    '+v(bind)+' = $_error'+uid+'->payload;');local[bind]=Type('exception')
                        out.extend(lower(body,local,indent+'    '));out.append(indent+'  }')
                    out.append(indent+'  else { throw $_error'+uid+'; }');out.append(indent+'}')
                out.append(indent+'finally {');out.extend(lower(op['finally'],dict(scope),indent+'  '));out.append(indent+'}');continue
            elif k=='if': out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  '));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  '));out.append(indent+'}');continue
            elif k=='loop':
                local=dict(scope)
                for item in op['state']: local[item['id']]=scope[item['initial']];out.append(indent+v(item['id'])+' = '+v(item['initial'])+';')
                out.append(indent+'while (true) {');out.extend(lower(op['condition'],local,indent+'  '));out.append(indent+'  if (!'+v(op['test'])+') break;');out.extend(lower(op['body'],dict(local),indent+'  '))
                if op['state']: out.append(indent+'  ['+', '.join(v(x['id']) for x in op['state'])+'] = ['+', '.join(v(x) for x in op['next'])+'];')
                out.append(indent+'}')
                for item in op['state']: scope[item['result']]=local[item['id']];out.append(indent+v(item['result'])+' = '+v(item['id'])+';')
                continue
            elif k in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    if params: lines.append(level+'['+', '.join(v(p['id']) for p in params)+'] = ['+', '.join(v(x) for x in args)+'];')
                    lines.extend([level+'$_pc'+uid+' = '+str(numbers[target])+';',level+'continue 2;']);return lines
                entry=blocks[op['entry']]
                if entry['params']: out.append(indent+'['+', '.join(v(p['id']) for p in entry['params'])+'] = ['+', '.join(v(x) for x in op['args'])+'];')
                out.extend([indent+'$_pc'+uid+' = '+str(numbers[op['entry']])+';',indent+'while (true) {'])
                if has_cfg_jump: out.append(indent+'  try {')
                switch_indent=indent+('    ' if has_cfg_jump else '  ')
                out.append(switch_indent+'switch ($_pc'+uid+') {')
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(switch_indent+'  case '+str(numbers[block['id']])+':');out.extend(lower(block['body'],local,switch_indent+'    '));term=block['term'];level=switch_indent+'    '
                    if term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'break 2;'])
                    elif term['kind']=='yieldUnit': out.append(level+'break 2;')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else: out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                out.extend([switch_indent+'  default: throw new LogicException("invalid CFG program counter");',switch_indent+'}'])
                if has_cfg_jump:
                    out.append(indent+'  } catch (_CfgJump $_jump'+uid+') {')
                    for index,block in enumerate(op['blocks']):
                        level=indent+'    ';out.append(level+('if' if index==0 else 'elseif')+' ($_jump'+uid+'->target === '+text(block['id'])+') {')
                        if block['params']: out.append(level+'  ['+', '.join(v(x['id']) for x in block['params'])+'] = array_map(fn($x) => $x instanceof _StateCell ? $x->value : $x, $_jump'+uid+'->args);')
                        out.append(level+'  $_pc'+uid+' = '+str(index)+';');out.append(level+'  continue;');out.append(level+'}')
                    out.append(indent+'    else { throw $_jump'+uid+'; }');out.append(indent+'  }')
                out.append(indent+'}')
                if k=='cfg': scope[op['id']]=op['type'];check(op['type'])
                continue
            else: fail('UNSUPPORTED_FEATURE','PHP 0.2 operation '+k)
            scope[op['id']]=t;out.append(indent+v(op['id'])+' = '+expr+';')
        return out
    lines=['<?php','declare(strict_types=1);',
           'class Dynamic { private string $tag; private $value; function __construct(string $tag,$value) { $this->tag=$tag; $this->value=$value; } function tag():string { return $this->tag; } function value() { return $this->value; } }',
           'class JSObj { public int $id; public $owner,$boxed=null,$intrinsic=null,$prototype=null,$iteratorSymbol=null; public array $properties=[],$nonEnumerable=[]; function __construct($id,$owner) { $this->id=$id; $this->owner=$owner; } }',
           'class JSBuiltin { public $name,$owner; function __construct($name,$owner) { $this->name=$name; $this->owner=$owner; } } class JSUserFunction { public $owner,$arity,$function; function __construct($owner,$arity,$function) { $this->owner=$owner; $this->arity=$arity; $this->function=$function; } } class JSProtoAccessor {}',
           'class JSCallback { public $fn,$captures; function __construct($fn,$captures) { $this->fn=$fn; $this->captures=$captures; } }',
           'class JSAccessor { public $getter,$setter; function __construct($getter,$setter) { $this->getter=$getter; $this->setter=$setter; } private function size($x) { return $x===null ? 0 : ($x instanceof JSCallback ? 1+$x->captures : count($x)); } function units() { return $this->size($this->getter)+$this->size($this->setter); } }',
           'class JSIter { public int $id,$index=0; public bool $done=false; public $owner,$receiver=null,$next=null,$close=null; public array $keys; function __construct($id,$owner,$keys) { $this->id=$id; $this->owner=$owner; $this->keys=$keys; } }',
           'function _dynamic_ref_is($heap,$x,$tags,$allowed) { if(!($x instanceof Dynamic) || !in_array($x->tag(),$tags,true)) return false; $o=$x->value(); return $o instanceof Obj && ($heap->objects[spl_object_id($o)] ?? null)===$o && in_array($o->kind,$allowed,true); }',
           'function _dynamic_ref_unbox($heap,$x,$tags,$allowed) { if(!_dynamic_ref_is($heap,$x,$tags,$allowed)) throw new VMThrow("python.TypeError"); return $x->value(); }',
           'function _dynamic_unbox($x,$tag) { if($x->tag()!==$tag) throw new VMThrow("python.TypeError"); return $x->value(); }',
           'class F64 { private string $bits; function __construct(string $bits) { if(strlen($bits)!==8) throw new InvalidArgumentException("invalid f64"); $this->bits=$bits; } function bits():string { return $this->bits; } function value():float { return unpack("E",$this->bits)[1]; } }',
           'function _f64_neg($a) { $b=$a->bits(); $b[0]=chr(ord($b[0]) ^ 128); return new F64($b); }',
           'function _f64_op($a,$b,$k) { $x=$a->value(); $y=$b->value(); if($k==="f64Div" && $y==0.0) throw new VMThrow("python.ZeroDivisionError"); switch($k) { case "f64Add": $z=$x+$y; break; case "f64Sub": $z=$x-$y; break; case "f64Mul": $z=$x*$y; break; case "f64Div": $z=$x/$y; break; default: throw new RuntimeException("INVALID_PROGRAM"); } return new F64(pack("E",$z)); }',
           'function _f64_compare($a,$b,$k) { $x=$a->value(); $y=$b->value(); switch($k) { case "f64Eq": return $x==$y; case "f64Lt": return $x<$y; case "f64Le": return $x<=$y; case "f64Gt": return $x>$y; case "f64Ge": return $x>=$y; default: throw new RuntimeException("INVALID_PROGRAM"); } }','class PException { private string $type; private array $ancestors; private array $message; function __construct($type,$ancestors,$message) { $this->type=$type; $this->ancestors=$ancestors; $this->message=$message; } function type():string { return $this->type; } function ancestors():array { return $this->ancestors; } function message():array { return $this->message; } }', 'class VMThrow extends Exception { public string $kind; public ?PException $payload; function __construct($value) { $this->payload=$value instanceof PException ? $value : null; $this->kind=$this->payload===null ? $value : $this->payload->type(); parent::__construct($this->kind); } }', 'function _matches_exception($e,$caught) { return $e->type()===$caught || in_array($caught,$e->ancestors(),true); }', 'function _matches_throw($e,$caught) { return $e->payload===null ? _matches($e->kind,$caught) : _matches_exception($e->payload,$caught); }',
           'class Obj { public int $id; public string $kind; public array $fields; function __construct($id,$kind,$fields) { $this->id=$id; $this->kind=$kind; $this->fields=$fields; } }',
           'class Arr { public int $id; public string $kind; public array $values; function __construct($id,$kind,$values) { $this->id=$id; $this->kind=$kind; $this->values=$values; } }',
           'class PDict { public int $id; public string $kind; public array $values=[]; function __construct($id,$kind) { $this->id=$id; $this->kind=$kind; } }',
           'class Heap { public int $sequence=0,$elements=0,$keyUnits=0; public array $events=[]; public array $effects=[]; private array $globals=[]; public array $objects=[]; public array $dictionaries=[]; public array $arrays=[]; private array $addresses=[],$addressEpoch=[],$addressDead=[];',
           '  public ?string $callbackGraph=null; function requireCallbackGraph($graph) { if($this->callbackGraph!==$graph) throw new RuntimeException("UNSUPPORTED_FEATURE: shared callback graph mismatch"); }',
           '  function globalInit($name,$value) { $this->globals[$name]=_global_check($this,$name,$value); } function globalRead($name) { if(!array_key_exists($name,$this->globals)) throw new InvalidArgumentException("unknown global"); $value=_global_check($this,$name,$this->globals[$name]); $this->log(["global_load",$name]); return $value; } function globalWrite($name,$value) { $value=_global_check($this,$name,$value); $this->log(["global_store",$name]); $this->globals[$name]=$value; }',
           '  private int $jsIteratorUnits=0,$jsAccessorUnits=0,$jsFunctionUnits=0; private $jsDefaultPrototype=null; private array $jsObjects=[],$jsIterators=[];',
           '  function jsKind($d) { if(!($d instanceof Dynamic)) throw new InvalidArgumentException(); '+''.join('if($d->tag()==='+text(repr(Type(kind)))+') { '+('if(!($d->value() instanceof JSObj) || $d->value()->owner!==$this || ($this->jsObjects[spl_object_id($d->value())]??null)!==$d->value()) throw new InvalidArgumentException(); ' if kind=='jsobject' else 'if(!(($d->value() instanceof JSBuiltin) || ($d->value() instanceof JSUserFunction)) || $d->value()->owner!==$this) throw new InvalidArgumentException(); ' if kind=='jsfunction' else '')+'return '+text(kind)+'; } ' for kind in ('jsundefined','jsnull','jsobject','jsfunction','bool','i32','f64','bigint','text'))+'throw new InvalidArgumentException("unsupported JavaScript value"); }',
           '  function jsTruthy($d) { $k=$this->jsKind($d); $x=$d->value(); if($k==="jsundefined" || $k==="jsnull") return false; if($k==="jsobject" || $k==="jsfunction") return true; if($k==="bool") return $x; if($k==="text") return count($x)>0; if($k==="f64") { $n=$x->value(); return $n!=0.0 && !is_nan($n); } return gmp_cmp($x,0)!==0; }',
           '  function jsTypeof($d) { $names=["jsundefined"=>"undefined","jsnull"=>"object","jsobject"=>"object","jsfunction"=>"function","bool"=>"boolean","i32"=>"number","f64"=>"number","bigint"=>"bigint","text"=>"string"]; return array_map("ord",str_split($names[$this->jsKind($d)])); }',
           '  function jsToPropertyKey($d) { $k=$this->jsKind($d); if($k==="text") return $d->value(); if($k==="jsundefined") $s="undefined"; elseif($k==="jsnull") $s="null"; elseif($k==="bool") $s=$d->value()?"true":"false"; elseif($k==="i32" || $k==="bigint") $s=gmp_strval($d->value()); else throw new InvalidArgumentException("unsupported property key conversion"); return array_map("ord",str_split($s)); }',
           '  function jsStrictEqual($a,$b) { $ak=$this->jsKind($a); $bk=$this->jsKind($b); if(in_array($ak,["i32","f64"],true) && in_array($bk,["i32","f64"],true)) { $x=$ak==="i32" ? gmp_intval($a->value()) : $a->value()->value(); $y=$bk==="i32" ? gmp_intval($b->value()) : $b->value()->value(); return $x==$y; } if($ak!==$bk) return false; if($ak==="jsnull" || $ak==="jsundefined") return true; if($ak==="bigint") return gmp_cmp($a->value(),$b->value())===0; return $a->value()===$b->value(); }',
           '  function jsFunctionNew($arity,$function,$captures) { if($this->sequence>=10000 || $this->jsFunctionUnits+1+$captures>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $id=++$this->sequence; $f=new JSUserFunction($this,$arity,$function); $this->jsFunctionUnits+=1+$captures; $this->log(["js_function_new",$id]); return new Dynamic('+text(repr(Type('jsfunction')))+',$f); }',
           '  function jsCall($fn,$receiver,$args) { if($this->jsKind($fn)!=="jsfunction") throw new VMThrow("javascript.TypeError"); if($fn->value() instanceof JSBuiltin) return $this->jsCallBuiltin($fn,$receiver,$args); $f=$fn->value(); if($this->jsKind($receiver)!=="jsobject") throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript user function receiver"); $passed=array_slice($args,0,$f->arity); while(count($passed)<$f->arity) $passed[]=new Dynamic('+text(repr(Type('jsundefined')))+',null); return call_user_func($f->function,$receiver->value(),$passed); }',
           '  function jsCallBuiltin($fn,$receiver,$args) { $fk=$this->jsKind($fn); $rk=$this->jsKind($receiver); if($fk!=="jsfunction") throw new VMThrow("javascript.TypeError"); if(!($fn->value() instanceof JSBuiltin)) throw new RuntimeException("UNSUPPORTED_FEATURE: builtin call target"); $name=$fn->value()->name; $arg=$args[0] ?? new Dynamic('+text(repr(Type('jsundefined')))+',null); $boolean=fn($x)=>new Dynamic('+text(repr(Type('bool')))+',$x); if(strpos($name,"#")!==false) { [$category,$method]=explode("#",$name,2); $actual=$receiver; $kind=$rk; if($rk==="jsobject") { $o=$receiver->value(); if($o->intrinsic!==null) throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver"); if($o->boxed===null) throw new VMThrow("javascript.TypeError"); $actual=$o->boxed; $kind=$this->jsKind($actual); } $expected=["String"=>["text"],"Boolean"=>["bool"],"Number"=>["i32","f64"],"BigInt"=>["bigint"]][$category] ?? []; if(!in_array($kind,$expected,true)) throw new VMThrow("javascript.TypeError"); if($method==="valueOf") return $actual; if($method!=="toString") throw new RuntimeException("UNSUPPORTED_FEATURE"); if(in_array($category,["Number","BigInt"],true) && count($args)>0) throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript numeric toString radix"); if($kind==="text") return $actual; if($kind==="f64") throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript Number toString f64"); $result=$kind==="bool" ? ($actual->value() ? "true" : "false") : gmp_strval($actual->value(),10); return new Dynamic('+text(repr(Type('text')))+',array_values(unpack("C*",$result))); } if($name==="isPrototypeOf") { if($this->jsKind($arg)!=="jsobject") return $boolean(false); if($rk==="jsnull" || $rk==="jsundefined") throw new VMThrow("javascript.TypeError"); if($rk!=="jsobject") throw new RuntimeException("UNSUPPORTED_FEATURE: primitive receiver boxing"); for($x=$arg->value()->prototype;$x!==null;$x=$x->prototype) if($x===$receiver->value()) return $boolean(true); return $boolean(false); } if($name==="toString") { $labels=["jsnull"=>"Null","jsundefined"=>"Undefined","jsobject"=>"Object","jsfunction"=>"Function","bool"=>"Boolean","i32"=>"Number","f64"=>"Number","bigint"=>"BigInt","text"=>"String"]; $label=$labels[$rk]; if($rk==="jsobject") { $o=$receiver->value(); $label=$o->intrinsic ?? ($o->boxed!==null ? $labels[$this->jsKind($o->boxed)] : "Object"); } return new Dynamic('+text(repr(Type('text')))+',array_values(unpack("C*","[object ".$label."]"))); } if($rk==="jsnull" || $rk==="jsundefined") throw new VMThrow("javascript.TypeError"); if($rk!=="jsobject") throw new RuntimeException("UNSUPPORTED_FEATURE: primitive receiver boxing"); if($name==="valueOf") return $receiver; if($name==="hasOwnProperty" || $name==="propertyIsEnumerable") { $key=$this->jsToPropertyKey($arg); $k=$this->jsKey($key); $o=$receiver->value(); $this->jsVisible($o); $this->log(["js_property_has",$o->id]); return $boolean(array_key_exists($k,$o->properties) && ($name==="hasOwnProperty" || !isset($o->nonEnumerable[$k]))); } throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript builtin function call"); }',
           '  function jsObjectNew() { if($this->sequence>=10000) throw new RuntimeException("RESOURCE_LIMIT"); $o=new JSObj(++$this->sequence,$this); $this->jsObjects[spl_object_id($o)]=$o; $this->log(["js_object_new",$o->id]); return $o; }',
           '  private array $jsPrimitivePrototypes=[]; function jsVisible($o) { if($o->intrinsic!==null) throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript primitive prototype property"); } function jsRejectWrapperMutation($o) { if($o->boxed!==null || $o->intrinsic!==null) throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor"); }',
           '  function jsVisibleKey($o,$key) { if($o->intrinsic===null || array_key_exists($this->jsKey($key),$o->properties)) return; $catalog=['+', '.join(text(k)+'=>['+', '.join(text(n) for n in v)+']' for k,v in PRIMITIVE_PROTOTYPE_NAMES.items())+']; $names=$catalog[$o->intrinsic] ?? null; if($names===null) throw new RuntimeException("UNSUPPORTED_FEATURE: unknown primitive prototype"); foreach($names as $name) if(array_values(unpack("C*",$name))===$key) throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor"); } function jsWrapperFixed($o,$key) { if($o->boxed===null || $this->jsKind($o->boxed)!=="text") return false; if($key===[108,101,110,103,116,104]) return true; if(count($key)===0 || count($key)>7 || count($key)>1 && $key[0]===48) return false; $index=0; foreach($key as $c) { if($c<48 || $c>57) return false; $index=$index*10+$c-48; } return $index<count($o->boxed->value()); } function jsCheckWrapperKey($o,$key) { if($o->intrinsic!==null || $this->jsWrapperFixed($o,$key)) throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor"); }',
           '  function jsToObject($value) { $kind=$this->jsKind($value); if($kind==="jsobject") return $value->value(); if($kind==="jsnull" || $kind==="jsundefined") throw new VMThrow("javascript.TypeError"); $categories=["text"=>"String","bool"=>"Boolean","i32"=>"Number","f64"=>"Number","bigint"=>"BigInt"]; $category=$categories[$kind] ?? null; if($category===null) throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript primitive wrapper type"); $str=$kind==="text" ? $value->value() : null; $units=0; if($str!==null) { if(count($str)+1>1000000) throw new RuntimeException("RESOURCE_LIMIT"); foreach($str as $i=>$x) $units+=strlen((string)$i); if($this->keyUnits+$units+6>1000000) throw new RuntimeException("RESOURCE_LIMIT"); } $proto=$this->jsPrimitivePrototypes[$category] ?? null; if($proto===null) { $root=$this->jsObjectDefaultPrototype(); if($this->keyUnits+15>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $proto=$this->jsObjectNew(); $proto->prototype=$root; $proto->intrinsic=$category; foreach(["toString","valueOf"] as $method) { $key=array_values(unpack("C*",$method)); $k=$this->jsKey($key); $proto->properties[$k]=[$key,new JSBuiltin($category."#".$method,$this)]; $proto->nonEnumerable[$k]=true; } $this->keyUnits+=15; $this->jsPrimitivePrototypes[$category]=$proto; } if($str!==null && $this->keyUnits+$units+6>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $o=$this->jsObjectNew(); $o->prototype=$proto; $o->boxed=$value; if($str!==null) { $key=[108,101,110,103,116,104]; $k=$this->jsKey($key); $o->properties[$k]=[$key,new Dynamic('+text(repr(Type('i32')))+',gmp_init(count($str)))]; $o->nonEnumerable[$k]=true; foreach($str as $i=>$x) { $key=array_values(unpack("C*",(string)$i)); $k=$this->jsKey($key); $o->properties[$k]=[$key,new Dynamic('+text(repr(Type('text')))+',[$x])]; } $this->keyUnits+=$units+6; } return $o; }',
           '  function jsObjectDefaultPrototype() { if($this->jsDefaultPrototype!==null) return $this->jsDefaultPrototype; $names=["constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"]; $units=array_sum(array_map("strlen",$names)); if($this->keyUnits+$units>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $o=$this->jsObjectNew(); foreach($names as $name) { $key=array_values(unpack("C*",$name)); $k=$this->jsKey($key); $o->properties[$k]=[$key,$name==="__proto__" ? new JSProtoAccessor() : new JSBuiltin($name,$this)]; $o->nonEnumerable[$k]=true; } $this->keyUnits+=$units; $this->jsDefaultPrototype=$o; return $o; }',
           '  function jsCheck($o) { if(!($o instanceof JSObj) || $o->owner!==$this || ($this->jsObjects[spl_object_id($o)]??null)!==$o) throw new InvalidArgumentException(); }',
           '  function jsKey($key) { $out=""; foreach($key as $x) $out.=pack("n",$x); return $out; }',
           '  function jsSetPrototype($o,$v) { $this->jsCheck($o); if($o->intrinsic!==null) throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation"); $k=$this->jsKind($v); if($k==="jsnull") $p=null; elseif($k==="jsobject") $p=$v->value(); else throw new VMThrow("javascript.TypeError"); if($o===$this->jsDefaultPrototype && $p!==$o->prototype) throw new VMThrow("javascript.TypeError"); for($x=$p;$x!==null;$x=$x->prototype) if($x===$o) throw new VMThrow("javascript.TypeError"); $this->log(["js_prototype_set",$o->id]); $o->prototype=$p; }',
           '  function jsSetLiteralPrototype($o,$value) { $this->jsCheck($o); $k=$this->jsKind($value); if($k==="jsobject" || $k==="jsnull") $this->jsSetPrototype($o,$value); }',
           '  function jsObjectGet($o,$key,$depth=0) { if($depth>128) throw new RuntimeException("RESOURCE_LIMIT"); $this->jsCheck($o); $k=$this->jsKey($key); for($x=$o;$x!==null;$x=$x->prototype) { $this->jsVisibleKey($x,$key); if(array_key_exists($k,$x->properties)) { $this->log(["js_property_get",$o->id]); $p=$x->properties[$k][1]; if($p instanceof JSBuiltin) return new Dynamic('+text(repr(Type('jsfunction')))+',$p); if($p instanceof JSProtoAccessor) return $o->prototype===null ? new Dynamic('+text(repr(Type('jsnull')))+',null) : new Dynamic('+text(repr(Type('jsobject')))+',$o->prototype); if($p instanceof JSAccessor) return $p->getter===null ? new Dynamic('+text(repr(Type('jsundefined')))+',null) : ($p->getter instanceof JSCallback ? call_user_func($p->getter->fn,$o) : $this->jsObjectGet($o,$p->getter,$depth+1)); return $p; } } $this->log(["js_property_get",$o->id]); return new Dynamic('+text(repr(Type('jsundefined')))+',null); }',
           '  function jsObjectHas($o,$key,$own) { $this->jsCheck($o); $k=$this->jsKey($key); $found=false; for($x=$o;$x!==null;$x=$own ? null : $x->prototype) { $this->jsVisibleKey($x,$key); if(array_key_exists($k,$x->properties)) { $found=true; break; } } $this->log(["js_property_has",$o->id]); return $found; }',
           '  function jsFresh($o,$key) { $this->jsCheck($o); $this->jsCheckWrapperKey($o,$key); $fresh=!array_key_exists($this->jsKey($key),$o->properties); if($fresh && (count($o->properties)+($o->iteratorSymbol===null?0:1)>=1000000 || $this->keyUnits+count($key)>1000000)) throw new RuntimeException("RESOURCE_LIMIT"); return $fresh; }',
           '  function jsObjectSet($o,$key,$value,$depth=0) { if($depth>128) throw new RuntimeException("RESOURCE_LIMIT"); $this->jsCheck($o); $this->jsCheckWrapperKey($o,$key); $k=$this->jsKey($key); for($x=$o;$x!==null;$x=$x->prototype) { $this->jsVisibleKey($x,$key); if(array_key_exists($k,$x->properties)) { $p=$x->properties[$k][1]; if($p instanceof JSProtoAccessor) { $this->log(["js_property_set",$o->id]); $kind=$this->jsKind($value); if($kind==="jsobject" || $kind==="jsnull") $this->jsSetPrototype($o,$value); return; } if($p instanceof JSAccessor) { $this->log(["js_property_set",$o->id]); if($p->setter instanceof JSCallback) call_user_func($p->setter->fn,$o,$value); else if($p->setter!==null) $this->jsObjectSet($o,$p->setter,$value,$depth+1); return; } break; } } $fresh=$this->jsFresh($o,$key); $this->log(["js_property_set",$o->id]); $o->properties[$k]=[$key,$value]; if($fresh) $this->keyUnits+=count($key); }',
           '  function jsObjectDefineData($o,$key,$value) { $fresh=$this->jsFresh($o,$key); $k=$this->jsKey($key); $old=$o->properties[$k][1] ?? null; $this->log(["js_property_define",$o->id]); $o->properties[$k]=[$key,$value]; unset($o->nonEnumerable[$k]); if($fresh) $this->keyUnits+=count($key); if($old instanceof JSAccessor) $this->jsAccessorUnits-=$old->units(); }',
           '  function jsObjectDefineForwardAccessor($o,$key,$mode,$field) { $fresh=$this->jsFresh($o,$key); $k=$this->jsKey($key); $old=$o->properties[$k][1] ?? null; $prior=$old instanceof JSAccessor ? $old : new JSAccessor(null,null); $next=new JSAccessor($mode==="get" ? $field : $prior->getter,$mode==="set" ? $field : $prior->setter); if($this->jsAccessorUnits-$prior->units()+$next->units()>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $this->log(["js_accessor_define",$o->id]); $o->properties[$k]=[$key,$next]; unset($o->nonEnumerable[$k]); if($fresh) $this->keyUnits+=count($key); $this->jsAccessorUnits+=$next->units()-$prior->units(); }',
           '  function jsObjectDefineCallableAccessor($o,$key,$mode,$callback) { $fresh=$this->jsFresh($o,$key); $k=$this->jsKey($key); $old=$o->properties[$k][1] ?? null; $prior=$old instanceof JSAccessor ? $old : new JSAccessor(null,null); $next=new JSAccessor($mode==="get" ? $callback : $prior->getter,$mode==="set" ? $callback : $prior->setter); if($this->jsAccessorUnits-$prior->units()+$next->units()>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $this->log(["js_accessor_define",$o->id]); $o->properties[$k]=[$key,$next]; unset($o->nonEnumerable[$k]); if($fresh) $this->keyUnits+=count($key); $this->jsAccessorUnits+=$next->units()-$prior->units(); }',
           '  function jsObjectDelete($o,$key) { $this->jsCheck($o); $this->jsRejectWrapperMutation($o); $k=$this->jsKey($key); $this->log(["js_property_delete",$o->id]); if(array_key_exists($k,$o->properties)) { $old=$o->properties[$k][1]; unset($o->properties[$k],$o->nonEnumerable[$k]); $this->keyUnits-=count($key); if($old instanceof JSAccessor) $this->jsAccessorUnits-=$old->units(); } return true; }',
           '  function jsIndex($key) { if(count($key)===0 || count($key)>10 || count($key)>1 && $key[0]===48) return null; $n=0; foreach($key as $x) { if($x<48 || $x>57) return null; $n=$n*10+$x-48; } return $n<4294967295 ? $n : null; }',
           '  function jsObjectKeys($o) { $this->jsCheck($o); $this->jsVisible($o); $numeric=[]; $other=[]; $units=0; foreach($o->properties as $k=>$item) { if(isset($o->nonEnumerable[$k])) continue; $key=$item[0]; $units+=count($key)+1; $index=$this->jsIndex($key); if($index===null) $other[]=$key; else $numeric[]=[$index,$key]; } if($this->sequence>=10000 || $this->jsIteratorUnits+$units>1000000) throw new RuntimeException("RESOURCE_LIMIT"); usort($numeric,fn($a,$b)=>$a[0]<=>$b[0]); $keys=array_merge(array_map(fn($x)=>$x[1],$numeric),$other); $it=new JSIter(++$this->sequence,$this,$keys); $this->jsIterators[spl_object_id($it)]=$it; $this->jsIteratorUnits+=$units; $this->log(["js_keys_iterator",$o->id]); return $it; }',
           '  function jsObjectGetIteratorSymbol($o) { $this->jsCheck($o); for($x=$o;$x!==null;$x=$x->prototype) { $this->jsVisible($x); if($x->iteratorSymbol!==null) { $this->log(["js_iterator_symbol_get",$o->id]); $value=$x->iteratorSymbol; if($value instanceof JSAccessor) return $value->getter===null ? new Dynamic('+text(repr(Type('jsundefined')))+',null) : call_user_func($value->getter->fn,$o); return $value; } } $this->log(["js_iterator_symbol_get",$o->id]); return new Dynamic('+text(repr(Type('jsundefined')))+',null); }',
           '  function jsObjectGetPrototype($o) { $this->jsCheck($o); $this->log(["js_prototype_get",$o->id]); return $o->prototype===null ? new Dynamic('+text(repr(Type('jsnull')))+',null) : new Dynamic('+text(repr(Type('jsobject')))+',$o->prototype); }',
           '  function jsObjectHasIteratorSymbol($o) { $this->jsCheck($o); $found=false; for($x=$o;$x!==null;$x=$x->prototype) { $this->jsVisible($x); if($x->iteratorSymbol!==null) { $found=true; break; } } $this->log(["js_iterator_symbol_has_inherited",$o->id]); return $found; }',
           '  function jsObjectHasOwnIteratorSymbol($o) { $this->jsCheck($o); $this->jsVisible($o); $this->log(["js_iterator_symbol_has",$o->id]); return $o->iteratorSymbol!==null; }',
           '  function jsObjectSetIteratorSymbol($o,$value) { $this->jsCheck($o); $this->jsRejectWrapperMutation($o); for($x=$o;$x!==null;$x=$x->prototype) { $this->jsVisible($x); $descriptor=$x->iteratorSymbol; if($descriptor instanceof JSAccessor) { $this->log(["js_iterator_symbol_set",$o->id]); if($descriptor->setter!==null) call_user_func($descriptor->setter->fn,$o,$value); return; } if($descriptor!==null) break; } if($o->iteratorSymbol===null && (count($o->properties)>=1000000 || $this->keyUnits+1>1000000)) throw new RuntimeException("RESOURCE_LIMIT"); $this->log(["js_iterator_symbol_set",$o->id]); if($o->iteratorSymbol===null) $this->keyUnits++; $o->iteratorSymbol=$value; }',
           '  function jsObjectDeleteIteratorSymbol($o) { $this->jsCheck($o); $this->jsRejectWrapperMutation($o); $this->log(["js_iterator_symbol_delete",$o->id]); if($o->iteratorSymbol!==null) { $old=$o->iteratorSymbol; $o->iteratorSymbol=null; $this->keyUnits--; if($old instanceof JSAccessor) $this->jsAccessorUnits-=$old->units(); } return true; }',
           '  function jsObjectDefineIteratorSymbol($o,$value) { $this->jsCheck($o); $this->jsRejectWrapperMutation($o); $old=$o->iteratorSymbol; if($old===null && (count($o->properties)>=1000000 || $this->keyUnits+1>1000000)) throw new RuntimeException("RESOURCE_LIMIT"); $this->log(["js_iterator_symbol_define",$o->id]); if($old===null) $this->keyUnits++; elseif($old instanceof JSAccessor) $this->jsAccessorUnits-=$old->units(); $o->iteratorSymbol=$value; }',
           '  function jsObjectDefineCallableIteratorAccessor($o,$mode,$callback) { $this->jsCheck($o); $this->jsRejectWrapperMutation($o); $old=$o->iteratorSymbol; $fresh=$old===null; if($fresh && (count($o->properties)>=1000000 || $this->keyUnits+1>1000000)) throw new RuntimeException("RESOURCE_LIMIT"); $prior=$old instanceof JSAccessor ? $old : new JSAccessor(null,null); $next=new JSAccessor($mode==="get" ? $callback : $prior->getter,$mode==="set" ? $callback : $prior->setter); if($this->jsAccessorUnits-$prior->units()+$next->units()>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $this->log(["js_iterator_symbol_accessor",$o->id]); if($fresh) $this->keyUnits++; $this->jsAccessorUnits+=$next->units()-$prior->units(); $o->iteratorSymbol=$next; }',
           '  function jsPrimitiveGet($value,$key) { $kind=$this->jsKind($value); if($kind==="jsobject") return $this->jsObjectGet($value->value(),$key); if($kind==="jsnull" || $kind==="jsundefined") throw new VMThrow("javascript.TypeError"); if(in_array($kind,["bool","i32","f64","bigint"],true) && count($key)>0 && count($key)<=7 && (count($key)===1 || $key[0]!==48)) { $digits=true; foreach($key as $x) if($x<48 || $x>57) $digits=false; if($digits) return $this->jsPrimitiveGet(new Dynamic('+text(repr(Type('text')))+',[]),$key); } if($kind==="text") { $str=$value->value(); if($key===[108,101,110,103,116,104]) return new Dynamic('+text(repr(Type('i32')))+',gmp_init(count($str))); if(count($key)>0 && count($key)<=7 && (count($key)===1 || $key[0]!==48)) { $index=0; $valid=true; foreach($key as $x) { if($x<48 || $x>57) { $valid=false; break; } $index=$index*10+$x-48; } if($valid && $index<count($str)) return new Dynamic('+text(repr(Type('text')))+',[$str[$index]]); if($valid && ($this->jsDefaultPrototype===null || !array_key_exists($this->jsKey($key),$this->jsDefaultPrototype->properties))) return new Dynamic('+text(repr(Type('jsundefined')))+',null); if($valid) { $inherited=$this->jsDefaultPrototype->properties[$this->jsKey($key)][1]; if($inherited instanceof Dynamic) return $inherited; } } } throw new RuntimeException("UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing"); }',
           '  function jsRequireObject($v) { if($this->jsKind($v)!=="jsobject") throw new VMThrow("javascript.TypeError"); $o=$v->value(); $this->jsCheck($o); return $o; }',
           '  function jsIteratorFromObject($o) { $this->jsCheck($o); $next=$this->jsObjectGet($o,[110,101,120,116]); return $this->jsUserIteratorNew($o,function($receiver) use ($next) { return $this->jsCall($next,new Dynamic('+text(repr(Type('jsobject')))+',$receiver),[]); },function($receiver) { $method=$this->jsObjectGet($receiver,[114,101,116,117,114,110]); $kind=$this->jsKind($method); $value=new Dynamic('+text(repr(Type('jsobject')))+',$receiver); return $kind==="jsundefined" || $kind==="jsnull" ? $value : $this->jsCall($method,$value,[]); },0); }',
           '  function jsUserIteratorNew($receiver,$next,$close,$captures) { $this->jsCheck($receiver); if($this->sequence>=10000 || $this->jsIteratorUnits+1+$captures>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $it=new JSIter(++$this->sequence,$this,[]); $it->receiver=$receiver; $it->next=$next; $it->close=$close; $this->jsIterators[spl_object_id($it)]=$it; $this->jsIteratorUnits+=1+$captures; $this->log(["js_user_iterator",$receiver->id]); return $it; }',
           '  function jsIteratorNext($it) { if(!($it instanceof JSIter) || ($this->jsIterators[spl_object_id($it)]??null)!==$it) throw new InvalidArgumentException(); $this->log(["js_iterator_next",$it->id]); if($it->next!==null) { if($it->done) return new Dynamic('+text(repr(Type('jsundefined')))+',null); $result=call_user_func($it->next,$it->receiver); if($this->jsKind($result)!=="jsobject") throw new VMThrow("javascript.TypeError"); $obj=$result->value(); if($this->jsTruthy($this->jsObjectGet($obj,[100,111,110,101]))) { $it->done=true; return new Dynamic('+text(repr(Type('jsundefined')))+',null); } return $this->jsObjectGet($obj,[118,97,108,117,101]); } if($it->done || $it->index>=count($it->keys)) { $it->done=true; return new Dynamic('+text(repr(Type('jsundefined')))+',null); } return new Dynamic('+text(repr(Type('text')))+',$it->keys[$it->index++]); }',
           '  function jsIteratorDone($it) { if(!($it instanceof JSIter) || ($this->jsIterators[spl_object_id($it)]??null)!==$it) throw new InvalidArgumentException(); return $it->done; }',
           '  function jsIteratorClose($it) { if(!($it instanceof JSIter) || ($this->jsIterators[spl_object_id($it)]??null)!==$it) throw new InvalidArgumentException(); $this->log(["js_iterator_close",$it->id]); $wasDone=$it->done; $it->done=true; if(!$wasDone && $it->close!==null) { $result=call_user_func($it->close,$it->receiver); if($this->jsKind($result)!=="jsobject") throw new VMThrow("javascript.TypeError"); } $it->done=true; }',
           '  private array $ownedRoots=[],$ownedGraphs=[],$ownedEdges=[];',
           '  function checkOwnedAlive($o) { $id=spl_object_id($o); if(isset($this->ownedRoots[$id]) && isset($this->addressDead[$id])) throw new VMThrow("c.UndefinedBehavior"); }',
           '  function ownedFields($o) { $layouts=['+', '.join(text(cid)+'=>['+', '.join(text(name) for name,t in fields.items() if t.kind=='ref')+']' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+']; if(!array_key_exists($o->kind,$layouts)) throw new InvalidArgumentException("unsupported owned layout"); return $layouts[$o->kind]; }',
           '  function claimOwned($roots) { $plans=[]; $owners=[]; $edges=[]; foreach($roots as $root) { if($root===null) continue; $rid=spl_object_id($root); if(isset($plans[$rid])) continue; $pending=[$root]; $nodes=[]; while($pending) { $o=array_pop($pending); if(!($o instanceof Obj)) throw new InvalidArgumentException(); $id=spl_object_id($o); if(($this->objects[$id]??null)!==$o) throw new InvalidArgumentException(); if(isset($this->addressDead[$id])) throw new VMThrow("c.UndefinedBehavior"); if(isset($nodes[$id])) throw new InvalidArgumentException("aliased subobject"); $owner=$this->ownedRoots[$id]??$owners[$id]??null; if($owner!==null && $owner!==$rid) throw new InvalidArgumentException("subobject already owned"); $nodes[$id]=true; $owners[$id]=$rid; foreach($this->ownedFields($o) as $f) { $child=$o->fields[$f]??null; if(!($child instanceof Obj)) throw new InvalidArgumentException(); $edges[$id][$f]=true; $pending[]=$child; } } if(isset($this->ownedGraphs[$rid]) && array_diff_key($this->ownedGraphs[$rid],$nodes)+array_diff_key($nodes,$this->ownedGraphs[$rid])) throw new InvalidArgumentException("owned graph changed"); $plans[$rid]=$nodes; } foreach($owners as $id=>$root) $this->ownedRoots[$id]=$root; foreach($plans as $id=>$nodes) $this->ownedGraphs[$id]=$nodes; foreach($edges as $id=>$fields) $this->ownedEdges[$id]=($this->ownedEdges[$id]??[])+$fields; }',
           '  function log($e) { if(count($this->events)>=100000) throw new RuntimeException("RESOURCE_LIMIT"); $this->events[]=$e; }',
           '  function objectClass($o) { if($o===null) throw new VMThrow("java.lang.NullPointerException"); return $o->kind; }',
           '  function allocate($kind,$fields) { if($this->sequence>=10000) throw new RuntimeException("RESOURCE_LIMIT"); $o=new Obj(++$this->sequence,$kind,$fields); $this->objects[spl_object_id($o)]=$o; $this->log(["allocate",$o->id,$kind]); return $o; }',
           '  function load($o,$f) { if($o===null) throw new VMThrow("java.lang.NullPointerException"); $this->checkOwnedAlive($o); $this->log(["load",$o->id,$f]); return $o->fields[$f]; }',
           '  function store($o,$f,$v) { if($o===null) throw new VMThrow("java.lang.NullPointerException"); $this->checkOwnedAlive($o); if(isset($this->ownedEdges[spl_object_id($o)][$f]) && $o->fields[$f]!==$v) throw new InvalidArgumentException("owned subobject cannot be rebound"); $this->log(["store",$o->id,$f]); $o->fields[$f]=$v; }',
           '  function dictNew($kind) { if($this->sequence>=10000) throw new RuntimeException("RESOURCE_LIMIT"); $d=new PDict(++$this->sequence,$kind); $this->dictionaries[spl_object_id($d)]=$d; $this->log(["dict_new",$d->id]); return $d; }',
           '  function dictLength($d) { if($d===null) throw new VMThrow("java.lang.NullPointerException"); $this->log(["dict_length",$d->id]); return count($d->values); }',
           '  function dictKeyAt($d,$i) { if($d===null) throw new VMThrow("java.lang.NullPointerException"); if(gmp_cmp($i,0)<0 || gmp_cmp($i,count($d->values))>=0) throw new VMThrow("python.IndexError"); $i=gmp_intval($i); $this->log(["dict_key_at",$d->id,$i]); $key=array_keys($d->values)[$i]; return $key==="" ? [] : array_values(unpack("N*",$key)); }',
           '  function dictContains($d,$k) { if($d===null) throw new VMThrow("java.lang.NullPointerException"); $this->log(["dict_contains",$d->id,$k]); return array_key_exists(pack("N*",...$k),$d->values); }',
           '  function dictGet($d,$k) { if($d===null) throw new VMThrow("java.lang.NullPointerException"); $key=pack("N*",...$k); if(!array_key_exists($key,$d->values)) throw new VMThrow("python.KeyError"); $this->log(["dict_get",$d->id,$k]); return $d->values[$key]; }',
           '  function dictSet($d,$k,$v) { if($d===null) throw new VMThrow("java.lang.NullPointerException"); $key=pack("N*",...$k); $fresh=!array_key_exists($key,$d->values); if($fresh && ($this->elements>=1000000 || $this->keyUnits+count($k)>1000000)) throw new RuntimeException("RESOURCE_LIMIT"); $this->log(["dict_set",$d->id,$k]); $d->values[$key]=$v; if($fresh) { $this->elements++; $this->keyUnits+=count($k); } }',
           '  function dictDelete($d,$k) { if($d===null) throw new VMThrow("java.lang.NullPointerException"); $key=pack("N*",...$k); if(!array_key_exists($key,$d->values)) throw new VMThrow("python.KeyError"); $this->log(["dict_delete",$d->id,$k]); unset($d->values[$key]); $this->elements--; $this->keyUnits-=count($k); }',
           '  function arrayNew($kind,$n) { if(gmp_cmp($n,0)<0) throw new VMThrow("java.lang.NegativeArraySizeException"); if(gmp_cmp($n,1000000)>0 || $this->elements+gmp_intval($n)>1000000 || $this->sequence>=10000) throw new RuntimeException("RESOURCE_LIMIT"); $n=gmp_intval($n); $value=$kind==="bool" ? false : (($kind==="i32" || $kind==="i64" || $kind==="bigint") ? gmp_init(0) : ($kind==="f64" ? new F64(str_repeat("\\0",8)) : ($kind==="dynamic" ? new Dynamic('+text(repr(Type('bool')))+',false) : null))); $a=new Arr(++$this->sequence,$kind,array_fill(0,$n,$value)); $this->arrays[spl_object_id($a)]=$a; $this->elements+=$n; $this->log(["array_new",$a->id,$n]); return $a; }',
           '  function arrayLength($a) { if($a===null) throw new VMThrow("java.lang.NullPointerException"); $this->log(["array_length",$a->id]); return count($a->values); }',
           '  function check($a,$i) { if($a===null) throw new VMThrow("java.lang.NullPointerException"); if(gmp_cmp($i,0)<0 || gmp_cmp($i,count($a->values))>=0) throw new VMThrow("java.lang.ArrayIndexOutOfBoundsException"); return gmp_intval($i); }',
           '  function arrayLoad($a,$i) { $j=$this->check($a,$i); $this->log(["array_load",$a->id,$j]); return $a->values[$j]; }',
           '  private function addressMint($base,$field,$offset,$kind) { $id=spl_object_id($base); if(isset($this->addressDead[$id])) throw new VMThrow("c.UndefinedBehavior"); if(count($this->addresses)>=10000) throw new RuntimeException("RESOURCE_LIMIT"); $p=new stdClass(); $this->addresses[spl_object_id($p)]=[$p,$base,$field,$offset,$this->addressEpoch[$id]??0,$kind]; return $p; }',
           '  private function addressCheck($p) { if($p===null) throw new VMThrow("c.UndefinedBehavior"); if(!is_object($p) || !isset($this->addresses[spl_object_id($p)]) || $this->addresses[spl_object_id($p)][0]!==$p) throw new InvalidArgumentException("invalid address"); $a=$this->addresses[spl_object_id($p)]; $id=spl_object_id($a[1]); if(isset($this->addressDead[$id]) || ($this->addressEpoch[$id]??0)!==$a[4]) throw new VMThrow("c.UndefinedBehavior"); $n=$a[2]===null ? count($a[1]->values) : 1; if($a[3]<0 || $a[3]>$n) throw new VMThrow("c.UndefinedBehavior"); return [$a,$n]; }',
           '  function addressArray($a,$i) { if($a===null) throw new VMThrow("c.UndefinedBehavior"); if(!isset($this->arrays[spl_object_id($a)]) || $this->arrays[spl_object_id($a)]!==$a) throw new InvalidArgumentException("foreign array"); $n=count($a->values); if(gmp_cmp($i,0)<0 || gmp_cmp($i,$n)>0) throw new VMThrow("c.UndefinedBehavior"); return $this->addressMint($a,null,gmp_intval($i),$a->kind); }',
           '  private function addressFieldKind($nominal,$field) { '+''.join('if($nominal==='+text(cid)+' && $field==='+text(name)+') return '+text(t.kind)+'; ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'throw new InvalidArgumentException("unsupported address field"); }',
           '  function addressIs($p,$kind) { if(!is_object($p)) return false; $a=$this->addresses[spl_object_id($p)]??null; return $a!==null && $a[0]===$p && $a[5]===$kind; }',
           '  function addressKnown($p) { return is_object($p) && isset($this->addresses[spl_object_id($p)]) && $this->addresses[spl_object_id($p)][0]===$p; }',
           '  private function addressValue($v,$kind) { if($kind==="bool" && is_bool($v)) return $v; if(($kind==="i32" || $kind==="i64") && $v instanceof GMP) { $bits=$kind==="i32"?32:64; if(gmp_cmp($v,gmp_neg(gmp_pow(2,$bits-1)))>=0 && gmp_cmp($v,gmp_pow(2,$bits-1))<0) return $v; } throw new InvalidArgumentException("invalid address value"); }',
           '  function addressField($o,$f) { if($o===null) throw new VMThrow("c.UndefinedBehavior"); if(!isset($this->objects[spl_object_id($o)]) || $this->objects[spl_object_id($o)]!==$o || !array_key_exists($f,$o->fields)) throw new InvalidArgumentException("invalid field"); return $this->addressMint($o,$f,0,$this->addressFieldKind($o->kind,$f)); }',
           '  function addressAdd($p,$d) { [$a,$n]=$this->addressCheck($p); if(gmp_cmp($d,-$a[3])<0 || gmp_cmp($d,$n-$a[3])>0) throw new VMThrow("c.UndefinedBehavior"); return $this->addressMint($a[1],$a[2],$a[3]+gmp_intval($d),$a[5]); }',
           '  function addressLoad($p) { [$a,$n]=$this->addressCheck($p); if($a[3]===$n) throw new VMThrow("c.UndefinedBehavior"); return $this->addressValue($a[2]===null ? $this->arrayLoad($a[1],gmp_init($a[3])) : $this->load($a[1],$a[2]),$a[5]); }',
           '  function addressStore($p,$v) { [$a,$n]=$this->addressCheck($p); if($a[3]===$n) throw new VMThrow("c.UndefinedBehavior"); $v=$this->addressValue($v,$a[5]); if($a[2]===null) $this->arrayStore($a[1],gmp_init($a[3]),$v); else $this->store($a[1],$a[2],$v); }',
           '  function addressCompare($p,$q,$op) { if($op==="eq" && ($p===null || $q===null)) return $p===$q; [$a,$na]=$this->addressCheck($p); [$b,$nb]=$this->addressCheck($q); if($a[1]!==$b[1] || $a[2]!==$b[2]) throw new VMThrow("c.UnsupportedPointerComparison"); return $op==="eq" ? $a[3]===$b[3] : ($op==="lt" ? $a[3]<$b[3] : gmp_init($a[3]-$b[3])); }',
           '  function invalidateAddress($p) { [$a,$n]=$this->addressCheck($p); $this->addressInvalidate($a[1]); }',
           '  function addressInvalidate($base) { $id=spl_object_id($base); if(($this->arrays[$id]??null)!==$base && ($this->objects[$id]??null)!==$base) throw new InvalidArgumentException("invalid address base"); $owner=$this->ownedRoots[$id]??null; if($owner!==null) { if($owner!==$id) throw new InvalidArgumentException("cannot invalidate owned subobject"); foreach($this->ownedGraphs[$id] as $child=>$_) $this->addressDead[$child]=true; } else $this->addressDead[$id]=true; }',
           '  function arrayAppend($a,$v) { if($a===null) throw new VMThrow("java.lang.NullPointerException"); if(count($a->values)>=1000000 || $this->elements>=1000000) throw new RuntimeException("RESOURCE_LIMIT"); $this->log(["array_append",$a->id,count($a->values)]); $a->values[]=$v; $this->elements++; $id=spl_object_id($a); $this->addressEpoch[$id]=($this->addressEpoch[$id]??0)+1; }',
           '  function arrayPop($a) { if($a===null) throw new VMThrow("java.lang.NullPointerException"); $n=count($a->values); if($n===0) throw new VMThrow("java.lang.ArrayIndexOutOfBoundsException"); $this->log(["array_pop",$a->id,$n-1]); array_pop($a->values); $this->elements--; $id=spl_object_id($a); $this->addressEpoch[$id]=($this->addressEpoch[$id]??0)+1; }',
           '  function arrayStore($a,$i,$v) { $j=$this->check($a,$i); $this->log(["array_store",$a->id,$j]); $a->values[$j]=$v; }', '}',
           'function _text($s) { if($s===null) throw new VMThrow("java.lang.NullPointerException"); return $s; }',
           'function _concat($a,$b) { if(count($a)+count($b)>1000000) throw new RuntimeException("RESOURCE_LIMIT"); return array_merge($a,$b); }',
           'function _char_at($s,$i) { $s=_text($s); if(gmp_cmp($i,0)<0 || gmp_cmp($i,count($s))>=0) throw new VMThrow("java.lang.StringIndexOutOfBoundsException"); return $s[gmp_intval($i)]; }',
           'function _width($s,$i) { return $s[$i]>=0xd800 && $s[$i]<=0xdbff && $i+1<count($s) && $s[$i+1]>=0xdc00 && $s[$i+1]<=0xdfff ? 2 : 1; }',
           'function _cp_length($s) { $s=_text($s); $n=0; for($i=0;$i<count($s);$n++) $i+=_width($s,$i); return $n; }',
           'function _cp_at($s,$index) { $s=_text($s); $n=0; for($i=0;$i<count($s);$n++) { $w=_width($s,$i); if(gmp_cmp($index,$n)===0) return array_slice($s,$i,$w); $i+=$w; } throw new VMThrow("java.lang.StringIndexOutOfBoundsException"); }',
           'function _unicode_at($s,$index) { if(gmp_cmp($index,0)<0) $index=gmp_add($index,count($s)); if(gmp_cmp($index,0)<0 || gmp_cmp($index,count($s))>=0) throw new VMThrow("python.IndexError"); return [$s[gmp_intval($index)]]; }',
           'function _matches($t,$c) { $p=["javascript.TypeError"=>"javascript.Error", "java.lang.ArithmeticException"=>"java.lang.RuntimeException", "java.lang.NullPointerException"=>"java.lang.RuntimeException", "java.lang.NegativeArraySizeException"=>"java.lang.RuntimeException", "java.lang.ArrayIndexOutOfBoundsException"=>"java.lang.IndexOutOfBoundsException", "java.lang.StringIndexOutOfBoundsException"=>"java.lang.IndexOutOfBoundsException", "java.lang.IndexOutOfBoundsException"=>"java.lang.RuntimeException", "java.lang.RuntimeException"=>"java.lang.Exception", "java.lang.Exception"=>"java.lang.Throwable"]; while($t!==null) { if($t===$c) return true; $t=$p[$t]??null; } return false; }',
           'function _big($x): GMP { if(!($x instanceof GMP) || strlen(gmp_strval(gmp_abs($x)))>4096) throw new RuntimeException("RESOURCE_LIMIT"); return $x; }',
           'function _big_index(GMP $i): GMP { if(gmp_cmp($i,-2147483648)<0 || gmp_cmp($i,2147483647)>0) throw new VMThrow("python.IndexError"); return $i; }',
           'function _big_div(GMP $a,GMP $b,string $kind): GMP { if(gmp_cmp($b,0)===0) throw new VMThrow("python.ZeroDivisionError"); $q=gmp_div_q($a,$b,GMP_ROUND_MINUSINF); return _big($kind==="floorDiv" ? $q : gmp_sub($a,gmp_mul($b,$q))); }',
           'function _wrap(GMP $x,int $bits): GMP { $m=gmp_pow(2,$bits); $h=gmp_pow(2,$bits-1); return gmp_sub(gmp_mod(gmp_add($x,$h),$m),$h); }',
           'function _div(GMP $a,GMP $b,int $bits): GMP { if(gmp_cmp($b,0)===0) throw new VMThrow("java.lang.ArithmeticException"); return _wrap(gmp_div_q($a,$b,GMP_ROUND_ZERO),$bits); }']
    if effect_manifest is not None:
        lines.append('function _effect_value($x,$kind) { if($kind==="bool") { if(!is_bool($x)) throw new InvalidArgumentException("invalid effect result"); } elseif($kind==="bytes") { if(!is_array($x) || !array_is_list($x) || count($x)>1000000) throw new InvalidArgumentException("invalid effect result"); foreach($x as $v) if(!is_int($v) || $v<0 || $v>255) throw new InvalidArgumentException("invalid effect result"); } else { $bits=$kind==="i32" ? 32 : 64; if(!($x instanceof GMP) || gmp_cmp($x,gmp_neg(gmp_pow(2,$bits-1)))<0 || gmp_cmp($x,gmp_pow(2,$bits-1))>=0) throw new InvalidArgumentException("invalid effect result"); } return $x; }')
        lines.append('function _bind_effects($artifacts,$adapters,$permissions) { if(!is_array($artifacts) || !is_array($adapters) || !is_array($permissions) || count($artifacts)!='+str(len(effect_manifest['effects']))+' || count($adapters)!='+str(len(effect_manifest['effects']))+') throw new InvalidArgumentException("invalid effect bindings"); $out=[];')
        for effect in effect_manifest['effects']:
            symbol=text(effect['symbol']);permission=text(effect['permission']);digest=text(effect['artifactSha256'])
            lines.append('  if(!in_array('+permission+', $permissions,true)) throw new InvalidArgumentException("effect permission denied"); if(!isset($artifacts['+symbol+']) || !is_string($artifacts['+symbol+']) || hash("sha256",$artifacts['+symbol+'])!=='+digest+') throw new InvalidArgumentException("adapter integrity failure"); if(!isset($adapters['+symbol+']) || !is_callable($adapters['+symbol+'])) throw new InvalidArgumentException("invalid adapter"); $out['+symbol+']=$adapters['+symbol+'];')
        lines.extend(['  return $out;', '}'])
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        lines.extend(['class ArrayHandle { public Heap $owner; public Arr $value; function __construct($owner,$value) { $this->owner=$owner; $this->value=$value; } }', 'class AddressHandle { public Heap $owner; public object $value; function __construct($owner,$value) { $this->owner=$owner; $this->value=$value; } }', 'class ObjectHandle { public Heap $owner; public Obj $value; function __construct($owner,$value) { $this->owner=$owner; $this->value=$value; } }', 'class DictionaryHandle { public Heap $owner; public PDict $value; function __construct($owner,$value) { $this->owner=$owner; $this->value=$value; } }', 'class Project { public Heap $heap; public string $contract; }', 'function _global_check($heap,$name,$value) {'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False);lines.append('  if($name==='+name+') {')
            if nullable: lines.append('    if($value===null) return null;')
            if kind=='dynamic':
                lines.append('    if(!($value instanceof Dynamic)) throw new InvalidArgumentException("invalid dynamic global"); $tag=$value->tag(); $v=$value->value();')
                if declaration.get('constraint')=='js-object-or-nullish': lines.append('    if(!in_array($tag,['+', '.join(text(repr(Type(k))) for k in ('jsobject','jsnull','jsundefined'))+'],true)) throw new InvalidArgumentException("JavaScript object global constraint");')
                lines.append('    if($tag==='+text(repr(Type('jsnull')))+' || $tag==='+text(repr(Type('jsundefined')))+') { if($v!==null) throw new InvalidArgumentException(); return new Dynamic($tag,null); }')
                lines.append('    if($tag==='+text(repr(Type('jsobject')))+' || $tag==='+text(repr(Type('jsfunction')))+') { $heap->jsKind($value); return new Dynamic($tag,$v); }')
                lines.append('    if($tag==='+text(repr(Type('bool')))+' && is_bool($v) || $tag==='+text(repr(Type('f64')))+' && $v instanceof F64) return new Dynamic($tag,$v);')
                for k,bits in [('i32',32),('i64',64)]:
                    lines.append('    if($tag==='+text(repr(Type(k)))+' && $v instanceof GMP && gmp_cmp($v,gmp_neg(gmp_pow(2,'+str(bits-1)+')))>=0 && gmp_cmp($v,gmp_pow(2,'+str(bits-1)+'))<0) return new Dynamic($tag,$v);')
                lines.append('    if($tag==='+text(repr(Type('text')))+' && is_array($v) && array_is_list($v) && count($v)<=1000000) { foreach($v as $unit) if(!is_int($unit) || $unit<0 || $unit>65535) throw new InvalidArgumentException("invalid dynamic text"); return new Dynamic($tag,$v); }')
                lines.append('    throw new InvalidArgumentException("unsupported dynamic global");')
            elif kind=='f64': lines.append('    if(!($value instanceof F64)) throw new InvalidArgumentException("invalid global"); return $value;')
            elif kind=='bigint': lines.append('    return _big($value);')
            elif kind=='bool': lines.append('    if(!is_bool($value)) throw new InvalidArgumentException("invalid global"); return $value;')
            elif kind in ('i32','i64'):
                bits=32 if kind=='i32' else 64;lines.append('    if(!($value instanceof GMP) || gmp_cmp($value,gmp_neg(gmp_pow(2,'+str(bits-1)+')))<0 || gmp_cmp($value,gmp_pow(2,'+str(bits-1)+'))>=0) throw new InvalidArgumentException("invalid global"); return $value;')
            else:
                upper=255 if kind=='bytes' else 65535 if kind=='text' else 1114111;lines.append('    if(!is_array($value) || !array_is_list($value) || count($value)>1000000) throw new InvalidArgumentException("invalid global"); foreach($value as $x) if(!is_int($x) || $x<0 || $x>'+str(upper)+') throw new InvalidArgumentException("invalid global"); return $value;')
            lines.append('  }')
        lines.extend(['  throw new InvalidArgumentException("unknown global");','}', 'function newProject($initial) { if(!is_array($initial) || count($initial)!='+str(len(global_manifest['globals']))+') throw new InvalidArgumentException("invalid globals"); $h=new Heap();'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);lines.append('  if(!array_key_exists('+name+',$initial)) throw new InvalidArgumentException("missing global"); $h->globalInit('+name+',$initial['+name+']);')
        lines.extend(['  $p=new Project(); $p->heap=$h; $p->contract='+text(contract)+'; return $p;','}', 'function _global_read($h,$name) { return $h->globalRead($name); }', 'function _global_write($h,$name,$value) { $h->globalWrite($name,$value); }'])
    if has_state or has_cfg_jump: lines.insert(2,'class _StateCell { public $value; function __construct($value) { $this->value=$value; } }')
    if has_cfg_jump: lines.insert(2,'class _CfgJump extends Exception { public string $target; public array $args; function __construct($target,$args) { $this->target=$target; $this->args=$args; } }')
    for fn in functions.values():
        for p in fn['params']: check(p['type'])
        check(fn['returns']);lines.append('function _f'+fn['id']+'($_heap'+''.join(', '+v(p['id']) for p in fn['params'])+') {');lines.extend(lower(fn['body'],{p['id']:p['type'] for p in fn['params']},'  '));lines.append('  return null;');lines.append('}')
    args=['$_in'+str(i) for i in range(len(inputs))]
    lines.append('function _execute($_heap'+''.join(', '+a for a in args)+') {');lines.extend(lower(instructions,{},'  '));lines.extend(['  return null;', '}'])
    run_args=args+(['$project'] if global_manifest is not None else [])+(['$effectArtifacts','$effectAdapters','$effectPermissions'] if effect_manifest is not None else [])
    lines.append('function run('+', '.join(run_args)+') {')
    for i,op in enumerate(inputs):
        t=op['type'];check(t);a=args[i]
        if t.kind in ('ref','dict','array','address'): continue
        if t.kind in ('text','unicode','bytes'):
            upper='65535' if t.kind=='text' else '255' if t.kind=='bytes' else '1114111';condition='!is_array('+a+') || !array_is_list('+a+') || count('+a+')>1000000'
            if t.nullable: condition=a+' !== null && ('+condition+')'
            lines.append('  if ('+condition+') throw new InvalidArgumentException("invalid input");')
            lines.append('  if ('+a+' !== null) foreach ('+a+' as $point) if (!is_int($point) || $point<0 || $point>'+upper+') throw new InvalidArgumentException("invalid input");')
            continue
        if t.kind=='bigint':
            lines.append('  _big('+a+');');continue
        if t.kind=='f64':
            lines.append('  if (!('+a+' instanceof F64)) throw new InvalidArgumentException("invalid input");');continue
        if t.kind=='bool': condition='!is_bool('+a+')'
        else:
            bits=int(t.kind[1:]);condition='!('+a+' instanceof GMP) || gmp_cmp('+a+", gmp_init('"+str(-(1<<(bits-1)))+"',10))<0 || gmp_cmp("+a+", gmp_init('"+str(1<<(bits-1))+"',10))>=0"
        lines.append('  if ('+condition+') throw new InvalidArgumentException("invalid input");')
    if global_manifest is not None: lines.append('  if(!($project instanceof Project) || $project->contract!=='+text(contract)+') throw new InvalidArgumentException("invalid project"); $_heap=$project->heap; $eventStart=count($_heap->events);')
    else: lines.append('  $_heap=new Heap();')
    for i,op in enumerate(inputs):
        t=op['type'];arg=args[i]
        if t.kind=='ref':
            allowed=[cid for cid in classes if t.nominal in classes.mro[cid]]
            lines.append(('  if('+arg+'!==null) { ' if t.nullable else '  ')+ 'if(!('+arg+' instanceof ObjectHandle) || '+arg+'->owner!==$_heap || ($_heap->objects[spl_object_id('+arg+'->value)] ?? null)!=='+arg+'->value || !in_array('+arg+'->value->kind,['+', '.join(text(cid) for cid in allowed)+'],true)) throw new InvalidArgumentException("invalid object handle"); '+arg+'='+arg+'->value;'+(' }' if t.nullable else ''))
        elif t.kind=='dict':
            lines.append(('  if('+arg+'!==null) { ' if t.nullable else '  ')+ 'if(!('+arg+' instanceof DictionaryHandle) || '+arg+'->owner!==$_heap || ($_heap->dictionaries[spl_object_id('+arg+'->value)] ?? null)!=='+arg+'->value || '+arg+'->value->kind!=='+text(dict_kind(t.element))+') throw new InvalidArgumentException("invalid dictionary handle"); '+arg+'='+arg+'->value;'+(' }' if t.nullable else ''))
    for i,op in enumerate(inputs):
        if op['type'].kind=='array':
            arg=args[i];lines.append(('  if('+arg+'!==null) { ' if op['type'].nullable else '  ')+ 'if(!('+arg+' instanceof ArrayHandle) || '+arg+'->owner!==$_heap || ($_heap->arrays[spl_object_id('+arg+'->value)] ?? null)!=='+arg+'->value || '+arg+'->value->kind!=='+text(op['type'].element.kind)+') throw new InvalidArgumentException("invalid array handle"); '+arg+'='+arg+'->value;'+(' }' if op['type'].nullable else ''))
    for i,op in enumerate(inputs):
        if op['type'].kind=='address':
            arg=args[i];lines.append(('  if('+arg+'!==null) { ' if op['type'].nullable else '  ')+ 'if(!('+arg+' instanceof AddressHandle) || '+arg+'->owner!==$_heap || !$_heap->addressIs('+arg+'->value,'+text(op['type'].element.kind)+')) throw new InvalidArgumentException("invalid address handle"); '+arg+'='+arg+'->value;'+(' }' if op['type'].nullable else ''))
    if effect_manifest is not None: lines.append('  $previousEffects=$_heap->effects; $_heap->effects=_bind_effects($effectArtifacts,$effectAdapters,$effectPermissions);')
    if _owned_aggregate:
        roots=[args[i] for i,op in enumerate(inputs) if op['type'].kind=='ref' and op['type'].nullable]
        lines.append('  $_heap->claimOwned(['+', '.join(roots)+']);')
    if global_manifest is not None: lines.append('  $previousGraph=$_heap->callbackGraph; $_heap->callbackGraph='+text(graph_id)+';')
    lines.extend([ '  try { $value=_execute($_heap'+''.join(', '+a for a in args)+'); '+('$value=$value instanceof Obj ? new ObjectHandle($_heap,$value) : ($value instanceof PDict ? new DictionaryHandle($_heap,$value) : ($value instanceof Arr ? new ArrayHandle($_heap,$value) : ($_heap->addressKnown($value) ? new AddressHandle($_heap,$value) : $value))); ' if global_manifest is not None else '')+'return ["kind"=>"return","value"=>$value,"events"=>$_heap->events]; }','  catch (VMThrow $e) { return ["kind"=>"throw","value"=>($e->payload ?? $e->kind),"events"=>$_heap->events]; }', ('  finally { '+('$_heap->callbackGraph=$previousGraph; ' if global_manifest is not None else '')+('$_heap->effects=$previousEffects; ' if effect_manifest is not None else '')+'}' if global_manifest is not None or effect_manifest is not None else ''),'}'])
    if global_manifest is not None: lines=[line.replace('$_heap->events]', 'array_slice($_heap->events,$eventStart)]') for line in lines]
    return '\n'.join(lines)+'\n'
