"""Experimental Java 21 lowering for a primitive P/0.2 region subset.

Some abrupt completion regions are explicitly rejected. The
result carries a completion and an empty event list, not a general Java ABI.
"""
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_java(program, *, effect_manifest=None, global_manifest=None, _allow_extra_effects=False, _callback_graph=None):
    if effect_manifest is not None:
        from .effects_v02 import validate_effect_manifest
        from .codec import canonical, parse
        if _allow_extra_effects:
            if not isinstance(effect_manifest,dict) or not isinstance(effect_manifest.get('effects'),list): fail('INVALID_FORMAT','effect manifest')
            used=set();pending=[program['instructions']]
            while pending:
                node=pending.pop()
                if isinstance(node,dict):
                    if node.get('op')=='effectCall': used.add(node['symbol'])
                    pending.extend(node.values())
                elif isinstance(node,list): pending.extend(node)
            selected={'format':effect_manifest.get('format'),'effects':[item for item in effect_manifest['effects'] if isinstance(item,dict) and item.get('symbol') in used]};validate_effect_manifest(program,selected)
        else: validate_effect_manifest(program,effect_manifest)
        effect_manifest=parse(canonical(effect_manifest))
    if global_manifest is not None:
        from .shared_project_v02 import validate_global_manifest
        from .codec import canonical, parse
        validate_global_manifest(program,global_manifest,allow_constraints=True)
        global_manifest=parse(canonical(global_manifest))
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','Java shared global type')
    classes, instructions = materialize(program)
    reject_dict_abi(instructions,allow_scalar_handles=global_manifest is not None,allow_object_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','Java address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','Java array input ABI')
    functions = {op['id']: op for op in instructions if op['op'] == 'function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs = [op for op in instructions if op['op'] == 'input']
    names = {'bool':'boolean', 'i32':'int', 'i64':'long', 'text':'String', 'unicode':'int[]', 'bytes':'byte[]', 'bigint':'java.math.BigInteger', 'f64':'F64', 'ref':'Obj', 'array':'Arr', 'dict':'Dict', 'address':'Addr', 'dynamic':'Dynamic', 'exception':'PException', 'unit':'void','jsobject':'JSObj','jsiterator':'JSIter','jsundefined':'Object','jsnull':'Object'}

    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE', 'Java 0.2 value type')
        return names[t.kind]
    def v(key): return '_v' + key
    def java_string(value):
        raw=value.encode('utf-16-le','surrogatepass')
        return 'new String(new char[]{'+', '.join('(char)'+str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'})'
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind+('?' if t.nullable else '')
    def cast(t, expression):
        typ={'bool':'Boolean','i32':'Integer','i64':'Long'}.get(t.kind,typename(t))
        return '('+typ+') '+expression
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
    counter=0;slot_types={}
    def lower(region, scope, indent, *, top=False, required=False, allow_return=True):
        nonlocal counter
        emitted=[]
        for index, op in enumerate(region):
            kind=op['op']
            if kind in ('function', 'input'):
                if not top: fail('UNSUPPORTED_FEATURE', 'Java 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type']; typename(op['type'])
                continue
            if kind in ('return', 'returnUnit'):
                if not allow_return: fail('UNSUPPORTED_FEATURE', 'Java 0.2 return in loop or CFG')
                if index != len(region)-1: fail('UNSUPPORTED_FEATURE', 'Java 0.2 nonterminal return')
                emitted.append(indent + ('return ' + v(op['value']) + ';' if kind=='return' else 'return null;' if top else 'return;'))
                continue
            if kind=='throwValue':
                if index != len(region)-1: fail('UNSUPPORTED_FEATURE','Java 0.2 nonterminal throw')
                emitted.append(indent+'throw new PThrow('+v(op['value'])+');');continue
            if kind=='stateScope':
                emitted.append(indent+'{')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];typ=typename(slot['type']);emitted.append(indent+'  final '+typ+'[] _s'+slot['id']+' = new '+typ+'[]{'+v(slot['initial'])+'};')
                emitted.extend(lower(op['body'],dict(scope),indent+'  ',top=top,allow_return=allow_return));emitted.append(indent+'}');continue
            if kind=='stateGet':
                t=slot_types[op['slot']];scope[op['id']]=t;emitted.append(indent+typename(t)+' '+v(op['id'])+' = _s'+op['slot']+'[0];');continue
            if kind=='stateSet':
                emitted.append(indent+'_s'+op['slot']+'[0] = '+v(op['value'])+';');continue
            if kind=='cfgJump':
                if index != len(region)-1: fail('UNSUPPORTED_FEATURE','Java 0.2 nonterminal CFG jump')
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['(_StateRef) () -> _s'+refs[i]+'[0]' if i in refs else v(x) for i,x in enumerate(op['args'])]
                emitted.append(indent+'throw new _CfgJump('+java_string(op['target'])+', new Object[]{'+', '.join(args)+'});');continue
            if kind=='throw':
                if index != len(region)-1: fail('UNSUPPORTED_FEATURE','Java 0.2 nonterminal throw')
                emitted.append(indent+'throw new PThrow('+java_string(op['type'])+');')
                continue
            if kind=='jsIteratorGuard':
                counter+=1;uid=str(counter);iterator=v(op['iterator']);close='_iteratorClose'+uid;error='_iteratorError'+uid
                emitted.append(indent+'boolean '+close+' = true;');emitted.append(indent+'try {');emitted.extend(lower(op['body'],dict(scope),indent+'  ',top=top,allow_return=allow_return))
                if not terminal(op['body']): emitted.append(indent+'  '+close+' = false;')
                emitted.append(indent+'}')
                if has_cfg_jump:
                    emitted.append(indent+'catch (_CfgJump _iteratorJump'+uid+') {');emitted.append(indent+'  if (_iteratorJump'+uid+'.target.equals('+java_string(op['continueTarget'])+')) '+close+' = false;');emitted.append(indent+'  throw _iteratorJump'+uid+';');emitted.append(indent+'}')
                emitted.append(indent+'catch (RuntimeException '+error+') {');emitted.append(indent+'  '+close+' = false;');emitted.append(indent+'  if (_exceptionType('+error+') == null) throw '+error+';');emitted.append(indent+'  try { if (!_heap.jsIteratorDone('+iterator+')) _heap.jsIteratorClose('+iterator+'); } catch (RuntimeException _closeError'+uid+') { if (_exceptionType(_closeError'+uid+') == null) throw _closeError'+uid+'; }');emitted.append(indent+'  throw '+error+';');emitted.append(indent+'} finally {');emitted.append(indent+'  if ('+close+' && !_heap.jsIteratorDone('+iterator+')) _heap.jsIteratorClose('+iterator+');');emitted.append(indent+'}');continue
            if kind=='jsIteratorGuardThrow':
                counter+=1;uid=str(counter);emitted.append(indent+'try {');emitted.extend(lower(op['body'],dict(scope),indent+'  ',top=top,allow_return=allow_return));emitted.append(indent+'} catch (RuntimeException _iteratorError'+uid+') {');emitted.append(indent+'  if (_exceptionType(_iteratorError'+uid+') == null) throw _iteratorError'+uid+';');emitted.append(indent+'  try { if (!_heap.jsIteratorDone('+v(op['iterator'])+')) _heap.jsIteratorClose('+v(op['iterator'])+'); } catch (RuntimeException _closeError'+uid+') { if (_exceptionType(_closeError'+uid+') == null) throw _closeError'+uid+'; }');emitted.append(indent+'  throw _iteratorError'+uid+';');emitted.append(indent+'}');continue
            if kind=='try':
                if terminal([op]) and index != len(region)-1: fail('UNSUPPORTED_FEATURE','Java 0.2 unreachable continuation')
                counter+=1; uid=str(counter)
                emitted.append(indent+'try {')
                emitted.extend(lower(op['body'],dict(scope),indent+'  ',top=top,allow_return=allow_return))
                emitted.append(indent+'}')
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(item['type'],item['body'],True,item.get('bind')) for item in op['handlers']]
                if handlers:
                    emitted.append(indent+'catch (RuntimeException _error'+uid+') {')
                    emitted.append(indent+'  String _type'+uid+' = _exceptionType(_error'+uid+');')
                    for i,(name,body,polymorphic,bind) in enumerate(handlers):
                        test='(_error'+uid+' instanceof PThrow p && p.payload!=null ? _matches(p.payload, '+java_string(name)+') : _matches(_type'+uid+', '+java_string(name)+'))' if polymorphic else 'java.util.Objects.equals(_type'+uid+', '+java_string(name)+')'
                        emitted.append(indent+'  '+('if' if i==0 else 'else if')+' ('+test+') {');local=dict(scope)
                        if bind is not None:
                            emitted.append(indent+'    if (!(_error'+uid+' instanceof PThrow) || ((PThrow)_error'+uid+').payload==null) throw new IllegalStateException("exception payload unavailable");')
                            emitted.append(indent+'    PException '+v(bind)+' = ((PThrow)_error'+uid+').payload;');local[bind]=Type('exception')
                        emitted.extend(lower(body,local,indent+'    ',top=top,allow_return=allow_return))
                        emitted.append(indent+'  }')
                    emitted.append(indent+'  else { throw _error'+uid+'; }')
                    emitted.append(indent+'}')
                emitted.append(indent+'finally {')
                emitted.extend(lower(op['finally'],dict(scope),indent+'  ',top=top,allow_return=allow_return))
                emitted.append(indent+'}')
                continue
            if kind=='if':
                both=terminal(op['then']) and terminal(op['else'])
                if both and index != len(region)-1: fail('UNSUPPORTED_FEATURE','Java 0.2 unreachable continuation')
                emitted.append(indent+'if ('+v(op['condition'])+') {')
                emitted.extend(lower(op['then'],dict(scope),indent+'  ',top=top,allow_return=allow_return))
                emitted.append(indent+'} else {')
                emitted.extend(lower(op['else'],dict(scope),indent+'  ',top=top,allow_return=allow_return))
                emitted.append(indent+'}')
                continue
            if kind=='loop':
                local=dict(scope); counter+=1; uid=str(counter)
                for item in op['state']:
                    t=scope[item['initial']]; local[item['id']]=t
                    emitted.append(indent+typename(t)+' '+v(item['id'])+' = '+v(item['initial'])+';')
                emitted.append(indent+'while (true) {')
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Java 0.2 unconditional loop condition completion')
                emitted.extend(lower(op['condition'],local,indent+'  ',top=top,allow_return=allow_return))
                emitted.append(indent+'  if (!'+v(op['test'])+') break;')
                body_scope=dict(local)
                emitted.extend(lower(op['body'],body_scope,indent+'  ',top=top,allow_return=allow_return))
                for i,(item,value) in enumerate(zip(op['state'],op['next'])) if not terminal(op['body']) else ():
                    emitted.append(indent+'  '+typename(local[item['id']])+' _next'+uid+'_'+str(i)+' = '+v(value)+';')
                for i,item in enumerate(op['state']) if not terminal(op['body']) else (): emitted.append(indent+'  '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                emitted.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t
                    emitted.append(indent+typename(t)+' '+v(item['result'])+' = '+v(item['id'])+';')
                continue
            if kind in ('cfg','cfgUnit'):
                counter+=1; uid=str(counter); blocks={b['id']:b for b in op['blocks']}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']) and not (kind=='cfgUnit' and index==len(region)-1 and terminal([op])): fail('UNSUPPORTED_FEATURE','Java 0.2 CFG without normal exit')
                numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                for block in op['blocks']:
                    for param in block['params']:
                        typ=typename(param['type']); default='false' if typ=='boolean' else '0' if typ in ('int','long') else 'null'
                        emitted.append(indent+typ+' '+v(param['id'])+' = '+default+';')
                if kind=='cfg':
                    typ=typename(op['type']);default='false' if typ=='boolean' else '0' if typ in ('int','long') else 'null'
                    emitted.append(indent+typ+' '+v(op['id'])+' = '+default+';')
                def edge(target,args,level):
                    params=blocks[target]['params']; lines=[]
                    # Temporary values make block argument assignment simultaneous.
                    for i,(param,arg) in enumerate(zip(params,args)):
                        lines.append(level+typename(param['type'])+' _edge'+uid+'_'+str(i)+' = '+v(arg)+';')
                    for i,param in enumerate(params): lines.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.append(level+'_pc'+uid+' = '+str(numbers[target])+';')
                    lines.append(level+'continue _cfg'+uid+';')
                    return lines
                for param,arg in zip(blocks[op['entry']]['params'],op['args']):
                    emitted.append(indent+v(param['id'])+' = '+v(arg)+';')
                emitted.append(indent+'int _pc'+uid+' = '+str(numbers[op['entry']])+';')
                emitted.append(indent+'_cfg'+uid+': while (true) {')
                if has_cfg_jump: emitted.append(indent+'  try {')
                switch_indent=indent+('    ' if has_cfg_jump else '  ')
                emitted.append(switch_indent+'switch (_pc'+uid+') {')
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']})
                    emitted.append(switch_indent+'  case '+str(numbers[block['id']])+': {')
                    emitted.extend(lower(block['body'],local,switch_indent+'    ',top=top,allow_return=allow_return))
                    term=block['term'];level=switch_indent+'    '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': emitted.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'break _cfg'+uid+';'])
                    elif term['kind']=='yieldUnit': emitted.append(level+'break _cfg'+uid+';')
                    elif term['kind']=='jump': emitted.extend(edge(term['target'],term['args'],level))
                    else:
                        emitted.append(level+'if ('+v(term['condition'])+') {')
                        emitted.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '))
                        emitted.append(level+'} else {')
                        emitted.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '))
                        emitted.append(level+'}')
                    emitted.append(switch_indent+'  }')
                emitted.extend([switch_indent+'  default: throw new IllegalStateException("invalid CFG program counter");',switch_indent+'}'])
                if has_cfg_jump:
                    emitted.append(indent+'  } catch (_CfgJump _jump'+uid+') {')
                    for index,block in enumerate(op['blocks']):
                        level=indent+'    ';emitted.append(level+('if' if index==0 else 'else if')+' (_jump'+uid+'.target.equals('+java_string(block['id'])+')) {')
                        for i,param in enumerate(block['params']): emitted.append(level+'  '+v(param['id'])+' = '+cast(param['type'],'_resolveSlot(_jump'+uid+'.args['+str(i)+'])')+';')
                        emitted.append(level+'  _pc'+uid+' = '+str(index)+';');emitted.append(level+'  continue _cfg'+uid+';');emitted.append(level+'}')
                    emitted.append(indent+'    else { throw _jump'+uid+'; }');emitted.append(indent+'  }')
                emitted.append(indent+'}')
                if kind=='cfgUnit' and terminal([op]) and any(b['term']['kind']=='yieldUnit' and not terminal(b['body']) for b in op['blocks']): emitted.append(indent+'throw new IllegalStateException("unreachable CFG exit");')
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];typ=typename(t);counter+=1;uid=str(counter)
                emitted.append(indent+'String _class'+uid+' = _heap.objectClass('+v(op['receiver'])+');');emitted.append(indent+typ+' '+v(op['id'])+';')
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=', '.join([v(op['receiver'])]+[v(x) for x in op['args']]);emitted.append(indent+('if' if i==0 else 'else if')+' (_class'+uid+'.equals('+java_string(nominal)+')) { '+v(op['id'])+' = _f'+callee+'(_heap, '+args+'); }')
                emitted.append(indent+'else { throw new IllegalStateException("invalid virtual target"); }');scope[op['id']]=t;continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];typ=typename(t);expression=cast(t,'_globalRead(_heap, '+java_string(op['name'])+')')
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                emitted.append(indent+'_globalWrite(_heap, '+java_string(op['name'])+', '+v(op['value'])+');');continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];typ=typename(t);args=[]
                for arg,param in zip(op['args'],op['params']): args.append(v(arg)+'.clone()' if param.kind=='bytes' else v(arg))
                expression=cast(t,'_effectValue(_heap.effects.get('+java_string(op['symbol'])+').apply(java.util.List.of('+', '.join(args)+')), '+java_string(t.kind)+')')
            elif kind=='const':
                t=op['type']; typ=typename(t)
                if t.kind=='unit': fail('UNSUPPORTED_FEATURE', 'Java 0.2 constant')
                value=op['value']
                expression='new java.math.BigInteger('+java_string(str(value))+')' if t.kind=='bigint' else 'null' if t.kind in ('text','unicode','ref','array','address') else ('true' if value else 'false') if t.kind=='bool' else ('Long.MIN_VALUE' if value==-(1<<63) else str(value)+'L') if t.kind=='i64' else ('Integer.MIN_VALUE' if value==-(1<<31) else str(value))
            elif kind=='text':
                t=Type('text');typ='String'
                expression='new String(new char[]{'+', '.join('(char)'+str(x) for x in op['units'])+'})'
            elif kind=='f64': t=Type('f64');typ='F64';expression='new F64(0x'+op['bits']+'L)'
            elif kind=='f64Neg': t=Type('f64');typ='F64';expression='new F64('+v(op['value'])+'.bits() ^ Long.MIN_VALUE)'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');typ=typename(t);expression=('_f64Compare' if t.kind=='bool' else '_f64Op')+'('+v(op['left'])+', '+v(op['right'])+', '+java_string(kind)+')'
            elif kind=='bigintToIndex': t=Type('i32');typ=typename(t);expression='_bigIndex('+v(op['value'])+')'
            elif kind=='i64ToI32': t=Type('i32');typ='int';expression='(int)'+v(op['value'])
            elif kind=='i32ToI64': t=Type('i64');typ='long';expression='(long)'+v(op['value'])
            elif kind=='i32ToBigint': t=Type('bigint');typ=typename(t);expression='java.math.BigInteger.valueOf('+v(op['value'])+')'
            elif kind=='unicodeAtBig': t=Type('unicode');typ='int[]';expression='_unicodeAtBig('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='bytes': t=Type('bytes');typ='byte[]';expression='new byte[]{'+', '.join('(byte)'+str(x) for x in op['units'])+'}'
            elif kind=='bytesConcat': t=Type('bytes');typ='byte[]';expression='_bytesConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='bytesLength': t=Type('i32');typ='int';expression=v(op['text'])+'.length'
            elif kind=='bytesToUnicode': t=Type('unicode');typ='int[]';expression='_bytesUnicode('+v(op['text'])+')'
            elif kind=='unicode': t=Type('unicode');typ='int[]';expression='new int[]{'+', '.join(str(x) for x in op['points'])+'}'
            elif kind=='unicodeConcat': t=Type('unicode');typ='int[]';expression='_unicodeConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='unicodeLength': t=Type('i32');typ='int';expression=v(op['text'])+'.length'
            elif kind=='unicodeAt': t=Type('unicode');typ='int[]';expression='_unicodeAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='unicodeEquals': t=Type('bool');typ='boolean';expression='java.util.Arrays.equals('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='concat': t=Type('text');typ='String';expression='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');typ='int';expression=v(op['text'])+'.length()'
            elif kind=='charAt': t=Type('i32');typ='int';expression='(int) '+v(op['text'])+'.charAt('+v(op['index'])+')'
            elif kind=='textUnitAt': t=Type('text');typ='String';expression='String.valueOf('+v(op['text'])+'.charAt('+v(op['index'])+'))'
            elif kind=='codePointLength': t=Type('i32');typ='int';expression='_codePointLength('+v(op['text'])+')'
            elif kind=='codePointAt': t=Type('text');typ='String';expression='_codePointAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textOrElse': t=Type('text');typ='String';expression='('+v(op['text'])+' == null ? '+v(op['fallback'])+' : '+v(op['text'])+')'
            elif kind=='textEquals': t=Type('bool');typ='boolean';expression='_textEquals('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='exceptionNew': t=Type('exception');typ='PException';expression='new PException('+java_string(op['name'])+', new String[]{'+', '.join(java_string(x) for x in op['ancestors'])+'}, '+v(op['message'])+')'
            elif kind=='exceptionMessage': t=Type('unicode');typ='int[]';expression=v(op['value'])+'.message()'
            elif kind=='exceptionIs': t=Type('bool');typ='boolean';expression='_matches('+v(op['value'])+', '+java_string(op['name'])+')'
            elif kind=='dynamicBox': t=Type('dynamic');typ='Dynamic';expression='new Dynamic('+java_string(repr(scope[op['value']]))+', '+v(op['value'])+')'
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');typ='Dynamic';expression='new Dynamic('+java_string(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+',null)'
            elif kind=='jsFunctionNew':
                counter+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_functionCapture'+str(counter)+'_'+str(i);emitted.append(indent+'final '+typename(scope[key])+' '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_heap','_receiver']+['_args['+str(i)+']' for i in range(op['arity'])]+names)
                callback='(_receiver,_args) -> _f'+op['callee']+'('+args+')' if global_manifest is None else '(_receiver,_args) -> { _heap.requireCallbackGraph('+java_string(graph_id)+'); return _f'+op['callee']+'('+args+'); }'
                t=Type('dynamic');typ='Dynamic';expression='_heap.jsFunctionNew('+str(op['arity'])+', '+callback+', '+str(len(names))+')'
            elif kind=='jsSymbolNew': t=Type('dynamic');typ='Dynamic';expression='_heap.jsSymbolNew('+v(op['description'])+')'
            elif kind=='jsSymbolIterator': t=Type('dynamic');typ='Dynamic';expression='_heap.jsSymbolIterator()'
            elif kind=='jsToPropertyKeyValue': t=Type('dynamic');typ='Dynamic';expression='_heap.jsToPropertyKeyValue('+v(op['value'])+')'
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');typ=typename(t);method={'jsObjectGetSymbol':'jsObjectGetSymbol','jsObjectHasSymbol':'jsObjectHasSymbol','jsObjectHasOwnSymbol':'jsObjectHasSymbol','jsObjectDeleteSymbol':'jsObjectDeleteSymbol'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnSymbol' else ', false' if kind=='jsObjectHasSymbol' else '')+')'
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');typ=typename(t);method={'jsObjectGetProperty':'jsObjectGetProperty','jsObjectHasProperty':'jsObjectHasProperty','jsObjectHasOwnProperty':'jsObjectHasProperty','jsObjectDeleteProperty':'jsObjectDeleteProperty'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnProperty' else ', false' if kind=='jsObjectHasProperty' else '')+')'
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                emitted.append(indent+'_heap.jsObjectSetProperty('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefinePropertyData' else ', false')+');');continue
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                emitted.append(indent+'_heap.jsObjectSetSymbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefineSymbolData' else ', false')+');');continue
            elif kind in ('jsCallBuiltin','jsCall'): t=Type('dynamic');typ='Dynamic';expression='_heap.'+('jsCallBuiltin' if kind=='jsCallBuiltin' else 'jsCall')+'('+v(op['function'])+', '+v(op['receiver'])+', new Dynamic[]{'+', '.join(v(x) for x in op['args'])+'})'
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');typ='Dynamic';expression='_heap.jsObjectGetPrototype('+v(op['object'])+')'
            elif kind=='jsObjectNew': t=Type('jsobject');typ='JSObj';expression='_heap.jsObjectNew()'
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');typ=typename(t);expression='_heap.'+kind+'('+v(op['object'])+')'
            elif kind=='jsObjectSetIteratorSymbol': emitted.append(indent+'_heap.jsObjectSetIteratorSymbol('+v(op['object'])+', '+v(op['value'])+');');continue
            elif kind=='jsObjectDefineIteratorSymbol': emitted.append(indent+'_heap.jsObjectDefineIteratorSymbol('+v(op['object'])+', '+v(op['value'])+');');continue
            elif kind=='jsToObject': t=Type('jsobject');typ='JSObj';expression='_heap.jsToObject('+v(op['value'])+')'
            elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'): t=Type('dynamic');typ='Dynamic';expression='_heap.'+('jsPrimitiveGet' if kind=='jsPrimitiveGet' else 'jsPrimitiveGetReceiver')+'('+v(op['value'])+', '+v(op['key'])+')'
            elif kind=='jsPrimitiveSetReceiver': t=Type('bool');typ='boolean';expression='_heap.jsPrimitiveSetReceiver('+v(op['receiver'])+', '+v(op['key'])+', '+v(op['value'])+')'
            elif kind=='jsRequireObject': t=Type('jsobject');typ='JSObj';expression='_heap.jsRequireObject('+v(op['value'])+')'
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');typ='JSIter';expression='_heap.jsIteratorFromObject('+v(op['object'])+')'
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');typ='JSObj';expression='_heap.jsObjectDefaultPrototype()'
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');typ=typename(t);args=v(op['left'])+', '+v(op['right']) if kind=='jsStrictEqual' else v(op['value']);expression='_heap.'+{'jsTruthy':'jsTruthy','jsTypeof':'jsTypeof','jsStrictEqual':'jsStrictEqual','jsToPropertyKey':'jsToPropertyKey'}[kind]+'('+args+')'
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');typ=typename(t);method={'jsObjectGet':'jsObjectGet','jsObjectHas':'jsObjectHas','jsObjectHasOwn':'jsObjectHas','jsObjectDelete':'jsObjectDelete'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwn' else ', false' if kind=='jsObjectHas' else '')+')'
            elif kind=='jsObjectUpdateDataDescriptor': emitted.append(indent+'_heap.jsObjectUpdateDataDescriptor('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+str(op['hasValue']).lower()+', '+', '.join('null' if op[x] is None else str(op[x]).lower() for x in ('writable','enumerable','configurable'))+');');continue
            elif kind=='jsObjectDefineDataDescriptor': emitted.append(indent+'_heap.jsObjectDefineDataDescriptor('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+str(op['writable']).lower()+', '+str(op['enumerable']).lower()+', '+str(op['configurable']).lower()+');');continue
            elif kind in ('jsObjectSet','jsObjectDefineData'): emitted.append(indent+'_heap.'+kind+'('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+');');continue
            elif kind=='jsObjectPropertyIsEnumerable': t=Type('bool');typ='boolean';expression='_heap.jsObjectPropertyIsEnumerable('+v(op['object'])+', '+v(op['key'])+')'
            elif kind=='jsObjectGetPropertyReceiver': t=Type('dynamic');typ='Dynamic';expression='_heap.jsObjectGetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetPropertyReceiver': t=Type('bool');typ='boolean';expression='_heap.jsObjectSetPropertyReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectGetReceiver': t=Type('dynamic');typ='Dynamic';expression='_heap.jsObjectGetReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetReceiver': t=Type('bool');typ='boolean';expression='_heap.jsObjectSetReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind in ('jsObjectDefineReceiverAccessor','jsObjectDefineReceiverPropertyAccessor'):
                counter+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(counter)+'_'+str(i);emitted.append(indent+'final '+typename(scope[key])+' '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_receiver']+(['_value'] if op['mode']=='set' else [])+names);call='_f'+op['callee']+'(_heap, '+args+')';check='' if global_manifest is None else '_heap.requireCallbackGraph('+java_string(graph_id)+'); '
                callback=('new JSReceiverCallable((_receiver) -> { '+check+'return '+call+'; }, null, '+str(len(names))+', '+java_string(op['thisMode'])+')' if op['mode']=='get' else 'new JSReceiverCallable(null, (_receiver, _value) -> { '+check+call+'; }, '+str(len(names))+', '+java_string(op['thisMode'])+')')
                emitted.append(indent+'_heap.'+('jsObjectDefineReceiverPropertyAccessor' if kind=='jsObjectDefineReceiverPropertyAccessor' else 'jsObjectDefineReceiverAccessor')+'('+v(op['object'])+', '+v(op['key'])+', '+java_string(op['mode'])+', '+callback+');');continue
            elif kind=='jsObjectDefineForwardAccessor': emitted.append(indent+'_heap.jsObjectDefineForwardAccessor('+v(op['object'])+', '+v(op['key'])+', '+java_string(op['mode'])+', '+v(op['field'])+');');continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                counter+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(counter)+'_'+str(i);emitted.append(indent+'final '+typename(scope[key])+' '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                call='_f'+op['callee']+'(_heap, '+args+')'; check='' if global_manifest is None else '_heap.requireCallbackGraph('+java_string(graph_id)+'); ' 
                callback=('new JSCallable((_receiver) -> { '+check+'return '+call+'; }, null, '+str(len(names))+')' if op['mode']=='get' else 'new JSCallable(null, (_receiver, _value) -> { '+check+call+'; }, '+str(len(names))+')')
                method={'jsObjectDefineCallableIteratorAccessor':'jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableAccessor':'jsObjectDefineCallableAccessor','jsObjectDefineCallableSymbolAccessor':'jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor':'jsObjectDefineCallablePropertyAccessor'}[kind];key='' if kind=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+', ';emitted.append(indent+'_heap.'+method+'('+v(op['object'])+', '+key+java_string(op['mode'])+', '+callback+');');continue
            elif kind=='jsObjectSetPrototype': emitted.append(indent+'_heap.jsSetPrototype('+v(op['object'])+', '+v(op['prototype'])+');');continue
            elif kind=='jsObjectSetLiteralPrototype': emitted.append(indent+'_heap.jsSetLiteralPrototype('+v(op['object'])+', '+v(op['prototype'])+');');continue
            elif kind=='jsIteratorNewUser':
                counter+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_iteratorCapture'+str(counter)+'_'+str(i);emitted.append(indent+'final '+typename(scope[key])+' '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_receiver']+names);check='' if global_manifest is None else '_heap.requireCallbackGraph('+java_string(graph_id)+'); '; next_fn='(_receiver) -> { '+check+'return _f'+op['nextFunction']+'(_heap, '+args+'); }';close_fn='null' if op['closeFunction'] is None else '(_receiver) -> { '+check+'return _f'+op['closeFunction']+'(_heap, '+args+'); }'
                t=Type('jsiterator');typ='JSIter';expression='_heap.jsUserIteratorNew('+v(op['receiver'])+', '+next_fn+', '+close_fn+', '+str(len(names))+')'
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');typ='JSIter';expression='_heap.'+('jsObjectKeys' if kind=='jsObjectKeys' else 'jsObjectSymbolKeys')+'('+v(op['object'])+')'
            elif kind in ('jsIteratorNext','jsIteratorDone'):
                t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');typ=typename(t);expression='_heap.'+('jsIteratorNext' if kind=='jsIteratorNext' else 'jsIteratorDone')+'('+v(op['iterator'])+')'
            elif kind=='jsIteratorClose': emitted.append(indent+'_heap.jsIteratorClose('+v(op['iterator'])+');');continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)]
                allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]];source=v(op['value'])
                condition='_dynamicRefIs('+source+',new String[]{'+', '.join(java_string(x) for x in tags)+'},new String[]{'+', '.join(java_string(x) for x in allowed)+'})'
                if kind=='dynamicRefIs': t=Type('bool');typ='boolean';expression=condition
                else: t=op['type'];typ='Obj';expression='_dynamicRefUnbox('+source+',new String[]{'+', '.join(java_string(x) for x in tags)+'},new String[]{'+', '.join(java_string(x) for x in allowed)+'})'
            elif kind=='dynamicIs': t=Type('bool');typ='boolean';expression=v(op['value'])+'.tag.equals('+java_string(repr(op['type']))+')'
            elif kind=='dynamicUnbox': t=op['type'];typ=typename(t);expression=cast(t,'_dynamicUnbox('+v(op['value'])+', '+java_string(repr(t))+')')
            elif kind=='dictNew': t=Type('dict',element=op['element']);typ='Dict';expression='_heap.dictNew('+java_string(dict_kind(op['element']))+')'
            elif kind=='dictLength': t=Type('i32');typ='int';expression='_heap.dictLength('+v(op['dict'])+')'
            elif kind=='dictKeyAt': t=Type('unicode');typ='int[]';expression='_heap.dictKeyAt('+v(op['dict'])+', '+v(op['index'])+')'
            elif kind=='dictContains': t=Type('bool');typ='boolean';expression='_heap.dictContains('+v(op['dict'])+', '+v(op['key'])+')'
            elif kind=='dictGet': t=scope[op['dict']].element;typ=typename(t);expression=cast(t,'_heap.dictGet('+v(op['dict'])+', '+v(op['key'])+')')
            elif kind=='dictSet': emitted.append(indent+'_heap.dictSet('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+');');continue
            elif kind=='dictDelete': emitted.append(indent+'_heap.dictDelete('+v(op['dict'])+', '+v(op['key'])+');');continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);typ='Addr';expression='_heap.addressArray('+v(op['array'])+', '+v(op['index'])+')'
            elif kind=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);typ='Addr';expression='_heap.addressField('+v(op['object'])+', '+java_string(op['field'])+', '+java_string(t.element.kind)+')'
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);typ='Addr';expression='_heap.addressAdd('+v(op['address'])+', '+v(op['delta'])+')'
            elif kind=='addressLoad': t=scope[op['address']].element;typ=typename(t);expression=cast(t,'_heap.addressLoad('+v(op['address'])+')')
            elif kind=='addressStore': emitted.append(indent+'_heap.addressStore('+v(op['address'])+', '+v(op['value'])+');');continue
            elif kind in ('addressEq','addressLt','addressDiff'):
                t=Type('i64' if kind=='addressDiff' else 'bool');typ=typename(t);expression='_heap.address'+{'addressEq':'Equal','addressLt':'Less','addressDiff':'Diff'}[kind]+'('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='addressInvalidate': emitted.append(indent+'_heap.addressInvalidate('+v(op['base'])+');');continue
            elif kind=='arrayNew':
                t=Type('array',element=op['element']);typ='Arr';typename(op['element'])
                expression='_heap.arrayNew('+java_string(op['element'].kind)+', '+v(op['length'])+')'
            elif kind=='arrayLength': t=Type('i32');typ='int';expression='_heap.arrayLength('+v(op['array'])+')'
            elif kind=='arrayLoad':
                t=scope[op['array']].element;typ=typename(t)
                expression=cast(t,'_heap.arrayLoad('+v(op['array'])+', '+v(op['index'])+')')
            elif kind=='arrayAppend': emitted.append(indent+'_heap.arrayAppend('+v(op['array'])+', '+v(op['value'])+');');continue
            elif kind=='arrayPop': emitted.append(indent+'_heap.arrayPop('+v(op['array'])+');');continue
            elif kind=='arrayStore':
                emitted.append(indent+'_heap.arrayStore('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+');');continue
            elif kind=='alloc':
                t=Type('ref',op['class']);typ='Obj'
                keys=', '.join(java_string(k) for k in op['fields'])
                values=', '.join(v(x) for x in op['fields'].values())
                expression='_heap.allocate('+java_string(op['class'])+', new String[]{'+keys+'}, new Object[]{'+values+'})'
            elif kind=='load':
                t=classes[scope[op['object']].nominal][op['field']];typ=typename(t)
                expression=cast(t,'_heap.load('+v(op['object'])+', '+java_string(op['field'])+')')
            elif kind=='store':
                emitted.append(indent+'_heap.store('+v(op['object'])+', '+java_string(op['field'])+', '+v(op['value'])+');');continue
            elif kind=='not': t=Type('bool');typ='boolean';expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                operand=scope[op['left']];typename(operand)
                if operand.kind=='unit': fail('UNSUPPORTED_FEATURE','Java 0.2 binary operand')
                t=Type('bool') if kind in ('eq','lt') else operand;typ=typename(t)
                if operand.kind=='bigint':
                    a=v(op['left']);b=v(op['right'])
                    expression=a+'.equals('+b+')' if kind=='eq' else a+'.compareTo('+b+') < 0' if kind=='lt' else '_bigDiv('+a+', '+b+', '+java_string(kind)+')' if kind in ('floorDiv','mod') else '_big('+a+'.'+{'add':'add','sub':'subtract','mul':'multiply'}[kind]+'('+b+'))'
                else: expression=('java.util.Arrays.equals('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind in ('unicode','bytes') else ('java.util.Objects.equals('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind=='text' else v(op['left'])+' '+{'add':'+','sub':'-','mul':'*','div':'/','eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                fn=functions[op['callee']];t=fn['returns'];typename(t)
                expression='_f'+op['callee']+'(_heap'+''.join(', '+v(x) for x in op['args'])+')'
                if kind=='callUnit': emitted.append(indent+expression+';');continue
                typ=typename(t)
            else: fail('UNSUPPORTED_FEATURE','Java 0.2 operation '+kind)
            scope[op['id']]=t;emitted.append(indent+typ+' '+v(op['id'])+' = '+expression+';')
        if required and not terminal(region):
            fail('UNSUPPORTED_FEATURE','Java 0.2 explicit terminal return required')
        return emitted

    lines=['public final class Program {', '  private Program() {}',
           '  public record F64(long bits) {}',
           '  private static F64 _f64Op(F64 a,F64 b,String k) { double x=Double.longBitsToDouble(a.bits()), y=Double.longBitsToDouble(b.bits()); if(k.equals("f64Div") && y==0.0) throw new PThrow("python.ZeroDivisionError"); double z=switch(k) { case "f64Add" -> x+y; case "f64Sub" -> x-y; case "f64Mul" -> x*y; case "f64Div" -> x/y; default -> throw new IllegalArgumentException("invalid float operation"); }; return new F64(Double.doubleToRawLongBits(z)); }',
           '  private static boolean _f64Compare(F64 a,F64 b,String k) { double x=Double.longBitsToDouble(a.bits()), y=Double.longBitsToDouble(b.bits()); return switch(k) { case "f64Eq" -> x==y; case "f64Lt" -> x<y; case "f64Le" -> x<=y; case "f64Gt" -> x>y; case "f64Ge" -> x>=y; default -> throw new IllegalArgumentException("invalid float comparison"); }; }',
           '  public record Result(String kind, Object value, java.util.List<Object> events) {}',
           '  public static final class PException { private final String type; private final String[] ancestors; private final int[] message; private PException(String type,String[] ancestors,int[] message) { this.type=type; this.ancestors=ancestors.clone(); this.message=message.clone(); } public String type() { return type; } public java.util.List<String> ancestors() { return java.util.List.of(ancestors.clone()); } public int[] message() { return message.clone(); } }',
           '  private static final class PThrow extends RuntimeException { final String type; final PException payload; PThrow(String type) { this.type=type; this.payload=null; } PThrow(PException payload) { this.type=payload.type; this.payload=payload; } }',
           '  private static boolean _matches(PException thrown,String caught) { return thrown.type.equals(caught) || java.util.Arrays.asList(thrown.ancestors).contains(caught); }',
           '  private static String _exceptionType(RuntimeException e) { if (e instanceof PThrow p) return p.type; if (e instanceof ArithmeticException || e instanceof NullPointerException || e instanceof StringIndexOutOfBoundsException || e instanceof NegativeArraySizeException || e instanceof ArrayIndexOutOfBoundsException) return e.getClass().getName(); return null; }',
           '  private static boolean _matches(String thrown, String caught) { while (thrown != null) { if (thrown.equals(caught)) return true; thrown=switch (thrown) { case "javascript.TypeError" -> "javascript.Error"; case "java.lang.ArithmeticException", "java.lang.NullPointerException", "java.lang.NegativeArraySizeException" -> "java.lang.RuntimeException"; case "java.lang.ArrayIndexOutOfBoundsException", "java.lang.StringIndexOutOfBoundsException" -> "java.lang.IndexOutOfBoundsException"; case "java.lang.IndexOutOfBoundsException" -> "java.lang.RuntimeException"; case "java.lang.RuntimeException" -> "java.lang.Exception"; case "java.lang.Exception" -> "java.lang.Throwable"; default -> null; }; } return false; }',
           '  private static final class Obj { final int id; final String type; final Heap owner; final java.util.Map<String,Object> fields = new java.util.HashMap<>(); Obj(int id,String type,Heap owner) { this.id=id; this.type=type; this.owner=owner; } }',
           '  private static final class Arr { final int id; final String kind; final Heap owner; Object[] values; int size; Arr(int id, String kind, Heap owner, int n, Object value) { this.id=id; this.kind=kind; this.owner=owner; size=n; values=new Object[n]; java.util.Arrays.fill(values,value); } }',
           '  private static final class Addr { final Heap owner; final Object base; final String field, kind; final long offset; final int epoch; Addr(Heap h,Object b,String f,long o,int e,String k) { owner=h; base=b; field=f; offset=o; epoch=e; kind=k; } }',
           '  private static final class Dynamic { final String tag; final Object value; Dynamic(String tag,Object value) { this.tag=tag; this.value=value; } }',
           '  private static final class JSSymbol { final int id; final Heap owner; JSSymbol(int id,Heap owner) { this.id=id; this.owner=owner; } }',
           '  private static final class JSObj { final int id; final Heap owner; Dynamic boxed; String intrinsic; JSObj prototype; Object iteratorSymbol; final java.util.LinkedHashMap<String,Object> properties=new java.util.LinkedHashMap<>(); final java.util.LinkedHashMap<JSSymbol,Object> symbolProperties=new java.util.LinkedHashMap<>(); final java.util.List<JSSymbol> symbolOrder=new java.util.ArrayList<>(); final java.util.Set<String> nonEnumerable=new java.util.HashSet<>(); final java.util.Map<String,boolean[]> dataDescriptors=new java.util.HashMap<>(); JSObj(int id,Heap owner) { this.id=id; this.owner=owner; } }',
           '  private record JSBuiltin(String name,Heap owner) {}', '  private record JSUserFunction(Heap owner,int arity,java.util.function.BiFunction<JSObj,Dynamic[],Dynamic> function) {}', '  private static final class JSProtoAccessor {}',
           '  private static final class JSCallable { final java.util.function.Function<JSObj,Dynamic> getter; final java.util.function.BiConsumer<JSObj,Dynamic> setter; final int captures; JSCallable(java.util.function.Function<JSObj,Dynamic> g,java.util.function.BiConsumer<JSObj,Dynamic> s,int n) { getter=g; setter=s; captures=n; } }',
           '  private static final class JSReceiverCallable { final java.util.function.Function<Dynamic,Dynamic> getter; final java.util.function.BiConsumer<Dynamic,Dynamic> setter; final int captures; final String mode; JSReceiverCallable(java.util.function.Function<Dynamic,Dynamic> g,java.util.function.BiConsumer<Dynamic,Dynamic> s,int n,String m) { getter=g; setter=s; captures=n; mode=m; } }',
           '  private static final class JSAccessor { final Object getter,setter; JSAccessor(Object getter,Object setter) { this.getter=getter; this.setter=setter; } int units() { return units(getter)+units(setter); } static int units(Object x) { return x==null ? 0 : x instanceof String s ? s.length() : 1+(x instanceof JSReceiverCallable r ? r.captures : ((JSCallable)x).captures); } }',
           '  private static final class JSIter { final int id; final Heap owner; final java.util.List<String> keys; java.util.List<Dynamic> symbolKeys; JSObj receiver; java.util.function.Function<JSObj,Dynamic> next,close; int index=0; boolean done=false; JSIter(int id,Heap owner,java.util.List<String> keys) { this.id=id; this.owner=owner; this.keys=keys; } }',
           '  private static Object _dynamicUnbox(Dynamic x,String tag) { if(!x.tag.equals(tag)) throw new PThrow("python.TypeError"); return x.value; }',
           '  private static boolean _dynamicRefIs(Dynamic x,String[] tags,String[] allowed) { return x!=null && java.util.Arrays.asList(tags).contains(x.tag) && x.value instanceof Obj o && java.util.Arrays.asList(allowed).contains(o.type); }',
           '  private static Obj _dynamicRefUnbox(Dynamic x,String[] tags,String[] allowed) { if(!_dynamicRefIs(x,tags,allowed)) throw new PThrow("python.TypeError"); return (Obj)x.value; }',
           '  public static final class DynamicHandle { private final Dynamic value; private DynamicHandle(Dynamic value) { this.value=value; } public Object value() { return value.value instanceof int[] a ? a.clone() : value.value; } public String tag() { return value.tag; } }',
           '  private static Dynamic _dynamicCheck(Dynamic d) { '+''.join('if(d.tag.equals('+java_string(repr(Type(kind)))+')) return new Dynamic(d.tag,_dictionaryValue('+java_string(kind)+',d.value)); ' for kind in ('bool','i32','i64','bigint','f64','unicode'))+''.join('if(d.tag.equals('+java_string(repr(Type('ref',cid,nullable)))+') && d.value instanceof Obj o && java.util.Set.of('+', '.join(java_string(child) for child in classes if cid in classes.mro[child])+').contains(o.type)) return d; ' for cid in classes for nullable in (False,True))+'if(d.tag.equals('+java_string(repr(Type('jssymbol')))+') && d.value instanceof JSSymbol) return d; throw new IllegalArgumentException("invalid dynamic tag"); }',
           '  public static DynamicHandle dynamic(String kind,Object value) { '+''.join('if(kind.equals('+java_string(kind)+')) return new DynamicHandle(_dynamicCheck(new Dynamic('+java_string(repr(Type(kind)))+',value))); ' for kind in ('bool','i32','i64','bigint','f64','unicode'))+'throw new IllegalArgumentException("invalid dynamic kind"); }',
           '  private static final class Dict { final int id; final String kind; final java.util.Map<java.util.List<Integer>,Object> values=new java.util.LinkedHashMap<>(); Dict(int id,String kind) { this.id=id; this.kind=kind; } }',
           '  private static Object _dictionaryValue(String kind,Object value) { if(kind.equals("dynamic")) { if(value instanceof DynamicHandle h) value=h.value; if(!(value instanceof Dynamic d)) throw new IllegalArgumentException("invalid dynamic value"); return _dynamicCheck(d); } if(kind.equals("bool")) { if(!(value instanceof Boolean)) throw new IllegalArgumentException("invalid dictionary value"); } else if(kind.equals("i32")) { if(!(value instanceof Integer)) throw new IllegalArgumentException("invalid dictionary value"); } else if(kind.equals("i64")) { if(!(value instanceof Long)) throw new IllegalArgumentException("invalid dictionary value"); } else if(kind.equals("bigint")) { if(!(value instanceof java.math.BigInteger b)) throw new IllegalArgumentException("invalid dictionary value"); return _big(b); } else if(kind.equals("f64")) { if(!(value instanceof F64)) throw new IllegalArgumentException("invalid dictionary value"); } else if(kind.equals("unicode") || kind.equals("unicode?")) { if(value==null && kind.equals("unicode?")) return null; if(!(value instanceof int[] a) || a.length>1000000) throw new IllegalArgumentException("invalid dictionary value"); for(int x:a) if(x<0 || x>1114111) throw new IllegalArgumentException("invalid dictionary value"); return a.clone(); } return value; }',
           '  private static final class Heap {',
           '    int jsIteratorUnits=0, jsAccessorUnits=0, jsFunctionUnits=0; JSObj jsDefaultPrototype=null;',
           '    final java.util.Map<String,JSObj> jsPrimitivePrototypes=new java.util.HashMap<>(); boolean jsVisible(JSObj o) { if(o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype property"); return true; } void jsRejectWrapperMutation(JSObj o) { if(o.boxed!=null || o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor"); }',
           '    boolean jsVisibleKey(JSObj o,String key) { if(o.intrinsic!=null && !o.properties.containsKey(key)) { String names=switch(o.intrinsic) { '+''.join('case "'+k+'" -> '+java_string(' '+ ' '.join(v)+' ')+'; ' for k,v in PRIMITIVE_PROTOTYPE_NAMES.items())+'default -> throw new IllegalStateException("UNSUPPORTED_FEATURE: unknown primitive prototype"); }; if(names.contains(" "+key+" ")) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor"); } return true; } boolean jsWrapperFixed(JSObj o,String key) { if(o.boxed==null || !jsKind(o.boxed).equals("text")) return false; if(key.equals("length")) return true; if(key.length()==0 || key.length()>7 || key.length()>1 && key.charAt(0)==48) return false; int index=0; for(int i=0;i<key.length();i++) { char c=key.charAt(i); if(c<48 || c>57) return false; index=index*10+c-48; } return index<((String)o.boxed.value).length(); } void jsCheckWrapperKey(JSObj o,String key) { if(o.intrinsic!=null || jsWrapperFixed(o,key)) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor"); }',
           '    int jsSymbolUnits=0; JSSymbol jsIteratorSymbol; Dynamic jsSymbolNew(Dynamic description) { String kind=jsKind(description); if(kind.equals("jssymbol")) throw new PThrow("javascript.TypeError"); String desc=kind.equals("jsundefined") ? null : jsToPropertyKey(description); int units=desc==null ? 0 : desc.length(); if((long)jsSymbolUnits+units>1000000 || sequence>=10000) throw new IllegalStateException("RESOURCE_LIMIT"); JSSymbol symbol=new JSSymbol(++sequence,this); jsSymbolUnits+=units; log("js_symbol_new",symbol.id); return new Dynamic('+java_string(repr(Type('jssymbol')))+',symbol); } Dynamic jsSymbolIterator() { if(jsIteratorSymbol==null) jsIteratorSymbol=(JSSymbol)jsSymbolNew(new Dynamic('+java_string(repr(Type('text')))+',"Symbol.iterator")).value; return new Dynamic('+java_string(repr(Type('jssymbol')))+',jsIteratorSymbol); } Dynamic jsToPropertyKeyValue(Dynamic value) { return jsKind(value).equals("jssymbol") ? value : new Dynamic('+java_string(repr(Type('text')))+',jsToPropertyKey(value)); } JSSymbol jsSymbolKey(Dynamic key) { if(!jsKind(key).equals("jssymbol")) throw new IllegalArgumentException("invalid symbol key"); return (JSSymbol)key.value; }',
           '    Dynamic jsObjectGetSymbol(JSObj o,Dynamic key) { JSSymbol symbol=jsSymbolKey(key); if(symbol==jsIteratorSymbol) return jsObjectGetIteratorSymbol(o); jsObjectCheck(o); for(JSObj x=o;x!=null;x=x.prototype) { if(x.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); Object p=x.symbolProperties.get(symbol); if(p!=null) { log("js_symbol_get",o.id,symbol.id); if(p instanceof JSAccessor a) return a.getter==null ? new Dynamic('+java_string(repr(Type('jsundefined')))+',null) : jsReceiverGet(a.getter,new Dynamic('+java_string(repr(Type('jsobject')))+',o)); return (Dynamic)p; } } log("js_symbol_get",o.id,symbol.id); return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); } boolean jsObjectHasSymbol(JSObj o,Dynamic key,boolean own) { JSSymbol symbol=jsSymbolKey(key); if(symbol==jsIteratorSymbol) return own ? jsObjectHasOwnIteratorSymbol(o) : jsObjectHasIteratorSymbol(o); jsObjectCheck(o); boolean found=false; for(JSObj x=o;x!=null;x=own ? null : x.prototype) { if(x.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); if(x.symbolProperties.containsKey(symbol)) { found=true; break; } } log("js_symbol_has",o.id,symbol.id,own); return found; }',
           '    void jsObjectSetSymbol(JSObj o,Dynamic key,Dynamic value,boolean define) { JSSymbol symbol=jsSymbolKey(key); if(symbol==jsIteratorSymbol) { if(define) jsObjectDefineIteratorSymbol(o,value); else jsObjectSetIteratorSymbol(o,value); return; } jsObjectCheck(o); jsRejectWrapperMutation(o); if(!define) for(JSObj x=o;x!=null;x=x.prototype) { if(x.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); Object p=x.symbolProperties.get(symbol); if(p instanceof JSAccessor a) { log("js_symbol_set",o.id,symbol.id); if(a.setter!=null) jsReceiverSet(a.setter,new Dynamic('+java_string(repr(Type('jsobject')))+',o),value); return; } if(p!=null) break; } Object old=o.symbolProperties.get(symbol); boolean fresh=old==null; if(fresh && (o.properties.size()+o.symbolProperties.size()+(o.iteratorSymbol==null?0:1)>=1000000 || keyUnits+1L>1000000)) throw new IllegalStateException("RESOURCE_LIMIT"); log(define?"js_symbol_define":"js_symbol_set",o.id,symbol.id); o.symbolProperties.put(symbol,value); if(fresh) { keyUnits++; o.symbolOrder.add(symbol); } else if(old instanceof JSAccessor a) jsAccessorUnits-=a.units(); } boolean jsObjectDeleteSymbol(JSObj o,Dynamic key) { JSSymbol symbol=jsSymbolKey(key); if(symbol==jsIteratorSymbol) return jsObjectDeleteIteratorSymbol(o); jsObjectCheck(o); jsRejectWrapperMutation(o); log("js_symbol_delete",o.id,symbol.id); Object old=o.symbolProperties.remove(symbol); if(old!=null) { o.symbolOrder.remove(symbol); keyUnits--; if(old instanceof JSAccessor a) jsAccessorUnits-=a.units(); } return true; }',
           '    void jsObjectDefineCallableSymbolAccessor(JSObj o,Dynamic key,String mode,JSCallable callback) { JSSymbol symbol=jsSymbolKey(key); if(symbol==jsIteratorSymbol) { jsObjectDefineCallableIteratorAccessor(o,mode,callback); return; } jsObjectCheck(o); jsRejectWrapperMutation(o); Object old=o.symbolProperties.get(symbol); boolean fresh=old==null; if(fresh && (o.properties.size()+o.symbolProperties.size()+(o.iteratorSymbol==null?0:1)>=1000000 || keyUnits+1L>1000000)) throw new IllegalStateException("RESOURCE_LIMIT"); JSAccessor prior=old instanceof JSAccessor a ? a : new JSAccessor(null,null), next=new JSAccessor(mode.equals("get")?callback:prior.getter,mode.equals("set")?callback:prior.setter); if((long)jsAccessorUnits-prior.units()+next.units()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); log("js_symbol_accessor",o.id,symbol.id,mode); o.symbolProperties.put(symbol,next); if(fresh) { keyUnits++; o.symbolOrder.add(symbol); } jsAccessorUnits+=next.units()-prior.units(); }',
           '    Dynamic jsObjectGetProperty(JSObj o,Dynamic key) { String k=jsKind(key); if(k.equals("jssymbol")) return jsObjectGetSymbol(o,key); if(k.equals("text")) return jsObjectGet(o,(String)key.value); throw new IllegalArgumentException("invalid property key"); } boolean jsObjectHasProperty(JSObj o,Dynamic key,boolean own) { String k=jsKind(key); if(k.equals("jssymbol")) return jsObjectHasSymbol(o,key,own); if(k.equals("text")) return jsObjectHas(o,(String)key.value,own); throw new IllegalArgumentException("invalid property key"); } void jsObjectSetProperty(JSObj o,Dynamic key,Dynamic value,boolean define) { String k=jsKind(key); if(k.equals("jssymbol")) jsObjectSetSymbol(o,key,value,define); else if(k.equals("text")) { if(define) jsObjectDefineData(o,(String)key.value,value); else jsObjectSet(o,(String)key.value,value); } else throw new IllegalArgumentException("invalid property key"); } boolean jsObjectDeleteProperty(JSObj o,Dynamic key) { String k=jsKind(key); if(k.equals("jssymbol")) return jsObjectDeleteSymbol(o,key); if(k.equals("text")) return jsObjectDelete(o,(String)key.value); throw new IllegalArgumentException("invalid property key"); } void jsObjectDefineCallablePropertyAccessor(JSObj o,Dynamic key,String mode,JSCallable callback) { String k=jsKind(key); if(k.equals("jssymbol")) jsObjectDefineCallableSymbolAccessor(o,key,mode,callback); else if(k.equals("text")) jsObjectDefineCallableAccessor(o,(String)key.value,mode,callback); else throw new IllegalArgumentException("invalid property key"); }',
           '    JSObj jsPrimitivePrototype(String category) { JSObj proto=jsPrimitivePrototypes.get(category); if(proto==null) { JSObj root=jsObjectDefaultPrototype(); if(keyUnits+15>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); proto=jsObjectNew(); proto.prototype=root; proto.intrinsic=category; for(String method:new String[]{"toString","valueOf"}) { proto.properties.put(method,new JSBuiltin(category+"#"+method,this)); proto.nonEnumerable.add(method); } keyUnits+=15; jsPrimitivePrototypes.put(category,proto); } return proto; } Dynamic jsPrimitiveGetReceiver(Dynamic value,String key) { String kind=jsKind(value); if(kind.equals("jsobject")) return jsObjectGet((JSObj)value.value,key); if(kind.equals("jsnull") || kind.equals("jsundefined")) throw new PThrow("javascript.TypeError"); String category=switch(kind) { case "text" -> "String"; case "bool" -> "Boolean"; case "i32","f64" -> "Number"; case "bigint" -> "BigInt"; default -> throw new IllegalStateException("UNSUPPORTED_FEATURE: primitive prototype"); }; if(kind.equals("text")) { String str=(String)value.value; if(key.equals("length")) return new Dynamic('+java_string(repr(Type('i32')))+',str.length()); if(key.length()>0 && key.length()<=7 && (key.length()==1 || key.charAt(0)!=48) && key.chars().allMatch(c->c>=48 && c<=57)) { int index=Integer.parseInt(key); if(index<str.length()) return new Dynamic('+java_string(repr(Type('text')))+',String.valueOf(str.charAt(index))); } } return jsObjectGetReceiver(jsPrimitivePrototype(category),key,value); }',
           '    boolean jsPrimitiveSetReceiver(Dynamic receiver,String key,Dynamic value) { String kind=jsKind(receiver); jsKind(value); if(kind.equals("jsobject")) return jsObjectSetReceiver((JSObj)receiver.value,key,value,receiver); if(kind.equals("jsnull") || kind.equals("jsundefined")) throw new PThrow("javascript.TypeError"); String category=switch(kind) { case "text" -> "String"; case "bool" -> "Boolean"; case "i32","f64" -> "Number"; case "bigint" -> "BigInt"; default -> throw new IllegalStateException("UNSUPPORTED_FEATURE: primitive prototype"); }; if(kind.equals("text")) { String str=(String)receiver.value; if(key.equals("length")) return false; if(key.length()>0 && key.length()<=7 && (key.length()==1 || key.charAt(0)!=48) && key.chars().allMatch(c->c>=48 && c<=57) && Integer.parseInt(key)<str.length()) return false; } return jsObjectSetReceiver(jsPrimitivePrototype(category),key,value,receiver); }',
           '    JSObj jsToObject(Dynamic value) { String kind=jsKind(value); if(kind.equals("jsobject")) return (JSObj)value.value; if(kind.equals("jsnull") || kind.equals("jsundefined")) throw new PThrow("javascript.TypeError"); String category=switch(kind) { case "text" -> "String"; case "bool" -> "Boolean"; case "i32","f64" -> "Number"; case "bigint" -> "BigInt"; default -> throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive wrapper type"); }; long units=0; String str=kind.equals("text") ? (String)value.value : null; if(str!=null) { if(str.length()+1L>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); for(int i=0;i<str.length();i++) units+=Integer.toString(i).length(); if(keyUnits+units+6>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); } JSObj proto=jsPrimitivePrototype(category); if(str!=null && keyUnits+units+6>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); JSObj object=jsObjectNew(); object.prototype=proto; object.boxed=value; if(str!=null) { object.properties.put("length",new Dynamic('+java_string(repr(Type('i32')))+',str.length())); object.nonEnumerable.add("length"); for(int i=0;i<str.length();i++) object.properties.put(Integer.toString(i),new Dynamic('+java_string(repr(Type('text')))+',String.valueOf(str.charAt(i)))); keyUnits+=units+6; } return object; }',
           '    String jsKind(Dynamic d) { if(d==null) throw new IllegalArgumentException("invalid JavaScript value"); '+''.join('if(d.tag.equals('+java_string(repr(Type(kind)))+')) '+(' { if(!(d.value instanceof JSObj o) || o.owner!=this) throw new IllegalArgumentException("foreign object"); return '+java_string(kind)+'; }' if kind=='jsobject' else 'return '+java_string(kind)+'; ') for kind in ('jsundefined','jsnull','jsobject','bool','i32','f64','bigint','text'))+'if(d.tag.equals('+java_string(repr(Type('jssymbol')))+')) { if(d.value instanceof JSSymbol symbol && symbol.owner==this) return "jssymbol"; throw new IllegalArgumentException("foreign symbol"); } if(d.tag.equals('+java_string(repr(Type('jsfunction')))+')) { if(d.value instanceof JSBuiltin f && f.owner()==this || d.value instanceof JSUserFunction g && g.owner()==this) return "jsfunction"; throw new IllegalArgumentException("foreign function"); } throw new IllegalArgumentException("unsupported JavaScript value"); }',
           '    boolean jsTruthy(Dynamic d) { String k=jsKind(d); switch(k) { case "jsundefined": case "jsnull": return false; case "jsobject": case "jsfunction": case "jssymbol": return true; case "bool": return (Boolean)d.value; case "text": return !((String)d.value).isEmpty(); case "i32": return (Integer)d.value!=0; case "bigint": return ((java.math.BigInteger)d.value).signum()!=0; case "f64": double x=Double.longBitsToDouble(((F64)d.value).bits()); return x!=0 && !Double.isNaN(x); default: throw new IllegalArgumentException(); } }',
           '    String jsTypeof(Dynamic d) { return switch(jsKind(d)) { case "jsundefined" -> "undefined"; case "jsnull", "jsobject" -> "object"; case "jsfunction" -> "function"; case "jssymbol" -> "symbol"; case "bool" -> "boolean"; case "i32", "f64" -> "number"; case "bigint" -> "bigint"; case "text" -> "string"; default -> throw new IllegalArgumentException(); }; }',
           '    String jsToPropertyKey(Dynamic d) { return switch(jsKind(d)) { case "jsundefined" -> "undefined"; case "jsnull" -> "null"; case "bool", "i32", "bigint", "text" -> d.value.toString(); default -> throw new IllegalArgumentException("unsupported property key conversion"); }; }',
           '    boolean jsStrictEqual(Dynamic a,Dynamic b) { String ak=jsKind(a),bk=jsKind(b); if((ak.equals("i32") || ak.equals("f64")) && (bk.equals("i32") || bk.equals("f64"))) { double x=ak.equals("i32")?(Integer)a.value:Double.longBitsToDouble(((F64)a.value).bits()); double y=bk.equals("i32")?(Integer)b.value:Double.longBitsToDouble(((F64)b.value).bits()); return x==y; } if(!ak.equals(bk)) return false; if(ak.equals("jsundefined") || ak.equals("jsnull")) return true; return (ak.equals("jsobject") || ak.equals("jsfunction") || ak.equals("jssymbol")) ? a.value==b.value : java.util.Objects.equals(a.value,b.value); }',
           '    Dynamic jsFunctionNew(int arity,java.util.function.BiFunction<JSObj,Dynamic[],Dynamic> function,int captures) { if(sequence>=10000 || (long)jsFunctionUnits+1+captures>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); int id=++sequence; JSUserFunction f=new JSUserFunction(this,arity,function); jsFunctionUnits+=1+captures; log("js_function_new",id); return new Dynamic('+java_string(repr(Type('jsfunction')))+',f); }',
           '    Dynamic jsCall(Dynamic fn,Dynamic receiver,Dynamic[] args) { String kind=jsKind(fn); if(!kind.equals("jsfunction")) throw new PThrow("javascript.TypeError"); if(fn.value instanceof JSBuiltin) return jsCallBuiltin(fn,receiver,args); JSUserFunction f=(JSUserFunction)fn.value; if(!jsKind(receiver).equals("jsobject")) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript user function receiver"); Dynamic[] passed=new Dynamic[f.arity()]; for(int i=0;i<passed.length;i++) passed[i]=i<args.length ? args[i] : new Dynamic('+java_string(repr(Type('jsundefined')))+',null); return f.function().apply((JSObj)receiver.value,passed); }',
           '    Dynamic jsCallBuiltin(Dynamic fn,Dynamic receiver,Dynamic[] args) { String fk=jsKind(fn),rk=jsKind(receiver); if(!fk.equals("jsfunction")) throw new PThrow("javascript.TypeError"); if(!(fn.value instanceof JSBuiltin)) throw new IllegalStateException("UNSUPPORTED_FEATURE: builtin call target"); String name=((JSBuiltin)fn.value).name(); Dynamic arg=args.length==0 ? new Dynamic('+java_string(repr(Type('jsundefined')))+',null) : args[0]; if(name.contains("#")) { String[] parts=name.split("#",2); String category=parts[0],method=parts[1]; Dynamic actual=receiver; String kind=rk; if(rk.equals("jsobject")) { JSObj o=(JSObj)receiver.value; if(o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver"); if(o.boxed==null) throw new PThrow("javascript.TypeError"); actual=o.boxed; kind=jsKind(actual); } boolean matches=switch(category) { case "String" -> kind.equals("text"); case "Boolean" -> kind.equals("bool"); case "Number" -> kind.equals("i32") || kind.equals("f64"); case "BigInt" -> kind.equals("bigint"); default -> false; }; if(!matches) throw new PThrow("javascript.TypeError"); if(method.equals("valueOf")) return actual; if(!method.equals("toString")) throw new IllegalStateException("UNSUPPORTED_FEATURE"); if((category.equals("Number") || category.equals("BigInt")) && args.length>0) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript numeric toString radix"); if(kind.equals("text")) return actual; if(kind.equals("f64")) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript Number toString f64"); return new Dynamic('+java_string(repr(Type('text')))+',String.valueOf(actual.value)); } if(name.equals("isPrototypeOf")) { String ak=jsKind(arg); if(!ak.equals("jsobject")) return new Dynamic('+java_string(repr(Type('bool')))+',false); if(rk.equals("jsnull") || rk.equals("jsundefined")) throw new PThrow("javascript.TypeError"); if(!rk.equals("jsobject")) throw new IllegalStateException("UNSUPPORTED_FEATURE: primitive receiver boxing"); for(JSObj x=((JSObj)arg.value).prototype;x!=null;x=x.prototype) if(x==receiver.value) return new Dynamic('+java_string(repr(Type('bool')))+',true); return new Dynamic('+java_string(repr(Type('bool')))+',false); } if(name.equals("toString")) { if(rk.equals("jssymbol")) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript symbol builtin receiver"); String label=switch(rk) { case "jsnull" -> "Null"; case "jsundefined" -> "Undefined"; case "jsobject" -> "Object"; case "jsfunction" -> "Function"; case "bool" -> "Boolean"; case "i32","f64" -> "Number"; case "bigint" -> "BigInt"; case "text" -> "String"; default -> throw new IllegalArgumentException(); }; return new Dynamic('+java_string(repr(Type('text')))+',"[object "+label+"]"); } if(rk.equals("jsnull") || rk.equals("jsundefined")) throw new PThrow("javascript.TypeError"); if(!rk.equals("jsobject")) throw new IllegalStateException("UNSUPPORTED_FEATURE: primitive receiver boxing"); if(name.equals("valueOf")) return receiver; if(name.equals("hasOwnProperty") || name.equals("propertyIsEnumerable")) { String key=jsToPropertyKey(arg); JSObj o=(JSObj)receiver.value; log("js_property_has",o.id,key); return new Dynamic('+java_string(repr(Type('bool')))+',o.properties.containsKey(key) && (name.equals("hasOwnProperty") || !o.nonEnumerable.contains(key))); } throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript builtin function call"); }',
           '    JSObj jsObjectNew() { if(sequence>=10000) throw new IllegalStateException("RESOURCE_LIMIT"); JSObj o=new JSObj(++sequence,this); log("js_object_new",o.id); return o; }',
           '    JSObj jsObjectDefaultPrototype() { if(jsDefaultPrototype!=null) return jsDefaultPrototype; String[] names={"constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"}; int units=0; for(String name:names) units+=name.length(); if((long)keyUnits+units>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); JSObj o=jsObjectNew(); for(String name:names) { o.properties.put(name,name.equals("__proto__") ? new JSProtoAccessor() : new JSBuiltin(name,this)); o.nonEnumerable.add(name); } keyUnits+=units; jsDefaultPrototype=o; return o; }',
           '    void jsSetLiteralPrototype(JSObj o,Dynamic value) { jsObjectCheck(o); String kind=jsKind(value); if(kind.equals("jsobject") || kind.equals("jsnull")) jsSetPrototype(o,value); }',
           '    void jsObjectCheck(JSObj o) { if(o==null || o.owner!=this) throw new IllegalArgumentException("invalid JavaScript object"); }',
           '    void jsSetPrototype(JSObj o,Dynamic v) { jsObjectCheck(o); String kind=jsKind(v); JSObj p=kind.equals("jsnull") ? null : kind.equals("jsobject") ? (JSObj)v.value : null; if(p==null && !kind.equals("jsnull")) throw new PThrow("javascript.TypeError"); if(o==jsDefaultPrototype && p!=o.prototype) throw new PThrow("javascript.TypeError"); for(JSObj x=p;x!=null;x=x.prototype) if(x==o) throw new PThrow("javascript.TypeError"); log("js_prototype_set",o.id); o.prototype=p; }',
           '    Dynamic jsObjectGet(JSObj o,String key) { return jsObjectGet(o,key,0); }',
           '    Dynamic jsObjectGet(JSObj o,String key,int depth) { if(depth>128) throw new IllegalStateException("RESOURCE_LIMIT"); jsObjectCheck(o); for(JSObj x=o;x!=null;x=x.prototype) if(x.properties.containsKey(key)) { log("js_property_get",o.id,key); Object p=x.properties.get(key); if(p instanceof JSBuiltin) return new Dynamic('+java_string(repr(Type('jsfunction')))+',p); if(p instanceof JSProtoAccessor) return o.prototype==null ? new Dynamic('+java_string(repr(Type('jsnull')))+',null) : new Dynamic('+java_string(repr(Type('jsobject')))+',o.prototype); if(p instanceof JSAccessor a) return a.getter==null ? new Dynamic('+java_string(repr(Type('jsundefined')))+',null) : a.getter instanceof String field ? jsObjectGet(o,field,depth+1) : jsReceiverGet(a.getter,new Dynamic('+java_string(repr(Type('jsobject')))+',o)); return (Dynamic)p; } log("js_property_get",o.id,key); return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); }',
           '    boolean jsObjectHas(JSObj o,String key,boolean own) { jsObjectCheck(o); boolean found=false; for(JSObj x=o;x!=null;x=own ? null : x.prototype) if(x.properties.containsKey(key)) { found=true; break; } log("js_property_has",o.id,key); return found; }',
           '    void jsPropertyLimit(JSObj o,String key) { if(!o.properties.containsKey(key) && (o.properties.size()+o.symbolProperties.size()+(o.iteratorSymbol!=null?1:0)>=1000000 || (long)keyUnits+key.length()>1000000)) throw new IllegalStateException("RESOURCE_LIMIT"); }',
           '    void jsObjectUpdateDataDescriptor(JSObj o,String key,Dynamic value,boolean hasValue,Boolean writable,Boolean enumerable,Boolean configurable) { jsObjectCheck(o); jsCheckWrapperKey(o,key); jsKind(value); Object old=o.properties.get(key); boolean fresh=old==null; if(old instanceof JSBuiltin || old instanceof JSProtoAccessor) throw new IllegalStateException("UNSUPPORTED_FEATURE: intrinsic descriptor update"); boolean[] attrs=fresh ? new boolean[]{false,false,false} : o.dataDescriptors.getOrDefault(key,new boolean[]{true,!o.nonEnumerable.contains(key),true}); Dynamic current=old instanceof Dynamic d ? d : new Dynamic('+java_string(repr(Type('jsundefined')))+',null); jsObjectDefineDataDescriptor(o,key,hasValue?value:current,writable==null ? (old instanceof Dynamic && attrs[0]) : writable,enumerable==null ? attrs[1] : enumerable,configurable==null ? attrs[2] : configurable); }',
           '    boolean jsSameValue(Dynamic a,Dynamic b) { String ak=jsKind(a),bk=jsKind(b); if((ak.equals("i32") || ak.equals("f64")) && (bk.equals("i32") || bk.equals("f64"))) { double x=ak.equals("i32")?(Integer)a.value:Double.longBitsToDouble(((F64)a.value).bits()); double y=bk.equals("i32")?(Integer)b.value:Double.longBitsToDouble(((F64)b.value).bits()); return Double.isNaN(x) && Double.isNaN(y) || Double.doubleToRawLongBits(x)==Double.doubleToRawLongBits(y); } return jsStrictEqual(a,b); }',
           '    void jsRequireReconfigurable(JSObj o,String key) { boolean[] a=o.dataDescriptors.get(key); if(a!=null && !a[2]) throw new PThrow("javascript.TypeError"); }',
           '    void jsObjectDefineDataDescriptor(JSObj o,String key,Dynamic value,boolean writable,boolean enumerable,boolean configurable) { jsObjectCheck(o); jsCheckWrapperKey(o,key); jsKind(value); Object old=o.properties.get(key); boolean fresh=old==null; if(old instanceof JSBuiltin || old instanceof JSProtoAccessor) throw new IllegalStateException("UNSUPPORTED_FEATURE: intrinsic descriptor update"); boolean[] attrs=o.dataDescriptors.get(key); if(attrs==null) attrs=new boolean[]{true,!o.nonEnumerable.contains(key),true}; if(!fresh && !attrs[2]) { if(configurable || enumerable!=attrs[1] || old instanceof JSAccessor) throw new PThrow("javascript.TypeError"); if(!attrs[0] && (writable || !jsSameValue((Dynamic)old,value))) throw new PThrow("javascript.TypeError"); } jsPropertyLimit(o,key); log("js_property_define",o.id,key); o.properties.put(key,value); o.dataDescriptors.put(key,new boolean[]{writable,enumerable,configurable}); if(enumerable) o.nonEnumerable.remove(key); else o.nonEnumerable.add(key); if(fresh) keyUnits+=key.length(); else if(old instanceof JSAccessor a) jsAccessorUnits-=a.units(); }',
           '    void jsObjectSet(JSObj o,String key,Dynamic value) { jsObjectSet(o,key,value,0); }',
           '    void jsObjectSet(JSObj o,String key,Dynamic value,int depth) { if(depth>128) throw new IllegalStateException("RESOURCE_LIMIT"); jsObjectCheck(o); for(JSObj x=o;x!=null;x=x.prototype) if(x.properties.containsKey(key)) { Object p=x.properties.get(key); if(p instanceof JSProtoAccessor) { log("js_property_set",o.id,key); String k=jsKind(value); if(k.equals("jsobject") || k.equals("jsnull")) jsSetPrototype(o,value); return; } if(p instanceof JSAccessor a) { log("js_property_set",o.id,key); if(a.setter instanceof String field) jsObjectSet(o,field,value,depth+1); else if(a.setter!=null) jsReceiverSet(a.setter,new Dynamic('+java_string(repr(Type('jsobject')))+',o),value); return; } boolean[] attrs=x.dataDescriptors.get(key); if(attrs!=null && !attrs[0]) return; break; } jsPropertyLimit(o,key); boolean fresh=!o.properties.containsKey(key); log("js_property_set",o.id,key); o.properties.put(key,value); if(fresh) keyUnits+=key.length(); }',
           '    void jsObjectDefineData(JSObj o,String key,Dynamic value) { jsObjectCheck(o); jsRequireReconfigurable(o,key); jsPropertyLimit(o,key); Object old=o.properties.get(key); boolean fresh=!o.properties.containsKey(key); log("js_property_define",o.id,key); o.dataDescriptors.remove(key); o.properties.put(key,value); o.nonEnumerable.remove(key); if(fresh) keyUnits+=key.length(); else if(old instanceof JSAccessor a) jsAccessorUnits-=a.units(); }',
           '    void jsObjectDefineForwardAccessor(JSObj o,String key,String mode,String field) { jsObjectCheck(o); jsRequireReconfigurable(o,key); jsPropertyLimit(o,key); Object old=o.properties.get(key); boolean fresh=!o.properties.containsKey(key); JSAccessor a=old instanceof JSAccessor prior ? prior : new JSAccessor(null,null); JSAccessor next=new JSAccessor(mode.equals("get")?field:a.getter,mode.equals("set")?field:a.setter); if((long)jsAccessorUnits-a.units()+next.units()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); log("js_accessor_define",o.id,key,mode); o.dataDescriptors.remove(key); o.properties.put(key,next); o.nonEnumerable.remove(key); jsAccessorUnits+=next.units()-a.units(); if(fresh) keyUnits+=key.length(); }',
           '    boolean jsObjectPropertyIsEnumerable(JSObj o,Dynamic key) { jsObjectCheck(o); String kind=jsKind(key); boolean result; if(kind.equals("text")) { String k=(String)key.value; jsVisibleKey(o,k); result=o.properties.containsKey(k) && !o.nonEnumerable.contains(k); } else { JSSymbol symbol=jsSymbolKey(key); if(o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); result=symbol==jsIteratorSymbol ? o.iteratorSymbol!=null : o.symbolProperties.containsKey(symbol); } log("js_property_enumerable",o.id); return result; }',
           '    void jsObjectDefineReceiverPropertyAccessor(JSObj o,Dynamic key,String mode,JSReceiverCallable callback) { String kk=jsKind(key); if(kk.equals("text")) { jsObjectDefineReceiverAccessor(o,(String)key.value,mode,callback); return; } JSSymbol symbol=jsSymbolKey(key); jsObjectCheck(o); jsRejectWrapperMutation(o); boolean iterator=symbol==jsIteratorSymbol; Object old=iterator ? o.iteratorSymbol : o.symbolProperties.get(symbol); boolean fresh=old==null; if(fresh && (o.properties.size()+o.symbolProperties.size()+(o.iteratorSymbol==null?0:1)>=1000000 || keyUnits+1L>1000000)) throw new IllegalStateException("RESOURCE_LIMIT"); JSAccessor prior=old instanceof JSAccessor a ? a : new JSAccessor(null,null); JSAccessor next=new JSAccessor(mode.equals("get")?callback:prior.getter,mode.equals("set")?callback:prior.setter); if((long)jsAccessorUnits-prior.units()+next.units()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); log(iterator?"js_iterator_symbol_accessor":"js_symbol_accessor",o.id,symbol.id,mode); if(iterator) o.iteratorSymbol=next; else o.symbolProperties.put(symbol,next); if(fresh) { keyUnits++; o.symbolOrder.add(iterator?null:symbol); } jsAccessorUnits+=next.units()-prior.units(); }',
           '    Dynamic jsObjectGetPropertyReceiver(JSObj o,Dynamic key,Dynamic receiver) { String kk=jsKind(key); if(kk.equals("text")) return jsObjectGetReceiver(o,(String)key.value,receiver); JSSymbol symbol=jsSymbolKey(key); jsObjectCheck(o); jsKind(receiver); for(JSObj x=o;x!=null;x=x.prototype) { if(x.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); Object p=symbol==jsIteratorSymbol ? x.iteratorSymbol : x.symbolProperties.get(symbol); if(p==null) continue; log("js_symbol_get",o.id,symbol.id); if(p instanceof JSAccessor a) return a.getter==null ? new Dynamic('+java_string(repr(Type('jsundefined')))+',null) : jsReceiverGet(a.getter,receiver); return (Dynamic)p; } log("js_symbol_get",o.id,symbol.id); return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); }',
           '    boolean jsObjectSetPropertyReceiver(JSObj o,Dynamic key,Dynamic value,Dynamic receiver) { String kk=jsKind(key); if(kk.equals("text")) return jsObjectSetReceiver(o,(String)key.value,value,receiver); JSSymbol symbol=jsSymbolKey(key); jsObjectCheck(o); String kind=jsKind(receiver); jsKind(value); for(JSObj x=o;x!=null;x=x.prototype) { if(x.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); Object p=symbol==jsIteratorSymbol ? x.iteratorSymbol : x.symbolProperties.get(symbol); if(p==null) continue; if(p instanceof JSAccessor a) { log("js_symbol_set",o.id,symbol.id); if(a.setter==null) return false; jsReceiverSet(a.setter,receiver,value); return true; } break; } if(!kind.equals("jsobject")) return false; JSObj target=(JSObj)receiver.value; Object prior=symbol==jsIteratorSymbol ? target.iteratorSymbol : target.symbolProperties.get(symbol); if(prior instanceof JSAccessor) return false; jsObjectSetSymbol(target,key,value,true); return true; }',
           '    Dynamic jsReceiverThis(JSReceiverCallable call,Dynamic receiver) { String kind=jsKind(receiver); if(call.mode.equals("sloppy") && !kind.equals("jsobject")) { if(kind.equals("jsnull") || kind.equals("jsundefined")) throw new IllegalStateException("UNSUPPORTED_FEATURE: sloppy global this"); return new Dynamic('+java_string(repr(Type('jsobject')))+',jsToObject(receiver)); } return receiver; } Dynamic jsReceiverGet(Object target,Dynamic receiver) { if(target instanceof JSReceiverCallable c) return c.getter.apply(jsReceiverThis(c,receiver)); if(!jsKind(receiver).equals("jsobject")) throw new IllegalStateException("UNSUPPORTED_FEATURE: legacy primitive receiver"); return ((JSCallable)target).getter.apply((JSObj)receiver.value); } void jsReceiverSet(Object target,Dynamic receiver,Dynamic value) { if(target instanceof JSReceiverCallable c) { c.setter.accept(jsReceiverThis(c,receiver),value); return; } if(!jsKind(receiver).equals("jsobject")) throw new IllegalStateException("UNSUPPORTED_FEATURE: legacy primitive receiver"); ((JSCallable)target).setter.accept((JSObj)receiver.value,value); } void jsObjectDefineReceiverAccessor(JSObj o,String key,String mode,JSReceiverCallable callback) { jsObjectCheck(o); jsRequireReconfigurable(o,key); jsPropertyLimit(o,key); Object old=o.properties.get(key); boolean fresh=old==null; JSAccessor a=old instanceof JSAccessor prior ? prior : new JSAccessor(null,null); JSAccessor next=new JSAccessor(mode.equals("get")?callback:a.getter,mode.equals("set")?callback:a.setter); if((long)jsAccessorUnits-a.units()+next.units()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); log("js_accessor_define",o.id,key,mode); o.dataDescriptors.remove(key); o.properties.put(key,next); o.nonEnumerable.remove(key); jsAccessorUnits+=next.units()-a.units(); if(fresh) keyUnits+=key.length(); } Dynamic jsObjectGetReceiver(JSObj o,String key,Dynamic receiver) { jsObjectCheck(o); jsKind(receiver); for(JSObj x=o;x!=null;x=x.prototype) if(jsVisibleKey(x,key) && x.properties.containsKey(key)) { Object p=x.properties.get(key); log("js_property_get",o.id,key); if(p instanceof JSBuiltin) return new Dynamic('+java_string(repr(Type('jsfunction')))+',p); if(p instanceof JSProtoAccessor) { if(!jsKind(receiver).equals("jsobject")) throw new IllegalStateException("UNSUPPORTED_FEATURE: primitive prototype receiver"); JSObj parent=((JSObj)receiver.value).prototype; return parent==null ? new Dynamic('+java_string(repr(Type('jsnull')))+',null) : new Dynamic('+java_string(repr(Type('jsobject')))+',parent); } if(p instanceof JSAccessor a) { if(a.getter==null) return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); if(a.getter instanceof String field) { if(!jsKind(receiver).equals("jsobject")) throw new IllegalStateException("UNSUPPORTED_FEATURE: legacy primitive receiver"); return jsObjectGet((JSObj)receiver.value,field); } return jsReceiverGet(a.getter,receiver); } return (Dynamic)p; } log("js_property_get",o.id,key); return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); } boolean jsObjectSetReceiver(JSObj o,String key,Dynamic value,Dynamic receiver) { jsObjectCheck(o); String kind=jsKind(receiver); jsKind(value); for(JSObj x=o;x!=null;x=x.prototype) if(jsVisibleKey(x,key) && x.properties.containsKey(key)) { Object p=x.properties.get(key); if(p instanceof JSProtoAccessor) throw new IllegalStateException("UNSUPPORTED_FEATURE: prototype explicit receiver"); if(p instanceof JSAccessor a) { log("js_property_set",o.id,key); if(a.setter==null) return false; if(a.setter instanceof String field) { if(!kind.equals("jsobject")) throw new IllegalStateException("UNSUPPORTED_FEATURE: legacy primitive receiver"); jsObjectSet((JSObj)receiver.value,field,value); } else jsReceiverSet(a.setter,receiver,value); return true; } boolean[] attrs=x.dataDescriptors.get(key); if(attrs!=null && !attrs[0]) return false; break; } if(!kind.equals("jsobject")) return false; JSObj target=(JSObj)receiver.value; Object prior=target.properties.get(key); if(prior instanceof JSAccessor || prior instanceof JSProtoAccessor) return false; if(prior instanceof JSBuiltin) throw new IllegalStateException("UNSUPPORTED_FEATURE: builtin descriptor"); boolean[] ownAttrs=target.dataDescriptors.get(key); if(ownAttrs!=null) { if(!ownAttrs[0]) return false; log("js_property_set",target.id,key); target.properties.put(key,value); return true; } boolean nonEnumerable=target.nonEnumerable.contains(key); jsObjectDefineData(target,key,value); if(nonEnumerable) target.nonEnumerable.add(key); return true; }',
           '    void jsObjectDefineCallableAccessor(JSObj o,String key,String mode,JSCallable callback) { jsObjectCheck(o); jsRequireReconfigurable(o,key); jsPropertyLimit(o,key); Object old=o.properties.get(key); boolean fresh=!o.properties.containsKey(key); JSAccessor a=old instanceof JSAccessor prior ? prior : new JSAccessor(null,null); JSAccessor next=new JSAccessor(mode.equals("get")?callback:a.getter,mode.equals("set")?callback:a.setter); if((long)jsAccessorUnits-a.units()+next.units()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); log("js_accessor_define",o.id,key,mode); o.dataDescriptors.remove(key); o.properties.put(key,next); o.nonEnumerable.remove(key); jsAccessorUnits+=next.units()-a.units(); if(fresh) keyUnits+=key.length(); }',
           '    boolean jsObjectDelete(JSObj o,String key) { jsObjectCheck(o); log("js_property_delete",o.id,key); boolean[] attrs=o.dataDescriptors.get(key); if(attrs!=null && !attrs[2]) return false; if(o.properties.containsKey(key)) { o.dataDescriptors.remove(key); Object old=o.properties.remove(key); o.nonEnumerable.remove(key); keyUnits-=key.length(); if(old instanceof JSAccessor a) jsAccessorUnits-=a.units(); } return true; }',
           '    long jsIndex(String key) { if(key.isEmpty() || key.length()>10 || key.length()>1 && key.charAt(0)==\'0\') return -1; for(int i=0;i<key.length();i++) if(key.charAt(i)<\'0\' || key.charAt(i)>\'9\') return -1; long n=Long.parseLong(key); return n<4294967295L ? n : -1; }',
           '    JSIter jsObjectSymbolKeys(JSObj o) { jsObjectCheck(o); if(o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype enumeration"); java.util.List<Dynamic> keys=new java.util.ArrayList<>(); for(JSSymbol symbol:o.symbolOrder) keys.add(symbol==null ? jsSymbolIterator() : new Dynamic('+java_string(repr(Type('jssymbol')))+',symbol)); if(sequence>=10000 || (long)jsIteratorUnits+keys.size()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); JSIter it=new JSIter(++sequence,this,java.util.List.of()); it.symbolKeys=keys; jsIteratorUnits+=keys.size(); log("js_symbol_keys_iterator",o.id); return it; }',
           '    JSIter jsObjectKeys(JSObj o) { jsObjectCheck(o); java.util.List<String> numeric=new java.util.ArrayList<>(), strings=new java.util.ArrayList<>(); long units=0; for(String k:o.properties.keySet()) { if(o.nonEnumerable.contains(k)) continue; units+=k.length()+1L; if(jsIndex(k)>=0) numeric.add(k); else strings.add(k); } if(sequence>=10000 || units+jsIteratorUnits>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); numeric.sort(java.util.Comparator.comparingLong(this::jsIndex)); numeric.addAll(strings); JSIter it=new JSIter(++sequence,this,numeric); jsIteratorUnits+=(int)units; log("js_keys_iterator",o.id); return it; }',
           '    Dynamic jsObjectGetIteratorSymbol(JSObj o) { jsObjectCheck(o); for(JSObj x=o;x!=null;x=x.prototype) if(x.iteratorSymbol!=null) { log("js_iterator_symbol_get",o.id); Object value=x.iteratorSymbol; if(value instanceof JSAccessor a) return a.getter==null ? new Dynamic('+java_string(repr(Type('jsundefined')))+',null) : jsReceiverGet(a.getter,new Dynamic('+java_string(repr(Type('jsobject')))+',o)); return (Dynamic)value; } log("js_iterator_symbol_get",o.id); return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); }',
           '    Dynamic jsObjectGetPrototype(JSObj o) { jsObjectCheck(o); log("js_prototype_get",o.id); return o.prototype==null ? new Dynamic('+java_string(repr(Type('jsnull')))+',null) : new Dynamic('+java_string(repr(Type('jsobject')))+',o.prototype); }',
           '    boolean jsObjectHasIteratorSymbol(JSObj o) { jsObjectCheck(o); boolean found=false; for(JSObj x=o;x!=null;x=x.prototype) if(x.iteratorSymbol!=null) { found=true; break; } log("js_iterator_symbol_has_inherited",o.id); return found; }',
           '    boolean jsObjectHasOwnIteratorSymbol(JSObj o) { jsObjectCheck(o); log("js_iterator_symbol_has",o.id); return o.iteratorSymbol!=null; }',
           '    void jsObjectSetIteratorSymbol(JSObj o,Dynamic value) { jsObjectCheck(o); for(JSObj x=o;x!=null;x=x.prototype) { Object descriptor=x.iteratorSymbol; if(descriptor instanceof JSAccessor a) { log("js_iterator_symbol_set",o.id); if(a.setter!=null) jsReceiverSet(a.setter,new Dynamic('+java_string(repr(Type('jsobject')))+',o),value); return; } if(descriptor!=null) break; } if(o.iteratorSymbol==null && (o.properties.size()+o.symbolProperties.size()>=1000000 || keyUnits+1L>1000000)) throw new IllegalStateException("RESOURCE_LIMIT"); log("js_iterator_symbol_set",o.id); if(o.iteratorSymbol==null) { keyUnits++; o.symbolOrder.add(null); } o.iteratorSymbol=value; }',
           '    boolean jsObjectDeleteIteratorSymbol(JSObj o) { jsObjectCheck(o); log("js_iterator_symbol_delete",o.id); if(o.iteratorSymbol!=null) { Object old=o.iteratorSymbol; o.iteratorSymbol=null; o.symbolOrder.remove((Object)null); keyUnits--; if(old instanceof JSAccessor a) jsAccessorUnits-=a.units(); } return true; }',
           '    void jsObjectDefineIteratorSymbol(JSObj o,Dynamic value) { jsObjectCheck(o); Object old=o.iteratorSymbol; if(old==null && (o.properties.size()+o.symbolProperties.size()>=1000000 || keyUnits+1L>1000000)) throw new IllegalStateException("RESOURCE_LIMIT"); log("js_iterator_symbol_define",o.id); if(old==null) { keyUnits++; o.symbolOrder.add(null); } else if(old instanceof JSAccessor a) jsAccessorUnits-=a.units(); o.iteratorSymbol=value; }',
           '    void jsObjectDefineCallableIteratorAccessor(JSObj o,String mode,JSCallable callback) { jsObjectCheck(o); Object old=o.iteratorSymbol; boolean fresh=old==null; if(fresh && (o.properties.size()+o.symbolProperties.size()>=1000000 || keyUnits+1L>1000000)) throw new IllegalStateException("RESOURCE_LIMIT"); JSAccessor prior=old instanceof JSAccessor a ? a : new JSAccessor(null,null); JSAccessor next=new JSAccessor(mode.equals("get")?callback:prior.getter,mode.equals("set")?callback:prior.setter); if((long)jsAccessorUnits-prior.units()+next.units()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); log("js_iterator_symbol_accessor",o.id,mode); if(fresh) { keyUnits++; o.symbolOrder.add(null); } jsAccessorUnits+=next.units()-prior.units(); o.iteratorSymbol=next; }',
           '    Dynamic jsPrimitiveGet(Dynamic value,String key) { String kind=jsKind(value); if(kind.equals("jsobject")) return jsObjectGet((JSObj)value.value,key); if(kind.equals("jsnull") || kind.equals("jsundefined")) throw new PThrow("javascript.TypeError"); if(java.util.Set.of("bool","i32","f64","bigint").contains(kind) && key.length()>0 && key.length()<=7 && (key.length()==1 || key.charAt(0)!=48) && key.chars().allMatch(c->c>=48 && c<=57)) return jsPrimitiveGet(new Dynamic('+java_string(repr(Type('text')))+',""),key); if(kind.equals("text")) { String str=(String)value.value; if(key.equals("length")) return new Dynamic('+java_string(repr(Type('i32')))+',str.length()); if(key.length()>0 && key.length()<=7 && (key.length()==1 || key.charAt(0)!=48)) { int index=0; boolean valid=true; for(int i=0;i<key.length();i++) { char c=key.charAt(i); if(c<48 || c>57) { valid=false; break; } index=index*10+c-48; } if(valid && index<str.length()) return new Dynamic('+java_string(repr(Type('text')))+',String.valueOf(str.charAt(index))); if(valid && (jsDefaultPrototype==null || !jsDefaultPrototype.properties.containsKey(key))) return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); if(valid && jsDefaultPrototype.properties.get(key) instanceof Dynamic) return (Dynamic)jsDefaultPrototype.properties.get(key); } } throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing"); }',
           '    JSObj jsRequireObject(Dynamic v) { if(!jsKind(v).equals("jsobject")) throw new PThrow("javascript.TypeError"); JSObj o=(JSObj)v.value; jsObjectCheck(o); return o; }',
           '    JSIter jsIteratorFromObject(JSObj o) { jsObjectCheck(o); Dynamic next=jsObjectGet(o,"next"); return jsUserIteratorNew(o, receiver -> jsCall(next,new Dynamic('+java_string(repr(Type('jsobject')))+',receiver),new Dynamic[]{}), receiver -> { Dynamic close=jsObjectGet(receiver,"return"); String kind=jsKind(close); return kind.equals("jsundefined") || kind.equals("jsnull") ? new Dynamic('+java_string(repr(Type('jsobject')))+',receiver) : jsCall(close,new Dynamic('+java_string(repr(Type('jsobject')))+',receiver),new Dynamic[]{}); },0); }',
           '    JSIter jsUserIteratorNew(JSObj receiver,java.util.function.Function<JSObj,Dynamic> next,java.util.function.Function<JSObj,Dynamic> close,int captures) { jsObjectCheck(receiver); if(sequence>=10000 || jsIteratorUnits+1L+captures>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); JSIter it=new JSIter(++sequence,this,null); it.receiver=receiver; it.next=next; it.close=close; jsIteratorUnits+=1+captures; log("js_user_iterator",receiver.id); return it; }',
           '    Dynamic jsIteratorNext(JSIter it) { if(it==null || it.owner!=this) throw new IllegalArgumentException("invalid iterator"); log("js_iterator_next",it.id); if(it.next!=null) { if(it.done) return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); Dynamic result=it.next.apply(it.receiver); if(!jsKind(result).equals("jsobject")) throw new PThrow("javascript.TypeError"); JSObj obj=(JSObj)result.value; if(jsTruthy(jsObjectGet(obj,"done"))) { it.done=true; return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); } return jsObjectGet(obj,"value"); } if(it.symbolKeys!=null) { if(it.done || it.index>=it.symbolKeys.size()) { it.done=true; return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); } return it.symbolKeys.get(it.index++); } if(it.done || it.index>=it.keys.size()) { it.done=true; return new Dynamic('+java_string(repr(Type('jsundefined')))+',null); } return new Dynamic('+java_string(repr(Type('text')))+',it.keys.get(it.index++)); }',
           '    boolean jsIteratorDone(JSIter it) { if(it==null || it.owner!=this) throw new IllegalArgumentException("invalid iterator"); return it.done; }',
           '    void jsIteratorClose(JSIter it) { if(it==null || it.owner!=this) throw new IllegalArgumentException("invalid iterator"); log("js_iterator_close",it.id); boolean wasDone=it.done; it.done=true; if(!wasDone && it.close!=null) { Dynamic result=it.close.apply(it.receiver); if(!jsKind(result).equals("jsobject")) throw new PThrow("javascript.TypeError"); } it.done=true; }',
           '    int sequence=0, elements=0, keyUnits=0; final java.util.List<Object> events=new java.util.ArrayList<>();',
           '    int addressCount=0; final java.util.IdentityHashMap<Object,Integer> addressEpoch=new java.util.IdentityHashMap<>(); final java.util.Set<Object> addressDead=java.util.Collections.newSetFromMap(new java.util.IdentityHashMap<>());',
           '    final java.util.IdentityHashMap<Obj,Obj> ownedRoots=new java.util.IdentityHashMap<>(); final java.util.IdentityHashMap<Obj,java.util.Set<Obj>> ownedGraphs=new java.util.IdentityHashMap<>(); final java.util.IdentityHashMap<Obj,java.util.Set<String>> ownedEdges=new java.util.IdentityHashMap<>();',
           '    void checkOwnedAlive(Obj obj) { if(ownedRoots.containsKey(obj) && addressDead.contains(obj)) throw new PThrow("c.UndefinedBehavior"); }',
           '    String[] ownedFields(Obj o) { '+''.join('if(o.type.equals('+java_string(cid)+')) return new String[]{'+', '.join(java_string(name) for name,t in fields.items() if t.kind=='ref')+'}; ' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'throw new IllegalArgumentException("unsupported owned object layout"); }',
           '    void claimOwned(Obj[] roots) { var plans=new java.util.IdentityHashMap<Obj,java.util.Set<Obj>>(); var owners=new java.util.IdentityHashMap<Obj,Obj>(); var edges=new java.util.IdentityHashMap<Obj,java.util.Set<String>>(); for(Obj root:roots) { if(root==null || plans.containsKey(root)) continue; var pending=new java.util.ArrayDeque<Obj>(); var nodes=java.util.Collections.newSetFromMap(new java.util.IdentityHashMap<Obj,Boolean>()); pending.push(root); while(!pending.isEmpty()) { Obj obj=pending.pop(); if(obj.owner!=this) throw new IllegalArgumentException("foreign owned object"); if(addressDead.contains(obj)) throw new PThrow("c.UndefinedBehavior"); if(!nodes.add(obj)) throw new IllegalArgumentException("aliased or cyclic owned subobject"); Obj owner=ownedRoots.containsKey(obj)?ownedRoots.get(obj):owners.get(obj); if(owner!=null && owner!=root) throw new IllegalArgumentException("subobject already owned"); owners.put(obj,root); for(String field:ownedFields(obj)) { Object child=obj.fields.get(field); if(!(child instanceof Obj value) || value.owner!=this) throw new IllegalArgumentException("invalid owned subobject"); edges.computeIfAbsent(obj,k->new java.util.HashSet<>()).add(field); pending.push(value); } } var old=ownedGraphs.get(root); if(old!=null && !old.equals(nodes)) throw new IllegalArgumentException("owned graph changed"); plans.put(root,nodes); } ownedRoots.putAll(owners); ownedGraphs.putAll(plans); for(var e:edges.entrySet()) ownedEdges.computeIfAbsent(e.getKey(),k->new java.util.HashSet<>()).addAll(e.getValue()); }',
           '    java.util.Map<String,java.util.function.Function<java.util.List<Object>,Object>> effects=java.util.Map.of();',
           '    String callbackGraph=null; void requireCallbackGraph(String graph) { if(!graph.equals(callbackGraph)) throw new IllegalStateException("UNSUPPORTED_FEATURE: shared JavaScript callback function graph mismatch"); }',
           '    java.util.Map<String,Object> globals=new java.util.HashMap<>();',
           '    void log(Object... event) { if (events.size()>=100000) throw new IllegalStateException("RESOURCE_LIMIT"); events.add(java.util.List.of(event)); }',
           '    Addr addressMint(Object base,String field,long offset,String kind) { if(addressDead.contains(base)) throw new PThrow("c.UndefinedBehavior"); if(addressCount>=10000) throw new IllegalStateException("RESOURCE_LIMIT"); addressCount++; return new Addr(this,base,field,offset,addressEpoch.getOrDefault(base,0),kind); }',
           '    long addressCheck(Addr p) { if(p==null) throw new PThrow("c.UndefinedBehavior"); if(p.owner!=this) throw new IllegalArgumentException("foreign address"); if(addressDead.contains(p.base) || addressEpoch.getOrDefault(p.base,0)!=p.epoch) throw new PThrow("c.UndefinedBehavior"); long n=p.field==null ? ((Arr)p.base).size : 1; if(p.offset<0 || p.offset>n) throw new PThrow("c.UndefinedBehavior"); return n; }',
           '    Addr addressArray(Arr a,long i) { if(a==null) throw new PThrow("c.UndefinedBehavior"); if(a.owner!=this) throw new IllegalArgumentException("foreign array"); if(i<0 || i>a.size) throw new PThrow("c.UndefinedBehavior"); return addressMint(a,null,i,a.kind); }',
           '    Addr addressField(Obj o,String field,String kind) { if(o==null) throw new PThrow("c.UndefinedBehavior"); if(o.owner!=this || !o.fields.containsKey(field)) throw new IllegalArgumentException("invalid field"); return addressMint(o,field,0,kind); }',
           '    Addr addressAdd(Addr p,long d) { long n=addressCheck(p); if(d < -p.offset || d > n-p.offset) throw new PThrow("c.UndefinedBehavior"); return addressMint(p.base,p.field,p.offset+d,p.kind); }',
           '    Object addressLoad(Addr p) { long n=addressCheck(p); if(p.offset==n) throw new PThrow("c.UndefinedBehavior"); return p.field==null ? arrayLoad((Arr)p.base,(int)p.offset) : load((Obj)p.base,p.field); }',
           '    void addressStore(Addr p,Object value) { long n=addressCheck(p); if(p.offset==n) throw new PThrow("c.UndefinedBehavior"); if(p.field==null) arrayStore((Arr)p.base,(int)p.offset,value); else store((Obj)p.base,p.field,value); }',
           '    void addressPair(Addr a,Addr b) { addressCheck(a); addressCheck(b); if(a.base!=b.base || !java.util.Objects.equals(a.field,b.field)) throw new PThrow("c.UnsupportedPointerComparison"); }',
           '    boolean addressEqual(Addr a,Addr b) { if(a==null || b==null) return a==b; addressPair(a,b); return a.offset==b.offset; }',
           '    boolean addressLess(Addr a,Addr b) { addressPair(a,b); return a.offset<b.offset; }',
           '    long addressDiff(Addr a,Addr b) { addressPair(a,b); return a.offset-b.offset; }',
           '    void addressInvalidate(Object base) { if(!(base instanceof Arr a && a.owner==this || base instanceof Obj o && o.owner==this)) throw new IllegalArgumentException("invalid address base"); if(base instanceof Obj obj && ownedRoots.containsKey(obj)) { if(ownedRoots.get(obj)!=obj) throw new IllegalArgumentException("cannot invalidate owned subobject"); addressDead.addAll(ownedGraphs.get(obj)); } else addressDead.add(base); }',
           '    String objectClass(Obj o) { java.util.Objects.requireNonNull(o); return o.type; }',
           '    Obj allocate(String type, String[] keys, Object[] values) { if (sequence>=10000) throw new IllegalStateException("RESOURCE_LIMIT"); Obj obj=new Obj(++sequence,type,this); for (int i=0;i<keys.length;i++) obj.fields.put(keys[i],values[i]); log("allocate",obj.id,type); return obj; }',
           '    Object load(Obj obj, String field) { java.util.Objects.requireNonNull(obj); checkOwnedAlive(obj); log("load",obj.id,field); return obj.fields.get(field); }',
           '    void store(Obj obj, String field, Object value) { java.util.Objects.requireNonNull(obj); checkOwnedAlive(obj); if(ownedEdges.getOrDefault(obj,java.util.Set.of()).contains(field) && obj.fields.get(field)!=value) throw new IllegalArgumentException("owned subobject cannot be rebound"); log("store",obj.id,field); obj.fields.put(field,value); }',
           '    java.util.List<Integer> dictKey(int[] k) { java.util.Objects.requireNonNull(k); java.util.List<Integer> out=new java.util.ArrayList<>(k.length); for(int x:k) out.add(x); return java.util.List.copyOf(out); }',
           '    Dict dictNew(String kind) { if(sequence>=10000) throw new IllegalStateException("RESOURCE_LIMIT"); Dict d=new Dict(++sequence,kind); log("dict_new",d.id); return d; }',
           '    int dictLength(Dict d) { java.util.Objects.requireNonNull(d); log("dict_length",d.id); return d.values.size(); }',
           '    int[] dictKeyAt(Dict d,int i) { java.util.Objects.requireNonNull(d); if(i<0 || i>=d.values.size()) throw new PThrow("python.IndexError"); log("dict_key_at",d.id,i); var key=d.values.keySet().stream().skip(i).findFirst().orElseThrow(); int[] out=new int[key.size()]; for(int j=0;j<out.length;j++) out[j]=key.get(j); return out; }',
           '    boolean dictContains(Dict d,int[] k) { java.util.Objects.requireNonNull(d); var key=dictKey(k); log("dict_contains",d.id,key); return d.values.containsKey(key); }',
           '    Object dictGet(Dict d,int[] k) { java.util.Objects.requireNonNull(d); var key=dictKey(k); if(!d.values.containsKey(key)) throw new PThrow("python.KeyError"); log("dict_get",d.id,key); Object value=d.values.get(key); return (d.kind.equals("unicode") || d.kind.equals("unicode?")) && value!=null ? ((int[])value).clone() : value; }',
           '    void dictSet(Dict d,int[] k,Object value) { java.util.Objects.requireNonNull(d); var key=dictKey(k); boolean fresh=!d.values.containsKey(key); if(fresh && (elements>=1000000 || keyUnits+k.length>1000000)) throw new IllegalStateException("RESOURCE_LIMIT"); value=_dictionaryValue(d.kind,value); if(value instanceof Dynamic dy && dy.value instanceof JSSymbol symbol && symbol.owner!=this) throw new IllegalArgumentException("foreign symbol"); log("dict_set",d.id,key); d.values.put(key,value); if(fresh) { elements++; keyUnits+=k.length; } }',
           '    void dictDelete(Dict d,int[] k) { java.util.Objects.requireNonNull(d); var key=dictKey(k); if(!d.values.containsKey(key)) throw new PThrow("python.KeyError"); log("dict_delete",d.id,key); d.values.remove(key); elements--; keyUnits-=k.length; }',
           '    Arr arrayNew(String type, int n) { if (n<0) throw new NegativeArraySizeException(); if (n>1000000 || (long)elements+n>1000000 || sequence>=10000) throw new IllegalStateException("RESOURCE_LIMIT"); Object value=switch (type) { case "bool" -> Boolean.FALSE; case "i32" -> Integer.valueOf(0); case "i64" -> Long.valueOf(0); case "bigint" -> java.math.BigInteger.ZERO; case "f64" -> new F64(0L); case "dynamic" -> new Dynamic('+java_string(repr(Type('bool')))+',Boolean.FALSE); default -> null; }; Arr a=new Arr(++sequence,type,this,n,value); elements+=n; log("array_new",a.id,n); return a; }',
           '    int arrayLength(Arr a) { java.util.Objects.requireNonNull(a); log("array_length",a.id); return a.size; }',
           '    Object arrayLoad(Arr a, int i) { java.util.Objects.requireNonNull(a); if (i<0 || i>=a.size) throw new ArrayIndexOutOfBoundsException(); log("array_load",a.id,i); return a.values[i]; }',
           '    void arrayAppend(Arr a,Object value) { java.util.Objects.requireNonNull(a); if(a.size>=1000000 || elements>=1000000) throw new IllegalStateException("RESOURCE_LIMIT"); if(value instanceof Dynamic dy && dy.value instanceof JSSymbol symbol && symbol.owner!=this) throw new IllegalArgumentException("foreign symbol"); log("array_append",a.id,a.size); if(a.size==a.values.length) a.values=java.util.Arrays.copyOf(a.values,Math.min(1000000,Math.max(4,a.size*2))); a.values[a.size++]=value; elements++; addressEpoch.put(a,addressEpoch.getOrDefault(a,0)+1); }',
           '    void arrayPop(Arr a) { java.util.Objects.requireNonNull(a); if(a.size==0) throw new PThrow("java.lang.ArrayIndexOutOfBoundsException"); log("array_pop",a.id,a.size-1); a.values[--a.size]=null; elements--; addressEpoch.put(a,addressEpoch.getOrDefault(a,0)+1); }',
           '    void arrayStore(Arr a, int i, Object value) { java.util.Objects.requireNonNull(a); if (i<0 || i>=a.size) throw new ArrayIndexOutOfBoundsException(); if(value instanceof Dynamic dy && dy.value instanceof JSSymbol symbol && symbol.owner!=this) throw new IllegalArgumentException("foreign symbol"); log("array_store",a.id,i); a.values[i]=value; }',
           '  }',
           '  private static int[] _bytesUnicode(byte[] a) { int[] out=new int[a.length]; for(int i=0;i<a.length;i++) out[i]=a[i]&255; return out; }',
           '  private static byte[] _bytesConcat(byte[] a, byte[] b) { if ((long)a.length+b.length>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); byte[] result=java.util.Arrays.copyOf(a,a.length+b.length); System.arraycopy(b,0,result,a.length,b.length); return result; }',
           '  private static int[] _unicodeConcat(int[] a, int[] b) { if ((long)a.length+b.length>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); int[] result=java.util.Arrays.copyOf(a,a.length+b.length); System.arraycopy(b,0,result,a.length,b.length); return result; }',
           '  private static java.math.BigInteger _big(java.math.BigInteger x) { if(x==null || x.abs().toString().length()>4096) throw new IllegalStateException("RESOURCE_LIMIT"); return x; }',
           '  private static java.math.BigInteger _bigDiv(java.math.BigInteger a,java.math.BigInteger b,String kind) { if(b.signum()==0) throw new PThrow("python.ZeroDivisionError"); var qr=a.divideAndRemainder(b); if(qr[1].signum()!=0 && a.signum()!=b.signum()) { qr[0]=qr[0].subtract(java.math.BigInteger.ONE); qr[1]=qr[1].add(b); } return _big(kind.equals("floorDiv") ? qr[0] : qr[1]); }',
           '  private static int _bigIndex(java.math.BigInteger i) { if(i.compareTo(java.math.BigInteger.valueOf(Integer.MIN_VALUE))<0 || i.compareTo(java.math.BigInteger.valueOf(Integer.MAX_VALUE))>0) throw new PThrow("python.IndexError"); return i.intValue(); }',
           '  private static int[] _unicodeAtBig(int[] s,java.math.BigInteger i) { if(i.compareTo(java.math.BigInteger.valueOf(Integer.MIN_VALUE))<0 || i.compareTo(java.math.BigInteger.valueOf(Integer.MAX_VALUE))>0) throw new PThrow("python.IndexError"); return _unicodeAt(s,i.intValue()); }',
           '  private static int[] _unicodeAt(int[] s, int i) { long index=i; if (index<0) index+=s.length; if (index<0 || index>=s.length) throw new PThrow("python.IndexError"); return new int[]{s[(int)index]}; }',
           '  private static String _concat(String a, String b) { if ((long)a.length()+b.length()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); return a+b; }',
           '  private static boolean _textEquals(String a, String b) { return a.equals(b); }',
           '  private static int _codePointLength(String s) { return s.codePointCount(0,s.length()); }',
           '  private static String _codePointAt(String s, int i) { if (i < 0 || i >= s.codePointCount(0,s.length())) throw new StringIndexOutOfBoundsException(); int offset=s.offsetByCodePoints(0,i); return s.substring(offset,offset+Character.charCount(s.codePointAt(offset))); }']
    if effect_manifest is not None:
        lines.extend([
            '  private static Object _effectValue(Object x,String kind) { if (kind.equals("bool") && x instanceof Boolean || kind.equals("i32") && x instanceof Integer || kind.equals("i64") && x instanceof Long) return x; if (kind.equals("bytes") && x instanceof byte[] b && b.length<=1000000) return b.clone(); throw new IllegalArgumentException("invalid effect result"); }',
            '  private static String _sha(byte[] b) { try { return java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(b)); } catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); } }',
            '  private static java.util.Map<String,java.util.function.Function<java.util.List<Object>,Object>> _bindEffects(java.util.Map<String,byte[]> artifacts,java.util.Map<String,java.util.function.Function<java.util.List<Object>,Object>> adapters,java.util.Set<String> permissions) {',
            '    if (artifacts==null || adapters==null || permissions==null || artifacts.size()!='+str(len(effect_manifest['effects']))+' || adapters.size()!='+str(len(effect_manifest['effects']))+') throw new IllegalArgumentException("invalid effect bindings");',
            '    var out=new java.util.HashMap<String,java.util.function.Function<java.util.List<Object>,Object>>();'])
        for effect in effect_manifest['effects']:
            symbol=java_string(effect['symbol']);permission=java_string(effect['permission']);digest=java_string(effect['artifactSha256'])
            lines.append('    if (!permissions.contains('+permission+')) throw new IllegalArgumentException("effect permission denied");')
            lines.append('    if (artifacts.get('+symbol+')==null || !_sha(artifacts.get('+symbol+')).equals('+digest+')) throw new IllegalArgumentException("adapter integrity failure");')
            lines.append('    if (adapters.get('+symbol+')==null) throw new IllegalArgumentException("invalid adapter"); out.put('+symbol+', adapters.get('+symbol+'));')
        lines.extend(['    return java.util.Map.copyOf(out);','  }'])
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        ref_checks=' '.join('if(kind.equals('+java_string(repr(Type('ref',cid)))+')) { if(value instanceof ObjectHandle h) value=h.value; if(!(value instanceof Obj o) || !java.util.Set.of('+', '.join(java_string(child) for child in classes if cid in classes.mro[child])+').contains(o.type)) throw new IllegalArgumentException("invalid object reference"); return value; }' for cid in classes)
        lines=[line.replace('if(kind.equals("dynamic"))',ref_checks+' if(kind.equals("dynamic"))') if line.startswith('  private static Object _dictionaryValue(') else line for line in lines]
        lines.append('  private static boolean _dictionaryKindAllowed(String kind) { return java.util.Set.of("bool","i32","i64","bigint","f64","unicode","dynamic"'+''.join(', '+java_string(repr(Type('ref',cid))) for cid in classes)+').contains(kind); }')
        lines.append('  public static String referenceKind(String nominal) { '+''.join('if(nominal.equals('+java_string(cid)+')) return '+java_string(repr(Type('ref',cid)))+'; ' for cid in classes)+'throw new IllegalArgumentException("unknown nominal"); }')
        lines.extend(['  public static final class Project { private final Heap heap; private final String contract; private Project(Heap h,String c) { heap=h; contract=c; } }',
          '  public static final class ArrayHandle { private final Heap heap; private final Arr value; private ArrayHandle(Heap heap,Arr value) { this.heap=heap; this.value=value; } }',
          '  public static final class AddressHandle { private final Heap heap; private final Addr value; private AddressHandle(Heap h,Addr v) { heap=h; value=v; } }',
          '  private static Addr ownedAddress(Project p,AddressHandle h) { if(p==null || h==null || h.heap!=p.heap || h.value.owner!=p.heap) throw new IllegalArgumentException("invalid address handle"); return h.value; }',
          '  public static Object addressRead(Project p,AddressHandle h) { Addr a=ownedAddress(p,h); return _dictionaryValue(a.kind,p.heap.addressLoad(a)); }',
          '  public static void addressWrite(Project p,AddressHandle h,Object value) { Addr a=ownedAddress(p,h); p.heap.addressStore(a,_dictionaryValue(a.kind,value)); }',
          '  public static AddressHandle addressAdvance(Project p,AddressHandle h,long delta) { Addr a=ownedAddress(p,h); return new AddressHandle(p.heap,p.heap.addressAdd(a,delta)); }',
          '  public static void invalidateAddressBase(Project p,AddressHandle h) { Addr a=ownedAddress(p,h); p.heap.addressInvalidate(a.base); }',
          '  public static AddressHandle arrayAddress(Project p,ArrayHandle h,long offset) { if(p==null || h==null || h.heap!=p.heap || h.value.owner!=p.heap || !java.util.Set.of("bool","i32","i64").contains(h.value.kind)) throw new IllegalArgumentException("invalid address input"); return new AddressHandle(p.heap,p.heap.addressArray(h.value,offset)); }',
          '  public static AddressHandle newAddressArray(Project p,String kind,java.util.List<Object> items,long offset) { if(p==null || items==null || !java.util.Set.of("bool","i32","i64").contains(kind) || offset<0 || offset>items.size()) throw new IllegalArgumentException("invalid address input"); java.util.List<Object> values=new java.util.ArrayList<>(); for(Object item:items) values.add(_dictionaryValue(kind,item)); Heap h=p.heap; if((long)h.sequence+1>10000 || (long)h.elements+values.size()>1000000 || (long)h.events.size()+1+values.size()>100000) throw new IllegalStateException("RESOURCE_LIMIT"); Arr a=h.arrayNew(kind,values.size()); for(int i=0;i<values.size();i++) h.arrayStore(a,i,values.get(i)); return new AddressHandle(h,h.addressArray(a,offset)); }',
          '  public static final class ObjectHandle { private final Heap heap; private final Obj value; private ObjectHandle(Heap heap,Obj value) { this.heap=heap; this.value=value; } }',
          '  public record DictionaryEntry(int[] key,Object value) {}',
          '  public static final class DictionaryHandle { private final Heap heap; private final Dict value; private DictionaryHandle(Heap heap,Dict value) { this.heap=heap; this.value=value; } }',
          '  public static DictionaryHandle newDictionary(Project p,String kind,java.util.List<DictionaryEntry> entries) { if(p==null || entries==null || !_dictionaryKindAllowed(kind)) throw new IllegalArgumentException("invalid dictionary contract"); Heap h=p.heap; if((long)h.events.size()+1+entries.size()>100000) throw new IllegalStateException("RESOURCE_LIMIT"); java.util.List<DictionaryEntry> checked=new java.util.ArrayList<>(); java.util.Set<java.util.List<Integer>> keys=new java.util.HashSet<>(); long units=0, keyWork=0; for(DictionaryEntry e:entries) { if(e==null || e.key()==null || e.key().length>1000000) throw new IllegalArgumentException("invalid dictionary key"); for(int x:e.key()) if(x<0 || x>1114111) throw new IllegalArgumentException("invalid dictionary key"); keyWork+=e.key().length; if(keyWork>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); int[] k=e.key().clone(); Object v=_dictionaryValue(kind,e.value()); if(v instanceof Obj o && o.owner!=h) throw new IllegalArgumentException("foreign object"); if(v instanceof Dynamic dy && dy.value instanceof Obj o && o.owner!=h) throw new IllegalArgumentException("foreign dynamic object"); if(v instanceof Dynamic dy && dy.value instanceof JSSymbol symbol && symbol.owner!=h) throw new IllegalArgumentException("foreign symbol"); if(keys.add(h.dictKey(k))) units+=k.length; checked.add(new DictionaryEntry(k,v)); } if(h.sequence>=10000 || (long)h.elements+keys.size()>1000000 || (long)h.keyUnits+units>1000000 || (long)h.events.size()+1+checked.size()>100000) throw new IllegalStateException("RESOURCE_LIMIT"); Dict d=h.dictNew(kind); for(DictionaryEntry e:checked) h.dictSet(d,e.key(),e.value()); return new DictionaryHandle(h,d); }',
          '  public static java.util.List<DictionaryEntry> dictionaryItems(Project p,DictionaryHandle handle) { if(p==null || handle==null || handle.heap!=p.heap) throw new IllegalArgumentException("invalid dictionary handle"); Heap h=p.heap; Dict d=handle.value; java.util.List<DictionaryEntry> out=new java.util.ArrayList<>(); for(int i=0;i<d.values.size();i++) { int[] k=h.dictKeyAt(d,i); Object value=h.dictGet(d,k); if(value instanceof Dynamic x) value=new DynamicHandle(x); else if(value instanceof Obj o) value=new ObjectHandle(h,o); out.add(new DictionaryEntry(k,value)); } return java.util.List.copyOf(out); }',
          '  public static AddressHandle fieldAddress(Project p,ObjectHandle h,String field) { if(p==null || h==null || h.heap!=p.heap || h.value.owner!=p.heap || field==null) throw new IllegalArgumentException("invalid address input"); '+''.join('if(h.value.type.equals('+java_string(cid)+') && field.equals('+java_string(name)+')) return new AddressHandle(p.heap,p.heap.addressField(h.value,field,'+java_string(t.kind)+')); ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'throw new IllegalArgumentException("unsupported address field"); }',
          '  public static void invalidateArrayAddressBase(Project p,ArrayHandle h) { if(p==null || h==null || h.heap!=p.heap) throw new IllegalArgumentException("invalid array handle"); p.heap.addressInvalidate(h.value); }',
          '  public static void invalidateObjectAddressBase(Project p,ObjectHandle h) { if(p==null || h==null || h.heap!=p.heap) throw new IllegalArgumentException("invalid object handle"); p.heap.addressInvalidate(h.value); }',
          '  private static Object _globalCheck(Heap heap,String name,Object value) {'])
        for declaration in global_manifest['globals']:
            name=java_string(declaration['name']);t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False)
            lines.append('    if (name.equals('+name+')) {')
            if nullable: lines.append('      if (value==null) return null;')
            if kind=='dynamic':
                lines.append('      if (value instanceof DynamicHandle handle) value=handle.value; if (!(value instanceof Dynamic d)) throw new IllegalArgumentException("invalid dynamic global");')
                if declaration.get('constraint')=='js-object-or-nullish': lines.append('      if (!java.util.Set.of('+', '.join(java_string(repr(Type(k))) for k in ('jsobject','jsnull','jsundefined'))+').contains(d.tag)) throw new IllegalArgumentException("JavaScript object global constraint");')
                lines.append('      if (d.tag.equals('+java_string(repr(Type('jsnull')))+') || d.tag.equals('+java_string(repr(Type('jsundefined')))+')) { if(d.value!=null) throw new IllegalArgumentException("invalid nullish global"); return d; }')
                lines.append('      if (d.tag.equals('+java_string(repr(Type('jsobject')))+') || d.tag.equals('+java_string(repr(Type('jsfunction')))+') || d.tag.equals('+java_string(repr(Type('jssymbol')))+')) { heap.jsKind(d); return d; }')
                lines.append('      if (d.tag.equals('+java_string(repr(Type('text')))+')) { if(!(d.value instanceof String)) throw new IllegalArgumentException("invalid text global"); return d; }')
                lines.append('      Dynamic checked=_dynamicCheck(d); if(checked.value instanceof Obj o && o.owner!=heap) throw new IllegalArgumentException("foreign dynamic object"); return checked;')
            elif kind=='f64': lines.append('      if (!(value instanceof F64)) throw new IllegalArgumentException("invalid global value"); return value;')
            elif kind=='bigint': lines.append('      if (!(value instanceof java.math.BigInteger b)) throw new IllegalArgumentException("invalid global value"); return _big(b);')
            elif kind in ('bool','i32','i64'):
                typ={'bool':'Boolean','i32':'Integer','i64':'Long'}[kind];lines.append('      if (!(value instanceof '+typ+')) throw new IllegalArgumentException("invalid global value"); return value;')
            elif kind=='text': lines.append('      if (!(value instanceof String s) || s.length()>1000000) throw new IllegalArgumentException("invalid global value"); return value;')
            elif kind=='bytes': lines.append('      if (!(value instanceof byte[] b) || b.length>1000000) throw new IllegalArgumentException("invalid global value"); return b.clone();')
            else: lines.append('      if (!(value instanceof int[] a) || a.length>1000000) throw new IllegalArgumentException("invalid global value"); for(int n:a) if(n<0 || n>1114111) throw new IllegalArgumentException("invalid global value"); return a.clone();')
            lines.append('    }')
        lines.extend(['    throw new IllegalArgumentException("unknown global");','  }',
          '  public static Project newProject(java.util.Map<String,Object> initial) { if(initial==null || initial.size()!='+str(len(global_manifest['globals']))+') throw new IllegalArgumentException("invalid globals"); Heap h=new Heap();'])
        for declaration in global_manifest['globals']:
            name=java_string(declaration['name']);lines.append('    if (!initial.containsKey('+name+')) throw new IllegalArgumentException("missing global"); h.globals.put('+name+',_globalCheck(h,'+name+',initial.get('+name+')));')
        lines.extend(['    return new Project(h,'+java_string(contract)+');','  }',
          '  public static DynamicHandle dynamicJSNull() { return new DynamicHandle(new Dynamic('+java_string(repr(Type('jsnull')))+',null)); }',
          '  public static DynamicHandle dynamicJSUndefined() { return new DynamicHandle(new Dynamic('+java_string(repr(Type('jsundefined')))+',null)); }',
          '  private static Object _globalRead(Heap h,String name) { if (!h.globals.containsKey(name)) throw new IllegalArgumentException("unknown global"); h.log("global_load",name); return _globalCheck(h,name,h.globals.get(name)); }',
          '  private static void _globalWrite(Heap h,String name,Object value) { value=_globalCheck(h,name,value); h.log("global_store",name); h.globals.put(name,value); }'])
    if has_cfg_jump:
        lines.insert(1,'  private static Object _resolveSlot(Object value) { return value instanceof _StateRef ? ((_StateRef)value).get() : value; }')
        lines.insert(1,'  private interface _StateRef { Object get(); }')
        lines.insert(1,'  private static final class _CfgJump extends RuntimeException { final String target; final Object[] args; _CfgJump(String target,Object[] args) { this.target=target; this.args=args; } }')
    for fn in functions.values():
        result=typename(fn['returns']); params=[];scope={}
        for param in fn['params']:
            scope[param['id']]=param['type'];params.append(typename(param['type'])+' '+v(param['id']))
        lines.append('  private static '+result+' _f'+fn['id']+'(Heap _heap'+''.join(', '+p for p in params)+') {')
        lines.extend(lower(fn['body'],scope,'    ',required=True));lines.append('  }')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs]
    values=', '.join(('('+v(op['id'])+' == null ? null : '+v(op['id'])+'.clone())') if op['type'].kind in ('unicode','bytes') else ('('+v(op['id'])+' == null ? null : '+v(op['id'])+'.value)') if op['type'].kind in ('dict','ref','array','address') and op['type'].nullable else v(op['id'])+'.value' if op['type'].kind in ('dict','ref','array','address') else v(op['id']) for op in inputs)
    lines.append('  private static Object _execute(Heap _heap'+''.join(', '+a for a in args)+') {')
    lines.extend(lower(instructions,{},'    ',top=True,required=True));lines.append('  }')
    args=[('DictionaryHandle ' if op['type'].kind=='dict' else 'ObjectHandle ' if op['type'].kind=='ref' else 'ArrayHandle ' if op['type'].kind=='array' else 'AddressHandle ' if op['type'].kind=='address' else typename(op['type'])+' ')+v(op['id']) for op in inputs]
    if global_manifest is not None: args+=['Project project']
    if effect_manifest is not None: args+=['java.util.Map<String,byte[]> effectArtifacts','java.util.Map<String,java.util.function.Function<java.util.List<Object>,Object>> effectAdapters','java.util.Set<String> effectPermissions']
    lines.append('  public static Result run('+', '.join(args)+') {')
    for op in inputs:
        if op['type'].kind=='dict': continue
        if op['type'].kind=='f64':
            arg=v(op['id']);lines.append('    if ('+arg+' == null) throw new IllegalArgumentException("invalid float input");')
        elif op['type'].kind=='bigint':
            arg=v(op['id']);lines.append('    _big('+arg+');')
        elif op['type'].kind=='text':
            arg=v(op['id']); condition=(arg+' != null && ' if op['type'].nullable else '')+arg+'.length() > 1000000'
            if not op['type'].nullable: condition=arg+' == null || '+condition
            lines.append('    if ('+condition+') throw new IllegalArgumentException("invalid text input");')
        elif op['type'].kind=='bytes':
            arg=v(op['id']);lines.append('    if ('+arg+' == null || '+arg+'.length > 1000000) throw new IllegalArgumentException("invalid byte input");')
        elif op['type'].kind=='unicode':
            arg=v(op['id']); check=arg+' != null' if op['type'].nullable else 'true'
            if not op['type'].nullable: lines.append('    if ('+arg+' == null) throw new IllegalArgumentException("invalid Unicode input");')
            lines.append('    if ('+check+') { if ('+arg+'.length > 1000000) throw new IllegalArgumentException("invalid Unicode input"); for (int point : '+arg+') if (point < 0 || point > 1114111) throw new IllegalArgumentException("invalid Unicode input"); }')
    if global_manifest is not None: lines.append('    if (project==null || !project.contract.equals('+java_string(contract)+')) throw new IllegalArgumentException("invalid project state"); Heap _heap=project.heap; int eventStart=_heap.events.size();')
    else: lines.append('    Heap _heap = new Heap();')
    for op in inputs:
        if op['type'].kind=='dict':
            arg=v(op['id']);condition=arg+'.heap!=_heap || !'+arg+'.value.kind.equals('+java_string(dict_kind(op['type'].element))+')';lines.append('    if ('+(arg+'!=null && ('+condition+')' if op['type'].nullable else arg+'==null || '+condition)+') throw new IllegalArgumentException("invalid dictionary handle");')
        if op['type'].kind=='ref':
            arg=v(op['id']);allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
            condition=arg+'.heap!=_heap || !java.util.Set.of('+', '.join(java_string(cid) for cid in allowed)+').contains('+arg+'.value.type)'
            lines.append('    if ('+(arg+'!=null && ('+condition+')' if op['type'].nullable else arg+'==null || '+condition)+') throw new IllegalArgumentException("invalid object handle");')
    for op in inputs:
        if op['type'].kind=='address':
            arg=v(op['id']);condition=arg+'.heap!=_heap || '+arg+'.value.owner!=_heap || !'+arg+'.value.kind.equals('+java_string(op['type'].element.kind)+')';lines.append('    if ('+(arg+'!=null && ('+condition+')' if op['type'].nullable else arg+'==null || '+condition)+') throw new IllegalArgumentException("invalid address handle");')
    for op in inputs:
        if op['type'].kind=='array':
            arg=v(op['id']);condition=arg+'.heap!=_heap || '+arg+'.value.owner!=_heap || !'+arg+'.value.kind.equals('+java_string(op['type'].element.kind)+')';lines.append('    if ('+(arg+'!=null && ('+condition+')' if op['type'].nullable else arg+'==null || '+condition)+') throw new IllegalArgumentException("invalid array handle");')
    if effect_manifest is not None: lines.append('    var previousEffects=_heap.effects; var activeEffects=_bindEffects(effectArtifacts,effectAdapters,effectPermissions); _heap.effects=activeEffects;')
    if global_manifest is not None: lines.append('    String previousGraph=_heap.callbackGraph; _heap.callbackGraph='+java_string(graph_id)+';')
    lines.extend([
                  ('    try { Object value=_execute(_heap'+(' , '+values if values else '')+'); if(value instanceof Dict d) value=new DictionaryHandle(_heap,d); else if(value instanceof Obj o) value=new ObjectHandle(_heap,o); else if(value instanceof Arr a) value=new ArrayHandle(_heap,a); else if(value instanceof Addr a) value=new AddressHandle(_heap,a); return new Result("return", value, java.util.List.copyOf(_heap.events)); }' if global_manifest is not None else '    try { return new Result("return", _execute(_heap'+(' , '+values if values else '')+'), java.util.List.copyOf(_heap.events)); }'),
                  '    catch (RuntimeException error) { String type=_exceptionType(error); if (type==null) throw error; return new Result("throw", error instanceof PThrow p && p.payload!=null ? p.payload : type, java.util.List.copyOf(_heap.events)); }',
                  ('    finally { '+('_heap.callbackGraph=previousGraph; ' if global_manifest is not None else '')+('_heap.effects=previousEffects; ' if effect_manifest is not None else '')+'}' if global_manifest is not None or effect_manifest is not None else ''),
                  '  }', '}'])
    for i,line in enumerate(lines):
        if 'class JSObj {' in line: pass
        if 'jsSetPrototype(JSObj o,Dynamic v)' in line: line=line.replace('jsObjectCheck(o);', 'jsObjectCheck(o); if(o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation");',1)
        if 'jsObjectGet(JSObj o,String key,int depth)' in line or 'jsObjectSet(JSObj o,String key,Dynamic value,int depth)' in line: line=line.replace('if(x.properties.containsKey(key))', 'if(jsVisibleKey(x,key) && x.properties.containsKey(key))',1)
        if 'jsObjectHas(JSObj o,String key,boolean own)' in line: line=line.replace('if(x.properties.containsKey(key))', 'if(jsVisibleKey(x,key) && x.properties.containsKey(key))',1)
        if 'jsObjectGetIteratorSymbol(JSObj o)' in line or 'jsObjectHasIteratorSymbol(JSObj o)' in line: line=line.replace('if(x.iteratorSymbol!=null)', 'if(jsVisible(x) && x.iteratorSymbol!=null)',1)
        if 'jsObjectSetIteratorSymbol(JSObj o,Dynamic value)' in line: line=line.replace('Object descriptor=x.iteratorSymbol;', 'jsVisible(x); Object descriptor=x.iteratorSymbol;',1)
        if any(marker in line for marker in ('jsObjectSet(JSObj o,String key,Dynamic value,int depth)','jsObjectDefineForwardAccessor(JSObj o,','jsObjectDefineCallableAccessor(JSObj o,','jsObjectDefineReceiverAccessor(JSObj o,','jsObjectDefineData(JSObj o,')): line=line.replace('jsObjectCheck(o);','jsObjectCheck(o); jsCheckWrapperKey(o,key);',1)
        if 'jsObjectDelete(JSObj o,String key)' in line: line=line.replace('jsObjectCheck(o); log("js_property_delete",o.id,key);','jsObjectCheck(o); if(o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript intrinsic descriptor"); log("js_property_delete",o.id,key); if(jsWrapperFixed(o,key)) return false;',1)
        if any(marker in line for marker in ('jsObjectSetIteratorSymbol(JSObj o,','jsObjectDefineIteratorSymbol(JSObj o,','jsObjectDefineCallableIteratorAccessor(JSObj o,','jsObjectDeleteIteratorSymbol(JSObj o)')): line=line.replace('jsObjectCheck(o);','jsObjectCheck(o); jsRejectWrapperMutation(o);',1)
        if 'jsObjectHasOwnIteratorSymbol(JSObj o)' in line or 'jsObjectKeys(JSObj o)' in line: line=line.replace('jsObjectCheck(o);','jsObjectCheck(o); if(o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor");',1)
        if 'Dynamic jsCallBuiltin(' in line:
            line=line.replace('return new Dynamic('+java_string(repr(Type('text')))+',"[object "+label+"]");', 'if(rk.equals("jsobject")) { JSObj o=(JSObj)receiver.value; if(o.intrinsic!=null) label=o.intrinsic; else if(o.boxed!=null) { String k=jsKind(o.boxed); label=k.equals("text") ? "String" : k.equals("bool") ? "Boolean" : k.equals("bigint") ? "BigInt" : "Number"; } } return new Dynamic('+java_string(repr(Type('text')))+',"[object "+label+"]");',1)
            line=line.replace('JSObj o=(JSObj)receiver.value; log("js_property_has",o.id,key);', 'JSObj o=(JSObj)receiver.value; if(o.intrinsic!=null) throw new IllegalStateException("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor"); log("js_property_has",o.id,key);',1)
        lines[i]=line
    if global_manifest is not None:
        lines=[line.replace('java.util.List.copyOf(_heap.events)', 'java.util.List.copyOf(_heap.events.subList(eventStart,_heap.events.size()))') for line in lines]
    return '\n'.join(lines)+'\n'
