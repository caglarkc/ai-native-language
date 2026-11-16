"""Experimental C# source lowering for primitive P/0.2 regions.

The generated module has no source/provenance dependency. Compiler and
runtime remain unverified.
"""
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_csharp(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','C# shared global type')
    classes,instructions=materialize(program)
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','C# address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','C# array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs=[op for op in instructions if op['op']=='input']
    types={'bool':'bool','i32':'int','i64':'long','text':'string','unicode':'int[]','bytes':'int[]','bigint':'System.Numerics.BigInteger','f64':'F64','ref':'Obj','array':'Arr','dict':'Dict','address':'Addr','dynamic':'Dynamic','exception':'PException','unit':'void','jsobject':'JSObj','jsiterator':'JSIter','jsundefined':'object','jsnull':'object'}
    def typename(t):
        if t.kind not in types: fail('UNSUPPORTED_FEATURE','C# 0.2 value type')
        return types[t.kind]
    def v(key): return '_v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind
    def string_literal(value):
        raw=value.encode('utf-16-le','surrogatepass')
        return 'new string(new char[]{'+', '.join('(char)'+str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'})'
    def cast(t,expression): return '('+typename(t)+') '+expression
    def terminal(region):
        if not region: return False
        op=region[-1]
        if op['op'] in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard'): return terminal(op['body'])
        if op['op']=='cfgUnit': return cfg_terminates(op,terminal)
        if op['op'] in ('return','returnUnit','throw','throwValue','cfgJump'): return True
        if op['op']=='if': return terminal(op['then']) and terminal(op['else'])
        if op['op']=='try':
            handlers=op['handlers'].values() if isinstance(op['handlers'],dict) else (h['body'] for h in op['handlers'])
            return terminal(op['finally']) or (terminal(op['body']) and all(terminal(h) for h in handlers))
        return False
    def contains_return(region):
        for op in region:
            kind=op['op']
            if kind in ('return','returnUnit'): return True
            if kind in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard') and contains_return(op['body']): return True
            if kind=='if' and (contains_return(op['then']) or contains_return(op['else'])): return True
            if kind=='loop' and (contains_return(op['condition']) or contains_return(op['body'])): return True
            if kind in ('cfg','cfgUnit') and any(contains_return(b['body']) for b in op['blocks']): return True
            if kind=='try':
                handlers=op['handlers'].values() if isinstance(op['handlers'],dict) else (h['body'] for h in op['handlers'])
                if contains_return(op['body']) or contains_return(op['finally']) or any(contains_return(h) for h in handlers): return True
        return False
    pending=[instructions];has_cfg_jump=False;has_return_signal=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuard'): has_cfg_jump=True
            if item.get('op')=='try' and contains_return(item['finally']): has_return_signal=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False,required=False,in_finally=False):
        nonlocal sequence
        out=[]
        for index,op in enumerate(region):
            kind=op['op']
            if kind in ('input','function'):
                if not top: fail('UNSUPPORTED_FEATURE','C# 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C# 0.2 nonterminal return')
                if in_finally: out.append(indent+'throw new _ReturnSignal('+(v(op['value']) if kind=='return' else 'null')+');')
                else: out.append(indent+('return '+v(op['value'])+';' if kind=='return' else 'return null;' if top else 'return;'))
                continue
            if kind=='stateScope':
                out.append(indent+'{')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'  '+typename(slot['type'])+' _s'+slot['id']+' = '+v(slot['initial'])+';')
                out.extend(lower(op['body'],dict(scope),indent+'  ',top=top,in_finally=in_finally));out.append(indent+'}');continue
            if kind=='stateGet':
                t=slot_types[op['slot']];scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = _s'+op['slot']+';');continue
            if kind=='stateSet':
                out.append(indent+'_s'+op['slot']+' = '+v(op['value'])+';');continue
            if kind=='cfgJump':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C# nonterminal CFG jump')
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=['new _StateRef(() => _s'+refs[i]+')' if i in refs else v(x) for i,x in enumerate(op['args'])]
                out.append(indent+'throw new _CfgJump('+string_literal(op['target'])+', new object[]{'+', '.join(args)+'});');continue
            if kind=='throwValue':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C# nonterminal throw')
                out.append(indent+'throw new PThrow('+v(op['value'])+');');continue
            if kind=='throw':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C# 0.2 nonterminal throw')
                out.append(indent+'throw new PThrow('+string_literal(op['type'])+');');continue
            if kind=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);flag='_iteratorClose'+uid;out.append(indent+'bool '+flag+' = true;');out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top,in_finally=in_finally))
                if not terminal(op['body']): out.append(indent+'  '+flag+' = false;')
                out.append(indent+'} catch (_CfgJump _iteratorJump'+uid+') {');out.append(indent+'  if (_iteratorJump'+uid+'.Target == '+string_literal(op['continueTarget'])+') '+flag+' = false;');out.append(indent+'  throw;');out.append(indent+'} catch (PThrow) {');out.append(indent+'  '+flag+' = false;');out.append(indent+'  try { if (!_heap.JSIteratorDone('+iterator+')) _heap.JSIteratorClose('+iterator+'); } catch (PThrow) {}');out.append(indent+'  throw;')
                if has_return_signal: out.append(indent+'} catch (_ReturnSignal) {');out.append(indent+'  throw;')
                out.append(indent+'} catch {');out.append(indent+'  '+flag+' = false;');out.append(indent+'  throw;');out.append(indent+'} finally {');out.append(indent+'  if ('+flag+' && !_heap.JSIteratorDone('+iterator+')) _heap.JSIteratorClose('+iterator+');');out.append(indent+'}');continue
            if kind=='jsIteratorGuardThrow':
                sequence+=1;uid=str(sequence);out.append(indent+'try {');out.extend(lower(op['body'],dict(scope),indent+'  ',top=top,in_finally=in_finally));out.append(indent+'} catch (PThrow _iteratorError'+uid+') {');out.append(indent+'  try { if (!_heap.JSIteratorDone('+v(op['iterator'])+')) _heap.JSIteratorClose('+v(op['iterator'])+'); } catch (PThrow) {}');out.append(indent+'  throw;');out.append(indent+'}');continue
            if kind=='try':
                if terminal([op]) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C# 0.2 unreachable continuation')
                sequence+=1;uid=str(sequence);out.append(indent+'try {')
                out.extend(lower(op['body'],dict(scope),indent+'  ',top=top,in_finally=in_finally));out.append(indent+'}')
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(item['type'],item['body'],True,item.get('bind')) for item in op['handlers']]
                if handlers:
                    out.append(indent+'catch (System.Exception _error'+uid+') {')
                    out.append(indent+'  string _type'+uid+' = _exceptionType(_error'+uid+');')
                    for i,(name,body,poly,bind) in enumerate(handlers):
                        test='_matchesThrow(_error'+uid+', '+string_literal(name)+')' if poly else '_type'+uid+' == '+string_literal(name)
                        out.append(indent+'  '+('if' if i==0 else 'else if')+' ('+test+') {');local=dict(scope)
                        if bind is not None:
                            out.append(indent+'    var _payload'+uid+' = _error'+uid+' as PThrow; if (_payload'+uid+'==null || _payload'+uid+'.Payload==null) throw new System.InvalidOperationException("exception payload unavailable");');out.append(indent+'    PException '+v(bind)+' = _payload'+uid+'.Payload;');local[bind]=Type('exception')
                        out.extend(lower(body,local,indent+'    ',top=top,in_finally=in_finally));out.append(indent+'  }')
                    out.append(indent+'  else { throw; }');out.append(indent+'}')
                out.append(indent+'finally {');out.extend(lower(op['finally'],dict(scope),indent+'  ',top=top,in_finally=True));out.append(indent+'}');continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C# 0.2 unreachable continuation')
                out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  ',top=top,in_finally=in_finally));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  ',top=top,in_finally=in_finally));out.append(indent+'}');continue
            if kind=='loop':
                local=dict(scope);sequence+=1;uid=str(sequence)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+typename(t)+' '+v(item['id'])+' = '+v(item['initial'])+';')
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','C# 0.2 unconditional loop condition completion')
                out.append(indent+'while (true) {');out.extend(lower(op['condition'],local,indent+'  ',top=top,in_finally=in_finally));out.append(indent+'  if (!'+v(op['test'])+') break;')
                body_scope=dict(local);out.extend(lower(op['body'],body_scope,indent+'  ',top=top,in_finally=in_finally))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'  '+typename(local[item['id']])+' _next'+uid+'_'+str(i)+' = '+v(value)+';')
                    for i,item in enumerate(op['state']): out.append(indent+'  '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+typename(t)+' '+v(item['result'])+' = '+v(item['id'])+';')
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']) and not (kind=='cfgUnit' and index==len(region)-1 and terminal([op])): fail('UNSUPPORTED_FEATURE','C# 0.2 CFG without normal exit')
                for block in op['blocks']:
                    for param in block['params']:
                        typ=typename(param['type']);out.append(indent+typ+' '+v(param['id'])+' = default('+typ+');')
                if kind=='cfg':
                    typ=typename(op['type']);out.append(indent+typ+' '+v(op['id'])+' = default('+typ+');')
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(param,arg) in enumerate(zip(params,args)): lines.append(level+typename(param['type'])+' _edge'+uid+'_'+str(i)+' = '+v(arg)+';')
                    for i,param in enumerate(params): lines.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target])+';',level+'continue;']);return lines
                for param,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(param['id'])+' = '+v(arg)+';')
                out.extend([indent+'int _pc'+uid+' = '+str(numbers[op['entry']])+';',indent+'while (true) {'])
                if has_cfg_jump: out.append(indent+'  try {')
                switch_indent=indent+('    ' if has_cfg_jump else '  ')
                out.append(switch_indent+'switch (_pc'+uid+') {')
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(switch_indent+'  case '+str(numbers[block['id']])+': {')
                    out.extend(lower(block['body'],local,switch_indent+'    ',top=top,in_finally=in_finally));term=block['term'];level=switch_indent+'    '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'goto _end'+uid+';'])
                    elif term['kind']=='yieldUnit': out.append(level+'goto _end'+uid+';')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                    out.append(switch_indent+'  }')
                out.extend([switch_indent+'  default: throw new System.InvalidOperationException("invalid CFG program counter");',switch_indent+'}'])
                if has_cfg_jump:
                    out.append(indent+'  } catch (_CfgJump _jump'+uid+') {')
                    for index,block in enumerate(op['blocks']):
                        level=indent+'    ';out.append(level+('if' if index==0 else 'else if')+' (_jump'+uid+'.Target == '+string_literal(block['id'])+') {')
                        for i,param in enumerate(block['params']): out.append(level+'  '+v(param['id'])+' = ('+typename(param['type'])+')_ResolveSlot(_jump'+uid+'.Args['+str(i)+']);')
                        out.append(level+'  _pc'+uid+' = '+str(index)+';');out.append(level+'  continue;');out.append(level+'}')
                    out.append(indent+'    else { throw; }');out.append(indent+'  }')
                out.extend([indent+'}',indent+'_end'+uid+':;'])
                if kind=='cfgUnit' and terminal([op]): out.append(indent+'throw new System.InvalidOperationException("unreachable CFG exit");')
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];typename(t);sequence+=1;uid=str(sequence);out.append(indent+'string _class'+uid+' = _heap.ObjectClass('+v(op['receiver'])+');');out.append(indent+typename(t)+' '+v(op['id'])+';')
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=''.join(', '+v(x) for x in [op['receiver']]+op['args']);out.append(indent+('if' if i==0 else 'else if')+' (_class'+uid+' == '+string_literal(nominal)+') { '+v(op['id'])+' = _f'+callee+'(_heap'+args+'); }')
                out.append(indent+'else { throw new System.InvalidOperationException("invalid virtual target"); }');scope[op['id']]=t;continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expression=cast(t,'_globalRead(_heap, '+string_literal(op['name'])+')')
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                out.append(indent+'_globalWrite(_heap, '+string_literal(op['name'])+', '+v(op['value'])+');');continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];args=[]
                for arg,param in zip(op['args'],op['params']): args.append('(int[])'+v(arg)+'.Clone()' if param.kind=='bytes' else v(arg))
                expression=cast(t,'_effectValue(_heap.Effects['+string_literal(op['symbol'])+'](new object[]{'+', '.join(args)+'}), '+string_literal(t.kind)+')')
            elif kind=='const':
                t=op['type'];typename(t);value=op['value']
                expression='System.Numerics.BigInteger.Parse('+string_literal(str(value))+')' if t.kind=='bigint' else 'null' if t.kind in ('text','unicode','ref','array','address') else ('true' if value else 'false') if t.kind=='bool' else ('long.MinValue' if value==-(1<<63) else str(value)+'L') if t.kind=='i64' else ('int.MinValue' if value==-(1<<31) else str(value))
            elif kind=='text': t=Type('text');expression='new string(new char[]{'+', '.join('(char)'+str(x) for x in op['units'])+'})'
            elif kind=='f64': t=Type('f64');expression='new F64(0x'+op['bits']+'UL)'
            elif kind=='f64Neg': t=Type('f64');expression='new F64('+v(op['value'])+'.Bits ^ 0x8000000000000000UL)'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expression=('_f64Compare' if t.kind=='bool' else '_f64Op')+'('+v(op['left'])+', '+v(op['right'])+', '+string_literal(kind)+')'
            elif kind=='bigintToIndex': t=Type('i32');expression='_bigIndex('+v(op['value'])+')'
            elif kind=='i64ToI32': t=Type('i32');expression='unchecked((int)'+v(op['value'])+')'
            elif kind=='i32ToI64': t=Type('i64');expression='(long)'+v(op['value'])
            elif kind=='i32ToBigint': t=Type('bigint');expression='new System.Numerics.BigInteger('+v(op['value'])+')'
            elif kind=='unicodeAtBig': t=Type('unicode');expression='_unicodeAtBig('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='bytes': t=Type('bytes');expression='new int[]{'+', '.join(str(x) for x in op['units'])+'}'
            elif kind=='bytesConcat': t=Type('bytes');expression='_unicodeConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='bytesLength': t=Type('i32');expression=v(op['text'])+'.Length'
            elif kind=='bytesToUnicode': t=Type('unicode');expression='(int[])'+v(op['text'])+'.Clone()'
            elif kind=='unicode': t=Type('unicode');expression='new int[]{'+', '.join(str(x) for x in op['points'])+'}'
            elif kind=='concat': t=Type('text');expression='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');expression='_text('+v(op['text'])+').Length'
            elif kind=='charAt': t=Type('i32');expression='_charAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textUnitAt': t=Type('text');expression='new string((char)_charAt('+v(op['text'])+', '+v(op['index'])+'), 1)'
            elif kind=='codePointLength': t=Type('i32');expression='_codePointLength('+v(op['text'])+')'
            elif kind=='codePointAt': t=Type('text');expression='_codePointAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textOrElse': t=Type('text');expression='('+v(op['text'])+' ?? '+v(op['fallback'])+')'
            elif kind=='textEquals': t=Type('bool');expression='string.Equals(_text('+v(op['left'])+'), '+v(op['right'])+', System.StringComparison.Ordinal)'
            elif kind=='unicodeConcat': t=Type('unicode');expression='_unicodeConcat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='unicodeLength': t=Type('i32');expression=v(op['text'])+'.Length'
            elif kind=='unicodeAt': t=Type('unicode');expression='_unicodeAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='unicodeEquals': t=Type('bool');expression='_unicodeEqual('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='exceptionNew': t=Type('exception');expression='new PException('+string_literal(op['name'])+', new string[]{'+', '.join(string_literal(x) for x in op['ancestors'])+'}, '+v(op['message'])+')'
            elif kind=='exceptionMessage': t=Type('unicode');expression=v(op['value'])+'.Message()'
            elif kind=='exceptionIs': t=Type('bool');expression='_matchesException('+v(op['value'])+', '+string_literal(op['name'])+')'
            elif kind=='dynamicBox': t=Type('dynamic');expression='new Dynamic('+string_literal(repr(scope[op['value']]))+', '+v(op['value'])+')'
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');expression='new Dynamic('+string_literal(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+', null)'
            elif kind=='jsFunctionNew':
                check='' if global_manifest is None else '_heap.RequireCallbackGraph('+string_literal(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_functionCapture'+str(sequence)+'_'+str(i);out.append(indent+'var '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_heap','_receiver']+['_args['+str(i)+']' for i in range(op['arity'])]+names)
                t=Type('dynamic');expression='_heap.JSFunctionNew('+str(op['arity'])+', (_receiver,_args) => { '+check+'return _f'+op['callee']+'('+args+'); }, '+str(len(names))+')'
            elif kind=='jsSymbolNew': t=Type('dynamic');expression='_heap.JSSymbolNew('+v(op['description'])+')'
            elif kind=='jsSymbolIterator': t=Type('dynamic');expression='_heap.JSSymbolIterator()'
            elif kind=='jsToPropertyKeyValue': t=Type('dynamic');expression='_heap.JSToPropertyKeyValue('+v(op['value'])+')'
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'JSObjectGetSymbol','jsObjectHasSymbol':'JSObjectHasSymbol','jsObjectHasOwnSymbol':'JSObjectHasSymbol','jsObjectDeleteSymbol':'JSObjectDeleteSymbol'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnSymbol' else ', false' if kind=='jsObjectHasSymbol' else '')+')'
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'JSObjectGetProperty','jsObjectHasProperty':'JSObjectHasProperty','jsObjectHasOwnProperty':'JSObjectHasProperty','jsObjectDeleteProperty':'JSObjectDeleteProperty'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnProperty' else ', false' if kind=='jsObjectHasProperty' else '')+')'
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                out.append(indent+'_heap.JSObjectSetProperty('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefinePropertyData' else ', false')+');');continue
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                out.append(indent+'_heap.JSObjectSetSymbol('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefineSymbolData' else ', false')+');');continue
            elif kind in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expression='_heap.'+('JSCallBuiltin' if kind=='jsCallBuiltin' else 'JSCall')+'('+v(op['function'])+', '+v(op['receiver'])+', new Dynamic[]{'+', '.join(v(x) for x in op['args'])+'})'
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');expression='_heap.JSObjectGetPrototype('+v(op['object'])+')'
            elif kind=='jsObjectNew': t=Type('jsobject');expression='_heap.JSObjectNew()'
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');expression='_heap.JS'+kind[2:]+'('+v(op['object'])+')'
            elif kind=='jsObjectSetIteratorSymbol': out.append(indent+'_heap.JSObjectSetIteratorSymbol('+v(op['object'])+', '+v(op['value'])+');');continue
            elif kind=='jsObjectDefineIteratorSymbol': out.append(indent+'_heap.JSObjectDefineIteratorSymbol('+v(op['object'])+', '+v(op['value'])+');');continue
            elif kind=='jsToObject': t=Type('jsobject');expression='_heap.JSToObject('+v(op['value'])+')'
            elif kind=='jsPrimitiveGet': t=Type('dynamic');expression='_heap.JSPrimitiveGet('+v(op['value'])+', '+v(op['key'])+')'
            elif kind=='jsPrimitiveGetReceiver': t=Type('dynamic');expression='_heap.JSPrimitiveGetReceiver('+v(op['value'])+', '+v(op['key'])+')'
            elif kind=='jsPrimitiveSetReceiver': t=Type('bool');expression='_heap.JSPrimitiveSetReceiver('+v(op['receiver'])+', '+v(op['key'])+', '+v(op['value'])+')'
            elif kind=='jsRequireObject': t=Type('jsobject');expression='_heap.JSRequireObject('+v(op['value'])+')'
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');expression='_heap.JSIteratorFromObject('+v(op['object'])+')'
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');expression='_heap.JSObjectDefaultPrototype()'
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if kind=='jsStrictEqual' else v(op['value']);expression='_heap.'+{'jsTruthy':'JSTruthy','jsTypeof':'JSTypeof','jsStrictEqual':'JSStrictEqual','jsToPropertyKey':'JSToPropertyKey'}[kind]+'('+args+')'
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'JSObjectGet','jsObjectHas':'JSObjectHas','jsObjectHasOwn':'JSObjectHas','jsObjectDelete':'JSObjectDelete'}[kind];expression='_heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwn' else ', false' if kind=='jsObjectHas' else '')+')'
            elif kind in ('jsObjectSet','jsObjectDefineData'): out.append(indent+'_heap.'+('JSObjectSet' if kind=='jsObjectSet' else 'JSObjectDefineData')+'('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+');');continue
            elif kind=='jsObjectGetReceiver': t=Type('dynamic');expression='_heap.JSObjectGetReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectSetReceiver': t=Type('bool');expression='_heap.JSObjectSetReceiver('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')'
            elif kind=='jsObjectDefineReceiverAccessor':
                check='' if global_manifest is None else '_heap.RequireCallbackGraph('+string_literal(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'var '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_heap','_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                getter='(_receiver) => { '+check+'return _f'+op['callee']+'('+args+'); }' if op['mode']=='get' else 'null'
                setter='(_receiver, _value) => { '+check+'_f'+op['callee']+'('+args+'); }' if op['mode']=='set' else 'null'
                out.append(indent+'_heap.JSObjectDefineReceiverAccessor('+v(op['object'])+', '+v(op['key'])+', '+string_literal(op['mode'])+', new JSReceiverCallable('+getter+', '+setter+', '+str(len(names))+', '+string_literal(op['thisMode'])+'));');continue
            elif kind=='jsObjectDefineForwardAccessor': out.append(indent+'_heap.JSObjectDefineForwardAccessor('+v(op['object'])+', '+v(op['key'])+', '+string_literal(op['mode'])+', '+v(op['field'])+');');continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                check='' if global_manifest is None else '_heap.RequireCallbackGraph('+string_literal(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessorCapture'+str(sequence)+'_'+str(i);out.append(indent+'var '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_heap','_receiver']+(['_value'] if op['mode']=='set' else [])+names)
                getter='(_receiver) => { '+check+'return _f'+op['callee']+'('+args+'); }' if op['mode']=='get' else 'null'
                setter='(_receiver, _value) => { '+check+'_f'+op['callee']+'('+args+'); }' if op['mode']=='set' else 'null'
                method={'jsObjectDefineCallableIteratorAccessor':'JSObjectDefineCallableIteratorAccessor','jsObjectDefineCallableAccessor':'JSObjectDefineCallableAccessor','jsObjectDefineCallableSymbolAccessor':'JSObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor':'JSObjectDefineCallablePropertyAccessor'}[kind];key='' if kind=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+', ';out.append(indent+'_heap.'+method+'('+v(op['object'])+', '+key+string_literal(op['mode'])+', new JSCallable('+getter+', '+setter+', '+str(len(names))+'));');continue
            elif kind=='jsObjectSetPrototype': out.append(indent+'_heap.JSSetPrototype('+v(op['object'])+', '+v(op['prototype'])+');');continue
            elif kind=='jsObjectSetLiteralPrototype': out.append(indent+'_heap.JSSetLiteralPrototype('+v(op['object'])+', '+v(op['prototype'])+');');continue
            elif kind=='jsIteratorNewUser':
                check='' if global_manifest is None else '_heap.RequireCallbackGraph('+string_literal(graph_id)+'); '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_iteratorCapture'+str(sequence)+'_'+str(i);out.append(indent+'var '+name+' = '+v(key)+';');names.append(name)
                args=', '.join(['_heap','_receiver']+names);next_fn='(_receiver) => { '+check+'return _f'+op['nextFunction']+'('+args+'); }';close_fn='null' if op['closeFunction'] is None else '(_receiver) => { '+check+'return _f'+op['closeFunction']+'('+args+'); }'
                t=Type('jsiterator');expression='_heap.JSUserIteratorNew('+v(op['receiver'])+', '+next_fn+', '+close_fn+', '+str(len(names))+')'
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expression='_heap.'+('JSObjectKeys' if kind=='jsObjectKeys' else 'JSObjectSymbolKeys')+'('+v(op['object'])+')'
            elif kind in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');expression='_heap.'+('JSIteratorNext' if kind=='jsIteratorNext' else 'JSIteratorDone')+'('+v(op['iterator'])+')'
            elif kind=='jsIteratorClose': out.append(indent+'_heap.JSIteratorClose('+v(op['iterator'])+');');continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)];allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                arguments=v(op['value'])+', new string[]{'+', '.join(string_literal(x) for x in tags)+'}, new string[]{'+', '.join(string_literal(x) for x in allowed)+'}'
                if kind=='dynamicRefIs': t=Type('bool');expression='_dynamicRefIs('+arguments+')'
                else: t=op['type'];expression='_dynamicRefUnbox('+arguments+')'
            elif kind=='dynamicIs': t=Type('bool');expression=v(op['value'])+'.Tag == '+string_literal(repr(op['type']))
            elif kind=='dynamicUnbox': t=op['type'];expression=cast(t,'_dynamicUnbox('+v(op['value'])+', '+string_literal(repr(t))+')')
            elif kind=='dictNew': t=Type('dict',element=op['element']);expression='_heap.DictNew('+string_literal(dict_kind(op['element']))+')'
            elif kind=='dictLength': t=Type('i32');expression='_heap.DictLength('+v(op['dict'])+')'
            elif kind=='dictKeyAt': t=Type('unicode');expression='_heap.DictKeyAt('+v(op['dict'])+', '+v(op['index'])+')'
            elif kind=='dictContains': t=Type('bool');expression='_heap.DictContains('+v(op['dict'])+', '+v(op['key'])+')'
            elif kind=='dictGet': t=scope[op['dict']].element;expression=cast(t,'_heap.DictGet('+v(op['dict'])+', '+v(op['key'])+')')
            elif kind=='dictSet': out.append(indent+'_heap.DictSet('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+');');continue
            elif kind=='dictDelete': out.append(indent+'_heap.DictDelete('+v(op['dict'])+', '+v(op['key'])+');');continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);expression='_heap.AddressArray('+v(op['array'])+', '+v(op['index'])+')'
            elif kind=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expression='_heap.AddressField('+v(op['object'])+', '+string_literal(op['field'])+')'
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);expression='_heap.AddressAdd('+v(op['address'])+', '+v(op['delta'])+')'
            elif kind=='addressLoad': t=scope[op['address']].element;expression=cast(t,'_heap.AddressLoad('+v(op['address'])+')')
            elif kind=='addressStore': out.append(indent+'_heap.AddressStore('+v(op['address'])+', '+v(op['value'])+');');continue
            elif kind in ('addressEq','addressLt','addressDiff'): t=Type('i64' if kind=='addressDiff' else 'bool');expression='_heap.Address'+{'addressEq':'Equal','addressLt':'Less','addressDiff':'Diff'}[kind]+'('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='addressInvalidate': out.append(indent+'_heap.AddressInvalidate('+v(op['base'])+');');continue
            elif kind=='arrayNew': t=Type('array',element=op['element']);typename(op['element']);expression='_heap.ArrayNew('+string_literal(op['element'].kind)+', '+v(op['length'])+')'
            elif kind=='arrayLength': t=Type('i32');expression='_heap.ArrayLength('+v(op['array'])+')'
            elif kind=='arrayLoad': t=scope[op['array']].element;expression=cast(t,'_heap.ArrayLoad('+v(op['array'])+', '+v(op['index'])+')')
            elif kind=='arrayAppend': out.append(indent+'_heap.ArrayAppend('+v(op['array'])+', '+v(op['value'])+');');continue
            elif kind=='arrayPop': out.append(indent+'_heap.ArrayPop('+v(op['array'])+');');continue
            elif kind=='arrayStore': out.append(indent+'_heap.ArrayStore('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+');');continue
            elif kind=='alloc':
                t=Type('ref',op['class']);keys=', '.join(string_literal(k) for k in op['fields']);values=', '.join(v(x) for x in op['fields'].values())
                expression='_heap.Allocate('+string_literal(op['class'])+', new string[]{'+keys+'}, new object[]{'+values+'})'
            elif kind=='load': t=classes[scope[op['object']].nominal][op['field']];expression=cast(t,'_heap.Load('+v(op['object'])+', '+string_literal(op['field'])+')')
            elif kind=='store': out.append(indent+'_heap.Store('+v(op['object'])+', '+string_literal(op['field'])+', '+v(op['value'])+');');continue
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                if operand.kind=='bigint':
                    a=v(op['left']);b=v(op['right']);expression='('+a+' '+{'eq':'==','lt':'<'}[kind]+' '+b+')' if kind in ('eq','lt') else '_bigDiv('+a+', '+b+', '+string_literal(kind)+')' if kind in ('floorDiv','mod') else '_big('+a+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+b+')'
                else: expression=('_unicodeEqual('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind in ('unicode','bytes') else ('string.Equals('+v(op['left'])+', '+v(op['right'])+', System.StringComparison.Ordinal)') if kind=='eq' and operand.kind=='text' else ('_div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')') if kind=='div' else ('unchecked(' if kind in ('add','sub','mul') else '(')+v(op['left'])+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[kind]+' '+v(op['right'])+')'
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'(_heap'+''.join(', '+v(x) for x in op['args'])+')'
                if kind=='callUnit': out.append(indent+expression+';');continue
            else: fail('UNSUPPORTED_FEATURE','C# 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = '+expression+';')
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','C# 0.2 explicit terminal return required')
        return out
    lines=['public static class Program {',
           '  public struct F64 { public readonly ulong Bits; public F64(ulong bits) { Bits=bits; } }',
           '  private static F64 _f64Op(F64 a,F64 b,string k) { double x=System.BitConverter.Int64BitsToDouble(unchecked((long)a.Bits)), y=System.BitConverter.Int64BitsToDouble(unchecked((long)b.Bits)); if(k=="f64Div" && y==0.0) throw new PThrow("python.ZeroDivisionError"); double z; switch(k) { case "f64Add": z=x+y; break; case "f64Sub": z=x-y; break; case "f64Mul": z=x*y; break; case "f64Div": z=x/y; break; default: throw new System.InvalidOperationException("INVALID_PROGRAM"); } return new F64(unchecked((ulong)System.BitConverter.DoubleToInt64Bits(z))); }',
           '  private static bool _f64Compare(F64 a,F64 b,string k) { double x=System.BitConverter.Int64BitsToDouble(unchecked((long)a.Bits)), y=System.BitConverter.Int64BitsToDouble(unchecked((long)b.Bits)); switch(k) { case "f64Eq": return x==y; case "f64Lt": return x<y; case "f64Le": return x<=y; case "f64Gt": return x>y; case "f64Ge": return x>=y; default: throw new System.InvalidOperationException("INVALID_PROGRAM"); } }','  public sealed class Result { public string Kind; public object Value; public object[] Events; }',
           '  public sealed class PException { public readonly string Type; private readonly string[] ancestors; private readonly int[] message; internal PException(string type,string[] ancestors,int[] message) { Type=type; this.ancestors=(string[])ancestors.Clone(); this.message=(int[])message.Clone(); } public string[] Ancestors() { return (string[])ancestors.Clone(); } public int[] Message() { return (int[])message.Clone(); } internal bool Matches(string name) { return Type==name || System.Array.IndexOf(ancestors,name)>=0; } }',
           '  private sealed class PThrow : System.Exception { public string Kind; public PException Payload; public PThrow(string kind) { Kind=kind; } public PThrow(PException payload) { Kind=payload.Type; Payload=payload; } }',
           '  private static bool _matchesException(PException e,string name) { return e.Matches(name); }',
           '  private static bool _matchesThrow(System.Exception e,string name) { var p=e as PThrow; return p!=null && p.Payload!=null ? p.Payload.Matches(name) : _matches(_exceptionType(e),name); }',
           '  private static string _exceptionType(System.Exception e) { var p=e as PThrow; if (p!=null) return p.Kind; if (e is System.DivideByZeroException) return "java.lang.ArithmeticException"; return null; }',
           '  private static bool _matches(string thrown, string caught) { while (thrown!=null) { if (thrown==caught) return true; switch (thrown) { case "javascript.TypeError": thrown="javascript.Error"; break; case "java.lang.ArithmeticException": case "java.lang.NullPointerException": case "java.lang.NegativeArraySizeException": thrown="java.lang.RuntimeException"; break; case "java.lang.ArrayIndexOutOfBoundsException": case "java.lang.StringIndexOutOfBoundsException": thrown="java.lang.IndexOutOfBoundsException"; break; case "java.lang.IndexOutOfBoundsException": thrown="java.lang.RuntimeException"; break; case "java.lang.RuntimeException": thrown="java.lang.Exception"; break; case "java.lang.Exception": thrown="java.lang.Throwable"; break; default: thrown=null; break; } } return false; }',
           '  internal sealed class Obj { public int Id; public string Kind; public Heap Owner; public System.Collections.Generic.Dictionary<string,object> Fields = new System.Collections.Generic.Dictionary<string,object>(); }',
           '  internal sealed class Addr { public Heap Owner; public object Base; public string Field, Kind; public long Offset; public int Epoch; }',
           '  internal sealed class Arr { public int Id; public string Kind; public Heap Owner; public System.Collections.Generic.List<object> Values; }',
           '  internal sealed class Dynamic { public readonly string Tag; public readonly object Value; public Dynamic(string tag,object value) { Tag=tag; Value=value; } }',
           '  internal sealed class JSSymbol { public int Id; public Heap Owner; }',
           '  internal sealed class JSObj { public int Id; public Heap Owner; public Dynamic Boxed; public string Intrinsic; public JSObj Prototype; public object IteratorSymbol; public System.Collections.Generic.List<JSSymbol> SymbolOrder=new System.Collections.Generic.List<JSSymbol>(); public System.Collections.Generic.Dictionary<JSSymbol,object> SymbolProperties=new System.Collections.Generic.Dictionary<JSSymbol,object>(); public System.Collections.Generic.Dictionary<string,object> Properties=new System.Collections.Generic.Dictionary<string,object>(); public System.Collections.Generic.List<string> Order=new System.Collections.Generic.List<string>(); public System.Collections.Generic.HashSet<string> NonEnumerable=new System.Collections.Generic.HashSet<string>(); }',
           '  internal sealed class JSBuiltin { public string Name; public Heap Owner; public JSBuiltin(string name,Heap owner) { Name=name; Owner=owner; } } internal sealed class JSUserFunction { public Heap Owner; public int Arity; public System.Func<JSObj,Dynamic[],Dynamic> Function; public JSUserFunction(Heap owner,int arity,System.Func<JSObj,Dynamic[],Dynamic> function) { Owner=owner; Arity=arity; Function=function; } } internal sealed class JSProtoAccessor {}',
           '  internal sealed class JSReceiverCallable { public System.Func<Dynamic,Dynamic> Getter; public System.Action<Dynamic,Dynamic> Setter; public int Captures; public string Mode; public JSReceiverCallable(System.Func<Dynamic,Dynamic> g,System.Action<Dynamic,Dynamic> s,int n,string m) { Getter=g; Setter=s; Captures=n; Mode=m; } }',
           '  internal sealed class JSCallable { public System.Func<JSObj,Dynamic> Getter; public System.Action<JSObj,Dynamic> Setter; public int Captures; public JSCallable(System.Func<JSObj,Dynamic> g,System.Action<JSObj,Dynamic> s,int n) { Getter=g; Setter=s; Captures=n; } }',
           '  internal sealed class JSAccessor { public object Getter,Setter; static int Size(object x) { return x==null ? 0 : x is string s ? s.Length : x is JSReceiverCallable r ? 1+r.Captures : 1+((JSCallable)x).Captures; } public int Units => Size(Getter)+Size(Setter); }',
           '  internal sealed class JSIter { public int Id; public Heap Owner; public System.Collections.Generic.List<string> Keys; public System.Collections.Generic.List<Dynamic> SymbolKeys; public JSObj Receiver; public System.Func<JSObj,Dynamic> Next,Close; public int Index; public bool Done; }',
           '  private static bool _dynamicRefIs(Dynamic x,string[] tags,string[] allowed) { return x!=null && System.Array.IndexOf(tags,x.Tag)>=0 && x.Value is Obj && System.Array.IndexOf(allowed,((Obj)x.Value).Kind)>=0; }',
           '  private static Obj _dynamicRefUnbox(Dynamic x,string[] tags,string[] allowed) { if(!_dynamicRefIs(x,tags,allowed)) throw new PThrow("python.TypeError"); return (Obj)x.Value; }',
           '  private static object _dynamicUnbox(Dynamic x,string tag) { if(x.Tag!=tag) throw new PThrow("python.TypeError"); return x.Value; }',
           '  internal sealed class Dict { public int Id; public string Kind; public System.Collections.Generic.Dictionary<string,object> Values=new System.Collections.Generic.Dictionary<string,object>(); public System.Collections.Generic.List<string> Order=new System.Collections.Generic.List<string>(); public System.Collections.Generic.HashSet<string> NonEnumerable=new System.Collections.Generic.HashSet<string>(); }',
           '  internal sealed class Heap {',
           '    public string CallbackGraph; public void RequireCallbackGraph(string graph) { if(CallbackGraph!=graph) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: shared JavaScript callback function graph mismatch"); }',
           '    private int jsIteratorUnits=0, jsAccessorUnits=0, jsFunctionUnits=0; private JSObj jsDefaultPrototype=null;',
           '    public string JSKind(Dynamic d) { if(d==null) throw new System.ArgumentException(); '+''.join('if(d.Tag=='+string_literal(repr(Type(kind)))+') { '+('var o=d.Value as JSObj; if(o==null || o.Owner!=this) throw new System.ArgumentException(); ' if kind=='jsobject' else '')+'return '+string_literal(kind)+'; } ' for kind in ('jsundefined','jsnull','jsobject','bool','i32','f64','bigint','text'))+'if(d.Tag=='+string_literal(repr(Type('jssymbol')))+') { var symbol=d.Value as JSSymbol; if(symbol==null || symbol.Owner!=this) throw new System.ArgumentException("foreign symbol"); return "jssymbol"; } if(d.Tag=='+string_literal(repr(Type('jsfunction')))+') { var f=d.Value as JSBuiltin; var u=d.Value as JSUserFunction; if(f!=null && f.Owner==this || u!=null && u.Owner==this) return "jsfunction"; throw new System.ArgumentException("foreign function"); } throw new System.ArgumentException("unsupported JavaScript value"); }',
           '    public bool JSTruthy(Dynamic d) { switch(JSKind(d)) { case "jsundefined": case "jsnull": return false; case "jsobject": case "jsfunction": case "jssymbol": return true; case "bool": return (bool)d.Value; case "i32": return (int)d.Value!=0; case "bigint": return !((System.Numerics.BigInteger)d.Value).IsZero; case "text": return !string.IsNullOrEmpty((string)d.Value); case "f64": double n=System.BitConverter.Int64BitsToDouble(unchecked((long)((F64)d.Value).Bits)); return n!=0 && !double.IsNaN(n); default: throw new System.ArgumentException(); } }',
           '    public string JSTypeof(Dynamic d) { switch(JSKind(d)) { case "jsundefined": return "undefined"; case "jsnull": case "jsobject": return "object"; case "jsfunction": return "function"; case "jssymbol": return "symbol"; case "bool": return "boolean"; case "i32": case "f64": return "number"; case "bigint": return "bigint"; case "text": return "string"; default: throw new System.ArgumentException(); } }',
           '    public string JSToPropertyKey(Dynamic d) { switch(JSKind(d)) { case "jsundefined": return "undefined"; case "jsnull": return "null"; case "bool": return (bool)d.Value ? "true" : "false"; case "i32": return ((int)d.Value).ToString(System.Globalization.CultureInfo.InvariantCulture); case "bigint": return ((System.Numerics.BigInteger)d.Value).ToString(System.Globalization.CultureInfo.InvariantCulture); case "text": return (string)d.Value; default: throw new System.ArgumentException("unsupported property key conversion"); } }',
           '    public bool JSStrictEqual(Dynamic a,Dynamic b) { string ak=JSKind(a),bk=JSKind(b); if((ak=="i32" || ak=="f64") && (bk=="i32" || bk=="f64")) { double x=ak=="i32"?(int)a.Value:System.BitConverter.Int64BitsToDouble(unchecked((long)((F64)a.Value).Bits)); double y=bk=="i32"?(int)b.Value:System.BitConverter.Int64BitsToDouble(unchecked((long)((F64)b.Value).Bits)); return x==y; } if(ak!=bk) return false; if(ak=="jsundefined" || ak=="jsnull") return true; return (ak=="jsobject" || ak=="jsfunction" || ak=="jssymbol") ? object.ReferenceEquals(a.Value,b.Value) : object.Equals(a.Value,b.Value); }',
           '    public Dynamic JSFunctionNew(int arity,System.Func<JSObj,Dynamic[],Dynamic> function,int captures) { if(sequence>=10000 || (long)jsFunctionUnits+1+captures>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); int id=++sequence; var f=new JSUserFunction(this,arity,function); jsFunctionUnits+=1+captures; Log("js_function_new",id); return new Dynamic('+string_literal(repr(Type('jsfunction')))+',f); }',
           '    public Dynamic JSCall(Dynamic fn,Dynamic receiver,Dynamic[] args) { if(JSKind(fn)!="jsfunction") throw new PThrow("javascript.TypeError"); if(fn.Value is JSBuiltin) return JSCallBuiltin(fn,receiver,args); var f=(JSUserFunction)fn.Value; if(JSKind(receiver)!="jsobject") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript user function receiver"); var passed=new Dynamic[f.Arity]; for(int i=0;i<passed.Length;i++) passed[i]=i<args.Length ? args[i] : new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); return f.Function((JSObj)receiver.Value,passed); }',
           '    public Dynamic JSCallBuiltin(Dynamic fn,Dynamic receiver,Dynamic[] args) { string fk=JSKind(fn),rk=JSKind(receiver); if(fk!="jsfunction") throw new PThrow("javascript.TypeError"); if(!(fn.Value is JSBuiltin)) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: builtin call target"); string name=((JSBuiltin)fn.Value).Name; Dynamic arg=args.Length==0 ? new Dynamic('+string_literal(repr(Type('jsundefined')))+',null) : args[0]; System.Func<bool,Dynamic> boolean=x=>new Dynamic('+string_literal(repr(Type('bool')))+',x); if(name.Contains("#")) { var parts=name.Split(new char[]{(char)35},2); string category=parts[0], method=parts[1], kind=rk; Dynamic actual=receiver; if(rk=="jsobject") { var o=(JSObj)receiver.Value; if(o.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype receiver"); if(o.Boxed==null) throw new PThrow("javascript.TypeError"); actual=o.Boxed; kind=JSKind(actual); } bool matches=category=="String" && kind=="text" || category=="Boolean" && kind=="bool" || category=="Number" && (kind=="i32" || kind=="f64") || category=="BigInt" && kind=="bigint"; if(!matches) throw new PThrow("javascript.TypeError"); if(method=="valueOf") return actual; if(method!="toString") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE"); if((category=="Number" || category=="BigInt") && args.Length>0) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript numeric toString radix"); if(kind=="text") return actual; if(kind=="f64") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript Number toString f64"); string result=kind=="bool" ? ((bool)actual.Value ? "true" : "false") : System.Convert.ToString(actual.Value,System.Globalization.CultureInfo.InvariantCulture); return new Dynamic('+string_literal(repr(Type('text')))+',result); } if(name=="isPrototypeOf") { if(JSKind(arg)!="jsobject") return boolean(false); if(rk=="jsnull" || rk=="jsundefined") throw new PThrow("javascript.TypeError"); if(rk!="jsobject") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: primitive receiver boxing"); for(var x=((JSObj)arg.Value).Prototype;x!=null;x=x.Prototype) if(object.ReferenceEquals(x,receiver.Value)) return boolean(true); return boolean(false); } if(name=="toString") { if(rk=="jssymbol") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript symbol builtin receiver"); var labels=new System.Collections.Generic.Dictionary<string,string>{{"jsnull","Null"},{"jsundefined","Undefined"},{"jsobject","Object"},{"jsfunction","Function"},{"bool","Boolean"},{"i32","Number"},{"f64","Number"},{"bigint","BigInt"},{"text","String"}}; string label=labels[rk]; if(rk=="jsobject") { var o=(JSObj)receiver.Value; label=o.Intrinsic ?? (o.Boxed!=null ? labels[JSKind(o.Boxed)] : "Object"); } return new Dynamic('+string_literal(repr(Type('text')))+',"[object "+label+"]"); } if(rk=="jsnull" || rk=="jsundefined") throw new PThrow("javascript.TypeError"); if(rk!="jsobject") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: primitive receiver boxing"); if(name=="valueOf") return receiver; if(name=="hasOwnProperty" || name=="propertyIsEnumerable") { string key=JSToPropertyKey(arg); var o=(JSObj)receiver.Value; JSVisible(o); Log("js_property_has",o.Id); return boolean(o.Properties.ContainsKey(key) && (name=="hasOwnProperty" || !o.NonEnumerable.Contains(key))); } throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript builtin function call"); }',
           '    public JSObj JSObjectNew() { if(sequence>=10000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var o=new JSObj { Id=++sequence,Owner=this }; Log("js_object_new",o.Id); return o; }',
           '    private readonly System.Collections.Generic.Dictionary<string,JSObj> jsPrimitivePrototypes=new System.Collections.Generic.Dictionary<string,JSObj>(); private void JSVisible(JSObj o) { if(o.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript primitive prototype property"); } private void JSRejectWrapperMutation(JSObj o) { if(o.Boxed!=null || o.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript wrapper mutation or descriptor"); }',
           '    private void JSVisibleKey(JSObj o,string key) { if(o.Intrinsic==null || o.Properties.ContainsKey(key)) return; var names=new System.Collections.Generic.Dictionary<string,System.Collections.Generic.HashSet<string>>{'+', '.join('{'+string_literal(k)+',new System.Collections.Generic.HashSet<string>{'+', '.join(string_literal(n) for n in v)+'}}' for k,v in PRIMITIVE_PROTOTYPE_NAMES.items())+'}; System.Collections.Generic.HashSet<string> values; if(!names.TryGetValue(o.Intrinsic,out values) || values.Contains(key)) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript primitive prototype descriptor"); } private bool JSWrapperFixed(JSObj o,string key) { if(o.Boxed==null || JSKind(o.Boxed)!="text") return false; if(key=="length") return true; if(key.Length==0 || key.Length>7 || key.Length>1 && key[0]==48) return false; int index=0; foreach(char c in key) { if(c<48 || c>57) return false; index=index*10+c-48; } return index<((string)o.Boxed.Value).Length; } private void JSCheckWrapperKey(JSObj o,string key) { if(o.Intrinsic!=null || JSWrapperFixed(o,key)) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript fixed wrapper descriptor"); }',
           '    int jsSymbolUnits=0; JSSymbol jsIteratorSymbol; public Dynamic JSSymbolNew(Dynamic description) { string kind=JSKind(description); if(kind=="jssymbol") throw new PThrow("javascript.TypeError"); string desc=kind=="jsundefined" ? null : JSToPropertyKey(description); int units=desc==null ? 0 : desc.Length; if((long)jsSymbolUnits+units>1000000 || sequence>=10000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var symbol=new JSSymbol { Id=++sequence,Owner=this }; jsSymbolUnits+=units; Log("js_symbol_new",symbol.Id); return new Dynamic('+string_literal(repr(Type('jssymbol')))+',symbol); } public Dynamic JSSymbolIterator() { if(jsIteratorSymbol==null) jsIteratorSymbol=(JSSymbol)JSSymbolNew(new Dynamic('+string_literal(repr(Type('text')))+',"Symbol.iterator")).Value; return new Dynamic('+string_literal(repr(Type('jssymbol')))+',jsIteratorSymbol); } public Dynamic JSToPropertyKeyValue(Dynamic value) { return JSKind(value)=="jssymbol" ? value : new Dynamic('+string_literal(repr(Type('text')))+',JSToPropertyKey(value)); } private JSSymbol JSSymbolKey(Dynamic key) { if(JSKind(key)!="jssymbol") throw new System.ArgumentException("invalid symbol key"); return (JSSymbol)key.Value; }',
           '    public Dynamic JSObjectGetProperty(JSObj o,Dynamic k) { var t=JSKind(k); if(t=="jssymbol") return JSObjectGetSymbol(o,k); if(t=="text") return JSObjectGet(o,(string)k.Value); throw new System.ArgumentException(); } public bool JSObjectHasProperty(JSObj o,Dynamic k,bool own) { var t=JSKind(k); if(t=="jssymbol") return JSObjectHasSymbol(o,k,own); if(t=="text") return JSObjectHas(o,(string)k.Value,own); throw new System.ArgumentException(); } public bool JSObjectDeleteProperty(JSObj o,Dynamic k) { var t=JSKind(k); if(t=="jssymbol") return JSObjectDeleteSymbol(o,k); if(t=="text") return JSObjectDelete(o,(string)k.Value); throw new System.ArgumentException(); } public void JSObjectSetProperty(JSObj o,Dynamic k,Dynamic v,bool define) { var t=JSKind(k); if(t=="jssymbol") { JSObjectSetSymbol(o,k,v,define); return; } if(t=="text") { if(define) JSObjectDefineData(o,(string)k.Value,v); else JSObjectSet(o,(string)k.Value,v); return; } throw new System.ArgumentException(); } public void JSObjectDefineCallablePropertyAccessor(JSObj o,Dynamic k,string mode,JSCallable callback) { var t=JSKind(k); if(t=="jssymbol") { JSObjectDefineCallableSymbolAccessor(o,k,mode,callback); return; } if(t=="text") { JSObjectDefineCallableAccessor(o,(string)k.Value,mode,callback); return; } throw new System.ArgumentException(); }',
           '    public Dynamic JSObjectGetSymbol(JSObj o,Dynamic key) { var symbol=JSSymbolKey(key); if(symbol==jsIteratorSymbol) return JSObjectGetIteratorSymbol(o); JSCheck(o); for(var x=o;x!=null;x=x.Prototype) { if(x.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); object p; if(x.SymbolProperties.TryGetValue(symbol,out p)) { Log("js_symbol_get",o.Id,symbol.Id); var a=p as JSAccessor; if(a!=null) return a.Getter==null ? new Dynamic('+string_literal(repr(Type('jsundefined')))+',null) : ((JSCallable)a.Getter).Getter(o); return (Dynamic)p; } } Log("js_symbol_get",o.Id,symbol.Id); return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); } public bool JSObjectHasSymbol(JSObj o,Dynamic key,bool own) { var symbol=JSSymbolKey(key); if(symbol==jsIteratorSymbol) return own ? JSObjectHasOwnIteratorSymbol(o) : JSObjectHasIteratorSymbol(o); JSCheck(o); bool found=false; for(var x=o;x!=null;x=own ? null : x.Prototype) { if(x.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); if(x.SymbolProperties.ContainsKey(symbol)) { found=true; break; } } Log("js_symbol_has",o.Id,symbol.Id,own); return found; }',
           '    public void JSObjectSetSymbol(JSObj o,Dynamic key,Dynamic value,bool define) { var symbol=JSSymbolKey(key); if(symbol==jsIteratorSymbol) { if(define) JSObjectDefineIteratorSymbol(o,value); else JSObjectSetIteratorSymbol(o,value); return; } JSCheck(o); JSRejectWrapperMutation(o); if(!define) for(var x=o;x!=null;x=x.Prototype) { if(x.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript primitive prototype symbol"); object p; if(x.SymbolProperties.TryGetValue(symbol,out p)) { var a=p as JSAccessor; if(a!=null) { Log("js_symbol_set",o.Id,symbol.Id); if(a.Setter!=null) JSReceiverSet(a.Setter,new Dynamic('+string_literal(repr(Type('jsobject')))+',o),value); return; } break; } } object old; bool fresh=!o.SymbolProperties.TryGetValue(symbol,out old); if(fresh && (o.Properties.Count+o.SymbolProperties.Count+(o.IteratorSymbol==null?0:1)>=1000000 || (long)keyUnits+1>1000000)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log(define?"js_symbol_define":"js_symbol_set",o.Id,symbol.Id); o.SymbolProperties[symbol]=value; if(fresh) { keyUnits++; o.SymbolOrder.Add(symbol); } else if(old is JSAccessor) jsAccessorUnits-=((JSAccessor)old).Units; } public bool JSObjectDeleteSymbol(JSObj o,Dynamic key) { var symbol=JSSymbolKey(key); if(symbol==jsIteratorSymbol) return JSObjectDeleteIteratorSymbol(o); JSCheck(o); JSRejectWrapperMutation(o); Log("js_symbol_delete",o.Id,symbol.Id); object old; if(o.SymbolProperties.TryGetValue(symbol,out old)) { o.SymbolProperties.Remove(symbol); o.SymbolOrder.Remove(symbol); keyUnits--; if(old is JSAccessor) jsAccessorUnits-=((JSAccessor)old).Units; } return true; }',
           '    public void JSObjectDefineCallableSymbolAccessor(JSObj o,Dynamic key,string mode,JSCallable callback) { var symbol=JSSymbolKey(key); if(symbol==jsIteratorSymbol) { JSObjectDefineCallableIteratorAccessor(o,mode,callback); return; } JSCheck(o); JSRejectWrapperMutation(o); object old; bool fresh=!o.SymbolProperties.TryGetValue(symbol,out old); if(fresh && (o.Properties.Count+o.SymbolProperties.Count+(o.IteratorSymbol==null?0:1)>=1000000 || (long)keyUnits+1>1000000)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var prior=old as JSAccessor ?? new JSAccessor(); var next=new JSAccessor { Getter=mode=="get" ? (object)callback : prior.Getter,Setter=mode=="set" ? (object)callback : prior.Setter }; if((long)jsAccessorUnits-prior.Units+next.Units>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("js_symbol_accessor",o.Id,symbol.Id,mode); o.SymbolProperties[symbol]=next; if(fresh) { keyUnits++; o.SymbolOrder.Add(symbol); } jsAccessorUnits+=next.Units-prior.Units; }',
           '    public JSObj JSPrimitivePrototype(string category) { JSObj proto; if(!jsPrimitivePrototypes.TryGetValue(category,out proto)) { var root=JSObjectDefaultPrototype(); if(keyUnits+15>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); proto=JSObjectNew(); proto.Prototype=root; proto.Intrinsic=category; foreach(var method in new string[]{"toString","valueOf"}) { proto.Properties[method]=new JSBuiltin(category+"#"+method,this); proto.Order.Add(method); proto.NonEnumerable.Add(method); } keyUnits+=15; jsPrimitivePrototypes[category]=proto; } return proto; }',
           '    public Dynamic JSReceiverThis(JSReceiverCallable callback,Dynamic receiver) { var kind=JSKind(receiver); if(callback.Mode=="sloppy" && kind!="jsobject") { if(kind=="jsnull" || kind=="jsundefined") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: sloppy global this"); return new Dynamic('+string_literal(repr(Type('jsobject')))+',JSToObject(receiver)); } return receiver; }',
           '    public Dynamic JSReceiverGet(object callback,Dynamic receiver) { var dynamicCallback=callback as JSReceiverCallable; if(dynamicCallback!=null) return dynamicCallback.Getter(JSReceiverThis(dynamicCallback,receiver)); if(JSKind(receiver)!="jsobject") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: legacy primitive receiver"); return ((JSCallable)callback).Getter((JSObj)receiver.Value); }',
           '    public void JSReceiverSet(object callback,Dynamic receiver,Dynamic value) { var dynamicCallback=callback as JSReceiverCallable; if(dynamicCallback!=null) { dynamicCallback.Setter(JSReceiverThis(dynamicCallback,receiver),value); return; } if(JSKind(receiver)!="jsobject") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: legacy primitive receiver"); ((JSCallable)callback).Setter((JSObj)receiver.Value,value); }',
           '    public void JSObjectDefineReceiverAccessor(JSObj o,string key,string mode,JSReceiverCallable callback) { bool fresh=JSPropertyFresh(o,key); object old; o.Properties.TryGetValue(key,out old); var prior=old as JSAccessor ?? new JSAccessor(); var next=new JSAccessor { Getter=mode=="get" ? (object)callback : prior.Getter, Setter=mode=="set" ? (object)callback : prior.Setter }; if((long)jsAccessorUnits-prior.Units+next.Units>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("js_accessor_define",o.Id); o.Properties[key]=next; o.NonEnumerable.Remove(key); if(fresh) { o.Order.Add(key); keyUnits+=key.Length; } jsAccessorUnits+=next.Units-prior.Units; }',
           '    public Dynamic JSObjectGetReceiver(JSObj o,string key,Dynamic receiver) { JSCheck(o); var kind=JSKind(receiver); for(var x=o;x!=null;x=x.Prototype) { JSVisibleKey(x,key); object p; if(!x.Properties.TryGetValue(key,out p)) continue; Log("js_property_get",o.Id); if(p is JSBuiltin) return new Dynamic('+string_literal(repr(Type('jsfunction')))+',p); if(p is JSProtoAccessor) { if(kind!="jsobject") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: primitive prototype receiver"); var parent=((JSObj)receiver.Value).Prototype; return parent==null ? new Dynamic('+string_literal(repr(Type('jsnull')))+',null) : new Dynamic('+string_literal(repr(Type('jsobject')))+',parent); } var a=p as JSAccessor; if(a!=null) { if(a.Getter==null) return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); if(a.Getter is string) { if(kind!="jsobject") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: legacy primitive receiver"); return JSObjectGet((JSObj)receiver.Value,(string)a.Getter); } return JSReceiverGet(a.Getter,receiver); } return (Dynamic)p; } Log("js_property_get",o.Id); return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); }',
           '    public bool JSObjectSetReceiver(JSObj o,string key,Dynamic value,Dynamic receiver) { JSCheck(o); var kind=JSKind(receiver); JSKind(value); for(var x=o;x!=null;x=x.Prototype) { JSVisibleKey(x,key); object p; if(!x.Properties.TryGetValue(key,out p)) continue; if(p is JSProtoAccessor) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: prototype receiver"); var a=p as JSAccessor; if(a!=null) { Log("js_property_set",o.Id); if(a.Setter==null) return false; if(a.Setter is string) { if(kind!="jsobject") throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: legacy primitive receiver"); JSObjectSet((JSObj)receiver.Value,(string)a.Setter,value); } else JSReceiverSet(a.Setter,receiver,value); return true; } break; } if(kind!="jsobject") return false; var target=(JSObj)receiver.Value; object prior; target.Properties.TryGetValue(key,out prior); if(prior is JSAccessor || prior is JSProtoAccessor) return false; if(prior is JSBuiltin) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: builtin descriptor"); bool nonEnumerable=target.NonEnumerable.Contains(key); JSObjectDefineData(target,key,value); if(nonEnumerable) target.NonEnumerable.Add(key); return true; }',
           '    public string JSPrimitiveCategory(string kind) { var category=kind=="text" ? "String" : kind=="bool" ? "Boolean" : kind=="i32" || kind=="f64" ? "Number" : kind=="bigint" ? "BigInt" : null; if(category==null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: primitive prototype"); return category; }',
           '    public bool JSPrimitiveFixed(Dynamic value,string key) { if(JSKind(value)!="text") return false; var str=(string)value.Value; if(key=="length") return true; if(key.Length==0 || key.Length>7 || key.Length>1 && key[0]==48) return false; int index=0; foreach(char c in key) { if(c<48 || c>57) return false; index=index*10+c-48; } return index<str.Length; }',
           '    public Dynamic JSPrimitiveGetReceiver(Dynamic value,string key) { var kind=JSKind(value); if(kind=="jsobject") return JSObjectGet((JSObj)value.Value,key); if(kind=="jsnull" || kind=="jsundefined") throw new PThrow("javascript.TypeError"); if(JSPrimitiveFixed(value,key)) { var str=(string)value.Value; if(key=="length") return new Dynamic('+string_literal(repr(Type('i32')))+',str.Length); int index=0; foreach(char c in key) index=index*10+c-48; return new Dynamic('+string_literal(repr(Type('text')))+',str[index].ToString()); } return JSObjectGetReceiver(JSPrimitivePrototype(JSPrimitiveCategory(kind)),key,value); }',
           '    public bool JSPrimitiveSetReceiver(Dynamic receiver,string key,Dynamic value) { var kind=JSKind(receiver); JSKind(value); if(kind=="jsobject") return JSObjectSetReceiver((JSObj)receiver.Value,key,value,receiver); if(kind=="jsnull" || kind=="jsundefined") throw new PThrow("javascript.TypeError"); if(JSPrimitiveFixed(receiver,key)) return false; return JSObjectSetReceiver(JSPrimitivePrototype(JSPrimitiveCategory(kind)),key,value,receiver); }',
           '    public JSObj JSToObject(Dynamic value) { string kind=JSKind(value); if(kind=="jsobject") return (JSObj)value.Value; if(kind=="jsnull" || kind=="jsundefined") throw new PThrow("javascript.TypeError"); string category=kind=="text" ? "String" : kind=="bool" ? "Boolean" : kind=="i32" || kind=="f64" ? "Number" : kind=="bigint" ? "BigInt" : null; if(category==null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript primitive wrapper type"); string str=kind=="text" ? (string)value.Value : null; int units=0; if(str!=null) { if(str.Length+1>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); for(int i=0;i<str.Length;i++) units+=i.ToString(System.Globalization.CultureInfo.InvariantCulture).Length; if((long)keyUnits+units+6>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); } JSObj proto=JSPrimitivePrototype(category); if(str!=null && (long)keyUnits+units+6>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var o=JSObjectNew(); o.Prototype=proto; o.Boxed=value; if(str!=null) { o.Properties["length"]=new Dynamic('+string_literal(repr(Type('i32')))+',str.Length); o.Order.Add("length"); o.NonEnumerable.Add("length"); for(int i=0;i<str.Length;i++) { var key=i.ToString(System.Globalization.CultureInfo.InvariantCulture); o.Properties[key]=new Dynamic('+string_literal(repr(Type('text')))+',str[i].ToString()); o.Order.Add(key); } keyUnits+=units+6; } return o; }',
           '    public JSObj JSObjectDefaultPrototype() { if(jsDefaultPrototype!=null) return jsDefaultPrototype; string[] names={"constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"}; int units=0; foreach(var name in names) units+=name.Length; if((long)keyUnits+units>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var o=JSObjectNew(); foreach(var name in names) { o.Properties[name]=name=="__proto__" ? (object)new JSProtoAccessor() : new JSBuiltin(name,this); o.Order.Add(name); o.NonEnumerable.Add(name); } keyUnits+=units; jsDefaultPrototype=o; return o; }',
           '    private void JSCheck(JSObj o) { if(o==null || o.Owner!=this) throw new System.ArgumentException("foreign JavaScript object"); }',
           '    public void JSSetPrototype(JSObj o,Dynamic v) { JSCheck(o); if(o.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation"); string kind=JSKind(v); JSObj p=kind=="jsobject" ? (JSObj)v.Value : null; if(p==null && kind!="jsnull") throw new PThrow("javascript.TypeError"); if(o==jsDefaultPrototype && p!=o.Prototype) throw new PThrow("javascript.TypeError"); for(var x=p;x!=null;x=x.Prototype) if(x==o) throw new PThrow("javascript.TypeError"); Log("js_prototype_set",o.Id); o.Prototype=p; }',
           '    public void JSSetLiteralPrototype(JSObj o,Dynamic value) { JSCheck(o); if(o.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation"); string k=JSKind(value); if(k=="jsobject" || k=="jsnull") JSSetPrototype(o,value); }',
           '    public Dynamic JSObjectGet(JSObj o,string key,int depth=0) { if(depth>128) throw new System.InvalidOperationException("RESOURCE_LIMIT"); JSCheck(o); for(var x=o;x!=null;x=x.Prototype) { JSVisibleKey(x,key); object v; if(x.Properties.TryGetValue(key,out v)) { Log("js_property_get",o.Id); if(v is JSBuiltin) return new Dynamic('+string_literal(repr(Type('jsfunction')))+',v); if(v is JSProtoAccessor) return o.Prototype==null ? new Dynamic('+string_literal(repr(Type('jsnull')))+',null) : new Dynamic('+string_literal(repr(Type('jsobject')))+',o.Prototype); var a=v as JSAccessor; if(a!=null) return a.Getter==null ? new Dynamic('+string_literal(repr(Type('jsundefined')))+',null) : a.Getter is string field ? JSObjectGet(o,field,depth+1) : JSReceiverGet(a.Getter,new Dynamic('+string_literal(repr(Type('jsobject')))+',o)); return (Dynamic)v; } } Log("js_property_get",o.Id); return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); }',
           '    public bool JSObjectHas(JSObj o,string key,bool own) { JSCheck(o); bool found=false; for(var x=o;x!=null;x=own ? null : x.Prototype) { JSVisibleKey(x,key); if(x.Properties.ContainsKey(key)) { found=true; break; } } Log("js_property_has",o.Id); return found; }',
           '    private bool JSPropertyFresh(JSObj o,string key) { JSCheck(o); JSCheckWrapperKey(o,key); bool fresh=!o.Properties.ContainsKey(key); if(fresh && (o.Properties.Count+o.SymbolProperties.Count+(o.IteratorSymbol==null?0:1)>=1000000 || (long)keyUnits+key.Length>1000000)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); return fresh; }',
           '    public void JSObjectSet(JSObj o,string key,Dynamic value,int depth=0) { if(depth>128) throw new System.InvalidOperationException("RESOURCE_LIMIT"); JSCheck(o); if(o.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript intrinsic prototype mutation"); JSRejectWrapperMutation(o); for(var x=o;x!=null;x=x.Prototype) { JSVisibleKey(x,key); object p; if(x.Properties.TryGetValue(key,out p)) { if(p is JSProtoAccessor) { Log("js_property_set",o.Id); string kind=JSKind(value); if(kind=="jsobject" || kind=="jsnull") JSSetPrototype(o,value); return; } var a=p as JSAccessor; if(a!=null) { Log("js_property_set",o.Id); if(a.Setter is string field) JSObjectSet(o,field,value,depth+1); else if(a.Setter!=null) ((JSCallable)a.Setter).Setter(o,value); return; } break; } } bool fresh=JSPropertyFresh(o,key); Log("js_property_set",o.Id); o.Properties[key]=value; if(fresh) { o.Order.Add(key); keyUnits+=key.Length; } }',
           '    public void JSObjectDefineData(JSObj o,string key,Dynamic value) { bool fresh=JSPropertyFresh(o,key); object old; o.Properties.TryGetValue(key,out old); Log("js_property_define",o.Id); o.Properties[key]=value; o.NonEnumerable.Remove(key); if(fresh) { o.Order.Add(key); keyUnits+=key.Length; } var a=old as JSAccessor; if(a!=null) jsAccessorUnits-=a.Units; }',
           '    public void JSObjectDefineForwardAccessor(JSObj o,string key,string mode,string field) { bool fresh=JSPropertyFresh(o,key); object old; o.Properties.TryGetValue(key,out old); var prior=old as JSAccessor ?? new JSAccessor(); var next=new JSAccessor { Getter=mode=="get" ? field : prior.Getter, Setter=mode=="set" ? field : prior.Setter }; if((long)jsAccessorUnits-prior.Units+next.Units>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("js_accessor_define",o.Id); o.Properties[key]=next; o.NonEnumerable.Remove(key); if(fresh) { o.Order.Add(key); keyUnits+=key.Length; } jsAccessorUnits+=next.Units-prior.Units; }',
           '    public void JSObjectDefineCallableAccessor(JSObj o,string key,string mode,JSCallable callback) { bool fresh=JSPropertyFresh(o,key); object old; o.Properties.TryGetValue(key,out old); var prior=old as JSAccessor ?? new JSAccessor(); var next=new JSAccessor { Getter=mode=="get" ? (object)callback : prior.Getter, Setter=mode=="set" ? (object)callback : prior.Setter }; if((long)jsAccessorUnits-prior.Units+next.Units>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("js_accessor_define",o.Id); o.Properties[key]=next; o.NonEnumerable.Remove(key); if(fresh) { o.Order.Add(key); keyUnits+=key.Length; } jsAccessorUnits+=next.Units-prior.Units; }',
           '    public bool JSObjectDelete(JSObj o,string key) { JSCheck(o); if(o.Intrinsic!=null) throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript intrinsic descriptor"); Log("js_property_delete",o.Id); if(JSWrapperFixed(o,key)) return false; object old; if(o.Properties.TryGetValue(key,out old)) { o.Properties.Remove(key); o.Order.Remove(key); o.NonEnumerable.Remove(key); keyUnits-=key.Length; var a=old as JSAccessor; if(a!=null) jsAccessorUnits-=a.Units; } return true; }',
           '    private long JSIndex(string key) { if(key.Length==0 || key.Length>10 || key.Length>1 && key[0]==\'0\') return -1; long n=0; foreach(char c in key) { if(c<\'0\' || c>\'9\') return -1; n=n*10+(c-\'0\'); } return n<4294967295L ? n : -1; }',
           '    public JSIter JSObjectSymbolKeys(JSObj o) { JSCheck(o); JSVisible(o); var keys=new System.Collections.Generic.List<Dynamic>(); foreach(var symbol in o.SymbolOrder) keys.Add(symbol==null ? JSSymbolIterator() : new Dynamic('+string_literal(repr(Type('jssymbol')))+',symbol)); if(sequence>=10000 || (long)jsIteratorUnits+keys.Count>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var it=new JSIter { Id=++sequence, Owner=this, Keys=new System.Collections.Generic.List<string>(), SymbolKeys=keys }; jsIteratorUnits+=keys.Count; Log("js_symbol_keys_iterator",o.Id); return it; }',
           '    public JSIter JSObjectKeys(JSObj o) { JSCheck(o); JSVisible(o); var numeric=new System.Collections.Generic.List<string>(); var other=new System.Collections.Generic.List<string>(); long units=0; foreach(var k in o.Order) { if(o.NonEnumerable.Contains(k)) continue; units+=k.Length+1L; if(JSIndex(k)>=0) numeric.Add(k); else other.Add(k); } if(sequence>=10000 || jsIteratorUnits+units>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); numeric.Sort((a,b)=>JSIndex(a).CompareTo(JSIndex(b))); numeric.AddRange(other); var it=new JSIter { Id=++sequence,Owner=this,Keys=numeric }; jsIteratorUnits+=(int)units; Log("js_keys_iterator",o.Id); return it; }',
           '    public Dynamic JSObjectGetIteratorSymbol(JSObj o) { JSCheck(o); for(var x=o;x!=null;x=x.Prototype) { JSVisible(x); if(x.IteratorSymbol!=null) { Log("js_iterator_symbol_get",o.Id); var value=x.IteratorSymbol; var accessor=value as JSAccessor; if(accessor!=null) return accessor.Getter==null ? new Dynamic('+string_literal(repr(Type('jsundefined')))+',null) : ((JSCallable)accessor.Getter).Getter(o); return (Dynamic)value; } } Log("js_iterator_symbol_get",o.Id); return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); }',
           '    public Dynamic JSObjectGetPrototype(JSObj o) { JSCheck(o); Log("js_prototype_get",o.Id); return o.Prototype==null ? new Dynamic('+string_literal(repr(Type('jsnull')))+',null) : new Dynamic('+string_literal(repr(Type('jsobject')))+',o.Prototype); }',
           '    public bool JSObjectHasIteratorSymbol(JSObj o) { JSCheck(o); bool found=false; for(var x=o;x!=null;x=x.Prototype) { JSVisible(x); if(x.IteratorSymbol!=null) { found=true; break; } } Log("js_iterator_symbol_has_inherited",o.Id); return found; }',
           '    public bool JSObjectHasOwnIteratorSymbol(JSObj o) { JSCheck(o); JSVisible(o); Log("js_iterator_symbol_has",o.Id); return o.IteratorSymbol!=null; }',
           '    public void JSObjectSetIteratorSymbol(JSObj o,Dynamic value) { JSCheck(o); JSRejectWrapperMutation(o); for(var x=o;x!=null;x=x.Prototype) { JSVisible(x); var descriptor=x.IteratorSymbol; var accessor=descriptor as JSAccessor; if(accessor!=null) { Log("js_iterator_symbol_set",o.Id); if(accessor.Setter!=null) ((JSCallable)accessor.Setter).Setter(o,value); return; } if(descriptor!=null) break; } if(o.IteratorSymbol==null && (o.Properties.Count+o.SymbolProperties.Count>=1000000 || (long)keyUnits+1>1000000)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("js_iterator_symbol_set",o.Id); if(o.IteratorSymbol==null) { keyUnits++; o.SymbolOrder.Add(null); } o.IteratorSymbol=value; }',
           '    public bool JSObjectDeleteIteratorSymbol(JSObj o) { JSCheck(o); JSRejectWrapperMutation(o); Log("js_iterator_symbol_delete",o.Id); if(o.IteratorSymbol!=null) { var old=o.IteratorSymbol; o.IteratorSymbol=null; o.SymbolOrder.Remove(null); keyUnits--; var accessor=old as JSAccessor; if(accessor!=null) jsAccessorUnits-=accessor.Units; } return true; }',
           '    public void JSObjectDefineIteratorSymbol(JSObj o,Dynamic value) { JSCheck(o); JSRejectWrapperMutation(o); var old=o.IteratorSymbol; if(old==null && (o.Properties.Count+o.SymbolProperties.Count>=1000000 || (long)keyUnits+1>1000000)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("js_iterator_symbol_define",o.Id); if(old==null) { keyUnits++; o.SymbolOrder.Add(null); } else if(old is JSAccessor accessor) jsAccessorUnits-=accessor.Units; o.IteratorSymbol=value; }',
           '    public void JSObjectDefineCallableIteratorAccessor(JSObj o,string mode,JSCallable callback) { JSCheck(o); JSRejectWrapperMutation(o); var old=o.IteratorSymbol; bool fresh=old==null; if(fresh && (o.Properties.Count+o.SymbolProperties.Count>=1000000 || (long)keyUnits+1>1000000)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var prior=old as JSAccessor ?? new JSAccessor(); var next=new JSAccessor { Getter=mode=="get" ? (object)callback : prior.Getter, Setter=mode=="set" ? (object)callback : prior.Setter }; if((long)jsAccessorUnits-prior.Units+next.Units>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("js_iterator_symbol_accessor",o.Id); if(fresh) { keyUnits++; o.SymbolOrder.Add(null); } jsAccessorUnits+=next.Units-prior.Units; o.IteratorSymbol=next; }',
           '    public Dynamic JSPrimitiveGet(Dynamic value,string key) { var kind=JSKind(value); if(kind=="jsobject") return JSObjectGet((JSObj)value.Value,key); if(kind=="jsnull" || kind=="jsundefined") throw new PThrow("javascript.TypeError"); if((kind=="bool" || kind=="i32" || kind=="f64" || kind=="bigint") && key.Length>0 && key.Length<=7 && (key.Length==1 || key[0]!=48)) { bool digits=true; foreach(char c in key) if(c<48 || c>57) digits=false; if(digits) return JSPrimitiveGet(new Dynamic('+string_literal(repr(Type('text')))+',""),key); } if(kind=="text") { var str=(string)value.Value; if(key=="length") return new Dynamic('+string_literal(repr(Type('i32')))+',str.Length); if(key.Length>0 && key.Length<=7 && (key.Length==1 || key[0]!=48)) { int index=0; bool valid=true; foreach(char c in key) { if(c<48 || c>57) { valid=false; break; } index=index*10+c-48; } if(valid && index<str.Length) return new Dynamic('+string_literal(repr(Type('text')))+',str[index].ToString()); if(valid && (jsDefaultPrototype==null || !jsDefaultPrototype.Properties.ContainsKey(key))) return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); if(valid && jsDefaultPrototype.Properties[key] is Dynamic) return (Dynamic)jsDefaultPrototype.Properties[key]; } } throw new System.InvalidOperationException("UNSUPPORTED_FEATURE: JavaScript primitive property requires prototype boxing"); }',
           '    public JSObj JSRequireObject(Dynamic value) { if(JSKind(value)!="jsobject") throw new PThrow("javascript.TypeError"); var o=(JSObj)value.Value; JSCheck(o); return o; }',
           '    public JSIter JSIteratorFromObject(JSObj o) { JSCheck(o); var next=JSObjectGet(o,"next"); return JSUserIteratorNew(o,x=>JSCall(next,new Dynamic('+string_literal(repr(Type('jsobject')))+',x),new Dynamic[]{}),x=> { var close=JSObjectGet(x,"return"); var kind=JSKind(close); var receiver=new Dynamic('+string_literal(repr(Type('jsobject')))+',x); return kind=="jsundefined" || kind=="jsnull" ? receiver : JSCall(close,receiver,new Dynamic[]{}); },0); }',
           '    public JSIter JSUserIteratorNew(JSObj receiver,System.Func<JSObj,Dynamic> next,System.Func<JSObj,Dynamic> close,int captures) { JSCheck(receiver); if(sequence>=10000 || (long)jsIteratorUnits+1+captures>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var it=new JSIter { Id=++sequence,Owner=this,Keys=new System.Collections.Generic.List<string>(),Receiver=receiver,Next=next,Close=close }; jsIteratorUnits+=1+captures; Log("js_user_iterator",receiver.Id); return it; }',
           '    public Dynamic JSIteratorNext(JSIter it) { if(it==null || it.Owner!=this) throw new System.ArgumentException(); Log("js_iterator_next",it.Id); if(it.Next!=null) { if(it.Done) return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); var result=it.Next(it.Receiver); if(JSKind(result)!="jsobject") throw new PThrow("javascript.TypeError"); var obj=(JSObj)result.Value; if(JSTruthy(JSObjectGet(obj,"done"))) { it.Done=true; return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); } return JSObjectGet(obj,"value"); } if(it.SymbolKeys!=null) { if(it.Done || it.Index>=it.SymbolKeys.Count) { it.Done=true; return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); } return it.SymbolKeys[it.Index++]; } if(it.Done || it.Index>=it.Keys.Count) { it.Done=true; return new Dynamic('+string_literal(repr(Type('jsundefined')))+',null); } return new Dynamic('+string_literal(repr(Type('text')))+',it.Keys[it.Index++]); }',
           '    public bool JSIteratorDone(JSIter it) { if(it==null || it.Owner!=this) throw new System.ArgumentException(); return it.Done; }',
           '    public void JSIteratorClose(JSIter it) { if(it==null || it.Owner!=this) throw new System.ArgumentException(); Log("js_iterator_close",it.Id); bool wasDone=it.Done; it.Done=true; if(!wasDone && it.Close!=null) { var result=it.Close(it.Receiver); if(JSKind(result)!="jsobject") throw new PThrow("javascript.TypeError"); } it.Done=true; }',
           '    private int sequence=0, elements=0, keyUnits=0; public System.Collections.Generic.List<object> Events = new System.Collections.Generic.List<object>();',
           '    private int addressCount=0; private System.Collections.Generic.Dictionary<object,int> addressEpoch=new System.Collections.Generic.Dictionary<object,int>(); private System.Collections.Generic.HashSet<object> addressDead=new System.Collections.Generic.HashSet<object>(); private System.Collections.Generic.HashSet<Addr> addresses=new System.Collections.Generic.HashSet<Addr>();',
           '    private System.Collections.Generic.Dictionary<Obj,Obj> ownedRoots=new System.Collections.Generic.Dictionary<Obj,Obj>(); private System.Collections.Generic.Dictionary<Obj,System.Collections.Generic.HashSet<Obj>> ownedGraphs=new System.Collections.Generic.Dictionary<Obj,System.Collections.Generic.HashSet<Obj>>(); private System.Collections.Generic.Dictionary<Obj,System.Collections.Generic.HashSet<string>> ownedEdges=new System.Collections.Generic.Dictionary<Obj,System.Collections.Generic.HashSet<string>>();',
           '    public void CheckOwnedAlive(Obj o) { if(ownedRoots.ContainsKey(o) && addressDead.Contains(o)) throw new PThrow("c.UndefinedBehavior"); }',
           '    private string[] OwnedFields(Obj o) { '+''.join('if(o.Kind=='+string_literal(cid)+') return new string[]{'+', '.join(string_literal(name) for name,t in fields.items() if t.kind=='ref')+'}; ' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'throw new System.ArgumentException("unsupported owned layout"); }',
           '    public void ClaimOwned(Obj[] roots) { var plans=new System.Collections.Generic.Dictionary<Obj,System.Collections.Generic.HashSet<Obj>>(); var owners=new System.Collections.Generic.Dictionary<Obj,Obj>(); var edges=new System.Collections.Generic.Dictionary<Obj,System.Collections.Generic.HashSet<string>>(); foreach(var root in roots) { if(root==null || plans.ContainsKey(root)) continue; var pending=new System.Collections.Generic.Stack<Obj>(); var nodes=new System.Collections.Generic.HashSet<Obj>(); pending.Push(root); while(pending.Count>0) { var o=pending.Pop(); if(o.Owner!=this) throw new System.ArgumentException("foreign owned object"); if(addressDead.Contains(o)) throw new PThrow("c.UndefinedBehavior"); if(!nodes.Add(o)) throw new System.ArgumentException("aliased subobject"); Obj owner; if(!ownedRoots.TryGetValue(o,out owner)) owners.TryGetValue(o,out owner); if(owner!=null && owner!=root) throw new System.ArgumentException("subobject already owned"); owners[o]=root; foreach(var f in OwnedFields(o)) { var child=o.Fields[f] as Obj; if(child==null || child.Owner!=this) throw new System.ArgumentException("invalid owned subobject"); if(!edges.ContainsKey(o)) edges[o]=new System.Collections.Generic.HashSet<string>(); edges[o].Add(f); pending.Push(child); } } System.Collections.Generic.HashSet<Obj> old; if(ownedGraphs.TryGetValue(root,out old) && !old.SetEquals(nodes)) throw new System.ArgumentException("owned graph changed"); plans[root]=nodes; } foreach(var x in owners) ownedRoots[x.Key]=x.Value; foreach(var x in plans) ownedGraphs[x.Key]=x.Value; foreach(var x in edges) { if(!ownedEdges.ContainsKey(x.Key)) ownedEdges[x.Key]=new System.Collections.Generic.HashSet<string>(); ownedEdges[x.Key].UnionWith(x.Value); } }',
           '    public System.Collections.Generic.Dictionary<string,System.Func<object[],object>> Effects = new System.Collections.Generic.Dictionary<string,System.Func<object[],object>>();',
           '    public System.Collections.Generic.Dictionary<string,object> Globals = new System.Collections.Generic.Dictionary<string,object>();',
           '    public bool CanAllocateDict(int n,int units) { return n>=0 && units>=0 && (long)sequence+1<=10000 && (long)elements+n<=1000000 && (long)keyUnits+units<=1000000 && (long)Events.Count+n+1<=100000; }',
           '    public bool CanAllocateArray(int n) { return n>=0 && (long)sequence+1<=10000 && (long)elements+n<=1000000 && (long)Events.Count+n+1<=100000; }',
           '    public bool CanAllocateList(int n) { return n>=0 && (long)sequence+2<=10000 && (long)elements+n<=1000000 && (long)Events.Count+n+2<=100000; }',
           '    public void Log(params object[] ev) { if (Events.Count>=100000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Events.Add(ev); }',
           '    private int Epoch(object b) { return addressEpoch.TryGetValue(b,out int e) ? e : 0; }',
           '    private Addr AddressMint(object b,string f,long i,string kind) { if(addressDead.Contains(b)) throw new PThrow("c.UndefinedBehavior"); if(addressCount>=10000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); addressCount++; var p=new Addr { Owner=this, Base=b, Field=f, Offset=i, Epoch=Epoch(b), Kind=kind }; addresses.Add(p); return p; }',
           '    private long AddressCheck(Addr p) { if(p==null) throw new PThrow("c.UndefinedBehavior"); if(p.Owner!=this || !addresses.Contains(p)) throw new System.ArgumentException("foreign address"); if(addressDead.Contains(p.Base) || Epoch(p.Base)!=p.Epoch) throw new PThrow("c.UndefinedBehavior"); long n=p.Field==null ? ((Arr)p.Base).Values.Count : 1; if(p.Offset<0 || p.Offset>n) throw new PThrow("c.UndefinedBehavior"); return n; }',
           '    public Addr AddressArray(Arr a,long i) { if(a==null) throw new PThrow("c.UndefinedBehavior"); if(a.Owner!=this) throw new System.ArgumentException("foreign array"); if(i<0 || i>a.Values.Count) throw new PThrow("c.UndefinedBehavior"); return AddressMint(a,null,i,a.Kind); }',
           '    public bool AddressIs(Addr p,string kind) { return p!=null && p.Owner==this && addresses.Contains(p) && p.Kind==kind; }',
           '    private string AddressFieldKind(string nominal,string field) { '+''.join('if(nominal=='+string_literal(cid)+' && field=='+string_literal(name)+') return '+string_literal(t.kind)+'; ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'throw new System.ArgumentException("unsupported address field"); }',
           '    public Addr AddressField(Obj o,string f) { if(o==null) throw new PThrow("c.UndefinedBehavior"); if(o.Owner!=this || !o.Fields.ContainsKey(f)) throw new System.ArgumentException("invalid field"); return AddressMint(o,f,0,AddressFieldKind(o.Kind,f)); }',
           '    public Addr AddressAdd(Addr p,long d) { long n=AddressCheck(p); if(d < -p.Offset || d > n-p.Offset) throw new PThrow("c.UndefinedBehavior"); return AddressMint(p.Base,p.Field,p.Offset+d,p.Kind); }',
           '    public object AddressLoad(Addr p) { long n=AddressCheck(p); if(p.Offset==n) throw new PThrow("c.UndefinedBehavior"); return p.Field==null ? ArrayLoad((Arr)p.Base,(int)p.Offset) : Load((Obj)p.Base,p.Field); }',
           '    public void AddressStore(Addr p,object value) { long n=AddressCheck(p); if(p.Offset==n) throw new PThrow("c.UndefinedBehavior"); if(p.Field==null) ArrayStore((Arr)p.Base,(int)p.Offset,value); else Store((Obj)p.Base,p.Field,value); }',
           '    private void AddressPair(Addr a,Addr b) { AddressCheck(a); AddressCheck(b); if(!object.ReferenceEquals(a.Base,b.Base) || a.Field!=b.Field) throw new PThrow("c.UnsupportedPointerComparison"); }',
           '    public bool AddressEqual(Addr a,Addr b) { if(a==null || b==null) return a==b; AddressPair(a,b); return a.Offset==b.Offset; }',
           '    public bool AddressLess(Addr a,Addr b) { AddressPair(a,b); return a.Offset<b.Offset; }',
           '    public long AddressDiff(Addr a,Addr b) { AddressPair(a,b); return a.Offset-b.Offset; }',
           '    public void AddressInvalidate(object b) { if(!(b is Arr a && a.Owner==this || b is Obj o && o.Owner==this)) throw new System.ArgumentException("invalid address base"); var obj=b as Obj; if(obj!=null && ownedRoots.ContainsKey(obj)) { if(ownedRoots[obj]!=obj) throw new System.ArgumentException("cannot invalidate owned subobject"); foreach(var child in ownedGraphs[obj]) addressDead.Add(child); } else addressDead.Add(b); }',
           '    public string ObjectClass(Obj o) { if(o==null) throw new PThrow("java.lang.NullPointerException"); return o.Kind; }',
           '    public Obj Allocate(string kind, string[] keys, object[] values) { if (sequence>=10000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var o=new Obj { Id=++sequence, Kind=kind, Owner=this }; for (int i=0;i<keys.Length;i++) o.Fields[keys[i]]=values[i]; Log("allocate",o.Id,kind); return o; }',
           '    public object Load(Obj o, string f) { if (o==null) throw new PThrow("java.lang.NullPointerException"); CheckOwnedAlive(o); Log("load",o.Id,f); return o.Fields[f]; }',
           '    public void Store(Obj o, string f, object v) { if (o==null) throw new PThrow("java.lang.NullPointerException"); CheckOwnedAlive(o); System.Collections.Generic.HashSet<string> fields; if(ownedEdges.TryGetValue(o,out fields) && fields.Contains(f) && !object.ReferenceEquals(o.Fields[f],v)) throw new System.ArgumentException("owned subobject cannot be rebound"); Log("store",o.Id,f); o.Fields[f]=v; }',
           '    private string DictKey(int[] k) { if(k==null) throw new System.InvalidOperationException("INVALID_PROGRAM"); char[] chars=new char[k.Length*2]; for(int i=0;i<k.Length;i++) { chars[2*i]=(char)(k[i]>>16); chars[2*i+1]=(char)k[i]; } return new string(chars); }',
           '    public Dict DictNew(string kind) { if(sequence>=10000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var d=new Dict { Id=++sequence, Kind=kind }; Log("dict_new",d.Id); return d; }',
           '    public int DictLength(Dict d) { if(d==null) throw new PThrow("java.lang.NullPointerException"); Log("dict_length",d.Id); return d.Values.Count; }',
           '    public int[] DictKeyAt(Dict d,int i) { if(d==null) throw new PThrow("java.lang.NullPointerException"); if(i<0 || i>=d.Order.Count) throw new PThrow("python.IndexError"); Log("dict_key_at",d.Id,i); string key=d.Order[i]; int[] result=new int[key.Length/2]; for(int j=0;j<result.Length;j++) result[j]=(key[2*j]<<16)|key[2*j+1]; return result; }',
           '    public bool DictContains(Dict d,int[] k) { if(d==null) throw new PThrow("java.lang.NullPointerException"); string key=DictKey(k); Log("dict_contains",d.Id,k.Clone()); return d.Values.ContainsKey(key); }',
           '    public object DictGet(Dict d,int[] k) { if(d==null) throw new PThrow("java.lang.NullPointerException"); string key=DictKey(k); if(!d.Values.ContainsKey(key)) throw new PThrow("python.KeyError"); Log("dict_get",d.Id,k.Clone()); return d.Values[key]; }',
           '    public void DictSet(Dict d,int[] k,object value) { if(d==null) throw new PThrow("java.lang.NullPointerException"); string key=DictKey(k); bool fresh=!d.Values.ContainsKey(key); if(fresh && (elements>=1000000 || keyUnits+k.Length>1000000)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("dict_set",d.Id,k.Clone()); d.Values[key]=value; if(fresh) { elements++; keyUnits+=k.Length; d.Order.Add(key); } }',
           '    public void DictDelete(Dict d,int[] k) { if(d==null) throw new PThrow("java.lang.NullPointerException"); string key=DictKey(k); if(!d.Values.ContainsKey(key)) throw new PThrow("python.KeyError"); Log("dict_delete",d.Id,k.Clone()); d.Values.Remove(key); d.Order.Remove(key); elements--; keyUnits-=k.Length; }',
           '    public Arr ArrayNew(string kind, int n) { if (n<0) throw new PThrow("java.lang.NegativeArraySizeException"); if (n>1000000 || (long)elements+n>1000000 || sequence>=10000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); object value=kind=="bool" ? (object)false : kind=="i32" ? (object)0 : kind=="i64" ? (object)0L : kind=="bigint" ? (object)System.Numerics.BigInteger.Zero : kind=="f64" ? (object)new F64(0UL) : kind=="dynamic" ? (object)new Dynamic('+string_literal(repr(Type('bool')))+',false) : null; var a=new Arr { Id=++sequence, Kind=kind, Owner=this, Values=new System.Collections.Generic.List<object>(n) }; for (int i=0;i<n;i++) a.Values.Add(value); elements+=n; Log("array_new",a.Id,n); return a; }',
           '    private void Check(Arr a, int i) { if (a==null) throw new PThrow("java.lang.NullPointerException"); if (i<0 || i>=a.Values.Count) throw new PThrow("java.lang.ArrayIndexOutOfBoundsException"); }',
           '    public int ArrayLength(Arr a) { if (a==null) throw new PThrow("java.lang.NullPointerException"); Log("array_length",a.Id); return a.Values.Count; }',
           '    public object ArrayLoad(Arr a, int i) { Check(a,i); Log("array_load",a.Id,i); return a.Values[i]; }',
           '    public void ArrayAppend(Arr a,object value) { if(a==null) throw new PThrow("java.lang.NullPointerException"); if(a.Values.Count>=1000000 || elements>=1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); Log("array_append",a.Id,a.Values.Count); a.Values.Add(value); elements++; addressEpoch[a]=Epoch(a)+1; }',
           '    public void ArrayPop(Arr a) { if(a==null) throw new PThrow("java.lang.NullPointerException"); int n=a.Values.Count; if(n==0) throw new PThrow("java.lang.ArrayIndexOutOfBoundsException"); Log("array_pop",a.Id,n-1); a.Values.RemoveAt(n-1); elements--; addressEpoch[a]=Epoch(a)+1; }',
           '    public void ArrayStore(Arr a, int i, object value) { Check(a,i); Log("array_store",a.Id,i); a.Values[i]=value; }',
           '  }',
           '  private static string _text(string s) { if (s==null) throw new PThrow("java.lang.NullPointerException"); return s; }',
           '  private static string _concat(string a, string b) { if ((long)a.Length+b.Length>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); return a+b; }',
           '  private static int _charAt(string s, int i) { s=_text(s); if (i<0 || i>=s.Length) throw new PThrow("java.lang.StringIndexOutOfBoundsException"); return s[i]; }',
           '  private static int _width(string s, int i) { return char.IsHighSurrogate(s[i]) && i+1<s.Length && char.IsLowSurrogate(s[i+1]) ? 2 : 1; }',
           '  private static int _codePointLength(string s) { s=_text(s); int n=0; for (int i=0;i<s.Length;n++) i+=_width(s,i); return n; }',
           '  private static string _codePointAt(string s, int index) { s=_text(s); if (index<0) throw new PThrow("java.lang.StringIndexOutOfBoundsException"); int n=0; for (int i=0;i<s.Length;n++) { int width=_width(s,i); if (n==index) return s.Substring(i,width); i+=width; } throw new PThrow("java.lang.StringIndexOutOfBoundsException"); }',
           '  private static bool _unicodeEqual(int[] a, int[] b) { if (a==null || b==null) return a==b; if (a.Length!=b.Length) return false; for (int i=0;i<a.Length;i++) if (a[i]!=b[i]) return false; return true; }',
           '  private static int[] _unicodeConcat(int[] a, int[] b) { if ((long)a.Length+b.Length>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var r=new int[a.Length+b.Length]; System.Array.Copy(a,0,r,0,a.Length); System.Array.Copy(b,0,r,a.Length,b.Length); return r; }',
           '  private static System.Numerics.BigInteger _big(System.Numerics.BigInteger x) { if(System.Numerics.BigInteger.Abs(x).ToString().Length>4096) throw new System.InvalidOperationException("RESOURCE_LIMIT"); return x; }',
           '  private static System.Numerics.BigInteger _bigDiv(System.Numerics.BigInteger a,System.Numerics.BigInteger b,string kind) { if(b.IsZero) throw new PThrow("python.ZeroDivisionError"); System.Numerics.BigInteger r; var q=System.Numerics.BigInteger.DivRem(a,b,out r); if(!r.IsZero && a.Sign!=b.Sign) { q-=System.Numerics.BigInteger.One; r+=b; } return _big(kind=="floorDiv" ? q : r); }',
           '  private static int _bigIndex(System.Numerics.BigInteger i) { if(i<int.MinValue || i>int.MaxValue) throw new PThrow("python.IndexError"); return (int)i; }',
           '  private static int[] _unicodeAtBig(int[] s,System.Numerics.BigInteger i) { if(i<int.MinValue || i>int.MaxValue) throw new PThrow("python.IndexError"); return _unicodeAt(s,(int)i); }',
           '  private static int[] _unicodeAt(int[] s, int i) { long index=i; if (index<0) index+=s.Length; if (index<0 || index>=s.Length) throw new PThrow("python.IndexError"); return new int[]{s[(int)index]}; }',
           '  private static int _div32(int a, int b) { if (b == 0) throw new System.DivideByZeroException(); return a == int.MinValue && b == -1 ? int.MinValue : a / b; }',
           '  private static long _div64(long a, long b) { if (b == 0) throw new System.DivideByZeroException(); return a == long.MinValue && b == -1 ? long.MinValue : a / b; }']
    if effect_manifest is not None:
        lines.append('  private static object _effectValue(object x,string kind) { if (kind=="bool" && x is bool || kind=="i32" && x is int || kind=="i64" && x is long) return x; var b=x as int[]; if(kind=="bytes" && b!=null && b.Length<=1000000) { foreach(var v in b) if(v<0 || v>255) throw new System.ArgumentException("invalid effect result"); return (int[])b.Clone(); } throw new System.ArgumentException("invalid effect result"); }')
        lines.append('  private static System.Collections.Generic.Dictionary<string,System.Func<object[],object>> _bindEffects(System.Collections.Generic.Dictionary<string,byte[]> artifacts,System.Collections.Generic.Dictionary<string,System.Func<object[],object>> adapters,System.Collections.Generic.HashSet<string> permissions) {')
        lines.append('    if(artifacts==null || adapters==null || permissions==null || artifacts.Count!='+str(len(effect_manifest['effects']))+' || adapters.Count!='+str(len(effect_manifest['effects']))+') throw new System.ArgumentException("invalid effect bindings"); var result=new System.Collections.Generic.Dictionary<string,System.Func<object[],object>>();')
        for effect in effect_manifest['effects']:
            symbol=string_literal(effect['symbol']);permission=string_literal(effect['permission']);digest=string_literal(effect['artifactSha256'])
            lines.append('    if(!permissions.Contains('+permission+')) throw new System.ArgumentException("effect permission denied"); if(!artifacts.ContainsKey('+symbol+') || artifacts['+symbol+']==null) throw new System.ArgumentException("missing artifact"); using(var sha=System.Security.Cryptography.SHA256.Create()) { var hash=System.BitConverter.ToString(sha.ComputeHash(artifacts['+symbol+'])).Replace("-", "").ToLowerInvariant(); if(hash!='+digest+') throw new System.ArgumentException("adapter integrity failure"); } if(!adapters.ContainsKey('+symbol+') || adapters['+symbol+']==null) throw new System.ArgumentException("invalid adapter"); result.Add('+symbol+',adapters['+symbol+']);')
        lines.extend(['    return result;', '  }'])
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        lines.extend(['  public sealed class ArrayHandle { internal Heap owner; internal Arr value; }', '  public sealed class AddressHandle { internal Heap owner; internal Addr value; }', '  public sealed class DictionaryHandle { internal Heap owner; internal Dict value; }', '  public sealed class DynamicHandle { internal Dynamic value; }', '  public sealed class ObjectHandle { internal Heap owner; internal Obj value; }', '  public sealed class Project { internal Heap heap; internal string contract; }', '  private static object _globalCheck(Heap heap,string name,object value) {'])
        for declaration in global_manifest['globals']:
            name=string_literal(declaration['name']);t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False);lines.append('    if (name=='+name+') {')
            if nullable: lines.append('      if (value==null) return null;')
            if kind=='dynamic':
                lines.append('      if(value is DynamicHandle) value=((DynamicHandle)value).value; var d=value as Dynamic; if(d==null) throw new System.ArgumentException("invalid dynamic global");')
                if declaration.get('constraint')=='js-object-or-nullish': lines.append('      if(d.Tag!='+string_literal(repr(Type('jsobject')))+' && d.Tag!='+string_literal(repr(Type('jsnull')))+' && d.Tag!='+string_literal(repr(Type('jsundefined')))+') throw new System.ArgumentException("JavaScript object global constraint");')
                lines.append('      if(d.Tag=='+string_literal(repr(Type('jsnull')))+' || d.Tag=='+string_literal(repr(Type('jsundefined')))+') { if(d.Value!=null) throw new System.ArgumentException("invalid global"); return d; }')
                lines.append('      if(d.Tag=='+string_literal(repr(Type('jsobject')))+' || d.Tag=='+string_literal(repr(Type('jsfunction')))+' || d.Tag=='+string_literal(repr(Type('jssymbol')))+') { heap.JSKind(d); return d; }')
                for k,typ in [('bool','bool'),('i32','int'),('i64','long'),('f64','F64'),('bigint','System.Numerics.BigInteger'),('text','string')]:
                    lines.append('      if(d.Tag=='+string_literal(repr(Type(k)))+' && d.Value is '+typ+') { '+('_big((System.Numerics.BigInteger)d.Value); ' if k=='bigint' else 'if(((string)d.Value).Length>1000000) throw new System.ArgumentException(); ' if k=='text' else '')+'return d; }')
                lines.append('      throw new System.ArgumentException("unsupported dynamic global");')
            elif kind=='f64': lines.append('      if (!(value is F64)) throw new System.ArgumentException("invalid global"); return value;')
            elif kind=='bigint': lines.append('      if (!(value is System.Numerics.BigInteger)) throw new System.ArgumentException("invalid global"); return _big((System.Numerics.BigInteger)value);')
            elif kind in ('bool','i32','i64'): lines.append('      if (!(value is '+{'bool':'bool','i32':'int','i64':'long'}[kind]+')) throw new System.ArgumentException("invalid global"); return value;')
            elif kind=='text': lines.append('      var s=value as string; if(s==null || s.Length>1000000) throw new System.ArgumentException("invalid global"); return s;')
            else:
                upper=255 if kind=='bytes' else 1114111;lines.append('      var a=value as int[]; if(a==null || a.Length>1000000) throw new System.ArgumentException("invalid global"); foreach(int x in a) if(x<0 || x>'+str(upper)+') throw new System.ArgumentException("invalid global"); return (int[])a.Clone();')
            lines.append('    }')
        lines.extend(['    throw new System.ArgumentException("unknown global");', '  }', '  public static Project NewProject(System.Collections.Generic.Dictionary<string,object> initial) { if(initial==null || initial.Count!='+str(len(global_manifest['globals']))+') throw new System.ArgumentException("invalid globals"); var h=new Heap();'])
        for declaration in global_manifest['globals']:
            name=string_literal(declaration['name']);lines.append('    if(!initial.ContainsKey('+name+')) throw new System.ArgumentException("missing global"); h.Globals['+name+']=_globalCheck(h,'+name+',initial['+name+']);')
        lines.extend(['    return new Project { heap=h, contract='+string_literal(contract)+' };','  }', '  private static object _globalRead(Heap h,string name) { if(!h.Globals.ContainsKey(name)) throw new System.ArgumentException("unknown global"); h.Log("global_load",name); return _globalCheck(h,name,h.Globals[name]); }', '  private static void _globalWrite(Heap h,string name,object value) { value=_globalCheck(h,name,value); h.Log("global_store",name); h.Globals[name]=value; }'])
    if has_return_signal: lines.insert(1,'  private sealed class _ReturnSignal : System.Exception { public readonly object Value; public _ReturnSignal(object value) { Value=value; } }')
    if has_cfg_jump: lines.insert(1,'  private static object _ResolveSlot(object value) { return value is _StateRef r ? r.Get() : value; }')
    if has_cfg_jump: lines.insert(1,'  private sealed class _StateRef { public readonly System.Func<object> Get; public _StateRef(System.Func<object> get) { Get=get; } }')
    if has_cfg_jump: lines.insert(1,'  private sealed class _CfgJump : System.Exception { public readonly string Target; public readonly object[] Args; public _CfgJump(string target, object[] args) { Target=target; Args=args; } }')
    for fn in functions.values():
        scope={};params=[]
        for param in fn['params']: scope[param['id']]=param['type'];params.append(typename(param['type'])+' '+v(param['id']))
        lines.append('  private static '+typename(fn['returns'])+' _f'+fn['id']+'(Heap _heap'+''.join(', '+p for p in params)+') {')
        if has_return_signal: lines.append('    try {')
        lines.extend(lower(fn['body'],scope,'      ' if has_return_signal else '    ',required=True))
        if has_return_signal:
            lines.append('      throw new System.InvalidOperationException("unreachable region end");')
            lines.append('    } catch (_ReturnSignal _return) { '+('return;' if fn['returns'].kind=='unit' else 'return ('+typename(fn['returns'])+')_return.Value;')+' }')
        lines.append('  }')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('  private static object _execute(Heap _heap'+''.join(', '+a for a in args)+') {')
    if has_return_signal: lines.append('    try {')
    lines.extend(lower(instructions,{},'      ' if has_return_signal else '    ',top=True,required=True))
    if has_return_signal: lines.extend(['      throw new System.InvalidOperationException("unreachable region end");','    } catch (_ReturnSignal _return) { return _return.Value; }'])
    lines.append('  }')
    args=[('ObjectHandle' if op['type'].kind=='ref' else 'DictionaryHandle' if op['type'].kind=='dict' else 'ArrayHandle' if op['type'].kind=='array' else 'AddressHandle' if op['type'].kind=='address' else typename(op['type']))+' '+v(op['id']) for op in inputs]
    values=', '.join(v(op['id'])+(('?.value' if op['type'].nullable else '.value') if op['type'].kind in ('ref','dict','array','address') else '') for op in inputs)
    if global_manifest is not None: args+=['Project project']
    if effect_manifest is not None: args+=['System.Collections.Generic.Dictionary<string,byte[]> effectArtifacts','System.Collections.Generic.Dictionary<string,System.Func<object[],object>> effectAdapters','System.Collections.Generic.HashSet<string> effectPermissions']
    lines.append('  public static Result Run('+', '.join(args)+') {')
    for op in inputs:
        arg=v(op['id']);kind=op['type'].kind
        if kind=='bigint': lines.append('    _big('+arg+');')
        if kind in ('text','unicode','bytes'):
            if not op['type'].nullable: lines.append('    if ('+arg+' == null) throw new System.ArgumentException("invalid input");')
            lines.append('    if ('+arg+' != null && '+arg+'.Length > 1000000) throw new System.ArgumentException("invalid input");')
            if kind=='bytes':
                lines.append('    if ('+arg+' != null) { foreach (int point in '+arg+') if (point<0 || point>255) throw new System.ArgumentException("invalid input"); '+arg+' = (int[])'+arg+'.Clone(); }')
            if kind=='unicode':
                lines.append('    if ('+arg+' != null) { foreach (int point in '+arg+') if (point<0 || point>1114111) throw new System.ArgumentException("invalid input"); '+arg+' = (int[])'+arg+'.Clone(); }')
    if global_manifest is not None: lines.append('    if(project==null || project.contract!='+string_literal(contract)+') throw new System.ArgumentException("invalid project"); var _heap=project.heap; int eventStart=_heap.Events.Count;')
    else: lines.append('    var _heap = new Heap();')
    for op in inputs:
        if op['type'].kind=='ref':
            arg=v(op['id']);allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]];condition=' && '.join(arg+'.value.Kind != '+string_literal(cid) for cid in allowed)
            lines.append('    if('+ (arg+'!=null && (' if op['type'].nullable else arg+'==null || (') +arg+'.owner!=_heap || '+arg+'.value==null || ('+condition+'))) throw new System.ArgumentException("invalid object handle");')
    for op in inputs:
        if op['type'].kind=='dict':
            arg=v(op['id']);lines.append('    if('+ (arg+'!=null && (' if op['type'].nullable else arg+'==null || (') +arg+'.owner!=_heap || '+arg+'.value==null || '+arg+'.value.Kind!='+string_literal(dict_kind(op['type'].element))+')) throw new System.ArgumentException("invalid dictionary handle");')
    for op in inputs:
        if op['type'].kind=='array':
            arg=v(op['id']);lines.append('    if('+ (arg+'!=null && (' if op['type'].nullable else arg+'==null || (') +arg+'.owner!=_heap || '+arg+'.value==null || '+arg+'.value.Owner!=_heap || '+arg+'.value.Kind!='+string_literal(op['type'].element.kind)+')) throw new System.ArgumentException("invalid array handle");')
    for op in inputs:
        if op['type'].kind=='address':
            arg=v(op['id']);condition=arg+'.owner!=_heap || !_heap.AddressIs('+arg+'.value,'+string_literal(op['type'].element.kind)+')'
            lines.append('    if('+ (arg+'!=null && ('+condition+')' if op['type'].nullable else arg+'==null || '+condition)+') throw new System.ArgumentException("invalid address handle");')
    if effect_manifest is not None: lines.append('    var previousEffects=_heap.Effects; _heap.Effects = _bindEffects(effectArtifacts,effectAdapters,effectPermissions);')
    if _owned_aggregate:
        roots=[v(op['id'])+' == null ? null : '+v(op['id'])+'.value' for op in inputs if op['type'].kind=='ref' and op['type'].nullable]
        lines.append('    _heap.ClaimOwned(new Obj[]{'+', '.join(roots)+'});')
    if global_manifest is not None: lines.append('    string previousGraph=_heap.CallbackGraph; _heap.CallbackGraph='+string_literal(graph_id)+';')
    lines.extend([ '    try { object value = _execute(_heap'+(' , '+values if values else '')+'); if(value is Obj) value=new ObjectHandle { owner=_heap, value=(Obj)value }; else if(value is Dict) value=new DictionaryHandle { owner=_heap, value=(Dict)value }; else if(value is Arr) value=new ArrayHandle { owner=_heap, value=(Arr)value }; else if(value is Addr) value=new AddressHandle { owner=_heap, value=(Addr)value }; return new Result { Kind = "return", Value = value, Events = _heap.Events.ToArray() }; }', '    catch (PThrow error) { return new Result { Kind = "throw", Value = error.Payload != null ? (object)error.Payload : error.Kind, Events = _heap.Events.ToArray() }; }', '    catch (System.DivideByZeroException) { return new Result { Kind = "throw", Value = "java.lang.ArithmeticException", Events = _heap.Events.ToArray() }; }', ('    finally { '+('_heap.CallbackGraph=previousGraph; ' if global_manifest is not None else '')+('_heap.Effects=previousEffects; ' if effect_manifest is not None else '')+'}' if global_manifest is not None or effect_manifest is not None else ''), '  }', '}'])
    if global_manifest is None: lines=[line.replace('if(value is Obj) value=new ObjectHandle { owner=_heap, value=(Obj)value }; else if(value is Dict) value=new DictionaryHandle { owner=_heap, value=(Dict)value }; else if(value is Arr) value=new ArrayHandle { owner=_heap, value=(Arr)value }; else if(value is Addr) value=new AddressHandle { owner=_heap, value=(Addr)value }; ', '') for line in lines]
    if global_manifest is not None: lines=[line.replace('_heap.Events.ToArray()', '_heap.Events.GetRange(eventStart,_heap.Events.Count-eventStart).ToArray()') for line in lines]
    return '\n'.join(lines)+'\n'
