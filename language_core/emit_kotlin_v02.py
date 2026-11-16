"""Experimental Kotlin/JVM lowering for P/0.2 region programs."""
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_kotlin(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','Kotlin shared global type')
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','Kotlin address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','Kotlin array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs=[op for op in instructions if op['op']=='input']
    names={'bool':'Boolean','i32':'Int','i64':'Long','text':'String?','unicode':'IntArray?','bytes':'IntArray?','bigint':'java.math.BigInteger','f64':'F64','ref':'Obj?','array':'Arr?','dict':'Dict?','address':'Addr?','dynamic':'Dynamic','exception':'PException','unit':'Unit','jsobject':'JSObj','jsiterator':'JSIter','jsnull':'Any?','jsundefined':'Any?'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','Kotlin 0.2 type')
        return names[t.kind]
    def v(key): return '_v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind
    def text(value):
        raw=value.encode('utf-16-le','surrogatepass')
        return 'String(charArrayOf('+', '.join(str(raw[i] | raw[i+1]<<8)+'.toChar()' for i in range(0,len(raw),2))+'))'
    def cast(t, expression):
        return expression+' as '+typename(t)
    def terminal(region):
        if not region: return False
        op=region[-1]
        if op['op'] in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard'): return terminal(op['body'])
        if op['op']=='cfgUnit': return cfg_terminates(op,terminal)
        if op['op']=='try' and has_completion:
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
    pending=[instructions];has_completion=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard') or item.get('op')=='try' and contains_return([item]): has_completion=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False,required=False):
        nonlocal sequence
        out=[]
        for index,op in enumerate(region):
            kind=op['op']
            if kind in ('function','input'):
                if not top: fail('UNSUPPORTED_FEATURE','Kotlin 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Kotlin 0.2 nonterminal return')
                out.append(indent+('return '+v(op['value']) if kind=='return' else 'return null' if top else 'return'));continue
            if kind=='stateScope':
                out.append(indent+'kotlin.run {')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'  var _s'+slot['id']+': '+typename(slot['type'])+' = '+v(slot['initial']))
                out.extend(lower(op['body'],dict(scope),indent+'  ',top=top));out.append(indent+'}');continue
            if kind=='stateGet':
                t=slot_types[op['slot']];scope[op['id']]=t;out.append(indent+'val '+v(op['id'])+': '+typename(t)+' = _s'+op['slot']);continue
            if kind=='stateSet':
                out.append(indent+'_s'+op['slot']+' = '+v(op['value']));continue
            if kind=='cfgJump':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Kotlin nonterminal CFG jump')
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['_StateRef { _s'+refs[i]+' }' if i in refs else v(x) for i,x in enumerate(op['args'])]
                out.append(indent+'throw _CfgJump('+text(op['target'])+', listOf('+', '.join(args)+'))');continue
            if kind=='throwValue':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Kotlin nonterminal throw')
                out.append(indent+'throw VMThrow('+v(op['value'])+'.type, '+v(op['value'])+')');continue
            if kind=='throw':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Kotlin 0.2 nonterminal throw')
                out.append(indent+'throw VMThrow('+text(op['type'])+')');continue
            if kind=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);flag='_iteratorClose'+uid;out.append(indent+'var '+flag+' = true');out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top))
                if not terminal(op['body']): out.append(indent+'  '+flag+' = false')
                out.append(indent+'} catch (_iteratorJump'+uid+': _CfgJump) {');out.append(indent+'  if (_iteratorJump'+uid+'.target == '+text(op['continueTarget'])+') '+flag+' = false');out.append(indent+'  throw _iteratorJump'+uid);out.append(indent+'} catch (_iteratorError'+uid+': VMThrow) {');out.append(indent+'  '+flag+' = false');out.append(indent+'  try { if (!_heap.jsIteratorDone('+iterator+')) _heap.jsIteratorClose('+iterator+') } catch (_closeError'+uid+': VMThrow) {}');out.append(indent+'  throw _iteratorError'+uid);out.append(indent+'} catch (_hostError'+uid+': Throwable) {');out.append(indent+'  '+flag+' = false');out.append(indent+'  throw _hostError'+uid);out.append(indent+'} finally {');out.append(indent+'  if ('+flag+' && !_heap.jsIteratorDone('+iterator+')) _heap.jsIteratorClose('+iterator+')');out.append(indent+'}');continue
            if kind=='jsIteratorGuardThrow':
                sequence+=1;uid=str(sequence);out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top));out.append(indent+'} catch (_iteratorError'+uid+': VMThrow) {');out.append(indent+'  try { if (!_heap.jsIteratorDone('+v(op['iterator'])+')) _heap.jsIteratorClose('+v(op['iterator'])+') } catch (_closeError'+uid+': VMThrow) {}');out.append(indent+'  throw _iteratorError'+uid);out.append(indent+'}');continue
            if kind=='try':
                if contains_return([op]) and not has_completion: fail('UNSUPPORTED_FEATURE','Kotlin return in try region')
                sequence+=1;uid=str(sequence);out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top));out.append(indent+'}')
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                if handlers:
                    out.append(indent+'catch (_error'+uid+': VMThrow) {')
                    for i,(name,body,poly,bind) in enumerate(handlers):
                        test='_matchesThrow(_error'+uid+', '+text(name)+')' if poly else '_error'+uid+'.type == '+text(name)
                        out.append(indent+'  '+('if' if i==0 else 'else if')+' ('+test+') {');local=dict(scope)
                        if bind is not None:
                            out.append(indent+'    val '+v(bind)+' = _error'+uid+'.payload ?: error("exception payload unavailable")');local[bind]=Type('exception')
                        out.extend(lower(body,local,indent+'    ',top=top));out.append(indent+'  }')
                    out.append(indent+'  else { throw _error'+uid+' }');out.append(indent+'}')
                out.append(indent+'finally {');out.extend(lower(op['finally'],dict(scope),indent+'  ',top=top));out.append(indent+'}');continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Kotlin 0.2 unreachable continuation')
                out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  ',top=top));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  ',top=top));out.append(indent+'}');continue
            if kind=='loop':
                sequence+=1;uid=str(sequence);local=dict(scope)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+'var '+v(item['id'])+': '+typename(t)+' = '+v(item['initial']))
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Kotlin 0.2 unconditional loop condition completion')
                out.append(indent+'while (true) {');out.extend(lower(op['condition'],local,indent+'  ',top=top));out.append(indent+'  if (!'+v(op['test'])+') break')
                inner=dict(local);out.extend(lower(op['body'],inner,indent+'  ',top=top))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'  val _next'+uid+'_'+str(i)+' = '+v(value))
                    for i,item in enumerate(op['state']): out.append(indent+'  '+v(item['id'])+' = _next'+uid+'_'+str(i))
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+'val '+v(item['result'])+': '+typename(t)+' = '+v(item['id']))
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']) and not (kind=='cfgUnit' and index==len(region)-1 and terminal([op])): fail('UNSUPPORTED_FEATURE','Kotlin CFG without normal exit')
                for block in op['blocks']:
                    for param in block['params']:
                        typ=typename(param['type']);out.append(indent+('lateinit var '+v(param['id'])+': '+typ if param['type'].kind in ('jsobject','jsiterator','dynamic') else 'var '+v(param['id'])+': '+typ+' = '+('false' if typ=='Boolean' else '0L' if typ=='Long' else '0' if typ=='Int' else 'null')))
                if kind=='cfg':
                    typ=typename(op['type']);out.append(indent+('lateinit var '+v(op['id'])+': '+typ if op['type'].kind in ('jsobject','jsiterator','dynamic') else 'var '+v(op['id'])+': '+typ+' = '+('false' if typ=='Boolean' else '0L' if typ=='Long' else '0' if typ=='Int' else 'null')))
                def edge(target,args,level):
                    params=blocks[target]['params'];out=[]
                    for i,(param,arg) in enumerate(zip(params,args)): out.append(level+'val _edge'+uid+'_'+str(i)+' = '+v(arg))
                    for i,param in enumerate(params): out.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i))
                    out.extend([level+'_pc'+uid+' = '+str(numbers[target]),level+'continue@cfg'+uid]);return out
                for param,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(param['id'])+' = '+v(arg))
                out.extend([indent+'var _pc'+uid+' = '+str(numbers[op['entry']]),indent+'cfg'+uid+'@ while (true) {'])
                if has_completion: out.append(indent+'  try {')
                switch_indent=indent+('    ' if has_completion else '  ')
                out.append(switch_indent+'when (_pc'+uid+') {')
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(switch_indent+'  '+str(numbers[block['id']])+' -> {');out.extend(lower(block['body'],local,switch_indent+'    ',top=top));term=block['term'];level=switch_indent+'    '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value']),level+'break@cfg'+uid])
                    elif term['kind']=='yieldUnit': out.append(level+'break@cfg'+uid)
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                    out.append(switch_indent+'  }')
                out.extend([switch_indent+'  else -> error("invalid CFG program counter")',switch_indent+'}'])
                if has_completion:
                    out.append(indent+'  } catch (_jump'+uid+': _CfgJump) {')
                    out.append(indent+'    when (_jump'+uid+'.target) {')
                    for index,block in enumerate(op['blocks']):
                        level=indent+'      ';out.append(level+text(block['id'])+' -> {')
                        for i,param in enumerate(block['params']): out.append(level+'  '+v(param['id'])+' = '+cast(param['type'],'_resolveSlot(_jump'+uid+'.args['+str(i)+'])'))
                        out.append(level+'  _pc'+uid+' = '+str(index));out.append(level+'}')
                    out.extend([indent+'      else -> throw _jump'+uid,indent+'    }',indent+'  }'])
                out.append(indent+'}')
                if kind=='cfgUnit' and terminal([op]): out.append(indent+'error("unreachable CFG exit")')
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];typename(t);sequence+=1;uid=str(sequence);out.append(indent+'val _class'+uid+' = _heap.objectClass('+v(op['receiver'])+')');out.append(indent+'val '+v(op['id'])+': '+typename(t))
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=''.join(', '+v(x) for x in [op['receiver']]+op['args']);out.append(indent+('if' if i==0 else 'else if')+' (_class'+uid+' == '+text(nominal)+') { '+v(op['id'])+' = _f'+callee+'(_heap'+args+') }')
                out.append(indent+'else { error("invalid virtual target") }');scope[op['id']]=t;continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expression='_globalRead(_heap, '+text(op['name'])+') as '+typename(t)
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                out.append(indent+'_globalWrite(_heap, '+text(op['name'])+', '+v(op['value'])+')');continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];args=[]
                for arg,param in zip(op['args'],op['params']): args.append(v(arg)+'!!.clone()' if param.kind=='bytes' else v(arg))
                expression='_effectValue(_heap.effects.getValue('+text(op['symbol'])+')(listOf('+', '.join(args)+')), '+text(t.kind)+') as '+typename(t)
            elif kind=='const':
                t=op['type'];typename(t);value=op['value'];expression='java.math.BigInteger('+text(str(value))+')' if t.kind=='bigint' else 'null' if t.kind in ('text','unicode','ref','array','address') else ('true' if value else 'false') if t.kind=='bool' else ('Long.MIN_VALUE' if value==-(1<<63) else str(value)+'L') if t.kind=='i64' else ('Int.MIN_VALUE' if value==-(1<<31) else str(value))
            elif kind=='text': t=Type('text');expression='String(charArrayOf('+', '.join(str(x)+'.toChar()' for x in op['units'])+'))'
            elif kind=='f64': t=Type('f64');expression='F64(java.lang.Long.parseUnsignedLong("'+op['bits']+'",16))'
            elif kind=='f64Neg': t=Type('f64');expression='F64('+v(op['value'])+'.bits xor Long.MIN_VALUE)'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expression=('_f64Compare' if t.kind=='bool' else '_f64Op')+'('+v(op['left'])+', '+v(op['right'])+', '+text(kind)+')'
            elif kind=='bigintToIndex': t=Type('i32');expression='_bigIndex('+v(op['value'])+')'
            elif kind=='i64ToI32': t=Type('i32');expression=v(op['value'])+'.toInt()'
            elif kind=='i32ToI64': t=Type('i64');expression=v(op['value'])+'.toLong()'
            elif kind=='i32ToBigint': t=Type('bigint');expression='java.math.BigInteger.valueOf('+v(op['value'])+'.toLong())'
            elif kind=='unicodeAtBig': t=Type('unicode');expression='_unicodeAtBig('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='bytes': t=Type('bytes');expression='intArrayOf('+', '.join(str(x) for x in op['units'])+')'
            elif kind=='bytesConcat': t=Type('bytes');expression='_unicodeConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='bytesLength': t=Type('i32');expression='_unicode('+v(op['text'])+').size'
            elif kind=='bytesToUnicode': t=Type('unicode');expression=v(op['text'])+'!!.clone()'
            elif kind=='unicode': t=Type('unicode');expression='intArrayOf('+', '.join(str(x) for x in op['points'])+')'
            elif kind=='concat': t=Type('text');expression='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');expression='_text('+v(op['text'])+').length'
            elif kind=='charAt': t=Type('i32');expression='_charAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textUnitAt': t=Type('text');expression='_charAt('+v(op['text'])+', '+v(op['index'])+').toChar().toString()'
            elif kind=='codePointLength': t=Type('i32');expression='_codePointLength('+v(op['text'])+')'
            elif kind=='codePointAt': t=Type('text');expression='_codePointAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textOrElse': t=Type('text');expression='('+v(op['text'])+' ?: '+v(op['fallback'])+')'
            elif kind=='textEquals': t=Type('bool');expression='_text('+v(op['left'])+') == '+v(op['right'])
            elif kind=='unicodeConcat': t=Type('unicode');expression='_unicodeConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='unicodeLength': t=Type('i32');expression='_unicode('+v(op['text'])+').size'
            elif kind=='unicodeAt': t=Type('unicode');expression='_unicodeAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='unicodeEquals': t=Type('bool');expression='_unicodeEqual('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='exceptionNew': t=Type('exception');expression='PException('+text(op['name'])+', listOf('+', '.join(text(x) for x in op['ancestors'])+'), '+v(op['message'])+'!!)'
            elif kind=='exceptionMessage': t=Type('unicode');expression=v(op['value'])+'.message()'
            elif kind=='exceptionIs': t=Type('bool');expression='_matchesException('+v(op['value'])+', '+text(op['name'])+')'
            elif kind=='dynamicBox': t=Type('dynamic');expression='Dynamic('+text(repr(scope[op['value']]))+', '+v(op['value'])+')'
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');expression='Dynamic('+text(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+', null)'
            elif kind in ('jsFunctionNew','jsFunctionNewReceiver'):
                check='' if global_manifest is None else '_heap.requireCallbackGraph('+text(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_functionCapture'+str(sequence)+'_'+str(i);out.append(indent+'val '+name+' = '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+['_args['+str(i)+']' for i in range(op['arity'])]+names)
                t=Type('dynamic');expression='_heap.'+('jsFunctionNewReceiver' if kind=='jsFunctionNewReceiver' else 'jsFunctionNew')+'('+str(op['arity'])+', { _receiver:'+('Dynamic' if kind=='jsFunctionNewReceiver' else 'JSObj')+', _args:List<Dynamic> -> '+check+'_f'+op['callee']+'('+args+') }, '+str(len(names))+(', '+text(op['thisMode']) if kind=='jsFunctionNewReceiver' else '')+')'
            elif kind=='jsSymbolNew': t=Type('dynamic');expression='_heap.jsSymbolNew('+v(op['description'])+')'
            elif kind=='jsSymbolIterator': t=Type('dynamic');expression='_heap.jsSymbolIterator()'
            elif kind=='jsToPropertyKeyValue': t=Type('dynamic');expression='_heap.jsToPropertyKeyValue('+v(op['value'])+')'
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'jsObjectGetSymbol','jsObjectHasSymbol':'jsObjectHasSymbol','jsObjectHasOwnSymbol':'jsObjectHasSymbol','jsObjectDeleteSymbol':'jsObjectDeleteSymbol'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnSymbol' else ', false' if kind=='jsObjectHasSymbol' else '')+')'
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'jsObjectGetProperty','jsObjectHasProperty':'jsObjectHasProperty','jsObjectHasOwnProperty':'jsObjectHasProperty','jsObjectDeleteProperty':'jsObjectDeleteProperty'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnProperty' else ', false' if kind=='jsObjectHasProperty' else '')+')'
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                out.append(indent+'_heap.jsObjectSetProperty('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefinePropertyData' else ', false')+')');continue
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                out.append(indent+'_heap.jsObjectSetSymbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefineSymbolData' else ', false')+')');continue
            elif kind in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expression='_heap.'+('jsCallBuiltin' if kind=='jsCallBuiltin' else 'jsCall')+'('+v(op['function'])+', '+v(op['receiver'])+', listOf('+', '.join(v(x) for x in op['args'])+'))'
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');expression='_heap.jsObjectGetPrototype('+v(op['object'])+')'
            elif kind=='jsObjectNew': t=Type('jsobject');expression='_heap.jsObjectNew()'
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');expression='_heap.'+kind+'('+v(op['object'])+')'
            elif kind=='jsObjectSetIteratorSymbol': out.append(indent+'_heap.jsObjectSetIteratorSymbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif kind=='jsObjectDefineIteratorSymbol': out.append(indent+'_heap.jsObjectDefineIteratorSymbol('+v(op['object'])+', '+v(op['value'])+')');continue
            elif kind=='jsToObject': t=Type('jsobject');expression='_heap.jsToObject('+v(op['value'])+')'
            elif kind=='jsPrimitiveGet': t=Type('dynamic');expression='_heap.jsPrimitiveGet('+v(op['value'])+', '+v(op['key'])+'!!)'
            elif kind=='jsPrimitiveGetReceiver': t=Type('dynamic');expression='_heap.jsPrimitiveGetReceiver('+v(op['value'])+', '+v(op['key'])+'!!)'
            elif kind=='jsPrimitiveSetReceiver': t=Type('bool');expression='_heap.jsPrimitiveSetReceiver('+v(op['receiver'])+', '+v(op['key'])+'!!, '+v(op['value'])+')'
            elif kind=='jsRequireObject': t=Type('jsobject');expression='_heap.jsRequireObject('+v(op['value'])+')'
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');expression='_heap.jsIteratorFromObject('+v(op['object'])+')'
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');expression='_heap.jsObjectDefaultPrototype()'
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if kind=='jsStrictEqual' else v(op['value']);expression='_heap.'+{'jsTruthy':'jsTruthy','jsTypeof':'jsTypeof','jsStrictEqual':'jsStrictEqual','jsToPropertyKey':'jsToPropertyKey'}[kind]+'('+args+')'
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'jsObjectGet','jsObjectHas':'jsObjectHas','jsObjectHasOwn':'jsObjectHas','jsObjectDelete':'jsObjectDelete'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+'!!'+(', true' if kind=='jsObjectHasOwn' else ', false' if kind=='jsObjectHas' else '')+')'
            elif kind=='jsObjectUpdateGenericDescriptor': out.append(indent+'_heap.jsObjectUpdateGenericDescriptor('+v(op['object'])+', '+v(op['key'])+', '+', '.join('null' if op[x] is None else str(op[x]).lower() for x in ('enumerable','configurable'))+')');continue
            elif kind=='jsObjectUpdatePropertyDataDescriptor': out.append(indent+'_heap.jsObjectUpdatePropertyDataDescriptor('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+str(op['hasValue']).lower()+', '+', '.join('null' if op[x] is None else str(op[x]).lower() for x in ('writable','enumerable','configurable'))+')');continue
            elif kind=='jsObjectUpdateDataDescriptor': out.append(indent+'_heap.jsObjectUpdateDataDescriptor('+v(op['object'])+', '+v(op['key'])+'!!, '+v(op['value'])+', '+str(op['hasValue']).lower()+', '+', '.join('null' if op[x] is None else str(op[x]).lower() for x in ('writable','enumerable','configurable'))+')');continue
            elif kind=='jsObjectDefineDataDescriptor': out.append(indent+'_heap.jsObjectDefineDataDescriptor('+v(op['object'])+', '+v(op['key'])+'!!, '+v(op['value'])+', '+str(op['writable']).lower()+', '+str(op['enumerable']).lower()+', '+str(op['configurable']).lower()+')');continue
            elif kind in ('jsObjectSet','jsObjectDefineData'): out.append(indent+'_heap.'+kind+'('+v(op['object'])+', '+v(op['key'])+'!!, '+v(op['value'])+')');continue
            elif kind=='jsObjectPropertyIsEnumerable': t=Type('bool');expression='_heap.jsObjectPropertyIsEnumerable('+v(op['object'])+', '+v(op['key'])+')'
            elif kind=='jsObjectGetPropertyReceiver': t=Type('dynamic');expression='_heap.jsObjectGetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetPropertyReceiver': t=Type('bool');expression='_heap.jsObjectSetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectGetReceiver': t=Type('dynamic');expression='_heap.jsObjectGetReceiver('+v(op['object'])+', '+v(op['key'])+'!!, '+v(op['receiver'])+')'
            elif kind=='jsObjectSetReceiver': t=Type('bool');expression='_heap.jsObjectSetReceiver('+v(op['object'])+', '+v(op['key'])+'!!, '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectUpdateAccessorValueDescriptor':
                vals=['null' if op[x] is None else v(op[x]) for x in ('getter','setter')]
                flags=['null' if op[x] is None else str(op[x]).lower() for x in ('enumerable','configurable')]
                present=[str(op[x] is not None).lower() for x in ('getter','setter')]
                out.append(indent+'_heap.jsObjectUpdateAccessorValueDescriptor('+v(op['object'])+', '+v(op['key'])+', '+', '.join(vals+flags+present)+')');continue
            elif kind=='jsObjectDefineFromDescriptor': out.append(indent+'_heap.jsObjectDefineFromDescriptor('+v(op['object'])+', '+v(op['key'])+', '+v(op['descriptor'])+')');continue
            elif kind=='jsObjectUpdateAccessorDescriptor':
                callbacks=[];check='' if global_manifest is None else '_heap.requireCallbackGraph('+text(graph_id)+'); '
                for mode in ('getter','setter'):
                    spec=op[mode]
                    if spec is None: callbacks.append('null');continue
                    sequence+=1;names=[]
                    for index,key in enumerate(spec['captures']):
                        name='_accessorCapture'+str(sequence)+'_'+str(index);out.append(indent+'val '+name+' = '+v(key));names.append(name)
                    args=', '.join(['_heap','_receiver']+(['_value'] if mode=='setter' else [])+names)
                    get='{ _receiver:Dynamic -> '+check+'_f'+spec['callee']+'('+args+') }' if mode=='getter' else 'null'
                    setter='{ _receiver:Dynamic, _value:Dynamic -> '+check+'_f'+spec['callee']+'('+args+') }' if mode=='setter' else 'null'
                    callbacks.append('JSReceiverCallback('+get+', '+setter+', '+str(len(names))+', '+text(spec['thisMode'])+')')
                flags=['null' if op[x] is None else str(op[x]).lower() for x in ('enumerable','configurable')]
                out.append(indent+'_heap.jsObjectUpdateAccessorDescriptor('+v(op['object'])+', '+v(op['key'])+', '+', '.join(callbacks+flags)+')');continue
            elif kind in ('jsObjectDefineReceiverAccessor','jsObjectDefineReceiverPropertyAccessor'):
                check='' if global_manifest is None else '_heap.requireCallbackGraph('+text(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'val '+name+' = '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                getter='{ _receiver:Dynamic -> '+check+'_f'+op['callee']+'('+args+') }' if op['mode']=='get' else 'null'
                setter='{ _receiver:Dynamic, _value:Dynamic -> '+check+'_f'+op['callee']+'('+args+') }' if op['mode']=='set' else 'null'
                out.append(indent+'_heap.'+('jsObjectDefineReceiverPropertyAccessor' if kind=='jsObjectDefineReceiverPropertyAccessor' else 'jsObjectDefineReceiverAccessor')+'('+v(op['object'])+', '+v(op['key'])+('' if kind=='jsObjectDefineReceiverPropertyAccessor' else '!!')+', '+text(op['mode'])+', JSReceiverCallback('+getter+', '+setter+', '+str(len(names))+', '+text(op['thisMode'])+'))');continue
            elif kind=='jsObjectDefineForwardAccessor': out.append(indent+'_heap.jsObjectDefineForwardAccessor('+v(op['object'])+', '+v(op['key'])+'!!, '+text(op['mode'])+', '+v(op['field'])+'!!)');continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                check='' if global_manifest is None else '_heap.requireCallbackGraph('+text(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'val '+name+' = '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                getter='{ _receiver:JSObj -> '+check+'_f'+op['callee']+'('+args+') }' if op['mode']=='get' else 'null'
                setter='{ _receiver:JSObj, _value:Dynamic -> '+check+'_f'+op['callee']+'('+args+') }' if op['mode']=='set' else 'null'
                method={'jsObjectDefineCallableIteratorAccessor':'jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableAccessor':'jsObjectDefineCallableAccessor','jsObjectDefineCallableSymbolAccessor':'jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor':'jsObjectDefineCallablePropertyAccessor'}[kind];key='' if kind=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+(', ' if kind in ('jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor') else '!!, ');out.append(indent+'_heap.'+method+'('+v(op['object'])+', '+key+text(op['mode'])+', JSCallback('+getter+', '+setter+', '+str(len(names))+'))');continue
            elif kind=='jsObjectSetPrototype': out.append(indent+'_heap.jsSetPrototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif kind=='jsObjectSetLiteralPrototype': out.append(indent+'_heap.jsSetLiteralPrototype('+v(op['object'])+', '+v(op['prototype'])+')');continue
            elif kind=='jsIteratorNewUser':
                check='' if global_manifest is None else '_heap.requireCallbackGraph('+text(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_iteratorCapture'+str(sequence)+'_'+str(i);out.append(indent+'val '+name+' = '+v(key));names.append(name)
                args=', '.join(['_heap','_receiver']+names);next_fn='{ _receiver:JSObj -> '+check+'_f'+op['nextFunction']+'('+args+') }';close_fn='null' if op['closeFunction'] is None else '{ _receiver:JSObj -> '+check+'_f'+op['closeFunction']+'('+args+') }'
                t=Type('jsiterator');expression='_heap.jsUserIteratorNew('+v(op['receiver'])+', '+next_fn+', '+close_fn+', '+str(len(names))+')'
            elif kind=='jsObjectOwnStringKeys': t=Type('jsiterator');expression='_heap.jsObjectOwnStringKeys('+v(op['object'])+')'
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expression='_heap.'+('jsObjectKeys' if kind=='jsObjectKeys' else 'jsObjectSymbolKeys')+'('+v(op['object'])+')'
            elif kind in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');expression='_heap.'+('jsIteratorNext' if kind=='jsIteratorNext' else 'jsIteratorDone')+'('+v(op['iterator'])+')'
            elif kind=='jsIteratorClose': out.append(indent+'_heap.jsIteratorClose('+v(op['iterator'])+')');continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)];allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                arguments=v(op['value'])+', setOf('+', '.join(text(x) for x in tags)+'), setOf('+', '.join(text(x) for x in allowed)+')'
                if kind=='dynamicRefIs': t=Type('bool');expression='_dynamicRefIs('+arguments+')'
                else: t=op['type'];expression='_dynamicRefUnbox('+arguments+')'
            elif kind=='dynamicIs': t=Type('bool');expression=v(op['value'])+'.tag == '+text(repr(op['type']))
            elif kind=='dynamicUnbox': t=op['type'];expression=cast(t,'_dynamicUnbox('+v(op['value'])+', '+text(repr(t))+')')
            elif kind=='dictNew': t=Type('dict',element=op['element']);expression='_heap.dictNew('+text(dict_kind(op['element']))+')'
            elif kind=='dictLength': t=Type('i32');expression='_heap.dictLength('+v(op['dict'])+')'
            elif kind=='dictKeyAt': t=Type('unicode');expression='_heap.dictKeyAt('+v(op['dict'])+', '+v(op['index'])+')'
            elif kind=='dictContains': t=Type('bool');expression='_heap.dictContains('+v(op['dict'])+', '+v(op['key'])+')'
            elif kind=='dictGet': t=scope[op['dict']].element;expression=cast(t,'_heap.dictGet('+v(op['dict'])+', '+v(op['key'])+')')
            elif kind=='dictSet': out.append(indent+'_heap.dictSet('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+')');continue
            elif kind=='dictDelete': out.append(indent+'_heap.dictDelete('+v(op['dict'])+', '+v(op['key'])+')');continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);expression='_heap.addressArray('+v(op['array'])+', '+v(op['index'])+')'
            elif kind=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expression='_heap.addressField('+v(op['object'])+', '+text(op['field'])+')'
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);expression='_heap.addressAdd('+v(op['address'])+', '+v(op['delta'])+')'
            elif kind=='addressLoad': t=scope[op['address']].element;expression=cast(t,'_heap.addressLoad('+v(op['address'])+')')
            elif kind=='addressStore': out.append(indent+'_heap.addressStore('+v(op['address'])+', '+v(op['value'])+')');continue
            elif kind in ('addressEq','addressLt','addressDiff'): t=Type('i64' if kind=='addressDiff' else 'bool');expression='_heap.address'+{'addressEq':'Equal','addressLt':'Less','addressDiff':'Diff'}[kind]+'('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='addressInvalidate': out.append(indent+'_heap.addressInvalidate('+v(op['base'])+')');continue
            elif kind=='arrayNew': t=Type('array',element=op['element']);typename(op['element']);expression='_heap.arrayNew('+text(op['element'].kind)+', '+v(op['length'])+')'
            elif kind=='arrayLength': t=Type('i32');expression='_heap.arrayLength('+v(op['array'])+')'
            elif kind=='arrayLoad': t=scope[op['array']].element;expression=cast(t,'_heap.arrayLoad('+v(op['array'])+', '+v(op['index'])+')')
            elif kind=='arrayAppend': out.append(indent+'_heap.arrayAppend('+v(op['array'])+', '+v(op['value'])+')');continue
            elif kind=='arrayPop': out.append(indent+'_heap.arrayPop('+v(op['array'])+')');continue
            elif kind=='arrayStore': out.append(indent+'_heap.arrayStore('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+')');continue
            elif kind=='alloc':
                t=Type('ref',op['class']);keys=', '.join(text(k) for k in op['fields']);vals=', '.join(v(x) for x in op['fields'].values())
                expression='_heap.allocate('+text(op['class'])+', listOf('+keys+'), listOf('+vals+'))'
            elif kind=='load': t=classes[scope[op['object']].nominal][op['field']];expression=cast(t,'_heap.load('+v(op['object'])+', '+text(op['field'])+')')
            elif kind=='store': out.append(indent+'_heap.store('+v(op['object'])+', '+text(op['field'])+', '+v(op['value'])+')');continue
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                if operand.kind=='bigint':
                    a=v(op['left']);b=v(op['right']);expression=a+' '+{'eq':'==','lt':'<'}[kind]+' '+b if kind in ('eq','lt') else '_bigDiv('+a+', '+b+', '+text(kind)+')' if kind in ('floorDiv','mod') else '_big('+a+'.'+{'add':'add','sub':'subtract','mul':'multiply'}[kind]+'('+b+'))'
                else: expression=('_unicodeEqual('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind in ('unicode','bytes') else (v(op['left'])+' === '+v(op['right'])) if kind=='eq' and operand.kind in ('ref','array','dict') else ('_div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')') if kind=='div' else v(op['left'])+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'(_heap'+''.join(', '+v(x) for x in op['args'])+')'
                if kind=='callUnit': out.append(indent+expression);continue
            else: fail('UNSUPPORTED_FEATURE','Kotlin 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+'val '+v(op['id'])+': '+typename(t)+' = '+expression)
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Kotlin 0.2 explicit terminal return required')
        return out
    lines=['object Program {',
           '  data class F64(val bits:Long)',
           '  private fun _f64Op(a:F64,b:F64,k:String):F64 { val x=java.lang.Double.longBitsToDouble(a.bits); val y=java.lang.Double.longBitsToDouble(b.bits); if(k=="f64Div" && y==0.0) throw VMThrow("python.ZeroDivisionError"); val z=when(k) { "f64Add" -> x+y; "f64Sub" -> x-y; "f64Mul" -> x*y; "f64Div" -> x/y; else -> error("INVALID_PROGRAM") }; return F64(java.lang.Double.doubleToRawLongBits(z)) }',
           '  private fun _f64Compare(a:F64,b:F64,k:String):Boolean { val x=java.lang.Double.longBitsToDouble(a.bits); val y=java.lang.Double.longBitsToDouble(b.bits); return when(k) { "f64Eq" -> x==y; "f64Lt" -> x<y; "f64Le" -> x<=y; "f64Gt" -> x>y; "f64Ge" -> x>=y; else -> error("INVALID_PROGRAM") } }','  data class Result(val kind: String, val value: Any?, val events: List<Any>)',
           '  class PException(val type:String, ancestors:List<String>, message:IntArray) { private val parents=ancestors.toList(); private val text=message.clone(); fun ancestors():List<String> = parents.toList(); fun message():IntArray = text.clone() }',
           '  private class VMThrow(val type: String,val payload:PException?=null): RuntimeException()',
           '  private fun _matchesException(e:PException,caught:String):Boolean = e.type==caught || e.ancestors().contains(caught)',
           '  private fun _matchesThrow(e:VMThrow,caught:String):Boolean = if(e.payload!=null) _matchesException(e.payload,caught) else _matches(e.type,caught)',
           '  internal class Addr(val owner:Heap,val base:Any,val field:String?,val offset:Long,val epoch:Int,val kind:String)',
           '  internal class Obj(val id:Int, val kind:String, val owner:Heap, val fields:MutableMap<String,Any?>)', '  internal class Arr(val id:Int, val kind:String, val owner:Heap, val values:MutableList<Any?>)',
           '  internal class Dynamic(val tag:String,val value:Any?)',
           '  internal class JSSymbol(val id:Int,val owner:Heap,val description:String?)',
           '  internal class JSObj(val id:Int,val owner:Heap) { var boxed:Dynamic?=null; var intrinsic:String?=null; var prototype:JSObj?=null; var iteratorSymbol:Any?=null; val properties=linkedMapOf<String,Any>(); val symbolProperties=linkedMapOf<JSSymbol,Any>(); val symbolOrder=mutableListOf<JSSymbol?>(); val nonEnumerable=mutableSetOf<String>(); val dataDescriptors=mutableMapOf<String,List<Boolean>>(); val symbolDescriptors=mutableMapOf<JSSymbol,List<Boolean>>() }',
           '  internal class JSBuiltin(val name:String,val owner:Heap); internal class JSUserFunction(val owner:Heap,val arity:Int,val function:(JSObj,List<Dynamic>)->Dynamic); internal class JSReceiverFunction(val owner:Heap,val arity:Int,val function:(Dynamic,List<Dynamic>)->Dynamic,val mode:String); internal class JSProtoAccessor',
           '  internal class JSReceiverCallback(val getter:((Dynamic)->Dynamic)?,val setter:((Dynamic,Dynamic)->Unit)?,val captures:Int,val mode:String)',
           '  internal class JSCallback(val getter:((JSObj)->Dynamic)?,val setter:((JSObj,Dynamic)->Unit)?,val captures:Int)',
           '  internal data class JSAccessor(val getter:Any?,val setter:Any?) { private fun size(x:Any?):Int = when(x) { null -> 0; is String -> x.length; is JSReceiverCallback -> 1+x.captures; else -> 1+(x as JSCallback).captures }; val units:Int get()=size(getter)+size(setter) }',
           '  internal class JSIter(val id:Int,val owner:Heap,val keys:List<String>) { var symbolKeys:List<Dynamic>?=null; var receiver:JSObj?=null; var next:((JSObj)->Dynamic)?=null; var close:((JSObj)->Dynamic)?=null; var index=0; var done=false }',
           '  private fun _dynamicRefIs(x:Dynamic,tags:Set<String>,allowed:Set<String>):Boolean = tags.contains(x.tag) && x.value is Obj && allowed.contains(x.value.kind)',
           '  private fun _dynamicRefUnbox(x:Dynamic,tags:Set<String>,allowed:Set<String>):Obj { if(!_dynamicRefIs(x,tags,allowed)) throw VMThrow("python.TypeError"); return x.value as Obj }',
           '  private fun _dynamicUnbox(x:Dynamic,tag:String):Any? { if(x.tag!=tag) throw VMThrow("python.TypeError"); return x.value }',
           '  internal class Dict(val id:Int, val kind:String, val values:MutableMap<List<Int>,Any?> = mutableMapOf())',
           '  internal class Heap {',
           '    private val jsGetterHandles=java.util.IdentityHashMap<Any,JSReceiverCallback>(); private val jsSetterHandles=java.util.IdentityHashMap<Any,JSReceiverCallback>()',
           '    var callbackGraph:String?=null; fun requireCallbackGraph(graph:String) { if(callbackGraph!=graph) error("UNSUPPORTED_FEATURE: shared JavaScript callback function graph mismatch") }',
           '    private var jsIteratorUnits=0; private var jsAccessorUnits=0; private var jsFunctionUnits=0; private var jsDefaultPrototype:JSObj?=null',
           '    fun jsKind(d:Dynamic):String { '+''.join('if(d.tag=='+text(repr(Type(kind)))+') { '+('val o=d.value as? JSObj ?: error("invalid object"); require(o.owner===this); ' if kind=='jsobject' else 'when(val f=d.value) { is JSBuiltin -> require(f.owner===this); is JSUserFunction -> require(f.owner===this); is JSReceiverFunction -> require(f.owner===this); else -> error("invalid function") }; ' if kind=='jsfunction' else 'val symbol=d.value as? JSSymbol ?: error("invalid symbol"); require(symbol.owner===this); ' if kind=='jssymbol' else '')+'return '+text(kind)+' }; ' for kind in ('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','bigint','text'))+'error("unsupported JavaScript value") }',
           '    fun jsTruthy(d:Dynamic):Boolean = when(jsKind(d)) { "jsundefined", "jsnull" -> false; "jsobject", "jsfunction", "jssymbol" -> true; "bool" -> d.value as Boolean; "i32" -> (d.value as Int)!=0; "f64" -> { val n=Double.fromBits((d.value as F64).bits); n!=0.0 && !n.isNaN() }; "bigint" -> (d.value as java.math.BigInteger).signum()!=0; "text" -> (d.value as String).isNotEmpty(); else -> error("invalid value") }',
           '    fun jsTypeof(d:Dynamic):String = when(jsKind(d)) { "jsundefined" -> "undefined"; "jsnull", "jsobject" -> "object"; "jsfunction" -> "function"; "jssymbol" -> "symbol"; "bool" -> "boolean"; "i32", "f64" -> "number"; "bigint" -> "bigint"; "text" -> "string"; else -> error("invalid value") }',
           '    fun jsToPropertyKey(d:Dynamic):String = when(jsKind(d)) { "jsundefined" -> "undefined"; "jsnull" -> "null"; "bool", "i32", "bigint", "text" -> d.value.toString(); else -> error("unsupported property key conversion") }',
           '    fun jsStrictEqual(a:Dynamic,b:Dynamic):Boolean { val ak=jsKind(a); val bk=jsKind(b); if(ak in setOf("i32","f64") && bk in setOf("i32","f64")) { val x=if(ak=="i32") (a.value as Int).toDouble() else Double.fromBits((a.value as F64).bits); val y=if(bk=="i32") (b.value as Int).toDouble() else Double.fromBits((b.value as F64).bits); return x==y }; if(ak!=bk) return false; if(ak=="jsundefined" || ak=="jsnull") return true; return if(ak=="jsobject" || ak=="jsfunction" || ak=="jssymbol") a.value===b.value else a.value==b.value }',
           '    fun jsFunctionNewReceiver(arity:Int,function:(Dynamic,List<Dynamic>)->Dynamic,captures:Int,mode:String):Dynamic { if(sequence>=10000 || jsFunctionUnits+1+captures>1000000) error("RESOURCE_LIMIT"); require(mode=="strict" || mode=="sloppy"); val id=++sequence; val f=JSReceiverFunction(this,arity,function,mode); jsFunctionUnits+=1+captures; log("js_function_new",id); return Dynamic('+text(repr(Type('jsfunction')))+',f) }',
           '    fun jsFunctionNew(arity:Int,function:(JSObj,List<Dynamic>)->Dynamic,captures:Int):Dynamic { if(sequence>=10000 || jsFunctionUnits+1+captures>1000000) error("RESOURCE_LIMIT"); val id=++sequence; val f=JSUserFunction(this,arity,function); jsFunctionUnits+=1+captures; log("js_function_new",id); return Dynamic('+text(repr(Type('jsfunction')))+',f) }',
           '    fun jsCall(fn:Dynamic,receiver:Dynamic,args:List<Dynamic>):Dynamic { if(jsKind(fn)!="jsfunction") throw VMThrow("javascript.TypeError"); if(fn.value is JSBuiltin) return jsCallBuiltin(fn,receiver,args); if(fn.value is JSReceiverFunction) { val f=fn.value as JSReceiverFunction; val kind=jsKind(receiver); var actual=receiver; if(f.mode=="sloppy" && kind!="jsobject") { if(kind=="jsnull" || kind=="jsundefined") error("UNSUPPORTED_FEATURE: sloppy global this"); actual=Dynamic('+text(repr(Type('jsobject')))+',jsToObject(receiver)) }; val passed=List(f.arity) { i -> if(i<args.size) args[i] else Dynamic('+text(repr(Type('jsundefined')))+',null) }; return f.function(actual,passed) }; val f=fn.value as JSUserFunction; if(jsKind(receiver)!="jsobject") error("UNSUPPORTED_FEATURE: JavaScript user function receiver"); val passed=List(f.arity) { i -> if(i<args.size) args[i] else Dynamic('+text(repr(Type('jsundefined')))+',null) }; return f.function(receiver.value as JSObj,passed) }',
           '    fun jsCallBuiltin(fn:Dynamic,receiver:Dynamic,args:List<Dynamic>):Dynamic { val fk=jsKind(fn); val rk=jsKind(receiver); if(fk!="jsfunction") throw VMThrow("javascript.TypeError"); val builtin=fn.value as? JSBuiltin ?: error("UNSUPPORTED_FEATURE: builtin call target"); val name=builtin.name; val arg=args.firstOrNull() ?: Dynamic('+text(repr(Type('jsundefined')))+',null); fun boolean(x:Boolean)=Dynamic('+text(repr(Type('bool')))+',x); if(name.contains("#")) { val parts=name.split("#",limit=2); val category=parts[0]; val method=parts[1]; var actual=receiver; var kind=rk; if(rk=="jsobject") { val o=receiver.value as JSObj; if(o.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver"); actual=o.boxed ?: throw VMThrow("javascript.TypeError"); kind=jsKind(actual) }; val expected=mapOf("String" to setOf("text"),"Boolean" to setOf("bool"),"Number" to setOf("i32","f64"),"BigInt" to setOf("bigint"),"Symbol" to setOf("jssymbol"))[category]; if(expected==null || kind !in expected) throw VMThrow("javascript.TypeError"); if(method=="valueOf") return actual; if(category=="Symbol" && method=="toString") return Dynamic('+text(repr(Type('text')))+',"Symbol("+((actual.value as JSSymbol).description ?: "")+")"); if(method!="toString") error("UNSUPPORTED_FEATURE"); if(category in setOf("Number","BigInt") && args.isNotEmpty()) error("UNSUPPORTED_FEATURE: JavaScript numeric toString radix"); if(kind=="text") return actual; if(kind=="f64") error("UNSUPPORTED_FEATURE: JavaScript Number toString f64"); return Dynamic('+text(repr(Type('text')))+',actual.value.toString()) }; if(name=="isPrototypeOf") { if(jsKind(arg)!="jsobject") return boolean(false); if(rk=="jsnull" || rk=="jsundefined") throw VMThrow("javascript.TypeError"); if(rk!="jsobject") error("UNSUPPORTED_FEATURE: primitive receiver boxing"); var x=(arg.value as JSObj).prototype; while(x!=null) { if(x===receiver.value) return boolean(true); x=x.prototype }; return boolean(false) }; if(name=="toString") { if(rk=="jssymbol") error("UNSUPPORTED_FEATURE: JavaScript symbol builtin receiver"); val labels=mapOf("jsnull" to "Null","jsundefined" to "Undefined","jsobject" to "Object","jsfunction" to "Function","bool" to "Boolean","i32" to "Number","f64" to "Number","bigint" to "BigInt","text" to "String"); val label=if(rk=="jsobject") { val o=receiver.value as JSObj; o.intrinsic ?: o.boxed?.let { labels.getValue(jsKind(it)) } ?: "Object" } else labels.getValue(rk); return Dynamic('+text(repr(Type('text')))+',"[object "+label+"]") }; if(rk=="jsnull" || rk=="jsundefined") throw VMThrow("javascript.TypeError"); if(rk!="jsobject") error("UNSUPPORTED_FEATURE: primitive receiver boxing"); if(name=="valueOf") return receiver; if(name=="hasOwnProperty" || name=="propertyIsEnumerable") { val key=jsToPropertyKey(arg); val o=receiver.value as JSObj; jsVisible(o); log("js_property_has",o.id); return boolean(o.properties.containsKey(key) && (name=="hasOwnProperty" || !o.nonEnumerable.contains(key))) }; error("UNSUPPORTED_FEATURE: JavaScript builtin function call") }',
           '    fun jsObjectNew():JSObj { if(sequence>=10000) error("RESOURCE_LIMIT"); val o=JSObj(++sequence,this); log("js_object_new",o.id); return o }',
           '    private val jsPrimitivePrototypes=mutableMapOf<String,JSObj>(); private fun jsVisible(o:JSObj) { if(o.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript primitive prototype property") }; private fun jsRejectWrapperMutation(o:JSObj) { if(o.boxed!=null || o.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor") }',
           '    fun jsVisibleKey(o:JSObj,key:String) { val kind=o.intrinsic ?: return; if(o.properties.containsKey(key)) return; val names=mapOf('+', '.join(text(k)+' to setOf('+', '.join(text(n) for n in v)+')' for k,v in PRIMITIVE_PROTOTYPE_NAMES.items())+')[kind] ?: error("UNSUPPORTED_FEATURE: unknown primitive prototype"); if(key in names) error("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor") }; fun jsWrapperFixed(o:JSObj,key:String):Boolean { val boxed=o.boxed ?: return false; if(jsKind(boxed)!="text") return false; if(key=="length") return true; if(key.isEmpty() || key.length>7 || key.length>1 && key[0]==\'0\' || key.any { it<\'0\' || it>\'9\' }) return false; return key.toInt()<(boxed.value as String).length }; fun jsCheckWrapperKey(o:JSObj,key:String) { if(o.intrinsic!=null || jsWrapperFixed(o,key)) error("UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor") }',
           '    private var jsSymbolUnits=0; private var jsIteratorSymbol:JSSymbol?=null; fun jsSymbolNew(description:Dynamic):Dynamic { val kind=jsKind(description); if(kind=="jssymbol") throw VMThrow("javascript.TypeError"); val desc=if(kind=="jsundefined") null else jsToPropertyKey(description); val units=desc?.length ?: 0; if(jsSymbolUnits+units>1000000 || sequence>=10000) error("RESOURCE_LIMIT"); val symbol=JSSymbol(++sequence,this,desc); jsSymbolUnits+=units; log("js_symbol_new",symbol.id); return Dynamic('+text(repr(Type('jssymbol')))+',symbol) }; fun jsSymbolIterator():Dynamic { if(jsIteratorSymbol==null) jsIteratorSymbol=jsSymbolNew(Dynamic('+text(repr(Type('text')))+',"Symbol.iterator")).value as JSSymbol; return Dynamic('+text(repr(Type('jssymbol')))+',jsIteratorSymbol!!) }; fun jsToPropertyKeyValue(value:Dynamic):Dynamic = if(jsKind(value)=="jssymbol") value else Dynamic('+text(repr(Type('text')))+',jsToPropertyKey(value)); private fun jsSymbolKey(key:Dynamic):JSSymbol { if(jsKind(key)!="jssymbol") error("invalid symbol key"); return key.value as JSSymbol }',
           '    fun jsObjectGetProperty(o:JSObj,k:Dynamic):Dynamic = when(jsKind(k)) { "jssymbol" -> jsObjectGetSymbol(o,k); "text" -> jsObjectGet(o,k.value as String); else -> error("invalid property key") }; fun jsObjectHasProperty(o:JSObj,k:Dynamic,own:Boolean):Boolean = when(jsKind(k)) { "jssymbol" -> jsObjectHasSymbol(o,k,own); "text" -> jsObjectHas(o,k.value as String,own); else -> error("invalid property key") }; fun jsObjectDeleteProperty(o:JSObj,k:Dynamic):Boolean = when(jsKind(k)) { "jssymbol" -> jsObjectDeleteSymbol(o,k); "text" -> jsObjectDelete(o,k.value as String); else -> error("invalid property key") }; fun jsObjectSetProperty(o:JSObj,k:Dynamic,v:Dynamic,define:Boolean) { when(jsKind(k)) { "jssymbol" -> jsObjectSetSymbol(o,k,v,define); "text" -> if(define) jsObjectDefineData(o,k.value as String,v) else jsObjectSet(o,k.value as String,v); else -> error("invalid property key") } }; fun jsObjectDefineCallablePropertyAccessor(o:JSObj,k:Dynamic,mode:String,callback:JSCallback) { when(jsKind(k)) { "jssymbol" -> jsObjectDefineCallableSymbolAccessor(o,k,mode,callback); "text" -> jsObjectDefineCallableAccessor(o,k.value as String,mode,callback); else -> error("invalid property key") } }',
           '    fun jsObjectGetSymbol(o:JSObj,key:Dynamic):Dynamic { val symbol=jsSymbolKey(key); if(symbol===jsIteratorSymbol) return jsObjectGetIteratorSymbol(o); jsCheck(o); var x:JSObj?=o; while(x!=null) { if(x.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); val p=x.symbolProperties[symbol]; if(p!=null) { log("js_symbol_get",o.id); if(p is JSAccessor) return if(p.getter==null) Dynamic('+text(repr(Type('jsundefined')))+',null) else jsReceiverGet(p.getter,Dynamic('+text(repr(Type('jsobject')))+',o)); return p as Dynamic }; x=x.prototype }; log("js_symbol_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',null) }; fun jsObjectHasSymbol(o:JSObj,key:Dynamic,own:Boolean):Boolean { val symbol=jsSymbolKey(key); if(symbol===jsIteratorSymbol) return if(own) jsObjectHasOwnIteratorSymbol(o) else jsObjectHasIteratorSymbol(o); jsCheck(o); var x:JSObj?=o; var found=false; while(x!=null) { if(x.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); if(x.symbolProperties.containsKey(symbol)) { found=true; break }; x=if(own) null else x.prototype }; log("js_symbol_has",o.id); return found }',
           '    fun jsObjectSetSymbol(o:JSObj,key:Dynamic,value:Dynamic,define:Boolean) { val symbol=jsSymbolKey(key); if(symbol===jsIteratorSymbol) { if(define) jsObjectDefineIteratorSymbol(o,value) else jsObjectSetIteratorSymbol(o,value); return }; jsCheck(o); jsRejectWrapperMutation(o); if(define) jsRequireSymbolReconfigurable(o,symbol); if(!define) { var x:JSObj?=o; while(x!=null) { if(x.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); val p=x.symbolProperties[symbol]; if(p is JSAccessor) { log("js_symbol_set",o.id); if(p.setter!=null) jsReceiverSet(p.setter,Dynamic('+text(repr(Type('jsobject')))+',o),value); return }; if(p!=null) { val attrs=x.symbolDescriptors[symbol]; if(attrs!=null && !attrs[0]) return; break }; x=x.prototype } }; val old=o.symbolProperties[symbol]; val fresh=old==null; if(fresh && (o.properties.size+o.symbolProperties.size+(if(o.iteratorSymbol==null) 0 else 1)>=1000000 || keyUnits+1>1000000)) error("RESOURCE_LIMIT"); log(if(define) "js_symbol_define" else "js_symbol_set",o.id); o.symbolProperties[symbol]=value; if(define) o.symbolDescriptors.remove(symbol); if(fresh) { keyUnits++; o.symbolOrder.add(symbol) } else if(old is JSAccessor) jsAccessorUnits-=old.units }; fun jsObjectDeleteSymbol(o:JSObj,key:Dynamic):Boolean { val symbol=jsSymbolKey(key); if(symbol===jsIteratorSymbol) return jsObjectDeleteIteratorSymbol(o); jsCheck(o); jsRejectWrapperMutation(o); log("js_symbol_delete",o.id); val attrs=o.symbolDescriptors[symbol]; if(attrs!=null && !attrs[2]) return false; o.symbolDescriptors.remove(symbol); val old=o.symbolProperties.remove(symbol); if(old!=null) { o.symbolOrder.remove(symbol); keyUnits--; if(old is JSAccessor) jsAccessorUnits-=old.units }; return true }',
           '    fun jsObjectDefineCallableSymbolAccessor(o:JSObj,key:Dynamic,mode:String,callback:JSCallback) { val symbol=jsSymbolKey(key); if(symbol===jsIteratorSymbol) { jsObjectDefineCallableIteratorAccessor(o,mode,callback); return }; jsCheck(o); jsRejectWrapperMutation(o); jsRequireSymbolReconfigurable(o,symbol); val old=o.symbolProperties[symbol]; val fresh=old==null; if(fresh && (o.properties.size+o.symbolProperties.size+(if(o.iteratorSymbol==null) 0 else 1)>=1000000 || keyUnits+1>1000000)) error("RESOURCE_LIMIT"); val prior=old as? JSAccessor ?: JSAccessor(null,null); val next=JSAccessor(if(mode=="get") callback else prior.getter,if(mode=="set") callback else prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) error("RESOURCE_LIMIT"); log("js_symbol_accessor",o.id); o.symbolDescriptors.remove(symbol); o.symbolProperties[symbol]=next; if(fresh) { keyUnits++; o.symbolOrder.add(symbol) }; jsAccessorUnits+=next.units-prior.units }',
           '    fun jsRequireSymbolReconfigurable(o:JSObj,symbol:JSSymbol) { val attrs=o.symbolDescriptors[symbol]; if(attrs!=null && !attrs[2]) throw VMThrow("javascript.TypeError") }',
           '    fun jsFunctionAccessor(value:Dynamic,get:Boolean):JSReceiverCallback? { val kind=jsKind(value); if(kind=="jsundefined") return null; if(kind!="jsfunction") throw VMThrow("javascript.TypeError"); val map=if(get) jsGetterHandles else jsSetterHandles; val ref=value.value!!; return map[ref] ?: (if(get) JSReceiverCallback({ r -> jsCall(value,r,emptyList()) },null,0,"strict") else JSReceiverCallback(null,{ r,v -> jsCall(value,r,listOf(v)); Unit },0,"strict")).also { map[ref]=it } }; fun jsObjectUpdateAccessorValueDescriptor(o:JSObj,key:Dynamic,getter:Dynamic?,setter:Dynamic?,enumerable:Boolean?,configurable:Boolean?,hasGetter:Boolean,hasSetter:Boolean) { val g=if(hasGetter) jsFunctionAccessor(getter!!,true) else null; val s=if(hasSetter) jsFunctionAccessor(setter!!,false) else null; jsObjectUpdateAccessorDescriptor(o,key,g,s,enumerable,configurable,hasGetter,hasSetter) }',
           '    fun jsObjectDefineFromDescriptor(o:JSObj,key:Dynamic,descriptor:JSObj) { jsCheck(o); jsCheck(descriptor); if(jsKind(key)!="text" && jsKind(key)!="jssymbol") error("invalid property key"); val fields=mutableMapOf<String,Any?>(); for(name in listOf("enumerable","configurable","value","writable","get","set")) if(jsObjectHas(descriptor,name,false)) { val value=jsObjectGet(descriptor,name); fields[name]=when(name) { "get","set" -> jsFunctionAccessor(value,name=="get"); "enumerable","configurable","writable" -> jsTruthy(value); else -> value } }; val g=fields.containsKey("get"); val s=fields.containsKey("set"); val v=fields.containsKey("value"); val w=fields.containsKey("writable"); if((g || s) && (v || w)) throw VMThrow("javascript.TypeError"); val e=fields["enumerable"] as Boolean?; val c=fields["configurable"] as Boolean?; if(g || s) jsObjectUpdateAccessorDescriptor(o,key,fields["get"] as JSReceiverCallback?,fields["set"] as JSReceiverCallback?,e,c,g,s) else if(v || w) jsObjectUpdatePropertyDataDescriptor(o,key,if(v) fields["value"] as Dynamic else Dynamic('+text(repr(Type('jsundefined')))+',null),v,fields["writable"] as Boolean?,e,c) else jsObjectUpdateGenericDescriptor(o,key,e,c) }',
           '    fun jsObjectUpdateAccessorDescriptor(o:JSObj,key:Dynamic,getter:JSReceiverCallback?,setter:JSReceiverCallback?,enumerable:Boolean?,configurable:Boolean?,hasGetter:Boolean=false,hasSetter:Boolean=false) { val kind=jsKind(key); jsCheck(o); var text:String?=null; var symbol:JSSymbol?=null; var iterator=false; val old:Any?; val a:List<Boolean>; if(kind=="text") { val k=key.value as String; text=k; jsCheckWrapperKey(o,k); old=o.properties[k]; if(old is JSBuiltin || old is JSProtoAccessor) error("UNSUPPORTED_FEATURE: intrinsic descriptor"); a=if(old==null) listOf(false,false,false) else o.dataDescriptors[k] ?: listOf(true,!o.nonEnumerable.contains(k),true) } else { val sym=jsSymbolKey(key); symbol=sym; jsRejectWrapperMutation(o); iterator=sym===jsIteratorSymbol; old=if(iterator) o.iteratorSymbol else o.symbolProperties[sym]; a=if(old==null) listOf(false,false,false) else o.symbolDescriptors[sym] ?: listOf(true,true,true) }; val fresh=old==null; val prior=old as? JSAccessor ?: JSAccessor(null,null); val e=enumerable ?: a[1]; val c=configurable ?: a[2]; if(!fresh && !a[2] && (c || e!=a[1] || old !is JSAccessor || (hasGetter || getter!=null) && getter!==prior.getter || (hasSetter || setter!=null) && setter!==prior.setter)) throw VMThrow("javascript.TypeError"); val next=JSAccessor(if(hasGetter || getter!=null) getter else prior.getter,if(hasSetter || setter!=null) setter else prior.setter); val units=text?.length ?: 1; if(jsAccessorUnits-prior.units+next.units>1000000 || fresh && (o.properties.size+o.symbolProperties.size+(if(o.iteratorSymbol==null) 0 else 1)>=1000000 || keyUnits+units>1000000)) error("RESOURCE_LIMIT"); if(text!=null) { log("js_accessor_define",o.id); o.properties[text]=next; o.dataDescriptors[text]=listOf(false,e,c); if(e) o.nonEnumerable.remove(text) else o.nonEnumerable.add(text) } else { val sym=symbol!!; log("js_symbol_accessor",o.id); if(iterator) o.iteratorSymbol=next else o.symbolProperties[sym]=next; o.symbolDescriptors[sym]=listOf(false,e,c); if(fresh) o.symbolOrder.add(if(iterator) null else sym) }; if(fresh) keyUnits+=units; jsAccessorUnits+=next.units-prior.units }',
           '    fun jsObjectUpdateGenericDescriptor(o:JSObj,key:Dynamic,enumerable:Boolean?,configurable:Boolean?) { val kind=jsKind(key); jsCheck(o); if(kind=="text") { val k=key.value as String; jsCheckWrapperKey(o,k); val old=o.properties[k]; if(old is JSBuiltin || old is JSProtoAccessor) error("UNSUPPORTED_FEATURE: intrinsic descriptor"); if(old==null) { jsObjectDefineDataDescriptor(o,k,Dynamic('+text(repr(Type('jsundefined')))+',null),false,enumerable ?: false,configurable ?: false); return }; val a=o.dataDescriptors[k] ?: listOf(true,!o.nonEnumerable.contains(k),true); val e=enumerable ?: a[1]; val c=configurable ?: a[2]; if(!a[2] && (c || e!=a[1])) throw VMThrow("javascript.TypeError"); log("js_property_define",o.id); o.dataDescriptors[k]=listOf(a[0],e,c); if(e) o.nonEnumerable.remove(k) else o.nonEnumerable.add(k); return }; val symbol=jsSymbolKey(key); jsRejectWrapperMutation(o); val old=if(symbol===jsIteratorSymbol) o.iteratorSymbol else o.symbolProperties[symbol]; if(old==null) { jsObjectUpdatePropertyDataDescriptor(o,key,Dynamic('+text(repr(Type('jsundefined')))+',null),true,false,enumerable ?: false,configurable ?: false); return }; val a=o.symbolDescriptors[symbol] ?: listOf(true,true,true); val e=enumerable ?: a[1]; val c=configurable ?: a[2]; if(!a[2] && (c || e!=a[1])) throw VMThrow("javascript.TypeError"); log("js_symbol_define",o.id); o.symbolDescriptors[symbol]=listOf(a[0],e,c) }',
           '    fun jsObjectUpdatePropertyDataDescriptor(o:JSObj,key:Dynamic,value:Dynamic,hasValue:Boolean,writable:Boolean?,enumerable:Boolean?,configurable:Boolean?) { val kind=jsKind(key); if(kind=="text") { jsObjectUpdateDataDescriptor(o,key.value as String,value,hasValue,writable,enumerable,configurable); return }; val symbol=jsSymbolKey(key); jsCheck(o); jsRejectWrapperMutation(o); jsKind(value); val iterator=symbol===jsIteratorSymbol; val old=if(iterator) o.iteratorSymbol else o.symbolProperties[symbol]; val fresh=old==null; val attrs=if(fresh) listOf(false,false,false) else o.symbolDescriptors[symbol] ?: listOf(true,true,true); val current=old as? Dynamic ?: Dynamic('+text(repr(Type('jsundefined')))+',null); val w=writable ?: (old is Dynamic && attrs[0]); val e=enumerable ?: attrs[1]; val c=configurable ?: attrs[2]; if(!fresh && !attrs[2]) { if(c || e!=attrs[1] || old is JSAccessor) throw VMThrow("javascript.TypeError"); if(!attrs[0] && (w || !jsSameValue(current,if(hasValue) value else current))) throw VMThrow("javascript.TypeError") }; if(fresh && (o.properties.size+o.symbolProperties.size+(if(o.iteratorSymbol==null) 0 else 1)>=1000000 || keyUnits+1>1000000)) error("RESOURCE_LIMIT"); log("js_symbol_define",o.id); val next=if(hasValue) value else current; if(iterator) o.iteratorSymbol=next else o.symbolProperties[symbol]=next; o.symbolDescriptors[symbol]=listOf(w,e,c); if(fresh) { keyUnits++; o.symbolOrder.add(if(iterator) null else symbol) } else if(old is JSAccessor) jsAccessorUnits-=old.units }',
           '    fun jsObjectPropertyIsEnumerable(o:JSObj,key:Dynamic):Boolean { jsCheck(o); val kind=jsKind(key); val result=if(kind=="text") { val k=key.value as String; jsVisibleKey(o,k); o.properties.containsKey(k) && !o.nonEnumerable.contains(k) } else { val symbol=jsSymbolKey(key); if(o.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); (if(symbol===jsIteratorSymbol) o.iteratorSymbol!=null else o.symbolProperties.containsKey(symbol)) && (o.symbolDescriptors[symbol]?.get(1) ?: true) }; log("js_property_enumerable",o.id); return result }',
           '    fun jsObjectDefineReceiverPropertyAccessor(o:JSObj,key:Dynamic,mode:String,callback:JSReceiverCallback) { val kk=jsKind(key); if(kk=="text") { jsObjectDefineReceiverAccessor(o,key.value as String,mode,callback); return }; val symbol=jsSymbolKey(key); jsCheck(o); jsRejectWrapperMutation(o); jsRequireSymbolReconfigurable(o,symbol); val iterator=symbol===jsIteratorSymbol; val old=if(iterator) o.iteratorSymbol else o.symbolProperties[symbol]; val fresh=old==null; if(fresh && (o.properties.size+o.symbolProperties.size+(if(o.iteratorSymbol==null) 0 else 1)>=1000000 || keyUnits+1>1000000)) error("RESOURCE_LIMIT"); val prior=old as? JSAccessor ?: JSAccessor(null,null); val next=JSAccessor(if(mode=="get") callback else prior.getter,if(mode=="set") callback else prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) error("RESOURCE_LIMIT"); log("js_symbol_accessor",o.id); o.symbolDescriptors.remove(symbol); if(iterator) o.iteratorSymbol=next else o.symbolProperties[symbol]=next; if(fresh) { keyUnits++; o.symbolOrder.add(if(iterator) null else symbol) }; jsAccessorUnits+=next.units-prior.units }',
           '    fun jsObjectGetPropertyReceiver(o:JSObj,key:Dynamic,receiver:Dynamic):Dynamic { val kk=jsKind(key); if(kk=="text") return jsObjectGetReceiver(o,key.value as String,receiver); val symbol=jsSymbolKey(key); jsCheck(o); val kind=jsKind(receiver); var x:JSObj?=o; while(x!=null) { if(x.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); val p=if(symbol===jsIteratorSymbol) x.iteratorSymbol else x.symbolProperties[symbol]; if(p!=null) { log("js_symbol_get",o.id); if(p is JSAccessor) { val getter=p.getter ?: return Dynamic('+text(repr(Type('jsundefined')))+',null); if(getter is String) { if(kind!="jsobject") error("UNSUPPORTED_FEATURE: legacy primitive receiver"); return jsObjectGet(receiver.value as JSObj,getter) }; return jsReceiverGet(getter,receiver) }; return p as Dynamic }; x=x.prototype }; log("js_symbol_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',null) }',
           '    fun jsObjectSetPropertyReceiver(o:JSObj,key:Dynamic,value:Dynamic,receiver:Dynamic):Boolean { val kk=jsKind(key); if(kk=="text") return jsObjectSetReceiver(o,key.value as String,value,receiver); val symbol=jsSymbolKey(key); jsCheck(o); val kind=jsKind(receiver); jsKind(value); var x:JSObj?=o; while(x!=null) { if(x.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); val p=if(symbol===jsIteratorSymbol) x.iteratorSymbol else x.symbolProperties[symbol]; if(p!=null) { if(p is JSAccessor) { log("js_symbol_set",o.id); val setter=p.setter ?: return false; if(setter is String) { if(kind!="jsobject") error("UNSUPPORTED_FEATURE: legacy primitive receiver"); jsObjectSet(receiver.value as JSObj,setter,value) } else jsReceiverSet(setter,receiver,value); return true }; val attrs=x.symbolDescriptors[symbol]; if(attrs!=null && !attrs[0]) return false; break }; x=x.prototype }; if(kind!="jsobject") return false; val target=receiver.value as JSObj; val prior=if(symbol===jsIteratorSymbol) target.iteratorSymbol else target.symbolProperties[symbol]; if(prior is JSAccessor) return false; val attrs=target.symbolDescriptors[symbol]; if(attrs!=null) { if(!attrs[0]) return false; log("js_symbol_set",target.id); if(symbol===jsIteratorSymbol) target.iteratorSymbol=value else target.symbolProperties[symbol]=value; return true }; jsObjectSetSymbol(target,key,value,true); return true }',
           '    fun jsPrimitivePrototype(category:String):JSObj = jsPrimitivePrototypes[category] ?: run { val root=jsObjectDefaultPrototype(); if(keyUnits+15>1000000) error("RESOURCE_LIMIT"); val created=jsObjectNew(); created.prototype=root; created.intrinsic=category; for(method in listOf("toString","valueOf")) { created.properties[method]=JSBuiltin(category+"#"+method,this); created.nonEnumerable.add(method) }; keyUnits+=15; jsPrimitivePrototypes[category]=created; created }',
           '    fun jsReceiverThis(callback:JSReceiverCallback,receiver:Dynamic):Dynamic { val kind=jsKind(receiver); if(callback.mode=="sloppy" && kind!="jsobject") { if(kind=="jsnull" || kind=="jsundefined") error("UNSUPPORTED_FEATURE: sloppy global this"); return Dynamic('+text(repr(Type('jsobject')))+',jsToObject(receiver)) }; return receiver }',
           '    fun jsReceiverGet(callback:Any,receiver:Dynamic):Dynamic { if(callback is JSReceiverCallback) return callback.getter!!(jsReceiverThis(callback,receiver)); if(jsKind(receiver)!="jsobject") error("UNSUPPORTED_FEATURE: legacy primitive receiver"); return (callback as JSCallback).getter!!(receiver.value as JSObj) }',
           '    fun jsReceiverSet(callback:Any,receiver:Dynamic,value:Dynamic) { if(callback is JSReceiverCallback) { callback.setter!!(jsReceiverThis(callback,receiver),value); return }; if(jsKind(receiver)!="jsobject") error("UNSUPPORTED_FEATURE: legacy primitive receiver"); (callback as JSCallback).setter!!(receiver.value as JSObj,value) }',
           '    fun jsObjectDefineReceiverAccessor(o:JSObj,key:String,mode:String,callback:JSReceiverCallback) { jsRequireReconfigurable(o,key); val fresh=jsPropertyFresh(o,key); val prior=o.properties[key] as? JSAccessor ?: JSAccessor(null,null); val next=JSAccessor(if(mode=="get") callback else prior.getter,if(mode=="set") callback else prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) error("RESOURCE_LIMIT"); log("js_accessor_define",o.id); o.dataDescriptors.remove(key); o.properties[key]=next; o.nonEnumerable.remove(key); if(fresh) keyUnits+=key.length; jsAccessorUnits+=next.units-prior.units }',
           '    fun jsObjectGetReceiver(o:JSObj,key:String,receiver:Dynamic):Dynamic { jsCheck(o); val kind=jsKind(receiver); var x:JSObj?=o; while(x!=null) { jsVisibleKey(x,key); val p=x.properties[key]; if(p!=null) { log("js_property_get",o.id); if(p is JSBuiltin) return Dynamic('+text(repr(Type('jsfunction')))+',p); if(p is JSProtoAccessor) { if(kind!="jsobject") error("UNSUPPORTED_FEATURE: primitive prototype receiver"); val parent=(receiver.value as JSObj).prototype; return if(parent==null) Dynamic('+text(repr(Type('jsnull')))+',null) else Dynamic('+text(repr(Type('jsobject')))+',parent) }; if(p is JSAccessor) { val getter=p.getter ?: return Dynamic('+text(repr(Type('jsundefined')))+',null); if(getter is String) { if(kind!="jsobject") error("UNSUPPORTED_FEATURE: legacy primitive receiver"); return jsObjectGet(receiver.value as JSObj,getter) }; return jsReceiverGet(getter,receiver) }; return p as Dynamic }; x=x.prototype }; log("js_property_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',null) }',
           '    fun jsObjectSetReceiver(o:JSObj,key:String,value:Dynamic,receiver:Dynamic):Boolean { jsCheck(o); val kind=jsKind(receiver); jsKind(value); var x:JSObj?=o; while(x!=null) { jsVisibleKey(x,key); val p=x.properties[key]; if(p!=null) { if(p is JSProtoAccessor) error("UNSUPPORTED_FEATURE: prototype receiver"); if(p is JSAccessor) { log("js_property_set",o.id); val setter=p.setter ?: return false; if(setter is String) { if(kind!="jsobject") error("UNSUPPORTED_FEATURE: legacy primitive receiver"); jsObjectSet(receiver.value as JSObj,setter,value) } else jsReceiverSet(setter,receiver,value); return true }; val attrs=x.dataDescriptors[key]; if(attrs!=null && !attrs[0]) return false; break }; x=x.prototype }; if(kind!="jsobject") return false; val target=receiver.value as JSObj; val prior=target.properties[key]; if(prior is JSAccessor || prior is JSProtoAccessor) return false; if(prior is JSBuiltin) error("UNSUPPORTED_FEATURE: builtin descriptor"); val attrs=target.dataDescriptors[key]; if(attrs!=null) { if(!attrs[0]) return false; log("js_property_set",target.id); target.properties[key]=value; return true }; val nonEnumerable=target.nonEnumerable.contains(key); jsObjectDefineData(target,key,value); if(nonEnumerable) target.nonEnumerable.add(key); return true }',
           '    fun jsPrimitiveCategory(kind:String):String = mapOf("text" to "String","bool" to "Boolean","i32" to "Number","f64" to "Number","bigint" to "BigInt","jssymbol" to "Symbol")[kind] ?: error("UNSUPPORTED_FEATURE: primitive prototype")',
           '    fun jsPrimitiveFixed(value:Dynamic,key:String):Boolean { if(jsKind(value)!="text") return false; val str=value.value as String; if(key=="length") return true; return key.isNotEmpty() && key.length<=7 && (key.length==1 || key[0]!=\'0\') && key.all { it>=\'0\' && it<=\'9\' } && key.toInt()<str.length }',
           '    fun jsPrimitiveGetReceiver(value:Dynamic,key:String):Dynamic { val kind=jsKind(value); if(kind=="jsobject") return jsObjectGet(value.value as JSObj,key); if(kind=="jsnull" || kind=="jsundefined") throw VMThrow("javascript.TypeError"); if(jsPrimitiveFixed(value,key)) { val str=value.value as String; return if(key=="length") Dynamic('+text(repr(Type('i32')))+',str.length) else Dynamic('+text(repr(Type('text')))+',str[key.toInt()].toString()) }; return jsObjectGetReceiver(jsPrimitivePrototype(jsPrimitiveCategory(kind)),key,value) }',
           '    fun jsPrimitiveSetReceiver(receiver:Dynamic,key:String,value:Dynamic):Boolean { val kind=jsKind(receiver); jsKind(value); if(kind=="jsobject") return jsObjectSetReceiver(receiver.value as JSObj,key,value,receiver); if(kind=="jsnull" || kind=="jsundefined") throw VMThrow("javascript.TypeError"); if(jsPrimitiveFixed(receiver,key)) return false; return jsObjectSetReceiver(jsPrimitivePrototype(jsPrimitiveCategory(kind)),key,value,receiver) }',
           '    fun jsToObject(value:Dynamic):JSObj { val kind=jsKind(value); if(kind=="jsobject") return value.value as JSObj; if(kind=="jsnull" || kind=="jsundefined") throw VMThrow("javascript.TypeError"); val category=mapOf("text" to "String","bool" to "Boolean","i32" to "Number","f64" to "Number","bigint" to "BigInt","jssymbol" to "Symbol")[kind] ?: error("UNSUPPORTED_FEATURE: JavaScript primitive wrapper type"); val str=if(kind=="text") value.value as String else null; var units=0; if(str!=null) { if(str.length+1>1000000) error("RESOURCE_LIMIT"); for(i in str.indices) units+=i.toString().length; if(keyUnits+units+6>1000000) error("RESOURCE_LIMIT") }; val proto=jsPrimitivePrototype(category); if(str!=null && keyUnits+units+6>1000000) error("RESOURCE_LIMIT"); val o=jsObjectNew(); o.prototype=proto; o.boxed=value; if(str!=null) { o.properties["length"]=Dynamic('+text(repr(Type('i32')))+',str.length); o.nonEnumerable.add("length"); for(i in str.indices) o.properties[i.toString()]=Dynamic('+text(repr(Type('text')))+',str[i].toString()); keyUnits+=units+6 }; return o }',
           '    fun jsObjectDefaultPrototype():JSObj { jsDefaultPrototype?.let { return it }; val names=listOf("constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"); val units=names.sumOf { it.length }; if(keyUnits+units>1000000) error("RESOURCE_LIMIT"); val o=jsObjectNew(); for(name in names) { o.properties[name]=if(name=="__proto__") JSProtoAccessor() else JSBuiltin(name,this); o.nonEnumerable.add(name) }; keyUnits+=units; jsDefaultPrototype=o; return o }',
           '    private fun jsCheck(o:JSObj) { require(o.owner===this) }',
           '    fun jsSetPrototype(o:JSObj,v:Dynamic) { jsCheck(o); if(o.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation"); val k=jsKind(v); val p=if(k=="jsnull") null else if(k=="jsobject") v.value as JSObj else throw VMThrow("javascript.TypeError"); if(o===jsDefaultPrototype && p!==o.prototype) throw VMThrow("javascript.TypeError"); var x=p; while(x!=null) { if(x===o) throw VMThrow("javascript.TypeError"); x=x.prototype }; log("js_prototype_set",o.id); o.prototype=p }',
           '    fun jsSetLiteralPrototype(o:JSObj,value:Dynamic) { jsCheck(o); val k=jsKind(value); if(k=="jsobject" || k=="jsnull") jsSetPrototype(o,value) }',
           '    fun jsObjectGet(o:JSObj,key:String,depth:Int=0):Dynamic { if(depth>128) error("RESOURCE_LIMIT"); jsCheck(o); var x:JSObj?=o; while(x!=null) { jsVisibleKey(x,key); val v=x.properties[key]; if(v!=null) { log("js_property_get",o.id); if(v is JSBuiltin) return Dynamic('+text(repr(Type('jsfunction')))+',v); if(v is JSProtoAccessor) return if(o.prototype==null) Dynamic('+text(repr(Type('jsnull')))+',null) else Dynamic('+text(repr(Type('jsobject')))+',o.prototype); if(v is JSAccessor) return if(v.getter==null) Dynamic('+text(repr(Type('jsundefined')))+',null) else if(v.getter is String) jsObjectGet(o,v.getter,depth+1) else jsReceiverGet(v.getter,Dynamic('+text(repr(Type('jsobject')))+',o)); return v as Dynamic }; x=x.prototype }; log("js_property_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',null) }',
           '    fun jsObjectHas(o:JSObj,key:String,own:Boolean):Boolean { jsCheck(o); var x:JSObj?=o; var found=false; while(x!=null) { jsVisibleKey(x,key); if(x.properties.containsKey(key)) { found=true; break }; x=if(own) null else x.prototype }; log("js_property_has",o.id); return found }',
           '    fun jsPropertyFresh(o:JSObj,key:String):Boolean { jsCheck(o); jsCheckWrapperKey(o,key); val fresh=!o.properties.containsKey(key); if(fresh && (o.properties.size+o.symbolProperties.size+(if(o.iteratorSymbol==null) 0 else 1)>=1000000 || keyUnits+key.length>1000000)) error("RESOURCE_LIMIT"); return fresh }',
           '    fun jsObjectUpdateDataDescriptor(o:JSObj,key:String,value:Dynamic,hasValue:Boolean,writable:Boolean?,enumerable:Boolean?,configurable:Boolean?) { jsCheck(o); jsCheckWrapperKey(o,key); jsKind(value); val old=o.properties[key]; val fresh=old==null; if(old is JSBuiltin || old is JSProtoAccessor) error("UNSUPPORTED_FEATURE: intrinsic descriptor"); val attrs=if(fresh) listOf(false,false,false) else o.dataDescriptors[key] ?: listOf(true,!o.nonEnumerable.contains(key),true); val current=old as? Dynamic ?: Dynamic('+text(repr(Type('jsundefined')))+',null); jsObjectDefineDataDescriptor(o,key,if(hasValue) value else current,writable ?: (old is Dynamic && attrs[0]),enumerable ?: attrs[1],configurable ?: attrs[2]) }',
           '    fun jsSameValue(a:Dynamic,b:Dynamic):Boolean { val ak=jsKind(a); val bk=jsKind(b); if(ak in setOf("i32","f64") && bk in setOf("i32","f64")) { val x=if(ak=="i32") (a.value as Int).toDouble() else Double.fromBits((a.value as F64).bits); val y=if(bk=="i32") (b.value as Int).toDouble() else Double.fromBits((b.value as F64).bits); return x.isNaN() && y.isNaN() || x.toRawBits()==y.toRawBits() }; return jsStrictEqual(a,b) }',
           '    fun jsRequireReconfigurable(o:JSObj,key:String) { val attrs=o.dataDescriptors[key]; if(attrs!=null && !attrs[2]) throw VMThrow("javascript.TypeError") }',
           '    fun jsObjectDefineDataDescriptor(o:JSObj,key:String,value:Dynamic,writable:Boolean,enumerable:Boolean,configurable:Boolean) { jsCheck(o); jsCheckWrapperKey(o,key); jsKind(value); val old=o.properties[key]; val fresh=old==null; if(old is JSBuiltin || old is JSProtoAccessor) error("UNSUPPORTED_FEATURE: intrinsic descriptor"); val attrs=o.dataDescriptors[key] ?: listOf(true,!o.nonEnumerable.contains(key),true); if(!fresh && !attrs[2]) { if(configurable || enumerable!=attrs[1] || old is JSAccessor) throw VMThrow("javascript.TypeError"); if(!attrs[0] && (writable || !jsSameValue(old as Dynamic,value))) throw VMThrow("javascript.TypeError") }; jsPropertyFresh(o,key); log("js_property_define",o.id); o.properties[key]=value; o.dataDescriptors[key]=listOf(writable,enumerable,configurable); if(enumerable) o.nonEnumerable.remove(key) else o.nonEnumerable.add(key); if(fresh) keyUnits+=key.length else if(old is JSAccessor) jsAccessorUnits-=old.units }',
           '    fun jsObjectSet(o:JSObj,key:String,v:Dynamic,depth:Int=0) { if(depth>128) error("RESOURCE_LIMIT"); jsCheck(o); jsCheckWrapperKey(o,key); var x:JSObj?=o; while(x!=null) { jsVisibleKey(x,key); val p=x.properties[key]; if(p!=null) { if(p is JSProtoAccessor) { log("js_property_set",o.id); val k=jsKind(v); if(k=="jsobject" || k=="jsnull") jsSetPrototype(o,v); return }; if(p is JSAccessor) { log("js_property_set",o.id); if(p.setter is String) jsObjectSet(o,p.setter,v,depth+1) else if(p.setter!=null) jsReceiverSet(p.setter,Dynamic('+text(repr(Type('jsobject')))+',o),v); return }; val attrs=x.dataDescriptors[key]; if(attrs!=null && !attrs[0]) return; break }; x=x.prototype }; val fresh=jsPropertyFresh(o,key); log("js_property_set",o.id); o.properties[key]=v; if(fresh) keyUnits+=key.length }',
           '    fun jsObjectDefineData(o:JSObj,key:String,v:Dynamic) { jsRequireReconfigurable(o,key); val fresh=jsPropertyFresh(o,key); val old=o.properties[key]; log("js_property_define",o.id); o.dataDescriptors.remove(key); o.properties[key]=v; o.nonEnumerable.remove(key); if(fresh) keyUnits+=key.length; if(old is JSAccessor) jsAccessorUnits-=old.units }',
           '    fun jsObjectDefineForwardAccessor(o:JSObj,key:String,mode:String,field:String) { jsRequireReconfigurable(o,key); val fresh=jsPropertyFresh(o,key); val prior=o.properties[key] as? JSAccessor ?: JSAccessor(null,null); val next=JSAccessor(if(mode=="get") field else prior.getter,if(mode=="set") field else prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) error("RESOURCE_LIMIT"); log("js_accessor_define",o.id); o.dataDescriptors.remove(key); o.properties[key]=next; o.nonEnumerable.remove(key); if(fresh) keyUnits+=key.length; jsAccessorUnits+=next.units-prior.units }',
           '    fun jsObjectDefineCallableAccessor(o:JSObj,key:String,mode:String,callback:JSCallback) { jsRequireReconfigurable(o,key); val fresh=jsPropertyFresh(o,key); val prior=o.properties[key] as? JSAccessor ?: JSAccessor(null,null); val next=JSAccessor(if(mode=="get") callback else prior.getter,if(mode=="set") callback else prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) error("RESOURCE_LIMIT"); log("js_accessor_define",o.id); o.dataDescriptors.remove(key); o.properties[key]=next; o.nonEnumerable.remove(key); if(fresh) keyUnits+=key.length; jsAccessorUnits+=next.units-prior.units }',
           '    fun jsObjectDelete(o:JSObj,key:String):Boolean { jsCheck(o); if(o.intrinsic!=null) error("UNSUPPORTED_FEATURE: JavaScript intrinsic descriptor"); log("js_property_delete",o.id); val attrs=o.dataDescriptors[key]; if(attrs!=null && !attrs[2]) return false; if(jsWrapperFixed(o,key)) return false; o.dataDescriptors.remove(key); val old=o.properties.remove(key); if(old!=null) { o.nonEnumerable.remove(key); keyUnits-=key.length; if(old is JSAccessor) jsAccessorUnits-=old.units }; return true }',
           '    private fun jsIndex(k:String):Long? { if(k.isEmpty() || k.length>10 || k.length>1 && k[0]==\'0\' || k.any { it<\'0\' || it>\'9\' }) return null; val n=k.toLong(); return if(n<4294967295L) n else null }',
           '    fun jsObjectSymbolKeys(o:JSObj):JSIter { jsCheck(o); jsVisible(o); val keys=o.symbolOrder.map { symbol -> if(symbol==null) jsSymbolIterator() else Dynamic('+text(repr(Type('jssymbol')))+',symbol) }; if(sequence>=10000 || jsIteratorUnits+keys.size>1000000) error("RESOURCE_LIMIT"); val it=JSIter(++sequence,this,emptyList()); it.symbolKeys=keys; jsIteratorUnits+=keys.size; log("js_symbol_keys_iterator",o.id); return it }',
           '    fun jsObjectKeys(o:JSObj):JSIter { jsCheck(o); jsVisible(o); val keys=o.properties.keys.filter { !o.nonEnumerable.contains(it) }; val units=keys.sumOf { it.length+1 }; if(sequence>=10000 || jsIteratorUnits+units>1000000) error("RESOURCE_LIMIT"); val ordered=keys.filter { jsIndex(it)!=null }.sortedBy { jsIndex(it) }+keys.filter { jsIndex(it)==null }; val it=JSIter(++sequence,this,ordered); jsIteratorUnits+=units; log("js_keys_iterator",o.id); return it }',
           '    fun jsObjectOwnStringKeys(o:JSObj):JSIter { jsCheck(o); jsVisible(o); val keys=o.properties.keys; val units=keys.sumOf { it.length+1 }; if(sequence>=10000 || jsIteratorUnits+units>1000000) error("RESOURCE_LIMIT"); val ordered=keys.filter { jsIndex(it)!=null }.sortedBy { jsIndex(it) }+keys.filter { jsIndex(it)==null }; val it=JSIter(++sequence,this,ordered); jsIteratorUnits+=units; log("js_keys_iterator",o.id); return it }',
           '    fun jsObjectGetIteratorSymbol(o:JSObj):Dynamic { jsCheck(o); var x:JSObj?=o; while(x!=null) { jsVisible(x); val value=x.iteratorSymbol; if(value!=null) { log("js_iterator_symbol_get",o.id); if(value is JSAccessor) return if(value.getter==null) Dynamic('+text(repr(Type('jsundefined')))+',null) else jsReceiverGet(value.getter,Dynamic('+text(repr(Type('jsobject')))+',o)); return value as Dynamic }; x=x.prototype }; log("js_iterator_symbol_get",o.id); return Dynamic('+text(repr(Type('jsundefined')))+',null) }',
           '    fun jsObjectGetPrototype(o:JSObj):Dynamic { jsCheck(o); log("js_prototype_get",o.id); return if(o.prototype==null) Dynamic('+text(repr(Type('jsnull')))+',null) else Dynamic('+text(repr(Type('jsobject')))+',o.prototype) }',
           '    fun jsObjectHasIteratorSymbol(o:JSObj):Boolean { jsCheck(o); var x:JSObj?=o; var found=false; while(x!=null) { jsVisible(x); if(x.iteratorSymbol!=null) { found=true; break }; x=x.prototype }; log("js_iterator_symbol_has_inherited",o.id); return found }',
           '    fun jsObjectHasOwnIteratorSymbol(o:JSObj):Boolean { jsCheck(o); jsVisible(o); log("js_iterator_symbol_has",o.id); return o.iteratorSymbol!=null }',
           '    fun jsObjectSetIteratorSymbol(o:JSObj,value:Dynamic) { jsCheck(o); jsRejectWrapperMutation(o); var x:JSObj?=o; while(x!=null) { jsVisible(x); val descriptor=x.iteratorSymbol; if(descriptor is JSAccessor) { log("js_iterator_symbol_set",o.id); if(descriptor.setter!=null) jsReceiverSet(descriptor.setter,Dynamic('+text(repr(Type('jsobject')))+',o),value); return }; if(descriptor!=null) { val symbol=jsIteratorSymbol; val attrs=if(symbol==null) null else x.symbolDescriptors[symbol]; if(attrs!=null && !attrs[0]) return; break }; x=x.prototype }; if(o.iteratorSymbol==null && (o.properties.size+o.symbolProperties.size>=1000000 || keyUnits+1>1000000)) error("RESOURCE_LIMIT"); log("js_iterator_symbol_set",o.id); if(o.iteratorSymbol==null) { keyUnits++; o.symbolOrder.add(null) }; o.iteratorSymbol=value }',
           '    fun jsObjectDeleteIteratorSymbol(o:JSObj):Boolean { jsCheck(o); jsRejectWrapperMutation(o); log("js_iterator_symbol_delete",o.id); val attrs=jsIteratorSymbol?.let { o.symbolDescriptors[it] }; if(attrs!=null && !attrs[2]) return false; jsIteratorSymbol?.let { o.symbolDescriptors.remove(it) }; val old=o.iteratorSymbol; if(old!=null) { o.iteratorSymbol=null; o.symbolOrder.remove(null); keyUnits--; if(old is JSAccessor) jsAccessorUnits-=old.units }; return true }',
           '    fun jsObjectDefineIteratorSymbol(o:JSObj,value:Dynamic) { jsCheck(o); jsIteratorSymbol?.let { jsRequireSymbolReconfigurable(o,it) }; jsRejectWrapperMutation(o); val old=o.iteratorSymbol; if(old==null && (o.properties.size+o.symbolProperties.size>=1000000 || keyUnits+1>1000000)) error("RESOURCE_LIMIT"); log("js_iterator_symbol_define",o.id); if(old==null) { keyUnits++; o.symbolOrder.add(null) } else if(old is JSAccessor) jsAccessorUnits-=old.units; jsIteratorSymbol?.let { o.symbolDescriptors.remove(it) }; o.iteratorSymbol=value }',
           '    fun jsObjectDefineCallableIteratorAccessor(o:JSObj,mode:String,callback:JSCallback) { jsCheck(o); jsIteratorSymbol?.let { jsRequireSymbolReconfigurable(o,it) }; jsRejectWrapperMutation(o); val old=o.iteratorSymbol; val fresh=old==null; if(fresh && (o.properties.size+o.symbolProperties.size>=1000000 || keyUnits+1>1000000)) error("RESOURCE_LIMIT"); val prior=old as? JSAccessor ?: JSAccessor(null,null); val next=JSAccessor(if(mode=="get") callback else prior.getter,if(mode=="set") callback else prior.setter); if(jsAccessorUnits-prior.units+next.units>1000000) error("RESOURCE_LIMIT"); log("js_iterator_symbol_accessor",o.id); if(fresh) { keyUnits++; o.symbolOrder.add(null) }; jsAccessorUnits+=next.units-prior.units; jsIteratorSymbol?.let { o.symbolDescriptors.remove(it) }; o.iteratorSymbol=next }',
           '    fun jsPrimitiveGet(value:Dynamic,key:String):Dynamic { val kind=jsKind(value); if(kind=="jsobject") return jsObjectGet(value.value as JSObj,key); if(kind=="jsnull" || kind=="jsundefined") throw VMThrow("javascript.TypeError"); if(kind in setOf("bool","i32","f64","bigint") && key.isNotEmpty() && key.length<=7 && (key.length==1 || key[0].code!=48) && key.all { it.code>=48 && it.code<=57 }) return jsPrimitiveGet(Dynamic('+text(repr(Type('text')))+',""),key); if(kind=="text") { val str=value.value as String; if(key=="length") return Dynamic('+text(repr(Type('i32')))+',str.length); if(key.isNotEmpty() && key.length<=7 && (key.length==1 || key[0].code!=48) && key.all { it.code>=48 && it.code<=57 }) { val index=key.toInt(); if(index<str.length) return Dynamic('+text(repr(Type('text')))+',str[index].toString()); if(jsDefaultPrototype==null || !jsDefaultPrototype!!.properties.containsKey(key)) return Dynamic('+text(repr(Type('jsundefined')))+',null); val inherited=jsDefaultPrototype!!.properties[key]; if(inherited is Dynamic) return inherited } }; error("UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing") }',
           '    fun jsRequireObject(v:Dynamic):JSObj { if(jsKind(v)!="jsobject") throw VMThrow("javascript.TypeError"); val o=v.value as JSObj; jsCheck(o); return o }',
           '    fun jsIteratorFromObject(o:JSObj):JSIter { jsCheck(o); val next=jsObjectGet(o,"next"); fun receiver(x:JSObj)=Dynamic('+text(repr(Type('jsobject')))+',x); return jsUserIteratorNew(o,{ x -> jsCall(next,receiver(x),emptyList()) },{ x -> val close=jsObjectGet(x,"return"); val kind=jsKind(close); if(kind=="jsundefined" || kind=="jsnull") receiver(x) else jsCall(close,receiver(x),emptyList()) },0) }',
           '    fun jsUserIteratorNew(receiver:JSObj,next:(JSObj)->Dynamic,close:((JSObj)->Dynamic)?,captures:Int):JSIter { jsCheck(receiver); if(sequence>=10000 || jsIteratorUnits+1+captures>1000000) error("RESOURCE_LIMIT"); val it=JSIter(++sequence,this,emptyList()); it.receiver=receiver; it.next=next; it.close=close; jsIteratorUnits+=1+captures; log("js_user_iterator",receiver.id); return it }',
           '    fun jsIteratorNext(it:JSIter):Dynamic { require(it.owner===this); log("js_iterator_next",it.id); if(it.next!=null) { if(it.done) return Dynamic('+text(repr(Type('jsundefined')))+',null); val result=it.next!!(it.receiver!!); if(jsKind(result)!="jsobject") throw VMThrow("javascript.TypeError"); val obj=result.value as JSObj; if(jsTruthy(jsObjectGet(obj,"done"))) { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',null) }; return jsObjectGet(obj,"value") }; it.symbolKeys?.let { keys -> if(it.done || it.index>=keys.size) { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',null) }; return keys[it.index++] }; if(it.done || it.index>=it.keys.size) { it.done=true; return Dynamic('+text(repr(Type('jsundefined')))+',null) }; return Dynamic('+text(repr(Type('text')))+',it.keys[it.index++]) }',
           '    fun jsIteratorDone(it:JSIter):Boolean { require(it.owner===this); return it.done }',
           '    fun jsIteratorClose(it:JSIter) { require(it.owner===this); log("js_iterator_close",it.id); val wasDone=it.done; it.done=true; if(!wasDone && it.close!=null) { val result=it.close!!(it.receiver!!); if(jsKind(result)!="jsobject") throw VMThrow("javascript.TypeError") }; it.done=true }',
           '    private var addressCount=0; private val addressEpoch=java.util.IdentityHashMap<Any,Int>(); private val addressDead=java.util.Collections.newSetFromMap(java.util.IdentityHashMap<Any,Boolean>()); private val addresses=java.util.Collections.newSetFromMap(java.util.IdentityHashMap<Addr,Boolean>())',
           '    private val ownedRoots=java.util.IdentityHashMap<Obj,Obj>(); private val ownedGraphs=java.util.IdentityHashMap<Obj,Set<Obj>>(); private val ownedEdges=java.util.IdentityHashMap<Obj,MutableSet<String>>()',
           '    fun checkOwnedAlive(o:Obj) { if(ownedRoots.containsKey(o) && addressDead.contains(o)) throw VMThrow("c.UndefinedBehavior") }',
           '    private fun ownedFields(o:Obj):List<String> = when(o.kind) { '+''.join(text(cid)+' -> listOf('+', '.join(text(name) for name,t in fields.items() if t.kind=='ref')+'); ' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'else -> error("unsupported owned layout") }',
           '    fun claimOwned(roots:List<Obj?>) { val plans=java.util.IdentityHashMap<Obj,Set<Obj>>(); val owners=java.util.IdentityHashMap<Obj,Obj>(); val edges=java.util.IdentityHashMap<Obj,MutableSet<String>>(); for(root in roots.filterNotNull()) { if(plans.containsKey(root)) continue; val pending=java.util.ArrayDeque<Obj>(); val nodes=java.util.Collections.newSetFromMap(java.util.IdentityHashMap<Obj,Boolean>()); pending.push(root); while(!pending.isEmpty()) { val o=pending.pop(); require(o.owner===this); if(addressDead.contains(o)) throw VMThrow("c.UndefinedBehavior"); require(nodes.add(o)) { "aliased owned subobject" }; val owner=ownedRoots[o] ?: owners[o]; require(owner==null || owner===root) { "subobject already owned" }; owners[o]=root; for(field in ownedFields(o)) { val child=o.fields[field] as? Obj ?: error("invalid owned subobject"); require(child.owner===this); edges.getOrPut(o) { mutableSetOf() }.add(field); pending.push(child) } }; val old=ownedGraphs[root]; require(old==null || old==nodes) { "owned graph changed" }; plans[root]=nodes }; ownedRoots.putAll(owners); ownedGraphs.putAll(plans); edges.forEach { (o,f) -> ownedEdges.getOrPut(o) { mutableSetOf() }.addAll(f) } }',
           '    var sequence=0; var elements=0; var keyUnits=0; val events=mutableListOf<Any>()',
           '    var effects:Map<String,(List<Any>)->Any> = emptyMap()',
           '    val globals=mutableMapOf<String,Any?>()',
           '    fun log(vararg e:Any) { if (events.size>=100000) error("RESOURCE_LIMIT"); events.add(e.toList()) }',
           '    fun objectClass(o:Obj?):String { if(o==null) throw VMThrow("java.lang.NullPointerException"); return o.kind }',
           '    fun allocate(kind:String,keys:List<String>,values:List<Any?>):Obj { if (sequence>=10000) error("RESOURCE_LIMIT"); val o=Obj(++sequence,kind,this, mutableMapOf()); keys.forEachIndexed { i,k -> o.fields[k]=values[i] }; log("allocate",o.id,kind); return o }',
           '    fun load(o:Obj?,field:String):Any? { if(o==null) throw VMThrow("java.lang.NullPointerException"); checkOwnedAlive(o); log("load",o.id,field); return o.fields[field] }',
           '    fun store(o:Obj?,field:String,value:Any?) { if(o==null) throw VMThrow("java.lang.NullPointerException"); checkOwnedAlive(o); require(ownedEdges[o]?.contains(field)!=true || o.fields[field]===value) { "owned subobject cannot be rebound" }; log("store",o.id,field); o.fields[field]=value }',
           '    fun dictNew(kind:String):Dict { if(sequence>=10000) error("RESOURCE_LIMIT"); val d=Dict(++sequence,kind); log("dict_new",d.id); return d }',
           '    fun dictLength(d:Dict?):Int { if(d==null) throw VMThrow("java.lang.NullPointerException"); log("dict_length",d.id); return d.values.size }',
           '    fun dictKeyAt(d:Dict?,i:Int):IntArray { if(d==null) throw VMThrow("java.lang.NullPointerException"); if(i<0 || i>=d.values.size) throw VMThrow("python.IndexError"); log("dict_key_at",d.id,i); return d.values.keys.elementAt(i).toIntArray() }',
           '    fun dictContains(d:Dict?,k:IntArray?):Boolean { if(d==null) throw VMThrow("java.lang.NullPointerException"); val key=k!!.toList(); log("dict_contains",d.id,key); return d.values.containsKey(key) }',
           '    fun dictGet(d:Dict?,k:IntArray?):Any? { if(d==null) throw VMThrow("java.lang.NullPointerException"); val key=k!!.toList(); if(!d.values.containsKey(key)) throw VMThrow("python.KeyError"); log("dict_get",d.id,key); return d.values[key] }',
           '    fun dictSet(d:Dict?,k:IntArray?,v:Any?) { if(d==null) throw VMThrow("java.lang.NullPointerException"); val key=k!!.toList(); val fresh=!d.values.containsKey(key); if(fresh && (elements>=1000000 || keyUnits+key.size>1000000)) error("RESOURCE_LIMIT"); log("dict_set",d.id,key); d.values[key]=v; if(fresh) { elements++; keyUnits+=key.size } }',
           '    fun dictDelete(d:Dict?,k:IntArray?) { if(d==null) throw VMThrow("java.lang.NullPointerException"); val key=k!!.toList(); if(!d.values.containsKey(key)) throw VMThrow("python.KeyError"); log("dict_delete",d.id,key); d.values.remove(key); elements--; keyUnits-=key.size }',
           '    private fun epoch(b:Any):Int = addressEpoch[b] ?: 0',
           '    private fun mint(b:Any,f:String?,i:Long,kind:String):Addr { if(addressDead.contains(b)) throw VMThrow("c.UndefinedBehavior"); if(addressCount>=10000) error("RESOURCE_LIMIT"); addressCount++; val p=Addr(this,b,f,i,epoch(b),kind); addresses.add(p); return p }',
           '    private fun addressCheck(p:Addr?):Long { if(p==null) throw VMThrow("c.UndefinedBehavior"); if(p.owner!==this || !addresses.contains(p)) error("foreign address"); if(addressDead.contains(p.base) || epoch(p.base)!=p.epoch) throw VMThrow("c.UndefinedBehavior"); val n=if(p.field==null) (p.base as Arr).values.size.toLong() else 1L; if(p.offset<0 || p.offset>n) throw VMThrow("c.UndefinedBehavior"); return n }',
           '    fun addressArray(a:Arr?,i:Long):Addr { if(a==null) throw VMThrow("c.UndefinedBehavior"); if(a.owner!==this) error("foreign array"); if(i<0 || i>a.values.size.toLong()) throw VMThrow("c.UndefinedBehavior"); return mint(a,null,i,a.kind) }',
           '    fun addressIs(p:Addr?,kind:String):Boolean = p!=null && p.owner===this && addresses.contains(p) && p.kind==kind',
           '    private fun addressFieldKind(nominal:String,field:String):String { '+''.join('if(nominal=='+text(cid)+' && field=='+text(name)+') return '+text(t.kind)+'; ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'error("unsupported address field") }',
           '    fun addressField(o:Obj?,f:String):Addr { if(o==null) throw VMThrow("c.UndefinedBehavior"); if(o.owner!==this || !o.fields.containsKey(f)) error("invalid field"); return mint(o,f,0,addressFieldKind(o.kind,f)) }',
           '    fun addressAdd(p:Addr?,d:Long):Addr { val n=addressCheck(p); val a=p!!; if(d < -a.offset || d > n-a.offset) throw VMThrow("c.UndefinedBehavior"); return mint(a.base,a.field,a.offset+d,a.kind) }',
           '    fun addressLoad(p:Addr?):Any? { val n=addressCheck(p); val a=p!!; if(a.offset==n) throw VMThrow("c.UndefinedBehavior"); return if(a.field==null) arrayLoad(a.base as Arr,a.offset.toInt()) else load(a.base as Obj,a.field) }',
           '    fun addressStore(p:Addr?,v:Any?) { val n=addressCheck(p); val a=p!!; if(a.offset==n) throw VMThrow("c.UndefinedBehavior"); if(a.field==null) arrayStore(a.base as Arr,a.offset.toInt(),v) else store(a.base as Obj,a.field,v) }',
           '    private fun addressPair(a:Addr?,b:Addr?) { addressCheck(a); addressCheck(b); if(a!!.base!==b!!.base || a.field!=b.field) throw VMThrow("c.UnsupportedPointerComparison") }',
           '    fun addressEqual(a:Addr?,b:Addr?):Boolean { if(a==null || b==null) return a===b; addressPair(a,b); return a.offset==b.offset }',
           '    fun addressLess(a:Addr?,b:Addr?):Boolean { addressPair(a,b); return a!!.offset<b!!.offset }',
           '    fun addressDiff(a:Addr?,b:Addr?):Long { addressPair(a,b); return a!!.offset-b!!.offset }',
           '    fun addressInvalidate(b:Any?) { if(!(b is Arr && b.owner===this || b is Obj && b.owner===this)) error("invalid address base"); if(b is Obj && ownedRoots.containsKey(b)) { require(ownedRoots[b]===b) { "cannot invalidate owned subobject" }; addressDead.addAll(ownedGraphs[b]!!) } else addressDead.add(b!!) }',
           '    fun arrayNew(kind:String,n:Int):Arr { if(n<0) throw VMThrow("java.lang.NegativeArraySizeException"); if(n>1000000 || elements.toLong()+n>1000000 || sequence>=10000) error("RESOURCE_LIMIT"); val value:Any?=when(kind) { "bool" -> false; "i32" -> 0; "i64" -> 0L; "bigint" -> java.math.BigInteger.ZERO; "f64" -> F64(0L); "dynamic" -> Dynamic('+text(repr(Type('bool')))+',false); else -> null }; val a=Arr(++sequence,kind,this,MutableList(n){value}); elements+=n; log("array_new",a.id,n); return a }',
           '    fun arrayLength(a:Arr?):Int { if(a==null) throw VMThrow("java.lang.NullPointerException"); log("array_length",a.id); return a.values.size }',
           '    fun check(a:Arr?,i:Int):Arr { if(a==null) throw VMThrow("java.lang.NullPointerException"); if(i<0 || i>=a.values.size) throw VMThrow("java.lang.ArrayIndexOutOfBoundsException"); return a }',
           '    fun arrayLoad(a:Arr?,i:Int):Any? { val x=check(a,i); log("array_load",x.id,i); return x.values[i] }',
           '    fun arrayAppend(a:Arr?,v:Any?) { if(a==null) throw VMThrow("java.lang.NullPointerException"); if(a.values.size>=1000000 || elements>=1000000) error("RESOURCE_LIMIT"); log("array_append",a.id,a.values.size); a.values.add(v); elements++; addressEpoch[a]=epoch(a)+1 }',
           '    fun arrayPop(a:Arr?) { if(a==null) throw VMThrow("java.lang.NullPointerException"); if(a.values.isEmpty()) throw VMThrow("java.lang.ArrayIndexOutOfBoundsException"); log("array_pop",a.id,a.values.size-1); a.values.removeAt(a.values.size-1); elements--; addressEpoch[a]=epoch(a)+1 }',
           '    fun arrayStore(a:Arr?,i:Int,v:Any?) { val x=check(a,i); log("array_store",x.id,i); x.values[i]=v }',
           '  }',
           '  private fun _matches(value:String,caught:String):Boolean { var t:String?=value; while(t!=null) { if(t==caught) return true; t=when(t) { "javascript.TypeError" -> "javascript.Error"; "java.lang.ArithmeticException", "java.lang.NullPointerException", "java.lang.NegativeArraySizeException" -> "java.lang.RuntimeException"; "java.lang.ArrayIndexOutOfBoundsException", "java.lang.StringIndexOutOfBoundsException" -> "java.lang.IndexOutOfBoundsException"; "java.lang.IndexOutOfBoundsException" -> "java.lang.RuntimeException"; "java.lang.RuntimeException" -> "java.lang.Exception"; "java.lang.Exception" -> "java.lang.Throwable"; else -> null } }; return false }',
           '  private fun _text(s:String?):String = s ?: throw VMThrow("java.lang.NullPointerException")',
           '  private fun _unicode(s:IntArray?):IntArray = s ?: error("INVALID_PROGRAM")',
           '  private fun _concat(a:String?,b:String?):String { val x=_text(a); val y=_text(b); if(x.length.toLong()+y.length>1000000) error("RESOURCE_LIMIT"); return x+y }',
           '  private fun _charAt(s:String?,i:Int):Int { val x=_text(s); if(i<0 || i>=x.length) throw VMThrow("java.lang.StringIndexOutOfBoundsException"); return x[i].toInt() }',
           '  private fun _codePointLength(s:String?):Int { val x=_text(s); return x.codePointCount(0,x.length) }',
           '  private fun _codePointAt(s:String?,i:Int):String { val x=_text(s); if(i<0 || i>=x.codePointCount(0,x.length)) throw VMThrow("java.lang.StringIndexOutOfBoundsException"); val offset=x.offsetByCodePoints(0,i); return x.substring(offset,offset+java.lang.Character.charCount(x.codePointAt(offset))) }',
           '  private fun _unicodeEqual(a:IntArray?,b:IntArray?):Boolean = if(a==null || b==null) a===b else a.contentEquals(b)',
           '  private fun _unicodeConcat(a:IntArray?,b:IntArray?):IntArray { val x=_unicode(a); val y=_unicode(b); if(x.size.toLong()+y.size>1000000) error("RESOURCE_LIMIT"); return x+y }',
           '  private fun _big(x:java.math.BigInteger):java.math.BigInteger { if(x.abs().toString().length>4096) error("RESOURCE_LIMIT"); return x }',
           '  private fun _bigDiv(a:java.math.BigInteger,b:java.math.BigInteger,kind:String):java.math.BigInteger { if(b.signum()==0) throw VMThrow("python.ZeroDivisionError"); val qr=a.divideAndRemainder(b); if(qr[1].signum()!=0 && a.signum()!=b.signum()) { qr[0]=qr[0].subtract(java.math.BigInteger.ONE); qr[1]=qr[1].add(b) }; return _big(if(kind=="floorDiv") qr[0] else qr[1]) }',
           '  private fun _bigIndex(i:java.math.BigInteger):Int { if(i<java.math.BigInteger.valueOf(Int.MIN_VALUE.toLong()) || i>java.math.BigInteger.valueOf(Int.MAX_VALUE.toLong())) throw VMThrow("python.IndexError"); return i.toInt() }',
           '  private fun _unicodeAtBig(s:IntArray?,i:java.math.BigInteger):IntArray { if(i<java.math.BigInteger.valueOf(Int.MIN_VALUE.toLong()) || i>java.math.BigInteger.valueOf(Int.MAX_VALUE.toLong())) throw VMThrow("python.IndexError"); return _unicodeAt(s,i.toInt()) }',
           '  private fun _unicodeAt(s:IntArray?,i:Int):IntArray { val x=_unicode(s); var index=i.toLong(); if(index<0) index+=x.size; if(index<0 || index>=x.size) throw VMThrow("python.IndexError"); return intArrayOf(x[index.toInt()]) }',
           '  private fun _div32(a:Int,b:Int):Int { if (b==0) throw VMThrow("java.lang.ArithmeticException"); return a/b }',
           '  private fun _div64(a:Long,b:Long):Long { if (b==0L) throw VMThrow("java.lang.ArithmeticException"); return a/b }']
    if effect_manifest is not None:
        lines.append('  private fun _effectValue(x:Any,kind:String):Any { when(kind) { "bool" -> require(x is Boolean); "i32" -> require(x is Int); "i64" -> require(x is Long); "bytes" -> { require(x is IntArray && x.size<=1000000 && x.all { it>=0 && it<=255 }); return (x as IntArray).clone() }; else -> error("invalid effect type") }; return x }')
        lines.append('  private fun _bindEffects(artifacts:Map<String,ByteArray>,adapters:Map<String,(List<Any>)->Any>,permissions:Set<String>):Map<String,(List<Any>)->Any> { require(artifacts.size=='+str(len(effect_manifest['effects']))+' && adapters.size=='+str(len(effect_manifest['effects']))+'); val result=mutableMapOf<String,(List<Any>)->Any>()')
        for effect in effect_manifest['effects']:
            symbol=text(effect['symbol']);permission=text(effect['permission']);digest=text(effect['artifactSha256'])
            lines.append('    require(permissions.contains('+permission+')); val hash'+str(len(lines))+'=java.security.MessageDigest.getInstance("SHA-256").digest(artifacts.getValue('+symbol+')).joinToString("") { "%02x".format(it.toInt() and 255) }; require(hash'+str(len(lines))+'=='+digest+'); result['+symbol+']=adapters.getValue('+symbol+')')
        lines.extend(['    return result.toMap()', '  }'])
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        lines.extend(['  class ArrayHandle internal constructor(internal val owner:Heap, internal val value:Arr)', '  class AddressHandle internal constructor(internal val owner:Heap, internal val value:Addr)', '  class DictionaryHandle internal constructor(internal val owner:Heap, internal val value:Dict)', '  class DynamicHandle internal constructor(internal val value:Dynamic)', '  class ObjectHandle internal constructor(internal val owner:Heap, internal val value:Obj)', '  class Project internal constructor(internal val heap:Heap, internal val contract:String)', '  private fun _globalCheck(heap:Heap,name:String,value:Any?):Any? { when(name) {'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False);lines.append('    '+name+' -> {')
            if nullable: lines.append('      if(value==null) return null')
            if kind=='dynamic':
                lines.append('      val d=if(value is DynamicHandle) value.value else value; require(d is Dynamic)')
                if declaration.get('constraint')=='js-object-or-nullish': lines.append('      require(d.tag in setOf('+', '.join(text(repr(Type(k))) for k in ('jsobject','jsnull','jsundefined'))+'))')
                lines.append('      if(d.tag in setOf('+', '.join(text(repr(Type(k))) for k in ('jsnull','jsundefined'))+')) { require(d.value==null); return d }')
                lines.append('      if(d.tag in setOf('+', '.join(text(repr(Type(k))) for k in ('jsobject','jsfunction','jssymbol'))+')) { heap.jsKind(d); return d }')
                for k,typ in [('bool','Boolean'),('i32','Int'),('i64','Long'),('f64','F64'),('bigint','java.math.BigInteger'),('text','String')]:
                    lines.append('      if(d.tag=='+text(repr(Type(k)))+' && d.value is '+typ+') { '+('_big(d.value); ' if k=='bigint' else 'require(d.value.length<=1000000); ' if k=='text' else '')+'return d }')
                lines.append('      error("unsupported dynamic global")')
            elif kind=='f64': lines.append('      require(value is F64); return value')
            elif kind=='bigint': lines.append('      require(value is java.math.BigInteger); return _big(value)')
            elif kind in ('bool','i32','i64'): lines.append('      require(value is '+{'bool':'Boolean','i32':'Int','i64':'Long'}[kind]+'); return value')
            elif kind=='text': lines.append('      require(value is String && value.length<=1000000); return value')
            else:
                upper=255 if kind=='bytes' else 1114111;lines.append('      require(value is IntArray && value.size<=1000000 && value.all { it>=0 && it<='+str(upper)+' }); return value.clone()')
            lines.append('    }')
        lines.extend(['    else -> error("unknown global")','  } }', '  fun newProject(initial:Map<String,Any?>):Project { require(initial.size=='+str(len(global_manifest['globals']))+'); val h=Heap()'])
        for declaration in global_manifest['globals']:
            name=text(declaration['name']);lines.append('    require(initial.containsKey('+name+')); h.globals['+name+']=_globalCheck(h,'+name+',initial['+name+'])')
        lines.extend(['    return Project(h,'+text(contract)+')','  }', '  private fun _globalRead(h:Heap,name:String):Any? { require(h.globals.containsKey(name)); h.log("global_load",name); return _globalCheck(h,name,h.globals[name]) }', '  private fun _globalWrite(h:Heap,name:String,value:Any?) { val x=_globalCheck(h,name,value); h.log("global_store",name); h.globals[name]=x }'])
    if has_completion: lines.insert(1,'  private fun _resolveSlot(value: Any?): Any? = if (value is _StateRef) value.get() else value')
    if has_completion: lines.insert(1,'  private class _StateRef(val get: () -> Any?)')
    if has_completion: lines.insert(1,'  private class _CfgJump(val target: String, val args: List<Any?>) : RuntimeException()')
    for fn in functions.values():
        scope={};params=[]
        for p in fn['params']: scope[p['id']]=p['type'];params.append(v(p['id'])+': '+typename(p['type']))
        lines.append('  private fun _f'+fn['id']+'(_heap: Heap'+''.join(', '+p for p in params)+'): '+typename(fn['returns'])+' {');lines.extend(lower(fn['body'],scope,'    ',required=True));lines.append('  }')
    args=[v(op['id'])+': '+typename(op['type']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('  private fun _execute(_heap: Heap'+''.join(', '+a for a in args)+'): Any? {');lines.extend(lower(instructions,{},'    ',top=True,required=True));lines.append('  }')
    args=[v(op['id'])+': '+(('ObjectHandle' if op['type'].kind=='ref' else 'DictionaryHandle' if op['type'].kind=='dict' else 'AddressHandle' if op['type'].kind=='address' else 'ArrayHandle')+('?' if op['type'].nullable else '') if op['type'].kind in ('ref','dict','array','address') else typename(op['type'])) for op in inputs]
    if global_manifest is not None: args+=['project:Project']
    if effect_manifest is not None: args+=['effectArtifacts:Map<String,ByteArray>','effectAdapters:Map<String,(List<Any>)->Any>','effectPermissions:Set<String>']
    lines.append('  fun run('+', '.join(args)+'): Result {')
    for op in inputs:
        kind=op['type'].kind;arg=v(op['id'])
        if kind=='bigint': lines.append('    _big('+arg+')')
        if kind in ('text','unicode','bytes'):
            if not op['type'].nullable: lines.append('    require('+arg+' != null)')
            lines.append('    require('+arg+' == null || '+arg+'.'+('length' if kind=='text' else 'size')+' <= 1000000)')
            if kind=='bytes': lines.append('    require('+arg+' == null || '+arg+'.all { it >= 0 && it <= 255 })')
            if kind=='unicode': lines.append('    require('+arg+' == null || '+arg+'.all { it >= 0 && it <= 1114111 })')
    inputs_values=', '.join((v(op['id'])+'?.clone()') if op['type'].kind in ('unicode','bytes') else v(op['id'])+('?.value' if op['type'].nullable else '.value') if op['type'].kind in ('ref','dict','array','address') else v(op['id']) for op in inputs)
    if global_manifest is not None: lines.append('    require(project.contract=='+text(contract)+'); val heap=project.heap; val eventStart=heap.events.size')
    else: lines.append('    val heap=Heap()')
    for op in inputs:
        if op['type'].kind=='ref':
            arg=v(op['id']);allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
            lines.append('    require('+ (arg+' == null || ' if op['type'].nullable else '')+arg+'.owner === heap && setOf('+', '.join(text(cid) for cid in allowed)+').contains('+arg+'.value.kind))')
    for op in inputs:
        if op['type'].kind=='dict':
            arg=v(op['id']);lines.append('    require('+ (arg+' == null || ' if op['type'].nullable else '')+arg+'.owner === heap && '+arg+'.value.kind == '+text(dict_kind(op['type'].element))+')')
    for op in inputs:
        if op['type'].kind=='array':
            arg=v(op['id']);lines.append('    require('+ (arg+' == null || ' if op['type'].nullable else '')+arg+'.owner === heap && '+arg+'.value.owner === heap && '+arg+'.value.kind == '+text(op['type'].element.kind)+')')
    for op in inputs:
        if op['type'].kind=='address':
            arg=v(op['id']);lines.append('    require('+ (arg+' == null || ' if op['type'].nullable else '')+arg+'.owner === heap && heap.addressIs('+arg+'.value,'+text(op['type'].element.kind)+'))')
    if effect_manifest is not None: lines.append('    val previousEffects=heap.effects; heap.effects=_bindEffects(effectArtifacts,effectAdapters,effectPermissions)')
    if _owned_aggregate:
        roots=[v(op['id'])+'?.value' for op in inputs if op['type'].kind=='ref' and op['type'].nullable]
        lines.append('    heap.claimOwned(listOf('+', '.join(roots)+'))')
    if global_manifest is not None: lines.append('    val previousGraph=heap.callbackGraph; heap.callbackGraph='+text(graph_id))
    lines.extend([ ('    return try { val value=_execute(heap'+(' , '+inputs_values if inputs_values else '')+'); Result("return", '+('if(value is Obj) ObjectHandle(heap,value) else if(value is Dict) DictionaryHandle(heap,value) else if(value is Arr) ArrayHandle(heap,value) else if(value is Addr) AddressHandle(heap,value) else value' if global_manifest is not None else 'value')+', heap.events.toList()) }'), '    catch (e: VMThrow) { Result("throw", e.payload ?: e.type, heap.events.toList()) }', ('    finally { '+('heap.callbackGraph=previousGraph; ' if global_manifest is not None else '')+('heap.effects=previousEffects; ' if effect_manifest is not None else '')+'}' if global_manifest is not None or effect_manifest is not None else ''),'  }','}'])
    if global_manifest is not None: lines=[line.replace('heap.events.toList()', 'heap.events.drop(eventStart)') for line in lines]
    return '\n'.join(lines)+'\n'
