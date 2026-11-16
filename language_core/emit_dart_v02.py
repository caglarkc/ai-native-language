"""Experimental Dart VM lowering for P/0.2 functions and regions."""
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_dart(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','Dart shared global type')
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','Dart address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','Dart array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs=[op for op in instructions if op['op']=='input']
    names={'bool':'bool','i32':'int','i64':'int','text':'List<int>?','unicode':'List<int>?','bytes':'List<int>?','bigint':'BigInt','f64':'F64','ref':'Obj?','array':'Arr?','dict':'Dict?','address':'Addr?','dynamic':'Dynamic','exception':'PException','unit':'void','jsobject':'JSObj','jsiterator':'JSIter','jsundefined':'Object?','jsnull':'Object?'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','Dart 0.2 type')
        return names[t.kind]
    def v(key): return '_v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind
    def text(value):
        raw=value.encode('utf-16-le','surrogatepass')
        return 'String.fromCharCodes(['+', '.join(str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'])'
    def terminal(region):
        if not region: return False
        op=region[-1]
        if op['op']=='cfgUnit': return cfg_terminates(op,terminal)
        if op['op'] in ('return','returnUnit','throw','throwValue','cfgJump'): return True
        if op['op'] in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard'): return terminal(op['body'])
        if op['op']=='if': return terminal(op['then']) and terminal(op['else'])
        if op['op']=='try':
            handlers=op['handlers'].values() if isinstance(op['handlers'],dict) else (x['body'] for x in op['handlers'])
            return terminal(op['finally']) or terminal(op['body']) and all(terminal(x) for x in handlers)
        return False
    pending=[instructions];has_cfg_jump=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard'): has_cfg_jump=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False,required=False):
        nonlocal sequence
        out=[]
        for index,op in enumerate(region):
            kind=op['op']
            if kind in ('function','input'):
                if not top: fail('UNSUPPORTED_FEATURE','Dart 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Dart 0.2 nonterminal return')
                out.append(indent+('return '+v(op['value'])+';' if kind=='return' else 'return null;' if top else 'return;'));continue
            if kind=='stateScope':
                out.append(indent+'{')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'  '+typename(slot['type'])+' _s'+slot['id']+' = '+v(slot['initial'])+';')
                out.extend(lower(op['body'],dict(scope),indent+'  ',top=top));out.append(indent+'}');continue
            if kind=='stateGet':
                t=slot_types[op['slot']];scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = _s'+op['slot']+';');continue
            if kind=='stateSet':
                out.append(indent+'_s'+op['slot']+' = '+v(op['value'])+';');continue
            if kind=='cfgJump':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Dart nonterminal CFG jump')
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['_StateRef(() => _s'+refs[i]+')' if i in refs else v(x) for i,x in enumerate(op['args'])]
                out.append(indent+'throw _CfgJump('+text(op['target'])+', <Object?>['+', '.join(args)+']);');continue
            if kind=='throwValue':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Dart nonterminal throw')
                out.append(indent+'throw VMThrow.object('+v(op['value'])+');');continue
            if kind=='throw':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Dart 0.2 nonterminal throw')
                out.append(indent+'throw VMThrow('+text(op['type'])+');');continue
            if kind=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);flag='_iteratorClose'+uid;out.append(indent+'bool '+flag+' = true;');out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top))
                if not terminal(op['body']): out.append(indent+'  '+flag+' = false;')
                out.append(indent+'} on _CfgJump catch (_iteratorJump'+uid+') {');out.append(indent+'  if (_iteratorJump'+uid+'.target == '+text(op['continueTarget'])+') '+flag+' = false;');out.append(indent+'  rethrow;');out.append(indent+'} on VMThrow catch (_iteratorError'+uid+') {');out.append(indent+'  '+flag+' = false;');out.append(indent+'  try { if (!_heap.jsIteratorDone('+iterator+')) _heap.jsIteratorClose('+iterator+'); } on VMThrow catch (_) {}');out.append(indent+'  rethrow;');out.append(indent+'} catch (_) {');out.append(indent+'  '+flag+' = false;');out.append(indent+'  rethrow;');out.append(indent+'} finally {');out.append(indent+'  if ('+flag+' && !_heap.jsIteratorDone('+iterator+')) _heap.jsIteratorClose('+iterator+');');out.append(indent+'}');continue
            if kind=='jsIteratorGuardThrow':
                out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top));out.append(indent+'} on VMThrow catch (_iteratorError) {');out.append(indent+'  try { if (!_heap.jsIteratorDone('+v(op['iterator'])+')) _heap.jsIteratorClose('+v(op['iterator'])+'); } on VMThrow catch (_) {}');out.append(indent+'  rethrow;');out.append(indent+'}');continue
            if kind=='try':
                out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top));out.append(indent+'}')
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                if handlers:
                    sequence+=1;uid=str(sequence);out.append(indent+'on VMThrow catch (_error'+uid+') {')
                    for i,(name,body,poly,bind) in enumerate(handlers):
                        test='_matchesThrow(_error'+uid+', '+text(name)+')' if poly else '_error'+uid+'.type == '+text(name)
                        out.append(indent+'  '+('if' if i==0 else 'else if')+' ('+test+') {');local=dict(scope)
                        if bind is not None:
                            out.append(indent+'    if (_error'+uid+'.payload==null) throw StateError("exception payload unavailable");');out.append(indent+'    final '+v(bind)+' = _error'+uid+'.payload!;');local[bind]=Type('exception')
                        out.extend(lower(body,local,indent+'    ',top=top));out.append(indent+'  }')
                    out.append(indent+'  else { rethrow; }');out.append(indent+'}')
                out.append(indent+'finally {');out.extend(lower(op['finally'],dict(scope),indent+'  ',top=top));out.append(indent+'}');continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Dart 0.2 unreachable continuation')
                out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  ',top=top));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  ',top=top));out.append(indent+'}');continue
            if kind=='loop':
                sequence+=1;uid=str(sequence);local=dict(scope)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+typename(t)+' '+v(item['id'])+' = '+v(item['initial'])+';')
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Dart 0.2 unconditional loop condition completion')
                out.append(indent+'while (true) {');out.extend(lower(op['condition'],local,indent+'  ',top=top));out.append(indent+'  if (!'+v(op['test'])+') break;')
                inner=dict(local);out.extend(lower(op['body'],inner,indent+'  ',top=top))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'  final _next'+uid+'_'+str(i)+' = '+v(value)+';')
                    for i,item in enumerate(op['state']): out.append(indent+'  '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+typename(t)+' '+v(item['result'])+' = '+v(item['id'])+';')
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']) and not (kind=='cfgUnit' and index==len(region)-1 and terminal([op])): fail('UNSUPPORTED_FEATURE','Dart CFG without normal exit')
                for block in op['blocks']:
                    for p in block['params']:
                        typ=typename(p['type']);out.append(indent+'late '+typ+' '+v(p['id'])+' = throw StateError("uninitialized CFG value");')
                if kind=='cfg':
                    typ=typename(op['type']);out.append(indent+'late '+typ+' '+v(op['id'])+' = throw StateError("uninitialized CFG result");')
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(p,arg) in enumerate(zip(params,args)): lines.append(level+'final _edge'+uid+'_'+str(i)+' = '+v(arg)+';')
                    for i,p in enumerate(params): lines.append(level+v(p['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target])+';',level+'continue cfg'+uid+';']);return lines
                for p,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(p['id'])+' = '+v(arg)+';')
                out.extend([indent+'int _pc'+uid+' = '+str(numbers[op['entry']])+';',indent+'cfg'+uid+': while (true) {'])
                if has_cfg_jump: out.append(indent+'  try {')
                switch_indent=indent+('    ' if has_cfg_jump else '  ')
                out.append(switch_indent+'switch (_pc'+uid+') {')
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(switch_indent+'  case '+str(numbers[block['id']])+': {');out.extend(lower(block['body'],local,switch_indent+'    ',top=top));term=block['term'];level=switch_indent+'    '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'break cfg'+uid+';'])
                    elif term['kind']=='yieldUnit': out.append(level+'break cfg'+uid+';')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                    out.append(switch_indent+'  }')
                out.extend([switch_indent+'  default: throw StateError("invalid CFG program counter");',switch_indent+'}'])
                if has_cfg_jump:
                    out.append(indent+'  } on _CfgJump catch (_jump'+uid+') {')
                    for index,block in enumerate(op['blocks']):
                        level=indent+'    ';out.append(level+('if' if index==0 else 'else if')+' (_jump'+uid+'.target == '+text(block['id'])+') {')
                        for i,param in enumerate(block['params']): out.append(level+'  '+v(param['id'])+' = _resolveSlot(_jump'+uid+'.args['+str(i)+']) as '+typename(param['type'])+';')
                        out.append(level+'  _pc'+uid+' = '+str(index)+';');out.append(level+'  continue cfg'+uid+';');out.append(level+'}')
                    out.append(indent+'    else { rethrow; }');out.append(indent+'  }')
                out.append(indent+'}')
                if kind=='cfgUnit' and terminal([op]) and any(b['term']['kind']=='yieldUnit' and not terminal(b['body']) for b in op['blocks']): out.append(indent+'throw StateError("unreachable CFG exit");')
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];typename(t);sequence+=1;uid=str(sequence)
                out.append(indent+'final _class'+uid+' = _heap.objectClass('+v(op['receiver'])+');');out.append(indent+'late '+typename(t)+' '+v(op['id'])+';')
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=', '.join([v(op['receiver'])]+[v(x) for x in op['args']]);out.append(indent+('if' if i==0 else 'else if')+' (_class'+uid+' == '+text(nominal)+') { '+v(op['id'])+' = _f'+callee+'('+args+'); }')
                out.append(indent+'else { throw StateError("invalid virtual target"); }');scope[op['id']]=t;continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expression='_state.read('+text(op['name'])+') as '+typename(t)
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                out.append(indent+'_state.write('+text(op['name'])+', '+v(op['value'])+');');continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];args=[]
                for arg,param in zip(op['args'],op['params']): args.append('List<int>.unmodifiable('+v(arg)+'!)' if param.kind=='bytes' else v(arg))
                expression='_effectValue(_heap.effects['+text(op['symbol'])+']!(['+', '.join(args)+']), '+text(t.kind)+') as '+typename(t)
            elif kind=='const':
                t=op['type'];typename(t);value=op['value'];expression='BigInt.parse('+text(str(value))+')' if t.kind=='bigint' else 'null' if t.kind in ('text','unicode','ref','array','address') else ('true' if value else 'false') if t.kind=='bool' else str(value)
            elif kind=='text': t=Type('text');expression='List<int>.unmodifiable(['+', '.join(str(x) for x in op['units'])+'])'
            elif kind=='f64': t=Type('f64');expression='F64(0x'+op['bits'][:8]+',0x'+op['bits'][8:]+')'
            elif kind=='f64Neg': t=Type('f64');expression='F64('+v(op['value'])+'.hi ^ 0x80000000,'+v(op['value'])+'.lo)'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expression=('_f64Compare' if t.kind=='bool' else '_f64Op')+'('+v(op['left'])+', '+v(op['right'])+', '+text(kind)+')'
            elif kind=='bigintToIndex': t=Type('i32');expression='_bigIndex('+v(op['value'])+')'
            elif kind=='i64ToI32': t=Type('i32');expression=v(op['value'])+'.toSigned(32)'
            elif kind=='i32ToI64': t=Type('i64');expression=v(op['value'])
            elif kind=='i32ToBigint': t=Type('bigint');expression='BigInt.from('+v(op['value'])+')'
            elif kind=='unicodeAtBig': t=Type('unicode');expression='_unicodeAtBig('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='bytes': t=Type('bytes');expression='List<int>.unmodifiable(['+', '.join(str(x) for x in op['units'])+'])'
            elif kind=='bytesConcat': t=Type('bytes');expression='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='bytesLength': t=Type('i32');expression=v(op['text'])+'!.length'
            elif kind=='bytesToUnicode': t=Type('unicode');expression='List<int>.unmodifiable('+v(op['text'])+'!)'
            elif kind=='unicode': t=Type('unicode');expression='List<int>.unmodifiable(['+', '.join(str(x) for x in op['points'])+'])'
            elif kind=='concat': t=Type('text');expression='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');expression='_text('+v(op['text'])+').length'
            elif kind=='charAt': t=Type('i32');expression='_charAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textUnitAt': t=Type('text');expression='<int>[_charAt('+v(op['text'])+', '+v(op['index'])+')]'
            elif kind=='codePointLength': t=Type('i32');expression='_codePointLength('+v(op['text'])+')'
            elif kind=='codePointAt': t=Type('text');expression='_codePointAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textOrElse': t=Type('text');expression='('+v(op['text'])+' ?? '+v(op['fallback'])+')'
            elif kind=='textEquals': t=Type('bool');expression='_equal(_text('+v(op['left'])+'), '+v(op['right'])+')'
            elif kind=='unicodeConcat': t=Type('unicode');expression='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='unicodeLength': t=Type('i32');expression=v(op['text'])+'!.length'
            elif kind=='unicodeAt': t=Type('unicode');expression='_unicodeAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='unicodeEquals': t=Type('bool');expression='_equal('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='exceptionNew': t=Type('exception');expression='PException('+text(op['name'])+', ['+', '.join(text(x) for x in op['ancestors'])+'], '+v(op['message'])+'!)'
            elif kind=='exceptionMessage': t=Type('unicode');expression=v(op['value'])+'.message'
            elif kind=='exceptionIs': t=Type('bool');expression='_matchesException('+v(op['value'])+', '+text(op['name'])+')'
            elif kind=='dynamicBox': t=Type('dynamic');expression='Dynamic('+text(repr(scope[op['value']]))+', '+v(op['value'])+')'
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');expression='Dynamic('+text(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+', null)'
            elif kind=='jsFunctionNew':
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_functionCapture'+str(sequence)+'_'+str(i);out.append(indent+'final '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_receiver']+['_args['+str(i)+']' for i in range(op['arity'])]+names)
                if global_manifest is not None:
                    heapname='_functionHeap'+str(sequence);out.append(indent+'final '+heapname+' = _heap;');call=heapname+'.sharedCall('+text(graph_id)+', '+text(op['callee'])+', <Object?>['+args+']) as Dynamic'
                else: call='_f'+op['callee']+'('+args+')'
                t=Type('dynamic');expression='_heap.jsFunctionNew('+str(op['arity'])+', (JSObj _receiver,List<Dynamic> _args) => '+call+', '+str(len(names))+')'
            elif kind=='jsSymbolNew': t=Type('dynamic');expression='_heap.jsSymbolNew('+v(op['description'])+')'
            elif kind=='jsSymbolIterator': t=Type('dynamic');expression='_heap.jsSymbolIterator()'
            elif kind=='jsToPropertyKeyValue': t=Type('dynamic');expression='_heap.jsToPropertyKeyValue('+v(op['value'])+')'
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'jsObjectGetSymbol','jsObjectHasSymbol':'jsObjectHasSymbol','jsObjectHasOwnSymbol':'jsObjectHasSymbol','jsObjectDeleteSymbol':'jsObjectDeleteSymbol'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnSymbol' else ', false' if kind=='jsObjectHasSymbol' else '')+')'
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'jsObjectGetProperty','jsObjectHasProperty':'jsObjectHasProperty','jsObjectHasOwnProperty':'jsObjectHasProperty','jsObjectDeleteProperty':'jsObjectDeleteProperty'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnProperty' else ', false' if kind=='jsObjectHasProperty' else '')+')'
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                out.append(indent+'_heap.jsObjectSetProperty('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefinePropertyData' else ', false')+');');continue
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                out.append(indent+'_heap.jsObjectSetSymbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefineSymbolData' else ', false')+');');continue
            elif kind in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expression='_heap.'+('jsCallBuiltin' if kind=='jsCallBuiltin' else 'jsCall')+'('+v(op['function'])+', '+v(op['receiver'])+', <Dynamic>['+', '.join(v(x) for x in op['args'])+'])'
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');expression='_heap.jsObjectGetPrototype('+v(op['object'])+')'
            elif kind=='jsObjectNew': t=Type('jsobject');expression='_heap.jsObjectNew()'
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');expression='_heap.'+kind+'('+v(op['object'])+')'
            elif kind=='jsObjectSetIteratorSymbol': out.append(indent+'_heap.jsObjectSetIteratorSymbol('+v(op['object'])+', '+v(op['value'])+');');continue
            elif kind=='jsObjectDefineIteratorSymbol': out.append(indent+'_heap.jsObjectDefineIteratorSymbol('+v(op['object'])+', '+v(op['value'])+');');continue
            elif kind=='jsToObject': t=Type('jsobject');expression='_heap.jsToObject('+v(op['value'])+')'
            elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'): t=Type('dynamic');expression='_heap.'+('jsPrimitiveGet' if kind=='jsPrimitiveGet' else 'jsPrimitiveGetReceiver')+'('+v(op['value'])+', '+v(op['key'])+'!)'
            elif kind=='jsPrimitiveSetReceiver': t=Type('bool');expression='_heap.jsPrimitiveSetReceiver('+v(op['receiver'])+', '+v(op['key'])+'!, '+v(op['value'])+')'
            elif kind=='jsRequireObject': t=Type('jsobject');expression='_heap.jsRequireObject('+v(op['value'])+')'
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');expression='_heap.jsIteratorFromObject('+v(op['object'])+')'
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');expression='_heap.jsObjectDefaultPrototype()'
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if kind=='jsStrictEqual' else v(op['value']);expression='_heap.'+{'jsTruthy':'jsTruthy','jsTypeof':'jsTypeof','jsStrictEqual':'jsStrictEqual','jsToPropertyKey':'jsToPropertyKey'}[kind]+'('+args+')'
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'jsObjectGet','jsObjectHas':'jsObjectHas','jsObjectHasOwn':'jsObjectHas','jsObjectDelete':'jsObjectDelete'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+('!, true' if kind=='jsObjectHasOwn' else '!, false' if kind=='jsObjectHas' else '!')+')'
            elif kind=='jsObjectUpdateDataDescriptor': out.append(indent+'_heap.jsObjectUpdateDataDescriptor('+v(op['object'])+', '+v(op['key'])+'!, '+v(op['value'])+', '+str(op['hasValue']).lower()+', '+', '.join('null' if op[x] is None else str(op[x]).lower() for x in ('writable','enumerable','configurable'))+');');continue
            elif kind=='jsObjectDefineDataDescriptor': out.append(indent+'_heap.jsObjectDefineDataDescriptor('+v(op['object'])+', '+v(op['key'])+'!, '+v(op['value'])+', '+str(op['writable']).lower()+', '+str(op['enumerable']).lower()+', '+str(op['configurable']).lower()+');');continue
            elif kind in ('jsObjectSet','jsObjectDefineData'): out.append(indent+'_heap.'+kind+'('+v(op['object'])+', '+v(op['key'])+'!, '+v(op['value'])+');');continue
            elif kind=='jsObjectPropertyIsEnumerable': t=Type('bool');expression='_heap.jsObjectPropertyIsEnumerable('+v(op['object'])+', '+v(op['key'])+')'
            elif kind=='jsObjectGetPropertyReceiver': t=Type('dynamic');expression='_heap.jsObjectGetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetPropertyReceiver': t=Type('bool');expression='_heap.jsObjectSetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectGetReceiver': t=Type('dynamic');expression='_heap.jsObjectGetReceiver('+v(op['object'])+', '+v(op['key'])+'!, '+v(op['receiver'])+')'
            elif kind=='jsObjectSetReceiver': t=Type('bool');expression='_heap.jsObjectSetReceiver('+v(op['object'])+', '+v(op['key'])+'!, '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind in ('jsObjectDefineReceiverAccessor','jsObjectDefineReceiverPropertyAccessor'):
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'final '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                if global_manifest is not None:
                    heapname='_accessorHeap'+str(sequence);out.append(indent+'final '+heapname+' = _heap;');call=heapname+'.sharedCall('+text(graph_id)+', '+text(op['callee'])+', <Object?>['+args+'])'
                else: call='_f'+op['callee']+'('+args+')'
                getter='(Dynamic _receiver) => '+call+(' as Dynamic' if global_manifest is not None else '') if op['mode']=='get' else 'null'
                setter='(Dynamic _receiver, Dynamic _value) { '+call+'; }' if op['mode']=='set' else 'null'
                out.append(indent+'_heap.'+('jsObjectDefineReceiverPropertyAccessor' if kind=='jsObjectDefineReceiverPropertyAccessor' else 'jsObjectDefineReceiverAccessor')+'('+v(op['object'])+', '+v(op['key'])+('' if kind=='jsObjectDefineReceiverPropertyAccessor' else '!')+', '+text(op['mode'])+', JSReceiverCallback('+getter+', '+setter+', '+str(len(names))+', '+text(op['thisMode'])+'));');continue
            elif kind=='jsObjectDefineForwardAccessor': out.append(indent+'_heap.jsObjectDefineForwardAccessor('+v(op['object'])+', '+v(op['key'])+'!, '+text(op['mode'])+', '+v(op['field'])+'!);');continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'final '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                if global_manifest is not None:
                    heapname='_accessorHeap'+str(sequence);out.append(indent+'final '+heapname+' = _heap;');call=heapname+'.sharedCall('+text(graph_id)+', '+text(op['callee'])+', <Object?>['+args+'])'
                else: call='_f'+op['callee']+'('+args+')'
                getter='(JSObj _receiver) => '+call+(' as Dynamic' if global_manifest is not None else '') if op['mode']=='get' else 'null'
                setter='(JSObj _receiver, Dynamic _value) { '+call+'; }' if op['mode']=='set' else 'null'
                method={'jsObjectDefineCallableIteratorAccessor':'jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableAccessor':'jsObjectDefineCallableAccessor','jsObjectDefineCallableSymbolAccessor':'jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor':'jsObjectDefineCallablePropertyAccessor'}[kind];key='' if kind=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+(', ' if kind in ('jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor') else '!, ');out.append(indent+'_heap.'+method+'('+v(op['object'])+', '+key+text(op['mode'])+', JSCallback('+getter+', '+setter+', '+str(len(names))+'));');continue
            elif kind=='jsObjectSetPrototype': out.append(indent+'_heap.jsSetPrototype('+v(op['object'])+', '+v(op['prototype'])+');');continue
            elif kind=='jsObjectSetLiteralPrototype': out.append(indent+'_heap.jsSetLiteralPrototype('+v(op['object'])+', '+v(op['prototype'])+');');continue
            elif kind=='jsIteratorNewUser':
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_iteratorCapture'+str(sequence)+'_'+str(i);out.append(indent+'final '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_receiver']+names)
                if global_manifest is not None:
                    heapname='_iteratorHeap'+str(sequence);out.append(indent+'final '+heapname+' = _heap;');call=lambda fid: heapname+'.sharedCall('+text(graph_id)+', '+text(fid)+', <Object?>['+args+']) as Dynamic'
                else: call=lambda fid: '_f'+fid+'('+args+')'
                next_fn='(JSObj _receiver) => '+call(op['nextFunction']);close_fn='null' if op['closeFunction'] is None else '(JSObj _receiver) => '+call(op['closeFunction'])
                t=Type('jsiterator');expression='_heap.jsUserIteratorNew('+v(op['receiver'])+', '+next_fn+', '+close_fn+', '+str(len(names))+')'
            elif kind=='jsObjectOwnStringKeys': t=Type('jsiterator');expression='_heap.jsObjectOwnStringKeys('+v(op['object'])+')'
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expression='_heap.'+('jsObjectKeys' if kind=='jsObjectKeys' else 'jsObjectSymbolKeys')+'('+v(op['object'])+')'
            elif kind in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');expression='_heap.'+('jsIteratorNext' if kind=='jsIteratorNext' else 'jsIteratorDone')+'('+v(op['iterator'])+')'
            elif kind=='jsIteratorClose': out.append(indent+'_heap.jsIteratorClose('+v(op['iterator'])+');');continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)]
                allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                arguments=v(op['value'])+', <String>{'+', '.join(text(x) for x in tags)+'}, <String>{'+', '.join(text(x) for x in allowed)+'}'
                if kind=='dynamicRefIs': t=Type('bool');expression='_dynamicRefIs('+arguments+')'
                else: t=op['type'];expression='_dynamicRefUnbox('+arguments+')'
            elif kind=='dynamicIs': t=Type('bool');expression=v(op['value'])+'.tag == '+text(repr(op['type']))
            elif kind=='dynamicUnbox': t=op['type'];expression='_dynamicUnbox('+v(op['value'])+', '+text(repr(t))+') as '+typename(t)
            elif kind=='dictNew': t=Type('dict',element=op['element']);expression='_heap.dictNew('+text(dict_kind(op['element']))+')'
            elif kind=='dictLength': t=Type('i32');expression='_heap.dictLength('+v(op['dict'])+')'
            elif kind=='dictKeyAt': t=Type('unicode');expression='_heap.dictKeyAt('+v(op['dict'])+', '+v(op['index'])+')'
            elif kind=='dictContains': t=Type('bool');expression='_heap.dictContains('+v(op['dict'])+', '+v(op['key'])+')'
            elif kind=='dictGet': t=scope[op['dict']].element;expression='_heap.dictGet('+v(op['dict'])+', '+v(op['key'])+') as '+typename(t)
            elif kind=='dictSet': out.append(indent+'_heap.dictSet('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+');');continue
            elif kind=='dictDelete': out.append(indent+'_heap.dictDelete('+v(op['dict'])+', '+v(op['key'])+');');continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);expression='_heap.addressArray('+v(op['array'])+', '+v(op['index'])+')'
            elif kind=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expression='_heap.addressField('+v(op['object'])+', '+text(op['field'])+')'
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);expression='_heap.addressAdd('+v(op['address'])+', '+v(op['delta'])+')'
            elif kind=='addressLoad': t=scope[op['address']].element;expression='_heap.addressLoad('+v(op['address'])+') as '+typename(t)
            elif kind=='addressStore': out.append(indent+'_heap.addressStore('+v(op['address'])+', '+v(op['value'])+');');continue
            elif kind in ('addressEq','addressLt','addressDiff'): t=Type('i64' if kind=='addressDiff' else 'bool');expression='_heap.address'+{'addressEq':'Equal','addressLt':'Less','addressDiff':'Diff'}[kind]+'('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='addressInvalidate': out.append(indent+'_heap.addressInvalidate('+v(op['base'])+');');continue
            elif kind=='arrayNew': t=Type('array',element=op['element']);typename(op['element']);expression='_heap.arrayNew('+text(op['element'].kind)+', '+v(op['length'])+')'
            elif kind=='arrayLength': t=Type('i32');expression='_heap.arrayLength('+v(op['array'])+')'
            elif kind=='arrayLoad': t=scope[op['array']].element;expression='_heap.arrayLoad('+v(op['array'])+', '+v(op['index'])+') as '+typename(t)
            elif kind=='arrayAppend': out.append(indent+'_heap.arrayAppend('+v(op['array'])+', '+v(op['value'])+');');continue
            elif kind=='arrayPop': out.append(indent+'_heap.arrayPop('+v(op['array'])+');');continue
            elif kind=='arrayStore': out.append(indent+'_heap.arrayStore('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+');');continue
            elif kind=='alloc':
                t=Type('ref',op['class']);fields=', '.join(text(k)+': '+v(x) for k,x in op['fields'].items());expression='_heap.allocate('+text(op['class'])+', <String,Object?>{'+fields+'})'
            elif kind=='load': t=classes[scope[op['object']].nominal][op['field']];expression='_heap.load('+v(op['object'])+', '+text(op['field'])+') as '+typename(t)
            elif kind=='store': out.append(indent+'_heap.store('+v(op['object'])+', '+text(op['field'])+', '+v(op['value'])+');');continue
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                if operand.kind=='bigint':
                    a=v(op['left']);b=v(op['right']);expression=a+' '+{'eq':'==','lt':'<'}[kind]+' '+b if kind in ('eq','lt') else '_bigDiv('+a+', '+b+', '+text(kind)+')' if kind in ('floorDiv','mod') else '_big('+a+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+b+')'
                else: expression=('_equal('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind in ('text','unicode','bytes') else ('identical('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind in ('ref','array','dict') else ('_div('+v(op['left'])+', '+v(op['right'])+', '+operand.kind[1:]+')') if kind=='div' else ('_wrap('+v(op['left'])+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+v(op['right'])+', '+operand.kind[1:]+')') if kind in ('add','sub','mul') else v(op['left'])+' '+{'eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if kind=='callUnit': out.append(indent+expression+';');continue
            else: fail('UNSUPPORTED_FEATURE','Dart 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = '+expression+';')
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Dart 0.2 explicit terminal return required')
        return out
    lines=['import "dart:typed_data";',
           'class F64 { final int hi,lo; const F64(this.hi,this.lo); double get value { final b=ByteData(8); b.setUint32(0,hi); b.setUint32(4,lo); return b.getFloat64(0); } static F64 fromDouble(double x) { final b=ByteData(8); b.setFloat64(0,x); return F64(b.getUint32(0),b.getUint32(4)); } }',
           'F64 _f64Op(F64 a,F64 b,String k) { final x=a.value,y=b.value; if(k=="f64Div" && y==0.0) throw VMThrow("python.ZeroDivisionError"); switch(k) { case "f64Add": return F64.fromDouble(x+y); case "f64Sub": return F64.fromDouble(x-y); case "f64Mul": return F64.fromDouble(x*y); case "f64Div": return F64.fromDouble(x/y); default: throw StateError("INVALID_PROGRAM"); } }',
           'bool _f64Compare(F64 a,F64 b,String k) { final x=a.value,y=b.value; switch(k) { case "f64Eq": return x==y; case "f64Lt": return x<y; case "f64Le": return x<=y; case "f64Gt": return x>y; case "f64Ge": return x>=y; default: throw StateError("INVALID_PROGRAM"); } }',
           'class Dynamic { final String tag; final Object? value; const Dynamic(this.tag,this.value); }',
           'class JSSymbol { final int id; final Heap owner; JSSymbol(this.id,this.owner); }',
           'class JSObj { final int id; final Heap owner; Dynamic? boxed; String? intrinsic; JSObj? prototype; Object? iteratorSymbol; final properties=<String,Object>{}; final symbolProperties=<JSSymbol,Object>{}; final symbolOrder=<JSSymbol?>[]; final nonEnumerable=<String>{}; final dataDescriptors=<String,List<bool>>{}; JSObj(this.id,this.owner); }',
           'class JSBuiltin { final String name; final Heap owner; JSBuiltin(this.name,this.owner); } class JSUserFunction { final Heap owner; final int arity; final Dynamic Function(JSObj,List<Dynamic>) function; JSUserFunction(this.owner,this.arity,this.function); } class JSProtoAccessor {}',
           'class JSCallback { final Dynamic Function(JSObj)? getter; final void Function(JSObj,Dynamic)? setter; final int captures; JSCallback(this.getter,this.setter,this.captures); }',
           'class JSReceiverCallback { final Dynamic Function(Dynamic)? getter; final void Function(Dynamic,Dynamic)? setter; final int captures; final String mode; JSReceiverCallback(this.getter,this.setter,this.captures,this.mode); }',
           'class JSAccessor { final Object? getter,setter; JSAccessor(this.getter,this.setter); static int size(Object? x) => x==null ? 0 : x is List<int> ? x.length : 1+(x is JSReceiverCallback ? x.captures : (x as JSCallback).captures); int get units => size(getter)+size(setter); }',
           'class JSIter { final int id; final Heap owner; final List<String> keys; List<Dynamic>? symbolKeys; JSObj? receiver; Dynamic Function(JSObj)? next,close; int index=0; bool done=false; JSIter(this.id,this.owner,this.keys); }',
           'bool _dynamicRefIs(Dynamic x,Set<String> tags,Set<String> allowed) => tags.contains(x.tag) && x.value is Obj && allowed.contains((x.value as Obj).kind);',
           'Obj _dynamicRefUnbox(Dynamic x,Set<String> tags,Set<String> allowed) { if(!_dynamicRefIs(x,tags,allowed)) throw VMThrow("python.TypeError"); return x.value as Obj; }',
           'Object? _dynamicUnbox(Dynamic x,String tag) { if(x.tag!=tag) throw VMThrow("python.TypeError"); return x.value; }',
           'class PException { final String type; final List<String> ancestors; final List<int> message; PException(this.type,List<String> a,List<int> m):ancestors=List.unmodifiable(a),message=List.unmodifiable(m); }',
           'class VMThrow implements Exception { final String type; final PException? payload; VMThrow(this.type):payload=null; VMThrow.object(PException x):type=x.type,payload=x; }',
           'bool _matchesException(PException x,String caught) => x.type==caught || x.ancestors.contains(caught);',
           'bool _matchesThrow(VMThrow x,String caught) => x.payload==null ? _matches(x.type,caught) : _matchesException(x.payload!,caught);',
           'class Obj { final int id; final String kind; final Heap owner; final Map<String,Object?> fields; Obj(this.id,this.kind,this.owner,this.fields); }',
           'class Addr { final Heap owner; final Object base; final String? field; final String kind; final int offset,epoch; Addr._(this.owner,this.base,this.field,this.offset,this.epoch,this.kind); }',
           'class Arr { final int id; final String kind; final Heap owner; final List<Object?> values; Arr(this.id,this.kind,this.owner,this.values); }',
           'class Dict { final int id; final String kind; final Map<String,Object?> values={}; Dict(this.id,this.kind); }',
           'class Heap { int sequence=0, elements=0, keyUnits=0; final events=<Object>[]; Map<String,Object? Function(List<Object?>)> effects={};',
           '  Object? Function(String,String,List<Object?>)? callbackDispatch; Object? sharedCall(String graph,String id,List<Object?> args) { final d=callbackDispatch; if(d==null) throw StateError("UNSUPPORTED_FEATURE: inactive callback"); return d(graph,id,args); }',
           '  int jsIteratorUnits=0, jsAccessorUnits=0, jsFunctionUnits=0; JSObj? jsDefaultPrototype;',
           '  final jsPrimitivePrototypes=<String,JSObj>{}; void jsVisible(JSObj o) { if(o.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive prototype property"); } void jsRejectWrapperMutation(JSObj o) { if(o.boxed!=null || o.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor"); }',
           '  void jsVisibleKey(JSObj o,List<int> key) { if(o.intrinsic==null || o.properties.containsKey(String.fromCharCodes(key))) return; final names=<String,Set<String>>{'+', '.join(text(k)+':<String>{'+', '.join(text(n) for n in names)+'}' for k,names in PRIMITIVE_PROTOTYPE_NAMES.items())+'}[o.intrinsic]; if(names==null || names.contains(String.fromCharCodes(key))) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor"); } bool jsWrapperFixed(JSObj o,List<int> key) { if(o.boxed==null || jsKind(o.boxed!)!="text") return false; if(String.fromCharCodes(key)=="length") return true; if(key.isEmpty || key.length>7 || key.length>1 && key[0]==48 || key.any((x)=>x<48 || x>57)) return false; final index=int.parse(String.fromCharCodes(key)); return index<(o.boxed!.value as List<int>).length; } void jsCheckWrapperKey(JSObj o,List<int> key) { if(o.intrinsic!=null || jsWrapperFixed(o,key)) throw StateError("UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor"); }',
           '  int jsSymbolUnits=0; JSSymbol? jsIteratorSymbol; Dynamic jsSymbolNew(Dynamic description) { final kind=jsKind(description); if(kind=="jssymbol") throw VMThrow("javascript.TypeError"); final desc=kind=="jsundefined" ? null : jsToPropertyKey(description); final units=desc?.length ?? 0; if(jsSymbolUnits+units>1000000 || sequence>=10000) throw StateError("RESOURCE_LIMIT"); final symbol=JSSymbol(++sequence,this); jsSymbolUnits+=units; log(["js_symbol_new",symbol.id]); return Dynamic('+text(repr(Type('jssymbol')))+',symbol); } Dynamic jsSymbolIterator() { jsIteratorSymbol ??= jsSymbolNew(Dynamic('+text(repr(Type('text')))+',"Symbol.iterator".codeUnits)).value as JSSymbol; return Dynamic('+text(repr(Type('jssymbol')))+',jsIteratorSymbol); } Dynamic jsToPropertyKeyValue(Dynamic value) => jsKind(value)=="jssymbol" ? value : Dynamic('+text(repr(Type('text')))+',jsToPropertyKey(value)); JSSymbol jsSymbolKey(Dynamic key) { if(jsKind(key)!="jssymbol") throw ArgumentError("invalid symbol key"); return key.value as JSSymbol; }',
           '  Dynamic jsObjectGetProperty(JSObj o,Dynamic k) { final kind=jsKind(k); if(kind=="jssymbol") return jsObjectGetSymbol(o,k); if(kind=="text") return jsObjectGet(o,k.value as List<int>); throw ArgumentError("invalid property key"); } bool jsObjectHasProperty(JSObj o,Dynamic k,bool own) { final kind=jsKind(k); if(kind=="jssymbol") return jsObjectHasSymbol(o,k,own); if(kind=="text") return jsObjectHas(o,k.value as List<int>,own); throw ArgumentError("invalid property key"); } bool jsObjectDeleteProperty(JSObj o,Dynamic k) { final kind=jsKind(k); if(kind=="jssymbol") return jsObjectDeleteSymbol(o,k); if(kind=="text") return jsObjectDelete(o,k.value as List<int>); throw ArgumentError("invalid property key"); } void jsObjectSetProperty(JSObj o,Dynamic k,Dynamic value,bool define) { final kind=jsKind(k); if(kind=="jssymbol") { jsObjectSetSymbol(o,k,value,define); return; } if(kind=="text") { if(define) { jsObjectDefineData(o,k.value as List<int>,value); } else { jsObjectSet(o,k.value as List<int>,value); } return; } throw ArgumentError("invalid property key"); } void jsObjectDefineCallablePropertyAccessor(JSObj o,Dynamic k,String mode,JSCallback callback) { final kind=jsKind(k); if(kind=="jssymbol") { jsObjectDefineCallableSymbolAccessor(o,k,mode,callback); return; } if(kind=="text") { jsObjectDefineCallableAccessor(o,k.value as List<int>,mode,callback); return; } throw ArgumentError("invalid property key"); }',
           '  Dynamic jsObjectGetSymbol(JSObj o,Dynamic key) { final symbol=jsSymbolKey(key); if(identical(symbol,jsIteratorSymbol)) return jsObjectGetIteratorSymbol(o); jsCheck(o); for(JSObj? x=o;x!=null;x=x.prototype) { if(x.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); final p=x.symbolProperties[symbol]; if(p!=null) { log(["js_symbol_get",o.id,symbol.id]); if(p is JSAccessor) return p.getter==null ? Dynamic('+text(repr(Type('jsundefined')))+',null) : jsReceiverGet(p.getter!,Dynamic('+text(repr(Type('jsobject')))+',o)); return p as Dynamic; } } log(["js_symbol_get",o.id,symbol.id]); return Dynamic('+text(repr(Type('jsundefined')))+',null); } bool jsObjectHasSymbol(JSObj o,Dynamic key,bool own) { final symbol=jsSymbolKey(key); if(identical(symbol,jsIteratorSymbol)) return own ? jsObjectHasOwnIteratorSymbol(o) : jsObjectHasIteratorSymbol(o); jsCheck(o); var found=false; for(JSObj? x=o;x!=null;x=own ? null : x.prototype) { if(x.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); if(x.symbolProperties.containsKey(symbol)) { found=true; break; } } log(["js_symbol_has",o.id,symbol.id,own]); return found; }',
           '  void jsObjectSetSymbol(JSObj o,Dynamic key,Dynamic value,bool define) { final symbol=jsSymbolKey(key); if(identical(symbol,jsIteratorSymbol)) { if(define) jsObjectDefineIteratorSymbol(o,value); else jsObjectSetIteratorSymbol(o,value); return; } jsCheck(o); jsRejectWrapperMutation(o); if(!define) { for(JSObj? x=o;x!=null;x=x.prototype) { if(x.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); final p=x.symbolProperties[symbol]; if(p is JSAccessor) { log(["js_symbol_set",o.id,symbol.id]); if(p.setter!=null) jsReceiverSet(p.setter!,Dynamic('+text(repr(Type('jsobject')))+',o),value); return; } if(p!=null) break; } } final old=o.symbolProperties[symbol], fresh=old==null; if(fresh && (o.properties.length+o.symbolProperties.length+(o.iteratorSymbol==null?0:1)>=1000000 || keyUnits+1>1000000)) throw StateError("RESOURCE_LIMIT"); log([define ? "js_symbol_define" : "js_symbol_set",o.id,symbol.id]); o.symbolProperties[symbol]=value; if(fresh) { keyUnits++; o.symbolOrder.add(symbol); } else if(old is JSAccessor) jsAccessorUnits-=old.units; } bool jsObjectDeleteSymbol(JSObj o,Dynamic key) { final symbol=jsSymbolKey(key); if(identical(symbol,jsIteratorSymbol)) return jsObjectDeleteIteratorSymbol(o); jsCheck(o); jsRejectWrapperMutation(o); log(["js_symbol_delete",o.id,symbol.id]); final old=o.symbolProperties.remove(symbol); if(old!=null) { o.symbolOrder.remove(symbol); keyUnits--; if(old is JSAccessor) jsAccessorUnits-=old.units; } return true; }',
           '  void jsObjectDefineCallableSymbolAccessor(JSObj o,Dynamic key,String mode,JSCallback callback) { final symbol=jsSymbolKey(key); if(identical(symbol,jsIteratorSymbol)) { jsObjectDefineCallableIteratorAccessor(o,mode,callback); return; } jsCheck(o); jsRejectWrapperMutation(o); final old=o.symbolProperties[symbol], fresh=old==null; if(fresh && (o.properties.length+o.symbolProperties.length+(o.iteratorSymbol==null?0:1)>=1000000 || keyUnits+1>1000000)) throw StateError("RESOURCE_LIMIT"); final prior=old is JSAccessor ? old : JSAccessor(null,null), next=JSAccessor(mode=="get" ? callback : prior.getter,mode=="set" ? callback : prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) throw StateError("RESOURCE_LIMIT"); log(["js_symbol_accessor",o.id,symbol.id,mode]); o.symbolProperties[symbol]=next; if(fresh) { keyUnits++; o.symbolOrder.add(symbol); } jsAccessorUnits+=next.units-prior.units; }',
           '  bool jsObjectPropertyIsEnumerable(JSObj o,Dynamic key) { jsCheck(o); final kind=jsKind(key); bool result; if(kind=="text") { final t=key.value as List<int>, k=String.fromCharCodes(t); jsVisibleKey(o,t); result=o.properties.containsKey(k) && !o.nonEnumerable.contains(k); } else { final symbol=jsSymbolKey(key); if(o.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); result=identical(symbol,jsIteratorSymbol) ? o.iteratorSymbol!=null : o.symbolProperties.containsKey(symbol); } log(["js_property_enumerable",o.id]); return result; }',
           '  void jsObjectDefineReceiverPropertyAccessor(JSObj o,Dynamic key,String mode,JSReceiverCallback callback) { final kk=jsKind(key); if(kk=="text") { jsObjectDefineReceiverAccessor(o,key.value as List<int>,mode,callback); return; } final symbol=jsSymbolKey(key); jsCheck(o); jsRejectWrapperMutation(o); final iterator=identical(symbol,jsIteratorSymbol); final old=iterator ? o.iteratorSymbol : o.symbolProperties[symbol], fresh=old==null; if(fresh && (o.properties.length+o.symbolProperties.length+(o.iteratorSymbol==null?0:1)>=1000000 || keyUnits+1>1000000)) throw StateError("RESOURCE_LIMIT"); final prior=old is JSAccessor ? old : JSAccessor(null,null), next=JSAccessor(mode=="get" ? callback : prior.getter,mode=="set" ? callback : prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) throw StateError("RESOURCE_LIMIT"); log(["js_symbol_accessor",o.id,symbol.id,mode]); if(iterator) { o.iteratorSymbol=next; } else { o.symbolProperties[symbol]=next; } if(fresh) { keyUnits++; o.symbolOrder.add(iterator ? null : symbol); } jsAccessorUnits+=next.units-prior.units; }',
           '  Dynamic jsObjectGetPropertyReceiver(JSObj o,Dynamic key,Dynamic receiver) { final kk=jsKind(key); if(kk=="text") return jsObjectGetReceiver(o,key.value as List<int>,receiver); final symbol=jsSymbolKey(key); jsCheck(o); final kind=jsKind(receiver); for(JSObj? x=o;x!=null;x=x.prototype) { if(x.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); final p=identical(symbol,jsIteratorSymbol) ? x.iteratorSymbol : x.symbolProperties[symbol]; if(p==null) continue; log(["js_symbol_get",o.id,symbol.id]); if(p is JSAccessor) { if(p.getter==null) return Dynamic('+text(repr(Type('jsundefined')))+',null); if(p.getter is List<int>) { if(kind!="jsobject") throw StateError("UNSUPPORTED_FEATURE: legacy primitive receiver"); return jsObjectGet(receiver.value as JSObj,p.getter as List<int>); } return jsReceiverGet(p.getter!,receiver); } return p as Dynamic; } log(["js_symbol_get",o.id,symbol.id]); return Dynamic('+text(repr(Type('jsundefined')))+',null); }',
           '  bool jsObjectSetPropertyReceiver(JSObj o,Dynamic key,Dynamic value,Dynamic receiver) { final kk=jsKind(key); if(kk=="text") return jsObjectSetReceiver(o,key.value as List<int>,value,receiver); final symbol=jsSymbolKey(key); jsCheck(o); final kind=jsKind(receiver); jsKind(value); for(JSObj? x=o;x!=null;x=x.prototype) { if(x.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); final p=identical(symbol,jsIteratorSymbol) ? x.iteratorSymbol : x.symbolProperties[symbol]; if(p==null) continue; if(p is JSAccessor) { log(["js_symbol_set",o.id,symbol.id]); if(p.setter==null) return false; if(p.setter is List<int>) { if(kind!="jsobject") throw StateError("UNSUPPORTED_FEATURE: legacy primitive receiver"); jsObjectSet(receiver.value as JSObj,p.setter as List<int>,value); } else { jsReceiverSet(p.setter!,receiver,value); } return true; } break; } if(kind!="jsobject") return false; final target=receiver.value as JSObj; final prior=identical(symbol,jsIteratorSymbol) ? target.iteratorSymbol : target.symbolProperties[symbol]; if(prior is JSAccessor) return false; jsObjectSetSymbol(target,key,value,true); return true; }',
           '  JSObj jsPrimitivePrototype(String category) { var proto=jsPrimitivePrototypes[category]; if(proto==null) { final root=jsObjectDefaultPrototype(); if(keyUnits+15>1000000) throw StateError("RESOURCE_LIMIT"); proto=jsObjectNew(); proto.prototype=root; proto.intrinsic=category; for(final method in ["toString","valueOf"]) { proto.properties[method]=JSBuiltin(category+"#"+method,this); proto.nonEnumerable.add(method); } keyUnits+=15; jsPrimitivePrototypes[category]=proto; } return proto; } Dynamic jsPrimitiveGetReceiver(Dynamic value,List<int> key) { final kind=jsKind(value); if(kind=="jsobject") return jsObjectGet(value.value as JSObj,key); if(kind=="jsnull" || kind=="jsundefined") throw VMThrow("javascript.TypeError"); final category=<String,String>{"text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"}[kind]; if(category==null) throw StateError("UNSUPPORTED_FEATURE: primitive prototype"); if(kind=="text") { final str=value.value as List<int>; if(String.fromCharCodes(key)=="length") return Dynamic('+text(repr(Type('i32')))+',str.length); if(key.isNotEmpty && key.length<=7 && (key.length==1 || key[0]!=48) && key.every((x)=>x>=48 && x<=57)) { final index=int.parse(String.fromCharCodes(key)); if(index<str.length) return Dynamic('+text(repr(Type('text')))+',List<int>.unmodifiable([str[index]])); } } return jsObjectGetReceiver(jsPrimitivePrototype(category),key,value); }',
           '  bool jsPrimitiveSetReceiver(Dynamic receiver,List<int> key,Dynamic value) { final kind=jsKind(receiver); jsKind(value); if(kind=="jsobject") return jsObjectSetReceiver(receiver.value as JSObj,key,value,receiver); if(kind=="jsnull" || kind=="jsundefined") throw VMThrow("javascript.TypeError"); final category=<String,String>{"text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"}[kind]; if(category==null) throw StateError("UNSUPPORTED_FEATURE: primitive prototype"); if(kind=="text") { final str=receiver.value as List<int>; if(String.fromCharCodes(key)=="length") return false; if(key.isNotEmpty && key.length<=7 && (key.length==1 || key[0]!=48) && key.every((x)=>x>=48 && x<=57) && int.parse(String.fromCharCodes(key))<str.length) return false; } return jsObjectSetReceiver(jsPrimitivePrototype(category),key,value,receiver); }',
           '  JSObj jsToObject(Dynamic value) { final kind=jsKind(value); if(kind=="jsobject") return value.value as JSObj; if(kind=="jsnull" || kind=="jsundefined") throw VMThrow("javascript.TypeError"); final category=<String,String>{"text":"String","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt"}[kind]; if(category==null) throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive wrapper type"); final str=kind=="text" ? value.value as List<int> : null; var units=0; if(str!=null) { if(str.length+1>1000000) throw StateError("RESOURCE_LIMIT"); for(var i=0;i<str.length;i++) units+=i.toString().length; if(keyUnits+units+6>1000000) throw StateError("RESOURCE_LIMIT"); } final proto=jsPrimitivePrototype(category); if(str!=null && keyUnits+units+6>1000000) throw StateError("RESOURCE_LIMIT"); final o=jsObjectNew(); o.prototype=proto; o.boxed=value; if(str!=null) { o.properties["length"]=Dynamic('+text(repr(Type('i32')))+',str.length); o.nonEnumerable.add("length"); for(var i=0;i<str.length;i++) o.properties[i.toString()]=Dynamic('+text(repr(Type('text')))+',List<int>.unmodifiable([str[i]])); keyUnits+=units+6; } return o; }',
           '  String jsKind(Dynamic d) { '+''.join('if(d.tag=='+text(repr(Type(kind)))+') { '+('if(d.value is! JSObj || !identical((d.value as JSObj).owner,this)) throw ArgumentError("foreign object"); ' if kind=='jsobject' else 'if(d.value is JSBuiltin) { if(!identical((d.value as JSBuiltin).owner,this)) throw ArgumentError("foreign function"); } else if(d.value is JSUserFunction) { if(!identical((d.value as JSUserFunction).owner,this)) throw ArgumentError("foreign function"); } else { throw ArgumentError("invalid function"); } ' if kind=='jsfunction' else 'if(d.value is! JSSymbol || !identical((d.value as JSSymbol).owner,this)) throw ArgumentError("foreign symbol"); ' if kind=='jssymbol' else '')+'return '+text(kind)+'; } ' for kind in ('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','bigint','text'))+'throw ArgumentError("unsupported JavaScript value"); }',
           '  bool jsTruthy(Dynamic d) { final k=jsKind(d), x=d.value; switch(k) { case "jsundefined": case "jsnull": return false; case "jsobject": case "jsfunction": case "jssymbol": return true; case "bool": return x as bool; case "i32": return x!=0; case "bigint": return x!=BigInt.zero; case "text": return (x as List<int>).isNotEmpty; case "f64": final n=(x as F64).value; return n!=0 && !n.isNaN; default: throw ArgumentError(); } }',
           '  List<int> jsTypeof(Dynamic d) { final names={"jsundefined":"undefined","jsnull":"object","jsobject":"object","jsfunction":"function","jssymbol":"symbol","bool":"boolean","i32":"number","f64":"number","bigint":"bigint","text":"string"}; return names[jsKind(d)]!.codeUnits; }',
           '  List<int> jsToPropertyKey(Dynamic d) { final k=jsKind(d); if(k=="text") return d.value as List<int>; String s; switch(k) { case "jsundefined": s="undefined"; break; case "jsnull": s="null"; break; case "bool": s=(d.value as bool) ? "true" : "false"; break; case "i32": case "bigint": s=d.value.toString(); break; default: throw ArgumentError("unsupported property key conversion"); } return s.codeUnits; }',
           '  bool jsStrictEqual(Dynamic a,Dynamic b) { final ak=jsKind(a),bk=jsKind(b); if((ak=="i32" || ak=="f64") && (bk=="i32" || bk=="f64")) { final x=ak=="i32" ? (a.value as int).toDouble() : (a.value as F64).value, y=bk=="i32" ? (b.value as int).toDouble() : (b.value as F64).value; return x==y; } if(ak!=bk) return false; if(ak=="jsnull" || ak=="jsundefined") return true; if(ak=="jsobject" || ak=="jsfunction" || ak=="jssymbol") return identical(a.value,b.value); if(ak=="text") return String.fromCharCodes(a.value as List<int>)==String.fromCharCodes(b.value as List<int>); return a.value==b.value; }',
           '  Dynamic jsFunctionNew(int arity,Dynamic Function(JSObj,List<Dynamic>) function,int captures) { if(sequence>=10000 || jsFunctionUnits+1+captures>1000000) throw StateError("RESOURCE_LIMIT"); final id=++sequence, f=JSUserFunction(this,arity,function); jsFunctionUnits+=1+captures; log(["js_function_new",id]); return Dynamic('+text(repr(Type('jsfunction')))+',f); }',
           '  Dynamic jsCall(Dynamic fn,Dynamic receiver,List<Dynamic> args) { if(jsKind(fn)!="jsfunction") throw VMThrow("javascript.TypeError"); if(fn.value is JSBuiltin) return jsCallBuiltin(fn,receiver,args); final f=fn.value as JSUserFunction; if(jsKind(receiver)!="jsobject") throw StateError("UNSUPPORTED_FEATURE: JavaScript user function receiver"); final passed=List<Dynamic>.generate(f.arity,(i)=>i<args.length ? args[i] : Dynamic('+text(repr(Type('jsundefined')))+',null)); return f.function(receiver.value as JSObj,passed); }',
           '  Dynamic jsCallBuiltin(Dynamic fn,Dynamic receiver,List<Dynamic> args) { final fk=jsKind(fn), rk=jsKind(receiver); if(fk!="jsfunction") throw VMThrow("javascript.TypeError"); if(fn.value is! JSBuiltin) throw StateError("UNSUPPORTED_FEATURE: builtin call target"); final name=(fn.value as JSBuiltin).name, arg=args.isEmpty ? Dynamic('+text(repr(Type('jsundefined')))+',null) : args.first; Dynamic boolean(bool x)=>Dynamic('+text(repr(Type('bool')))+',x); if(name.contains("#")) { final parts=name.split("#"), category=parts[0], method=parts[1]; var actual=receiver, kind=rk; if(rk=="jsobject") { final o=receiver.value as JSObj; if(o.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver"); if(o.boxed==null) throw VMThrow("javascript.TypeError"); actual=o.boxed!; kind=jsKind(actual); } final expected=<String,List<String>>{"String":["text"],"Boolean":["bool"],"Number":["i32","f64"],"BigInt":["bigint"]}[category]; if(expected==null || !expected.contains(kind)) throw VMThrow("javascript.TypeError"); if(method=="valueOf") return actual; if(method!="toString") throw StateError("UNSUPPORTED_FEATURE"); if((category=="Number" || category=="BigInt") && args.isNotEmpty) throw StateError("UNSUPPORTED_FEATURE: JavaScript numeric toString radix"); if(kind=="text") return actual; if(kind=="f64") throw StateError("UNSUPPORTED_FEATURE: JavaScript Number toString f64"); return Dynamic('+text(repr(Type('text')))+',actual.value.toString().codeUnits); } if(name=="isPrototypeOf") { if(jsKind(arg)!="jsobject") return boolean(false); if(rk=="jsnull" || rk=="jsundefined") throw VMThrow("javascript.TypeError"); if(rk!="jsobject") throw StateError("UNSUPPORTED_FEATURE: primitive receiver boxing"); for(JSObj? x=(arg.value as JSObj).prototype;x!=null;x=x.prototype) if(identical(x,receiver.value)) return boolean(true); return boolean(false); } if(name=="toString") { if(rk=="jssymbol") throw StateError("UNSUPPORTED_FEATURE: JavaScript symbol builtin receiver"); final labels={"jsnull":"Null","jsundefined":"Undefined","jsobject":"Object","jsfunction":"Function","bool":"Boolean","i32":"Number","f64":"Number","bigint":"BigInt","text":"String"}; return Dynamic('+text(repr(Type('text')))+',("[object "+labels[rk]!+"]").codeUnits); } if(rk=="jsnull" || rk=="jsundefined") throw VMThrow("javascript.TypeError"); if(rk!="jsobject") throw StateError("UNSUPPORTED_FEATURE: primitive receiver boxing"); if(name=="valueOf") return receiver; if(name=="hasOwnProperty" || name=="propertyIsEnumerable") { final key=jsToPropertyKey(arg), k=String.fromCharCodes(key), o=receiver.value as JSObj; log(["js_property_has",o.id]); return boolean(o.properties.containsKey(k) && (name=="hasOwnProperty" || !o.nonEnumerable.contains(k))); } throw StateError("UNSUPPORTED_FEATURE: JavaScript builtin function call"); }',
           '  JSObj jsObjectNew() { if(sequence>=10000) throw StateError("RESOURCE_LIMIT"); final o=JSObj(++sequence,this); log(["js_object_new",o.id]); return o; }',
           '  JSObj jsObjectDefaultPrototype() { if(jsDefaultPrototype!=null) return jsDefaultPrototype!; const names=["constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"]; final units=names.fold<int>(0,(n,x)=>n+x.length); if(keyUnits+units>1000000) throw StateError("RESOURCE_LIMIT"); final o=jsObjectNew(); for(final name in names) { o.properties[name]=name=="__proto__" ? JSProtoAccessor() : JSBuiltin(name,this); o.nonEnumerable.add(name); } keyUnits+=units; jsDefaultPrototype=o; return o; }',
           '  void jsCheck(JSObj o) { if(!identical(o.owner,this)) throw ArgumentError("foreign object"); }',
           '  void jsSetPrototype(JSObj o,Dynamic v) { jsCheck(o); final k=jsKind(v); JSObj? p; if(k=="jsobject") { p=v.value as JSObj; } else if(k!="jsnull") { throw VMThrow("javascript.TypeError"); } if(identical(o,jsDefaultPrototype) && !identical(p,o.prototype)) throw VMThrow("javascript.TypeError"); for(var x=p;x!=null;x=x.prototype) { if(identical(x,o)) throw VMThrow("javascript.TypeError"); } log(["js_prototype_set",o.id]); o.prototype=p; }',
           '  void jsSetLiteralPrototype(JSObj o,Dynamic value) { jsCheck(o); final k=jsKind(value); if(k=="jsobject" || k=="jsnull") jsSetPrototype(o,value); }',
           '  Dynamic jsObjectGet(JSObj o,List<int> key,[int depth=0]) { if(depth>128) throw StateError("RESOURCE_LIMIT"); jsCheck(o); final k=String.fromCharCodes(key); for(JSObj? x=o;x!=null;x=x.prototype) { if(x.properties.containsKey(k)) { log(["js_property_get",o.id]); final p=x.properties[k]!; if(p is JSBuiltin) return Dynamic('+text(repr(Type('jsfunction')))+',p); if(p is JSProtoAccessor) return o.prototype==null ? Dynamic('+text(repr(Type('jsnull')))+',null) : Dynamic('+text(repr(Type('jsobject')))+',o.prototype); if(p is JSAccessor) return p.getter==null ? Dynamic('+text(repr(Type('jsundefined')))+',null) : p.getter is List<int> ? jsObjectGet(o,p.getter as List<int>,depth+1) : jsReceiverGet(p.getter!,Dynamic('+text(repr(Type('jsobject')))+',o)); return p as Dynamic; } } log(["js_property_get",o.id]); return Dynamic('+text(repr(Type('jsundefined')))+',null); }',
           '  bool jsObjectHas(JSObj o,List<int> key,bool own) { jsCheck(o); final k=String.fromCharCodes(key); var found=false; for(JSObj? x=o;x!=null;x=own ? null : x.prototype) { if(x.properties.containsKey(k)) { found=true; break; } } log(["js_property_has",o.id]); return found; }',
           '  bool jsPropertyFresh(JSObj o,List<int> key) { jsCheck(o); final fresh=!o.properties.containsKey(String.fromCharCodes(key)); if(fresh && (o.properties.length+o.symbolProperties.length+(o.iteratorSymbol==null?0:1)>=1000000 || keyUnits+key.length>1000000)) throw StateError("RESOURCE_LIMIT"); return fresh; }',
           '  void jsObjectUpdateDataDescriptor(JSObj o,List<int> key,Dynamic value,bool hasValue,bool? writable,bool? enumerable,bool? configurable) { jsCheck(o); jsCheckWrapperKey(o,key); jsKind(value); final k=String.fromCharCodes(key), old=o.properties[k], fresh=old==null; if(old is JSBuiltin || old is JSProtoAccessor) throw StateError("UNSUPPORTED_FEATURE: intrinsic descriptor"); final attrs=fresh ? [false,false,false] : o.dataDescriptors[k] ?? [true,!o.nonEnumerable.contains(k),true]; final current=old is Dynamic ? old : Dynamic('+text(repr(Type('jsundefined')))+',null); jsObjectDefineDataDescriptor(o,key,hasValue ? value : current,writable ?? (old is Dynamic && attrs[0]),enumerable ?? attrs[1],configurable ?? attrs[2]); }',
           '  bool jsSameValue(Dynamic a,Dynamic b) { final ak=jsKind(a), bk=jsKind(b); if((ak=="i32" || ak=="f64") && (bk=="i32" || bk=="f64")) { final x=ak=="i32" ? (a.value as int).toDouble() : (a.value as F64).value, y=bk=="i32" ? (b.value as int).toDouble() : (b.value as F64).value; return x.isNaN && y.isNaN || x==y && (x!=0 || x.isNegative==y.isNegative); } return jsStrictEqual(a,b); }',
           '  void jsRequireReconfigurable(JSObj o,List<int> key) { final attrs=o.dataDescriptors[String.fromCharCodes(key)]; if(attrs!=null && !attrs[2]) throw VMThrow("javascript.TypeError"); }',
           '  void jsObjectDefineDataDescriptor(JSObj o,List<int> key,Dynamic value,bool writable,bool enumerable,bool configurable) { jsCheck(o); jsCheckWrapperKey(o,key); jsKind(value); final k=String.fromCharCodes(key), old=o.properties[k], fresh=old==null; if(old is JSBuiltin || old is JSProtoAccessor) throw StateError("UNSUPPORTED_FEATURE: intrinsic descriptor"); final attrs=o.dataDescriptors[k] ?? [true,!o.nonEnumerable.contains(k),true]; if(!fresh && !attrs[2]) { if(configurable || enumerable!=attrs[1] || old is JSAccessor) throw VMThrow("javascript.TypeError"); if(!attrs[0] && (writable || !jsSameValue(old as Dynamic,value))) throw VMThrow("javascript.TypeError"); } jsPropertyFresh(o,key); log(["js_property_define",o.id]); o.properties[k]=value; o.dataDescriptors[k]=[writable,enumerable,configurable]; if(enumerable) { o.nonEnumerable.remove(k); } else { o.nonEnumerable.add(k); } if(fresh) { keyUnits+=key.length; } else if(old is JSAccessor) { jsAccessorUnits-=old.units; } }',
           '  void jsObjectSet(JSObj o,List<int> key,Dynamic value,[int depth=0]) { if(depth>128) throw StateError("RESOURCE_LIMIT"); jsCheck(o); final k=String.fromCharCodes(key); for(JSObj? x=o;x!=null;x=x.prototype) { if(x.properties.containsKey(k)) { final p=x.properties[k]!; if(p is JSProtoAccessor) { log(["js_property_set",o.id]); final kind=jsKind(value); if(kind=="jsobject" || kind=="jsnull") jsSetPrototype(o,value); return; } if(p is JSAccessor) { log(["js_property_set",o.id]); if(p.setter is List<int>) jsObjectSet(o,p.setter as List<int>,value,depth+1); else if(p.setter!=null) jsReceiverSet(p.setter!,Dynamic('+text(repr(Type('jsobject')))+',o),value); return; } final attrs=x.dataDescriptors[k]; if(attrs!=null && !attrs[0]) return; break; } } final fresh=jsPropertyFresh(o,key); log(["js_property_set",o.id]); o.properties[k]=value; if(fresh) keyUnits+=key.length; }',
           '  void jsObjectDefineData(JSObj o,List<int> key,Dynamic value) { jsRequireReconfigurable(o,key); final fresh=jsPropertyFresh(o,key), k=String.fromCharCodes(key); final old=o.properties[k]; log(["js_property_define",o.id]); o.dataDescriptors.remove(k); o.properties[k]=value; o.nonEnumerable.remove(k); if(fresh) keyUnits+=key.length; if(old is JSAccessor) jsAccessorUnits-=old.units; }',
           '  void jsObjectDefineForwardAccessor(JSObj o,List<int> key,String mode,List<int> field) { jsRequireReconfigurable(o,key); final fresh=jsPropertyFresh(o,key), k=String.fromCharCodes(key); final old=o.properties[k], prior=old is JSAccessor ? old : JSAccessor(null,null); final next=JSAccessor(mode=="get" ? List<int>.unmodifiable(field) : prior.getter,mode=="set" ? List<int>.unmodifiable(field) : prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) throw StateError("RESOURCE_LIMIT"); log(["js_accessor_define",o.id]); o.dataDescriptors.remove(k); o.properties[k]=next; o.nonEnumerable.remove(k); if(fresh) keyUnits+=key.length; jsAccessorUnits+=next.units-prior.units; }',
           '  Dynamic jsReceiverThis(JSReceiverCallback callback,Dynamic receiver) { final kind=jsKind(receiver); if(callback.mode=="sloppy" && kind!="jsobject") { if(kind=="jsnull" || kind=="jsundefined") throw StateError("UNSUPPORTED_FEATURE: sloppy global this"); return Dynamic('+text(repr(Type('jsobject')))+',jsToObject(receiver)); } return receiver; } Dynamic jsReceiverGet(Object callback,Dynamic receiver) { if(callback is JSReceiverCallback) return callback.getter!(jsReceiverThis(callback,receiver)); if(jsKind(receiver)!="jsobject") throw StateError("UNSUPPORTED_FEATURE: legacy primitive receiver"); return (callback as JSCallback).getter!(receiver.value as JSObj); } void jsReceiverSet(Object callback,Dynamic receiver,Dynamic value) { if(callback is JSReceiverCallback) { callback.setter!(jsReceiverThis(callback,receiver),value); return; } if(jsKind(receiver)!="jsobject") throw StateError("UNSUPPORTED_FEATURE: legacy primitive receiver"); (callback as JSCallback).setter!(receiver.value as JSObj,value); } void jsObjectDefineReceiverAccessor(JSObj o,List<int> key,String mode,JSReceiverCallback callback) { jsRequireReconfigurable(o,key); final fresh=jsPropertyFresh(o,key), k=String.fromCharCodes(key); final old=o.properties[k], prior=old is JSAccessor ? old : JSAccessor(null,null); final next=JSAccessor(mode=="get" ? callback : prior.getter,mode=="set" ? callback : prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) throw StateError("RESOURCE_LIMIT"); log(["js_accessor_define",o.id]); o.dataDescriptors.remove(k); o.properties[k]=next; o.nonEnumerable.remove(k); if(fresh) keyUnits+=key.length; jsAccessorUnits+=next.units-prior.units; } Dynamic jsObjectGetReceiver(JSObj o,List<int> key,Dynamic receiver) { jsCheck(o); final kind=jsKind(receiver), k=String.fromCharCodes(key); for(JSObj? x=o;x!=null;x=x.prototype) { jsVisibleKey(x,key); final p=x.properties[k]; if(p==null) continue; log(["js_property_get",o.id]); if(p is JSBuiltin) return Dynamic('+text(repr(Type('jsfunction')))+',p); if(p is JSProtoAccessor) { if(kind!="jsobject") throw StateError("UNSUPPORTED_FEATURE: primitive prototype receiver"); final parent=(receiver.value as JSObj).prototype; return parent==null ? Dynamic('+text(repr(Type('jsnull')))+',null) : Dynamic('+text(repr(Type('jsobject')))+',parent); } if(p is JSAccessor) { if(p.getter==null) return Dynamic('+text(repr(Type('jsundefined')))+',null); if(p.getter is List<int>) { if(kind!="jsobject") throw StateError("UNSUPPORTED_FEATURE: legacy primitive receiver"); return jsObjectGet(receiver.value as JSObj,p.getter as List<int>); } return jsReceiverGet(p.getter!,receiver); } return p as Dynamic; } log(["js_property_get",o.id]); return Dynamic('+text(repr(Type('jsundefined')))+',null); } bool jsObjectSetReceiver(JSObj o,List<int> key,Dynamic value,Dynamic receiver) { jsCheck(o); final kind=jsKind(receiver), k=String.fromCharCodes(key); jsKind(value); for(JSObj? x=o;x!=null;x=x.prototype) { jsVisibleKey(x,key); final p=x.properties[k]; if(p==null) continue; if(p is JSProtoAccessor) throw StateError("UNSUPPORTED_FEATURE: prototype receiver"); if(p is JSAccessor) { log(["js_property_set",o.id]); if(p.setter==null) return false; if(p.setter is List<int>) { if(kind!="jsobject") throw StateError("UNSUPPORTED_FEATURE: legacy primitive receiver"); jsObjectSet(receiver.value as JSObj,p.setter as List<int>,value); } else { jsReceiverSet(p.setter!,receiver,value); } return true; } final attrs=x.dataDescriptors[k]; if(attrs!=null && !attrs[0]) return false; break; } if(kind!="jsobject") return false; final target=receiver.value as JSObj, prior=target.properties[k]; if(prior is JSAccessor || prior is JSProtoAccessor) return false; if(prior is JSBuiltin) throw StateError("UNSUPPORTED_FEATURE: builtin descriptor"); final attrs=target.dataDescriptors[k]; if(attrs!=null) { if(!attrs[0]) return false; log(["js_property_set",target.id]); target.properties[k]=value; return true; } final nonEnumerable=target.nonEnumerable.contains(k); jsObjectDefineData(target,key,value); if(nonEnumerable) target.nonEnumerable.add(k); return true; }',
           '  void jsObjectDefineCallableAccessor(JSObj o,List<int> key,String mode,JSCallback callback) { jsRequireReconfigurable(o,key); final fresh=jsPropertyFresh(o,key), k=String.fromCharCodes(key); final old=o.properties[k], prior=old is JSAccessor ? old : JSAccessor(null,null); final next=JSAccessor(mode=="get" ? callback : prior.getter,mode=="set" ? callback : prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) throw StateError("RESOURCE_LIMIT"); log(["js_accessor_define",o.id]); o.dataDescriptors.remove(k); o.properties[k]=next; o.nonEnumerable.remove(k); if(fresh) keyUnits+=key.length; jsAccessorUnits+=next.units-prior.units; }',
           '  bool jsObjectDelete(JSObj o,List<int> key) { jsCheck(o); final k=String.fromCharCodes(key); log(["js_property_delete",o.id]); final attrs=o.dataDescriptors[k]; if(attrs!=null && !attrs[2]) return false; if(o.properties.containsKey(k)) { o.dataDescriptors.remove(k); final old=o.properties.remove(k); o.nonEnumerable.remove(k); keyUnits-=key.length; if(old is JSAccessor) jsAccessorUnits-=old.units; } return true; }',
           '  int? jsIndex(String key) { if(key.isEmpty || key.length>10 || key.length>1 && key.codeUnitAt(0)==48) return null; for(final x in key.codeUnits) { if(x<48 || x>57) return null; } final n=int.parse(key); return n<4294967295 ? n : null; }',
           '  JSIter jsObjectSymbolKeys(JSObj o) { jsCheck(o); jsVisible(o); final keys=o.symbolOrder.map((symbol)=>symbol==null ? jsSymbolIterator() : Dynamic('+text(repr(Type('jssymbol')))+',symbol)).toList(); if(sequence>=10000 || jsIteratorUnits+keys.length>1000000) throw StateError("RESOURCE_LIMIT"); final it=JSIter(++sequence,this,[]); it.symbolKeys=keys; jsIteratorUnits+=keys.length; log(["js_symbol_keys_iterator",o.id]); return it; }',
           '  JSIter jsObjectKeys(JSObj o) { jsCheck(o); final numeric=<String>[], other=<String>[]; var units=0; for(final k in o.properties.keys) { if(o.nonEnumerable.contains(k)) continue; units+=k.length+1; if(jsIndex(k)==null) { other.add(k); } else { numeric.add(k); } } if(sequence>=10000 || jsIteratorUnits+units>1000000) throw StateError("RESOURCE_LIMIT"); numeric.sort((a,b)=>jsIndex(a)!.compareTo(jsIndex(b)!)); final it=JSIter(++sequence,this,[...numeric,...other]); jsIteratorUnits+=units; log(["js_keys_iterator",o.id]); return it; }',
           '  JSIter jsObjectOwnStringKeys(JSObj o) { jsCheck(o); jsVisible(o); final numeric=<String>[], other=<String>[]; var units=0; for(final k in o.properties.keys) { units+=k.length+1; if(jsIndex(k)==null) { other.add(k); } else { numeric.add(k); } } if(sequence>=10000 || jsIteratorUnits+units>1000000) throw StateError("RESOURCE_LIMIT"); numeric.sort((a,b)=>jsIndex(a)!.compareTo(jsIndex(b)!)); final it=JSIter(++sequence,this,[...numeric,...other]); jsIteratorUnits+=units; log(["js_keys_iterator",o.id]); return it; }',
           '  Dynamic jsObjectGetIteratorSymbol(JSObj o) { jsCheck(o); for(JSObj? x=o;x!=null;x=x.prototype) { if(x.iteratorSymbol!=null) { log(["js_iterator_symbol_get",o.id]); final value=x.iteratorSymbol!; if(value is JSAccessor) return value.getter==null ? Dynamic('+text(repr(Type('jsundefined')))+',null) : jsReceiverGet(value.getter!,Dynamic('+text(repr(Type('jsobject')))+',o)); return value as Dynamic; } } log(["js_iterator_symbol_get",o.id]); return Dynamic('+text(repr(Type('jsundefined')))+',null); }',
           '  Dynamic jsObjectGetPrototype(JSObj o) { jsCheck(o); log(["js_prototype_get",o.id]); return o.prototype==null ? Dynamic('+text(repr(Type('jsnull')))+',null) : Dynamic('+text(repr(Type('jsobject')))+',o.prototype); }',
           '  bool jsObjectHasIteratorSymbol(JSObj o) { jsCheck(o); var found=false; for(JSObj? x=o;x!=null;x=x.prototype) { if(x.iteratorSymbol!=null) { found=true; break; } } log(["js_iterator_symbol_has_inherited",o.id]); return found; }',
           '  bool jsObjectHasOwnIteratorSymbol(JSObj o) { jsCheck(o); log(["js_iterator_symbol_has",o.id]); return o.iteratorSymbol!=null; }',
           '  void jsObjectSetIteratorSymbol(JSObj o,Dynamic value) { jsCheck(o); for(JSObj? x=o;x!=null;x=x.prototype) { final descriptor=x.iteratorSymbol; if(descriptor is JSAccessor) { log(["js_iterator_symbol_set",o.id]); if(descriptor.setter!=null) jsReceiverSet(descriptor.setter!,Dynamic('+text(repr(Type('jsobject')))+',o),value); return; } if(descriptor!=null) break; } if(o.iteratorSymbol==null && (o.properties.length+o.symbolProperties.length>=1000000 || keyUnits+1>1000000)) throw StateError("RESOURCE_LIMIT"); log(["js_iterator_symbol_set",o.id]); if(o.iteratorSymbol==null) { keyUnits++; o.symbolOrder.add(null); } o.iteratorSymbol=value; }',
           '  bool jsObjectDeleteIteratorSymbol(JSObj o) { jsCheck(o); log(["js_iterator_symbol_delete",o.id]); if(o.iteratorSymbol!=null) { final old=o.iteratorSymbol; o.iteratorSymbol=null; o.symbolOrder.remove(null); keyUnits--; if(old is JSAccessor) jsAccessorUnits-=old.units; } return true; }',
           '  void jsObjectDefineIteratorSymbol(JSObj o,Dynamic value) { jsCheck(o); final old=o.iteratorSymbol; if(old==null && (o.properties.length+o.symbolProperties.length>=1000000 || keyUnits+1>1000000)) throw StateError("RESOURCE_LIMIT"); log(["js_iterator_symbol_define",o.id]); if(old==null) { keyUnits++; o.symbolOrder.add(null); } else if(old is JSAccessor) jsAccessorUnits-=old.units; o.iteratorSymbol=value; }',
           '  void jsObjectDefineCallableIteratorAccessor(JSObj o,String mode,JSCallback callback) { jsCheck(o); final old=o.iteratorSymbol, fresh=old==null; if(fresh && (o.properties.length+o.symbolProperties.length>=1000000 || keyUnits+1>1000000)) throw StateError("RESOURCE_LIMIT"); final prior=old is JSAccessor ? old : JSAccessor(null,null); final next=JSAccessor(mode=="get" ? callback : prior.getter,mode=="set" ? callback : prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) throw StateError("RESOURCE_LIMIT"); log(["js_iterator_symbol_accessor",o.id,mode]); if(fresh) { keyUnits++; o.symbolOrder.add(null); } jsAccessorUnits+=next.units-prior.units; o.iteratorSymbol=next; }',
           '  Dynamic jsPrimitiveGet(Dynamic value,List<int> key) { final kind=jsKind(value); if(kind=="jsobject") return jsObjectGet(value.value as JSObj,key); if(kind=="jsnull" || kind=="jsundefined") throw VMThrow("javascript.TypeError"); if(["bool","i32","f64","bigint"].contains(kind) && key.isNotEmpty && key.length<=7 && key.every((x)=>x>=48 && x<=57) && (key.length==1 || key[0]!=48)) return jsPrimitiveGet(Dynamic('+text(repr(Type('text')))+',const <int>[]),key); if(kind=="text") { final str=value.value as List<int>; if(key.length==6 && key.join(",")=="108,101,110,103,116,104") return Dynamic('+text(repr(Type('i32')))+',str.length); if(key.isNotEmpty && key.length<=7 && key.every((x)=>x>=48 && x<=57) && (key.length==1 || key[0]!=48)) { final index=int.parse(String.fromCharCodes(key)); if(index<str.length) return Dynamic('+text(repr(Type('text')))+',List<int>.unmodifiable([str[index]])); if(jsDefaultPrototype==null || !jsDefaultPrototype!.properties.containsKey(String.fromCharCodes(key))) return Dynamic('+text(repr(Type('jsundefined')))+',null); final inherited=jsDefaultPrototype!.properties[String.fromCharCodes(key)]; if(inherited is Dynamic) return inherited; } } throw StateError("UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing"); }',
           '  JSObj jsRequireObject(Dynamic v) { if(jsKind(v)!="jsobject") throw VMThrow("javascript.TypeError"); final o=v.value as JSObj; jsCheck(o); return o; }',
           '  JSIter jsIteratorFromObject(JSObj o) { jsCheck(o); final next=jsObjectGet(o,"next".codeUnits); Dynamic receiver(JSObj x)=>Dynamic('+text(repr(Type('jsobject')))+',x); return jsUserIteratorNew(o,(x)=>jsCall(next,receiver(x),[]),(x) { final close=jsObjectGet(x,"return".codeUnits); final kind=jsKind(close); return kind=="jsundefined" || kind=="jsnull" ? receiver(x) : jsCall(close,receiver(x),[]); },0); }',
           '  JSIter jsUserIteratorNew(JSObj receiver,Dynamic Function(JSObj) next,Dynamic Function(JSObj)? close,int captures) { jsCheck(receiver); if(sequence>=10000 || jsIteratorUnits+1+captures>1000000) throw StateError("RESOURCE_LIMIT"); final it=JSIter(++sequence,this,[])..receiver=receiver..next=next..close=close; jsIteratorUnits+=1+captures; log(["js_user_iterator",receiver.id]); return it; }',
           '  Dynamic jsIteratorNext(JSIter it) { if(!identical(it.owner,this)) throw ArgumentError("foreign iterator"); log(["js_iterator_next",it.id]); if(it.next!=null) { if(it.done) return Dynamic('+text(repr(Type('jsundefined')))+',null); final result=it.next!(it.receiver!); if(jsKind(result)!="jsobject") throw VMThrow("javascript.TypeError"); final o=result.value as JSObj; if(jsTruthy(jsObjectGet(o,"done".codeUnits))) { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',null); } return jsObjectGet(o,"value".codeUnits); } if(it.symbolKeys!=null) { if(it.done || it.index>=it.symbolKeys!.length) { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',null); } return it.symbolKeys![it.index++]; } if(it.done || it.index>=it.keys.length) { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',null); } return Dynamic('+text(repr(Type('text')))+',it.keys[it.index++].codeUnits); }',
           '  bool jsIteratorDone(JSIter it) { if(!identical(it.owner,this)) throw ArgumentError("foreign iterator"); return it.done; }',
           '  void jsIteratorClose(JSIter it) { if(!identical(it.owner,this)) throw ArgumentError("foreign iterator"); log(["js_iterator_close",it.id]); final wasDone=it.done; it.done=true; if(!wasDone && it.close!=null) { final result=it.close!(it.receiver!); if(jsKind(result)!="jsobject") throw VMThrow("javascript.TypeError"); } it.done=true; }',
           '  int addressCount=0; final addressEpoch=Map<Object,int>.identity(); final addressDead=Set<Object>.identity(); final _addresses=Set<Addr>.identity();',
           '  final ownedRoots=Map<Obj,Obj>.identity(); final ownedGraphs=Map<Obj,Set<Obj>>.identity(); final ownedEdges=Map<Obj,Set<String>>.identity();',
           '  void checkOwnedAlive(Obj o) { if(ownedRoots.containsKey(o) && addressDead.contains(o)) throw VMThrow("c.UndefinedBehavior"); }',
           '  List<String> ownedFields(Obj o) { '+''.join('if(o.kind=='+text(cid)+') return <String>['+', '.join(text(name) for name,t in fields.items() if t.kind=='ref')+']; ' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'throw ArgumentError("unsupported owned object layout"); }',
           '  void claimOwned(List<Obj?> roots) { final plans=Map<Obj,Set<Obj>>.identity(), owners=Map<Obj,Obj>.identity(), edges=Map<Obj,Set<String>>.identity(); for(final root in roots) { if(root==null || plans.containsKey(root)) continue; final pending=<Obj>[root], nodes=Set<Obj>.identity(); while(pending.isNotEmpty) { final o=pending.removeLast(); if(!identical(o.owner,this)) throw ArgumentError("foreign owned object"); if(addressDead.contains(o)) throw VMThrow("c.UndefinedBehavior"); if(!nodes.add(o)) throw ArgumentError("aliased owned subobject"); final owner=ownedRoots[o] ?? owners[o]; if(owner!=null && !identical(owner,root)) throw ArgumentError("subobject already owned"); owners[o]=root; for(final f in ownedFields(o)) { final child=o.fields[f]; if(child is! Obj || !identical(child.owner,this)) throw ArgumentError("invalid owned subobject"); (edges[o] ??= <String>{}).add(f); pending.add(child); } } final old=ownedGraphs[root]; if(old!=null && (old.length!=nodes.length || !old.containsAll(nodes))) throw ArgumentError("owned graph changed"); plans[root]=nodes; } ownedRoots.addAll(owners); ownedGraphs.addAll(plans); for(final e in edges.entries) { (ownedEdges[e.key] ??= <String>{}).addAll(e.value); } }',
           '  void log(List<Object> e) { if(events.length>=100000) throw StateError("RESOURCE_LIMIT"); events.add(e); }',
           '  String objectClass(Obj? o) { if(o==null) throw VMThrow("java.lang.NullPointerException"); return o.kind; }',
           '  Obj allocate(String kind, Map<String,Object?> fields) { if(sequence>=10000) throw StateError("RESOURCE_LIMIT"); final o=Obj(++sequence,kind,this,Map.of(fields)); log(["allocate",o.id,kind]); return o; }',
           '  Object? load(Obj? o,String f) { if(o==null) throw VMThrow("java.lang.NullPointerException"); checkOwnedAlive(o); log(["load",o.id,f]); return o.fields[f]; }',
           '  void store(Obj? o,String f,Object? v) { if(o==null) throw VMThrow("java.lang.NullPointerException"); checkOwnedAlive(o); if((ownedEdges[o]?.contains(f) ?? false) && !identical(o.fields[f],v)) throw ArgumentError("owned subobject cannot be rebound"); log(["store",o.id,f]); o.fields[f]=v; }',
           '  Dict dictNew(String kind) { if(sequence>=10000) throw StateError("RESOURCE_LIMIT"); final d=Dict(++sequence,kind); log(["dict_new",d.id]); return d; }',
           '  int dictLength(Dict? d) { if(d==null) throw VMThrow("java.lang.NullPointerException"); log(["dict_length",d.id]); return d.values.length; }',
           '  List<int>? dictKeyAt(Dict? d,int i) { if(d==null) throw VMThrow("java.lang.NullPointerException"); if(i<0 || i>=d.values.length) throw VMThrow("python.IndexError"); log(["dict_key_at",d.id,i]); final key=d.values.keys.elementAt(i); return key.isEmpty ? <int>[] : key.split(",").map(int.parse).toList(); }',
           '  bool dictContains(Dict? d,List<int>? k) { if(d==null) throw VMThrow("java.lang.NullPointerException"); log(["dict_contains",d.id,List<int>.of(k!)]); return d.values.containsKey(k!.join(",")); }',
           '  Object? dictGet(Dict? d,List<int>? k) { if(d==null) throw VMThrow("java.lang.NullPointerException"); final key=k!.join(","); if(!d.values.containsKey(key)) throw VMThrow("python.KeyError"); log(["dict_get",d.id,List<int>.of(k)]); return d.values[key]; }',
           '  void dictSet(Dict? d,List<int>? k,Object? v) { if(d==null) throw VMThrow("java.lang.NullPointerException"); if(d.kind=="dynamic" && v is Dynamic && v.tag=='+text(repr(Type('jssymbol')))+') jsKind(v); final key=k!.join(","), fresh=!d.values.containsKey(key); if(fresh && (elements>=1000000 || keyUnits+k.length>1000000)) throw StateError("RESOURCE_LIMIT"); log(["dict_set",d.id,List<int>.of(k)]); d.values[key]=v; if(fresh) { elements++; keyUnits+=k.length; } }',
           '  void dictDelete(Dict? d,List<int>? k) { if(d==null) throw VMThrow("java.lang.NullPointerException"); final key=k!.join(","); if(!d.values.containsKey(key)) throw VMThrow("python.KeyError"); log(["dict_delete",d.id,List<int>.of(k)]); d.values.remove(key); elements--; keyUnits-=k.length; }',
           '  Arr arrayNew(String kind,int n) { if(n<0) throw VMThrow("java.lang.NegativeArraySizeException"); if(n>1000000 || elements+n>1000000 || sequence>=10000) throw StateError("RESOURCE_LIMIT"); final value=kind=="bool" ? false : kind=="i32" || kind=="i64" ? 0 : kind=="bigint" ? BigInt.zero : kind=="f64" ? const F64(0,0) : kind=="dynamic" ? Dynamic('+text(repr(Type('bool')))+',false) : null; final a=Arr(++sequence,kind,this,List<Object?>.filled(n,value,growable:true)); elements+=n; log(["array_new",a.id,n]); return a; }',
           '  int arrayLength(Arr? a) { if(a==null) throw VMThrow("java.lang.NullPointerException"); log(["array_length",a.id]); return a.values.length; }',
           '  Arr check(Arr? a,int i) { if(a==null) throw VMThrow("java.lang.NullPointerException"); if(i<0 || i>=a.values.length) throw VMThrow("java.lang.ArrayIndexOutOfBoundsException"); return a; }',
           '  Object? arrayLoad(Arr? a,int i) { final x=check(a,i); log(["array_load",x.id,i]); return x.values[i]; }',
           '  int epoch(Object b) => addressEpoch[b] ?? 0;',
           '  Addr _mint(Object b,String? f,int i,String kind) { if(addressDead.contains(b)) throw VMThrow("c.UndefinedBehavior"); if(addressCount>=10000) throw StateError("RESOURCE_LIMIT"); addressCount++; final a=Addr._(this,b,f,i,epoch(b),kind); _addresses.add(a); return a; }',
           '  int addressCheck(Addr? p) { if(p==null) throw VMThrow("c.UndefinedBehavior"); if(!identical(p.owner,this) || !_addresses.contains(p)) throw ArgumentError("foreign address"); if(addressDead.contains(p.base) || epoch(p.base)!=p.epoch) throw VMThrow("c.UndefinedBehavior"); final n=p.field==null ? (p.base as Arr).values.length : 1; if(p.offset<0 || p.offset>n) throw VMThrow("c.UndefinedBehavior"); return n; }',
           '  Addr addressArray(Arr? a,int i) { if(a==null) throw VMThrow("c.UndefinedBehavior"); if(!identical(a.owner,this)) throw ArgumentError("foreign array"); if(i<0 || i>a.values.length) throw VMThrow("c.UndefinedBehavior"); return _mint(a,null,i,a.kind); }',
           '  String _addressFieldKind(String nominal,String field) { '+''.join('if(nominal=='+text(cid)+' && field=='+text(name)+') return '+text(t.kind)+'; ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'throw ArgumentError("unsupported address field"); }',
           '  Addr addressField(Obj? o,String f) { if(o==null) throw VMThrow("c.UndefinedBehavior"); if(!identical(o.owner,this) || !o.fields.containsKey(f)) throw ArgumentError("invalid field"); final kind=_addressFieldKind(o.kind,f); return _mint(o,f,0,kind); }',
           '  Addr addressAdd(Addr? p,int d) { final n=addressCheck(p); final a=p!; if(d < -a.offset || d > n-a.offset) throw VMThrow("c.UndefinedBehavior"); return _mint(a.base,a.field,a.offset+d,a.kind); }',
           '  Object? addressLoad(Addr? p) { final n=addressCheck(p); final a=p!; if(a.offset==n) throw VMThrow("c.UndefinedBehavior"); return a.field==null ? arrayLoad(a.base as Arr,a.offset) : load(a.base as Obj,a.field!); }',
           '  void addressStore(Addr? p,Object? v) { final n=addressCheck(p); final a=p!; if(a.offset==n) throw VMThrow("c.UndefinedBehavior"); if(a.field==null) { arrayStore(a.base as Arr,a.offset,v); } else { store(a.base as Obj,a.field!,v); } }',
           '  void addressPair(Addr? a,Addr? b) { addressCheck(a); addressCheck(b); if(!identical(a!.base,b!.base) || a.field!=b.field) throw VMThrow("c.UnsupportedPointerComparison"); }',
           '  bool addressEqual(Addr? a,Addr? b) { if(a==null || b==null) return identical(a,b); addressPair(a,b); return a.offset==b.offset; }',
           '  bool addressLess(Addr? a,Addr? b) { addressPair(a,b); return a!.offset<b!.offset; }',
           '  int addressDiff(Addr? a,Addr? b) { addressPair(a,b); return a!.offset-b!.offset; }',
           '  void addressInvalidate(Object? b) { if(!(b is Arr && identical(b.owner,this) || b is Obj && identical(b.owner,this))) throw ArgumentError("invalid address base"); if(b is Obj && ownedRoots.containsKey(b)) { if(!identical(ownedRoots[b],b)) throw ArgumentError("cannot invalidate owned subobject"); addressDead.addAll(ownedGraphs[b]!); } else { addressDead.add(b!); } }',
           '  void arrayAppend(Arr? a,Object? v) { if(a==null) throw VMThrow("java.lang.NullPointerException"); if(a.kind=="dynamic" && v is Dynamic && v.tag=='+text(repr(Type('jssymbol')))+') jsKind(v); if(a.values.length>=1000000 || elements>=1000000) throw StateError("RESOURCE_LIMIT"); log(["array_append",a.id,a.values.length]); a.values.add(v); elements++; addressEpoch[a]=epoch(a)+1; }',
           '  void arrayPop(Arr? a) { if(a==null) throw VMThrow("java.lang.NullPointerException"); if(a.values.isEmpty) throw VMThrow("java.lang.ArrayIndexOutOfBoundsException"); log(["array_pop",a.id,a.values.length-1]); a.values.removeLast(); elements--; addressEpoch[a]=epoch(a)+1; }',
           '  void arrayStore(Arr? a,int i,Object? v) { final x=check(a,i); if(x.kind=="dynamic" && v is Dynamic && v.tag=='+text(repr(Type('jssymbol')))+') jsKind(v); log(["array_store",x.id,i]); x.values[i]=v; }',
           '}',
           'bool _matches(String value,String caught) { String? t=value; while(t!=null) { if(t==caught) return true; switch(t) { case "javascript.TypeError": t="javascript.Error"; break; case "java.lang.ArithmeticException": case "java.lang.NullPointerException": case "java.lang.NegativeArraySizeException": t="java.lang.RuntimeException"; break; case "java.lang.ArrayIndexOutOfBoundsException": case "java.lang.StringIndexOutOfBoundsException": t="java.lang.IndexOutOfBoundsException"; break; case "java.lang.IndexOutOfBoundsException": t="java.lang.RuntimeException"; break; case "java.lang.RuntimeException": t="java.lang.Exception"; break; case "java.lang.Exception": t="java.lang.Throwable"; break; default: t=null; } } return false; }',
           'List<int> _text(List<int>? s) { if(s==null) throw VMThrow("java.lang.NullPointerException"); return s; }',
           'bool _equal(List<int>? a,List<int>? b) { if(a==null || b==null) return a==b; if(a.length!=b.length) return false; for(int i=0;i<a.length;i++) { if(a[i]!=b[i]) return false; } return true; }',
           'List<int> _concat(List<int>? a,List<int>? b) { final x=a!, y=b!; if(x.length+y.length>1000000) throw StateError("RESOURCE_LIMIT"); return List<int>.unmodifiable([...x,...y]); }',
           'int _charAt(List<int>? s,int i) { final x=_text(s); if(i<0 || i>=x.length) throw VMThrow("java.lang.StringIndexOutOfBoundsException"); return x[i]; }',
           'int _width(List<int> s,int i) => s[i]>=0xd800 && s[i]<=0xdbff && i+1<s.length && s[i+1]>=0xdc00 && s[i+1]<=0xdfff ? 2 : 1;',
           'int _codePointLength(List<int>? s) { final x=_text(s); int i=0,n=0; while(i<x.length) { i+=_width(x,i); n++; } return n; }',
           'List<int> _codePointAt(List<int>? s,int index) { final x=_text(s); int i=0,n=0; while(i<x.length) { final w=_width(x,i); if(n==index) return List<int>.unmodifiable(x.sublist(i,i+w)); i+=w; n++; } throw VMThrow("java.lang.StringIndexOutOfBoundsException"); }',
           'List<int> _unicodeAt(List<int>? s,int i) { final x=s!; if(i<0) i+=x.length; if(i<0 || i>=x.length) throw VMThrow("python.IndexError"); return List<int>.unmodifiable([x[i]]); }',
           'BigInt _big(BigInt x) { if(x.abs().toString().length>4096) throw StateError("RESOURCE_LIMIT"); return x; }',
           'BigInt _bigDiv(BigInt a,BigInt b,String kind) { if(b==BigInt.zero) throw VMThrow("python.ZeroDivisionError"); var q=a~/b; var r=a.remainder(b); if(r!=BigInt.zero && a.sign!=b.sign) { q-=BigInt.one; r+=b; } return _big(kind=="floorDiv" ? q : r); }',
           'int _bigIndex(BigInt i) { if(i < BigInt.from(-2147483648) || i > BigInt.from(2147483647)) throw VMThrow("python.IndexError"); return i.toInt(); }',
           'List<int> _unicodeAtBig(List<int>? s,BigInt i) { if(i < BigInt.from(-2147483648) || i > BigInt.from(2147483647)) throw VMThrow("python.IndexError"); return _unicodeAt(s,i.toInt()); }',
           'int _wrap(int x,int bits) => x.toSigned(bits);',
           'int _div(int a,int b,int bits) { if(b==0) throw VMThrow("java.lang.ArithmeticException"); if(bits==64 && a==(-9223372036854775807-1) && b == -1) return a; return (a ~/ b).toSigned(bits); }']
    if effect_manifest is not None:
        lines.insert(0,"import 'package:crypto/crypto.dart' as crypto;")
        lines.append('Object _effectValue(Object? x,String kind) { if (kind=="bool" && x is bool || kind=="i32" && x is int && x>=-2147483648 && x<=2147483647 || kind=="i64" && x is int) return x!; if(kind=="bytes" && x is List<int> && x.length<=1000000 && x.every((v)=>v>=0 && v<=255)) return List<int>.unmodifiable(x); throw ArgumentError("invalid effect result"); }')
        lines.append('Map<String,Object? Function(List<Object?>)> _bindEffects(Map<String,List<int>> artifacts,Map<String,Object? Function(List<Object?>)> adapters,Set<String> permissions) { if(artifacts.length!='+str(len(effect_manifest['effects']))+' || adapters.length!='+str(len(effect_manifest['effects']))+') throw ArgumentError("invalid effect bindings"); final out=<String,Object? Function(List<Object?>)>{};')
        for effect in effect_manifest['effects']:
            symbol=text(effect['symbol']);permission=text(effect['permission']);digest=text(effect['artifactSha256'])
            lines.append('  { if(!permissions.contains('+permission+')) throw ArgumentError("effect permission denied"); final bytes=artifacts['+symbol+']; if(bytes==null || bytes.any((v)=>v<0 || v>255) || crypto.sha256.convert(bytes).toString()!='+digest+') throw ArgumentError("adapter integrity failure"); final adapter=adapters['+symbol+']; if(adapter==null) throw ArgumentError("invalid adapter"); out['+symbol+']=adapter; }')
        lines.extend(['  return Map.unmodifiable(out);', '}'])
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        lines.extend(['Object? _globalCheck(Heap heap,String name,Object? value) {'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False)
            lines.append('  if(name=='+name+') {')
            if nullable: lines.append('    if(value==null) return null;')
            if kind=='dynamic':
                lines.append('    if(value is! Dynamic) throw ArgumentError("invalid dynamic global"); final d=value;')
                if declaration.get('constraint')=='js-object-or-nullish': lines.append('    if(!<String>{'+', '.join(text(repr(Type(k))) for k in ('jsobject','jsnull','jsundefined'))+'}.contains(d.tag)) throw ArgumentError("JavaScript object global constraint");')
                lines.append('    if(<String>{'+', '.join(text(repr(Type(k))) for k in ('jsnull','jsundefined'))+'}.contains(d.tag)) { if(d.value!=null) throw ArgumentError("invalid nullish global"); return d; }')
                lines.append('    if(<String>{'+', '.join(text(repr(Type(k))) for k in ('jsobject','jsfunction','jssymbol'))+'}.contains(d.tag)) { heap.jsKind(d); return d; }')
                lines.append('    if(d.tag=='+text(repr(Type('bool')))+' && d.value is bool || d.tag=='+text(repr(Type('i32')))+' && d.value is int && (d.value as int)>=-2147483648 && (d.value as int)<=2147483647 || d.tag=='+text(repr(Type('i64')))+' && d.value is int || d.tag=='+text(repr(Type('f64')))+' && d.value is F64 || d.tag=='+text(repr(Type('bigint')))+' && d.value is BigInt && identical(_big(d.value as BigInt),d.value)) return d;')
                lines.append('    if(d.tag=='+text(repr(Type('text')))+' && d.value is List<int> && (d.value as List<int>).length<=1000000 && (d.value as List<int>).every((x)=>x>=0 && x<=65535)) return Dynamic(d.tag,List<int>.unmodifiable(d.value as List<int>)); throw ArgumentError("unsupported dynamic global");')
            elif kind=='f64': lines.append('    if(value is! F64) throw ArgumentError("invalid global"); return value;')
            elif kind=='bigint': lines.append('    if(value is! BigInt) throw ArgumentError("invalid global"); return _big(value);')
            elif kind=='bool': lines.append('    if(value is! bool) throw ArgumentError("invalid global"); return value;')
            elif kind in ('i32','i64'): lines.append('    if(value is! int'+(' || value < -2147483648 || value > 2147483647' if kind=='i32' else '')+') throw ArgumentError("invalid global"); return value;')
            else:
                upper='255' if kind=='bytes' else '65535' if kind=='text' else '1114111';lines.append('    if(value is! List<int> || value.length>1000000 || value.any((x)=>x<0 || x>'+upper+')) throw ArgumentError("invalid global"); return List<int>.unmodifiable(value);')
            lines.append('  }')
        lines.extend(['  throw ArgumentError("unknown global");', '}',
          'class ArrayHandle { final Heap _owner; final Arr _value; ArrayHandle._(this._owner,this._value); }',
          'class AddressHandle { final Heap _owner; final Addr _value; AddressHandle._(this._owner,this._value); }',
          'class DictionaryHandle { final Heap _owner; final Dict _value; DictionaryHandle._(this._owner,this._value); }',
          'class ObjectHandle { final Heap _owner; final Obj _value; ObjectHandle._(this._owner,this._value); }',
          'class ProjectState { final Heap heap=Heap(); final Map<String,Object?> _globals={}; final String contract='+text(contract)+';',
          '  ProjectState(Map<String,Object?> initial) { if(initial.length!='+str(len(global_manifest['globals']))+') throw ArgumentError("invalid globals");'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);lines.append('    if(!initial.containsKey('+name+')) throw ArgumentError("missing global"); _globals['+name+']=_globalCheck(heap,'+name+',initial['+name+']);')
        lines.extend(['  }', '  Object? read(String name) { if(!_globals.containsKey(name)) throw ArgumentError("unknown global"); heap.log(["global_load",name]); return _globalCheck(heap,name,_globals[name]); }', '  void write(String name,Object? value) { value=_globalCheck(heap,name,value); heap.log(["global_store",name]); _globals[name]=value; }', '}'])
    if has_cfg_jump: lines.extend(['class _CfgJump { final String target; final List<Object?> args; _CfgJump(this.target,this.args); }','class _StateRef { final Object? Function() get; _StateRef(this.get); }','Object? _resolveSlot(Object? value) => value is _StateRef ? value.get() : value;'])
    lines.append('class Program { late Heap _heap; bool _running=false;'+(' late ProjectState _state;' if global_manifest is not None else ''))
    for fn in functions.values():
        scope={};params=[]
        for p in fn['params']: scope[p['id']]=p['type'];params.append(typename(p['type'])+' '+v(p['id']))
        lines.append(typename(fn['returns'])+' _f'+fn['id']+'('+', '.join(params)+') {');lines.extend(lower(fn['body'],scope,'  ',required=True));lines.append('}')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('Object? _execute('+', '.join(args)+') {');lines.extend(lower(instructions,{},'  ',top=True,required=True));lines.append('}')
    args=[(('ObjectHandle' if op['type'].kind=='ref' else 'DictionaryHandle' if op['type'].kind=='dict' else 'AddressHandle' if op['type'].kind=='address' else 'ArrayHandle')+('?' if op['type'].nullable else '')+' ' if op['type'].kind in ('ref','dict','array','address') else typename(op['type'])+' ')+v(op['id']) for op in inputs]
    if global_manifest is not None: args+=['ProjectState projectState']; values+=(', ' if values else '')+'projectState'
    if effect_manifest is not None: args+=['Map<String,List<int>> effectArtifacts','Map<String,Object? Function(List<Object?>)> effectAdapters','Set<String> effectPermissions']; values+=(', ' if values else '')+'effectArtifacts, effectAdapters, effectPermissions'
    lines.append('Map<String,Object?> run('+', '.join(args)+') {')
    if global_manifest is not None: lines.append('  if(_running) throw StateError("UNSUPPORTED_FEATURE: reentrant Dart program instance");')
    for op in inputs:
        kind=op['type'].kind;arg=v(op['id'])
        if kind=='bigint': lines.append('  _big('+arg+');')
        if kind in ('text','unicode','bytes'):
            if not op['type'].nullable: lines.append('  if ('+arg+'==null) throw ArgumentError("invalid input");')
            upper='65535' if kind=='text' else '255' if kind=='bytes' else '1114111'
            lines.append('  if ('+arg+'!=null && ('+arg+'.length>1000000 || '+arg+'.any((x) => x<0 || x>'+upper+'))) throw ArgumentError("invalid input");')
            lines.append('  if ('+arg+'!=null) '+arg+'=List<int>.unmodifiable('+arg+');')
    if global_manifest is not None: lines.append('  if(projectState.contract!='+text(contract)+') throw ArgumentError("invalid project state"); _state=projectState; _heap=projectState.heap; final eventStart=_heap.events.length;')
    else: lines.append('  _heap=Heap();')
    for op in inputs:
        if op['type'].kind=='ref':
            arg=v(op['id']);allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
            lines.append('  if('+ (arg+'!=null && (' if op['type'].nullable else '(')+'!identical('+arg+'._owner,_heap) || !<String>{'+', '.join(text(cid) for cid in allowed)+'}.contains('+arg+'._value.kind))) throw ArgumentError("invalid object handle");')
    for op in inputs:
        if op['type'].kind=='dict':
            arg=v(op['id']);lines.append('  if('+ (arg+'!=null && (' if op['type'].nullable else '(')+'!identical('+arg+'._owner,_heap) || '+arg+'._value.kind!='+text(dict_kind(op['type'].element))+')) throw ArgumentError("invalid dictionary handle");')
    for op in inputs:
        if op['type'].kind=='array':
            arg=v(op['id']);lines.append('  if('+ (arg+'!=null && (' if op['type'].nullable else '(')+'!identical('+arg+'._owner,_heap) || !identical('+arg+'._value.owner,_heap) || '+arg+'._value.kind!='+text(op['type'].element.kind)+')) throw ArgumentError("invalid array handle");')
    for op in inputs:
        if op['type'].kind=='address':
            arg=v(op['id']);lines.append('  if('+ (arg+'!=null && (' if op['type'].nullable else '(')+'!identical('+arg+'._owner,_heap) || !identical('+arg+'._value.owner,_heap) || !_heap._addresses.contains('+arg+'._value) || '+arg+'._value.kind!='+text(op['type'].element.kind)+')) throw ArgumentError("invalid address handle");')
    if effect_manifest is not None: lines.append('  final previousEffects=_heap.effects; _heap.effects=_bindEffects(effectArtifacts,effectAdapters,effectPermissions);')
    if _owned_aggregate:
        roots=[v(op['id'])+'?._value' for op in inputs if op['type'].kind=='ref' and op['type'].nullable]
        lines.append('  _heap.claimOwned(<Obj?>['+', '.join(roots)+']);')
    if global_manifest is not None:
        table=', '.join(text(fid)+': _f'+fid for fid in functions)
        lines.append('  _running=true; final callbackHeap=_heap, previousDispatch=_heap.callbackDispatch; callbackHeap.callbackDispatch=(origin,id,values) { if(origin!='+text(graph_id)+') throw StateError("UNSUPPORTED_FEATURE: shared JavaScript callback function graph mismatch"); final functions=<String,Function>{'+table+'}; final fn=functions[id]; if(fn==null) throw StateError("UNSUPPORTED_FEATURE: missing callback"); return Function.apply(fn,values); };')
    lines.extend([ ('  try { final value=_execute('+', '.join(v(op['id'])+(('?._value' if op['type'].nullable else '._value') if op['type'].kind in ('ref','dict','array','address') else '') for op in inputs)+'); return {"kind":"return", "value":'+('value is Obj ? ObjectHandle._(_heap,value) : value is Dict ? DictionaryHandle._(_heap,value) : value is Arr ? ArrayHandle._(_heap,value) : value is Addr ? AddressHandle._(_heap,value) : value' if global_manifest is not None else 'value')+', "events":List.of(_heap.events)}; }'), '  on VMThrow catch(e) { return {"kind":"throw", "value":e.payload ?? e.type, "events":List.of(_heap.events)}; }', ('  finally { '+('callbackHeap.callbackDispatch=previousDispatch; _running=false; ' if global_manifest is not None else '')+('_heap.effects=previousEffects; ' if effect_manifest is not None else '')+'}' if global_manifest is not None or effect_manifest is not None else ''), '}', '}'])
    lines.append('Map<String,Object?> run('+', '.join(args)+') => Program().run('+values+');')
    for i,line in enumerate(lines):
        if 'void jsSetPrototype(JSObj o,' in line: line=line.replace('jsCheck(o);','jsCheck(o); if(o.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation");',1)
        if any(x in line for x in ('Dynamic jsObjectGet(JSObj o,','bool jsObjectHas(JSObj o,','void jsObjectSet(JSObj o,')):
            line=line.replace('for(JSObj? x=o;x!=null;x=x.prototype) {', 'for(JSObj? x=o;x!=null;x=x.prototype) { jsVisibleKey(x,key);',1).replace('for(JSObj? x=o;x!=null;x=own ? null : x.prototype) {', 'for(JSObj? x=o;x!=null;x=own ? null : x.prototype) { jsVisibleKey(x,key);',1)
        if any(x in line for x in ('Dynamic jsObjectGetIteratorSymbol(JSObj o)','bool jsObjectHasIteratorSymbol(JSObj o)','void jsObjectSetIteratorSymbol(JSObj o,')):
            line=line.replace('for(JSObj? x=o;x!=null;x=x.prototype) {', 'for(JSObj? x=o;x!=null;x=x.prototype) { jsVisible(x);',1)
        if any(x in line for x in ('void jsObjectSet(JSObj o,','jsPropertyFresh(JSObj o,')): line=line.replace('jsCheck(o);','jsCheck(o); jsCheckWrapperKey(o,key);',1)
        if 'bool jsObjectDelete(JSObj o,' in line: line=line.replace('jsCheck(o);','jsCheck(o); if(o.intrinsic!=null) throw StateError("UNSUPPORTED_FEATURE: JavaScript intrinsic descriptor"); if(jsWrapperFixed(o,key)) { log(["js_property_delete",o.id]); return false; }',1)
        if any(x in line for x in ('void jsObjectSetIteratorSymbol(JSObj o,','void jsObjectDefineIteratorSymbol(JSObj o,','void jsObjectDefineCallableIteratorAccessor(JSObj o,','bool jsObjectDeleteIteratorSymbol(JSObj o)')): line=line.replace('jsCheck(o);','jsCheck(o); jsRejectWrapperMutation(o);',1)
        if 'bool jsObjectHasOwnIteratorSymbol(JSObj o)' in line or 'JSIter jsObjectKeys(JSObj o)' in line: line=line.replace('jsCheck(o);','jsCheck(o); jsVisible(o);',1)
        if 'Dynamic jsCallBuiltin(' in line:
            line=line.replace('return Dynamic('+text(repr(Type('text')))+',("[object "+labels[rk]!+"]").codeUnits);', 'var label=labels[rk]!; if(rk=="jsobject") { final o=receiver.value as JSObj; label=o.intrinsic ?? (o.boxed!=null ? labels[jsKind(o.boxed!)]! : label); } return Dynamic('+text(repr(Type('text')))+',("[object "+label+"]").codeUnits);',1)
            line=line.replace('final o=receiver.value as JSObj; log(["js_property_has",o.id]);', 'final o=receiver.value as JSObj; jsVisible(o); log(["js_property_has",o.id]);',1)
        lines[i]=line
    if global_manifest is not None: lines=[line.replace('List.of(_heap.events)', 'List.of(_heap.events.sublist(eventStart))') for line in lines]
    return '\n'.join(lines)+'\n'
