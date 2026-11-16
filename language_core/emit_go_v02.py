"""Experimental Go lowering for primitive P/0.2 functions and control flow.

The output has no external source/provenance dependency. Region completion
uses Go panic/recover internally and is not an external exception ABI.
"""
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_go(program, *, effect_manifest=None, global_manifest=None, _shared_js=False, _callback_graph=None):
    if type(_shared_js) is not bool: fail('INVALID_FORMAT','Go shared JavaScript runtime')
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','Go shared global type')
    import json
    pending=[program];has_js=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if isinstance(item.get('op'),str) and item['op'].startswith('js'): has_js=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    has_f64='"f64"' in json.dumps(program,sort_keys=True) or global_manifest is not None and any(x['type']['kind']=='f64' for x in global_manifest['globals'])
    has_bigint='"bigint"' in json.dumps(program,sort_keys=True) or global_manifest is not None and any(x['type']['kind']=='bigint' for x in global_manifest['globals'])
    has_js |= _shared_js or global_manifest is not None and any(x['type']['kind']=='dynamic' for x in global_manifest['globals']);has_f64 |= has_js;has_bigint |= has_js
    classes, instructions = materialize(program)
    reject_dict_abi(instructions,allow_scalar_handles=global_manifest is not None,allow_object_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','Go address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','Go array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs=[op for op in instructions if op['op']=='input']
    types={'bool':'bool','i32':'int32','i64':'int64','text':'*Text','unicode':'*Unicode','bytes':'string','bigint':'*big.Int','f64':'F64','ref':'*Obj','array':'*Arr','dict':'*Dict','address':'*Addr','dynamic':'Dynamic','exception':'*PException','unit':'','jsobject':'*JSObj','jsiterator':'*JSIter','jsundefined':'any','jsnull':'any'}
    def typename(t):
        if t.kind not in types: fail('UNSUPPORTED_FEATURE','Go 0.2 value type')
        return types[t.kind]
    def v(key): return '_v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind+('?' if t.nullable else '')
    def go_string(value): return 'string([]byte{'+', '.join(str(x) for x in value.encode('utf-8'))+'})'
    def terminal(region):
        if not region: return False
        op=region[-1]
        if op['op'] in ('return','returnUnit','throw','throwValue','cfgJump'): return True
        if op['op'] in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard'): return terminal(op['body'])
        if op['op']=='if': return terminal(op['then']) and terminal(op['else'])
        if op['op']=='cfgUnit': return cfg_terminates(op,terminal)
        if op['op']=='try':
            handlers=op['handlers'].values() if isinstance(op['handlers'],dict) else (h['body'] for h in op['handlers'])
            return terminal(op['finally']) or (terminal(op['body']) and all(terminal(h) for h in handlers))
        return False
    pending=[instructions];has_cfg_jump=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard'): has_cfg_jump=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False,required=False,in_try=False):
        nonlocal sequence
        lines=[]
        def define(t,key,expression):
            lines.append(indent+'var '+v(key)+' '+typename(t)+' = '+expression)
            lines.append(indent+'_ = '+v(key));scope[key]=t
        for index,op in enumerate(region):
            kind=op['op']
            if kind in ('input','function'):
                if not top: fail('UNSUPPORTED_FEATURE','Go 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Go 0.2 nonterminal return')
                if in_try: lines.append(indent+'panic(completion{value:'+ (v(op['value']) if kind=='return' else 'nil') +'})')
                else: lines.append(indent+('return '+v(op['value']) if kind=='return' else 'return nil' if top else 'return'))
                continue
            if kind=='stateScope':
                lines.append(indent+'{')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type']; lines.append(indent+'\t_s'+slot['id']+' := '+v(slot['initial']));lines.append(indent+'\t_ = _s'+slot['id'])
                lines.extend(lower(op['body'],dict(scope),indent+'\t',top=top,in_try=in_try));lines.append(indent+'}');continue
            if kind=='stateGet':
                define(slot_types[op['slot']],op['id'],'_s'+op['slot']);continue
            if kind=='stateSet':
                lines.append(indent+'_s'+op['slot']+' = '+v(op['value']));continue
            if kind=='cfgJump':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Go 0.2 nonterminal CFG jump')
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['slotRef{get:func() any { return _s'+refs[i]+' }}' if i in refs else v(x) for i,x in enumerate(op['args'])]
                lines.append(indent+'panic(cfgJump{target:'+go_string(op['target'])+',args:[]any{'+', '.join(args)+'}})');continue
            if kind=='throwValue':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Go 0.2 nonterminal throw')
                lines.append(indent+'panic(vmThrow{kind:'+v(op['value'])+'.kind,payload:'+v(op['value'])+'})');continue
            if kind=='throw':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Go 0.2 nonterminal throw')
                lines.append(indent+'panic(vmThrow{kind:'+go_string(op['type'])+'})');continue
            if kind=='jsIteratorGuard':
                iterator=v(op['iterator']);lines.append(indent+'func() {');lines.append(indent+'\tdefer func() {');lines.append(indent+'\t\tif original := recover(); original != nil {');lines.append(indent+'\t\t\tif _, ok := original.(vmThrow); ok {');lines.append(indent+'\t\t\t\tfunc() { defer func() { if closeError := recover(); closeError != nil { if _, ok := closeError.(vmThrow); !ok { panic(closeError) } } }(); if !_heap.jsIteratorDone('+iterator+') { _heap.jsIteratorClose('+iterator+') } }()');lines.append(indent+'\t\t\t} else if jump, ok := original.(cfgJump); ok {');lines.append(indent+'\t\t\t\tif jump.target != '+go_string(op['continueTarget'])+' && !_heap.jsIteratorDone('+iterator+') { _heap.jsIteratorClose('+iterator+') }');lines.append(indent+'\t\t\t} else if _, ok := original.(completion); ok {');lines.append(indent+'\t\t\t\tif !_heap.jsIteratorDone('+iterator+') { _heap.jsIteratorClose('+iterator+') }');lines.append(indent+'\t\t\t}');lines.append(indent+'\t\t\tpanic(original)');lines.append(indent+'\t\t}');lines.append(indent+'\t}()');lines.extend(lower(op['body'],dict(scope),indent+'\t',top=top,in_try=True));lines.append(indent+'}()');continue
            if kind=='jsIteratorGuardThrow':
                lines.append(indent+'func() {');lines.append(indent+'\tdefer func() {');lines.append(indent+'\t\tif original := recover(); original != nil {');lines.append(indent+'\t\t\tif _, ok := original.(vmThrow); ok {');lines.append(indent+'\t\t\t\tfunc() { defer func() { if closeError := recover(); closeError != nil { if _, ok := closeError.(vmThrow); !ok { panic(closeError) } } }(); if !_heap.jsIteratorDone('+v(op['iterator'])+') { _heap.jsIteratorClose('+v(op['iterator'])+') } }()');lines.append(indent+'\t\t\t}');lines.append(indent+'\t\t\tpanic(original)');lines.append(indent+'\t\t}');lines.append(indent+'\t}()');lines.extend(lower(op['body'],dict(scope),indent+'\t',top=top,in_try=True));lines.append(indent+'}()');continue
            if kind=='try':
                lines.append(indent+'func() {')
                lines.append(indent+'\tdefer func() {')
                lines.extend(lower(op['finally'],dict(scope),indent+'\t\t',top=top,in_try=True))
                lines.append(indent+'\t}()')
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(item['type'],item['body'],True,item.get('bind')) for item in op['handlers']]
                if handlers:
                    lines.append(indent+'\tdefer func() {')
                    lines.append(indent+'\t\tif _panic := recover(); _panic != nil {')
                    lines.append(indent+'\t\t\t_error, _ok := _panic.(vmThrow); if !_ok { panic(_panic) }')
                    for i,(name,body,polymorphic,bind) in enumerate(handlers):
                        test='_matchesThrow(_error, '+go_string(name)+')' if polymorphic else '_error.kind == '+go_string(name)
                        lines.append(indent+'\t\t\t'+('if' if i==0 else '} else if')+' '+test+' {');local=dict(scope)
                        if bind is not None:
                            lines.append(indent+'\t\t\t\tif _error.payload==nil { panic("exception payload unavailable") }');lines.append(indent+'\t\t\t\t'+v(bind)+' := _error.payload; _ = '+v(bind));local[bind]=Type('exception')
                        lines.extend(lower(body,local,indent+'\t\t\t\t',top=top,in_try=True))
                    lines.append(indent+'\t\t\t} else { panic(_panic) }')
                    lines.append(indent+'\t\t}')
                    lines.append(indent+'\t}()')
                lines.extend(lower(op['body'],dict(scope),indent+'\t',top=top,in_try=True))
                lines.append(indent+'}()');continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Go 0.2 unreachable continuation')
                lines.append(indent+'if '+v(op['condition'])+' {');lines.extend(lower(op['then'],dict(scope),indent+'\t',top=top,in_try=in_try));lines.append(indent+'} else {');lines.extend(lower(op['else'],dict(scope),indent+'\t',top=top,in_try=in_try));lines.append(indent+'}');continue
            if kind=='loop':
                local=dict(scope)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;lines.append(indent+'var '+v(item['id'])+' '+typename(t)+' = '+v(item['initial']));lines.append(indent+'_ = '+v(item['id']))
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Go 0.2 unconditional loop condition completion')
                lines.append(indent+'for {');lines.extend(lower(op['condition'],local,indent+'\t',top=top,in_try=in_try));lines.append(indent+'\tif !'+v(op['test'])+' { break }')
                body_scope=dict(local);lines.extend(lower(op['body'],body_scope,indent+'\t',top=top,in_try=in_try))
                if op['state'] and not terminal(op['body']): lines.append(indent+'\t'+', '.join(v(x['id']) for x in op['state'])+' = '+', '.join(v(x) for x in op['next']))
                lines.append(indent+'}')
                for item in op['state']: define(local[item['id']],item['result'],v(item['id']))
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']) and not (kind=='cfgUnit' and index==len(region)-1 and terminal([op])): fail('UNSUPPORTED_FEATURE','Go 0.2 CFG without normal exit')
                for block in op['blocks']:
                    for param in block['params']:
                        lines.append(indent+'var '+v(param['id'])+' '+typename(param['type']));lines.append(indent+'_ = '+v(param['id']))
                if kind=='cfg':
                    lines.append(indent+'var '+v(op['id'])+' '+typename(op['type']))
                    lines.append(indent+'_ = '+v(op['id']))
                def edge(target,args,level):
                    params=blocks[target]['params']; out=[]
                    if params: out.append(level+', '.join(v(p['id']) for p in params)+' = '+', '.join(v(x) for x in args))
                    out.extend([level+'_pc'+uid+' = '+str(numbers[target]),level+'continue _cfg'+uid]);return out
                entry=blocks[op['entry']]
                if entry['params']: lines.append(indent+', '.join(v(p['id']) for p in entry['params'])+' = '+', '.join(v(x) for x in op['args']))
                if has_cfg_jump:
                    lines.extend([indent+'_pc'+uid+' := '+str(numbers[op['entry']]),indent+'_done'+uid+' := false',indent+'for !_done'+uid+' {',indent+'\tfunc() {',indent+'\t\tdefer func() {',indent+'\t\t\tif _panic := recover(); _panic != nil {',indent+'\t\t\t\t_jump, _ok := _panic.(cfgJump); if !_ok { panic(_panic) }',indent+'\t\t\t\tswitch _jump.target {'])
                    for block in op['blocks']:
                        level=indent+'\t\t\t\t';lines.append(level+'case '+go_string(block['id'])+':')
                        for i,param in enumerate(block['params']): lines.append(level+'\t'+v(param['id'])+' = _resolveSlot(_jump.args['+str(i)+']).('+typename(param['type'])+')')
                        lines.append(level+'\t_pc'+uid+' = '+str(numbers[block['id']]))
                    lines.extend([indent+'\t\t\t\tdefault: panic(_panic)',indent+'\t\t\t\t}',indent+'\t\t\t}',indent+'\t\t}()',indent+'\t\tswitch _pc'+uid+' {'])
                    def jump_edge(target,args,level):
                        params=blocks[target]['params'];out=[]
                        if params: out.append(level+', '.join(v(p['id']) for p in params)+' = '+', '.join(v(x) for x in args))
                        out.extend([level+'_pc'+uid+' = '+str(numbers[target]),level+'return']);return out
                    for block in op['blocks']:
                        local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});lines.append(indent+'\t\tcase '+str(numbers[block['id']])+':')
                        lines.extend(lower(block['body'],local,indent+'\t\t\t',top=top,in_try=True));term=block['term'];level=indent+'\t\t\t'
                        if terminal(block['body']): pass
                        elif term['kind']=='yield': lines.extend([level+v(op['id'])+' = '+v(term['value']),level+'_done'+uid+' = true',level+'return'])
                        elif term['kind']=='yieldUnit': lines.extend([level+'_done'+uid+' = true',level+'return'])
                        elif term['kind']=='jump': lines.extend(jump_edge(term['target'],term['args'],level))
                        else:
                            lines.append(level+'if '+v(term['condition'])+' {');lines.extend(jump_edge(term['trueTarget'],term['trueArgs'],level+'\t'));lines.append(level+'} else {');lines.extend(jump_edge(term['falseTarget'],term['falseArgs'],level+'\t'));lines.append(level+'}')
                    lines.extend([indent+'\t\tdefault: panic("invalid CFG program counter")',indent+'\t\t}',indent+'\t}()',indent+'}'])
                    if terminal([op]): lines.append(indent+'panic("unreachable CFG exit")')
                    if kind=='cfg': scope[op['id']]=op['type']
                    continue
                lines.append(indent+'_pc'+uid+' := '+str(numbers[op['entry']]))
                if any(not terminal(block['body']) for block in op['blocks']): lines.append(indent+'_cfg'+uid+':')
                lines.extend([indent+'for {',indent+'\tswitch _pc'+uid+' {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});lines.append(indent+'\tcase '+str(numbers[block['id']])+':')
                    lines.extend(lower(block['body'],local,indent+'\t\t',top=top,in_try=in_try));term=block['term'];level=indent+'\t\t'
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': lines.extend([level+v(op['id'])+' = '+v(term['value']),level+'break _cfg'+uid])
                    elif term['kind']=='yieldUnit': lines.append(level+'break _cfg'+uid)
                    elif term['kind']=='jump': lines.extend(edge(term['target'],term['args'],level))
                    else:
                        lines.append(level+'if '+v(term['condition'])+' {');lines.extend(edge(term['trueTarget'],term['trueArgs'],level+'\t'));lines.append(level+'} else {');lines.extend(edge(term['falseTarget'],term['falseArgs'],level+'\t'));lines.append(level+'}')
                lines.extend([indent+'\tdefault: panic("invalid CFG program counter")',indent+'\t}',indent+'}'])
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];typename(t);scope[op['id']]=t
                lines.append(indent+'var '+v(op['id'])+' '+typename(t));lines.append(indent+'switch _heap.objectClass('+v(op['receiver'])+') {')
                for nominal,callee in sorted(op['candidates'].items()):
                    args=', '.join([v(op['receiver'])]+[v(x) for x in op['args']]);lines.append(indent+'case '+go_string(nominal)+': '+v(op['id'])+' = _f'+callee+'(_heap, '+args+')')
                lines.append(indent+'default: panic("invalid virtual target")');lines.append(indent+'}');lines.append(indent+'_ = '+v(op['id']));continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expression='_globalRead(_heap, '+go_string(op['name'])+').('+typename(t)+')'
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                lines.append(indent+'_globalWrite(_heap, '+go_string(op['name'])+', '+v(op['value'])+')');continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];expression='_effectValue(_heap.effects['+go_string(op['symbol'])+']([]any{'+', '.join(v(x) for x in op['args'])+'}), '+go_string(t.kind)+').('+typename(t)+')'
            elif kind=='const':
                t=op['type'];typename(t)
                if t.kind=='unit': fail('UNSUPPORTED_FEATURE','Go 0.2 constant')
                value=op['value'];expression='_bigParse('+go_string(str(value))+')' if t.kind=='bigint' else 'nil' if t.kind in ('text','unicode','ref','array','address') else ('true' if value else 'false') if t.kind=='bool' else str(value)
            elif kind=='text': t=Type('text');expression='&Text{Units: []uint16{'+', '.join(str(x) for x in op['units'])+'}}'
            elif kind=='f64': t=Type('f64');expression='F64(0x'+op['bits']+')'
            elif kind=='f64Neg': t=Type('f64');expression='F64(uint64('+v(op['value'])+') ^ (uint64(1)<<63))'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expression=('_f64Compare' if t.kind=='bool' else '_f64Op')+'('+v(op['left'])+', '+v(op['right'])+', '+go_string(kind)+')'
            elif kind=='bigintToIndex': t=Type('i32');expression='_bigIndex('+v(op['value'])+')'
            elif kind=='i64ToI32': t=Type('i32');expression='int32('+v(op['value'])+')'
            elif kind=='i32ToI64': t=Type('i64');expression='int64('+v(op['value'])+')'
            elif kind=='i32ToBigint': t=Type('bigint');expression='big.NewInt(int64('+v(op['value'])+'))'
            elif kind=='unicodeAtBig': t=Type('unicode');expression='_unicodeAtBig('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='bytes': t=Type('bytes');expression='string([]byte{'+', '.join(str(x) for x in op['units'])+'})'
            elif kind=='bytesConcat': t=Type('bytes');expression='_bytesConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='bytesLength': t=Type('i32');expression='int32(len('+v(op['text'])+'))'
            elif kind=='bytesToUnicode': t=Type('unicode');expression='_bytesUnicode('+v(op['text'])+')'
            elif kind=='unicode': t=Type('unicode');expression='&Unicode{Points: []int32{'+', '.join(str(x) for x in op['points'])+'}}'
            elif kind=='concat': t=Type('text');expression='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');expression='int32(len(_text('+v(op['text'])+').Units))'
            elif kind=='charAt': t=Type('i32');expression='_charAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textUnitAt': t=Type('text');expression='&Text{Units: []uint16{uint16(_charAt('+v(op['text'])+', '+v(op['index'])+'))}}'
            elif kind=='codePointLength': t=Type('i32');expression='_codePointLength('+v(op['text'])+')'
            elif kind=='codePointAt': t=Type('text');expression='_codePointAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textOrElse': t=Type('text');expression='_textOrElse('+v(op['text'])+', '+v(op['fallback'])+')'
            elif kind=='textEquals': t=Type('bool');expression='_textEqual(_text('+v(op['left'])+'), '+v(op['right'])+')'
            elif kind=='unicodeConcat': t=Type('unicode');expression='_unicodeConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='unicodeLength': t=Type('i32');expression='int32(len('+v(op['text'])+'.Points))'
            elif kind=='unicodeAt': t=Type('unicode');expression='_unicodeAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='unicodeEquals': t=Type('bool');expression='_unicodeEqual('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='exceptionNew': t=Type('exception');expression='&PException{kind:'+go_string(op['name'])+', ancestors:[]string{'+', '.join(go_string(x) for x in op['ancestors'])+'}, message:append([]int32{}, '+v(op['message'])+'.Points...)}'
            elif kind=='exceptionMessage': t=Type('unicode');expression='&Unicode{Points:append([]int32{}, '+v(op['value'])+'.message...)}'
            elif kind=='exceptionIs': t=Type('bool');expression='_matchesException('+v(op['value'])+', '+go_string(op['name'])+')'
            elif kind=='dynamicBox': t=Type('dynamic');expression='Dynamic{tag:'+go_string(repr(scope[op['value']]))+',value:'+v(op['value'])+'}'
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');expression='Dynamic{tag:'+go_string(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+',value:nil}'
            elif kind=='jsFunctionNew':
                check='' if global_manifest is None else '_heap.requireCallbackGraph('+go_string(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_functionCapture'+str(sequence)+'_'+str(i);lines.append(indent+name+' := '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+['_args['+str(i)+']' for i in range(op['arity'])]+names)
                t=Type('dynamic');expression='_heap.jsFunctionNew('+str(op['arity'])+', func(_receiver *JSObj,_args []Dynamic) Dynamic { '+check+'return _f'+op['callee']+'('+args+') }, '+str(len(names))+')'
            elif kind=='jsSymbolNew': t=Type('dynamic');expression='_heap.jsSymbolNew('+v(op['description'])+')'
            elif kind=='jsSymbolIterator': t=Type('dynamic');expression='_heap.jsSymbolIterator()'
            elif kind=='jsToPropertyKeyValue': t=Type('dynamic');expression='_heap.jsToPropertyKeyValue('+v(op['value'])+')'
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'jsObjectGetSymbol','jsObjectHasSymbol':'jsObjectHasSymbol','jsObjectHasOwnSymbol':'jsObjectHasSymbol','jsObjectDeleteSymbol':'jsObjectDeleteSymbol'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnSymbol' else ', false' if kind=='jsObjectHasSymbol' else '')+')'
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'jsObjectGetProperty','jsObjectHasProperty':'jsObjectHasProperty','jsObjectHasOwnProperty':'jsObjectHasProperty','jsObjectDeleteProperty':'jsObjectDeleteProperty'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnProperty' else ', false' if kind=='jsObjectHasProperty' else '')+')'
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                lines.append(indent+'_heap.jsObjectSetProperty('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefinePropertyData' else ', false')+')');continue
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                lines.append(indent+'_heap.jsObjectSetSymbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefineSymbolData' else ', false')+')');continue
            elif kind in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expression='_heap.'+('jsCallBuiltin' if kind=='jsCallBuiltin' else 'jsCall')+'('+v(op['function'])+', '+v(op['receiver'])+', []Dynamic{'+', '.join(v(x) for x in op['args'])+'})'
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');expression='_heap.jsObjectGetPrototype('+v(op['object'])+')'
            elif kind=='jsObjectNew': t=Type('jsobject');expression='_heap.jsObjectNew()'
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');expression='_heap.'+kind+'('+v(op['object'])+')'
            elif kind=='jsObjectSetIteratorSymbol': lines.append(indent+'_heap.jsObjectSetIteratorSymbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif kind=='jsObjectDefineIteratorSymbol': lines.append(indent+'_heap.jsObjectDefineIteratorSymbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif kind=='jsToObject': t=Type('jsobject');expression='_heap.jsToObject('+v(op['value'])+')'
            elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'): t=Type('dynamic');expression='_heap.'+('jsPrimitiveGet' if kind=='jsPrimitiveGet' else 'jsPrimitiveGetReceiver')+'('+v(op['value'])+', '+v(op['key'])+')'
            elif kind=='jsPrimitiveSetReceiver': t=Type('bool');expression='_heap.jsPrimitiveSetReceiver('+v(op['receiver'])+', '+v(op['key'])+', '+v(op['value'])+')'
            elif kind=='jsRequireObject': t=Type('jsobject');expression='_heap.jsRequireObject('+v(op['value'])+')'
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');expression='_heap.jsIteratorFromObject('+v(op['object'])+')'
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');expression='_heap.jsObjectDefaultPrototype()'
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if kind=='jsStrictEqual' else v(op['value']);expression='_heap.'+{'jsTruthy':'jsTruthy','jsTypeof':'jsTypeof','jsStrictEqual':'jsStrictEqual','jsToPropertyKey':'jsToPropertyKey'}[kind]+'('+args+')'
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'jsObjectGet','jsObjectHas':'jsObjectHas','jsObjectHasOwn':'jsObjectHas','jsObjectDelete':'jsObjectDelete'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwn' else ', false' if kind=='jsObjectHas' else '')+')'
            elif kind in ('jsObjectSet','jsObjectDefineData'): lines.append(indent+'_heap.'+kind+'('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif kind=='jsObjectGetPropertyReceiver': t=Type('dynamic');expression='_heap.jsObjectGetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetPropertyReceiver': t=Type('bool');expression='_heap.jsObjectSetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectGetReceiver': t=Type('dynamic');expression='_heap.jsObjectGetReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetReceiver': t=Type('bool');expression='_heap.jsObjectSetReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind in ('jsObjectDefineReceiverAccessor','jsObjectDefineReceiverPropertyAccessor'):
                check='' if global_manifest is None else '_heap.requireCallbackGraph('+go_string(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);lines.append(indent+name+' := '+v(key));names.append(name)
                args=', '.join(['_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                get='func(_receiver Dynamic) Dynamic { '+check+'return _f'+op['callee']+'(_heap, '+args+') }' if op['mode']=='get' else 'nil'
                setter='func(_receiver Dynamic, _value Dynamic) { '+check+'_f'+op['callee']+'(_heap, '+args+') }' if op['mode']=='set' else 'nil'
                lines.append(indent+'_heap.'+('jsObjectDefineReceiverPropertyAccessor' if kind=='jsObjectDefineReceiverPropertyAccessor' else 'jsObjectDefineReceiverAccessor')+'('+v(op['object'])+', '+v(op['key'])+', '+go_string(op['mode'])+', '+get+', '+setter+', '+str(len(names))+', '+go_string(op['thisMode'])+')');continue
            elif kind=='jsObjectDefineForwardAccessor': lines.append(indent+'_heap.jsObjectDefineForwardAccessor('+v(op['object'])+', '+v(op['key'])+', '+go_string(op['mode'])+', '+v(op['field'])+')');continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                check='' if global_manifest is None else '_heap.requireCallbackGraph('+go_string(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);lines.append(indent+name+' := '+v(key));names.append(name)
                args=', '.join(['_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                get='func(_receiver *JSObj) Dynamic { '+check+'return _f'+op['callee']+'(_heap, '+args+') }' if op['mode']=='get' else 'nil'
                setter='func(_receiver *JSObj, _value Dynamic) { '+check+'_f'+op['callee']+'(_heap, '+args+') }' if op['mode']=='set' else 'nil'
                method={'jsObjectDefineCallableIteratorAccessor':'jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableAccessor':'jsObjectDefineCallableAccessor','jsObjectDefineCallableSymbolAccessor':'jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor':'jsObjectDefineCallablePropertyAccessor'}[kind];key='' if kind=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+', ';lines.append(indent+'_heap.'+method+'('+v(op['object'])+', '+key+go_string(op['mode'])+', '+get+', '+setter+', '+str(len(names))+')');continue
            elif kind=='jsObjectSetPrototype': lines.append(indent+'_heap.jsSetPrototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif kind=='jsObjectSetLiteralPrototype': lines.append(indent+'_heap.jsSetLiteralPrototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif kind=='jsIteratorNewUser':
                check='' if global_manifest is None else '_heap.requireCallbackGraph('+go_string(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_iteratorCapture'+str(sequence)+'_'+str(i);lines.append(indent+name+' := '+v(key));names.append(name)
                args=', '.join(['_receiver']+names);next_fn='func(_receiver *JSObj) Dynamic { '+check+'return _f'+op['nextFunction']+'(_heap, '+args+') }';close_fn='nil' if op['closeFunction'] is None else 'func(_receiver *JSObj) Dynamic { '+check+'return _f'+op['closeFunction']+'(_heap, '+args+') }'
                t=Type('jsiterator');expression='_heap.jsUserIteratorNew('+v(op['receiver'])+', '+next_fn+', '+close_fn+', '+str(len(names))+')'
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expression='_heap.'+('jsObjectKeys' if kind=='jsObjectKeys' else 'jsObjectSymbolKeys')+'('+v(op['object'])+')'
            elif kind in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');expression='_heap.'+('jsIteratorNext' if kind=='jsIteratorNext' else 'jsIteratorDone')+'('+v(op['iterator'])+')'
            elif kind=='jsIteratorClose': lines.append(indent+'_heap.jsIteratorClose('+v(op['iterator'])+')');continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)]
                allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]];source=v(op['value'])
                arguments=source+', []string{'+', '.join(go_string(x) for x in tags)+'}, []string{'+', '.join(go_string(x) for x in allowed)+'}'
                if kind=='dynamicRefIs': t=Type('bool');expression='_dynamicRefIs('+arguments+')'
                else: t=op['type'];expression='_dynamicRefUnbox('+arguments+')'
            elif kind=='dynamicIs': t=Type('bool');expression=v(op['value'])+'.tag == '+go_string(repr(op['type']))
            elif kind=='dynamicUnbox': t=op['type'];expression='_dynamicUnbox('+v(op['value'])+', '+go_string(repr(t))+').('+typename(t)+')'
            elif kind=='dictNew': t=Type('dict',element=op['element']);expression='_heap.dictNew('+go_string(dict_kind(op['element']))+')'
            elif kind=='dictLength': t=Type('i32');expression='_heap.dictLength('+v(op['dict'])+')'
            elif kind=='dictKeyAt': t=Type('unicode');expression='_heap.dictKeyAt('+v(op['dict'])+', '+v(op['index'])+')'
            elif kind=='dictContains': t=Type('bool');expression='_heap.dictContains('+v(op['dict'])+', '+v(op['key'])+')'
            elif kind=='dictGet': t=scope[op['dict']].element;expression='_heap.dictGet('+v(op['dict'])+', '+v(op['key'])+').('+typename(t)+')'
            elif kind=='dictSet': lines.append(indent+'_heap.dictSet('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif kind=='dictDelete': lines.append(indent+'_heap.dictDelete('+v(op['dict'])+', '+v(op['key'])+')');continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);expression='_heap.addressArray('+v(op['array'])+', '+v(op['index'])+')'
            elif kind=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expression='_heap.addressField('+v(op['object'])+', '+go_string(op['field'])+', '+go_string(t.element.kind)+')'
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);expression='_heap.addressAdd('+v(op['address'])+', '+v(op['delta'])+')'
            elif kind=='addressLoad': t=scope[op['address']].element;expression='_heap.addressLoad('+v(op['address'])+').('+typename(t)+')'
            elif kind=='addressStore': lines.append(indent+'_heap.addressStore('+v(op['address'])+', '+v(op['value'])+')');continue
            elif kind in ('addressEq','addressLt','addressDiff'):
                t=Type('i64' if kind=='addressDiff' else 'bool');expression='_heap.address'+{'addressEq':'Equal','addressLt':'Less','addressDiff':'Diff'}[kind]+'('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='addressInvalidate': lines.append(indent+'_heap.addressInvalidate('+v(op['base'])+')');continue
            elif kind=='arrayNew':
                t=Type('array',element=op['element']);typename(op['element'])
                expression='_heap.arrayNew('+go_string(op['element'].kind)+', '+v(op['length'])+')'
            elif kind=='arrayLength': t=Type('i32');expression='_heap.arrayLength('+v(op['array'])+')'
            elif kind=='arrayLoad': t=scope[op['array']].element;expression='_heap.arrayLoad('+v(op['array'])+', '+v(op['index'])+').('+typename(t)+')'
            elif kind=='arrayAppend': lines.append(indent+'_heap.arrayAppend('+v(op['array'])+', '+v(op['value'])+')');continue
            elif kind=='arrayPop': lines.append(indent+'_heap.arrayPop('+v(op['array'])+')');continue
            elif kind=='arrayStore': lines.append(indent+'_heap.arrayStore('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+')');continue
            elif kind=='alloc':
                t=Type('ref',op['class']);keys=', '.join(go_string(k) for k in op['fields']);values=', '.join(v(x) for x in op['fields'].values())
                expression='_heap.allocate('+go_string(op['class'])+', []string{'+keys+'}, []any{'+values+'})'
            elif kind=='load':
                t=classes[scope[op['object']].nominal][op['field']];expression='_heap.load('+v(op['object'])+', '+go_string(op['field'])+').('+typename(t)+')'
            elif kind=='store': lines.append(indent+'_heap.store('+v(op['object'])+', '+go_string(op['field'])+', '+v(op['value'])+')');continue
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                operand=scope[op['left']];typename(operand)
                t=Type('bool') if kind in ('eq','lt') else operand
                if operand.kind=='bigint':
                    a=v(op['left']);b=v(op['right'])
                    expression=a+'.Cmp('+b+') == 0' if kind=='eq' else a+'.Cmp('+b+') < 0' if kind=='lt' else '_bigDiv('+a+', '+b+', '+go_string(kind)+')' if kind in ('floorDiv','mod') else '_big(new(big.Int).'+{'add':'Add','sub':'Sub','mul':'Mul'}[kind]+'('+a+', '+b+'))'
                else: expression=('_textEqual('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind=='text' else ('_unicodeEqual('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind=='unicode' else ('_div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')') if kind=='div' else v(op['left'])+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'(_heap'+''.join(', '+v(x) for x in op['args'])+')'
                if kind=='callUnit': lines.append(indent+expression);continue
            else: fail('UNSUPPORTED_FEATURE','Go 0.2 operation '+kind)
            define(t,op['id'],expression)
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Go 0.2 explicit terminal return required')
        return lines
    lines=['package program','', 'type Result struct { Kind string; Value any; Events []any }', 'type vmThrow struct { kind string; payload *PException }', 'type completion struct { value any }',
           'func _matches(thrown, caught string) bool { for thrown!="" { if thrown==caught { return true }; switch thrown { case "javascript.TypeError": thrown="javascript.Error"; case "java.lang.ArithmeticException", "java.lang.NullPointerException", "java.lang.NegativeArraySizeException": thrown="java.lang.RuntimeException"; case "java.lang.ArrayIndexOutOfBoundsException", "java.lang.StringIndexOutOfBoundsException": thrown="java.lang.IndexOutOfBoundsException"; case "java.lang.IndexOutOfBoundsException": thrown="java.lang.RuntimeException"; case "java.lang.RuntimeException": thrown="java.lang.Exception"; case "java.lang.Exception": thrown="java.lang.Throwable"; default: thrown="" } }; return false }',
           'type PException struct { kind string; ancestors []string; message []int32 }',
           'func (e *PException) Type() string { return e.kind }; func (e *PException) Ancestors() []string { return append([]string{},e.ancestors...) }; func (e *PException) Message() *Unicode { return &Unicode{Points:append([]int32{},e.message...)} }',
           'func _matchesException(e *PException,caught string) bool { if e.kind==caught { return true }; for _,x:=range e.ancestors { if x==caught { return true } }; return false }; func _matchesThrow(e vmThrow,caught string) bool { if e.payload!=nil { return _matchesException(e.payload,caught) }; return _matches(e.kind,caught) }',
           'type Dynamic struct { tag string; value any }',
           'func _dynamicUnbox(x Dynamic,tag string) any { if x.tag!=tag { panic(vmThrow{kind:"python.TypeError"}) }; return x.value }',
           'type Obj struct { id int; kind string; owner *Heap; fields map[string]any }', 'type Arr struct { id int; kind string; owner *Heap; values []any }', 'type Dict struct { id int; kind string; values map[string]any; order []string }',
           'type Addr struct { owner *Heap; base any; field string; kind string; offset int64; epoch int }', 'type JSSymbol struct { id int; owner *Heap }', 'type Heap struct { jsIteratorSymbol *JSSymbol; jsSymbolUnits int; callbackGraph string; jsPrimitivePrototypes map[string]*JSObj; sequence int; elements int; keyUnits int; jsIteratorUnits int; jsAccessorUnits int; jsFunctionUnits int; jsDefaultPrototype *JSObj; events []any; effects map[string]func([]any)any; globals map[string]any; addressCount int; addressEpoch map[any]int; addressDead map[any]bool; ownedRoots map[*Obj]*Obj; ownedGraphs map[*Obj]map[*Obj]bool; ownedEdges map[*Obj]map[string]bool }',
           'func (h *Heap) requireCallbackGraph(graph string) { if graph!=h.callbackGraph { panic("UNSUPPORTED_FEATURE: shared JavaScript callback function graph mismatch") } }',
           'func (h *Heap) ownedFields(o *Obj) []string { '+''.join('if o.kind=='+go_string(cid)+' { return []string{'+', '.join(go_string(name) for name,t in fields.items() if t.kind=='ref')+'} }; ' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'panic("unsupported owned object layout") }',
           'func (h *Heap) claimOwned(roots []*Obj) { plans:=map[*Obj]map[*Obj]bool{}; owners:=map[*Obj]*Obj{}; edges:=map[*Obj]map[string]bool{}; for _,root:=range roots { if root==nil || plans[root]!=nil { continue }; pending:=[]*Obj{root}; nodes:=map[*Obj]bool{}; for len(pending)>0 { o:=pending[len(pending)-1]; pending=pending[:len(pending)-1]; if o==nil || o.owner!=h { panic("foreign owned object") }; if h.addressDead[o] { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; if nodes[o] { panic("aliased or cyclic owned subobject") }; owner:=h.ownedRoots[o]; if owner==nil { owner=owners[o] }; if owner!=nil && owner!=root { panic("subobject already owned") }; nodes[o]=true; owners[o]=root; for _,field:=range h.ownedFields(o) { child,ok:=o.fields[field].(*Obj); if !ok || child==nil || child.owner!=h { panic("invalid owned subobject") }; if edges[o]==nil { edges[o]=map[string]bool{} }; edges[o][field]=true; pending=append(pending,child) } }; if old:=h.ownedGraphs[root]; old!=nil { if len(old)!=len(nodes) { panic("owned graph changed") }; for node:=range nodes { if !old[node] { panic("owned graph changed") } } }; plans[root]=nodes }; if h.ownedRoots==nil { h.ownedRoots=map[*Obj]*Obj{}; h.ownedGraphs=map[*Obj]map[*Obj]bool{}; h.ownedEdges=map[*Obj]map[string]bool{} }; for node,root:=range owners { h.ownedRoots[node]=root }; for root,nodes:=range plans { h.ownedGraphs[root]=nodes }; for obj,fields:=range edges { if h.ownedEdges[obj]==nil { h.ownedEdges[obj]=map[string]bool{} }; for field:=range fields { h.ownedEdges[obj][field]=true } } }',
           'func (h *Heap) log(event ...any) { if len(h.events)>=100000 { panic("RESOURCE_LIMIT") }; h.events=append(h.events,event) }',
           'func (h *Heap) objectClass(o *Obj) string { if o==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; return o.kind }',
           'func (h *Heap) allocate(kind string, keys []string, values []any) *Obj { if h.sequence>=10000 { panic("RESOURCE_LIMIT") }; h.sequence++; obj:=&Obj{id:h.sequence,kind:kind,owner:h, fields:map[string]any{}}; for i,k:=range keys { obj.fields[k]=values[i] }; h.log("allocate",obj.id,kind); return obj }',
           'func (h *Heap) load(o *Obj, field string) any { if o==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; if h.ownedRoots[o]!=nil && h.addressDead[o] { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; h.log("load",o.id,field); return o.fields[field] }',
           'func (h *Heap) store(o *Obj, field string, value any) { if o==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; if h.ownedRoots[o]!=nil && h.addressDead[o] { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; if h.ownedEdges[o][field] { next,ok:=value.(*Obj); if !ok || next!=o.fields[field].(*Obj) { panic("owned subobject cannot be rebound") } }; h.log("store",o.id,field); o.fields[field]=value }',
           'func _dictKey(k *Unicode) string { if k==nil { panic("INVALID_PROGRAM") }; b:=make([]byte,0,4*len(k.Points)); for _,x:=range k.Points { u:=uint32(x); b=append(b,byte(u>>24),byte(u>>16),byte(u>>8),byte(u)) }; return string(b) }',
           'func (h *Heap) dictNew(kind string) *Dict { if h.sequence>=10000 { panic("RESOURCE_LIMIT") }; h.sequence++; d:=&Dict{id:h.sequence,kind:kind,values:map[string]any{}}; h.log("dict_new",d.id); return d }',
           'func (h *Heap) dictLength(d *Dict) int32 { if d==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; h.log("dict_length",d.id); return int32(len(d.values)) }',
           'func (h *Heap) dictKeyAt(d *Dict,i int32) *Unicode { if d==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; if i<0 || int(i)>=len(d.order) { panic(vmThrow{kind:"python.IndexError"}) }; key:=d.order[i]; points:=make([]int32,0,len(key)/4); for j:=0;j<len(key);j+=4 { points=append(points,int32(uint32(key[j])<<24 | uint32(key[j+1])<<16 | uint32(key[j+2])<<8 | uint32(key[j+3]))) }; h.log("dict_key_at",d.id,i); return &Unicode{points} }',
           'func (h *Heap) dictContains(d *Dict,k *Unicode) bool { if d==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; _,ok:=d.values[_dictKey(k)]; h.log("dict_contains",d.id,append([]int32{},k.Points...)); return ok }',
           'func (h *Heap) dictGet(d *Dict,k *Unicode) any { if d==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; v,ok:=d.values[_dictKey(k)]; if !ok { panic(vmThrow{kind:"python.KeyError"}) }; h.log("dict_get",d.id,append([]int32{},k.Points...)); return _dictionaryValue(d.kind,v) }',
           'func (h *Heap) dictSet(d *Dict,k *Unicode,v any) { if d==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; key:=_dictKey(k); _,exists:=d.values[key]; if !exists && (h.elements>=1000000 || h.keyUnits+len(k.Points)>1000000) { panic("RESOURCE_LIMIT") }; v=_dictionaryValue(d.kind,v); h.log("dict_set",d.id,append([]int32{},k.Points...)); d.values[key]=v; if !exists { h.elements++; h.keyUnits+=len(k.Points); d.order=append(d.order,key) } }',
           'func (h *Heap) dictDelete(d *Dict,k *Unicode) { if d==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; key:=_dictKey(k); if _,ok:=d.values[key]; !ok { panic(vmThrow{kind:"python.KeyError"}) }; h.log("dict_delete",d.id,append([]int32{},k.Points...)); delete(d.values,key); for i,x:=range d.order { if x==key { d.order=append(d.order[:i],d.order[i+1:]...); break } }; h.elements--; h.keyUnits-=len(k.Points) }',
           'func (h *Heap) arrayNew(kind string, n int32) *Arr { if n<0 { panic(vmThrow{kind:"java.lang.NegativeArraySizeException"}) }; if n>1000000 || int64(h.elements)+int64(n)>1000000 || h.sequence>=10000 { panic("RESOURCE_LIMIT") }; var value any; switch kind { case "bool": value=false; case "i32": value=int32(0); case "i64": value=int64(0); case "dynamic": value=Dynamic{tag:'+go_string(repr(Type('bool')))+',value:false}; case "text": value=(*Text)(nil); case "unicode": value=(*Unicode)(nil); case "ref": value=(*Obj)(nil); case "array": value=(*Arr)(nil); case "address": value=(*Addr)(nil); case "dict": value=(*Dict)(nil) }; h.sequence++; a:=&Arr{id:h.sequence,kind:kind,owner:h,values:make([]any,int(n))}; for i:=range a.values { a.values[i]=value }; h.elements+=int(n); h.log("array_new",a.id,n); return a }',
           'func (h *Heap) arrayLength(a *Arr) int32 { if a==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; h.log("array_length",a.id); return int32(len(a.values)) }',
           'func (h *Heap) arrayIndex(a *Arr, i int32) { if a==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; if i<0 || int64(i)>=int64(len(a.values)) { panic(vmThrow{kind:"java.lang.ArrayIndexOutOfBoundsException"}) } }',
           'func (h *Heap) arrayLoad(a *Arr, i int32) any { h.arrayIndex(a,i); h.log("array_load",a.id,i); return a.values[i] }',
           'func (h *Heap) addressMint(base any,field string,offset int64,kind string) *Addr { if h.addressDead[base] { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; if h.addressCount>=10000 { panic("RESOURCE_LIMIT") }; h.addressCount++; return &Addr{owner:h,base:base,field:field,kind:kind,offset:offset,epoch:h.addressEpoch[base]} }',
           'func (h *Heap) addressCheck(p *Addr) int64 { if p==nil { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; if p.owner!=h { panic("invalid address") }; if h.addressDead[p.base] || h.addressEpoch[p.base]!=p.epoch { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; n:=int64(1); if p.field=="" { n=int64(len(p.base.(*Arr).values)) }; if p.offset<0 || p.offset>n { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; return n }',
           'func (h *Heap) addressArray(a *Arr,i int64) *Addr { if a==nil { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; if a.owner!=h { panic("foreign array") }; if i<0 || i>int64(len(a.values)) { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; return h.addressMint(a,"",i,a.kind) }',
           'func (h *Heap) addressField(o *Obj,field string,kind string) *Addr { if o==nil { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; if o.owner!=h { panic("foreign object") }; if _,ok:=o.fields[field]; !ok { panic("invalid field") }; return h.addressMint(o,field,0,kind) }',
           'func (h *Heap) addressAdd(p *Addr,d int64) *Addr { n:=h.addressCheck(p); if d < -p.offset || d > n-p.offset { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; return h.addressMint(p.base,p.field,p.offset+d,p.kind) }',
           'func (h *Heap) addressLoad(p *Addr) any { n:=h.addressCheck(p); if p.offset==n { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; if p.field=="" { return h.arrayLoad(p.base.(*Arr),int32(p.offset)) }; return h.load(p.base.(*Obj),p.field) }',
           'func (h *Heap) addressStore(p *Addr,value any) { n:=h.addressCheck(p); if p.offset==n { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; if p.field=="" { h.arrayStore(p.base.(*Arr),int32(p.offset),value) } else { h.store(p.base.(*Obj),p.field,value) } }',
           'func (h *Heap) addressPair(a,b *Addr) { h.addressCheck(a); h.addressCheck(b); if a.base!=b.base || a.field!=b.field { panic(vmThrow{kind:"c.UnsupportedPointerComparison"}) } }',
           'func (h *Heap) addressEqual(a,b *Addr) bool { if a==nil || b==nil { return a==b }; h.addressPair(a,b); return a.offset==b.offset }',
           'func (h *Heap) addressLess(a,b *Addr) bool { h.addressPair(a,b); return a.offset<b.offset }',
           'func (h *Heap) addressDiff(a,b *Addr) int64 { h.addressPair(a,b); return a.offset-b.offset }',
           'func (h *Heap) addressInvalidate(base any) { switch x:=base.(type) { case *Arr: if x==nil || x.owner!=h { panic("invalid address base") }; case *Obj: if x==nil || x.owner!=h { panic("invalid address base") }; default: panic("invalid address base") }; if h.addressDead==nil { h.addressDead=map[any]bool{} }; if obj,ok:=base.(*Obj); ok && h.ownedRoots[obj]!=nil { if h.ownedRoots[obj]!=obj { panic("cannot invalidate owned subobject") }; for node:=range h.ownedGraphs[obj] { h.addressDead[node]=true } } else { h.addressDead[base]=true } }',
           'func (h *Heap) addressResize(base any) { if h.addressEpoch==nil { h.addressEpoch=map[any]int{} }; h.addressEpoch[base]++ }',
           'func (h *Heap) arrayAppend(a *Arr,value any) { if a==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; if len(a.values)>=1000000 || h.elements>=1000000 { panic("RESOURCE_LIMIT") }; h.log("array_append",a.id,len(a.values)); a.values=append(a.values,value); h.elements++; h.addressResize(a) }',
           'func (h *Heap) arrayPop(a *Arr) { if a==nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; n:=len(a.values); if n==0 { panic(vmThrow{kind:"java.lang.ArrayIndexOutOfBoundsException"}) }; h.log("array_pop",a.id,n-1); a.values[n-1]=nil; a.values=a.values[:n-1]; h.elements--; h.addressResize(a) }',
           'func (h *Heap) arrayStore(a *Arr, i int32, value any) { h.arrayIndex(a,i); h.log("array_store",a.id,i); a.values[i]=value }',
           'type Text struct { Units []uint16 }', 'type Unicode struct { Points []int32 }',
           'func _text(s *Text) *Text { if s == nil { panic(vmThrow{kind:"java.lang.NullPointerException"}) }; return s }',
           'func _textEqual(a, b *Text) bool { if a == nil || b == nil { return a == b }; if len(a.Units)!=len(b.Units) { return false }; for i,x := range a.Units { if x!=b.Units[i] { return false } }; return true }',
           'func _unicodeEqual(a, b *Unicode) bool { if a == nil || b == nil { return a == b }; if len(a.Points)!=len(b.Points) { return false }; for i,x := range a.Points { if x!=b.Points[i] { return false } }; return true }',
           'func _concat(a, b *Text) *Text { if len(a.Units)+len(b.Units)>1000000 { panic("RESOURCE_LIMIT") }; out:=make([]uint16,0,len(a.Units)+len(b.Units)); out=append(out,a.Units...); out=append(out,b.Units...); return &Text{out} }',
           'func _textOrElse(a,b *Text) *Text { if a==nil { return b }; return a }',
           'func _bytesUnicode(a string) *Unicode { p:=make([]int32,len(a)); for i:=0;i<len(a);i++ { p[i]=int32(a[i]) }; return &Unicode{Points:p} }',
           'func _bytesConcat(a, b string) string { if len(a)+len(b)>1000000 { panic("RESOURCE_LIMIT") }; return a+b }',
           'func _unicodeConcat(a, b *Unicode) *Unicode { if len(a.Points)+len(b.Points)>1000000 { panic("RESOURCE_LIMIT") }; out:=make([]int32,0,len(a.Points)+len(b.Points)); out=append(out,a.Points...); out=append(out,b.Points...); return &Unicode{out} }',
           'func _unicodeAt(s *Unicode, i int32) *Unicode { n:=int64(i); if n<0 { n+=int64(len(s.Points)) }; if n<0 || n>=int64(len(s.Points)) { panic(vmThrow{kind:"python.IndexError"}) }; return &Unicode{[]int32{s.Points[n]}} }',
           'func _charAt(s *Text, i int32) int32 { s=_text(s); if i<0 || int64(i)>=int64(len(s.Units)) { panic(vmThrow{kind:"java.lang.StringIndexOutOfBoundsException"}) }; return int32(s.Units[i]) }',
           'func _width(s *Text, i int) int { if s.Units[i]>=0xd800 && s.Units[i]<=0xdbff && i+1<len(s.Units) && s.Units[i+1]>=0xdc00 && s.Units[i+1]<=0xdfff { return 2 }; return 1 }',
           'func _codePointLength(s *Text) int32 { s=_text(s); n:=int32(0); for i:=0;i<len(s.Units); { i+=_width(s,i); n++ }; return n }',
           'func _codePointAt(s *Text, index int32) *Text { s=_text(s); if index<0 { panic(vmThrow{kind:"java.lang.StringIndexOutOfBoundsException"}) }; n:=int32(0); for i:=0;i<len(s.Units); { w:=_width(s,i); if n==index { out:=append([]uint16{},s.Units[i:i+w]...); return &Text{out} }; i+=w; n++ }; panic(vmThrow{kind:"java.lang.StringIndexOutOfBoundsException"}) }',
           'func _div32(a, b int32) int32 { if b == 0 { panic(vmThrow{kind:"java.lang.ArithmeticException"}) }; return a / b }',
           'func _div64(a, b int64) int64 { if b == 0 { panic(vmThrow{kind:"java.lang.ArithmeticException"}) }; return a / b }']
    if has_js:
        lines.insert(1,'import ("sort"; "strconv")')
        kinds=('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','bigint','text')
        cases=' '.join('case '+go_string(repr(Type(kind)))+': '+('o,ok:=d.value.(*JSObj); if !ok || o==nil || o.owner!=h { panic("foreign JavaScript object") }; ' if kind=='jsobject' else 'switch f:=d.value.(type) { case *JSBuiltin: if f==nil || f.owner!=h { panic("foreign JavaScript function") }; case *JSUserFunction: if f==nil || f.owner!=h { panic("foreign JavaScript function") }; default: panic("invalid JavaScript function") }; ' if kind=='jsfunction' else 'symbol,ok:=d.value.(*JSSymbol); if !ok || symbol==nil || symbol.owner!=h { panic("foreign JavaScript symbol") }; ' if kind=='jssymbol' else '')+'return "'+kind+'";' for kind in kinds)
        lines.extend([
          'type JSObj struct { symbolProperties map[*JSSymbol]any; symbolOrder []*JSSymbol; id int; owner *Heap; boxed *Dynamic; intrinsic string; prototype *JSObj; iteratorSymbol any; properties map[string]any; keys map[string]*Text; nonEnumerable map[string]bool; order []string }',
          'type JSBuiltin struct { name string; owner *Heap }; type JSUserFunction struct { owner *Heap; arity int; function func(*JSObj,[]Dynamic) Dynamic }; type JSProtoAccessor struct{}',
          'type JSAccessor struct { getter,setter *Text; getCall func(*JSObj) Dynamic; setCall func(*JSObj,Dynamic); getDynamic func(Dynamic) Dynamic; setDynamic func(Dynamic,Dynamic); getMode,setMode string; getCaptures,setCaptures int }',
          'func (a *JSAccessor) units() int { n:=0; if a.getter!=nil { n+=len(a.getter.Units) }; if a.setter!=nil { n+=len(a.setter.Units) }; if a.getCall!=nil || a.getDynamic!=nil { n+=1+a.getCaptures }; if a.setCall!=nil || a.setDynamic!=nil { n+=1+a.setCaptures }; return n }',
          'type JSIter struct { id int; owner *Heap; keys []*Text; symbolKeys []Dynamic; receiver *JSObj; next,close func(*JSObj) Dynamic; index int; done bool }',
          'func (h *Heap) jsKind(d Dynamic) string { switch d.tag { '+cases+' }; panic("unsupported JavaScript value") }',
          'func (h *Heap) jsTruthy(d Dynamic) bool { switch h.jsKind(d) { case "jsundefined","jsnull": return false; case "jsobject","jsfunction","jssymbol": return true; case "bool": return d.value.(bool); case "i32": return d.value.(int32)!=0; case "bigint": return d.value.(*big.Int).Sign()!=0; case "text": return len(d.value.(*Text).Units)>0; case "f64": n:=math.Float64frombits(uint64(d.value.(F64))); return n!=0 && !math.IsNaN(n) }; panic("invalid JavaScript value") }',
          'func (h *Heap) jsTypeof(d Dynamic) *Text { k:=h.jsKind(d); names:=map[string]string{"jsundefined":"undefined","jsnull":"object","jsobject":"object","jsfunction":"function","jssymbol":"symbol","bool":"boolean","i32":"number","f64":"number","bigint":"bigint","text":"string"}; s:=names[k]; out:=make([]uint16,len(s)); for i:=range s { out[i]=uint16(s[i]) }; return &Text{Units:out} }',
          'func (h *Heap) jsToPropertyKey(d Dynamic) *Text { k:=h.jsKind(d); if k=="text" { return d.value.(*Text) }; var s string; switch k { case "jsundefined": s="undefined"; case "jsnull": s="null"; case "bool": if d.value.(bool) { s="true" } else { s="false" }; case "i32": s=strconv.FormatInt(int64(d.value.(int32)),10); case "bigint": s=d.value.(*big.Int).String(); default: panic("unsupported property key conversion") }; out:=make([]uint16,len(s)); for i:=range s { out[i]=uint16(s[i]) }; return &Text{Units:out} }',
          'func (h *Heap) jsStrictEqual(a,b Dynamic) bool { ak,bk:=h.jsKind(a),h.jsKind(b); if (ak=="i32" || ak=="f64") && (bk=="i32" || bk=="f64") { var x,y float64; if ak=="i32" { x=float64(a.value.(int32)) } else { x=math.Float64frombits(uint64(a.value.(F64))) }; if bk=="i32" { y=float64(b.value.(int32)) } else { y=math.Float64frombits(uint64(b.value.(F64))) }; return x==y }; if ak!=bk { return false }; switch ak { case "jsnull","jsundefined": return true; case "jsobject": return a.value.(*JSObj)==b.value.(*JSObj); case "jsfunction","jssymbol": return a.value==b.value; case "bool": return a.value.(bool)==b.value.(bool); case "text": return _textEqual(a.value.(*Text),b.value.(*Text)); case "bigint": return a.value.(*big.Int).Cmp(b.value.(*big.Int))==0 }; panic("invalid JavaScript value") }',
          'func (h *Heap) jsFunctionNew(arity int,function func(*JSObj,[]Dynamic) Dynamic,captures int) Dynamic { if h.sequence>=10000 || h.jsFunctionUnits+1+captures>1000000 { panic("RESOURCE_LIMIT") }; h.sequence++; f:=&JSUserFunction{owner:h,arity:arity,function:function}; h.jsFunctionUnits+=1+captures; h.log("js_function_new",h.sequence); return Dynamic{tag:'+go_string(repr(Type('jsfunction')))+',value:f} }',
          'func (h *Heap) jsCall(fn,receiver Dynamic,args []Dynamic) Dynamic { if h.jsKind(fn)!="jsfunction" { panic(vmThrow{kind:"javascript.TypeError"}) }; if _,ok:=fn.value.(*JSBuiltin); ok { return h.jsCallBuiltin(fn,receiver,args) }; f:=fn.value.(*JSUserFunction); if h.jsKind(receiver)!="jsobject" { panic("UNSUPPORTED_FEATURE: JavaScript user function receiver") }; passed:=make([]Dynamic,f.arity); for i:=range passed { if i<len(args) { passed[i]=args[i] } else { passed[i]=Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} } }; return f.function(receiver.value.(*JSObj),passed) }',
          'func (h *Heap) jsCallBuiltin(fn,receiver Dynamic,args []Dynamic) Dynamic { fk,rk:=h.jsKind(fn),h.jsKind(receiver); if fk!="jsfunction" { panic(vmThrow{kind:"javascript.TypeError"}) }; builtin,ok:=fn.value.(*JSBuiltin); if !ok { panic("UNSUPPORTED_FEATURE: builtin call target") }; name:=builtin.name; arg:=Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil}; if len(args)>0 { arg=args[0] }; boolean:=func(x bool)Dynamic { return Dynamic{tag:'+go_string(repr(Type('bool')))+',value:x} }; sep:=-1; for i:=range name { if name[i]==35 { sep=i; break } }; if sep>=0 { category,method:=name[:sep],name[sep+1:]; actual,kind:=receiver,rk; if rk=="jsobject" { o:=receiver.value.(*JSObj); if o.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver") }; if o.boxed==nil { panic(vmThrow{kind:"javascript.TypeError"}) }; actual=*o.boxed; kind=h.jsKind(actual) }; matches:=category=="String" && kind=="text" || category=="Boolean" && kind=="bool" || category=="Number" && (kind=="i32" || kind=="f64") || category=="BigInt" && kind=="bigint"; if !matches { panic(vmThrow{kind:"javascript.TypeError"}) }; if method=="valueOf" { return actual }; if method!="toString" { panic("UNSUPPORTED_FEATURE") }; if (category=="Number" || category=="BigInt") && len(args)>0 { panic("UNSUPPORTED_FEATURE: JavaScript numeric toString radix") }; if kind=="text" { return actual }; var str string; switch kind { case "bool": str=strconv.FormatBool(actual.value.(bool)); case "i32": str=strconv.FormatInt(int64(actual.value.(int32)),10); case "bigint": str=actual.value.(*big.Int).String(); default: panic("UNSUPPORTED_FEATURE: JavaScript Number toString f64") }; out:=make([]uint16,len(str)); for i:=range str { out[i]=uint16(str[i]) }; return Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:out}} }; if name=="isPrototypeOf" { ak:=h.jsKind(arg); if ak!="jsobject" { return boolean(false) }; if rk=="jsnull" || rk=="jsundefined" { panic(vmThrow{kind:"javascript.TypeError"}) }; if rk!="jsobject" { panic("UNSUPPORTED_FEATURE: primitive receiver boxing") }; for x:=arg.value.(*JSObj).prototype;x!=nil;x=x.prototype { if x==receiver.value.(*JSObj) { return boolean(true) } }; return boolean(false) }; if name=="toString" { if rk=="jssymbol" { panic("UNSUPPORTED_FEATURE: JavaScript symbol builtin receiver") }; labels:=map[string]string{"jsnull":"Null","jsundefined":"Undefined","jsobject":"Object","jsfunction":"Function","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt","text":"String"}; str:="[object "+labels[rk]+"]"; out:=make([]uint16,len(str)); for i:=range str { out[i]=uint16(str[i]) }; return Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:out}} }; if rk=="jsnull" || rk=="jsundefined" { panic(vmThrow{kind:"javascript.TypeError"}) }; if rk!="jsobject" { panic("UNSUPPORTED_FEATURE: primitive receiver boxing") }; if name=="valueOf" { return receiver }; if name=="hasOwnProperty" || name=="propertyIsEnumerable" { key:=h.jsToPropertyKey(arg); k:=_jsKey(key); o:=receiver.value.(*JSObj); _,ok:=o.properties[k]; h.log("js_property_has",o.id); return boolean(ok && (name=="hasOwnProperty" || !o.nonEnumerable[k])) }; panic("UNSUPPORTED_FEATURE: JavaScript builtin function call") }',
          'func (h *Heap) jsRejectWrapperMutation(o *JSObj) { if o.boxed!=nil || o.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor") } }; func (h *Heap) jsVisible(o *JSObj) { if o.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype property") } }',
          'var _jsIntrinsicNames=map[string]map[string]bool{'+', '.join(go_string(k)+':{'+', '.join(go_string(n)+':true' for n in names)+'}' for k,names in PRIMITIVE_PROTOTYPE_NAMES.items())+'}; func (h *Heap) jsVisibleKey(o *JSObj,key *Text) { if o.intrinsic=="" { return }; if _,ok:=o.properties[_jsKey(key)]; ok { return }; names,ok:=_jsIntrinsicNames[o.intrinsic]; if !ok { panic("UNSUPPORTED_FEATURE: unknown primitive prototype") }; b:=make([]byte,0,len(key.Units)); for _,u:=range key.Units { if u>127 { return }; b=append(b,byte(u)) }; if names[string(b)] { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor") } }; func (h *Heap) jsWrapperFixed(o *JSObj,key *Text) bool { if o.boxed==nil || h.jsKind(*o.boxed)!="text" { return false }; units:=_text(key).Units; if len(units)==6 && units[0]==108 && units[1]==101 && units[2]==110 && units[3]==103 && units[4]==116 && units[5]==104 { return true }; if len(units)==0 || len(units)>7 || len(units)>1 && units[0]==48 { return false }; index:=0; for _,u:=range units { if u<48 || u>57 { return false }; index=index*10+int(u-48) }; return index<len(_text(o.boxed.value.(*Text)).Units) }; func (h *Heap) jsCheckWrapperKey(o *JSObj,key *Text) { if o.intrinsic!="" || h.jsWrapperFixed(o,key) { panic("UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor") } }',
          'func (h *Heap) jsSymbolNew(description Dynamic) Dynamic { kind:=h.jsKind(description); if kind=="jssymbol" { panic(vmThrow{kind:"javascript.TypeError"}) }; units:=0; if kind!="jsundefined" { units=len(h.jsToPropertyKey(description).Units) }; if h.jsSymbolUnits+units>1000000 || h.sequence>=10000 { panic("RESOURCE_LIMIT") }; h.sequence++; symbol:=&JSSymbol{id:h.sequence,owner:h}; h.jsSymbolUnits+=units; h.log("js_symbol_new",symbol.id); return Dynamic{tag:'+go_string(repr(Type('jssymbol')))+',value:symbol} }; func (h *Heap) jsSymbolIterator() Dynamic { if h.jsIteratorSymbol==nil { h.jsIteratorSymbol=h.jsSymbolNew(Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:[]uint16{83,121,109,98,111,108,46,105,116,101,114,97,116,111,114}}}).value.(*JSSymbol) }; return Dynamic{tag:'+go_string(repr(Type('jssymbol')))+',value:h.jsIteratorSymbol} }; func (h *Heap) jsToPropertyKeyValue(value Dynamic) Dynamic { if h.jsKind(value)=="jssymbol" { return value }; return Dynamic{tag:'+go_string(repr(Type('text')))+',value:h.jsToPropertyKey(value)} }; func (h *Heap) jsSymbolKey(key Dynamic) *JSSymbol { if h.jsKind(key)!="jssymbol" { panic("invalid JavaScript symbol key") }; return key.value.(*JSSymbol) }',
          'func (h *Heap) jsObjectGetSymbol(o *JSObj,key Dynamic) Dynamic { symbol:=h.jsSymbolKey(key); if symbol==h.jsIteratorSymbol { return h.jsObjectGetIteratorSymbol(o) }; h.jsObjectCheck(o); for x:=o;x!=nil;x=x.prototype { if x.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") }; if p,ok:=x.symbolProperties[symbol]; ok { h.log("js_symbol_get",o.id,symbol.id); if a,ok:=p.(*JSAccessor); ok { if a.getDynamic!=nil { return a.getDynamic(h.jsReceiverThis(a.getMode,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o})) }; if a.getCall==nil { return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; return a.getCall(o) }; return p.(Dynamic) } }; h.log("js_symbol_get",o.id,symbol.id); return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; func (h *Heap) jsObjectHasSymbol(o *JSObj,key Dynamic,own bool) bool { symbol:=h.jsSymbolKey(key); if symbol==h.jsIteratorSymbol { if own { return h.jsObjectHasOwnIteratorSymbol(o) }; return h.jsObjectHasIteratorSymbol(o) }; h.jsObjectCheck(o); found:=false; for x:=o;x!=nil;x=x.prototype { if x.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") }; if _,ok:=x.symbolProperties[symbol]; ok { found=true; break }; if own { break } }; h.log("js_symbol_has",o.id,symbol.id,own); return found }',
          'func (h *Heap) jsObjectSetSymbol(o *JSObj,key,value Dynamic,define bool) { symbol:=h.jsSymbolKey(key); if symbol==h.jsIteratorSymbol { if define { h.jsObjectDefineIteratorSymbol(o,value) } else { h.jsObjectSetIteratorSymbol(o,value) }; return }; h.jsObjectCheck(o); h.jsRejectWrapperMutation(o); if !define { for x:=o;x!=nil;x=x.prototype { if x.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") }; if p,ok:=x.symbolProperties[symbol]; ok { if a,yes:=p.(*JSAccessor); yes { h.log("js_symbol_set",o.id,symbol.id); if a.setDynamic!=nil { a.setDynamic(h.jsReceiverThis(a.setMode,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o}),value) } else if a.setCall!=nil { a.setCall(o,value) }; return }; break } } }; old,exists:=o.symbolProperties[symbol]; if !exists && (len(o.properties)+len(o.symbolProperties)+boolInt(o.iteratorSymbol!=nil)>=1000000 || h.keyUnits+1>1000000) { panic("RESOURCE_LIMIT") }; event:="js_symbol_set"; if define { event="js_symbol_define" }; h.log(event,o.id,symbol.id); o.symbolProperties[symbol]=value; if !exists { h.keyUnits++; o.symbolOrder=append(o.symbolOrder,symbol) } else if a,ok:=old.(*JSAccessor); ok { h.jsAccessorUnits-=a.units() } }; func (h *Heap) jsObjectDeleteSymbol(o *JSObj,key Dynamic) bool { symbol:=h.jsSymbolKey(key); if symbol==h.jsIteratorSymbol { return h.jsObjectDeleteIteratorSymbol(o) }; h.jsObjectCheck(o); h.jsRejectWrapperMutation(o); h.log("js_symbol_delete",o.id,symbol.id); if old,ok:=o.symbolProperties[symbol]; ok { delete(o.symbolProperties,symbol); o.symbolRemove(symbol); h.keyUnits--; if a,yes:=old.(*JSAccessor); yes { h.jsAccessorUnits-=a.units() } }; return true }',
          'func (h *Heap) jsObjectDefineCallableSymbolAccessor(o *JSObj,key Dynamic,mode string,get func(*JSObj) Dynamic,set func(*JSObj,Dynamic),captures int) { symbol:=h.jsSymbolKey(key); if symbol==h.jsIteratorSymbol { h.jsObjectDefineCallableIteratorAccessor(o,mode,get,set,captures); return }; h.jsObjectCheck(o); h.jsRejectWrapperMutation(o); old,exists:=o.symbolProperties[symbol]; if !exists && (len(o.properties)+len(o.symbolProperties)+boolInt(o.iteratorSymbol!=nil)>=1000000 || h.keyUnits+1>1000000) { panic("RESOURCE_LIMIT") }; prior:=&JSAccessor{}; if a,ok:=old.(*JSAccessor); ok { prior=a }; next:=*prior; if mode=="get" { next.getCall=get; next.getter=nil; next.getCaptures=captures } else { next.setCall=set; next.setter=nil; next.setCaptures=captures }; if h.jsAccessorUnits-prior.units()+next.units()>1000000 { panic("RESOURCE_LIMIT") }; h.log("js_symbol_accessor",o.id,symbol.id,mode); o.symbolProperties[symbol]=&next; if !exists { h.keyUnits++; o.symbolOrder=append(o.symbolOrder,symbol) }; h.jsAccessorUnits+=next.units()-prior.units() }',
          'func (h *Heap) jsObjectGetProperty(o *JSObj,key Dynamic) Dynamic { kind:=h.jsKind(key); if kind=="jssymbol" { return h.jsObjectGetSymbol(o,key) }; if kind=="text" { return h.jsObjectGet(o,key.value.(*Text)) }; panic("invalid property key") }; func (h *Heap) jsObjectHasProperty(o *JSObj,key Dynamic,own bool) bool { kind:=h.jsKind(key); if kind=="jssymbol" { return h.jsObjectHasSymbol(o,key,own) }; if kind=="text" { return h.jsObjectHas(o,key.value.(*Text),own) }; panic("invalid property key") }; func (h *Heap) jsObjectSetProperty(o *JSObj,key,value Dynamic,define bool) { kind:=h.jsKind(key); if kind=="jssymbol" { h.jsObjectSetSymbol(o,key,value,define); return }; if kind=="text" { if define { h.jsObjectDefineData(o,key.value.(*Text),value) } else { h.jsObjectSet(o,key.value.(*Text),value) }; return }; panic("invalid property key") }; func (h *Heap) jsObjectDeleteProperty(o *JSObj,key Dynamic) bool { kind:=h.jsKind(key); if kind=="jssymbol" { return h.jsObjectDeleteSymbol(o,key) }; if kind=="text" { return h.jsObjectDelete(o,key.value.(*Text)) }; panic("invalid property key") }; func (h *Heap) jsObjectDefineCallablePropertyAccessor(o *JSObj,key Dynamic,mode string,get func(*JSObj) Dynamic,set func(*JSObj,Dynamic),captures int) { kind:=h.jsKind(key); if kind=="jssymbol" { h.jsObjectDefineCallableSymbolAccessor(o,key,mode,get,set,captures); return }; if kind=="text" { h.jsObjectDefineCallableAccessor(o,key.value.(*Text),mode,get,set,captures); return }; panic("invalid property key") }',
          'func (h *Heap) jsObjectDefineReceiverPropertyAccessor(o *JSObj,key Dynamic,mode string,get func(Dynamic) Dynamic,set func(Dynamic,Dynamic),captures int,thisMode string) { kk:=h.jsKind(key); if kk=="text" { h.jsObjectDefineReceiverAccessor(o,key.value.(*Text),mode,get,set,captures,thisMode); return }; symbol:=h.jsSymbolKey(key); h.jsObjectCheck(o); h.jsRejectWrapperMutation(o); iterator:=symbol==h.jsIteratorSymbol; var old any; if iterator { old=o.iteratorSymbol } else { old=o.symbolProperties[symbol] }; fresh:=old==nil; if fresh && (len(o.properties)+len(o.symbolProperties)+boolInt(o.iteratorSymbol!=nil)>=1000000 || h.keyUnits+1>1000000) { panic("RESOURCE_LIMIT") }; prior:=&JSAccessor{}; if a,ok:=old.(*JSAccessor); ok { prior=a }; next:=*prior; if mode=="get" { next.getter=nil; next.getCall=nil; next.getDynamic=get; next.getMode=thisMode; next.getCaptures=captures } else { next.setter=nil; next.setCall=nil; next.setDynamic=set; next.setMode=thisMode; next.setCaptures=captures }; if h.jsAccessorUnits-prior.units()+next.units()>1000000 { panic("RESOURCE_LIMIT") }; h.log("js_symbol_accessor",o.id,symbol.id); if iterator { o.iteratorSymbol=&next } else { o.symbolProperties[symbol]=&next }; if fresh { h.keyUnits++; if iterator { o.symbolOrder=append(o.symbolOrder,nil) } else { o.symbolOrder=append(o.symbolOrder,symbol) } }; h.jsAccessorUnits+=next.units()-prior.units() }',
          'func (h *Heap) jsObjectGetPropertyReceiver(o *JSObj,key,receiver Dynamic) Dynamic { kk:=h.jsKind(key); if kk=="text" { return h.jsObjectGetReceiver(o,key.value.(*Text),receiver) }; symbol:=h.jsSymbolKey(key); h.jsObjectCheck(o); kind:=h.jsKind(receiver); for x:=o;x!=nil;x=x.prototype { if x.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") }; var p any; if symbol==h.jsIteratorSymbol { p=x.iteratorSymbol } else { p=x.symbolProperties[symbol] }; if p==nil { continue }; h.log("js_symbol_get",o.id,symbol.id); if a,ok:=p.(*JSAccessor); ok { if a.getDynamic!=nil { return a.getDynamic(h.jsReceiverThis(a.getMode,receiver)) }; if a.getCall!=nil { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: legacy primitive receiver") }; return a.getCall(receiver.value.(*JSObj)) }; if a.getter!=nil { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: legacy primitive receiver") }; return h.jsObjectGet(receiver.value.(*JSObj),a.getter) }; return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; return p.(Dynamic) }; h.log("js_symbol_get",o.id,symbol.id); return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }',
          'func (h *Heap) jsObjectSetPropertyReceiver(o *JSObj,key,value,receiver Dynamic) bool { kk:=h.jsKind(key); if kk=="text" { return h.jsObjectSetReceiver(o,key.value.(*Text),value,receiver) }; symbol:=h.jsSymbolKey(key); h.jsObjectCheck(o); kind:=h.jsKind(receiver); h.jsKind(value); for x:=o;x!=nil;x=x.prototype { if x.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol") }; var p any; if symbol==h.jsIteratorSymbol { p=x.iteratorSymbol } else { p=x.symbolProperties[symbol] }; if p==nil { continue }; if a,ok:=p.(*JSAccessor); ok { h.log("js_symbol_set",o.id,symbol.id); if a.setDynamic!=nil { a.setDynamic(h.jsReceiverThis(a.setMode,receiver),value); return true }; if a.setCall!=nil { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: legacy primitive receiver") }; a.setCall(receiver.value.(*JSObj),value); return true }; if a.setter!=nil { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: legacy primitive receiver") }; h.jsObjectSet(receiver.value.(*JSObj),a.setter,value); return true }; return false }; break }; if kind!="jsobject" { return false }; target:=receiver.value.(*JSObj); var prior any; if symbol==h.jsIteratorSymbol { prior=target.iteratorSymbol } else { prior=target.symbolProperties[symbol] }; if _,ok:=prior.(*JSAccessor); ok { return false }; h.jsObjectSetSymbol(target,key,value,true); return true }',
          'func (h *Heap) jsPrimitivePrototype(category string) *JSObj { if h.jsPrimitivePrototypes==nil { h.jsPrimitivePrototypes=map[string]*JSObj{} }; proto:=h.jsPrimitivePrototypes[category]; if proto==nil { root:=h.jsObjectDefaultPrototype(); if h.keyUnits+15>1000000 { panic("RESOURCE_LIMIT") }; proto=h.jsObjectNew(); proto.prototype=root; proto.intrinsic=category; for _,method:=range []string{"toString","valueOf"} { k:=&Text{}; for _,c:=range method { k.Units=append(k.Units,uint16(c)) }; key:=_jsKey(k); h.jsAddKey(proto,k,key); proto.properties[key]=&JSBuiltin{name:category+"#"+method,owner:h}; proto.nonEnumerable[key]=true }; h.jsPrimitivePrototypes[category]=proto }; return proto }; func (h *Heap) jsPrimitiveGetReceiver(value Dynamic,key *Text) Dynamic { kind:=h.jsKind(value); if kind=="jsobject" { return h.jsObjectGet(value.value.(*JSObj),key) }; if kind=="jsnull" || kind=="jsundefined" { panic(vmThrow{kind:"javascript.TypeError"}) }; category:=map[string]string{"text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"}[kind]; if category=="" { panic("UNSUPPORTED_FEATURE: primitive prototype") }; key=_text(key); if kind=="text" { str:=_text(value.value.(*Text)); if _jsKey(key)==_jsKey(&Text{Units:[]uint16{108,101,110,103,116,104}}) { return Dynamic{tag:'+go_string(repr(Type('i32')))+',value:int32(len(str.Units))} }; if len(key.Units)>0 && len(key.Units)<=7 && (len(key.Units)==1 || key.Units[0]!=48) { index:=0; valid:=true; for _,c:=range key.Units { if c<48 || c>57 { valid=false; break }; index=index*10+int(c-48) }; if valid && index<len(str.Units) { return Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:[]uint16{str.Units[index]}}} } } }; return h.jsObjectGetReceiver(h.jsPrimitivePrototype(category),key,value) }',
          'func (h *Heap) jsPrimitiveSetReceiver(receiver Dynamic,key *Text,value Dynamic) bool { kind:=h.jsKind(receiver); h.jsKind(value); if kind=="jsobject" { return h.jsObjectSetReceiver(receiver.value.(*JSObj),key,value,receiver) }; if kind=="jsnull" || kind=="jsundefined" { panic(vmThrow{kind:"javascript.TypeError"}) }; category:=map[string]string{"text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"}[kind]; if category=="" { panic("UNSUPPORTED_FEATURE: primitive prototype") }; key=_text(key); if kind=="text" { str:=_text(receiver.value.(*Text)); if _jsKey(key)==_jsKey(&Text{Units:[]uint16{108,101,110,103,116,104}}) { return false }; if len(key.Units)>0 && len(key.Units)<=7 && (len(key.Units)==1 || key.Units[0]!=48) { index:=0; valid:=true; for _,c:=range key.Units { if c<48 || c>57 { valid=false; break }; index=index*10+int(c-48) }; if valid && index<len(str.Units) { return false } } }; return h.jsObjectSetReceiver(h.jsPrimitivePrototype(category),key,value,receiver) }',
          'func (h *Heap) jsToObject(value Dynamic) *JSObj { kind:=h.jsKind(value); if kind=="jsobject" { return value.value.(*JSObj) }; if kind=="jsnull" || kind=="jsundefined" { panic(vmThrow{kind:"javascript.TypeError"}) }; categories:=map[string]string{"text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"}; category:=categories[kind]; if category=="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive wrapper type") }; var str *Text; units:=0; if kind=="text" { str=_text(value.value.(*Text)); if len(str.Units)+1>1000000 { panic("RESOURCE_LIMIT") }; for i:=range str.Units { units+=len(strconv.Itoa(i)) }; if h.keyUnits+units+6>1000000 { panic("RESOURCE_LIMIT") } }; proto:=h.jsPrimitivePrototype(category); if str!=nil && h.keyUnits+units+6>1000000 { panic("RESOURCE_LIMIT") }; object:=h.jsObjectNew(); object.prototype=proto; object.boxed=&value; if str!=nil { length:=&Text{Units:[]uint16{108,101,110,103,116,104}}; key:=_jsKey(length); h.jsAddKey(object,length,key); object.properties[key]=Dynamic{tag:'+go_string(repr(Type('i32')))+',value:int32(len(str.Units))}; object.nonEnumerable[key]=true; for i:=range str.Units { n:=strconv.Itoa(i); k:=&Text{}; for _,c:=range n { k.Units=append(k.Units,uint16(c)) }; key:=_jsKey(k); h.jsAddKey(object,k,key); object.properties[key]=Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:[]uint16{str.Units[i]}}} } }; return object }',
          'func (h *Heap) jsObjectNew() *JSObj { if h.sequence>=10000 { panic("RESOURCE_LIMIT") }; h.sequence++; o:=&JSObj{symbolProperties:map[*JSSymbol]any{},id:h.sequence,owner:h,properties:map[string]any{},keys:map[string]*Text{},nonEnumerable:map[string]bool{}}; h.log("js_object_new",o.id); return o }',
          'func (h *Heap) jsObjectDefaultPrototype() *JSObj { if h.jsDefaultPrototype!=nil { return h.jsDefaultPrototype }; names:=[]string{"constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"}; units:=0; for _,name:=range names { units+=len(name) }; if h.keyUnits+units>1000000 { panic("RESOURCE_LIMIT") }; o:=h.jsObjectNew(); for _,name:=range names { key:=&Text{}; for _,r:=range name { key.Units=append(key.Units,uint16(r)) }; k:=_jsKey(key); h.jsAddKey(o,key,k); if name=="__proto__" { o.properties[k]=JSProtoAccessor{} } else { o.properties[k]=&JSBuiltin{name:name,owner:h} }; o.nonEnumerable[k]=true }; h.jsDefaultPrototype=o; return o }',
          'func (h *Heap) jsObjectCheck(o *JSObj) { if o==nil || o.owner!=h { panic("invalid JavaScript object") } }',
          'func _jsKey(key *Text) string { if key==nil { panic("invalid JavaScript key") }; out:=make([]byte,2*len(key.Units)); for i,x:=range key.Units { out[2*i]=byte(x>>8); out[2*i+1]=byte(x) }; return string(out) }',
          'func (h *Heap) jsSetPrototype(o *JSObj,v Dynamic) { h.jsObjectCheck(o); kind:=h.jsKind(v); var p *JSObj; if kind=="jsobject" { p=v.value.(*JSObj) } else if kind!="jsnull" { panic(vmThrow{kind:"javascript.TypeError"}) }; if o==h.jsDefaultPrototype && p!=o.prototype { panic(vmThrow{kind:"javascript.TypeError"}) }; for x:=p;x!=nil;x=x.prototype { if x==o { panic(vmThrow{kind:"javascript.TypeError"}) } }; h.log("js_prototype_set",o.id); o.prototype=p }',
          'func (h *Heap) jsSetLiteralPrototype(o *JSObj,value Dynamic) { h.jsObjectCheck(o); k:=h.jsKind(value); if k=="jsobject" || k=="jsnull" { h.jsSetPrototype(o,value) } }',
          'func (h *Heap) jsObjectGet(o *JSObj,key *Text) Dynamic { return h.jsGetDepth(o,key,0) }',
          'func (h *Heap) jsGetDepth(o *JSObj,key *Text,depth int) Dynamic { if depth>128 { panic("RESOURCE_LIMIT") }; h.jsObjectCheck(o); k:=_jsKey(key); for x:=o;x!=nil;x=x.prototype { if v,ok:=x.properties[k]; ok { h.log("js_property_get",o.id); if f,yes:=v.(*JSBuiltin); yes { return Dynamic{tag:'+go_string(repr(Type('jsfunction')))+',value:f} }; if _,yes:=v.(JSProtoAccessor); yes { if o.prototype==nil { return Dynamic{tag:'+go_string(repr(Type('jsnull')))+',value:nil} }; return Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o.prototype} }; if a,yes:=v.(*JSAccessor); yes { if a.getDynamic!=nil { return a.getDynamic(h.jsReceiverThis(a.getMode,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o})) }; if a.getCall!=nil { return a.getCall(o) }; if a.getter==nil { return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; return h.jsGetDepth(o,a.getter,depth+1) }; return v.(Dynamic) } }; h.log("js_property_get",o.id); return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }',
          'func (h *Heap) jsObjectHas(o *JSObj,key *Text,own bool) bool { h.jsObjectCheck(o); k:=_jsKey(key); found:=false; for x:=o;x!=nil;x=x.prototype { if _,ok:=x.properties[k]; ok { found=true; break }; if own { break } }; h.log("js_property_has",o.id); return found }',
          'func (h *Heap) jsPrepareProperty(o *JSObj,key *Text) (string,bool) { h.jsObjectCheck(o); k:=_jsKey(key); _,exists:=o.properties[k]; if !exists && (len(o.properties)+len(o.symbolProperties)+boolInt(o.iteratorSymbol!=nil)>=1000000 || h.keyUnits+len(key.Units)>1000000) { panic("RESOURCE_LIMIT") }; return k,exists }',
          'func (h *Heap) jsAddKey(o *JSObj,key *Text,k string) { o.order=append(o.order,k); o.keys[k]=&Text{Units:append([]uint16{},key.Units...)}; h.keyUnits+=len(key.Units) }',
          'func (h *Heap) jsObjectSet(o *JSObj,key *Text,value Dynamic) { h.jsSetDepth(o,key,value,0) }',
          'func (h *Heap) jsSetDepth(o *JSObj,key *Text,value Dynamic,depth int) { if depth>128 { panic("RESOURCE_LIMIT") }; h.jsObjectCheck(o); k:=_jsKey(key); for x:=o;x!=nil;x=x.prototype { if v,ok:=x.properties[k]; ok { if _,yes:=v.(JSProtoAccessor); yes { h.log("js_property_set",o.id); kind:=h.jsKind(value); if kind=="jsobject" || kind=="jsnull" { h.jsSetPrototype(o,value) }; return }; if a,yes:=v.(*JSAccessor); yes { h.log("js_property_set",o.id); if a.setDynamic!=nil { a.setDynamic(h.jsReceiverThis(a.setMode,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o}),value) } else if a.setCall!=nil { a.setCall(o,value) } else if a.setter!=nil { h.jsSetDepth(o,a.setter,value,depth+1) }; return }; break } }; _,exists:=h.jsPrepareProperty(o,key); h.log("js_property_set",o.id); if !exists { h.jsAddKey(o,key,k) }; o.properties[k]=value }',
          'func (h *Heap) jsObjectDefineData(o *JSObj,key *Text,value Dynamic) { k,exists:=h.jsPrepareProperty(o,key); if a,ok:=o.properties[k].(*JSAccessor); ok { h.jsAccessorUnits-=a.units() }; h.log("js_property_define",o.id); delete(o.nonEnumerable,k); if !exists { h.jsAddKey(o,key,k) }; o.properties[k]=value }',
          'func (h *Heap) jsObjectDefineForwardAccessor(o *JSObj,key *Text,mode string,field *Text) { k,exists:=h.jsPrepareProperty(o,key); prior:=&JSAccessor{}; if a,ok:=o.properties[k].(*JSAccessor); ok { prior=a }; next:=*prior; copyField:=&Text{Units:append([]uint16{},field.Units...)}; if mode=="get" { next.getter=copyField; next.getCall=nil; next.getDynamic=nil; next.getCaptures=0 } else { next.setter=copyField; next.setCall=nil; next.setDynamic=nil; next.setCaptures=0 }; if h.jsAccessorUnits-prior.units()+next.units()>1000000 { panic("RESOURCE_LIMIT") }; h.log("js_accessor_define",o.id); delete(o.nonEnumerable,k); if !exists { h.jsAddKey(o,key,k) }; h.jsAccessorUnits+=next.units()-prior.units(); o.properties[k]=&next }',
          'func (h *Heap) jsReceiverThis(mode string,receiver Dynamic) Dynamic { kind:=h.jsKind(receiver); if mode=="sloppy" && kind!="jsobject" { if kind=="jsnull" || kind=="jsundefined" { panic("UNSUPPORTED_FEATURE: sloppy global this") }; return Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:h.jsToObject(receiver)} }; return receiver }; func (h *Heap) jsObjectDefineReceiverAccessor(o *JSObj,key *Text,mode string,get func(Dynamic) Dynamic,set func(Dynamic,Dynamic),captures int,thisMode string) { if thisMode!="strict" && thisMode!="sloppy" { panic("invalid this mode") }; h.jsObjectCheck(o); h.jsCheckWrapperKey(o,key); k,exists:=h.jsPrepareProperty(o,key); prior:=&JSAccessor{}; if a,ok:=o.properties[k].(*JSAccessor); ok { prior=a }; next:=*prior; if mode=="get" { next.getter=nil; next.getCall=nil; next.getDynamic=get; next.getMode=thisMode; next.getCaptures=captures } else { next.setter=nil; next.setCall=nil; next.setDynamic=set; next.setMode=thisMode; next.setCaptures=captures }; if h.jsAccessorUnits-prior.units()+next.units()>1000000 { panic("RESOURCE_LIMIT") }; h.log("js_accessor_define",o.id); delete(o.nonEnumerable,k); if !exists { h.jsAddKey(o,key,k) }; h.jsAccessorUnits+=next.units()-prior.units(); o.properties[k]=&next }; func (h *Heap) jsObjectGetReceiver(o *JSObj,key *Text,receiver Dynamic) Dynamic { h.jsObjectCheck(o); kind:=h.jsKind(receiver); k:=_jsKey(key); for x:=o;x!=nil;x=x.prototype { h.jsVisibleKey(x,key); p,ok:=x.properties[k]; if !ok { continue }; h.log("js_property_get",o.id); if f,ok:=p.(*JSBuiltin); ok { return Dynamic{tag:'+go_string(repr(Type('jsfunction')))+',value:f} }; if _,ok:=p.(JSProtoAccessor); ok { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: primitive prototype receiver") }; parent:=receiver.value.(*JSObj).prototype; if parent==nil { return Dynamic{tag:'+go_string(repr(Type('jsnull')))+',value:nil} }; return Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:parent} }; if a,ok:=p.(*JSAccessor); ok { if a.getDynamic!=nil { return a.getDynamic(h.jsReceiverThis(a.getMode,receiver)) }; if a.getCall!=nil { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: legacy primitive receiver") }; return a.getCall(receiver.value.(*JSObj)) }; if a.getter!=nil { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: legacy primitive receiver") }; return h.jsObjectGet(receiver.value.(*JSObj),a.getter) }; return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; return p.(Dynamic) }; h.log("js_property_get",o.id); return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; func (h *Heap) jsObjectSetReceiver(o *JSObj,key *Text,value,receiver Dynamic) bool { h.jsObjectCheck(o); kind:=h.jsKind(receiver); h.jsKind(value); k:=_jsKey(key); for x:=o;x!=nil;x=x.prototype { h.jsVisibleKey(x,key); p,ok:=x.properties[k]; if !ok { continue }; if _,ok:=p.(JSProtoAccessor); ok { panic("UNSUPPORTED_FEATURE: prototype receiver") }; if a,ok:=p.(*JSAccessor); ok { h.log("js_property_set",o.id); if a.setDynamic!=nil { a.setDynamic(h.jsReceiverThis(a.setMode,receiver),value); return true }; if a.setCall!=nil { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: legacy primitive receiver") }; a.setCall(receiver.value.(*JSObj),value); return true }; if a.setter!=nil { if kind!="jsobject" { panic("UNSUPPORTED_FEATURE: legacy primitive receiver") }; h.jsObjectSet(receiver.value.(*JSObj),a.setter,value); return true }; return false }; break }; if kind!="jsobject" { return false }; target:=receiver.value.(*JSObj); own:=target.properties[k]; if _,ok:=own.(*JSAccessor); ok { return false }; if _,ok:=own.(JSProtoAccessor); ok { return false }; if _,ok:=own.(*JSBuiltin); ok { panic("UNSUPPORTED_FEATURE: builtin descriptor") }; nonEnumerable:=target.nonEnumerable[k]; h.jsObjectDefineData(target,key,value); if nonEnumerable { target.nonEnumerable[k]=true }; return true }',
          'func (h *Heap) jsObjectDefineCallableAccessor(o *JSObj,key *Text,mode string,get func(*JSObj) Dynamic,set func(*JSObj,Dynamic),captures int) { k,exists:=h.jsPrepareProperty(o,key); prior:=&JSAccessor{}; if a,ok:=o.properties[k].(*JSAccessor); ok { prior=a }; next:=*prior; if mode=="get" { next.getter=nil; next.getCall=get; next.getDynamic=nil; next.getCaptures=captures } else { next.setter=nil; next.setCall=set; next.setDynamic=nil; next.setCaptures=captures }; if h.jsAccessorUnits-prior.units()+next.units()>1000000 { panic("RESOURCE_LIMIT") }; h.log("js_accessor_define",o.id); delete(o.nonEnumerable,k); if !exists { h.jsAddKey(o,key,k) }; h.jsAccessorUnits+=next.units()-prior.units(); o.properties[k]=&next }',
          'func (h *Heap) jsObjectDelete(o *JSObj,key *Text) bool { h.jsObjectCheck(o); k:=_jsKey(key); h.log("js_property_delete",o.id); if old,ok:=o.properties[k]; ok { if a,yes:=old.(*JSAccessor); yes { h.jsAccessorUnits-=a.units() }; delete(o.properties,k); delete(o.keys,k); delete(o.nonEnumerable,k); h.keyUnits-=len(key.Units); for i,x:=range o.order { if x==k { o.order=append(o.order[:i],o.order[i+1:]...); break } } }; return true }',
          'func _jsIndex(s string) int64 { if len(s)==0 || len(s)>20 || len(s)%2!=0 || len(s)>2 && s[1]==48 { return -1 }; var n int64; for i:=0;i<len(s);i+=2 { if s[i]!=0 || s[i+1]<48 || s[i+1]>57 { return -1 }; n=n*10+int64(s[i+1]-48) }; if n>=4294967295 { return -1 }; return n }',
          'func (o *JSObj) symbolRemove(symbol *JSSymbol) { for i,x:=range o.symbolOrder { if x==symbol { o.symbolOrder=append(o.symbolOrder[:i],o.symbolOrder[i+1:]...); return } } }; func (h *Heap) jsObjectSymbolKeys(o *JSObj) *JSIter { h.jsObjectCheck(o); if o.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype enumeration") }; keys:=make([]Dynamic,0,len(o.symbolOrder)); for _,symbol:=range o.symbolOrder { if symbol==nil { keys=append(keys,h.jsSymbolIterator()) } else { keys=append(keys,Dynamic{tag:'+go_string(repr(Type('jssymbol')))+',value:symbol}) } }; if h.sequence>=10000 || h.jsIteratorUnits+len(keys)>1000000 { panic("RESOURCE_LIMIT") }; h.sequence++; h.jsIteratorUnits+=len(keys); h.log("js_symbol_keys_iterator",o.id); return &JSIter{id:h.sequence,owner:h,symbolKeys:keys} }',
          'func (h *Heap) jsObjectKeys(o *JSObj) *JSIter { h.jsObjectCheck(o); numeric,other:=[]string{},[]string{}; units:=0; for _,k:=range o.order { if o.nonEnumerable[k] { continue }; units+=len(o.keys[k].Units)+1; if _jsIndex(k)>=0 { numeric=append(numeric,k) } else { other=append(other,k) } }; if h.sequence>=10000 || h.jsIteratorUnits+units>1000000 { panic("RESOURCE_LIMIT") }; sort.Slice(numeric,func(i,j int)bool { return _jsIndex(numeric[i])<_jsIndex(numeric[j]) }); keys:=[]*Text{}; for _,k:=range append(numeric,other...) { keys=append(keys,&Text{Units:append([]uint16{},o.keys[k].Units...)}) }; h.sequence++; it:=&JSIter{id:h.sequence,owner:h,keys:keys}; h.jsIteratorUnits+=units; h.log("js_keys_iterator",o.id); return it }',
          'func boolInt(b bool) int { if b { return 1 }; return 0 }',
          'func (h *Heap) jsObjectGetIteratorSymbol(o *JSObj) Dynamic { h.jsObjectCheck(o); for x:=o; x!=nil; x=x.prototype { if x.iteratorSymbol!=nil { h.log("js_iterator_symbol_get",o.id); if a,ok:=x.iteratorSymbol.(*JSAccessor); ok { if a.getDynamic!=nil { return a.getDynamic(h.jsReceiverThis(a.getMode,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o})) }; if a.getCall==nil { return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; return a.getCall(o) }; return x.iteratorSymbol.(Dynamic) } }; h.log("js_iterator_symbol_get",o.id); return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }',
          'func (h *Heap) jsObjectGetPrototype(o *JSObj) Dynamic { h.jsObjectCheck(o); h.log("js_prototype_get",o.id); if o.prototype==nil { return Dynamic{tag:'+go_string(repr(Type('jsnull')))+',value:nil} }; return Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o.prototype} }',
          'func (h *Heap) jsObjectHasIteratorSymbol(o *JSObj) bool { h.jsObjectCheck(o); found:=false; for x:=o; x!=nil; x=x.prototype { if x.iteratorSymbol!=nil { found=true; break } }; h.log("js_iterator_symbol_has_inherited",o.id); return found }',
          'func (h *Heap) jsObjectHasOwnIteratorSymbol(o *JSObj) bool { h.jsObjectCheck(o); h.log("js_iterator_symbol_has",o.id); return o.iteratorSymbol!=nil }',
          'func (h *Heap) jsObjectSetIteratorSymbol(o *JSObj,v Dynamic) { h.jsObjectCheck(o); for x:=o; x!=nil; x=x.prototype { if a,ok:=x.iteratorSymbol.(*JSAccessor); ok { h.log("js_iterator_symbol_set",o.id); if a.setDynamic!=nil { a.setDynamic(h.jsReceiverThis(a.setMode,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o}),v) } else if a.setCall!=nil { a.setCall(o,v) }; return }; if x.iteratorSymbol!=nil { break } }; if o.iteratorSymbol==nil && (len(o.properties)+len(o.symbolProperties)>=1000000 || h.keyUnits+1>1000000) { panic("RESOURCE_LIMIT") }; h.log("js_iterator_symbol_set",o.id); if o.iteratorSymbol==nil { h.keyUnits++; o.symbolOrder=append(o.symbolOrder,nil) }; o.iteratorSymbol=v }',
          'func (h *Heap) jsObjectDeleteIteratorSymbol(o *JSObj) bool { h.jsObjectCheck(o); h.log("js_iterator_symbol_delete",o.id); if o.iteratorSymbol!=nil { if a,ok:=o.iteratorSymbol.(*JSAccessor); ok { h.jsAccessorUnits-=a.units() }; o.iteratorSymbol=nil; o.symbolRemove(nil); h.keyUnits-- }; return true }',
          'func (h *Heap) jsObjectDefineIteratorSymbol(o *JSObj,v Dynamic) { h.jsObjectCheck(o); old:=o.iteratorSymbol; if old==nil && (len(o.properties)+len(o.symbolProperties)>=1000000 || h.keyUnits+1>1000000) { panic("RESOURCE_LIMIT") }; h.log("js_iterator_symbol_define",o.id); if old==nil { h.keyUnits++; o.symbolOrder=append(o.symbolOrder,nil) } else if a,ok:=old.(*JSAccessor); ok { h.jsAccessorUnits-=a.units() }; o.iteratorSymbol=v }',
          'func (h *Heap) jsObjectDefineCallableIteratorAccessor(o *JSObj,mode string,get func(*JSObj) Dynamic,set func(*JSObj,Dynamic),captures int) { h.jsObjectCheck(o); old:=o.iteratorSymbol; fresh:=old==nil; if fresh && (len(o.properties)+len(o.symbolProperties)>=1000000 || h.keyUnits+1>1000000) { panic("RESOURCE_LIMIT") }; prior:=&JSAccessor{}; if a,ok:=old.(*JSAccessor); ok { prior=a }; next:=*prior; if mode=="get" { next.getCall=get; next.getCaptures=captures } else { next.setCall=set; next.setCaptures=captures }; if h.jsAccessorUnits-prior.units()+next.units()>1000000 { panic("RESOURCE_LIMIT") }; h.log("js_iterator_symbol_accessor",o.id); if fresh { h.keyUnits++; o.symbolOrder=append(o.symbolOrder,nil) }; h.jsAccessorUnits+=next.units()-prior.units(); o.iteratorSymbol=&next }',
          'func (h *Heap) jsPrimitiveGet(value Dynamic,key *Text) Dynamic { kind:=h.jsKind(value); if kind=="jsobject" { return h.jsObjectGet(value.value.(*JSObj),key) }; if kind=="jsnull" || kind=="jsundefined" { panic(vmThrow{kind:"javascript.TypeError"}) }; key=_text(key); if (kind=="bool" || kind=="i32" || kind=="f64" || kind=="bigint") && len(key.Units)>0 && len(key.Units)<=7 && (len(key.Units)==1 || key.Units[0]!=48) { valid:=true; for _,x:=range key.Units { if x<48 || x>57 { valid=false; break } }; if valid { return h.jsPrimitiveGet(Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:[]uint16{}}},key) } }; if kind=="text" { str:=_text(value.value.(*Text)); if len(key.Units)==6 && key.Units[0]==108 && key.Units[1]==101 && key.Units[2]==110 && key.Units[3]==103 && key.Units[4]==116 && key.Units[5]==104 { return Dynamic{tag:'+go_string(repr(Type('i32')))+',value:int32(len(str.Units))} }; if len(key.Units)>0 && len(key.Units)<=7 && (len(key.Units)==1 || key.Units[0]!=48) { index:=0; valid:=true; for _,c:=range key.Units { if c<48 || c>57 { valid=false; break }; index=index*10+int(c-48) }; if valid && index<len(str.Units) { return Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:[]uint16{str.Units[index]}}} }; if valid && (h.jsDefaultPrototype==nil || h.jsDefaultPrototype.properties[_jsKey(key)]==nil) { return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; if valid { if v,ok:=h.jsDefaultPrototype.properties[_jsKey(key)].(Dynamic); ok { return v } } } }; panic("UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing") }',
          'func (h *Heap) jsRequireObject(v Dynamic) *JSObj { if h.jsKind(v)!="jsobject" { panic(vmThrow{kind:"javascript.TypeError"}) }; o:=v.value.(*JSObj); h.jsObjectCheck(o); return o }',
          'func (h *Heap) jsIteratorFromObject(o *JSObj) *JSIter { h.jsObjectCheck(o); next:=h.jsObjectGet(o,&Text{Units:[]uint16{110,101,120,116}}); return h.jsUserIteratorNew(o,func(receiver *JSObj) Dynamic { return h.jsCall(next,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:receiver},nil) },func(receiver *JSObj) Dynamic { close:=h.jsObjectGet(receiver,&Text{Units:[]uint16{114,101,116,117,114,110}}); kind:=h.jsKind(close); if kind=="jsundefined" || kind=="jsnull" { return Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:receiver} }; return h.jsCall(close,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:receiver},nil) },0) }',
          'func (h *Heap) jsUserIteratorNew(receiver *JSObj,next,close func(*JSObj) Dynamic,captures int) *JSIter { h.jsObjectCheck(receiver); if h.sequence>=10000 || h.jsIteratorUnits+1+captures>1000000 { panic("RESOURCE_LIMIT") }; h.sequence++; it:=&JSIter{id:h.sequence,owner:h,receiver:receiver,next:next,close:close}; h.jsIteratorUnits+=1+captures; h.log("js_user_iterator",receiver.id); return it }',
          'func (h *Heap) jsIteratorNext(it *JSIter) Dynamic { if it==nil || it.owner!=h { panic("invalid iterator") }; h.log("js_iterator_next",it.id); if it.next!=nil { if it.done { return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; result:=it.next(it.receiver); if h.jsKind(result)!="jsobject" { panic(vmThrow{kind:"javascript.TypeError"}) }; obj:=result.value.(*JSObj); if h.jsTruthy(h.jsObjectGet(obj,&Text{Units:[]uint16{100,111,110,101}})) { it.done=true; return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; return h.jsObjectGet(obj,&Text{Units:[]uint16{118,97,108,117,101}}) }; if it.symbolKeys!=nil { if it.done || it.index>=len(it.symbolKeys) { it.done=true; return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; key:=it.symbolKeys[it.index]; it.index++; return key }; if it.done || it.index>=len(it.keys) { it.done=true; return Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil} }; key:=it.keys[it.index]; it.index++; return Dynamic{tag:'+go_string(repr(Type('text')))+',value:key} }',
          'func (h *Heap) jsIteratorDone(it *JSIter) bool { if it==nil || it.owner!=h { panic("invalid iterator") }; return it.done }',
          'func (h *Heap) jsIteratorClose(it *JSIter) { if it==nil || it.owner!=h { panic("invalid iterator") }; h.log("js_iterator_close",it.id); wasDone:=it.done; it.done=true; if !wasDone && it.close!=nil { result:=it.close(it.receiver); if h.jsKind(result)!="jsobject" { panic(vmThrow{kind:"javascript.TypeError"}) } }; it.done=true }'])
    if has_f64:
        lines.insert(1,'import "math"')
        lines=[line.replace('case "i64": value=int64(0); case "dynamic": value=Dynamic{tag:'+go_string(repr(Type('bool')))+',value:false};', 'case "i64": value=int64(0); case "dynamic": value=Dynamic{tag:'+go_string(repr(Type('bool')))+',value:false}; case "f64": value=F64(0);') for line in lines]
        lines.extend(['type F64 uint64',
          'func _f64Op(a,b F64,k string) F64 { x,y:=math.Float64frombits(uint64(a)),math.Float64frombits(uint64(b)); if k=="f64Div" && y==0 { panic(vmThrow{kind:"python.ZeroDivisionError"}) }; var z float64; switch k { case "f64Add": z=x+y; case "f64Sub": z=x-y; case "f64Mul": z=x*y; case "f64Div": z=x/y; default: panic("INVALID_PROGRAM") }; return F64(math.Float64bits(z)) }',
          'func _f64Compare(a,b F64,k string) bool { x,y:=math.Float64frombits(uint64(a)),math.Float64frombits(uint64(b)); switch k { case "f64Eq": return x==y; case "f64Lt": return x<y; case "f64Le": return x<=y; case "f64Gt": return x>y; case "f64Ge": return x>=y; default: panic("INVALID_PROGRAM") } }'])
    if has_bigint:
        lines.insert(1,'import "math/big"')
        lines=[line.replace('case "i64": value=int64(0); case "dynamic": value=Dynamic{tag:'+go_string(repr(Type('bool')))+',value:false};', 'case "i64": value=int64(0); case "dynamic": value=Dynamic{tag:'+go_string(repr(Type('bool')))+',value:false}; case "bigint": value=big.NewInt(0);') for line in lines]
        lines.extend(['func _big(x *big.Int) *big.Int { if x==nil || len(new(big.Int).Abs(x).String())>4096 { panic("RESOURCE_LIMIT") }; return x }',
          'func _bigParse(s string) *big.Int { x,ok:=new(big.Int).SetString(s,10); if !ok { panic("INVALID_PROGRAM") }; return _big(x) }',
          'func _bigDiv(a,b *big.Int,kind string) *big.Int { if b.Sign()==0 { panic(vmThrow{kind:"python.ZeroDivisionError"}) }; q,r:=new(big.Int),new(big.Int); q.QuoRem(a,b,r); if r.Sign()!=0 && a.Sign()!=b.Sign() { q.Sub(q,big.NewInt(1)); r.Add(r,b) }; if kind=="floorDiv" { return _big(q) }; return _big(r) }',
          'func _bigIndex(i *big.Int) int32 { if !i.IsInt64() || i.Int64() < -2147483648 || i.Int64()>2147483647 { panic(vmThrow{kind:"python.IndexError"}) }; return int32(i.Int64()) }',
          'func _unicodeAtBig(s *Unicode,i *big.Int) *Unicode { if !i.IsInt64() || i.Int64() < -2147483648 || i.Int64()>2147483647 { panic(vmThrow{kind:"python.IndexError"}) }; return _unicodeAt(s,int32(i.Int64())) }'])
    if effect_manifest is not None:
        lines.insert(1, 'import ("crypto/sha256"; "encoding/hex")')
        lines.append('func _effectValue(x any, kind string) any { switch kind { case "bool": if _,ok:=x.(bool); ok { return x }; case "i32": if _,ok:=x.(int32); ok { return x }; case "i64": if _,ok:=x.(int64); ok { return x }; case "bytes": if v,ok:=x.(string); ok && len(v)<=1000000 { return v } }; panic("invalid effect result") }')
        lines.append('func _bindEffects(artifacts map[string][]byte, adapters map[string]func([]any)any, permissions map[string]bool) map[string]func([]any)any {')
        lines.append('  if len(artifacts)!='+str(len(effect_manifest['effects']))+' || len(adapters)!='+str(len(effect_manifest['effects']))+' { panic("invalid effect bindings") }; out:=map[string]func([]any)any{}')
        for effect in effect_manifest['effects']:
            symbol=go_string(effect['symbol']);permission=go_string(effect['permission']);digest=go_string(effect['artifactSha256'])
            lines.append('  { if !permissions['+permission+'] { panic("effect permission denied") }; data,ok:=artifacts['+symbol+']; if !ok { panic("missing artifact") }; hash:=sha256.Sum256(data); if hex.EncodeToString(hash[:])!='+digest+' { panic("adapter integrity failure") }; adapter,ok:=adapters['+symbol+']; if !ok || adapter==nil { panic("invalid adapter") }; out['+symbol+']=adapter }')
        lines.extend(['  return out','}'])
    cases=['case "bool": if _,ok:=v.(bool); !ok { panic("invalid dictionary value") }', 'case "i32": if _,ok:=v.(int32); !ok { panic("invalid dictionary value") }', 'case "i64": if _,ok:=v.(int64); !ok { panic("invalid dictionary value") }', 'case "unicode", "unicode?": if v==nil && kind=="unicode?" { return v }; x,ok:=v.(*Unicode); if ok && x==nil && kind=="unicode?" { return x }; if !ok || x==nil || len(x.Points)>1000000 { panic("invalid dictionary value") }; for _,n:=range x.Points { if n<0 || n>1114111 { panic("invalid dictionary value") } }; return &Unicode{Points:append([]int32{},x.Points...)}']
    if has_bigint: cases.append('case "bigint": x,ok:=v.(*big.Int); if !ok { panic("invalid dictionary value") }; return new(big.Int).Set(_big(x))')
    if has_f64: cases.append('case "f64": if _,ok:=v.(F64); !ok { panic("invalid dictionary value") }')
    dynamic_kinds=['bool','i32','i64','unicode']+(['bigint'] if has_bigint else [])+(['f64'] if has_f64 else [])
    dynamic_switch='; '.join('case '+go_string(repr(Type(kind)))+': return Dynamic{tag:d.tag,value:_dictionaryValue('+go_string(kind)+',d.value)}' for kind in dynamic_kinds)
    dynamic_switch+='; '+ '; '.join('case '+go_string(repr(Type('ref',cid,nullable)))+': if o,ok:=d.value.(*Obj); ok && o!=nil && _classAllowed(o.kind,[]string{'+', '.join(go_string(child) for child in classes if cid in classes.mro[child])+'}) { return d }; panic("invalid dynamic reference")' for cid in classes for nullable in (False,True)) if classes else ''
    if has_js:
        dynamic_switch+='; case '+go_string(repr(Type('jssymbol')))+': if symbol,ok:=d.value.(*JSSymbol); ok && symbol!=nil { return d }; panic("invalid symbol")'
        lines=[line.replace('v=_dictionaryValue(d.kind,v); h.log("dict_set",d.id,', 'v=_dictionaryValue(d.kind,v); if dy,ok:=v.(Dynamic); ok { if symbol,ok:=dy.value.(*JSSymbol); ok && symbol.owner!=h { panic("foreign symbol") } }; h.log("dict_set",d.id,').replace('h.arrayIndex(a,i); h.log("array_store",a.id,i);', 'h.arrayIndex(a,i); if dy,ok:=value.(Dynamic); ok { if symbol,ok:=dy.value.(*JSSymbol); ok && symbol.owner!=h { panic("foreign symbol") } }; h.log("array_store",a.id,i);').replace('h.log("array_append",a.id,len(a.values));', 'if dy,ok:=value.(Dynamic); ok { if symbol,ok:=dy.value.(*JSSymbol); ok && symbol.owner!=h { panic("foreign symbol") } }; h.log("array_append",a.id,len(a.values));') for line in lines]
    if global_manifest is not None:
        for cid in classes:
            allowed=[child for child in classes if cid in classes.mro[child]]
            cases.append('case '+go_string(repr(Type('ref',cid)))+': if h,ok:=v.(*ObjectHandle); ok { if h==nil { panic("invalid object reference") }; v=h.value }; o,ok:=v.(*Obj); if !ok || o==nil || !_classAllowed(o.kind,[]string{'+', '.join(go_string(child) for child in allowed)+'}) { panic("invalid object reference") }; return o')
    cases.append('case "dynamic": var d Dynamic; switch x:=v.(type) { case Dynamic: d=x; case *DynamicHandle: if x==nil { panic("invalid dynamic value") }; d=x.value; default: panic("invalid dynamic value") }; switch d.tag { '+dynamic_switch+' }; panic("invalid dynamic tag")')
    lines.append('func _classAllowed(kind string,allowed []string) bool { for _,item:=range allowed { if kind==item { return true } }; return false }')
    lines.append('func _dynamicRefIs(d Dynamic,tags,allowed []string) bool { if !_classAllowed(d.tag,tags) { return false }; o,ok:=d.value.(*Obj); return ok && o!=nil && _classAllowed(o.kind,allowed) }')
    lines.append('func _dynamicRefUnbox(d Dynamic,tags,allowed []string) *Obj { if !_dynamicRefIs(d,tags,allowed) { panic(vmThrow{kind:"python.TypeError"}) }; return d.value.(*Obj) }')
    lines.append('type DynamicHandle struct { value Dynamic }')
    lines.append('func NewDynamic(kind string,value any) *DynamicHandle { switch kind { '+ '; '.join('case '+go_string(kind)+': return &DynamicHandle{value:Dynamic{tag:'+go_string(repr(Type(kind)))+',value:_dictionaryValue('+go_string(kind)+',value)}}' for kind in dynamic_kinds) +' }; panic("invalid dynamic kind") }')
    lines.append('func (d *DynamicHandle) Value() any { if d==nil { panic("invalid dynamic handle") }; return _dictionaryValue("dynamic",d).(Dynamic).value }')
    lines.append('func _dictionaryValue(kind string,v any) any { switch kind { '+ '; '.join(cases) +' }; return v }')
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        allowed=['bool','i32','i64','unicode','dynamic']+(['bigint'] if has_bigint else [])+(['f64'] if has_f64 else [])+[repr(Type('ref',cid)) for cid in classes]
        allow_expr=' && '.join('kind!='+go_string(x) for x in allowed)
        lines.append('func ReferenceKind(nominal string) string { '+''.join('if nominal=='+go_string(cid)+' { return '+go_string(repr(Type('ref',cid)))+' }; ' for cid in classes)+'panic("unknown nominal") }')
        lines.extend(['type Project struct { heap *Heap; contract string }',
          'type ArrayHandle struct { owner *Heap; value *Arr }', 'type AddressHandle struct { owner *Heap; value *Addr }',
          'func ownedAddress(p *Project,h *AddressHandle) *Addr { if p==nil || p.heap==nil || h==nil || h.owner!=p.heap || h.value==nil || h.value.owner!=p.heap { panic("invalid address handle") }; return h.value }',
          'func AddressRead(p *Project,h *AddressHandle) any { a:=ownedAddress(p,h); return _dictionaryValue(a.kind,p.heap.addressLoad(a)) }',
          'func AddressWrite(p *Project,h *AddressHandle,value any) { a:=ownedAddress(p,h); p.heap.addressStore(a,_dictionaryValue(a.kind,value)) }',
          'func AddressAdvance(p *Project,h *AddressHandle,delta int64) *AddressHandle { a:=ownedAddress(p,h); return &AddressHandle{owner:p.heap,value:p.heap.addressAdd(a,delta)} }',
          'func InvalidateAddressBase(p *Project,h *AddressHandle) { a:=ownedAddress(p,h); p.heap.addressInvalidate(a.base) }',
          'func ArrayAddress(p *Project,h *ArrayHandle,offset int64) *AddressHandle { if p==nil || h==nil || h.owner!=p.heap || h.value==nil || h.value.owner!=p.heap || (h.value.kind!="bool" && h.value.kind!="i32" && h.value.kind!="i64") { panic("invalid array handle") }; return &AddressHandle{owner:p.heap,value:p.heap.addressArray(h.value,offset)} }',
          'func FieldAddress(p *Project,h *ObjectHandle,field string) *AddressHandle { if p==nil || h==nil || h.owner!=p.heap || h.value==nil || h.value.owner!=p.heap { panic("invalid object handle") }; '+''.join('if h.value.kind=='+go_string(cid)+' && field=='+go_string(name)+' { return &AddressHandle{owner:p.heap,value:p.heap.addressField(h.value,field,'+go_string(t.kind)+')} }; ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'panic("unsupported address field") }',
          'func InvalidateArrayAddressBase(p *Project,h *ArrayHandle) { if p==nil || h==nil || h.owner!=p.heap { panic("invalid array handle") }; p.heap.addressInvalidate(h.value) }',
          'func InvalidateObjectAddressBase(p *Project,h *ObjectHandle) { if p==nil || h==nil || h.owner!=p.heap { panic("invalid object handle") }; p.heap.addressInvalidate(h.value) }',
          'func NewAddressArray(p *Project,kind string,items []any,offset int64) *AddressHandle { if p==nil || p.heap==nil || (kind!="bool" && kind!="i32" && kind!="i64") || len(items)>1000000 || offset<0 || offset>int64(len(items)) { panic("invalid address input") }; h:=p.heap; values:=make([]any,len(items)); for i,v:=range items { values[i]=_dictionaryValue(kind,v) }; if h.sequence+1>10000 || h.elements+len(values)>1000000 || len(h.events)+len(values)+1>100000 { panic("RESOURCE_LIMIT") }; a:=h.arrayNew(kind,int32(len(values))); for i,v:=range values { h.arrayStore(a,int32(i),v) }; return &AddressHandle{owner:h,value:h.addressArray(a,offset)} }', 'type ObjectHandle struct { owner *Heap; value *Obj }', 'type DictionaryHandle struct { owner *Heap; value *Dict }', 'type DictionaryEntry struct { Key []int32; Value any }',
          'func NewDictionary(project *Project,kind string,entries []DictionaryEntry) *DictionaryHandle { if project==nil || project.heap==nil || ('+allow_expr+') { panic("invalid dictionary contract") }; h:=project.heap; if len(entries)+len(h.events)+1>100000 { panic("RESOURCE_LIMIT") }; seen:=map[string]bool{}; checked:=make([]DictionaryEntry,0,len(entries)); units,work:=0,0; for _,e:=range entries { work+=len(e.Key); if work>1000000 { panic("RESOURCE_LIMIT") }; k:=&Unicode{Points:append([]int32{},e.Key...)}; for _,x:=range k.Points { if x<0 || x>1114111 { panic("invalid dictionary key") } }; key:=_dictKey(k); if !seen[key] { seen[key]=true; units+=len(k.Points) }; v:=_dictionaryValue(kind,e.Value); if o,ok:=v.(*Obj); ok && o.owner!=h { panic("foreign object") }; if d,ok:=v.(Dynamic); ok { if o,ok:=d.value.(*Obj); ok && o.owner!=h { panic("foreign dynamic object") } }; checked=append(checked,DictionaryEntry{Key:k.Points,Value:v}) }; if h.sequence>=10000 || h.elements+len(seen)>1000000 || h.keyUnits+units>1000000 { panic("RESOURCE_LIMIT") }; d:=h.dictNew(kind); for _,e:=range checked { h.dictSet(d,&Unicode{Points:e.Key},e.Value) }; return &DictionaryHandle{owner:h,value:d} }',
          'func DictionaryItems(project *Project,handle *DictionaryHandle) []DictionaryEntry { if project==nil || handle==nil || handle.owner!=project.heap { panic("invalid dictionary handle") }; h:=project.heap; out:=make([]DictionaryEntry,0,len(handle.value.order)); for i:=range handle.value.order { k:=h.dictKeyAt(handle.value,int32(i)); value:=h.dictGet(handle.value,k); if d,ok:=value.(Dynamic); ok { value=&DynamicHandle{value:d} }; if o,ok:=value.(*Obj); ok { value=&ObjectHandle{owner:h,value:o} }; out=append(out,DictionaryEntry{Key:k.Points,Value:value}) }; return out }',
          'func _globalCheck(heap *Heap,name string,value any) any { switch name {'])
        for declaration in global_manifest['globals']:
            name=go_string(declaration['name']);kind=declaration['type']['kind']
            if kind=='dynamic':
                constraint='' if declaration.get('constraint')!='js-object-or-nullish' else 'if d.tag!='+go_string(repr(Type('jsobject')))+' && d.tag!='+go_string(repr(Type('jsnull')))+' && d.tag!='+go_string(repr(Type('jsundefined')))+' { panic("JavaScript object global constraint") }; '
                lines.append('  case '+name+': var d Dynamic; switch x:=value.(type) { case Dynamic: d=x; case *DynamicHandle: if x==nil { panic("invalid dynamic global") }; d=x.value; default: panic("invalid dynamic global") }; '+constraint+'switch d.tag { case '+go_string(repr(Type('jsnull')))+', '+go_string(repr(Type('jsundefined')))+': if d.value!=nil { panic("invalid nullish global") }; return d; case '+go_string(repr(Type('jsobject')))+', '+go_string(repr(Type('jsfunction')))+', '+go_string(repr(Type('jssymbol')))+': heap.jsKind(d); return d; case '+go_string(repr(Type('text')))+': x,ok:=d.value.(*Text); if !ok || x==nil || len(x.Units)>1000000 { panic("invalid text global") }; return Dynamic{tag:d.tag,value:&Text{Units:append([]uint16{},x.Units...)}} }; checked:=_dictionaryValue("dynamic",d).(Dynamic); if o,ok:=checked.value.(*Obj); ok && o.owner!=heap { panic("foreign dynamic object") }; return checked')
            else:
                typ={'bool':'bool','i32':'int32','i64':'int64','bigint':'*big.Int','f64':'F64','bytes':'string'}[kind]
                bound='; if len(x)>1000000 { panic("invalid global value") }' if kind=='bytes' else '; x=new(big.Int).Set(_big(x))' if kind=='bigint' else ''
                lines.append('  case '+name+': x,ok:=value.('+typ+'); if !ok { panic("invalid global value") }'+bound+'; return x')
        lines.extend(['  default: panic("unknown global") } }',
          'func NewProject(initial map[string]any) *Project { if len(initial)!='+str(len(global_manifest['globals']))+' { panic("invalid globals") }; h:=&Heap{events:[]any{},globals:map[string]any{}}'])
        for declaration in global_manifest['globals']:
            name=go_string(declaration['name']);lines.append('  { value,ok:=initial['+name+']; if !ok { panic("missing global") }; h.globals['+name+']=_globalCheck(h,'+name+',value) }')
        lines.extend(['  return &Project{heap:h,contract:'+go_string(contract)+'}', '}',
          'func DynamicJSNull() *DynamicHandle { return &DynamicHandle{value:Dynamic{tag:'+go_string(repr(Type('jsnull')))+',value:nil}} }',
          'func DynamicJSUndefined() *DynamicHandle { return &DynamicHandle{value:Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil}} }',
          'func _globalRead(h *Heap,name string) any { value,ok:=h.globals[name]; if !ok { panic("unknown global") }; h.log("global_load",name); return _globalCheck(h,name,value) }',
          'func _globalWrite(h *Heap,name string,value any) { value=_globalCheck(h,name,value); h.log("global_store",name); h.globals[name]=value }'])
    if has_js:
        lines=[line.replace('if o,ok:=d.value.(*Obj); ok && o.owner!=h { panic("foreign dynamic object") } }; checked=append(checked,DictionaryEntry', 'if o,ok:=d.value.(*Obj); ok && o.owner!=h { panic("foreign dynamic object") }; if symbol,ok:=d.value.(*JSSymbol); ok && symbol.owner!=h { panic("foreign symbol") } }; checked=append(checked,DictionaryEntry') for line in lines]
    if has_js:
        for i,line in enumerate(lines):
            if 'func (h *Heap) jsSetPrototype(' in line: line=line.replace('h.jsObjectCheck(o);','h.jsObjectCheck(o); if o.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation") };',1)
            if any(marker in line for marker in ('func (h *Heap) jsGetDepth(', 'func (h *Heap) jsObjectHas(', 'func (h *Heap) jsSetDepth(')):
                line=line.replace('for x:=o;x!=nil;x=x.prototype {', 'for x:=o;x!=nil;x=x.prototype { h.jsVisibleKey(x,key);',1)
            if any(marker in line for marker in ('func (h *Heap) jsObjectGetIteratorSymbol(', 'func (h *Heap) jsObjectHasIteratorSymbol(', 'func (h *Heap) jsObjectSetIteratorSymbol(')):
                line=line.replace('for x:=o; x!=nil; x=x.prototype {', 'for x:=o; x!=nil; x=x.prototype { h.jsVisible(x);',1)
            if any(marker in line for marker in ('func (h *Heap) jsSetDepth(', 'func (h *Heap) jsPrepareProperty(')): line=line.replace('h.jsObjectCheck(o);','h.jsObjectCheck(o); h.jsCheckWrapperKey(o,key);',1)
            if 'func (h *Heap) jsObjectDelete(' in line: line=line.replace('h.jsObjectCheck(o);','h.jsObjectCheck(o); if o.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript intrinsic descriptor") }; if h.jsWrapperFixed(o,key) { h.log("js_property_delete",o.id); return false };',1)
            if any(marker in line for marker in ('func (h *Heap) jsObjectSetIteratorSymbol(', 'func (h *Heap) jsObjectDefineIteratorSymbol(', 'func (h *Heap) jsObjectDefineCallableIteratorAccessor(', 'func (h *Heap) jsObjectDeleteIteratorSymbol(')): line=line.replace('h.jsObjectCheck(o);','h.jsObjectCheck(o); h.jsRejectWrapperMutation(o);',1)
            if 'func (h *Heap) jsObjectHasOwnIteratorSymbol(' in line or 'func (h *Heap) jsObjectKeys(' in line: line=line.replace('h.jsObjectCheck(o);','h.jsObjectCheck(o); if o.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor") };',1)
            if 'func (h *Heap) jsCallBuiltin(' in line:
                line=line.replace('str:="[object "+labels[rk]+"]";', 'label:=labels[rk]; if rk=="jsobject" { o:=receiver.value.(*JSObj); if o.intrinsic!="" { label=o.intrinsic } else if o.boxed!=nil { label=labels[h.jsKind(*o.boxed)] } }; str:="[object "+label+"]";',1)
                line=line.replace('o:=receiver.value.(*JSObj); h.log("js_property_has",o.id);', 'o:=receiver.value.(*JSObj); if o.intrinsic!="" { panic("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor") }; h.log("js_property_has",o.id);',1)
            lines[i]=line
    if has_cfg_jump: lines.extend(['type cfgJump struct { target string; args []any }','type slotRef struct { get func() any }','func _resolveSlot(value any) any { if ref,ok:=value.(slotRef); ok { return ref.get() }; return value }'])
    for fn in functions.values():
        scope={};params=[]
        for param in fn['params']: scope[param['id']]=param['type'];params.append(v(param['id'])+' '+typename(param['type']))
        ret=typename(fn['returns'])
        lines.append('func _f'+fn['id']+'(_heap *Heap'+''.join(', '+p for p in params)+') '+('(_result '+ret+')' if ret else '')+' {')
        recover='if value:=recover(); value!=nil { if done, ok:=value.(completion); ok { '+('_result = done.value.('+ret+'); ' if ret else '_ = done; ')+'return }; panic(value) }'
        lines.append('\tdefer func() { '+recover+' }()')
        for param in fn['params']: lines.append('\t_ = '+v(param['id']))
        lines.extend(lower(fn['body'],scope,'\t',required=True));lines.append('\tpanic("unreachable region end")');lines.append('}')
    args=[v(op['id'])+' '+typename(op['type']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('func _execute(_heap *Heap'+''.join(', '+a for a in args)+') (_result any) {');lines.append('\tdefer func() { if value:=recover(); value!=nil { if done, ok:=value.(completion); ok { _result=done.value; return }; panic(value) } }()');lines.extend(lower(instructions,{},'\t',top=True,required=True));lines.append('\tpanic("unreachable region end")');lines.append('}')
    args=[v(op['id'])+' '+('*DictionaryHandle' if op['type'].kind=='dict' else '*ObjectHandle' if op['type'].kind=='ref' else '*ArrayHandle' if op['type'].kind=='array' else '*AddressHandle' if op['type'].kind=='address' else typename(op['type'])) for op in inputs]
    values=', '.join(v(op['id'])+'_value' if op['type'].kind in ('dict','ref','array','address') else v(op['id']) for op in inputs)
    if global_manifest is not None: args+=['project *Project']
    if effect_manifest is not None: args+=['effectArtifacts map[string][]byte','effectAdapters map[string]func([]any)any','effectPermissions map[string]bool']
    lines.append('func Run('+', '.join(args)+') (result Result) {')
    for op in inputs:
        arg=v(op['id']);kind=op['type'].kind
        if kind=='bigint': lines.append('\t'+arg+' = new(big.Int).Set(_big('+arg+'))')
        if kind=='bytes': lines.append('\tif len('+arg+') > 1000000 { panic("invalid input") }')
        if kind in ('text','unicode'):
            field='Units' if kind=='text' else 'Points'; typ='uint16' if kind=='text' else 'int32'
            if not op['type'].nullable: lines.append('\tif '+arg+' == nil { panic("invalid input") }')
            lines.append('\tif '+arg+' != nil {')
            lines.append('\t\tif len('+arg+'.'+field+') > 1000000 { panic("invalid input") }')
            if kind=='unicode': lines.append('\t\tfor _, point := range '+arg+'.Points { if point < 0 || point > 1114111 { panic("invalid input") } }')
            lines.append('\t\t'+arg+' = &'+('Text' if kind=='text' else 'Unicode')+'{'+field+': append([]'+typ+'{}, '+arg+'.'+field+'...)}')
            lines.append('\t}')
    if global_manifest is not None:
        lines.append('\tif project==nil || project.heap==nil || project.contract!='+go_string(contract)+' { panic("invalid project state") }; _heap:=project.heap; eventStart:=len(_heap.events)')
    else: lines.append('\t_heap := &Heap{events:[]any{}}')
    for op in inputs:
        kind=op['type'].kind
        if kind not in ('dict','ref','array','address'): continue
        arg=v(op['id']); nullable=op['type'].nullable
        if kind=='dict': condition=arg+'.owner!=_heap || '+arg+'.value==nil || '+arg+'.value.kind!='+go_string(dict_kind(op['type'].element))
        elif kind=='ref':
            allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]; checks=' && '.join(arg+'.value.kind!='+go_string(cid) for cid in allowed)
            condition=arg+'.owner!=_heap || '+arg+'.value==nil || ('+checks+')'
        else: condition=arg+'.owner!=_heap || '+arg+'.value==nil || '+arg+'.value.owner!=_heap || '+arg+'.value.kind!='+go_string(op['type'].element.kind)
        if not nullable: lines.append('\tif '+arg+'==nil { panic("invalid '+kind+' handle") }')
        lines.append('\tvar '+arg+'_value '+typename(op['type'])+'; if '+arg+'!=nil { if '+condition+' { panic("invalid '+kind+' handle") }; '+arg+'_value='+arg+'.value }')
    if effect_manifest is not None: lines.append('\tpreviousEffects:=_heap.effects; _heap.effects = _bindEffects(effectArtifacts,effectAdapters,effectPermissions); defer func() { _heap.effects=previousEffects }()')
    if global_manifest is not None: lines.append('\tpreviousGraph:=_heap.callbackGraph; _heap.callbackGraph='+go_string(graph_id)+'; defer func() { _heap.callbackGraph=previousGraph }()')
    lines.extend([ '\tdefer func() { if value := recover(); value != nil { if thrown, ok := value.(vmThrow); ok { payload:=any(thrown.kind); if thrown.payload!=nil { payload=thrown.payload }; result = Result{Kind:"throw", Value:payload, Events:_heap.events} } else { panic(value) } } }()', ('\tvalue:=_execute(_heap'+(' , '+values if values else '')+'); if d,ok:=value.(*Dict); ok { if d==nil { value=nil } else { value=&DictionaryHandle{owner:_heap,value:d} } }; if o,ok:=value.(*Obj); ok { if o==nil { value=nil } else { value=&ObjectHandle{owner:_heap,value:o} } }; if a,ok:=value.(*Arr); ok { if a==nil { value=nil } else { value=&ArrayHandle{owner:_heap,value:a} } }; if a,ok:=value.(*Addr); ok { if a==nil { value=nil } else { value=&AddressHandle{owner:_heap,value:a} } }; return Result{Kind:"return",Value:value,Events:_heap.events}' if global_manifest is not None else '\treturn Result{Kind:"return", Value:_execute(_heap'+(' , '+values if values else '')+'), Events:_heap.events}'), '}'])
    if global_manifest is not None:
        lines=[line.replace('Events:_heap.events}', 'Events:append([]any{},_heap.events[eventStart:]...)}') for line in lines]
    return '\n'.join(lines)+'\n'
