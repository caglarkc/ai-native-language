"""Experimental Swift lowering for P/0.2 functions and regions."""
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_swift(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','Swift shared global type')
    import json
    has_bigint='"bigint"' in json.dumps(program,sort_keys=True) or global_manifest is not None and any(x['type']['kind']=='bigint' for x in global_manifest['globals'])
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','Swift address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','Swift array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs=[op for op in instructions if op['op']=='input']
    names={'bool':'Bool','i32':'Int32','i64':'Int64','text':'[UInt16]?','unicode':'[Int32]?','bytes':'[UInt8]','bigint':'BigInt','f64':'UInt64','ref':'Obj?','array':'Arr?','dict':'Dict?','address':'Addr?','dynamic':'Dynamic','exception':'PException','unit':'Void','jsobject':'JSObj','jsiterator':'JSIter'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','Swift 0.2 type')
        return names[t.kind]
    def v(key): return '_v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind
    def text(value): return 'String(decoding: ['+', '.join(str(x) for x in value.encode('utf-8'))+'], as: UTF8.self)'
    def variant(t): return {'bool':'bool','i32':'i32','i64':'i64','text':'text','unicode':'unicode','bytes':'bytes','bigint':'bigint','f64':'f64','ref':'ref','array':'array','dict':'dict','address':'address','dynamic':'dynamic','exception':'exception','jsobject':'jsobject','jsiterator':'jsiterator'}[t.kind]
    def terminal(region):
        if not region: return False
        op=region[-1]
        if op['op'] in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard'): return terminal(op['body'])
        if op['op']=='cfgUnit': return cfg_terminates(op,terminal)
        if op['op']=='try' and has_cfg_jump:
            handlers=op['handlers'].values() if isinstance(op['handlers'],dict) else (h['body'] for h in op['handlers'])
            return terminal(op['finally']) or terminal(op['body']) and all(terminal(body) for body in handlers)
        return op['op'] in ('return','returnUnit','throw','throwValue','cfgJump') or op['op']=='if' and terminal(op['then']) and terminal(op['else'])
    def contains_return(region):
        for op in region:
            k=op['op']
            if k in ('return','returnUnit'): return True
            if k in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard') and contains_return(op['body']): return True
            if k=='if' and (contains_return(op['then']) or contains_return(op['else'])): return True
            if k=='loop' and (contains_return(op['condition']) or contains_return(op['body'])): return True
            if k in ('cfg','cfgUnit') and any(contains_return(b['body']) for b in op['blocks']): return True
            if k=='try':
                handlers=op['handlers'].values() if isinstance(op['handlers'],dict) else (h['body'] for h in op['handlers'])
                if contains_return(op['body']) or contains_return(op['finally']) or any(contains_return(h) for h in handlers): return True
        return False
    pending=[instructions];has_cfg_jump=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard') or item.get('op')=='try' and contains_return([item]): has_cfg_jump=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False,required=False,in_try=False):
        nonlocal sequence
        out=[]
        for index,op in enumerate(region):
            kind=op['op']
            if kind in ('function','input'):
                if not top: fail('UNSUPPORTED_FEATURE','Swift 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Swift 0.2 nonterminal return')
                if kind=='return':
                    value=v(op['value']);t=scope[op['value']]
                    if top: value=('Value.' if in_try else '.')+variant(t)+'('+value+')'
                else: value=('Value.unit' if in_try else '.unit') if top else '()'
                out.append(indent+('throw _ReturnSignal(value: '+value+')' if in_try else 'return '+value));continue
            if kind=='stateScope':
                out.append(indent+'do {')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'  var _s'+slot['id']+': '+typename(slot['type'])+' = '+v(slot['initial']))
                out.extend(lower(op['body'],dict(scope),indent+'  ',top=top,in_try=in_try));out.append(indent+'}');continue
            if kind=='stateGet':
                t=slot_types[op['slot']];scope[op['id']]=t;out.append(indent+'let '+v(op['id'])+': '+typename(t)+' = _s'+op['slot']);continue
            if kind=='stateSet':
                out.append(indent+'_s'+op['slot']+' = '+v(op['value']));continue
            if kind=='cfgJump':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Swift nonterminal CFG jump')
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['_StateRef(get: { _s'+refs[i]+' as Any }) as Any' if i in refs else v(x)+' as Any' for i,x in enumerate(op['args'])]
                out.append(indent+'throw _CfgJump(target: '+text(op['target'])+', args: ['+', '.join(args)+'])');continue
            if kind=='throwValue':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Swift nonterminal throw')
                out.append(indent+'throw VMError.object('+v(op['value'])+')');continue
            if kind=='throw':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Swift 0.2 nonterminal throw')
                out.append(indent+'throw VMError.thrown('+text(op['type'])+')');continue
            if kind=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);pending='_iteratorPending'+uid;out.append(indent+'var '+pending+': Error? = nil');out.append(indent+'do {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top,in_try=True));out.append(indent+'} catch { '+pending+' = error }');out.append(indent+'if let _iteratorError'+uid+' = '+pending+' {');out.append(indent+'  if let _iteratorJump'+uid+' = _iteratorError'+uid+' as? _CfgJump, _iteratorJump'+uid+'.target == '+text(op['continueTarget'])+' { throw _iteratorError'+uid+' }');out.append(indent+'  if _iteratorError'+uid+' is _CfgJump || _iteratorError'+uid+' is _ReturnSignal {');out.append(indent+'    if try !_heap.jsIteratorDone('+iterator+') { try _heap.jsIteratorClose('+iterator+') }');out.append(indent+'  } else if let _languageError'+uid+' = _iteratorError'+uid+' as? VMError {');out.append(indent+'    if case .unsupported = _languageError'+uid+' { throw _languageError'+uid+' }');out.append(indent+'    do { if try !_heap.jsIteratorDone('+iterator+') { try _heap.jsIteratorClose('+iterator+') } } catch let _closeError as VMError { if case .unsupported = _closeError { throw _closeError } }');out.append(indent+'  }');out.append(indent+'  throw _iteratorError'+uid);out.append(indent+'}');continue
            if kind=='jsIteratorGuardThrow':
                out.append(indent+'do {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top,in_try=in_try));out.append(indent+'} catch let _iteratorError as VMError {');out.append(indent+'  if case .unsupported = _iteratorError { throw _iteratorError }');out.append(indent+'  do { if try !_heap.jsIteratorDone('+v(op['iterator'])+') { try _heap.jsIteratorClose('+v(op['iterator'])+') } } catch let _closeError as VMError { if case .unsupported = _closeError { throw _closeError } }');out.append(indent+'  throw _iteratorError');out.append(indent+'}');continue
            if kind=='try':
                if not has_cfg_jump:
                    if contains_return([op]): fail('UNSUPPORTED_FEATURE','Swift return in try region')
                    sequence+=1;uid=str(sequence)
                    out.append(indent+'var _pending'+uid+': VMError? = nil')
                    out.append(indent+'do {');out.extend(lower(op['body'],dict(scope),indent+'    ',top=top,in_try=in_try));out.append(indent+'} catch let e as VMError { _pending'+uid+' = e }')
                    handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                    if handlers:
                        out.append(indent+'if let error=_pending'+uid+' {')
                        for i,(name,body,poly,bind) in enumerate(handlers):
                            test='_matchesError(error, '+text(name)+')' if poly else '_isExactError(error, '+text(name)+')'
                            out.append(indent+'    '+('if' if i==0 else 'else if')+' '+test+' {');local=dict(scope)
                            if bind is not None:
                                out.append(indent+'        guard case let .object('+v(bind)+') = error else { fatalError("exception payload unavailable") }');local[bind]=Type('exception')
                            out.append(indent+'        _pending'+uid+' = nil');out.append(indent+'        do {');out.extend(lower(body,local,indent+'            ',top=top,in_try=in_try));out.append(indent+'        } catch let e as VMError { _pending'+uid+' = e }');out.append(indent+'    }')
                        out.append(indent+'}')
                    if op['finally']:
                        out.append(indent+'do {');out.extend(lower(op['finally'],dict(scope),indent+'    ',top=top,in_try=in_try));out.append(indent+'} catch let e as VMError { _pending'+uid+' = e }')
                    out.append(indent+'if let error=_pending'+uid+' { throw error }');continue
                sequence+=1;uid=str(sequence)
                out.append(indent+'var _pending'+uid+': Error? = nil')
                out.append(indent+'do {');out.extend(lower(op['body'],dict(scope),indent+'    ',top=top,in_try=True));out.append(indent+'} catch { _pending'+uid+' = error }')
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                if handlers:
                    out.append(indent+'if let error = _pending'+uid+' as? VMError {')
                    for i,(name,body,poly,bind) in enumerate(handlers):
                        test='_matchesError(error, '+text(name)+')' if poly else '_isExactError(error, '+text(name)+')'
                        out.append(indent+'    '+('if' if i==0 else 'else if')+' '+test+' {');local=dict(scope)
                        if bind is not None:
                            out.append(indent+'        guard case let .object('+v(bind)+') = error else { fatalError("exception payload unavailable") }');local[bind]=Type('exception')
                        out.append(indent+'        _pending'+uid+' = nil');out.append(indent+'        do {');out.extend(lower(body,local,indent+'            ',top=top,in_try=True));out.append(indent+'        } catch { _pending'+uid+' = error }');out.append(indent+'    }')
                    out.append(indent+'}')
                if op['finally']:
                    out.append(indent+'do {');out.extend(lower(op['finally'],dict(scope),indent+'    ',top=top,in_try=True));out.append(indent+'} catch { _pending'+uid+' = error }')
                out.append(indent+'if let error = _pending'+uid+' { throw error }');continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Swift 0.2 unreachable continuation')
                out.append(indent+'if '+v(op['condition'])+' {');out.extend(lower(op['then'],dict(scope),indent+'    ',top=top,in_try=in_try));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'    ',top=top,in_try=in_try));out.append(indent+'}');continue
            if kind=='loop':
                sequence+=1;uid=str(sequence);local=dict(scope)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+'var '+v(item['id'])+': '+typename(t)+' = '+v(item['initial']))
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Swift 0.2 unconditional loop condition completion')
                out.append(indent+'while true {');out.extend(lower(op['condition'],local,indent+'    ',top=top,in_try=in_try));out.append(indent+'    if !'+v(op['test'])+' { break }')
                inner=dict(local);out.extend(lower(op['body'],inner,indent+'    ',top=top,in_try=in_try))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'    let _next'+uid+'_'+str(i)+' = '+v(value))
                    for i,item in enumerate(op['state']): out.append(indent+'    '+v(item['id'])+' = _next'+uid+'_'+str(i))
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+'let '+v(item['result'])+': '+typename(t)+' = '+v(item['id']))
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']) and not (kind=='cfgUnit' and index==len(region)-1 and terminal([op])): fail('UNSUPPORTED_FEATURE','Swift CFG without normal exit')
                for block in op['blocks']:
                    for p in block['params']:
                        typ=typename(p['type']);decl=typ+'!' if p['type'].kind in ('jsobject','jsiterator','dynamic') else typ;out.append(indent+'var '+v(p['id'])+': '+decl+' = '+('false' if typ=='Bool' else '0' if typ in ('Int32','Int64') else 'nil'))
                if kind=='cfg':
                    typ=typename(op['type']);decl=typ+'!' if op['type'].kind in ('jsobject','jsiterator','dynamic') else typ;out.append(indent+'var '+v(op['id'])+': '+decl+' = '+('false' if typ=='Bool' else '0' if typ in ('Int32','Int64') else 'nil'))
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(p,arg) in enumerate(zip(params,args)): lines.append(level+'let _edge'+uid+'_'+str(i)+' = '+v(arg))
                    for i,p in enumerate(params): lines.append(level+v(p['id'])+' = _edge'+uid+'_'+str(i))
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target]),level+'continue cfg'+uid]);return lines
                for p,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(p['id'])+' = '+v(arg))
                out.extend([indent+'var _pc'+uid+' = '+str(numbers[op['entry']]),indent+'cfg'+uid+': while true {'])
                if has_cfg_jump: out.append(indent+'    do {')
                switch_indent=indent+('        ' if has_cfg_jump else '    ')
                out.append(switch_indent+'switch _pc'+uid+' {')
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(switch_indent+'case '+str(numbers[block['id']])+':');out.extend(lower(block['body'],local,switch_indent+'    ',top=top,in_try=in_try));term=block['term'];level=switch_indent+'    '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value']),level+'break cfg'+uid])
                    elif term['kind']=='yieldUnit': out.append(level+'break cfg'+uid)
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if '+v(term['condition'])+' {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'    '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'    '));out.append(level+'}')
                out.extend([switch_indent+'default: fatalError("invalid CFG program counter")',switch_indent+'}'])
                if has_cfg_jump:
                    out.append(indent+'    } catch let _jump'+uid+' as _CfgJump {')
                    out.append(indent+'        switch _jump'+uid+'.target {')
                    for index,block in enumerate(op['blocks']):
                        level=indent+'        ';out.append(level+'case '+text(block['id'])+':')
                        for i,param in enumerate(block['params']): out.append(level+'    '+v(param['id'])+' = _resolveSlot(_jump'+uid+'.args['+str(i)+']) as! '+typename(param['type']))
                        out.append(level+'    _pc'+uid+' = '+str(index))
                    out.extend([indent+'        default: throw _jump'+uid,indent+'        }',indent+'    }'])
                out.append(indent+'}')
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];typename(t);sequence+=1;uid=str(sequence)
                out.append(indent+'let _class'+uid+' = try _heap.objectClass('+v(op['receiver'])+')');out.append(indent+'let '+v(op['id'])+': '+typename(t))
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=''.join(', '+v(x) for x in [op['receiver']]+op['args']);out.append(indent+('if' if i==0 else 'else if')+' _class'+uid+' == '+text(nominal)+' { '+v(op['id'])+' = try _f'+callee+'(_heap'+args+(', _state' if global_manifest is not None else '')+') }')
                out.append(indent+'else { fatalError("invalid virtual target") }');scope[op['id']]=t;continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expression='_as_'+t.kind+'(try _state.read('+text(op['name'])+'))'
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];out.append(indent+'try _state.write('+text(op['name'])+', .'+variant(t)+'('+v(op['value'])+'))');continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];args=['.'+variant(param)+'('+v(arg)+')' for arg,param in zip(op['args'],op['params'])]
                expression='_as_'+t.kind+'(try _checkedEffectValue(_heap.effects['+text(op['symbol'])+']!(['+', '.join(args)+']), '+text(t.kind)+'))'
            elif kind=='const':
                t=op['type'];typename(t);value=op['value'];expression='BigInt('+text(str(value))+')!' if t.kind=='bigint' else 'nil' if t.kind in ('text','unicode','ref','array','address') else ('true' if value else 'false') if t.kind=='bool' else ('Int64.min' if value==-(1<<63) else str(value)) if t.kind=='i64' else ('Int32.min' if value==-(1<<31) else str(value))
            elif kind=='text': t=Type('text');expression='['+', '.join(str(x) for x in op['units'])+']'
            elif kind=='f64': t=Type('f64');expression='UInt64(0x'+op['bits']+')'
            elif kind=='f64Neg': t=Type('f64');expression=v(op['value'])+' ^ (UInt64(1) << 63)'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expression=('try _f64Compare' if t.kind=='bool' else 'try _f64Op')+'('+v(op['left'])+', '+v(op['right'])+', '+text(kind)+')'
            elif kind=='bigintToIndex': t=Type('i32');expression='try _bigIndex('+v(op['value'])+')'
            elif kind=='i64ToI32': t=Type('i32');expression='Int32(truncatingIfNeeded: '+v(op['value'])+')'
            elif kind=='i32ToI64': t=Type('i64');expression='Int64('+v(op['value'])+')'
            elif kind=='i32ToBigint': t=Type('bigint');expression='BigInt('+v(op['value'])+')'
            elif kind=='unicodeAtBig': t=Type('unicode');expression='try _unicodeAtBig('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='bytes': t=Type('bytes');expression='['+', '.join(str(x) for x in op['units'])+']'
            elif kind=='bytesConcat': t=Type('bytes');expression='_bytesConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='bytesLength': t=Type('i32');expression='Int32('+v(op['text'])+'.count)'
            elif kind=='bytesToUnicode': t=Type('unicode');expression=v(op['text'])+'.map { Int32($0) }'
            elif kind=='unicode': t=Type('unicode');expression='['+', '.join(str(x) for x in op['points'])+']'
            elif kind=='concat': t=Type('text');expression='try _concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');expression='Int32(try _text('+v(op['text'])+').count)'
            elif kind=='charAt': t=Type('i32');expression='try _charAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textUnitAt': t=Type('text');expression='[UInt16(try _charAt('+v(op['text'])+', '+v(op['index'])+'))]'
            elif kind=='codePointLength': t=Type('i32');expression='try _codePointLength('+v(op['text'])+')'
            elif kind=='codePointAt': t=Type('text');expression='try _codePointAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textOrElse': t=Type('text');expression='('+v(op['text'])+' ?? '+v(op['fallback'])+'!)'
            elif kind=='textEquals': t=Type('bool');expression='try _text('+v(op['left'])+') == '+v(op['right'])
            elif kind=='unicodeConcat': t=Type('unicode');expression='try _unicodeConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='unicodeLength': t=Type('i32');expression='Int32('+v(op['text'])+'!.count)'
            elif kind=='unicodeAt': t=Type('unicode');expression='try _unicodeAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='unicodeEquals': t=Type('bool');expression=v(op['left'])+' == '+v(op['right'])
            elif kind=='exceptionNew': t=Type('exception');expression='PException(type:'+text(op['name'])+', ancestors:['+', '.join(text(x) for x in op['ancestors'])+'], message:'+v(op['message'])+'!)'
            elif kind=='exceptionMessage': t=Type('unicode');expression=v(op['value'])+'.message'
            elif kind=='exceptionIs': t=Type('bool');expression='_matchesException('+v(op['value'])+', '+text(op['name'])+')'
            elif kind=='dynamicBox': t=Type('dynamic');expression='Dynamic('+text(repr(scope[op['value']]))+', .'+variant(scope[op['value']])+'('+v(op['value'])+'))'
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');expression='Dynamic('+text(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+', .'+('jsundefined' if kind=='jsUndefined' else 'jsnull')+')'
            elif kind=='jsFunctionNew':
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_functionCapture'+str(sequence)+'_'+str(i);out.append(indent+'let '+name+' = '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+['_args['+str(i)+']' for i in range(op['arity'])]+names+(['_state'] if global_manifest is not None else []))
                t=Type('dynamic');expression='try _heap.jsFunctionNew('+str(op['arity'])+', { [weak _heap'+(', weak _state' if global_manifest is not None else '')+'] _receiver,_args in guard let _heap=_heap else { throw VMError.unsupported("expired heap") }; '+('guard let _state=_state else { throw VMError.unsupported("expired project") }; try _heap.requireCallbackGraph('+text(graph_id)+'); ' if global_manifest is not None else '')+' return try _f'+op['callee']+'('+args+') }, '+str(len(names))+')'
            elif kind=='jsSymbolNew': t=Type('dynamic');expression='try _heap.jsSymbolNew('+v(op['description'])+')'
            elif kind=='jsSymbolIterator': t=Type('dynamic');expression='try _heap.jsSymbolIterator()'
            elif kind=='jsToPropertyKeyValue': t=Type('dynamic');expression='try _heap.jsToPropertyKeyValue('+v(op['value'])+')'
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'jsObjectGetSymbol','jsObjectHasSymbol':'jsObjectHasSymbol','jsObjectHasOwnSymbol':'jsObjectHasSymbol','jsObjectDeleteSymbol':'jsObjectDeleteSymbol'}[kind];expression='try _heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnSymbol' else ', false' if kind=='jsObjectHasSymbol' else '')+')'
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'jsObjectGetProperty','jsObjectHasProperty':'jsObjectHasProperty','jsObjectHasOwnProperty':'jsObjectHasProperty','jsObjectDeleteProperty':'jsObjectDeleteProperty'}[kind];expression='try _heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnProperty' else ', false' if kind=='jsObjectHasProperty' else '')+')'
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                out.append(indent+'try _heap.jsObjectSetProperty('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefinePropertyData' else ', false')+')');continue
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                out.append(indent+'try _heap.jsObjectSetSymbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefineSymbolData' else ', false')+')');continue
            elif kind in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expression='try _heap.'+('jsCallBuiltin' if kind=='jsCallBuiltin' else 'jsCall')+'('+v(op['function'])+', '+v(op['receiver'])+', ['+', '.join(v(x) for x in op['args'])+'])'
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');expression='try _heap.jsObjectGetPrototype('+v(op['object'])+')'
            elif kind=='jsObjectNew': t=Type('jsobject');expression='try _heap.jsObjectNew()'
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');expression='try _heap.'+kind+'('+v(op['object'])+')'
            elif kind=='jsObjectSetIteratorSymbol': out.append(indent+'try _heap.jsObjectSetIteratorSymbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif kind=='jsObjectDefineIteratorSymbol': out.append(indent+'try _heap.jsObjectDefineIteratorSymbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif kind=='jsToObject': t=Type('jsobject');expression='try _heap.jsToObject('+v(op['value'])+')'
            elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'): t=Type('dynamic');expression='try _heap.'+('jsPrimitiveGet' if kind=='jsPrimitiveGet' else 'jsPrimitiveGetReceiver')+'('+v(op['value'])+', '+v(op['key'])+'!)'
            elif kind=='jsPrimitiveSetReceiver': t=Type('bool');expression='try _heap.jsPrimitiveSetReceiver('+v(op['receiver'])+', '+v(op['key'])+'!, '+v(op['value'])+')'
            elif kind=='jsRequireObject': t=Type('jsobject');expression='try _heap.jsRequireObject('+v(op['value'])+')'
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');expression='try _heap.jsIteratorFromObject('+v(op['object'])+')'
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');expression='try _heap.jsObjectDefaultPrototype()'
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if kind=='jsStrictEqual' else v(op['value']);expression='try _heap.'+{'jsTruthy':'jsTruthy','jsTypeof':'jsTypeof','jsStrictEqual':'jsStrictEqual','jsToPropertyKey':'jsToPropertyKey'}[kind]+'('+args+')'
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'jsObjectGet','jsObjectHas':'jsObjectHas','jsObjectHasOwn':'jsObjectHas','jsObjectDelete':'jsObjectDelete'}[kind];expression='try _heap.'+method+'('+v(op['object'])+', '+v(op['key'])+'!'+(', true' if kind=='jsObjectHasOwn' else ', false' if kind=='jsObjectHas' else '')+')'
            elif kind in ('jsObjectSet','jsObjectDefineData'): out.append(indent+'try _heap.'+kind+'('+v(op['object'])+', '+v(op['key'])+'!, '+v(op['value'])+')');continue
            elif kind=='jsObjectGetPropertyReceiver': t=Type('dynamic');expression='try _heap.jsObjectGetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetPropertyReceiver': t=Type('bool');expression='try _heap.jsObjectSetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectGetReceiver': t=Type('dynamic');expression='try _heap.jsObjectGetReceiver('+v(op['object'])+', '+v(op['key'])+'!, '+v(op['receiver'])+')'
            elif kind=='jsObjectSetReceiver': t=Type('bool');expression='try _heap.jsObjectSetReceiver('+v(op['object'])+', '+v(op['key'])+'!, '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectDefineReceiverAccessor':
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'let '+name+' = '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+(['_value'] if op['mode']=='set' else [])+names+(['_state'] if global_manifest is not None else []))
                check='guard let _heap=_heap else { throw VMError.unsupported("expired heap") }; '+('guard let _state=_state else { throw VMError.unsupported("expired project") }; try _heap.requireCallbackGraph('+text(graph_id)+'); ' if global_manifest is not None else '')
                weak='[weak _heap'+(', weak _state' if global_manifest is not None else '')+'] '
                getter='{ '+weak+'_receiver in '+check+'return try _f'+op['callee']+'('+args+') }' if op['mode']=='get' else 'nil'
                setter='{ '+weak+'_receiver, _value in '+check+'try _f'+op['callee']+'('+args+') }' if op['mode']=='set' else 'nil'
                out.append(indent+'try _heap.jsObjectDefineReceiverAccessor('+v(op['object'])+', '+v(op['key'])+'!, '+text(op['mode'])+', JSReceiverCallback(getter: '+getter+', setter: '+setter+', captures: '+str(len(names))+', mode: '+text(op['thisMode'])+'))');continue
            elif kind=='jsObjectDefineForwardAccessor': out.append(indent+'try _heap.jsObjectDefineForwardAccessor('+v(op['object'])+', '+v(op['key'])+'!, '+text(op['mode'])+', '+v(op['field'])+'!)');continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'let '+name+' = '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+(['_value'] if op['mode']=='set' else [])+names+(['_state'] if global_manifest is not None else []))
                getter='{ [weak _heap'+(', weak _state' if global_manifest is not None else '')+'] _receiver in guard let _heap=_heap else { throw VMError.unsupported("expired heap") }; '+('guard let _state=_state else { throw VMError.unsupported("expired project") }; try _heap.requireCallbackGraph('+text(graph_id)+'); ' if global_manifest is not None else '')+' return try _f'+op['callee']+'('+args+') }' if op['mode']=='get' else 'nil'
                setter='{ [weak _heap'+(', weak _state' if global_manifest is not None else '')+'] _receiver, _value in guard let _heap=_heap else { throw VMError.unsupported("expired heap") }; '+('guard let _state=_state else { throw VMError.unsupported("expired project") }; try _heap.requireCallbackGraph('+text(graph_id)+'); ' if global_manifest is not None else '')+' try _f'+op['callee']+'('+args+') }' if op['mode']=='set' else 'nil'
                method={'jsObjectDefineCallableIteratorAccessor':'jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableAccessor':'jsObjectDefineCallableAccessor','jsObjectDefineCallableSymbolAccessor':'jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor':'jsObjectDefineCallablePropertyAccessor'}[kind];key='' if kind=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+(', ' if kind in ('jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor') else '!, ');out.append(indent+'try _heap.'+method+'('+v(op['object'])+', '+key+text(op['mode'])+', JSCallback(getter: '+getter+', setter: '+setter+', captures: '+str(len(names))+'))');continue
            elif kind=='jsObjectSetPrototype': out.append(indent+'try _heap.jsSetPrototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif kind=='jsObjectSetLiteralPrototype': out.append(indent+'try _heap.jsSetLiteralPrototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif kind=='jsIteratorNewUser':
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_iteratorCapture'+str(sequence)+'_'+str(i);out.append(indent+'let '+name+' = '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+names+(['_state'] if global_manifest is not None else []));next_fn='{ [weak _heap'+(', weak _state' if global_manifest is not None else '')+'] _receiver in guard let _heap=_heap else { throw VMError.unsupported("expired heap") }; '+('guard let _state=_state else { throw VMError.unsupported("expired project") }; try _heap.requireCallbackGraph('+text(graph_id)+'); ' if global_manifest is not None else '')+' return try _f'+op['nextFunction']+'('+args+') }';close_fn='nil' if op['closeFunction'] is None else '{ [weak _heap'+(', weak _state' if global_manifest is not None else '')+'] _receiver in guard let _heap=_heap else { throw VMError.unsupported("expired heap") }; '+('guard let _state=_state else { throw VMError.unsupported("expired project") }; try _heap.requireCallbackGraph('+text(graph_id)+'); ' if global_manifest is not None else '')+' return try _f'+op['closeFunction']+'('+args+') }'
                t=Type('jsiterator');expression='try _heap.jsUserIteratorNew('+v(op['receiver'])+', '+next_fn+', '+close_fn+', '+str(len(names))+')'
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expression='try _heap.'+('jsObjectKeys' if kind=='jsObjectKeys' else 'jsObjectSymbolKeys')+'('+v(op['object'])+')'
            elif kind in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');expression='try _heap.'+('jsIteratorNext' if kind=='jsIteratorNext' else 'jsIteratorDone')+'('+v(op['iterator'])+')'
            elif kind=='jsIteratorClose': out.append(indent+'try _heap.jsIteratorClose('+v(op['iterator'])+')');continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)]
                allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                arguments=v(op['value'])+', ['+', '.join(text(x) for x in tags)+'], ['+', '.join(text(x) for x in allowed)+']'
                if kind=='dynamicRefIs': t=Type('bool');expression='_dynamicRefIs('+arguments+')'
                else: t=op['type'];expression='try _dynamicRefUnbox('+arguments+')'
            elif kind=='dynamicIs': t=Type('bool');expression=v(op['value'])+'.tag == '+text(repr(op['type']))
            elif kind=='dynamicUnbox': t=op['type'];expression='_as_'+t.kind+'(try _dynamicUnbox('+v(op['value'])+', '+text(repr(t))+'))'
            elif kind=='dictNew': t=Type('dict',element=op['element']);expression='try _heap.dictNew('+text(dict_kind(op['element']))+')'
            elif kind=='dictLength': t=Type('i32');expression='try _heap.dictLength('+v(op['dict'])+')'
            elif kind=='dictKeyAt': t=Type('unicode');expression='try _heap.dictKeyAt('+v(op['dict'])+', '+v(op['index'])+')'
            elif kind=='dictContains': t=Type('bool');expression='try _heap.dictContains('+v(op['dict'])+', '+v(op['key'])+')'
            elif kind=='dictGet': t=scope[op['dict']].element;expression='_as_'+t.kind+'(try _heap.dictGet('+v(op['dict'])+', '+v(op['key'])+'))'
            elif kind=='dictSet': t=scope[op['value']];out.append(indent+'try _heap.dictSet('+v(op['dict'])+', '+v(op['key'])+', .'+variant(t)+'('+v(op['value'])+'))');continue
            elif kind=='dictDelete': out.append(indent+'try _heap.dictDelete('+v(op['dict'])+', '+v(op['key'])+')');continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);expression='try _heap.addressArray('+v(op['array'])+', '+v(op['index'])+')'
            elif kind=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expression='try _heap.addressField('+v(op['object'])+', '+text(op['field'])+')'
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);expression='try _heap.addressAdd('+v(op['address'])+', '+v(op['delta'])+')'
            elif kind=='addressLoad': t=scope[op['address']].element;expression='try _as_'+t.kind+'(_heap.addressLoad('+v(op['address'])+'))'
            elif kind=='addressStore': out.append(indent+'try _heap.addressStore('+v(op['address'])+', .'+variant(scope[op['value']])+'('+v(op['value'])+'))');continue
            elif kind in ('addressEq','addressLt','addressDiff'): t=Type('i64' if kind=='addressDiff' else 'bool');expression='try _heap.address'+{'addressEq':'Equal','addressLt':'Less','addressDiff':'Diff'}[kind]+'('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='addressInvalidate': out.append(indent+'try _heap.addressInvalidate('+v(op['base'])+')');continue
            elif kind=='arrayNew': t=Type('array',element=op['element']);typename(op['element']);expression='try _heap.arrayNew('+text(op['element'].kind)+', '+v(op['length'])+')'
            elif kind=='arrayLength': t=Type('i32');expression='try _heap.arrayLength('+v(op['array'])+')'
            elif kind=='arrayLoad':
                t=scope[op['array']].element;expression='try _as_'+t.kind+'(_heap.arrayLoad('+v(op['array'])+', '+v(op['index'])+'))'
            elif kind=='arrayAppend':
                t=scope[op['value']];out.append(indent+'try _heap.arrayAppend('+v(op['array'])+', .'+variant(t)+'('+v(op['value'])+'))');continue
            elif kind=='arrayPop': out.append(indent+'try _heap.arrayPop('+v(op['array'])+')');continue
            elif kind=='arrayStore':
                t=scope[op['value']];out.append(indent+'try _heap.arrayStore('+v(op['array'])+', '+v(op['index'])+', .'+variant(t)+'('+v(op['value'])+'))');continue
            elif kind=='alloc':
                t=Type('ref',op['class']);pairs=[]
                for field,key in op['fields'].items(): pairs.append(text(field)+': .'+variant(scope[key])+'('+v(key)+')')
                expression='try _heap.allocate('+text(op['class'])+', ['+', '.join(pairs)+'])' if pairs else 'try _heap.allocate('+text(op['class'])+', [:])'
            elif kind=='load':
                t=classes[scope[op['object']].nominal][op['field']];expression='try _as_'+t.kind+'(_heap.load('+v(op['object'])+', '+text(op['field'])+'))'
            elif kind=='store':
                t=scope[op['value']];out.append(indent+'try _heap.store('+v(op['object'])+', '+text(op['field'])+', .'+variant(t)+'('+v(op['value'])+'))');continue
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                if operand.kind=='bigint':
                    a=v(op['left']);b=v(op['right']);expression=a+' '+{'eq':'==','lt':'<'}[kind]+' '+b if kind in ('eq','lt') else 'try _bigDiv('+a+', '+b+', '+text(kind)+')' if kind in ('floorDiv','mod') else '_big('+a+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+b+')'
                else: expression=(v(op['left'])+' === '+v(op['right'])) if kind=='eq' and operand.kind in ('ref','array','dict') else ('try _div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')') if kind=='div' else v(op['left'])+' '+{'add':'&+','sub':'&-','mul':'&*','eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='try _f'+op['callee']+'(_heap'+''.join(', '+v(x) for x in op['args'])+(', _state' if global_manifest is not None else '')+')'
                if kind=='callUnit': out.append(indent+expression);continue
            else: fail('UNSUPPORTED_FEATURE','Swift 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+'let '+v(op['id'])+': '+typename(t)+' = '+expression)
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Swift 0.2 explicit terminal return required')
        return out
    lines=['public enum Value { case bool(Bool), i32(Int32), i64(Int64), f64(UInt64), text([UInt16]?), unicode([Int32]?), bytes([UInt8]), ref(Obj?), array(Arr?), dict(Dict?), address(Addr?), dynamic(Dynamic), exception(PException), jsobject(JSObj), jsiterator(JSIter), jsfunction(JSFunction), jssymbol(JSSymbol), jsundefined, jsnull, unit }',
           'public final class Dynamic { let tag:String; let value:Value; init(_ tag:String,_ value:Value) { self.tag=tag; self.value=value } }',
           'private func _dynamicRefIs(_ x:Dynamic,_ tags:[String],_ allowed:[String]) -> Bool { guard tags.contains(x.tag), case let .ref(o?)=x.value else { return false }; return allowed.contains(o.kind) }',
           'private func _dynamicRefUnbox(_ x:Dynamic,_ tags:[String],_ allowed:[String]) throws -> Obj? { guard _dynamicRefIs(x,tags,allowed), case let .ref(o?)=x.value else { throw VMError.thrown("python.TypeError") }; return o }',
           'private func _dynamicUnbox(_ x:Dynamic,_ tag:String) throws -> Value { if x.tag != tag { throw VMError.thrown("python.TypeError") }; return x.value }',
           'public struct PException { public let type:String; public let ancestors:[String]; public let message:[Int32] }',
           'public enum VMError: Error { case thrown(String), object(PException), unsupported(String) }',
           'private func _errorKind(_ e:VMError)->String { switch e { case let .thrown(x): return x; case let .object(x): return x.type; case let .unsupported(x): return x } }',
           'private func _matchesException(_ e:PException,_ caught:String)->Bool { return e.type==caught || e.ancestors.contains(caught) }',
           'private func _isExactError(_ e:VMError,_ caught:String)->Bool { if case .unsupported = e { return false }; return _errorKind(e)==caught }',
           'private func _matchesError(_ e:VMError,_ caught:String)->Bool { switch e { case let .thrown(x): return _matches(x,caught); case let .object(x): return _matchesException(x,caught); case .unsupported: return false } }',
           'public struct Event { public let kind:String; public let id:Int; public let detail:String; public let index:Int }',
           'public struct Outcome { public let result:Result<Value,VMError>; public let events:[Event] }',
           'public final class Obj { let id:Int; let kind:String; var fields:[String:Value]; init(_ id:Int,_ kind:String,_ fields:[String:Value]) { self.id=id; self.kind=kind; self.fields=fields } }',
           'public final class Addr { fileprivate let owner:Heap; fileprivate let base:AnyObject; fileprivate let field:String?; fileprivate let kind:String; fileprivate let offset:Int64; fileprivate let epoch:Int; fileprivate init(_ owner:Heap,_ base:AnyObject,_ field:String?,_ offset:Int64,_ epoch:Int,_ kind:String) { self.owner=owner; self.base=base; self.field=field; self.kind=kind; self.offset=offset; self.epoch=epoch } }',
           'public final class Arr { let id:Int; let kind:String; var values:[Value]; init(_ id:Int,_ kind:String,_ values:[Value]) { self.id=id; self.kind=kind; self.values=values } }',
           'public final class Dict { let id:Int; let kind:String; var values:[[Int32]:Value]=[:]; var order:[[Int32]]=[]; init(_ id:Int,_ kind:String) { self.id=id; self.kind=kind } }',
           'public final class JSSymbol { fileprivate let id:Int; fileprivate weak var owner:Heap?; fileprivate init(_ id:Int,_ owner:Heap) { self.id=id; self.owner=owner } }',
           'public final class JSObj { fileprivate let id:Int; fileprivate weak var owner:Heap?; fileprivate var boxed:Dynamic?; fileprivate var intrinsic:String?; fileprivate var prototype:JSObj?; fileprivate var iteratorSymbol:Any?; fileprivate var properties:[[UInt16]:Any]=[:]; fileprivate var symbolProperties:[ObjectIdentifier:Any]=[:]; fileprivate var symbolOrder:[JSSymbol?]=[]; fileprivate var order:[[UInt16]]=[]; fileprivate var nonEnumerable:Set<[UInt16]>=[]; fileprivate init(_ id:Int,_ owner:Heap) { self.id=id; self.owner=owner } }',
           'public class JSFunction { fileprivate weak var owner:Heap?; fileprivate init(owner:Heap) { self.owner=owner } }; public final class JSBuiltin:JSFunction { fileprivate let name:String; fileprivate init(name:String,owner:Heap) { self.name=name; super.init(owner:owner) } }; public final class JSUserFunction:JSFunction { fileprivate let arity:Int; fileprivate let function:(JSObj,[Dynamic]) throws -> Dynamic; fileprivate init(owner:Heap,arity:Int,function:@escaping (JSObj,[Dynamic]) throws -> Dynamic) { self.arity=arity; self.function=function; super.init(owner:owner) } }; private struct JSProtoAccessor {}',
           'private struct JSCallback { let getter:((JSObj) throws -> Dynamic)?, setter:((JSObj,Dynamic) throws -> Void)?; let captures:Int }',
           'private struct JSReceiverCallback { let getter:((Dynamic) throws -> Dynamic)?, setter:((Dynamic,Dynamic) throws -> Void)?; let captures:Int; let mode:String }',
           'private struct JSAccessor { let getter:Any?, setter:Any?; static func size(_ x:Any?) -> Int { guard let x=x else { return 0 }; return (x as? [UInt16])?.count ?? (1+(x is JSReceiverCallback ? (x as! JSReceiverCallback).captures : (x as! JSCallback).captures)) }; var units:Int { Self.size(getter)+Self.size(setter) } }',
           'public final class JSIter { fileprivate let id:Int; fileprivate weak var owner:Heap?; fileprivate var keys:[[UInt16]]; fileprivate var symbolKeys:[Dynamic]?; fileprivate var receiver:JSObj?; fileprivate var next:((JSObj) throws -> Dynamic)?, close:((JSObj) throws -> Dynamic)?; fileprivate var index=0; fileprivate var done=false; fileprivate init(_ id:Int,_ owner:Heap,_ keys:[[UInt16]]) { self.id=id; self.owner=owner; self.keys=keys } }',
           'fileprivate final class Heap {',
           '    var callbackGraph:String?=nil; func requireCallbackGraph(_ graph:String) throws { if callbackGraph != graph { throw VMError.unsupported("shared JavaScript callback function graph mismatch") } }',
           '    var jsIteratorUnits=0, jsAccessorUnits=0, jsFunctionUnits=0; var jsDefaultPrototype:JSObj?=nil',
           '    var jsPrimitivePrototypes:[String:JSObj]=[:]; func jsVisible(_ o:JSObj) throws { if o.intrinsic != nil { throw VMError.unsupported("JavaScript primitive prototype property") } }; func jsRejectWrapperMutation(_ o:JSObj) throws { if o.boxed != nil || o.intrinsic != nil { throw VMError.unsupported("JavaScript wrapper mutation or descriptor") } }',
           '    func jsVisibleKey(_ o:JSObj,_ key:[UInt16]) throws { guard let kind=o.intrinsic else { return }; if o.properties[key] != nil { return }; let names:[String:[String]]=['+', '.join(text(k)+':['+', '.join(text(n) for n in v)+']' for k,v in PRIMITIVE_PROTOTYPE_NAMES.items())+']; guard let entries=names[kind] else { throw VMError.unsupported("unknown primitive prototype") }; if entries.contains(where: { key==Array($0.utf16) }) { throw VMError.unsupported("JavaScript primitive prototype descriptor") } }; func jsWrapperFixed(_ o:JSObj,_ key:[UInt16]) -> Bool { guard let boxed=o.boxed, case let .text(str?)=boxed.value else { return false }; if key==Array("length".utf16) { return true }; if key.isEmpty || key.count>7 || key.count>1 && key[0]==48 || key.contains(where: { $0<48 || $0>57 }) { return false }; return key.reduce(0) { $0*10+Int($1-48) }<str.count }; func jsCheckWrapperKey(_ o:JSObj,_ key:[UInt16]) throws { if o.intrinsic != nil || jsWrapperFixed(o,key) { throw VMError.unsupported("JavaScript fixed wrapper descriptor") } }',
           '    var jsSymbolUnits=0; var jsSymbols:[ObjectIdentifier:JSSymbol]=[:]; var jsIteratorSymbol:JSSymbol?; func jsSymbolNew(_ description:Dynamic) throws -> Dynamic { let kind=try jsKind(description); if kind=="jssymbol" { throw VMError.thrown("javascript.TypeError") }; let desc=kind=="jsundefined" ? nil : try jsToPropertyKey(description); let units=desc?.count ?? 0; if jsSymbolUnits+units>1000000 || sequence>=10000 { fatalError("RESOURCE_LIMIT") }; sequence+=1; let symbol=JSSymbol(sequence,self); jsSymbols[ObjectIdentifier(symbol)]=symbol; jsSymbolUnits+=units; log("js_symbol_new",symbol.id); return Dynamic('+text(repr(Type('jssymbol')))+',.jssymbol(symbol)) }; func jsSymbolIterator() throws -> Dynamic { if jsIteratorSymbol == nil { let v=try jsSymbolNew(Dynamic('+text(repr(Type('text')))+',.text(Array("Symbol.iterator".utf16)))); guard case let .jssymbol(symbol)=v.value else { throw VMError.thrown("INVALID_INPUT") }; jsIteratorSymbol=symbol }; return Dynamic('+text(repr(Type('jssymbol')))+',.jssymbol(jsIteratorSymbol!)) }; func jsToPropertyKeyValue(_ value:Dynamic) throws -> Dynamic { if try jsKind(value)=="jssymbol" { return value }; return Dynamic('+text(repr(Type('text')))+',.text(try jsToPropertyKey(value))) }; func jsSymbolKey(_ key:Dynamic) throws -> JSSymbol { guard try jsKind(key)=="jssymbol", case let .jssymbol(symbol)=key.value else { throw VMError.thrown("INVALID_INPUT") }; return symbol }',
           '    func jsObjectGetProperty(_ o:JSObj,_ k:Dynamic) throws -> Dynamic { let kind=try jsKind(k); if kind=="jssymbol" { return try jsObjectGetSymbol(o,k) }; if kind=="text", case let .text(value)=k.value, let key=value { return try jsObjectGet(o,key) }; throw VMError.thrown("INVALID_INPUT") }; func jsObjectHasProperty(_ o:JSObj,_ k:Dynamic,_ own:Bool) throws -> Bool { let kind=try jsKind(k); if kind=="jssymbol" { return try jsObjectHasSymbol(o,k,own) }; if kind=="text", case let .text(value)=k.value, let key=value { return try jsObjectHas(o,key,own) }; throw VMError.thrown("INVALID_INPUT") }; func jsObjectDeleteProperty(_ o:JSObj,_ k:Dynamic) throws -> Bool { let kind=try jsKind(k); if kind=="jssymbol" { return try jsObjectDeleteSymbol(o,k) }; if kind=="text", case let .text(value)=k.value, let key=value { return try jsObjectDelete(o,key) }; throw VMError.thrown("INVALID_INPUT") }; func jsObjectSetProperty(_ o:JSObj,_ k:Dynamic,_ v:Dynamic,_ define:Bool) throws { let kind=try jsKind(k); if kind=="jssymbol" { try jsObjectSetSymbol(o,k,v,define); return }; if kind=="text", case let .text(value)=k.value, let key=value { if define { try jsObjectDefineData(o,key,v) } else { try jsObjectSet(o,key,v) }; return }; throw VMError.thrown("INVALID_INPUT") }; func jsObjectDefineCallablePropertyAccessor(_ o:JSObj,_ k:Dynamic,_ mode:String,_ callback:JSCallback) throws { let kind=try jsKind(k); if kind=="jssymbol" { try jsObjectDefineCallableSymbolAccessor(o,k,mode,callback); return }; if kind=="text", case let .text(value)=k.value, let key=value { try jsObjectDefineCallableAccessor(o,key,mode,callback); return }; throw VMError.thrown("INVALID_INPUT") }',
           '    func jsObjectGetSymbol(_ o:JSObj,_ key:Dynamic) throws -> Dynamic { let symbol=try jsSymbolKey(key); if symbol === jsIteratorSymbol { return try jsObjectGetIteratorSymbol(o) }; try jsCheck(o); var x:JSObj?=o; while let node=x { if node.intrinsic != nil { throw VMError.unsupported("JavaScript primitive prototype symbol") }; if let value=node.symbolProperties[ObjectIdentifier(symbol)] { log("js_symbol_get",o.id); if let a=value as? JSAccessor { if let callback=a.getter { return try jsReceiverGet(callback,Dynamic('+text(repr(Type('jsobject')))+',.jsobject(o))) }; return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; return value as! Dynamic }; x=node.prototype }; log("js_symbol_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; func jsObjectHasSymbol(_ o:JSObj,_ key:Dynamic,_ own:Bool) throws -> Bool { let symbol=try jsSymbolKey(key); if symbol === jsIteratorSymbol { return try own ? jsObjectHasOwnIteratorSymbol(o) : jsObjectHasIteratorSymbol(o) }; try jsCheck(o); var x:JSObj?=o; var found=false; while let node=x { if node.intrinsic != nil { throw VMError.unsupported("JavaScript primitive prototype symbol") }; if node.symbolProperties[ObjectIdentifier(symbol)] != nil { found=true; break }; x=own ? nil : node.prototype }; log("js_symbol_has",o.id); return found }',
           '    func jsObjectSetSymbol(_ o:JSObj,_ key:Dynamic,_ value:Dynamic,_ define:Bool) throws { let symbol=try jsSymbolKey(key); if symbol === jsIteratorSymbol { if define { try jsObjectDefineIteratorSymbol(o,value) } else { try jsObjectSetIteratorSymbol(o,value) }; return }; try jsCheck(o); try jsRejectWrapperMutation(o); let id=ObjectIdentifier(symbol); if !define { var x:JSObj?=o; while let node=x { if node.intrinsic != nil { throw VMError.unsupported("JavaScript primitive prototype symbol") }; if let p=node.symbolProperties[id] { if let a=p as? JSAccessor { log("js_symbol_set",o.id); if let setter=a.setter as? JSCallback { try setter.setter!(o,value) }; return }; break }; x=node.prototype } }; let old=o.symbolProperties[id], fresh=old == nil; if fresh && (o.properties.count+o.symbolProperties.count+(o.iteratorSymbol == nil ? 0 : 1)>=1000000 || keyUnits+1>1000000) { fatalError("RESOURCE_LIMIT") }; log(define ? "js_symbol_define" : "js_symbol_set",o.id); o.symbolProperties[id]=value; if fresh { keyUnits+=1; o.symbolOrder.append(symbol) } else if let a=old as? JSAccessor { jsAccessorUnits-=a.units } }; func jsObjectDeleteSymbol(_ o:JSObj,_ key:Dynamic) throws -> Bool { let symbol=try jsSymbolKey(key); if symbol === jsIteratorSymbol { return try jsObjectDeleteIteratorSymbol(o) }; try jsCheck(o); try jsRejectWrapperMutation(o); log("js_symbol_delete",o.id); if let old=o.symbolProperties.removeValue(forKey:ObjectIdentifier(symbol)) { o.symbolOrder.removeAll { $0 === symbol }; keyUnits-=1; if let a=old as? JSAccessor { jsAccessorUnits-=a.units } }; return true }',
           '    func jsObjectDefineCallableSymbolAccessor(_ o:JSObj,_ key:Dynamic,_ mode:String,_ callback:JSCallback) throws { let symbol=try jsSymbolKey(key); if symbol === jsIteratorSymbol { try jsObjectDefineCallableIteratorAccessor(o,mode,callback); return }; try jsCheck(o); try jsRejectWrapperMutation(o); let id=ObjectIdentifier(symbol), old=o.symbolProperties[id], fresh=old == nil; if fresh && (o.properties.count+o.symbolProperties.count+(o.iteratorSymbol == nil ? 0 : 1)>=1000000 || keyUnits+1>1000000) { fatalError("RESOURCE_LIMIT") }; let prior=(old as? JSAccessor) ?? JSAccessor(getter:nil,setter:nil), next=JSAccessor(getter:mode=="get" ? callback : prior.getter,setter:mode=="set" ? callback : prior.setter); if jsAccessorUnits-prior.units+next.units>1000000 { fatalError("RESOURCE_LIMIT") }; log("js_symbol_accessor",o.id); o.symbolProperties[id]=next; if fresh { keyUnits+=1; o.symbolOrder.append(symbol) }; jsAccessorUnits+=next.units-prior.units }',
           '    func jsObjectGetPropertyReceiver(_ o:JSObj,_ key:Dynamic,_ receiver:Dynamic) throws -> Dynamic { let kk=try jsKind(key); if kk=="text", case let .text(k?)=key.value { return try jsObjectGetReceiver(o,k,receiver) }; let symbol=try jsSymbolKey(key); try jsCheck(o); let kind=try jsKind(receiver); var x:JSObj?=o; while let node=x { if node.intrinsic != nil { throw VMError.unsupported("JavaScript primitive prototype symbol") }; let p=symbol === jsIteratorSymbol ? node.iteratorSymbol : node.symbolProperties[ObjectIdentifier(symbol)]; if let p=p { log("js_symbol_get",o.id); if let a=p as? JSAccessor { guard let getter=a.getter else { return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; if let field=getter as? [UInt16] { guard kind=="jsobject", case let .jsobject(r)=receiver.value else { throw VMError.unsupported("legacy primitive receiver") }; return try jsObjectGet(r,field) }; return try jsReceiverGet(getter,receiver) }; return p as! Dynamic }; x=node.prototype }; log("js_symbol_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }',
           '    func jsObjectSetPropertyReceiver(_ o:JSObj,_ key:Dynamic,_ value:Dynamic,_ receiver:Dynamic) throws -> Bool { let kk=try jsKind(key); if kk=="text", case let .text(k?)=key.value { return try jsObjectSetReceiver(o,k,value,receiver) }; let symbol=try jsSymbolKey(key); try jsCheck(o); let kind=try jsKind(receiver); _=try jsKind(value); var x:JSObj?=o; while let node=x { if node.intrinsic != nil { throw VMError.unsupported("JavaScript primitive prototype symbol") }; let p=symbol === jsIteratorSymbol ? node.iteratorSymbol : node.symbolProperties[ObjectIdentifier(symbol)]; if let p=p { if let a=p as? JSAccessor { log("js_symbol_set",o.id); guard let setter=a.setter else { return false }; if let field=setter as? [UInt16] { guard kind=="jsobject", case let .jsobject(r)=receiver.value else { throw VMError.unsupported("legacy primitive receiver") }; try jsObjectSet(r,field,value) } else { try jsReceiverSet(setter,receiver,value) }; return true }; break }; x=node.prototype }; guard kind=="jsobject", case let .jsobject(target)=receiver.value else { return false }; let prior=symbol === jsIteratorSymbol ? target.iteratorSymbol : target.symbolProperties[ObjectIdentifier(symbol)]; if prior is JSAccessor { return false }; try jsObjectSetSymbol(target,key,value,true); return true }',
           '    func jsPrimitivePrototype(_ category:String) throws -> JSObj { var proto=jsPrimitivePrototypes[category]; if proto==nil { let root=try jsObjectDefaultPrototype(); if keyUnits+15>1000000 { fatalError("RESOURCE_LIMIT") }; let created=try jsObjectNew(); created.prototype=root; created.intrinsic=category; for method in ["toString","valueOf"] { let key=Array(method.utf16); created.order.append(key); created.properties[key]=JSBuiltin(name:category+"#"+method,owner:self); created.nonEnumerable.insert(key) }; keyUnits+=15; jsPrimitivePrototypes[category]=created; proto=created }; return proto! }; func jsPrimitiveGetReceiver(_ value:Dynamic,_ key:[UInt16]) throws -> Dynamic { let kind=try jsKind(value); if kind=="jsobject", case let .jsobject(o)=value.value { return try jsObjectGet(o,key) }; if kind=="jsnull" || kind=="jsundefined" { throw VMError.thrown("javascript.TypeError") }; let categories=["text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"]; guard let category=categories[kind] else { throw VMError.unsupported("primitive prototype") }; if kind=="text", case let .text(str?)=value.value { if key==Array("length".utf16) { return Dynamic('+text(repr(Type('i32')))+',.i32(Int32(str.count))) }; if !key.isEmpty && key.count<=7 && (key.count==1 || key[0] != 48) && key.allSatisfy({ $0>=48 && $0<=57 }) { let index=key.reduce(0) { $0*10+Int($1-48) }; if index<str.count { return Dynamic('+text(repr(Type('text')))+',.text([str[index]])) } } }; return try jsObjectGetReceiver(jsPrimitivePrototype(category),key,value) }',
           '    func jsPrimitiveSetReceiver(_ receiver:Dynamic,_ key:[UInt16],_ value:Dynamic) throws -> Bool { let kind=try jsKind(receiver); _=try jsKind(value); if kind=="jsobject", case let .jsobject(o)=receiver.value { return try jsObjectSetReceiver(o,key,value,receiver) }; if kind=="jsnull" || kind=="jsundefined" { throw VMError.thrown("javascript.TypeError") }; let categories=["text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"]; guard let category=categories[kind] else { throw VMError.unsupported("primitive prototype") }; if kind=="text", case let .text(str?)=receiver.value { if key==Array("length".utf16) { return false }; if !key.isEmpty && key.count<=7 && (key.count==1 || key[0] != 48) && key.allSatisfy({ $0>=48 && $0<=57 }) && key.reduce(0, { $0*10+Int($1-48) })<str.count { return false } }; return try jsObjectSetReceiver(jsPrimitivePrototype(category),key,value,receiver) }',
           '    func jsToObject(_ value:Dynamic) throws -> JSObj { let kind=try jsKind(value); if kind=="jsobject", case let .jsobject(o)=value.value { return o }; if kind=="jsnull" || kind=="jsundefined" { throw VMError.thrown("javascript.TypeError") }; let categories=["text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"]; guard let category=categories[kind] else { throw VMError.unsupported("JavaScript primitive wrapper type") }; var str:[UInt16]?=nil; if kind=="text", case let .text(x?)=value.value { str=x }; var units=0; if let str=str { if str.count+1>1000000 { fatalError("RESOURCE_LIMIT") }; for i in str.indices { units+=String(i).utf16.count }; if keyUnits+units+6>1000000 { fatalError("RESOURCE_LIMIT") } }; let proto=try jsPrimitivePrototype(category); if str != nil && keyUnits+units+6>1000000 { fatalError("RESOURCE_LIMIT") }; let o=try jsObjectNew(); o.prototype=proto; o.boxed=value; if let str=str { let length=Array("length".utf16); o.order.append(length); o.properties[length]=Dynamic('+text(repr(Type('i32')))+',.i32(Int32(str.count))); o.nonEnumerable.insert(length); for i in str.indices { let key=Array(String(i).utf16); o.order.append(key); o.properties[key]=Dynamic('+text(repr(Type('text')))+',.text([str[i]])) }; keyUnits+=units+6 }; return o }',
           '    func jsKind(_ d:Dynamic) throws -> String { '+''.join('if d.tag == '+text(repr(Type(kind)))+' { '+('guard case let .jsobject(o)=d.value, o.owner === self else { throw VMError.thrown("INVALID_INPUT") }; ' if kind=='jsobject' else 'guard case let .jsfunction(f)=d.value, f.owner === self else { throw VMError.thrown("INVALID_INPUT") }; ' if kind=='jsfunction' else 'guard case let .jssymbol(symbol)=d.value, symbol.owner === self else { throw VMError.thrown("INVALID_INPUT") }; ' if kind=='jssymbol' else '')+'return '+text(kind)+' }; ' for kind in ('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','text')+ (('bigint',) if has_bigint else ()))+'throw VMError.thrown("UNSUPPORTED_JS_VALUE") }',
           '    func jsTruthy(_ d:Dynamic) throws -> Bool { let k=try jsKind(d); switch (k,d.value) { case ("jsundefined",_), ("jsnull",_): return false; case ("jsobject",_), ("jsfunction",_), ("jssymbol",_): return true; case let ("bool",.bool(x)): return x; case let ("i32",.i32(x)): return x != 0; case let ("f64",.f64(x)): let n=Double(bitPattern:x); return n != 0 && !n.isNaN; case let ("text",.text(x?)): return !x.isEmpty; '+('case let ("bigint",.bigint(x)): return x != 0; ' if has_bigint else '')+'default: throw VMError.thrown("INVALID_INPUT") } }',
           '    func jsTypeof(_ d:Dynamic) throws -> [UInt16]? { let names=["jsundefined":"undefined","jsnull":"object","jsobject":"object","jsfunction":"function","jssymbol":"symbol","bool":"boolean","i32":"number","f64":"number","bigint":"bigint","text":"string"]; return Array(names[try jsKind(d)]!.utf16) }',
           '    func jsToPropertyKey(_ d:Dynamic) throws -> [UInt16]? { let k=try jsKind(d); switch (k,d.value) { case ("jsundefined",_): return Array("undefined".utf16); case ("jsnull",_): return Array("null".utf16); case let ("bool",.bool(x)): return Array((x ? "true" : "false").utf16); case let ("i32",.i32(x)): return Array(String(x).utf16); case let ("text",.text(x?)): return x; '+('case let ("bigint",.bigint(x)): return Array(String(x).utf16); ' if has_bigint else '')+'default: throw VMError.thrown("UNSUPPORTED_JS_PROPERTY_KEY") } }',
           '    func jsStrictEqual(_ a:Dynamic,_ b:Dynamic) throws -> Bool { let ak=try jsKind(a), bk=try jsKind(b); func number(_ v:Value)->Double? { switch v { case let .i32(x): return Double(x); case let .f64(x): return Double(bitPattern:x); default: return nil } }; if ["i32","f64"].contains(ak) && ["i32","f64"].contains(bk) { guard let x=number(a.value), let y=number(b.value) else { throw VMError.thrown("INVALID_INPUT") }; return x==y }; if ak != bk { return false }; switch (ak,a.value,b.value) { case ("jsundefined",_,_), ("jsnull",_,_): return true; case let ("jsobject",.jsobject(x),.jsobject(y)): return x === y; case let ("jsfunction",.jsfunction(x),.jsfunction(y)): return x === y; case let ("jssymbol",.jssymbol(x),.jssymbol(y)): return x === y; case let ("bool",.bool(x),.bool(y)): return x==y; case let ("text",.text(x?),.text(y?)): return x==y; '+('case let ("bigint",.bigint(x),.bigint(y)): return x==y; ' if has_bigint else '')+'default: throw VMError.thrown("INVALID_INPUT") } }',
           '    func jsFunctionNew(_ arity:Int,_ function:@escaping (JSObj,[Dynamic]) throws -> Dynamic,_ captures:Int) throws -> Dynamic { if sequence>=10000 || jsFunctionUnits+1+captures>1000000 { fatalError("RESOURCE_LIMIT") }; sequence+=1; let f=JSUserFunction(owner:self,arity:arity,function:function); jsFunctionUnits+=1+captures; log("js_function_new",sequence); return Dynamic('+text(repr(Type('jsfunction')))+',.jsfunction(f)) }',
           '    func jsCall(_ fn:Dynamic,_ receiver:Dynamic,_ args:[Dynamic]) throws -> Dynamic { guard try jsKind(fn)=="jsfunction", case let .jsfunction(value)=fn.value else { throw VMError.thrown("javascript.TypeError") }; if value is JSBuiltin { return try jsCallBuiltin(fn,receiver,args) }; guard let f=value as? JSUserFunction, try jsKind(receiver)=="jsobject", case let .jsobject(o)=receiver.value else { throw VMError.unsupported("JavaScript user function receiver") }; var passed=Array(args.prefix(f.arity)); while passed.count<f.arity { passed.append(Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined)) }; return try f.function(o,passed) }',
           '    func jsCallBuiltin(_ fn:Dynamic,_ receiver:Dynamic,_ args:[Dynamic]) throws -> Dynamic { let fk=try jsKind(fn), rk=try jsKind(receiver); guard fk=="jsfunction", case let .jsfunction(function)=fn.value else { throw VMError.thrown("javascript.TypeError") }; guard let f=function as? JSBuiltin else { throw VMError.unsupported("builtin call target") }; let arg=args.first ?? Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined); func boolean(_ x:Bool)->Dynamic { Dynamic('+text(repr(Type('bool')))+',.bool(x)) }; if f.name.contains("#") { let parts=f.name.split(separator:"#",maxSplits:1).map(String.init); let category=parts[0], method=parts[1]; var actual=receiver, kind=rk; if rk=="jsobject", case let .jsobject(o)=receiver.value { if o.intrinsic != nil { throw VMError.unsupported("JavaScript intrinsic prototype receiver") }; guard let boxed=o.boxed else { throw VMError.thrown("javascript.TypeError") }; actual=boxed; kind=try jsKind(boxed) }; let expected=["String":["text"],"Boolean":["bool"],"Number":["i32","f64"],"BigInt":["bigint"]]; guard expected[category]?.contains(kind)==true else { throw VMError.thrown("javascript.TypeError") }; if method=="valueOf" { return actual }; guard method=="toString" else { throw VMError.unsupported("JavaScript primitive builtin") }; if (category=="Number" || category=="BigInt") && !args.isEmpty { throw VMError.unsupported("JavaScript numeric toString radix") }; if kind=="text" { return actual }; let result:String; switch actual.value { case let .bool(x): result=x ? "true" : "false"; case let .i32(x): result=String(x); '+('case let .bigint(x): result=String(x); ' if has_bigint else '')+'default: throw VMError.unsupported("JavaScript Number toString f64") }; return Dynamic('+text(repr(Type('text')))+',.text(Array(result.utf16))) }; if f.name=="isPrototypeOf" { let ak=try jsKind(arg); guard ak=="jsobject", case let .jsobject(a)=arg.value else { return boolean(false) }; if rk=="jsnull" || rk=="jsundefined" { throw VMError.thrown("javascript.TypeError") }; guard rk=="jsobject", case let .jsobject(r)=receiver.value else { throw VMError.unsupported("primitive receiver boxing") }; var x=a.prototype; while let node=x { if node === r { return boolean(true) }; x=node.prototype }; return boolean(false) }; if f.name=="toString" { if rk=="jssymbol" { throw VMError.unsupported("JavaScript symbol builtin receiver") }; let labels=["jsnull":"Null","jsundefined":"Undefined","jsobject":"Object","jsfunction":"Function","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt","text":"String"]; return Dynamic('+text(repr(Type('text')))+',.text(Array(("[object "+labels[rk]!+"]").utf16))) }; if rk=="jsnull" || rk=="jsundefined" { throw VMError.thrown("javascript.TypeError") }; guard rk=="jsobject", case let .jsobject(o)=receiver.value else { throw VMError.unsupported("primitive receiver boxing") }; if f.name=="valueOf" { return receiver }; if f.name=="hasOwnProperty" || f.name=="propertyIsEnumerable" { let key=try jsToPropertyKey(arg)!; log("js_property_has",o.id); return boolean(o.properties[key] != nil && (f.name=="hasOwnProperty" || !o.nonEnumerable.contains(key))) }; throw VMError.unsupported("JavaScript builtin function call") }',
           '    func jsObjectNew() throws -> JSObj { if sequence>=10000 { fatalError("RESOURCE_LIMIT") }; sequence+=1; let o=JSObj(sequence,self); log("js_object_new",o.id); return o }',
           '    func jsObjectDefaultPrototype() throws -> JSObj { if let p=jsDefaultPrototype { return p }; let names=["constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"]; let units=names.reduce(0) { $0+$1.utf16.count }; if keyUnits+units>1000000 { fatalError("RESOURCE_LIMIT") }; let o=try jsObjectNew(); for name in names { let key=Array(name.utf16); o.properties[key]=name=="__proto__" ? JSProtoAccessor() as Any : JSBuiltin(name:name,owner:self) as Any; o.order.append(key); o.nonEnumerable.insert(key) }; keyUnits+=units; jsDefaultPrototype=o; return o }',
           '    func jsCheck(_ o:JSObj) throws { if o.owner !== self { throw VMError.thrown("INVALID_INPUT") } }',
           '    func jsSetPrototype(_ o:JSObj,_ v:Dynamic) throws { try jsCheck(o); let k=try jsKind(v); var p:JSObj?; if k=="jsobject", case let .jsobject(x)=v.value { p=x } else if k=="jsnull" { p=nil } else { throw VMError.thrown("javascript.TypeError") }; if o === jsDefaultPrototype && p !== o.prototype { throw VMError.thrown("javascript.TypeError") }; var x=p; while let node=x { if node === o { throw VMError.thrown("javascript.TypeError") }; x=node.prototype }; log("js_prototype_set",o.id); o.prototype=p }',
           '    func jsSetLiteralPrototype(_ o:JSObj,_ value:Dynamic) throws { try jsCheck(o); let k=try jsKind(value); if k=="jsobject" || k=="jsnull" { try jsSetPrototype(o,value) } }',
           '    func jsObjectGet(_ o:JSObj,_ key:[UInt16],_ depth:Int=0) throws -> Dynamic { if depth>128 { fatalError("RESOURCE_LIMIT") }; try jsCheck(o); var x:JSObj?=o; while let node=x { if let value=node.properties[key] { log("js_property_get",o.id); if let f=value as? JSBuiltin { return Dynamic('+text(repr(Type('jsfunction')))+',.jsfunction(f)) }; if value is JSProtoAccessor { return o.prototype == nil ? Dynamic('+text(repr(Type('jsnull')))+',.jsnull) : Dynamic('+text(repr(Type('jsobject')))+',.jsobject(o.prototype!)) }; if let a=value as? JSAccessor { if let getter=a.getter as? [UInt16] { return try jsObjectGet(o,getter,depth+1) }; if let callback=a.getter { return try jsReceiverGet(callback,Dynamic('+text(repr(Type('jsobject')))+',.jsobject(o))) }; return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; return value as! Dynamic }; x=node.prototype }; log("js_property_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }',
           '    func jsObjectHas(_ o:JSObj,_ key:[UInt16],_ own:Bool) throws -> Bool { try jsCheck(o); var x:JSObj?=o; var found=false; while let node=x { if node.properties[key] != nil { found=true; break }; x=own ? nil : node.prototype }; log("js_property_has",o.id); return found }',
           '    func jsPropertyFresh(_ o:JSObj,_ key:[UInt16]) throws -> Bool { try jsCheck(o); let fresh=o.properties[key]==nil; if fresh && (o.properties.count+o.symbolProperties.count+(o.iteratorSymbol == nil ? 0 : 1)>=1000000 || keyUnits+key.count>1000000) { fatalError("RESOURCE_LIMIT") }; return fresh }',
           '    func jsObjectSet(_ o:JSObj,_ key:[UInt16],_ value:Dynamic,_ depth:Int=0) throws { if depth>128 { fatalError("RESOURCE_LIMIT") }; try jsCheck(o); var x:JSObj?=o; while let node=x { if let property=node.properties[key] { if property is JSProtoAccessor { log("js_property_set",o.id); let kind=try jsKind(value); if kind=="jsobject" || kind=="jsnull" { try jsSetPrototype(o,value) }; return }; if let a=property as? JSAccessor { log("js_property_set",o.id); if let setter=a.setter as? [UInt16] { try jsObjectSet(o,setter,value,depth+1) } else if let callback=a.setter as? JSCallback { try callback.setter!(o,value) }; return }; break }; x=node.prototype }; let fresh=try jsPropertyFresh(o,key); log("js_property_set",o.id); o.properties[key]=value; if fresh { o.order.append(key); keyUnits+=key.count } }',
           '    func jsObjectDefineData(_ o:JSObj,_ key:[UInt16],_ value:Dynamic) throws { let fresh=try jsPropertyFresh(o,key); let old=o.properties[key] as? JSAccessor; log("js_property_define",o.id); o.properties[key]=value; o.nonEnumerable.remove(key); if fresh { o.order.append(key); keyUnits+=key.count }; if let a=old { jsAccessorUnits-=a.units } }',
           '    func jsObjectDefineForwardAccessor(_ o:JSObj,_ key:[UInt16],_ mode:String,_ field:[UInt16]) throws { let fresh=try jsPropertyFresh(o,key); let prior=(o.properties[key] as? JSAccessor) ?? JSAccessor(getter:nil,setter:nil); let next=JSAccessor(getter:mode=="get" ? field : prior.getter,setter:mode=="set" ? field : prior.setter); if jsAccessorUnits-prior.units+next.units>1000000 { fatalError("RESOURCE_LIMIT") }; log("js_accessor_define",o.id); o.properties[key]=next; o.nonEnumerable.remove(key); if fresh { o.order.append(key); keyUnits+=key.count }; jsAccessorUnits+=next.units-prior.units }',
           '    func jsReceiverThis(_ callback:JSReceiverCallback,_ receiver:Dynamic) throws -> Dynamic { let kind=try jsKind(receiver); if callback.mode=="sloppy" && kind != "jsobject" { if kind=="jsnull" || kind=="jsundefined" { throw VMError.unsupported("sloppy global this") }; return Dynamic('+text(repr(Type('jsobject')))+',.jsobject(try jsToObject(receiver))) }; return receiver }; func jsReceiverGet(_ callback:Any,_ receiver:Dynamic) throws -> Dynamic { if let c=callback as? JSReceiverCallback { return try c.getter!(jsReceiverThis(c,receiver)) }; guard try jsKind(receiver)=="jsobject", case let .jsobject(o)=receiver.value, let c=callback as? JSCallback else { throw VMError.unsupported("legacy primitive receiver") }; return try c.getter!(o) }; func jsReceiverSet(_ callback:Any,_ receiver:Dynamic,_ value:Dynamic) throws { if let c=callback as? JSReceiverCallback { try c.setter!(jsReceiverThis(c,receiver),value); return }; guard try jsKind(receiver)=="jsobject", case let .jsobject(o)=receiver.value, let c=callback as? JSCallback else { throw VMError.unsupported("legacy primitive receiver") }; try c.setter!(o,value) }; func jsObjectDefineReceiverAccessor(_ o:JSObj,_ key:[UInt16],_ mode:String,_ callback:JSReceiverCallback) throws { let fresh=try jsPropertyFresh(o,key); let prior=(o.properties[key] as? JSAccessor) ?? JSAccessor(getter:nil,setter:nil); let next=JSAccessor(getter:mode=="get" ? callback : prior.getter,setter:mode=="set" ? callback : prior.setter); if jsAccessorUnits-prior.units+next.units>1000000 { fatalError("RESOURCE_LIMIT") }; log("js_accessor_define",o.id); o.properties[key]=next; o.nonEnumerable.remove(key); if fresh { o.order.append(key); keyUnits+=key.count }; jsAccessorUnits+=next.units-prior.units }; func jsObjectGetReceiver(_ o:JSObj,_ key:[UInt16],_ receiver:Dynamic) throws -> Dynamic { try jsCheck(o); let kind=try jsKind(receiver); var x:JSObj?=o; while let node=x { try jsVisibleKey(node,key); if let p=node.properties[key] { log("js_property_get",o.id); if let f=p as? JSBuiltin { return Dynamic('+text(repr(Type('jsfunction')))+',.jsfunction(f)) }; if p is JSProtoAccessor { guard kind=="jsobject", case let .jsobject(r)=receiver.value else { throw VMError.unsupported("primitive prototype receiver") }; return r.prototype == nil ? Dynamic('+text(repr(Type('jsnull')))+',.jsnull) : Dynamic('+text(repr(Type('jsobject')))+',.jsobject(r.prototype!)) }; if let a=p as? JSAccessor { guard let getter=a.getter else { return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; if let field=getter as? [UInt16] { guard kind=="jsobject", case let .jsobject(r)=receiver.value else { throw VMError.unsupported("legacy primitive receiver") }; return try jsObjectGet(r,field) }; return try jsReceiverGet(getter,receiver) }; return p as! Dynamic }; x=node.prototype }; log("js_property_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; func jsObjectSetReceiver(_ o:JSObj,_ key:[UInt16],_ value:Dynamic,_ receiver:Dynamic) throws -> Bool { try jsCheck(o); let kind=try jsKind(receiver); _=try jsKind(value); var x:JSObj?=o; while let node=x { try jsVisibleKey(node,key); if let p=node.properties[key] { if p is JSProtoAccessor { throw VMError.unsupported("prototype receiver") }; if let a=p as? JSAccessor { log("js_property_set",o.id); guard let setter=a.setter else { return false }; if let field=setter as? [UInt16] { guard kind=="jsobject", case let .jsobject(r)=receiver.value else { throw VMError.unsupported("legacy primitive receiver") }; try jsObjectSet(r,field,value) } else { try jsReceiverSet(setter,receiver,value) }; return true }; break }; x=node.prototype }; guard kind=="jsobject", case let .jsobject(target)=receiver.value else { return false }; let prior=target.properties[key]; if prior is JSAccessor || prior is JSProtoAccessor { return false }; if prior is JSBuiltin { throw VMError.unsupported("builtin descriptor") }; let nonEnumerable=target.nonEnumerable.contains(key); try jsObjectDefineData(target,key,value); if nonEnumerable { target.nonEnumerable.insert(key) }; return true }',
           '    func jsObjectDefineCallableAccessor(_ o:JSObj,_ key:[UInt16],_ mode:String,_ callback:JSCallback) throws { let fresh=try jsPropertyFresh(o,key); let prior=(o.properties[key] as? JSAccessor) ?? JSAccessor(getter:nil,setter:nil); let next=JSAccessor(getter:mode=="get" ? callback : prior.getter,setter:mode=="set" ? callback : prior.setter); if jsAccessorUnits-prior.units+next.units>1000000 { fatalError("RESOURCE_LIMIT") }; log("js_accessor_define",o.id); o.properties[key]=next; o.nonEnumerable.remove(key); if fresh { o.order.append(key); keyUnits+=key.count }; jsAccessorUnits+=next.units-prior.units }',
           '    func jsObjectDelete(_ o:JSObj,_ key:[UInt16]) throws -> Bool { try jsCheck(o); log("js_property_delete",o.id); if let old=o.properties.removeValue(forKey:key) { keyUnits-=key.count; o.nonEnumerable.remove(key); o.order.removeAll { $0==key }; if let a=old as? JSAccessor { jsAccessorUnits-=a.units } }; return true }',
           '    func jsIndex(_ key:[UInt16])->Int64? { if key.isEmpty || key.count>10 || key.count>1 && key[0]==48 { return nil }; var n:Int64=0; for x in key { if x<48 || x>57 { return nil }; n=n*10+Int64(x-48) }; return n<4294967295 ? n : nil }',
           '    func jsObjectSymbolKeys(_ o:JSObj) throws -> JSIter { try jsCheck(o); try jsVisible(o); var keys:[Dynamic]=[]; for symbol in o.symbolOrder { if let symbol=symbol { keys.append(Dynamic('+text(repr(Type('jssymbol')))+',.jssymbol(symbol))) } else { keys.append(try jsSymbolIterator()) } }; if sequence>=10000 || jsIteratorUnits+keys.count>1000000 { fatalError("RESOURCE_LIMIT") }; sequence+=1; let it=JSIter(sequence,self,[]); it.symbolKeys=keys; jsIteratorUnits+=keys.count; log("js_symbol_keys_iterator",o.id); return it }',
           '    func jsObjectKeys(_ o:JSObj) throws -> JSIter { try jsCheck(o); let keys=o.order.filter { !o.nonEnumerable.contains($0) }; let units=keys.reduce(0) { $0+$1.count+1 }; if sequence>=10000 || jsIteratorUnits+units>1000000 { fatalError("RESOURCE_LIMIT") }; let numeric=keys.filter { jsIndex($0) != nil }.sorted { jsIndex($0)! < jsIndex($1)! }; let other=keys.filter { jsIndex($0)==nil }; sequence+=1; let it=JSIter(sequence,self,numeric+other); jsIteratorUnits+=units; log("js_keys_iterator",o.id); return it }',
           '    func jsObjectGetIteratorSymbol(_ o:JSObj) throws -> Dynamic { try jsCheck(o); var x:JSObj?=o; while let node=x { if let value=node.iteratorSymbol { log("js_iterator_symbol_get",o.id); if let accessor=value as? JSAccessor { guard let callback=accessor.getter as? JSCallback else { return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; return try callback.getter!(o) }; guard let dynamic=value as? Dynamic else { throw VMError.unsupported("invalid symbol property") }; return dynamic }; x=node.prototype }; log("js_iterator_symbol_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }',
           '    func jsObjectGetPrototype(_ o:JSObj) throws -> Dynamic { try jsCheck(o); log("js_prototype_get",o.id); if let p=o.prototype { return Dynamic('+text(repr(Type('jsobject')))+',.jsobject(p)) }; return Dynamic('+text(repr(Type('jsnull')))+',.jsnull) }',
           '    func jsObjectHasIteratorSymbol(_ o:JSObj) throws -> Bool { try jsCheck(o); var x:JSObj?=o; var found=false; while let node=x { if node.iteratorSymbol != nil { found=true; break }; x=node.prototype }; log("js_iterator_symbol_has_inherited",o.id); return found }',
           '    func jsObjectHasOwnIteratorSymbol(_ o:JSObj) throws -> Bool { try jsCheck(o); log("js_iterator_symbol_has",o.id); return o.iteratorSymbol != nil }',
           '    func jsObjectSetIteratorSymbol(_ o:JSObj,_ value:Dynamic) throws { try jsCheck(o); var x:JSObj?=o; while let node=x { if let descriptor=node.iteratorSymbol { if let accessor=descriptor as? JSAccessor { log("js_iterator_symbol_set",o.id); if let callback=accessor.setter as? JSCallback { try callback.setter!(o,value) }; return }; break }; x=node.prototype }; if o.iteratorSymbol == nil && (o.properties.count+o.symbolProperties.count>=1000000 || keyUnits+1>1000000) { fatalError("RESOURCE_LIMIT") }; log("js_iterator_symbol_set",o.id); if o.iteratorSymbol == nil { keyUnits+=1; o.symbolOrder.append(nil) }; o.iteratorSymbol=value }',
           '    func jsObjectDeleteIteratorSymbol(_ o:JSObj) throws -> Bool { try jsCheck(o); log("js_iterator_symbol_delete",o.id); if let old=o.iteratorSymbol { o.iteratorSymbol=nil; o.symbolOrder.removeAll { $0 == nil }; keyUnits-=1; if let accessor=old as? JSAccessor { jsAccessorUnits-=accessor.units } }; return true }',
           '    func jsObjectDefineIteratorSymbol(_ o:JSObj,_ value:Dynamic) throws { try jsCheck(o); let old=o.iteratorSymbol; if old == nil && (o.properties.count+o.symbolProperties.count>=1000000 || keyUnits+1>1000000) { fatalError("RESOURCE_LIMIT") }; log("js_iterator_symbol_define",o.id); if old == nil { keyUnits+=1; o.symbolOrder.append(nil) } else if let a=old as? JSAccessor { jsAccessorUnits-=a.units }; o.iteratorSymbol=value }',
           '    func jsObjectDefineCallableIteratorAccessor(_ o:JSObj,_ mode:String,_ callback:JSCallback) throws { try jsCheck(o); let old=o.iteratorSymbol; let fresh=old == nil; if fresh && (o.properties.count+o.symbolProperties.count>=1000000 || keyUnits+1>1000000) { fatalError("RESOURCE_LIMIT") }; let prior=(old as? JSAccessor) ?? JSAccessor(getter:nil,setter:nil); let next=JSAccessor(getter:mode=="get" ? callback : prior.getter,setter:mode=="set" ? callback : prior.setter); if jsAccessorUnits-prior.units+next.units>1000000 { fatalError("RESOURCE_LIMIT") }; log("js_iterator_symbol_accessor",o.id); if fresh { keyUnits+=1; o.symbolOrder.append(nil) }; jsAccessorUnits+=next.units-prior.units; o.iteratorSymbol=next }',
           '    func jsPrimitiveGet(_ value:Dynamic,_ key:[UInt16]) throws -> Dynamic { let kind=try jsKind(value); if kind=="jsobject", case let .jsobject(o)=value.value { return try jsObjectGet(o,key) }; if kind=="jsnull" || kind=="jsundefined" { throw VMError.thrown("javascript.TypeError") }; if ["bool","i32","f64","bigint"].contains(kind) && !key.isEmpty && key.count<=7 && key.allSatisfy({ $0>=48 && $0<=57 }) && (key.count==1 || key[0] != 48) { return try jsPrimitiveGet(Dynamic('+text(repr(Type('text')))+',.text([])),key) }; if kind=="text", case let .text(str?)=value.value { if key==Array("length".utf16) { return Dynamic('+text(repr(Type('i32')))+',.i32(Int32(str.count))) }; if !key.isEmpty && key.count<=7 && key.allSatisfy({ $0>=48 && $0<=57 }) && (key.count==1 || key[0] != 48) { let index=key.reduce(0) { $0*10+Int($1-48) }; if index<str.count { return Dynamic('+text(repr(Type('text')))+',.text([str[index]])) }; if jsDefaultPrototype?.properties[key] == nil { return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; if let inherited=jsDefaultPrototype?.properties[key] as? Dynamic { return inherited } } }; throw VMError.unsupported("JavaScript primitive property requires prototype boxing") }',
           '    func jsRequireObject(_ v:Dynamic) throws -> JSObj { guard try jsKind(v)=="jsobject", case let .jsobject(o)=v.value else { throw VMError.thrown("javascript.TypeError") }; try jsCheck(o); return o }',
           '    func jsIteratorFromObject(_ o:JSObj) throws -> JSIter { try jsCheck(o); let next=try jsObjectGet(o,Array("next".utf16)); return try jsUserIteratorNew(o,{ [weak self] receiver in guard let heap=self else { throw VMError.unsupported("expired heap") }; return try heap.jsCall(next,Dynamic('+text(repr(Type('jsobject')))+',.jsobject(receiver)),[]) },{ [weak self] receiver in guard let heap=self else { throw VMError.unsupported("expired heap") }; let method=try heap.jsObjectGet(receiver,Array("return".utf16)); let kind=try heap.jsKind(method); if kind=="jsundefined" || kind=="jsnull" { return Dynamic('+text(repr(Type('jsobject')))+',.jsobject(receiver)) }; return try heap.jsCall(method,Dynamic('+text(repr(Type('jsobject')))+',.jsobject(receiver)),[]) },0) }',
           '    func jsUserIteratorNew(_ receiver:JSObj,_ next:@escaping (JSObj) throws -> Dynamic,_ close:((JSObj) throws -> Dynamic)?,_ captures:Int) throws -> JSIter { try jsCheck(receiver); if sequence>=10000 || jsIteratorUnits+1+captures>1000000 { fatalError("RESOURCE_LIMIT") }; sequence+=1; let it=JSIter(sequence,self,[]); it.receiver=receiver; it.next=next; it.close=close; jsIteratorUnits+=1+captures; log("js_user_iterator",receiver.id); return it }',
           '    func jsIteratorNext(_ it:JSIter) throws -> Dynamic { if it.owner !== self { throw VMError.thrown("INVALID_INPUT") }; log("js_iterator_next",it.id); if let next=it.next { if it.done { return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; let result=try next(it.receiver!); guard try jsKind(result)=="jsobject", case let .jsobject(o)=result.value else { throw VMError.thrown("javascript.TypeError") }; if try jsTruthy(jsObjectGet(o,Array("done".utf16))) { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; return try jsObjectGet(o,Array("value".utf16)) }; if let keys=it.symbolKeys { if it.done || it.index>=keys.count { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; let key=keys[it.index]; it.index+=1; return key }; if it.done || it.index>=it.keys.count { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',.jsundefined) }; let key=it.keys[it.index]; it.index+=1; return Dynamic('+text(repr(Type('text')))+',.text(key)) }',
           '    func jsIteratorDone(_ it:JSIter) throws -> Bool { if it.owner !== self { throw VMError.thrown("INVALID_INPUT") }; return it.done }',
           '    func jsIteratorClose(_ it:JSIter) throws { if it.owner !== self { throw VMError.thrown("INVALID_INPUT") }; log("js_iterator_close",it.id); let wasDone=it.done; it.done=true; if !wasDone, let close=it.close { let result=try close(it.receiver!); if try jsKind(result) != "jsobject" { throw VMError.thrown("javascript.TypeError") } }; it.done=true }',
           '    var addressCount=0; var addressEpoch:[ObjectIdentifier:Int]=[:]; var addressDead:Set<ObjectIdentifier>=[]',
           '    var ownedRoots:[ObjectIdentifier:ObjectIdentifier]=[:]; var ownedGraphs:[ObjectIdentifier:Set<ObjectIdentifier>]=[:]; var ownedEdges:[ObjectIdentifier:Set<String>]=[:]',
           '    func checkOwnedAlive(_ o:Obj) throws { let id=ObjectIdentifier(o); if ownedRoots[id] != nil && addressDead.contains(id) { throw VMError.thrown("c.UndefinedBehavior") } }',
           '    func ownedFields(_ o:Obj) throws -> [String] { '+''.join('if o.kind == '+text(cid)+' { return ['+', '.join(text(name) for name,t in fields.items() if t.kind=='ref')+'] }; ' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'throw VMError.thrown("UNSUPPORTED_OWNED_LAYOUT") }',
           '    func claimOwned(_ roots:[Obj?]) throws { var plans:[ObjectIdentifier:Set<ObjectIdentifier>]=[:], owners:[ObjectIdentifier:ObjectIdentifier]=[:], edges:[ObjectIdentifier:Set<String>]=[:]; for case let root? in roots { let rootID=ObjectIdentifier(root); if plans[rootID] != nil { continue }; var pending=[root], nodes=Set<ObjectIdentifier>(); while let obj=pending.popLast() { let id=ObjectIdentifier(obj); guard objects[id] === obj else { throw VMError.thrown("INVALID_INPUT") }; if addressDead.contains(id) { throw VMError.thrown("c.UndefinedBehavior") }; if !nodes.insert(id).inserted { throw VMError.thrown("ALIASED_SUBOBJECT") }; if let owner=ownedRoots[id] ?? owners[id], owner != rootID { throw VMError.thrown("SUBOBJECT_ALREADY_OWNED") }; owners[id]=rootID; for field in try ownedFields(obj) { guard case let .ref(child?)?=obj.fields[field], objects[ObjectIdentifier(child)] === child else { throw VMError.thrown("INVALID_INPUT") }; edges[id,default:[]].insert(field); pending.append(child) } }; if let old=ownedGraphs[rootID], old != nodes { throw VMError.thrown("OWNED_GRAPH_CHANGED") }; plans[rootID]=nodes }; ownedRoots.merge(owners) { _,new in new }; ownedGraphs.merge(plans) { _,new in new }; for (id,fields) in edges { ownedEdges[id,default:[]].formUnion(fields) } }',
           '    var sequence=0; var elements=0; var keyUnits=0; var events:[Event]=[]; var objects:[ObjectIdentifier:Obj]=[:]; var dictionaries:[ObjectIdentifier:Dict]=[:]; var arrays:[ObjectIdentifier:Arr]=[:]',
           '    var effects:[String:([Value]) throws -> Value]=[:]',
           '    func log(_ kind:String,_ id:Int,_ detail:String="",_ index:Int=0) { if events.count>=100000 { fatalError("RESOURCE_LIMIT") }; events.append(Event(kind:kind,id:id,detail:detail,index:index)) }',
           '    func objectClass(_ o:Obj?) throws -> String { guard let o=o else { throw VMError.thrown("java.lang.NullPointerException") }; return o.kind }',
           '    func allocate(_ kind:String,_ fields:[String:Value]) throws -> Obj? { if sequence>=10000 { fatalError("RESOURCE_LIMIT") }; sequence+=1; let o=Obj(sequence,kind,fields); objects[ObjectIdentifier(o)]=o; log("allocate",o.id,kind); return o }',
           '    func load(_ o:Obj?,_ field:String) throws -> Value { guard let o=o else { throw VMError.thrown("java.lang.NullPointerException") }; try checkOwnedAlive(o); log("load",o.id,field); return o.fields[field]! }',
           '    func store(_ o:Obj?,_ field:String,_ value:Value) throws { guard let o=o else { throw VMError.thrown("java.lang.NullPointerException") }; try checkOwnedAlive(o); if ownedEdges[ObjectIdentifier(o)]?.contains(field) == true { guard case let .ref(old?)?=o.fields[field], case let .ref(new?)=value, old === new else { throw VMError.thrown("OWNED_SUBOBJECT_REBIND") } }; log("store",o.id,field); o.fields[field]=value }',
           '    func dictNew(_ kind:String) throws -> Dict? { if sequence>=10000 { fatalError("RESOURCE_LIMIT") }; sequence+=1; let d=Dict(sequence,kind); dictionaries[ObjectIdentifier(d)]=d; log("dict_new",d.id); return d }',
           '    func dictLength(_ d:Dict?) throws -> Int32 { guard let d=d else { throw VMError.thrown("java.lang.NullPointerException") }; log("dict_length",d.id); return Int32(d.values.count) }',
           '    func dictKeyAt(_ d:Dict?,_ i:Int32) throws -> [Int32]? { guard let d=d else { throw VMError.thrown("java.lang.NullPointerException") }; if i<0 || Int(i)>=d.order.count { throw VMError.thrown("python.IndexError") }; log("dict_key_at",d.id,"",Int(i)); return d.order[Int(i)] }',
           '    func dictContains(_ d:Dict?,_ k:[Int32]?) throws -> Bool { guard let d=d else { throw VMError.thrown("java.lang.NullPointerException") }; log("dict_contains",d.id); return d.values[k!] != nil }',
           '    func dictGet(_ d:Dict?,_ k:[Int32]?) throws -> Value { guard let d=d else { throw VMError.thrown("java.lang.NullPointerException") }; let key=k!; guard let v=d.values[key] else { throw VMError.thrown("python.KeyError") }; log("dict_get",d.id); return v }',
           '    func dictSet(_ d:Dict?,_ k:[Int32]?,_ v:Value) throws { guard let d=d else { throw VMError.thrown("java.lang.NullPointerException") }; if d.kind=="dynamic", case let .dynamic(x)=v, x.tag=='+text(repr(Type('jssymbol')))+' { _=try jsKind(x) }; let key=k!; let fresh=d.values[key]==nil; if fresh && (elements>=1000000 || keyUnits+key.count>1000000) { fatalError("RESOURCE_LIMIT") }; log("dict_set",d.id); d.values[key]=v; if fresh { elements+=1; keyUnits+=key.count; d.order.append(key) } }',
           '    func dictDelete(_ d:Dict?,_ k:[Int32]?) throws { guard let d=d else { throw VMError.thrown("java.lang.NullPointerException") }; let key=k!; if d.values[key]==nil { throw VMError.thrown("python.KeyError") }; log("dict_delete",d.id); d.values.removeValue(forKey:key); d.order.removeAll { $0==key }; elements-=1; keyUnits-=key.count }',
           '    func mint(_ b:AnyObject,_ f:String?,_ i:Int64,_ kind:String) throws -> Addr? { let key=ObjectIdentifier(b); if addressDead.contains(key) { throw VMError.thrown("c.UndefinedBehavior") }; if addressCount>=10000 { fatalError("RESOURCE_LIMIT") }; addressCount+=1; return Addr(self,b,f,i,addressEpoch[key] ?? 0,kind) }',
           '    func addressCheck(_ p:Addr?) throws -> Int64 { guard let p=p else { throw VMError.thrown("c.UndefinedBehavior") }; if p.owner !== self { fatalError("foreign address") }; let key=ObjectIdentifier(p.base); if addressDead.contains(key) || (addressEpoch[key] ?? 0) != p.epoch { throw VMError.thrown("c.UndefinedBehavior") }; let n:Int64 = p.field == nil ? Int64((p.base as! Arr).values.count) : 1; if p.offset<0 || p.offset>n { throw VMError.thrown("c.UndefinedBehavior") }; return n }',
           '    func addressArray(_ a:Arr?,_ i:Int64) throws -> Addr? { guard let a=a else { throw VMError.thrown("c.UndefinedBehavior") }; if arrays[ObjectIdentifier(a)] !== a { fatalError("foreign array") }; if i<0 || i>Int64(a.values.count) { throw VMError.thrown("c.UndefinedBehavior") }; return try mint(a,nil,i,a.kind) }',
           '    func addressFieldKind(_ nominal:String,_ field:String) throws -> String { '+''.join('if nominal == '+text(cid)+' && field == '+text(name)+' { return '+text(t.kind)+' }; ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'throw VMError.thrown("INVALID_INPUT") }',
           '    func addressField(_ o:Obj?,_ f:String) throws -> Addr? { guard let o=o else { throw VMError.thrown("c.UndefinedBehavior") }; if objects[ObjectIdentifier(o)] !== o || o.fields[f] == nil { fatalError("invalid field") }; return try mint(o,f,0,addressFieldKind(o.kind,f)) }',
           '    func addressAdd(_ p:Addr?,_ d:Int64) throws -> Addr? { let n=try addressCheck(p); let a=p!; if d < -a.offset || d > n-a.offset { throw VMError.thrown("c.UndefinedBehavior") }; return try mint(a.base,a.field,a.offset+d,a.kind) }',
           '    func addressLoad(_ p:Addr?) throws -> Value { let n=try addressCheck(p); let a=p!; if a.offset==n { throw VMError.thrown("c.UndefinedBehavior") }; return try a.field == nil ? arrayLoad(a.base as? Arr,Int32(a.offset)) : load(a.base as? Obj,a.field!) }',
           '    func addressStore(_ p:Addr?,_ v:Value) throws { let n=try addressCheck(p); let a=p!; if a.offset==n { throw VMError.thrown("c.UndefinedBehavior") }; if let f=a.field { try store(a.base as? Obj,f,v) } else { try arrayStore(a.base as? Arr,Int32(a.offset),v) } }',
           '    func addressPair(_ a:Addr?,_ b:Addr?) throws { _ = try addressCheck(a); _ = try addressCheck(b); if a!.base !== b!.base || a!.field != b!.field { throw VMError.thrown("c.UnsupportedPointerComparison") } }',
           '    func addressEqual(_ a:Addr?,_ b:Addr?) throws -> Bool { if a == nil || b == nil { return a == nil && b == nil }; try addressPair(a,b); return a!.offset == b!.offset }',
           '    func addressLess(_ a:Addr?,_ b:Addr?) throws -> Bool { try addressPair(a,b); return a!.offset < b!.offset }',
           '    func addressDiff(_ a:Addr?,_ b:Addr?) throws -> Int64 { try addressPair(a,b); return a!.offset - b!.offset }',
           '    func addressInvalidate(_ b:Arr?) throws { guard let b=b, arrays[ObjectIdentifier(b)] === b else { fatalError("invalid address base") }; addressDead.insert(ObjectIdentifier(b)) }',
           '    func addressInvalidate(_ b:Obj?) throws { guard let b=b, objects[ObjectIdentifier(b)] === b else { fatalError("invalid address base") }; let id=ObjectIdentifier(b); if let root=ownedRoots[id] { guard root==id else { throw VMError.thrown("OWNED_SUBOBJECT_INVALIDATION") }; addressDead.formUnion(ownedGraphs[id]!) } else { addressDead.insert(id) } }',
           '    func arrayNew(_ kind:String,_ n:Int32) throws -> Arr? { if n<0 { throw VMError.thrown("java.lang.NegativeArraySizeException") }; if n>1000000 || elements+Int(n)>1000000 || sequence>=10000 { fatalError("RESOURCE_LIMIT") }; let value:Value; switch kind { case "bool": value = .bool(false); case "i32": value = .i32(0); case "i64": value = .i64(0); case "f64": value = .f64(0); case "text": value = .text(nil); case "unicode": value = .unicode(nil); case "ref": value = .ref(nil); case "array": value = .array(nil); case "dict": value = .dict(nil); case "address": value = .address(nil); case "dynamic": value = .dynamic(Dynamic('+text(repr(Type('bool')))+',.bool(false))); default: fatalError("INVALID_PROGRAM") }; sequence+=1; elements+=Int(n); let a=Arr(sequence,kind,Array(repeating:value,count:Int(n))); arrays[ObjectIdentifier(a)]=a; log("array_new",a.id,"",Int(n)); return a }',
           '    func arrayLength(_ a:Arr?) throws -> Int32 { guard let a=a else { throw VMError.thrown("java.lang.NullPointerException") }; log("array_length",a.id); return Int32(a.values.count) }',
           '    func check(_ a:Arr?,_ i:Int32) throws -> Arr { guard let a=a else { throw VMError.thrown("java.lang.NullPointerException") }; if i<0 || Int(i)>=a.values.count { throw VMError.thrown("java.lang.ArrayIndexOutOfBoundsException") }; return a }',
           '    func arrayLoad(_ a:Arr?,_ i:Int32) throws -> Value { let a=try check(a,i); log("array_load",a.id,"",Int(i)); return a.values[Int(i)] }',
           '    func arrayAppend(_ a:Arr?,_ v:Value) throws { guard let a=a else { throw VMError.thrown("java.lang.NullPointerException") }; if a.kind=="dynamic", case let .dynamic(x)=v, x.tag=='+text(repr(Type('jssymbol')))+' { _=try jsKind(x) }; if a.values.count>=1000000 || elements>=1000000 { fatalError("RESOURCE_LIMIT") }; log("array_append",a.id,"",a.values.count); a.values.append(v); elements+=1; let key=ObjectIdentifier(a); addressEpoch[key]=(addressEpoch[key] ?? 0)+1 }',
           '    func arrayPop(_ a:Arr?) throws { guard let a=a else { throw VMError.thrown("java.lang.NullPointerException") }; if a.values.isEmpty { throw VMError.thrown("java.lang.ArrayIndexOutOfBoundsException") }; log("array_pop",a.id,"",a.values.count-1); a.values.removeLast(); elements-=1; let key=ObjectIdentifier(a); addressEpoch[key]=(addressEpoch[key] ?? 0)+1 }',
           '    func arrayStore(_ a:Arr?,_ i:Int32,_ v:Value) throws { let a=try check(a,i); if a.kind=="dynamic", case let .dynamic(x)=v, x.tag=='+text(repr(Type('jssymbol')))+' { _=try jsKind(x) }; log("array_store",a.id,"",Int(i)); a.values[Int(i)]=v }',
           '}',
           'private func _matches(_ value:String,_ caught:String)->Bool { var t:String?=value; while let x=t { if x==caught { return true }; switch x { case "javascript.TypeError": t="javascript.Error"; case "java.lang.ArithmeticException", "java.lang.NullPointerException", "java.lang.NegativeArraySizeException": t="java.lang.RuntimeException"; case "java.lang.ArrayIndexOutOfBoundsException", "java.lang.StringIndexOutOfBoundsException": t="java.lang.IndexOutOfBoundsException"; case "java.lang.IndexOutOfBoundsException": t="java.lang.RuntimeException"; case "java.lang.RuntimeException": t="java.lang.Exception"; case "java.lang.Exception": t="java.lang.Throwable"; default: t=nil } }; return false }',
           'private func _text(_ s:[UInt16]?) throws -> [UInt16] { guard let s=s else { throw VMError.thrown("java.lang.NullPointerException") }; return s }',
           'private func _concat(_ a:[UInt16]?,_ b:[UInt16]?) throws -> [UInt16]? { let a=try _text(a); let b=try _text(b); if a.count+b.count>1000000 { fatalError("RESOURCE_LIMIT") }; return a+b }',
           'private func _charAt(_ s:[UInt16]?,_ i:Int32) throws -> Int32 { let s=try _text(s); if i<0 || Int(i)>=s.count { throw VMError.thrown("java.lang.StringIndexOutOfBoundsException") }; return Int32(s[Int(i)]) }',
           'private func _width(_ s:[UInt16],_ i:Int) -> Int { return s[i]>=0xd800 && s[i]<=0xdbff && i+1<s.count && s[i+1]>=0xdc00 && s[i+1]<=0xdfff ? 2 : 1 }',
           'private func _codePointLength(_ s:[UInt16]?) throws -> Int32 { let s=try _text(s); var i=0; var n:Int32=0; while i<s.count { i += _width(s,i); n += 1 }; return n }',
           'private func _codePointAt(_ s:[UInt16]?,_ index:Int32) throws -> [UInt16]? { let s=try _text(s); if index<0 { throw VMError.thrown("java.lang.StringIndexOutOfBoundsException") }; var i=0; var n:Int32=0; while i<s.count { let w=_width(s,i); if n==index { return Array(s[i..<i+w]) }; i+=w; n+=1 }; throw VMError.thrown("java.lang.StringIndexOutOfBoundsException") }',
           'private func _bytesConcat(_ a:[UInt8],_ b:[UInt8]) -> [UInt8] { if a.count+b.count>1000000 { fatalError("RESOURCE_LIMIT") }; return a+b }',
           'private func _unicodeConcat(_ a:[Int32]?,_ b:[Int32]?) throws -> [Int32]? { let a=a!; let b=b!; if a.count+b.count>1000000 { fatalError("RESOURCE_LIMIT") }; return a+b }',
           'private func _unicodeAt(_ s:[Int32]?,_ i:Int32) throws -> [Int32]? { let s=s!; var n=Int64(i); if n<0 { n+=Int64(s.count) }; if n<0 || n>=Int64(s.count) { throw VMError.thrown("python.IndexError") }; return [s[Int(n)]] }',
           'private func _div32(_ a:Int32,_ b:Int32) throws -> Int32 { if b == 0 { throw VMError.thrown("java.lang.ArithmeticException") }; if a == Int32.min && b == -1 { return Int32.min }; return a/b }',
           'private func _div64(_ a:Int64,_ b:Int64) throws -> Int64 { if b == 0 { throw VMError.thrown("java.lang.ArithmeticException") }; if a == Int64.min && b == -1 { return Int64.min }; return a/b }']
    lines.extend(['private func _f64Op(_ a:UInt64,_ b:UInt64,_ k:String) throws -> UInt64 { let x=Double(bitPattern:a), y=Double(bitPattern:b); if k=="f64Div" && y==0 { throw VMError.thrown("python.ZeroDivisionError") }; let z:Double; switch k { case "f64Add": z=x+y; case "f64Sub": z=x-y; case "f64Mul": z=x*y; case "f64Div": z=x/y; default: fatalError("INVALID_PROGRAM") }; return z.bitPattern }', 'private func _f64Compare(_ a:UInt64,_ b:UInt64,_ k:String) throws -> Bool { let x=Double(bitPattern:a), y=Double(bitPattern:b); switch k { case "f64Eq": return x==y; case "f64Lt": return x<y; case "f64Le": return x<=y; case "f64Gt": return x>y; case "f64Ge": return x>=y; default: fatalError("INVALID_PROGRAM") } }'])
    if has_bigint:
        lines.insert(0,'import BigInt')
        lines=[line.replace('f64(UInt64), text(', 'f64(UInt64), bigint(BigInt), text(').replace('case "i64": value = .i64(0); case "f64": value = .f64(0);', 'case "i64": value = .i64(0); case "f64": value = .f64(0); case "bigint": value = .bigint(BigInt(0));') for line in lines]
        lines.extend(['private func _big(_ x:BigInt) -> BigInt { if String(x.magnitude).count>4096 { fatalError("RESOURCE_LIMIT") }; return x }',
          'private func _bigDiv(_ a:BigInt,_ b:BigInt,_ kind:String) throws -> BigInt { if b==0 { throw VMError.thrown("python.ZeroDivisionError") }; var q=a/b; var r=a%b; if r != 0 && ((a<0) != (b<0)) { q-=1; r+=b }; return _big(kind=="floorDiv" ? q : r) }',
          'private func _bigIndex(_ i:BigInt) throws -> Int32 { if i<BigInt(Int32.min) || i>BigInt(Int32.max) { throw VMError.thrown("python.IndexError") }; return Int32(i.description)! }',
          'private func _unicodeAtBig(_ s:[Int32]?,_ i:BigInt) throws -> [Int32]? { if i<BigInt(Int32.min) || i>BigInt(Int32.max) { throw VMError.thrown("python.IndexError") }; return try _unicodeAt(s,Int32(i.description)!) }'])
    value_kinds=['bool','i32','i64','f64','text','unicode','bytes','ref','array','dict','address','dynamic','exception','jsobject','jsiterator']
    if has_bigint: value_kinds.append('bigint')
    for kind in value_kinds:
        lines.append('private func _as_'+kind+'(_ value:Value) -> '+names[kind]+' { if case let .'+kind+'(x)=value { return x }; fatalError("INVALID_PROGRAM") }')
    if effect_manifest is not None:
        lines.insert(0,'import CryptoKit');lines.insert(0,'import Foundation')
        lines.append('private func _checkedEffectValue(_ x: @autoclosure () throws -> Value,_ kind:String) throws -> Value { let value=try x(); switch (kind,value) { case ("bool",.bool), ("i32",.i32), ("i64",.i64): return value; case ("bytes",.bytes(let b)) where b.count <= 1000000: return value; default: throw VMError.thrown("INVALID_EFFECT_RESULT") } }')
        lines.append('private func _bindEffects(_ artifacts:[String:Data],_ adapters:[String:([Value]) throws -> Value],_ permissions:Set<String>) -> [String:([Value]) throws -> Value]? { if artifacts.count != '+str(len(effect_manifest['effects']))+' || adapters.count != '+str(len(effect_manifest['effects']))+' { return nil }; var result:[String:([Value]) throws -> Value]=[:]')
        for effect in effect_manifest['effects']:
            symbol=text(effect['symbol']);permission=text(effect['permission']);digest=text(effect['artifactSha256'])
            lines.append('    do { guard permissions.contains('+permission+'), let data=artifacts['+symbol+'], let adapter=adapters['+symbol+'] else { return nil }; if SHA256.hash(data:data).map({ String(format:"%02x",$0) }).joined() != '+digest+' { return nil }; result['+symbol+']=adapter }')
        lines.extend(['    return result','}'])
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        lines.append('private func _globalCheck(_ heap:Heap,_ name:String,_ value:Value) throws -> Value { switch name {')
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False);lines.append('  case '+name+':')
            if kind=='dynamic':
                lines.append('    guard case let .dynamic(d)=value else { throw VMError.thrown("INVALID_GLOBAL") }')
                if declaration.get('constraint')=='js-object-or-nullish': lines.append('    guard ['+', '.join(text(repr(Type(k))) for k in ('jsobject','jsnull','jsundefined'))+'].contains(d.tag) else { throw VMError.thrown("INVALID_GLOBAL") }')
                lines.append('    switch (d.tag,d.value) {')
                for k in ('jsnull','jsundefined','bool','i32','i64','f64'):
                    lines.append('    case ('+text(repr(Type(k)))+', .'+k+'): return value')
                lines.append('    case ('+text(repr(Type('text')))+', .text(let x?)) where x.count<=1000000: return value')
                lines.append('    case ('+text(repr(Type('jsobject')))+', .jsobject), ('+text(repr(Type('jsfunction')))+', .jsfunction), ('+text(repr(Type('jssymbol')))+', .jssymbol): _ = try heap.jsKind(d); return value')
                if has_bigint: lines.append('    case ('+text(repr(Type('bigint')))+', .bigint(let x)): _ = _big(x); return value')
                lines.append('    default: throw VMError.thrown("INVALID_GLOBAL") }')
            elif kind=='bigint': lines.append('    if case let .bigint(x)=value { return .bigint(_big(x)) }; throw VMError.thrown("INVALID_GLOBAL")')
            elif kind in ('bool','i32','i64','f64'): lines.append('    if case .'+kind+' = value { return value }; throw VMError.thrown("INVALID_GLOBAL")')
            elif kind=='bytes': lines.append('    if case let .bytes(x)=value, x.count<=1000000 { return value }; throw VMError.thrown("INVALID_GLOBAL")')
            elif kind=='text': lines.append('    if case let .text(x)=value { '+('if x == nil { return value }; ' if nullable else '')+'if let a=x, a.count<=1000000 { return value } }; throw VMError.thrown("INVALID_GLOBAL")')
            else: lines.append('    if case let .unicode(x)=value { '+('if x == nil { return value }; ' if nullable else '')+'if let a=x, a.count<=1000000 && a.allSatisfy({ $0>=0 && $0<=1114111 }) { return value } }; throw VMError.thrown("INVALID_GLOBAL")')
        lines.extend(['  default: throw VMError.thrown("INVALID_GLOBAL")','} }',
          'public final class ArrayHandle { fileprivate let owner:Heap; fileprivate let value:Arr; fileprivate init(_ owner:Heap,_ value:Arr) { self.owner=owner; self.value=value } }',
          'public final class AddressHandle { fileprivate let owner:Heap; fileprivate let value:Addr; fileprivate init(_ owner:Heap,_ value:Addr) { self.owner=owner; self.value=value } }',
          'public final class DictionaryHandle { fileprivate let owner:Heap; fileprivate let value:Dict; fileprivate init(_ owner:Heap,_ value:Dict) { self.owner=owner; self.value=value } }',
          'public final class ObjectHandle { fileprivate let owner:Heap; fileprivate let value:Obj; fileprivate init(_ owner:Heap,_ value:Obj) { self.owner=owner; self.value=value } }',
          'public final class ProjectState { fileprivate let heap=Heap(); fileprivate var globals:[String:Value]=[:]; fileprivate let contract='+text(contract),
          '  public init(_ initial:[String:Value]) throws { if initial.count != '+str(len(global_manifest['globals']))+' { throw VMError.thrown("INVALID_GLOBAL") }'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);lines.append('    do { guard let value=initial['+name+'] else { throw VMError.thrown("INVALID_GLOBAL") }; globals['+name+']=try _globalCheck(heap,'+name+',value) }')
        lines.extend(['  }', '  fileprivate func read(_ name:String) throws -> Value { guard let value=globals[name] else { throw VMError.thrown("INVALID_GLOBAL") }; heap.log("global_load",0,name); return value }', '  fileprivate func write(_ name:String,_ value:Value) throws { let v=try _globalCheck(heap,name,value); heap.log("global_store",0,name); globals[name]=v }', '}'])
    if has_cfg_jump: lines.extend(['private struct _CfgJump: Error { let target: String; let args: [Any] }','private struct _StateRef { let get: () -> Any }','private func _resolveSlot(_ value: Any) -> Any { (value as? _StateRef)?.get() ?? value }','private struct _ReturnSignal: Error { let value: Any }'])
    for fn in functions.values():
        scope={};params=[]
        for p in fn['params']: scope[p['id']]=p['type'];params.append('_ '+v(p['id'])+': '+typename(p['type']))
        lines.append('private func _f'+fn['id']+'(_ _heap: Heap'+''.join(', '+p for p in params)+(', _ _state:ProjectState' if global_manifest is not None else '')+') throws -> '+typename(fn['returns'])+' {')
        if has_cfg_jump: lines.append('    do {')
        lines.extend(lower(fn['body'],scope,'        ' if has_cfg_jump else '    ',required=True))
        if has_cfg_jump: lines.extend(['        fatalError("unreachable region end")','    } catch let signal as _ReturnSignal { return signal.value as! '+typename(fn['returns'])+' }'])
        lines.append('}')
    args=['_ '+v(op['id'])+': '+typename(op['type']) for op in inputs]
    execute_args=list(args)
    if global_manifest is not None: execute_args+=['_ _state:ProjectState']
    lines.append('private func _execute(_ _heap: Heap'+''.join(', '+a for a in execute_args)+') throws -> Value {')
    if has_cfg_jump: lines.append('    do {')
    lines.extend(lower(instructions,{},'        ' if has_cfg_jump else '    ',top=True,required=True))
    if has_cfg_jump: lines.extend(['        fatalError("unreachable region end")','    } catch let signal as _ReturnSignal { return signal.value as! Value }'])
    lines.append('}')
    values=', '.join(v(op['id'])+(('?.value' if op['type'].nullable else '.value') if op['type'].kind in ('ref','dict','array','address') else '') for op in inputs)
    args=['_ '+v(op['id'])+': '+(('ObjectHandle' if op['type'].kind=='ref' else 'DictionaryHandle' if op['type'].kind=='dict' else 'AddressHandle' if op['type'].kind=='address' else 'ArrayHandle')+('?' if op['type'].nullable else '') if op['type'].kind in ('ref','dict','array','address') else typename(op['type'])) for op in inputs]
    if global_manifest is not None: args+=['_ projectState:ProjectState']
    if effect_manifest is not None: args+=['_ effectArtifacts:[String:Data]','_ effectAdapters:[String:([Value]) throws -> Value]','_ effectPermissions:Set<String>']
    lines.append('public func run('+', '.join(args)+') -> Outcome {')
    for op in inputs:
        kind=op['type'].kind;arg=v(op['id'])
        if kind=='bigint': lines.append('    _ = _big('+arg+')')
        if kind=='bytes': lines.append('    if '+arg+'.count>1000000 { return Outcome(result:.failure(.thrown("INVALID_INPUT")),events:[]) }')
        if kind in ('text','unicode'):
            if not op['type'].nullable: lines.append('    if '+arg+' == nil { return Outcome(result:.failure(.thrown("INVALID_INPUT")),events:[]) }')
            lines.append('    if let value='+arg+' { if value.count>1000000 { return Outcome(result:.failure(.thrown("INVALID_INPUT")),events:[]) }'+('; if value.contains(where: { $0<0 || $0>1114111 }) { return Outcome(result:.failure(.thrown("INVALID_INPUT")),events:[]) }' if kind=='unicode' else '')+' }')
    if global_manifest is not None: lines.append('    if projectState.contract != '+text(contract)+' { return Outcome(result:.failure(.thrown("INVALID_GLOBAL")),events:[]) }; let _state=projectState; let heap=projectState.heap; let eventStart=heap.events.count')
    else: lines.append('    let heap=Heap()')
    for op in inputs:
        if op['type'].kind=='ref':
            arg=v(op['id']);allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
            lines.append('    '+('if let '+arg+'='+arg+' { ' if op['type'].nullable else '')+'if '+arg+'.owner !== heap || !['+', '.join(text(cid) for cid in allowed)+'].contains('+arg+'.value.kind) { return Outcome(result:.failure(.thrown("INVALID_INPUT")),events:[]) }'+(' }' if op['type'].nullable else ''))
    for op in inputs:
        if op['type'].kind=='dict':
            arg=v(op['id']);lines.append('    '+('if let '+arg+'='+arg+' { ' if op['type'].nullable else '')+'if '+arg+'.owner !== heap || '+arg+'.value.kind != '+text(dict_kind(op['type'].element))+' { return Outcome(result:.failure(.thrown("INVALID_INPUT")),events:[]) }'+(' }' if op['type'].nullable else ''))
    for op in inputs:
        if op['type'].kind=='array':
            arg=v(op['id']);lines.append('    '+('if let '+arg+'='+arg+' { ' if op['type'].nullable else '')+'if '+arg+'.owner !== heap || '+arg+'.value.kind != '+text(op['type'].element.kind)+' { return Outcome(result:.failure(.thrown("INVALID_INPUT")),events:[]) }'+(' }' if op['type'].nullable else ''))
    for op in inputs:
        if op['type'].kind=='address':
            arg=v(op['id']);lines.append('    '+('if let '+arg+'='+arg+' { ' if op['type'].nullable else '')+'if '+arg+'.owner !== heap || '+arg+'.value.owner !== heap || '+arg+'.value.kind != '+text(op['type'].element.kind)+' { return Outcome(result:.failure(.thrown("INVALID_INPUT")),events:[]) }'+(' }' if op['type'].nullable else ''))
    if effect_manifest is not None: lines.append('    guard let effects=_bindEffects(effectArtifacts,effectAdapters,effectPermissions) else { return Outcome(result:.failure(.thrown("INVALID_EFFECT_BINDING")),events:[]) }; let previousEffects=heap.effects; heap.effects=effects; defer { heap.effects=previousEffects }')
    if global_manifest is not None: lines.append('    let previousGraph=heap.callbackGraph; heap.callbackGraph='+text(graph_id)+'; defer { heap.callbackGraph=previousGraph }')
    claim=''
    if _owned_aggregate:
        roots=[v(op['id'])+'?.value' for op in inputs if op['type'].kind=='ref' and op['type'].nullable]
        claim='try heap.claimOwned(['+', '.join(roots)+']); '
    lines.extend([ '    do { '+claim+'let result=try _execute(heap'+(' , '+values if values else '')+(', _state' if global_manifest is not None else '')+'); return Outcome(result:.success(result),events:heap.events) }', '    catch let e as VMError { return Outcome(result:.failure(e),events:heap.events) }', '    catch { fatalError("unexpected error") }', '}'])
    for i,line in enumerate(lines):
        if 'func jsSetPrototype(_ o:JSObj,' in line: line=line.replace('try jsCheck(o);','try jsCheck(o); if o.intrinsic != nil { throw VMError.unsupported("JavaScript intrinsic prototype mutation") };',1)
        if any(x in line for x in ('func jsObjectGet(_ o:JSObj,','func jsObjectHas(_ o:JSObj,','func jsObjectSet(_ o:JSObj,')): line=line.replace('while let node=x {','while let node=x { try jsVisibleKey(node,key);',1)
        if any(x in line for x in ('func jsObjectGetIteratorSymbol(_ o:JSObj)','func jsObjectHasIteratorSymbol(_ o:JSObj)','func jsObjectSetIteratorSymbol(_ o:JSObj,')): line=line.replace('while let node=x {','while let node=x { try jsVisible(node);',1)
        if any(x in line for x in ('func jsObjectSet(_ o:JSObj,','func jsPropertyFresh(_ o:JSObj,')): line=line.replace('try jsCheck(o);','try jsCheck(o); try jsCheckWrapperKey(o,key);',1)
        if 'func jsObjectDelete(_ o:JSObj,' in line: line=line.replace('try jsCheck(o); log("js_property_delete",o.id);','try jsCheck(o); if o.intrinsic != nil { throw VMError.unsupported("JavaScript intrinsic descriptor") }; log("js_property_delete",o.id); if jsWrapperFixed(o,key) { return false };',1)
        if any(x in line for x in ('func jsObjectSetIteratorSymbol(_ o:JSObj,','func jsObjectDefineIteratorSymbol(_ o:JSObj,','func jsObjectDefineCallableIteratorAccessor(_ o:JSObj,','func jsObjectDeleteIteratorSymbol(_ o:JSObj)')): line=line.replace('try jsCheck(o);','try jsCheck(o); try jsRejectWrapperMutation(o);',1)
        if 'func jsObjectHasOwnIteratorSymbol(_ o:JSObj)' in line or 'func jsObjectKeys(_ o:JSObj)' in line: line=line.replace('try jsCheck(o);','try jsCheck(o); try jsVisible(o);',1)
        if 'func jsCallBuiltin(' in line:
            line=line.replace('return Dynamic('+text(repr(Type('text')))+',.text(Array(("[object "+labels[rk]!+"]").utf16)))', 'var label=labels[rk]!; if rk=="jsobject", case let .jsobject(o)=receiver.value { if let intrinsic=o.intrinsic { label=intrinsic } else if let boxed=o.boxed { label=labels[try jsKind(boxed)]! } }; return Dynamic('+text(repr(Type('text')))+',.text(Array(("[object "+label+"]").utf16)))',1)
            line=line.replace('log("js_property_has",o.id); return Dynamic', 'try jsVisible(o); log("js_property_has",o.id); return Dynamic',1)
        lines[i]=line
    if global_manifest is not None: lines=[line.replace('events:heap.events)', 'events:Array(heap.events[eventStart...]))') for line in lines]
    return '\n'.join(lines)+'\n'
