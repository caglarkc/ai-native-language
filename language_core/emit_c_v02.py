"""Experimental C11/C++ source lowering for primitive P/0.2 regions.

Requires two's-complement exact-width integer types. Exception completion uses explicit control state; the generated ABI is experimental.
"""
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_NAMES
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_c(program, *, cpp=False, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _shared_js=False, _callback_graph=None):
    if type(_owned_aggregate) is not bool or _owned_aggregate and global_manifest is None or type(_shared_js) is not bool: fail('INVALID_FORMAT','C emission options')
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','C shared global type')
    if type(cpp) is not bool: fail('INVALID_FORMAT','C++ option')
    import json
    pending=[program];has_js=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if isinstance(item.get('op'),str) and item['op'].startswith('js'): has_js=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    has_js |= _shared_js
    has_bigint='"bigint"' in json.dumps(program,sort_keys=True) or global_manifest is not None and any(x['type']['kind']=='bigint' for x in global_manifest['globals'])
    if has_js and has_bigint and (global_manifest is not None or effect_manifest is not None): fail('UNSUPPORTED_FEATURE','C JavaScript bigint shared-project or effect ABI')
    classes,instructions=materialize(program)
    encoded_program=json.dumps(program,sort_keys=True)
    if any('\"'+op+'\"' in encoded_program for op in ('jsPrimitiveGet','jsToObject','jsSymbolNew','jsSymbolIterator','jsToPropertyKeyValue','jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol','jsObjectSetSymbol','jsObjectDefineSymbolData','jsObjectDefineCallableSymbolAccessor','jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty','jsObjectSetProperty','jsObjectDefinePropertyData','jsObjectDefineCallablePropertyAccessor','jsObjectSymbolKeys','jsObjectDefineReceiverAccessor','jsObjectGetReceiver','jsObjectSetReceiver','jsPrimitiveGetReceiver','jsPrimitiveSetReceiver')) and '"try"' in encoded_program: fail('UNSUPPORTED_FEATURE','primitive property runtime errors inside try')
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','C address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','C array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    accessor_functions={};receiver_functions={};user_functions={};has_iterator_guard=False;ambiguous_iterator_errors=False
    pending=[instructions]
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('jsIteratorGuardThrow','jsIteratorGuard'): has_iterator_guard=True
            if item.get('op') in ('throwValue','effectCall') or item.get('op')=='throw' and item.get('type') in ('RESOURCE_LIMIT','INVALID_INPUT','UNSUPPORTED_FEATURE'): ambiguous_iterator_errors=True
            if item.get('op')=='jsObjectDefineReceiverAccessor': receiver_functions[item['callee']]=item['mode']
            if item.get('op') in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'): accessor_functions[item['callee']]=item['mode']
            elif item.get('op')=='jsFunctionNew': user_functions[item['callee']]=item['arity']
            elif item.get('op')=='jsIteratorNewUser':
                accessor_functions[item['nextFunction']]='get'
                if item['closeFunction'] is not None: accessor_functions[item['closeFunction']]='get'
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    if has_iterator_guard and ambiguous_iterator_errors: fail('UNSUPPORTED_FEATURE','C iterator guard cannot classify arbitrary external error payloads')
    inputs=[op for op in instructions if op['op']=='input']
    names={'bool':'bool','i32':'int32_t','i64':'int64_t','text':'const Text *','unicode':'const Text *','bytes':'const Text *','bigint':'const BigInt *','f64':'uint64_t','ref':'Obj *','array':'Arr *','dict':'Dict *','address':'Addr *','dynamic':'Dynamic *','exception':'PException *','unit':'void','jsobject':'JSObj *','jsiterator':'JSIter *','jsundefined':'void *','jsnull':'void *'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','C 0.2 type')
        return names[t.kind]
    def v(key): return '_v'+key
    def c_string(value): return '"'+''.join('\\%03o'%x for x in value.encode('utf-8'))+'"'
    def variant(t): return {'bool':'b','i32':'i','i64':'l','text':'t','unicode':'u','bytes':'u','bigint':'z','f64':'d','ref':'o','array':'a','dict':'m','address':'p','dynamic':'y','exception':'e','jsobject':'j','jsiterator':'k'}[t.kind]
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
    pending=[instructions];has_jump=False;max_jump_args=0
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op')=='cfgJump': has_jump=True;max_jump_args=max(max_jump_args,len(item['args']))
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    if max_jump_args>1024: fail('RESOURCE_LIMIT','C CFG jump argument count')
    cfg_context=[];try_context=[]
    def frame_slots(region):
        slots=[];pending=[region]
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('op')=='function': continue
                if item.get('op')=='stateScope': slots.extend(item['slots'])
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        return slots
    def route_jump(level):
        if try_context and cfg_context:
            return [level+'if (_jump.depth < '+str(len(try_context))+') goto '+try_context[-1]+';',level+'goto '+cfg_context[-1][0]+';']
        if cfg_context: return [level+'goto '+cfg_context[-1][0]+';']
        if try_context: return [level+'goto '+try_context[-1]+';']
        return [level+'abort();']
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False,required=False,returns=None,error_label=None,return_label=None):
        nonlocal sequence
        out=[]
        def guard(level):
            if error_label: return level+'if (_ctx->error) { _completion = false; '+('_jump.target = NULL; ' if has_jump else '')+'goto '+error_label+'; }'
            if top: return level+'if (_ctx->error) return _zero();'
            if returns.kind=='unit': return level+'if (_ctx->error) return;'
            return level+'if (_ctx->error) return 0;'
        for index,op in enumerate(region):
            kind=op['op']
            if kind in ('function','input'):
                if not top: fail('UNSUPPORTED_FEATURE','C 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if return_label:
                    value='_value_'+variant(scope[op['value']])+'('+v(op['value'])+')' if kind=='return' else '_zero()'
                    out.append(indent+'_completion_value = '+value+'; _completion = true; '+('_jump.target = NULL; ' if has_jump else '')+'_ctx->error = NULL; _ctx->exception = NULL; goto '+return_label+';')
                    continue
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C 0.2 nonterminal return')
                if top:
                    if kind=='return':
                        t=scope[op['value']];out.append(indent+'return _value_'+variant(t)+'('+v(op['value'])+');')
                    else: out.append(indent+'return _zero();')
                else: out.append(indent+('return '+v(op['value'])+';' if kind=='return' else 'return;'))
                continue
            if kind=='stateScope':
                out.append(indent+'{')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type']
                    if has_jump: out.append(indent+'  _s'+slot['id']+' = _value_'+variant(slot['type'])+'('+v(slot['initial'])+');')
                    else: out.append(indent+'  '+typename(slot['type'])+' _s'+slot['id']+' = '+v(slot['initial'])+';')
                out.extend(lower(op['body'],dict(scope),indent+'  ',top=top,returns=returns,error_label=error_label,return_label=return_label));out.append(indent+'}');continue
            if kind=='stateGet':
                t=slot_types[op['slot']];scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = _s'+op['slot']+('.data.'+variant(t) if has_jump else '')+';');continue
            if kind=='stateSet':
                t=slot_types[op['slot']];out.append(indent+'_s'+op['slot']+' = '+('_value_'+variant(t)+'('+v(op['value'])+')' if has_jump else v(op['value']))+';');continue
            if kind=='cfgJump':
                target=next((ctx for ctx in reversed(cfg_context) if op['target'] in ctx[1]),None)
                if target is None: fail('UNRESOLVED_BINDING','C CFG jump target')
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                out.append(indent+'_jump.target = '+c_string(op['target'])+'; _jump.depth = '+str(target[2])+'; _completion = false; _ctx->error = NULL; _ctx->exception = NULL;')
                for i,arg in enumerate(op['args']):
                    out.append(indent+'_jump.args['+str(i)+'] = _value_'+variant(scope[arg])+'('+v(arg)+'); _jump.refs['+str(i)+'] = '+('&_s'+refs[i] if i in refs else 'NULL')+';')
                out.extend(route_jump(indent));continue
            if kind=='throwValue':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C nonterminal throw')
                out.append(indent+'_ctx->exception = '+v(op['value'])+'; _ctx->error = '+v(op['value'])+'->type;');out.append(guard(indent));continue
            if kind=='throw':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C 0.2 nonterminal throw')
                out.append(indent+'_ctx->error = '+c_string(op['type'])+'; _ctx->exception = NULL;');out.append(guard(indent));continue
            if kind=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);final='_iteratorFinal'+uid;iterator=v(op['iterator']);pending='_iteratorError'+uid;payload='_iteratorPayload'+uid
                out.append(indent+'{');out.append(indent+'  const char *'+pending+' = NULL; PException *'+payload+' = NULL;');out.append(indent+'  {');try_context.append(final);out.extend(lower(op['body'],dict(scope),indent+'    ',top=top,returns=returns,error_label=final,return_label=final));try_context.pop();out.append(indent+'  }');out.append(indent+final+':;')
                out.append(indent+'  if (_ctx->error) {');out.append(indent+'    '+pending+' = _ctx->error; '+payload+' = _ctx->exception;');out.append(indent+'    if (strcmp('+pending+', "RESOURCE_LIMIT")==0 || strcmp('+pending+', "INVALID_INPUT")==0 || strcmp('+pending+', "UNSUPPORTED_FEATURE")==0) { '+guard('')+' }');out.append(indent+'    _ctx->error = NULL; _ctx->exception = NULL;');out.append(indent+'    if (!_js_iterator_done(_ctx, '+iterator+')) _js_iterator_close(_ctx, '+iterator+');');out.append(indent+'    if (_ctx->error && (strcmp(_ctx->error, "RESOURCE_LIMIT")==0 || strcmp(_ctx->error, "INVALID_INPUT")==0 || strcmp(_ctx->error, "UNSUPPORTED_FEATURE")==0)) { '+guard('')+' }');out.append(indent+'    _ctx->error = '+pending+'; _ctx->exception = '+payload+';');out.append(indent+'  } else if (_completion'+(' || (_jump.target && strcmp(_jump.target, '+c_string(op['continueTarget'])+')!=0)' if has_jump else '')+') {');out.append(indent+'    if (!_js_iterator_done(_ctx, '+iterator+')) _js_iterator_close(_ctx, '+iterator+');');out.append(indent+'  }');out.append(guard(indent+'  '))
                if has_jump: out.append(indent+'  if (_jump.target) {');out.extend(route_jump(indent+'    '));out.append(indent+'  }')
                if return_label: out.append(indent+'  if (_completion) goto '+return_label+';')
                elif top: out.append(indent+'  if (_completion) return _completion_value;')
                elif returns.kind=='unit': out.append(indent+'  if (_completion) return;')
                else: out.append(indent+'  if (_completion) return _completion_value.data.'+variant(returns)+';')
                out.append(indent+'}');continue
            if kind=='jsIteratorGuardThrow':
                sequence+=1;uid=str(sequence);catch='_iteratorCatch'+uid;end='_iteratorEnd'+uid
                out.append(indent+'{');out.append(indent+'  const char *_iteratorError'+uid+' = NULL; PException *_iteratorPayload'+uid+' = NULL;');out.append(indent+'  {');out.extend(lower(op['body'],dict(scope),indent+'    ',top=top,returns=returns,error_label=catch,return_label=return_label));out.append(indent+'  }');out.append(indent+'  goto '+end+';');out.append(indent+catch+':;');out.append(indent+'  _iteratorError'+uid+' = _ctx->error; _iteratorPayload'+uid+' = _ctx->exception;');out.append(indent+'  if (strcmp(_iteratorError'+uid+', "RESOURCE_LIMIT")==0 || strcmp(_iteratorError'+uid+', "INVALID_INPUT")==0 || strcmp(_iteratorError'+uid+', "UNSUPPORTED_FEATURE")==0) { '+guard('')+' }');out.append(indent+'  _ctx->error = NULL; _ctx->exception = NULL;');out.append(indent+'  if (!_js_iterator_done(_ctx, '+v(op['iterator'])+')) _js_iterator_close(_ctx, '+v(op['iterator'])+');');out.append(indent+'  if (_ctx->error && (strcmp(_ctx->error, "RESOURCE_LIMIT")==0 || strcmp(_ctx->error, "INVALID_INPUT")==0 || strcmp(_ctx->error, "UNSUPPORTED_FEATURE")==0)) { '+guard('')+' }');out.append(indent+'  _ctx->error = _iteratorError'+uid+'; _ctx->exception = _iteratorPayload'+uid+';');out.append(guard(indent+'  '));out.append(indent+end+':;');out.append(indent+'}');continue
            if kind=='try':
                sequence+=1;uid=str(sequence);catch='_catch'+uid;final='_final'+uid;end='_done'+uid
                out.extend([indent+'{',indent+'  const char *_pending'+uid+' = NULL; PException *_payload'+uid+' = NULL;',indent+'  {'])
                try_context.append(final)
                out.extend(lower(op['body'],dict(scope),indent+'    ',top=top,returns=returns,error_label=catch,return_label=final))
                try_context.pop()
                out.extend([indent+'  }',indent+'  goto '+final+';',indent+catch+':;',indent+'  _pending'+uid+' = _ctx->error; _payload'+uid+' = _ctx->exception; _ctx->error = NULL; _ctx->exception = NULL;'])
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(item['type'],item['body'],True,item.get('bind')) for item in op['handlers']]
                for i,(name,body,poly,bind) in enumerate(handlers):
                    test='(_payload'+uid+' ? _matches_exception(_payload'+uid+', '+c_string(name)+') : _matches(_pending'+uid+', '+c_string(name)+'))' if poly else 'strcmp(_pending'+uid+', '+c_string(name)+') == 0'
                    out.append(indent+'  '+('if' if i==0 else 'else if')+' ('+test+') {');local=dict(scope)
                    if bind is not None:
                        out.append(indent+'    if (!_payload'+uid+') abort();');out.append(indent+'    PException *'+v(bind)+' = _payload'+uid+';');local[bind]=Type('exception')
                    try_context.append(final)
                    out.extend(lower(body,local,indent+'    ',top=top,returns=returns,error_label=final,return_label=final));out.append(indent+'  }')
                    try_context.pop()
                if handlers: out.append(indent+'  else { _ctx->error = _pending'+uid+'; _ctx->exception = _payload'+uid+'; }')
                else: out.append(indent+'  _ctx->error = _pending'+uid+'; _ctx->exception = _payload'+uid+';')
                out.extend([indent+final+':;',indent+'  _pending'+uid+' = _ctx->error; _payload'+uid+' = _ctx->exception; _ctx->error = NULL; _ctx->exception = NULL;',indent+'  bool _saved_completion'+uid+' = _completion; Value _saved_value'+uid+' = _completion_value; _completion = false;'])
                if has_jump: out.append(indent+'  JumpState _saved_jump'+uid+' = _jump; _jump.target = NULL;')
                out.append(indent+'  {');try_context.append(end)
                out.extend(lower(op['finally'],dict(scope),indent+'    ',top=top,returns=returns,error_label=end,return_label=end))
                try_context.pop();out.append(indent+'  }')
                condition='!_ctx->error && !_completion'+(' && !_jump.target' if has_jump else '')
                restore='_ctx->error = _pending'+uid+'; _ctx->exception = _payload'+uid+'; _completion = _saved_completion'+uid+'; _completion_value = _saved_value'+uid+';'
                if has_jump: restore+=' _jump = _saved_jump'+uid+';'
                out.extend([indent+'  if ('+condition+') { '+restore+' }',indent+end+':;',guard(indent+'  ')])
                if has_jump:
                    out.append(indent+'  if (_jump.target) {');out.extend(route_jump(indent+'    '));out.append(indent+'  }')
                if return_label: out.append(indent+'  if (_completion) goto '+return_label+';')
                elif top: out.append(indent+'  if (_completion) return _completion_value;')
                elif returns.kind=='unit': out.append(indent+'  if (_completion) return;')
                else: out.append(indent+'  if (_completion) return _completion_value.data.'+variant(returns)+';')
                out.append(indent+'}');continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C 0.2 unreachable continuation')
                out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  ',top=top,returns=returns,error_label=error_label,return_label=return_label));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  ',top=top,returns=returns,error_label=error_label,return_label=return_label));out.append(indent+'}');continue
            if kind=='loop':
                sequence+=1;uid=str(sequence);local=dict(scope)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+typename(t)+' '+v(item['id'])+' = '+v(item['initial'])+';')
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','C 0.2 unconditional loop condition completion')
                out.append(indent+'while (true) {');out.extend(lower(op['condition'],local,indent+'  ',top=top,returns=returns,error_label=error_label,return_label=return_label));out.append(indent+'  if (!'+v(op['test'])+') break;')
                body_scope=dict(local);out.extend(lower(op['body'],body_scope,indent+'  ',top=top,returns=returns,error_label=error_label,return_label=return_label))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'  '+typename(local[item['id']])+' _next'+uid+'_'+str(i)+' = '+v(value)+';')
                    for i,item in enumerate(op['state']): out.append(indent+'  '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+typename(t)+' '+v(item['result'])+' = '+v(item['id'])+';')
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']) and not (kind=='cfgUnit' and index==len(region)-1 and terminal([op])): fail('UNSUPPORTED_FEATURE','C 0.2 CFG without normal exit')
                for block in op['blocks']:
                    for param in block['params']: out.append(indent+typename(param['type'])+' '+v(param['id'])+' = 0;')
                if kind=='cfg': out.append(indent+typename(op['type'])+' '+v(op['id'])+' = 0;')
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(param,arg) in enumerate(zip(params,args)): lines.append(level+typename(param['type'])+' _edge'+uid+'_'+str(i)+' = '+v(arg)+';')
                    for i,param in enumerate(params): lines.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target])+';',level+'continue;']);return lines
                for param,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(param['id'])+' = '+v(arg)+';')
                out.extend([indent+'int _pc'+uid+' = '+str(numbers[op['entry']])+';',indent+'while (true) {'])
                dispatch='_dispatch'+uid
                if has_jump:
                    out.extend([indent+dispatch+':;',indent+'  if (_jump.target) {'])
                    for j,block in enumerate(op['blocks']):
                        out.append(indent+'    '+('if' if j==0 else 'else if')+' (strcmp(_jump.target, '+c_string(block['id'])+') == 0) {')
                        for i,param in enumerate(block['params']):
                            out.append(indent+'      '+v(param['id'])+' = (_jump.refs['+str(i)+'] ? _jump.refs['+str(i)+']->data.'+variant(param['type'])+' : _jump.args['+str(i)+'].data.'+variant(param['type'])+');')
                        out.append(indent+'      _jump.target = NULL; _pc'+uid+' = '+str(numbers[block['id']])+';');out.append(indent+'    }')
                    out.append(indent+'    else {');out.extend(route_jump(indent+'      '));out.extend([indent+'    }',indent+'  }'])
                out.append(indent+'  switch (_pc'+uid+') {')
                cfg_context.append((dispatch,blocks,len(try_context)))
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'    case '+str(numbers[block['id']])+': {');out.extend(lower(block['body'],local,indent+'      ',top=top,returns=returns,error_label=error_label,return_label=return_label));term=block['term'];level=indent+'      '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'goto _end'+uid+';'])
                    elif term['kind']=='yieldUnit': out.append(level+'goto _end'+uid+';')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                    out.append(indent+'    }')
                cfg_context.pop()
                out.extend([indent+'    default: abort();',indent+'  }',indent+'}',indent+'_end'+uid+':;'])
                if kind=='cfgUnit' and terminal([op]): out.append(indent+'abort();')
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            checked=False
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];typename(t);sequence+=1;uid=str(sequence)
                out.append(indent+'const char *_class'+uid+' = _object_class(_ctx, '+v(op['receiver'])+');');out.append(guard(indent));out.append(indent+typename(t)+' '+v(op['id'])+';')
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=''.join(', '+v(x) for x in [op['receiver']]+op['args']);out.append(indent+('if' if i==0 else 'else if')+' (strcmp(_class'+uid+', '+c_string(nominal)+')==0) { '+v(op['id'])+' = _f'+callee+'(_ctx'+args+'); }')
                out.append(indent+'else { abort(); }');out.append(guard(indent));scope[op['id']]=t;continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expression='_globalRead(_ctx, '+c_string(op['name'])+').data.'+variant(t);checked=True
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];out.extend([indent+'_globalWrite(_ctx, '+c_string(op['name'])+', _value_'+variant(t)+'('+v(op['value'])+'));',guard(indent)]);continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];name='_effect_args'+op['id'];items=[]
                for arg,param in zip(op['args'],op['params']):
                    value=v(arg)
                    if param.kind=='bytes': value='_new_text(_ctx, '+value+'->units, '+value+'->size)'
                    items.append('_value_'+variant(param)+'('+value+')')
                if items: out.append(indent+'Value '+name+'[] = {'+', '.join(items)+'};')
                expression='_effect(_ctx, '+c_string(op['symbol'])+', '+(name if items else 'NULL')+', '+str(len(items))+', '+str({'bool':1,'i32':2,'i64':3,'bytes':5}[t.kind])+').data.'+variant(t);checked=True
            elif kind=='const':
                t=op['type'];typename(t);value=op['value'];expression='_bigParse(_ctx, '+c_string(str(value))+')' if t.kind=='bigint' else 'NULL' if t.kind in ('text','unicode','ref','array','address') else ('true' if value else 'false') if t.kind=='bool' else ('INT64_MIN' if value==-(1<<63) else str(value)+'LL') if t.kind=='i64' else ('INT32_MIN' if value==-(1<<31) else str(value))
            elif kind in ('text','unicode','bytes'):
                t=Type(kind);points=op['points'] if kind=='unicode' else op['units'];name='_data'+op['id']
                out.append(indent+'static const uint32_t '+name+'[] = {'+(', '.join(str(x)+'u' for x in points) if points else '0u')+'};')
                expression='_new_text(_ctx, '+name+', '+str(len(points))+')'
            elif kind=='f64': t=Type('f64');expression='UINT64_C(0x'+op['bits']+')'
            elif kind=='f64Neg': t=Type('f64');expression=v(op['value'])+' ^ UINT64_C(0x8000000000000000)'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expression=('_f64Compare' if t.kind=='bool' else '_f64Op')+'(_ctx, '+v(op['left'])+', '+v(op['right'])+', '+c_string(kind)+')';checked=t.kind=='f64'
            elif kind=='bigintToIndex': t=Type('i32');expression='_bigIndex(_ctx, '+v(op['value'])+')';checked=True
            elif kind=='i64ToI32': t=Type('i32');expression='_bits32((uint32_t)'+v(op['value'])+')'
            elif kind=='i32ToI64': t=Type('i64');expression='(int64_t)'+v(op['value'])
            elif kind=='i32ToBigint': t=Type('bigint');expression='_bigFromI32(_ctx, '+v(op['value'])+')'
            elif kind=='unicodeAtBig': t=Type('unicode');expression='_unicodeAtBig(_ctx, '+v(op['text'])+', '+v(op['index'])+')';checked=True
            elif kind=='concat': t=Type('text');expression='_concat(_ctx, '+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');expression='_length(_ctx, '+v(op['text'])+')';checked=True
            elif kind=='charAt': t=Type('i32');expression='_char_at(_ctx, '+v(op['text'])+', '+v(op['index'])+')';checked=True
            elif kind=='textUnitAt': t=Type('text');expression='_text_unit_at(_ctx, '+v(op['text'])+', '+v(op['index'])+')';checked=True
            elif kind=='codePointLength': t=Type('i32');expression='_cp_length(_ctx, '+v(op['text'])+')';checked=True
            elif kind=='codePointAt': t=Type('text');expression='_cp_at(_ctx, '+v(op['text'])+', '+v(op['index'])+')';checked=True
            elif kind=='textOrElse': t=Type('text');expression='('+v(op['text'])+' ? '+v(op['text'])+' : '+v(op['fallback'])+')'
            elif kind=='textEquals': t=Type('bool');expression='_text_equals(_ctx, '+v(op['left'])+', '+v(op['right'])+')';checked=True
            elif kind=='bytesConcat': t=Type('bytes');expression='_concat(_ctx, '+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='bytesLength': t=Type('i32');expression='(int32_t)'+v(op['text'])+'->size'
            elif kind=='bytesToUnicode': t=Type('unicode');expression='_new_text(_ctx, '+v(op['text'])+'->units, '+v(op['text'])+'->size)'
            elif kind=='unicodeConcat': t=Type('unicode');expression='_concat(_ctx, '+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='unicodeLength': t=Type('i32');expression='(int32_t)'+v(op['text'])+'->size'
            elif kind=='unicodeAt': t=Type('unicode');expression='_unicode_at(_ctx, '+v(op['text'])+', '+v(op['index'])+')';checked=True
            elif kind=='unicodeEquals': t=Type('bool');expression='_equal('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='exceptionNew':
                t=Type('exception');name='_ancestors'+op['id'];items=', '.join(c_string(x) for x in op['ancestors']);out.append(indent+'static const char * const '+name+'[] = {'+(items if items else 'NULL')+'};');expression='_exception_new(_ctx, '+c_string(op['name'])+', '+name+', '+str(len(op['ancestors']))+', '+v(op['message'])+')'
            elif kind=='exceptionMessage': t=Type('unicode');expression=v(op['value'])+'->message'
            elif kind=='exceptionIs': t=Type('bool');expression='_matches_exception('+v(op['value'])+', '+c_string(op['name'])+')'
            elif kind=='dynamicBox': t=Type('dynamic');source=scope[op['value']];expression='_dynamic_box(_ctx, '+c_string(repr(source))+', _value_'+variant(source)+'('+v(op['value'])+'))'
            elif kind=='jsSymbolNew': t=Type('dynamic');expression='_js_symbol_new(_ctx, '+v(op['description'])+')';checked=True
            elif kind=='jsSymbolIterator': t=Type('dynamic');expression='_js_symbol_iterator(_ctx)';checked=True
            elif kind=='jsToPropertyKeyValue': t=Type('dynamic');expression='_js_to_property_key_value(_ctx, '+v(op['value'])+')';checked=True
            elif kind in ('jsObjectGetSymbol','jsObjectHasSymbol','jsObjectHasOwnSymbol','jsObjectDeleteSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetSymbol' else 'bool');method={'jsObjectGetSymbol':'_js_object_get_symbol','jsObjectHasSymbol':'_js_object_has_symbol','jsObjectHasOwnSymbol':'_js_object_has_symbol','jsObjectDeleteSymbol':'_js_object_delete_symbol'}[kind];expression=method+'(_ctx, '+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnSymbol' else ', false' if kind=='jsObjectHasSymbol' else '')+')';checked=True
            elif kind in ('jsObjectGetProperty','jsObjectHasProperty','jsObjectHasOwnProperty','jsObjectDeleteProperty'):
                t=Type('dynamic' if kind=='jsObjectGetProperty' else 'bool');method={'jsObjectGetProperty':'_js_object_get_property','jsObjectHasProperty':'_js_object_has_property','jsObjectHasOwnProperty':'_js_object_has_property','jsObjectDeleteProperty':'_js_object_delete_property'}[kind];expression=method+'(_ctx, '+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwnProperty' else ', false' if kind=='jsObjectHasProperty' else '')+')';checked=True
            elif kind in ('jsObjectSetProperty','jsObjectDefinePropertyData'):
                out.extend([indent+'_js_object_set_property(_ctx, '+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefinePropertyData' else ', false')+');',guard(indent)]);continue
            elif kind in ('jsObjectSetSymbol','jsObjectDefineSymbolData'):
                out.extend([indent+'_js_object_set_symbol(_ctx, '+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+(', true' if kind=='jsObjectDefineSymbolData' else ', false')+');',guard(indent)]);continue
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');expression='_dynamic_box(_ctx, '+c_string(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+', _zero())'
            elif kind=='jsFunctionNew':
                sequence+=1;name='_functionCapture'+str(sequence);captures=op['captures'];out.append(indent+'Value *'+name+' = (Value*)_alloc(_ctx, '+str(max(1,len(captures)))+' * sizeof(Value));')
                for i,key in enumerate(captures): out.append(indent+name+'['+str(i)+'] = _value_'+variant(scope[key])+'('+v(key)+');')
                t=Type('dynamic');expression='_js_function_new(_ctx, '+str(op['arity'])+', _jsf'+op['callee']+', '+name+', '+str(len(captures))+')';checked=True
            elif kind in ('jsCallBuiltin','jsCall'):
                sequence+=1;args='_jsArgs'+str(sequence);out.append(indent+'Dynamic *'+args+'['+str(max(1,len(op['args'])))+'] = {'+(', '.join(v(x) for x in op['args']) if op['args'] else 'NULL')+'};');t=Type('dynamic');expression=('_js_call_builtin' if kind=='jsCallBuiltin' else '_js_call')+'(_ctx, '+v(op['function'])+', '+v(op['receiver'])+', '+args+', '+str(len(op['args']))+')';checked=True
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');expression='_js_object_get_prototype(_ctx, '+v(op['object'])+')';checked=True
            elif kind=='jsObjectNew': t=Type('jsobject');expression='_js_object_new(_ctx)';checked=True
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');method={'jsObjectGetIteratorSymbol':'_js_object_get_iterator_symbol','jsObjectHasIteratorSymbol':'_js_object_has_iterator_symbol','jsObjectHasOwnIteratorSymbol':'_js_object_has_own_iterator_symbol','jsObjectDeleteIteratorSymbol':'_js_object_delete_iterator_symbol'}[kind];expression=method+'(_ctx, '+v(op['object'])+')';checked=True
            elif kind=='jsObjectSetIteratorSymbol': out.extend([indent+'_js_object_set_iterator_symbol(_ctx, '+v(op['object'])+', '+v(op['value'])+');',guard(indent)]);continue
            elif kind=='jsObjectDefineIteratorSymbol': out.extend([indent+'_js_object_define_iterator_symbol(_ctx, '+v(op['object'])+', '+v(op['value'])+');',guard(indent)]);continue
            elif kind=='jsToObject': t=Type('jsobject');expression='_js_to_object(_ctx, '+v(op['value'])+')';checked=True
            elif kind in ('jsPrimitiveGet','jsPrimitiveGetReceiver'): t=Type('dynamic');expression=('_js_primitive_get' if kind=='jsPrimitiveGet' else '_js_primitive_get_receiver')+'(_ctx, '+v(op['value'])+', '+v(op['key'])+')';checked=True
            elif kind=='jsPrimitiveSetReceiver': t=Type('bool');expression='_js_primitive_set_receiver(_ctx, '+v(op['receiver'])+', '+v(op['key'])+', '+v(op['value'])+')';checked=True
            elif kind=='jsRequireObject': t=Type('jsobject');expression='_js_require_object(_ctx, '+v(op['value'])+')';checked=True
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');expression='_js_iterator_from_object(_ctx, '+v(op['object'])+')';checked=True
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');expression='_js_object_default_prototype(_ctx)';checked=True
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');args=v(op['left'])+', '+v(op['right']) if kind=='jsStrictEqual' else v(op['value']);expression='_'+{'jsTruthy':'js_truthy','jsTypeof':'js_typeof','jsStrictEqual':'js_strict_equal','jsToPropertyKey':'js_to_property_key'}[kind]+'(_ctx, '+args+')';checked=True
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'js_object_get','jsObjectHas':'js_object_has','jsObjectHasOwn':'js_object_has','jsObjectDelete':'js_object_delete'}[kind];expression='_'+method+'(_ctx, '+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwn' else ', false' if kind=='jsObjectHas' else '')+')';checked=True
            elif kind in ('jsObjectSet','jsObjectDefineData'): out.extend([indent+'_'+('js_object_set' if kind=='jsObjectSet' else 'js_object_define_data')+'(_ctx, '+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+');',guard(indent)]);continue
            elif kind=='jsObjectGetReceiver': t=Type('dynamic');expression='_js_object_get_receiver(_ctx, '+v(op['object'])+', '+v(op['key'])+', '+v(op['receiver'])+')';checked=True
            elif kind=='jsObjectSetReceiver': t=Type('bool');expression='_js_object_set_receiver(_ctx, '+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+', '+v(op['receiver'])+')';checked=True
            elif kind=='jsObjectDefineReceiverAccessor':
                sequence+=1;name='_accessorCapture'+str(sequence);captures=op['captures'];out.append(indent+'Value *'+name+' = (Value*)_alloc(_ctx, '+str(max(1,len(captures)))+' * sizeof(Value));')
                for i,key in enumerate(captures): out.append(indent+name+'['+str(i)+'] = _value_'+variant(scope[key])+'('+v(key)+');')
                cb='_jsrg'+op['callee'] if op['mode']=='get' else '_jsrs'+op['callee'];out.extend([indent+'_js_object_define_receiver_accessor(_ctx, '+v(op['object'])+', '+v(op['key'])+', '+c_string(op['mode'])+', '+(cb+', NULL' if op['mode']=='get' else 'NULL, '+cb)+', '+name+', '+str(len(captures))+', '+('true' if op['thisMode']=='sloppy' else 'false')+');',guard(indent)]);continue
            elif kind=='jsObjectDefineForwardAccessor': out.extend([indent+'_js_object_define_forward_accessor(_ctx, '+v(op['object'])+', '+v(op['key'])+', '+c_string(op['mode'])+', '+v(op['field'])+');',guard(indent)]);continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineCallablePropertyAccessor'):
                sequence+=1;name='_accessorCapture'+str(sequence);captures=op['captures']
                out.append(indent+'Value *'+name+' = (Value*)_alloc(_ctx, '+str(max(1,len(captures)))+' * sizeof(Value));')
                for i,key in enumerate(captures): out.append(indent+name+'['+str(i)+'] = _value_'+variant(scope[key])+'('+v(key)+');')
                callback='_jsg'+op['callee'] if op['mode']=='get' else '_jss'+op['callee']
                method={'jsObjectDefineCallableIteratorAccessor':'_js_object_define_callable_iterator_accessor','jsObjectDefineCallableAccessor':'_js_object_define_callable_accessor','jsObjectDefineCallableSymbolAccessor':'_js_object_define_callable_symbol_accessor','jsObjectDefineCallablePropertyAccessor':'_js_object_define_callable_property_accessor'}[kind];key='' if kind=='jsObjectDefineCallableIteratorAccessor' else v(op['key'])+', ';out.extend([indent+method+'(_ctx, '+v(op['object'])+', '+key+c_string(op['mode'])+', '+(callback+', NULL' if op['mode']=='get' else 'NULL, '+callback)+', '+name+', '+str(len(captures))+');',guard(indent)]);continue
            elif kind=='jsObjectSetPrototype': out.extend([indent+'_js_set_prototype(_ctx, '+v(op['object'])+', '+v(op['prototype'])+');',guard(indent)]);continue
            elif kind=='jsObjectSetLiteralPrototype': out.extend([indent+'_js_set_literal_prototype(_ctx, '+v(op['object'])+', '+v(op['prototype'])+');',guard(indent)]);continue
            elif kind=='jsIteratorNewUser':
                sequence+=1;name='_iteratorCapture'+str(sequence);captures=op['captures']
                out.append(indent+'Value *'+name+' = (Value*)_alloc(_ctx, '+str(max(1,len(captures)))+' * sizeof(Value));')
                for i,key in enumerate(captures): out.append(indent+name+'['+str(i)+'] = _value_'+variant(scope[key])+'('+v(key)+');')
                close='NULL' if op['closeFunction'] is None else '_jsg'+op['closeFunction'];t=Type('jsiterator');expression='_js_user_iterator_new(_ctx, '+v(op['receiver'])+', _jsg'+op['nextFunction']+', '+close+', '+name+', '+str(len(captures))+')';checked=True
            elif kind in ('jsObjectKeys','jsObjectSymbolKeys'): t=Type('jsiterator');expression=('_js_object_keys' if kind=='jsObjectKeys' else '_js_object_symbol_keys')+'(_ctx, '+v(op['object'])+')';checked=True
            elif kind in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');expression='_'+('js_iterator_next' if kind=='jsIteratorNext' else 'js_iterator_done')+'(_ctx, '+v(op['iterator'])+')';checked=True
            elif kind=='jsIteratorClose': out.extend([indent+'_js_iterator_close(_ctx, '+v(op['iterator'])+');',guard(indent)]);continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                source=v(op['value']);tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)];allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                tag_check=' || '.join('strcmp('+source+'->tag, '+c_string(tag)+')==0' for tag in tags) or 'false'
                class_check=' || '.join('_dynamic_ref_class(_ctx, '+source+', '+c_string(cid)+')' for cid in allowed) or 'false'
                condition=source+' && ('+tag_check+') && ('+class_check+')'
                if kind=='dynamicRefIs': t=Type('bool');expression='('+condition+')'
                else: t=op['type'];expression='_dynamic_ref_unbox(_ctx, '+source+', ('+condition+'))';checked=True
            elif kind=='dynamicIs': t=Type('bool');expression='('+v(op['value'])+' && strcmp('+v(op['value'])+'->tag, '+c_string(repr(op['type']))+')==0)'
            elif kind=='dynamicUnbox':
                t=op['type']
                if t.kind in ('jsnull','jsundefined'): fail('UNSUPPORTED_FEATURE','C JavaScript null/undefined unbox')
                expression='_dynamic_unbox(_ctx, '+v(op['value'])+', '+c_string(repr(t))+').data.'+variant(t);checked=True
            elif kind=='dictNew': t=Type('dict',element=op['element']);expression='_dict_new(_ctx, '+str({'bool':1,'i32':2,'i64':3,'unicode':5,'ref':6,'bigint':8,'f64':9,'dynamic':11,'address':13}[op['element'].kind])+', '+(c_string(op['element'].nominal) if op['element'].kind=='ref' else 'NULL')+')';checked=True
            elif kind=='dictLength': t=Type('i32');expression='_dict_length(_ctx, '+v(op['dict'])+')';checked=True
            elif kind=='dictKeyAt': t=Type('unicode');expression='_dict_key_at(_ctx, '+v(op['dict'])+', '+v(op['index'])+')';checked=True
            elif kind=='dictContains': t=Type('bool');expression='_dict_contains(_ctx, '+v(op['dict'])+', '+v(op['key'])+')';checked=True
            elif kind=='dictGet': t=scope[op['dict']].element;expression='_dict_get(_ctx, '+v(op['dict'])+', '+v(op['key'])+').data.'+variant(t);checked=True
            elif kind=='dictSet':
                t=scope[op['value']];out.extend([indent+'_dict_set(_ctx, '+v(op['dict'])+', '+v(op['key'])+', _value_'+variant(t)+'('+v(op['value'])+'));',guard(indent)]);continue
            elif kind=='dictDelete': out.extend([indent+'_dict_delete(_ctx, '+v(op['dict'])+', '+v(op['key'])+');',guard(indent)]);continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);expression='_address_array(_ctx, '+v(op['array'])+', '+v(op['index'])+')';checked=True
            elif kind=='addressFromField':
                owner=scope[op['object']];t=Type('address',element=classes[owner.nominal][op['field']]);index=list(classes[owner.nominal]).index(op['field']);expression='_address_field(_ctx, '+v(op['object'])+', '+str(index)+', '+c_string(op['field'])+')';checked=True
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);expression='_address_add(_ctx, '+v(op['address'])+', '+v(op['delta'])+')';checked=True
            elif kind=='addressLoad': t=scope[op['address']].element;expression='_address_load(_ctx, '+v(op['address'])+').data.'+variant(t);checked=True
            elif kind=='addressStore':
                t=scope[op['value']];out.extend([indent+'_address_store(_ctx, '+v(op['address'])+', _value_'+variant(t)+'('+v(op['value'])+'));',guard(indent)]);continue
            elif kind in ('addressEq','addressLt','addressDiff'):
                t=Type('i64' if kind=='addressDiff' else 'bool');expression='_address_'+{'addressEq':'equal','addressLt':'less','addressDiff':'diff'}[kind]+'(_ctx, '+v(op['left'])+', '+v(op['right'])+')';checked=True
            elif kind=='addressInvalidate':
                base=scope[op['base']];out.extend([indent+'_address_invalidate(_ctx, '+v(op['base'])+', '+('true' if base.kind=='array' else 'false')+');',guard(indent)]);continue
            elif kind=='arrayNew': t=Type('array',element=op['element']);typename(op['element']);expression='_array_new(_ctx, '+str({'bool':1,'i32':2,'i64':3,'text':4,'unicode':5,'bigint':8,'f64':9,'ref':6,'array':7,'dict':10,'dynamic':11,'address':13}[op['element'].kind])+', '+v(op['length'])+')';checked=True
            elif kind=='arrayLength': t=Type('i32');expression='_array_length(_ctx, '+v(op['array'])+')';checked=True
            elif kind=='arrayLoad': t=scope[op['array']].element;expression='_array_load(_ctx, '+v(op['array'])+', '+v(op['index'])+').data.'+variant(t);checked=True
            elif kind=='arrayAppend':
                t=scope[op['value']];out.extend([indent+'_array_append(_ctx, '+v(op['array'])+', _value_'+variant(t)+'('+v(op['value'])+'));',guard(indent)]);continue
            elif kind=='arrayPop': out.extend([indent+'_array_pop(_ctx, '+v(op['array'])+');',guard(indent)]);continue
            elif kind=='arrayStore':
                t=scope[op['value']];out.extend([indent+'_array_store(_ctx, '+v(op['array'])+', '+v(op['index'])+', _value_'+variant(t)+'('+v(op['value'])+'));',guard(indent)]);continue
            elif kind=='alloc':
                t=Type('ref',op['class']);fields=list(op['fields']);name='_fields'+op['id']
                if fields:
                    out.append(indent+'Value '+name+'[] = {'+', '.join('_value_'+variant(scope[op['fields'][f]])+'('+v(op['fields'][f])+')' for f in fields)+'};')
                expression='_allocate(_ctx, '+c_string(op['class'])+', '+(name if fields else 'NULL')+', '+str(len(fields))+')';checked=True
            elif kind=='load':
                owner=scope[op['object']];t=classes[owner.nominal][op['field']];index=list(classes[owner.nominal]).index(op['field'])
                expression='_load(_ctx, '+v(op['object'])+', '+str(index)+', '+c_string(op['field'])+').data.'+variant(t);checked=True
            elif kind=='store':
                owner=scope[op['object']];t=scope[op['value']];index=list(classes[owner.nominal]).index(op['field'])
                out.extend([indent+'_store(_ctx, '+v(op['object'])+', '+str(index)+', '+c_string(op['field'])+', _value_'+variant(t)+'('+v(op['value'])+'));',guard(indent)]);continue
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                if operand.kind=='bigint':
                    a=v(op['left']);b=v(op['right']);expression='(mpz_cmp('+a+'->value, '+b+'->value) '+('== 0' if kind=='eq' else '< 0')+')' if kind in ('eq','lt') else '_bigDiv(_ctx, '+a+', '+b+', '+('true' if kind=='floorDiv' else 'false')+')' if kind in ('floorDiv','mod') else '_bigOp(_ctx, '+a+', '+b+', '+str({'add':0,'sub':1,'mul':2}[kind])+')';checked=kind in ('floorDiv','mod')
                else: expression=('_equal('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind in ('text','unicode','bytes') else ('_'+kind+operand.kind[1:]+'('+('_ctx, ' if kind=='div' else '')+v(op['left'])+', '+v(op['right'])+')') if kind in ('add','sub','mul','div') else v(op['left'])+' '+{'eq':'==','lt':'<'}[kind]+' '+v(op['right']);checked=kind=='div'
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'(_ctx'+''.join(', '+v(x) for x in op['args'])+')';checked=True
                if kind=='callUnit': out.extend([indent+expression+';',guard(indent)]);continue
            else: fail('UNSUPPORTED_FEATURE','C 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = '+expression+';')
            if checked: out.append(guard(indent))
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','C 0.2 explicit terminal return required')
        return out
    lines=['#include <stdbool.h>','#include <stdint.h>','#include <limits.h>','#include <stdlib.h>','#include <string.h>','#include <stddef.h>',
           '#if INT32_MIN != (-2147483647 - 1) || INT64_MIN != (-9223372036854775807LL - 1)', '#error two_complement_required', '#endif',
           'typedef union Allocation { union Allocation *next; max_align_t align; } Allocation;', 'typedef struct { size_t size; uint32_t *units; } Text;', 'typedef struct Obj Obj; typedef struct Arr Arr; typedef struct Addr Addr; typedef struct Dict Dict; typedef struct Dynamic Dynamic; typedef struct PException PException; typedef struct JSObj JSObj; typedef struct JSIter JSIter; typedef struct JSProp JSProp; typedef struct Context Context; typedef struct JSBuiltin JSBuiltin; typedef struct JSSymbol JSSymbol;', 'typedef struct { int tag; union { bool b; int32_t i; int64_t l; uint64_t d; const Text *t; const Text *u; Obj *o; Arr *a; Dict *m; Addr *p; Dynamic *y; PException *e; JSObj *j; JSIter *k; JSBuiltin *f; JSSymbol *s; } data; } Value;',
           'typedef struct { const char *symbol; const unsigned char *artifact; size_t artifact_size; bool permitted; Value (*callback)(size_t,const Value *); } EffectBinding;',
           'struct PException { const char *type; size_t count; const char **ancestors; const Text *message; };',
           'struct Dynamic { const char *tag; Value value; Dynamic *next; };',
           'struct JSBuiltin { Context *owner; const char *name; int arity; size_t capture_count; Dynamic *(*function)(Context*,JSObj*,Dynamic**,Value*); Value *captures; };',
           'struct JSSymbol { size_t id; Context *owner; }; struct JSProp { size_t symbol_order; JSSymbol *symbol; const Text *key; Dynamic *value; const Text *getter,*setter; Dynamic *(*getter_cb)(Context*,JSObj*,Value*); void (*setter_cb)(Context*,JSObj*,Dynamic*,Value*); Dynamic *(*getter_dyn)(Context*,Dynamic*,Value*); void (*setter_dyn)(Context*,Dynamic*,Dynamic*,Value*); bool getter_sloppy,setter_sloppy; Value *getter_captures,*setter_captures; size_t getter_count,setter_count; bool accessor,non_enumerable,builtin,proto_accessor; JSProp *next; }; struct JSObj { size_t id; void *owner; Dynamic *boxed; const char *intrinsic; JSObj *prototype; Dynamic *iterator_symbol; JSProp *iterator_accessor; JSProp *first,*last,*symbol_first,*symbol_last; size_t count,symbol_count,symbol_serial,iterator_order; }; struct JSIter { size_t id; void *owner; const Text **keys; Dynamic **symbol_keys; bool symbol_key_mode; size_t count,index; JSObj *receiver; Dynamic *(*next)(Context*,JSObj*,Value*); Dynamic *(*close)(Context*,JSObj*,Value*); Value *captures; bool done; };',
           'typedef struct { const Text *key; Value value; } DictEntry; struct Dict { size_t id, size, capacity; int tag; const char *nominal; DictEntry *entries; Dict *next; };',
           'struct Obj { size_t id; size_t size; bool address_dead; size_t address_epoch; const char *kind; Value *fields; Obj *next; Obj *owned_root; }; struct Arr { size_t id; size_t size; bool address_dead; size_t address_epoch; size_t capacity; int tag; Value *values; Arr *next; };',
           'typedef struct { const char *kind; size_t object_id; const char *detail; int64_t index; } Event;',
           'struct Context { const char *callback_graph; const char *error; PException *exception; Allocation *allocations; Obj *objects; Dynamic *dynamics; Dict *dictionaries; Arr *arrays; Addr *addresses; size_t sequence, elements, key_units, js_iterator_units, js_accessor_units, js_function_units, event_count, event_capacity, address_count; Event *events; const EffectBinding *effects; size_t effect_count; void *project; JSObj *js_default_prototype; JSObj *js_primitive_prototypes[4]; JSSymbol *js_iterator_symbol; size_t js_symbol_units; };',
           'struct Addr { Context *owner; void *base; bool array; size_t field; const char *name; int64_t offset; size_t epoch; int tag; Addr *next; };',
           'typedef struct { const char *error; Value value; Allocation *allocations; size_t event_count; const Event *events; } Result;', 'static Value _zero(void) { Value v; memset(&v,0,sizeof v); return v; }', 'static Value _value_b(bool x) { Value v=_zero(); v.tag=1; v.data.b=x; return v; }', 'static Value _value_i(int32_t x) { Value v=_zero(); v.tag=2; v.data.i=x; return v; }', 'static Value _value_l(int64_t x) { Value v=_zero(); v.tag=3; v.data.l=x; return v; }',
           'static Value _value_t(const Text *x) { Value v=_zero(); v.tag=4; v.data.t=x; return v; }', 'static Value _value_u(const Text *x) { Value v=_zero(); v.tag=5; v.data.u=x; return v; }',
           'static Value _value_f(JSBuiltin *x) { Value v=_zero(); v.tag=16; v.data.f=x; return v; }',
           'static Value _value_e(PException *x) { Value v=_zero(); v.tag=12; v.data.e=x; return v; }',
           'static Value _value_y(Dynamic *x) { Value v=_zero(); v.tag=11; v.data.y=x; return v; }',
           'static Value _value_m(Dict *x) { Value v=_zero(); v.tag=10; v.data.m=x; return v; }',
           'static Value _value_p(Addr *x) { Value v=_zero(); v.tag=13; v.data.p=x; return v; }',
           'static Value _value_o(Obj *x) { Value v=_zero(); v.tag=6; v.data.o=x; return v; }', 'static Value _value_a(Arr *x) { Value v=_zero(); v.tag=7; v.data.a=x; return v; }', 'static Value _value_j(JSObj *x) { Value v=_zero(); v.tag=14; v.data.j=x; return v; }', 'static Value _value_k(JSIter *x) { Value v=_zero(); v.tag=15; v.data.k=x; return v; }',
           'static void *_alloc(Context *c,size_t n) { Allocation *a=(Allocation*)malloc(sizeof(Allocation)+n); if (!a) abort(); a->next=c->allocations; c->allocations=a; return a+1; }',
           ('extern "C" ' if cpp else '')+'void result_release(Result *r) { Allocation *a=r->allocations; while (a) { Allocation *next=a->next; free(a); a=next; } r->allocations=NULL; r->events=NULL; r->event_count=0; r->value=_zero(); }',
           'static bool _matches(const char *t,const char *caught) { while(t) { if(strcmp(t,caught)==0) return true; if(strcmp(t,"javascript.TypeError")==0) t="javascript.Error"; else if(strcmp(t,"java.lang.ArithmeticException")==0 || strcmp(t,"java.lang.NullPointerException")==0 || strcmp(t,"java.lang.NegativeArraySizeException")==0) t="java.lang.RuntimeException"; else if(strcmp(t,"java.lang.ArrayIndexOutOfBoundsException")==0 || strcmp(t,"java.lang.StringIndexOutOfBoundsException")==0) t="java.lang.IndexOutOfBoundsException"; else if(strcmp(t,"java.lang.IndexOutOfBoundsException")==0) t="java.lang.RuntimeException"; else if(strcmp(t,"java.lang.RuntimeException")==0) t="java.lang.Exception"; else if(strcmp(t,"java.lang.Exception")==0) t="java.lang.Throwable"; else t=NULL; } return false; }',
           'static void _log(Context *c,const char *kind,size_t id,const char *detail,int64_t index) { if(c->event_count>=100000) abort(); if(c->event_count==c->event_capacity) { size_t n=c->event_capacity ? c->event_capacity*2 : 64; Event *e=(Event*)_alloc(c,n*sizeof(Event)); if(c->event_count) memcpy(e,c->events,c->event_count*sizeof(Event)); c->events=e; c->event_capacity=n; } Event e={kind,id,detail,index}; c->events[c->event_count++]=e; }',
           'static const char *_object_class(Context *c,Obj *o) { if(!o) { c->error="java.lang.NullPointerException"; return NULL; } return o->kind; }',
           'static Obj *_allocate(Context *c,const char *kind,const Value *fields,size_t n) { if(c->sequence>=10000) abort(); Obj *o=(Obj*)_alloc(c,sizeof(Obj)); o->id=++c->sequence; o->address_dead=false; o->address_epoch=0; o->owned_root=NULL; o->next=c->objects; c->objects=o; o->kind=kind; o->size=n; o->fields=(Value*)_alloc(c,n*sizeof(Value)); if(n) memcpy(o->fields,fields,n*sizeof(Value)); _log(c,"allocate",o->id,kind,0); return o; }',
           'static Value _load(Context *c,Obj *o,size_t i,const char *field) { if(!o) { c->error="java.lang.NullPointerException"; return _zero(); } if(o->owned_root && o->address_dead) { c->error="c.UndefinedBehavior"; return _zero(); } if(i>=o->size) abort(); _log(c,"load",o->id,field,0); return o->fields[i]; }',
           'static void _store(Context *c,Obj *o,size_t i,const char *field,Value v) { if(!o) { c->error="java.lang.NullPointerException"; return; } if(o->owned_root && o->address_dead) { c->error="c.UndefinedBehavior"; return; } if(i>=o->size) abort(); if(o->owned_root && o->fields[i].tag==6 && (v.tag!=6 || o->fields[i].data.o!=v.data.o)) { c->error="OWNED_SUBOBJECT_REBIND"; return; } _log(c,"store",o->id,field,0); o->fields[i]=v; }',
           'static Arr *_array_new(Context *c,int tag,int32_t n) { if(n<0) { c->error="java.lang.NegativeArraySizeException"; return NULL; } if(n>1000000 || c->elements+(size_t)n>1000000 || c->sequence>=10000) abort(); Arr *a=(Arr*)_alloc(c,sizeof(Arr)); a->id=++c->sequence; a->address_dead=false; a->address_epoch=0; a->tag=tag; a->next=c->arrays; c->arrays=a; a->size=(size_t)n; a->capacity=(size_t)n; a->values=(Value*)_alloc(c,a->size*sizeof(Value)); Dynamic *initialDynamic=(tag==11 && n>0) ? _dynamic_box(c,'+c_string(repr(Type('bool')))+',_value_b(false)) : NULL; for(size_t i=0;i<a->size;i++) { a->values[i]=_zero(); a->values[i].tag=tag; if(tag==4) a->values[i].data.t=NULL; else if(tag==5) a->values[i].data.u=NULL; else if(tag==6) a->values[i].data.o=NULL; else if(tag==7) a->values[i].data.a=NULL; else if(tag==10) a->values[i].data.m=NULL; else if(tag==11) a->values[i].data.y=initialDynamic; else if(tag==13) a->values[i].data.p=NULL; } c->elements+=a->size; _log(c,"array_new",a->id,NULL,n); return a; }',
           'static int32_t _array_length(Context *c,Arr *a) { if(!a) { c->error="java.lang.NullPointerException"; return 0; } _log(c,"array_length",a->id,NULL,0); return (int32_t)a->size; }',
           'static bool _array_check(Context *c,Arr *a,int32_t i) { if(!a) { c->error="java.lang.NullPointerException"; return false; } if(i<0 || (size_t)i>=a->size) { c->error="java.lang.ArrayIndexOutOfBoundsException"; return false; } return true; }',
           'static Value _array_load(Context *c,Arr *a,int32_t i) { if(!_array_check(c,a,i)) return _zero(); _log(c,"array_load",a->id,NULL,i); return a->values[i]; }',
           'static void _array_store(Context *c,Arr *a,int32_t i,Value v) { if(!_array_check(c,a,i)) return; _log(c,"array_store",a->id,NULL,i); a->values[i]=v; }',
           'static const Text *_new_text(Context *c,const uint32_t *p,size_t n) { if (n>1000000) abort(); Text *t=(Text*)_alloc(c,sizeof(Text)); t->size=n; t->units=(uint32_t*)_alloc(c,n*sizeof(uint32_t)); if(n) memcpy(t->units,p,n*sizeof(uint32_t)); return t; }',
           'static bool _equal(const Text *a,const Text *b) { if (!a || !b) return a==b; if(a->size!=b->size) return false; for(size_t i=0;i<a->size;i++) if(a->units[i]!=b->units[i]) return false; return true; }',
           'static bool _text_equals(Context *c,const Text *a,const Text *b) { if(!a) { c->error="java.lang.NullPointerException"; return false; } return _equal(a,b); }',
           'static const Text *_concat(Context *c,const Text *a,const Text *b) { if(a->size+b->size>1000000) abort(); Text *t=(Text*)_alloc(c,sizeof(Text)); t->size=a->size+b->size; t->units=(uint32_t*)_alloc(c,t->size*sizeof(uint32_t)); if(a->size) memcpy(t->units,a->units,a->size*sizeof(uint32_t)); if(b->size) memcpy(t->units+a->size,b->units,b->size*sizeof(uint32_t)); return t; }',
           'static int32_t _length(Context *c,const Text *s) { if(!s) { c->error="java.lang.NullPointerException"; return 0; } return (int32_t)s->size; }',
           'static size_t _width(const Text *s,size_t i) { return s->units[i]>=0xd800 && s->units[i]<=0xdbff && i+1<s->size && s->units[i+1]>=0xdc00 && s->units[i+1]<=0xdfff ? 2 : 1; }',
           'static int32_t _char_at(Context *c,const Text *s,int32_t i) { if(!s) { c->error="java.lang.NullPointerException"; return 0; } if(i<0 || (size_t)i>=s->size) { c->error="java.lang.StringIndexOutOfBoundsException"; return 0; } return (int32_t)s->units[i]; }',
           'static const Text *_text_unit_at(Context *c,const Text *s,int32_t i) { uint32_t u=(uint32_t)_char_at(c,s,i); if(c->error) return NULL; return _new_text(c,&u,1); }',
           'static int32_t _cp_length(Context *c,const Text *s) { if(!s) { c->error="java.lang.NullPointerException"; return 0; } int32_t n=0; for(size_t i=0;i<s->size;n++) i+=_width(s,i); return n; }',
           'static const Text *_cp_at(Context *c,const Text *s,int32_t index) { if(!s) { c->error="java.lang.NullPointerException"; return NULL; } int32_t n=0; for(size_t i=0;i<s->size;n++) { size_t w=_width(s,i); if(n==index) return _new_text(c,s->units+i,w); i+=w; } c->error="java.lang.StringIndexOutOfBoundsException"; return NULL; }',
           'static const Text *_unicode_at(Context *c,const Text *s,int32_t index) { int64_t n=index; if(n<0) n+=(int64_t)s->size; if(n<0 || (uint64_t)n>=s->size) { c->error="python.IndexError"; return NULL; } return _new_text(c,s->units+n,1); }']
    layouts=[]
    for cid,fields in classes.items():
        if not all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()): continue
        tags={'bool':1,'i32':2,'i64':3,'ref':6}
        check=' && '.join('o->fields['+str(i)+'].tag=='+str(tags[t.kind]) for i,t in enumerate(fields.values())) or 'true'
        layouts.append('if(strcmp(o->kind,'+c_string(cid)+')==0) return o->size=='+str(len(fields))+' && '+check+';')
    ownership=['static bool _owned_layout(Obj *o) { '+''.join(layouts)+'return false; }',
      'static bool _claim_owned(Context *c,Obj **roots,size_t n) { Obj *nodes[10000], *owners[10000]; size_t count=0; for(size_t r=0;r<n;r++) { Obj *root=roots[r]; if(!root) continue; bool duplicate=false; for(size_t j=0;j<count;j++) if(nodes[j]==root) { if(owners[j]!=root) { c->error="SUBOBJECT_ALREADY_OWNED"; return false; } duplicate=true; break; } if(duplicate) continue; size_t pos=count; if(count==10000) { c->error="RESOURCE_LIMIT"; return false; } nodes[count]=root; owners[count++]=root; while(pos<count) { Obj *o=nodes[pos++], *known=c->objects; while(known && known!=o) known=known->next; if(!known || !_owned_layout(known)) { c->error="INVALID_INPUT"; return false; } if(o->address_dead) { c->error="c.UndefinedBehavior"; return false; } if(o->owned_root && o->owned_root!=root) { c->error="SUBOBJECT_ALREADY_OWNED"; return false; } for(size_t f=0;f<o->size;f++) if(o->fields[f].tag==6) { Obj *child=o->fields[f].data.o; if(!child) { c->error="INVALID_INPUT"; return false; } for(size_t j=0;j<count;j++) if(nodes[j]==child) { c->error=owners[j]==root ? "ALIASED_SUBOBJECT" : "SUBOBJECT_ALREADY_OWNED"; return false; } if(count==10000) { c->error="RESOURCE_LIMIT"; return false; } nodes[count]=child; owners[count++]=root; } } } for(size_t i=0;i<count;i++) nodes[i]->owned_root=owners[i]; return true; }']
    at=next(i for i,x in enumerate(lines) if x.startswith('static void _store('))+1
    lines[at:at]=ownership
    at=next(i for i,x in enumerate(lines) if x.startswith('static void *_alloc('))+1
    lines[at:at]=['static Dynamic *_dynamic_box(Context *c,const char *tag,Value value) { Dynamic *x=(Dynamic*)_alloc(c,sizeof(Dynamic)); x->tag=tag; x->value=value; x->next=c->dynamics; c->dynamics=x; return x; }', 'static Value _dynamic_unbox(Context *c,Dynamic *x,const char *tag) { if(!x || strcmp(x->tag,tag)!=0) { c->error="python.TypeError"; return _zero(); } return x->value; }']
    lines[at+2:at+2]=['static bool _dynamic_ref_class(Context *c,Dynamic *d,const char *kind) { if(!d || d->value.tag!=6 || !d->value.data.o) return false; Obj *o=c->objects; while(o && o!=d->value.data.o) o=o->next; return o && strcmp(o->kind,kind)==0; }', 'static Obj *_dynamic_ref_unbox(Context *c,Dynamic *d,bool match) { if(!match) { c->error="python.TypeError"; return NULL; } return d->value.data.o; }']
    if '"f64"' in json.dumps(program,sort_keys=True) or global_manifest is not None and any(x['type']['kind']=='f64' for x in global_manifest['globals']):
        lines.insert(0,'#include <float.h>')
        lines.insert(1,'#ifdef __FAST_MATH__\n#error fast_math_not_supported\n#endif\n#if FLT_RADIX != 2 || DBL_MANT_DIG != 53 || DBL_MAX_EXP != 1024\n#error IEEE_binary64_required\n#endif')
    lines.extend(['typedef char _require_binary64_size[sizeof(double)==8 ? 1 : -1];', 'static Value _value_d(uint64_t x) { Value v=_zero(); v.tag=9; v.data.d=x; return v; }', 'static uint64_t _f64Op(Context *c,uint64_t a,uint64_t b,const char *k) { double x,y,z; memcpy(&x,&a,8); memcpy(&y,&b,8); if(strcmp(k,"f64Div")==0 && y==0.0) { c->error="python.ZeroDivisionError"; return 0; } if(strcmp(k,"f64Add")==0) z=x+y; else if(strcmp(k,"f64Sub")==0) z=x-y; else if(strcmp(k,"f64Mul")==0) z=x*y; else if(strcmp(k,"f64Div")==0) z=x/y; else abort(); uint64_t r; memcpy(&r,&z,8); return r; }', 'static bool _f64Compare(Context *c,uint64_t a,uint64_t b,const char *k) { (void)c; double x,y; memcpy(&x,&a,8); memcpy(&y,&b,8); if(strcmp(k,"f64Eq")==0) return x==y; if(strcmp(k,"f64Lt")==0) return x<y; if(strcmp(k,"f64Le")==0) return x<=y; if(strcmp(k,"f64Gt")==0) return x>y; if(strcmp(k,"f64Ge")==0) return x>=y; abort(); }'])
    if has_bigint:
        lines.insert(0,'#include <gmp.h>')
        lines=[line.replace('union Allocation *next; max_align_t align;', 'struct { union Allocation *next; void (*cleanup)(void *); } info; max_align_t align;').replace('a->next=c->allocations','a->info.next=c->allocations').replace('next=a->next;', 'next=a->info.next;').replace('free(a); a=next;', 'if(a->info.cleanup) a->info.cleanup(a+1); free(a); a=next;').replace('c->allocations=a; return a+1;', 'a->info.cleanup=NULL; c->allocations=a; return a+1;').replace('const Text *u; Obj *o;', 'const Text *u; const BigInt *z; Obj *o;') for line in lines]
        at=next(i for i,x in enumerate(lines) if x.startswith('typedef struct Obj Obj;'))
        lines.insert(at,'typedef struct { mpz_t value; } BigInt;')
        at=next(i for i,x in enumerate(lines) if x.startswith('static void *_alloc('))
        lines[at:at]=['static Value _value_z(const BigInt *x) { Value v=_zero(); v.tag=8; v.data.z=x; return v; }', 'static const BigInt *_bigFromI32(Context *,int32_t);']
        lines=[line.replace('else if(tag==7) a->values[i].data.a=NULL; else if(tag==10) a->values[i].data.m=NULL; else if(tag==11) a->values[i].data.y=initialDynamic; else if(tag==13) a->values[i].data.p=NULL;', 'else if(tag==7) a->values[i].data.a=NULL; else if(tag==10) a->values[i].data.m=NULL; else if(tag==11) a->values[i].data.y=initialDynamic; else if(tag==13) a->values[i].data.p=NULL; else if(tag==8) a->values[i].data.z=_bigFromI32(c,0);') for line in lines]
        at=next(i for i,x in enumerate(lines) if x.startswith('static const Text *_unicode_at('))+1
        lines[at:at]=[
          'static void _bigCleanup(void *p) { mpz_clear(((BigInt*)p)->value); }',
          'static BigInt *_bigNew(Context *c) { BigInt *x=(BigInt*)_alloc(c,sizeof(BigInt)); ((Allocation*)x-1)->info.cleanup=_bigCleanup; mpz_init(x->value); return x; }',
          'static const BigInt *_bigChecked(BigInt *x) { size_t n=mpz_sizeinbase(x->value,10); if(n>4097) abort(); char text[4100]; mpz_get_str(text,10,x->value); if(strlen(text)-(text[0]==45)>4096) abort(); return x; }',
          'static const BigInt *_bigCopy(Context *c,const BigInt *x) { if(!x) abort(); BigInt *v=_bigNew(c); mpz_set(v->value,x->value); return _bigChecked(v); }',
          'static const BigInt *_bigParse(Context *c,const char *text) { BigInt *x=_bigNew(c); if(mpz_set_str(x->value,text,10)!=0) abort(); return _bigChecked(x); }',
          'static const BigInt *_bigFromI32(Context *c,int32_t value) { BigInt *x=_bigNew(c); mpz_set_si(x->value,(long)value); return x; }',
          'static const BigInt *_bigOp(Context *c,const BigInt *a,const BigInt *b,int op) { BigInt *x=_bigNew(c); if(op==0) mpz_add(x->value,a->value,b->value); else if(op==1) mpz_sub(x->value,a->value,b->value); else mpz_mul(x->value,a->value,b->value); return _bigChecked(x); }',
          'static const BigInt *_bigDiv(Context *c,const BigInt *a,const BigInt *b,bool quotient) { if(mpz_cmp_si(b->value,0)==0) { c->error="python.ZeroDivisionError"; return NULL; } BigInt *q=_bigNew(c),*r=_bigNew(c); mpz_fdiv_qr(q->value,r->value,a->value,b->value); return _bigChecked(quotient?q:r); }',
          'static int32_t _bigIndex(Context *c,const BigInt *i) { if(mpz_cmp_si(i->value,INT32_MIN)<0 || mpz_cmp_si(i->value,INT32_MAX)>0) { c->error="python.IndexError"; return 0; } return (int32_t)mpz_get_si(i->value); }',
          'static const Text *_unicodeAtBig(Context *c,const Text *s,const BigInt *i) { if(mpz_cmp_si(i->value,INT32_MIN)<0 || mpz_cmp_si(i->value,INT32_MAX)>0) { c->error="python.IndexError"; return NULL; } return _unicode_at(c,s,(int32_t)mpz_get_si(i->value)); }']
    link='info.next' if has_bigint else 'next'
    lines.append('static void *_resize(Context *c,void *p,size_t n) { Allocation *old=((Allocation*)p)-1; Allocation **link=&c->allocations; while(*link && *link!=old) link=&(*link)->'+link+'; if(!*link) abort(); Allocation *next=old->'+link+'; Allocation *a=(Allocation*)realloc(old,sizeof(Allocation)+n); if(!a) abort(); a->'+link+'=next; *link=a; return a+1; }')
    lines.append('static void _array_append(Context *c,Arr *a,Value v) { if(!a) { c->error="java.lang.NullPointerException"; return; } if(a->size>=1000000 || c->elements>=1000000) abort(); _log(c,"array_append",a->id,NULL,(int64_t)a->size); if(a->size==a->capacity) { size_t n=a->capacity ? a->capacity*2 : 4; if(n>1000000) n=1000000; a->values=(Value*)_resize(c,a->values,n*sizeof(Value)); a->capacity=n; } a->values[a->size++]=v; c->elements++; a->address_epoch++; }')
    lines.append('static void _array_pop(Context *c,Arr *a) { if(!a) { c->error="java.lang.NullPointerException"; return; } if(!a->size) { c->error="java.lang.ArrayIndexOutOfBoundsException"; return; } _log(c,"array_pop",a->id,NULL,(int64_t)(a->size-1)); memset(&a->values[--a->size],0,sizeof(Value)); c->elements--; a->address_epoch++; }')
    lines.extend([
      'static Addr *_address_mint(Context *c,void *base,bool array,size_t field,const char *name,int64_t offset) { bool dead=array ? ((Arr*)base)->address_dead : ((Obj*)base)->address_dead; if(dead) { c->error="c.UndefinedBehavior"; return NULL; } if(c->address_count>=10000) abort(); c->address_count++; Addr *p=(Addr*)_alloc(c,sizeof(Addr)); p->owner=c; p->base=base; p->array=array; p->field=field; p->name=name; p->offset=offset; p->epoch=array ? ((Arr*)base)->address_epoch : ((Obj*)base)->address_epoch; p->tag=array ? ((Arr*)base)->tag : ((Obj*)base)->fields[field].tag; if(p->tag<1 || p->tag>3) { c->error="INVALID_INPUT"; return NULL; } p->next=c->addresses; c->addresses=p; return p; }',
      'static int64_t _address_check(Context *c,Addr *p) { if(!p) { c->error="c.UndefinedBehavior"; return 0; } Addr *owned=c->addresses; while(owned && owned!=p) owned=owned->next; if(!owned || p->owner!=c) { c->error="INVALID_INPUT"; return 0; } bool dead=p->array ? ((Arr*)p->base)->address_dead : ((Obj*)p->base)->address_dead; size_t epoch=p->array ? ((Arr*)p->base)->address_epoch : ((Obj*)p->base)->address_epoch; int64_t n=p->array ? (int64_t)((Arr*)p->base)->size : 1; if(dead || epoch!=p->epoch || p->offset<0 || p->offset>n) { c->error="c.UndefinedBehavior"; return 0; } return n; }',
      'static Addr *_address_array(Context *c,Arr *a,int64_t i) { if(!a) { c->error="c.UndefinedBehavior"; return NULL; } bool found=false; for(Arr *x=c->arrays;x;x=x->next) if(x==a) found=true; if(!found) { c->error="INVALID_INPUT"; return NULL; } if(i<0 || i>(int64_t)a->size) { c->error="c.UndefinedBehavior"; return NULL; } return _address_mint(c,a,true,0,NULL,i); }',
      'static Addr *_address_field(Context *c,Obj *o,size_t field,const char *name) { if(!o) { c->error="c.UndefinedBehavior"; return NULL; } bool found=false; for(Obj *x=c->objects;x;x=x->next) if(x==o) found=true; if(!found || field>=o->size) abort(); return _address_mint(c,o,false,field,name,0); }',
      'static Addr *_address_add(Context *c,Addr *p,int64_t d) { int64_t n=_address_check(c,p); if(c->error) return NULL; if(d < -p->offset || d > n-p->offset) { c->error="c.UndefinedBehavior"; return NULL; } return _address_mint(c,p->base,p->array,p->field,p->name,p->offset+d); }',
      'static Value _address_load(Context *c,Addr *p) { int64_t n=_address_check(c,p); if(c->error) return _zero(); if(p->offset==n) { c->error="c.UndefinedBehavior"; return _zero(); } if((p->array ? ((Arr*)p->base)->tag : ((Obj*)p->base)->fields[p->field].tag)!=p->tag) { c->error="INVALID_INPUT"; return _zero(); } return p->array ? _array_load(c,(Arr*)p->base,(int32_t)p->offset) : _load(c,(Obj*)p->base,p->field,p->name); }',
      'static void _address_store(Context *c,Addr *p,Value v) { int64_t n=_address_check(c,p); if(c->error) return; if(p->offset==n) { c->error="c.UndefinedBehavior"; return; } if(v.tag!=p->tag || (p->array ? ((Arr*)p->base)->tag : ((Obj*)p->base)->fields[p->field].tag)!=p->tag) { c->error="INVALID_INPUT"; return; } if(p->array) _array_store(c,(Arr*)p->base,(int32_t)p->offset,v); else _store(c,(Obj*)p->base,p->field,p->name,v); }',
      'static bool _address_pair(Context *c,Addr *a,Addr *b) { (void)_address_check(c,a); if(c->error) return false; (void)_address_check(c,b); if(c->error) return false; if(a->base!=b->base || a->array!=b->array || (!a->array && a->field!=b->field)) { c->error="c.UnsupportedPointerComparison"; return false; } return true; }',
      'static bool _address_equal(Context *c,Addr *a,Addr *b) { if(!a || !b) return a==b; if(!_address_pair(c,a,b)) return false; return a->offset==b->offset; }',
      'static bool _address_less(Context *c,Addr *a,Addr *b) { if(!_address_pair(c,a,b)) return false; return a->offset<b->offset; }',
      'static int64_t _address_diff(Context *c,Addr *a,Addr *b) { if(!_address_pair(c,a,b)) return 0; return a->offset-b->offset; }',
      'static void _address_invalidate(Context *c,void *base,bool array) { if(!base) abort(); bool found=false; if(array) { for(Arr *x=c->arrays;x;x=x->next) if(x==base) found=true; if(found) ((Arr*)base)->address_dead=true; } else { for(Obj *x=c->objects;x;x=x->next) if(x==base) found=true; if(found) { Obj *o=(Obj*)base; if(o->owned_root && o->owned_root!=o) { c->error="OWNED_SUBOBJECT_INVALIDATION"; return; } if(o->owned_root) { for(Obj *x=c->objects;x;x=x->next) if(x->owned_root==o) x->address_dead=true; } else o->address_dead=true; } } if(!found) abort(); }'
    ])
    lines.extend(['static PException *_exception_new(Context *c,const char *type,const char *const *ancestors,size_t n,const Text *message) { PException *e=(PException*)_alloc(c,sizeof(PException)); e->type=type; e->count=n; e->ancestors=(const char**)_alloc(c,n*sizeof(char*)); if(n) memcpy(e->ancestors,ancestors,n*sizeof(char*)); e->message=_new_text(c,message->units,message->size); return e; }', 'static bool _matches_exception(PException *e,const char *name) { if(!e) return false; if(strcmp(e->type,name)==0) return true; for(size_t i=0;i<e->count;i++) if(strcmp(e->ancestors[i],name)==0) return true; return false; }'])
    cleanup='if(a->info.cleanup) a->info.cleanup(a+1); ' if has_bigint else ''
    lines.append('static void _dealloc(Context *c,void *p) { Allocation *a=((Allocation*)p)-1; Allocation **link=&c->allocations; while(*link && *link!=a) link=&(*link)->'+link+'; if(!*link) abort(); *link=a->'+link+'; '+cleanup+'free(a); }')
    lines.extend([
      'static Dict *_dict_new(Context *c,int tag,const char *nominal) { if(c->sequence>=10000) abort(); Dict *d=(Dict*)_alloc(c,sizeof(Dict)); d->id=++c->sequence; d->tag=tag; d->nominal=nominal; d->next=c->dictionaries; c->dictionaries=d; d->size=0; d->capacity=0; d->entries=(DictEntry*)_alloc(c,0); _log(c,"dict_new",d->id,NULL,0); return d; }',
      'static size_t _dict_index(Dict *d,const Text *key) { if(!key) abort(); for(size_t i=0;i<d->size;i++) if(_equal(d->entries[i].key,key)) return i; return d->size; }',
      'static int32_t _dict_length(Context *c,Dict *d) { if(!d) { c->error="java.lang.NullPointerException"; return 0; } _log(c,"dict_length",d->id,NULL,0); return (int32_t)d->size; }',
      'static const Text *_dict_key_at(Context *c,Dict *d,int32_t i) { if(!d) { c->error="java.lang.NullPointerException"; return NULL; } if(i<0 || (size_t)i>=d->size) { c->error="python.IndexError"; return NULL; } _log(c,"dict_key_at",d->id,NULL,i); return _new_text(c,d->entries[i].key->units,d->entries[i].key->size); }',
      'static bool _dict_contains(Context *c,Dict *d,const Text *key) { if(!d) { c->error="java.lang.NullPointerException"; return false; } _log(c,"dict_contains",d->id,NULL,0); return _dict_index(d,key)<d->size; }',
      'static Value _dict_get(Context *c,Dict *d,const Text *key) { if(!d) { c->error="java.lang.NullPointerException"; return _zero(); } size_t i=_dict_index(d,key); if(i==d->size) { c->error="python.KeyError"; return _zero(); } _log(c,"dict_get",d->id,NULL,0); return d->entries[i].value; }',
      'static void _dict_set(Context *c,Dict *d,const Text *key,Value value) { if(!d) { c->error="java.lang.NullPointerException"; return; } size_t i=_dict_index(d,key); bool fresh=i==d->size; if(fresh && (c->elements>=1000000 || key->size>1000000-c->key_units)) abort(); _log(c,"dict_set",d->id,NULL,0); if(fresh) { if(d->size==d->capacity) { size_t n=d->capacity ? d->capacity*2 : 4; if(n>1000000) n=1000000; d->entries=(DictEntry*)_resize(c,d->entries,n*sizeof(DictEntry)); d->capacity=n; } d->entries[i].key=_new_text(c,key->units,key->size); d->size++; c->elements++; c->key_units+=key->size; } d->entries[i].value=value; }',
      'static void _dict_delete(Context *c,Dict *d,const Text *key) { if(!d) { c->error="java.lang.NullPointerException"; return; } size_t i=_dict_index(d,key); if(i==d->size) { c->error="python.KeyError"; return; } _log(c,"dict_delete",d->id,NULL,0); const Text *owned=d->entries[i].key; c->key_units-=owned->size; _dealloc(c,owned->units); _dealloc(c,(void*)owned); for(size_t j=i+1;j<d->size;j++) d->entries[j-1]=d->entries[j]; d->size--; c->elements--; }'])
    if global_manifest is not None:
        lines=[line.replace('size_t event_count; const Event *events; } Result;', 'size_t event_count; const Event *events; bool borrowed; } Result;').replace('Allocation *a=r->allocations; while (a)', 'Allocation *a=r->borrowed ? NULL : r->allocations; while (a)') for line in lines]
        count=len(global_manifest['globals']);lines.append('typedef struct { Context ctx; Value slots['+str(max(1,count))+']; } Project;')
        lines.append('static int _globalIndex(const char *name) {')
        for index,declaration in enumerate(global_manifest['globals']): lines.append('  if(strcmp(name,'+c_string(declaration['name'])+')==0) return '+str(index)+';')
        lines.extend(['  return -1;','}', 'static bool _globalValid(Context *ctx,int index,Value value) { switch(index) {'])
        for index,declaration in enumerate(global_manifest['globals']):
            t=declaration['type'];kind=t['kind'];tag={'bool':1,'i32':2,'i64':3,'bigint':8,'f64':9,'text':4,'unicode':5,'bytes':5,'dynamic':11}[kind]
            if kind=='dynamic':
                owned='return '+('strcmp(d->tag,'+c_string(repr(Type('jsobject')))+')==0 || strcmp(d->tag,'+c_string(repr(Type('jsnull')))+')==0 || strcmp(d->tag,'+c_string(repr(Type('jsundefined')))+')==0' if declaration.get('constraint')=='js-object-or-nullish' else 'true')+';'
                lines.append('  case '+str(index)+': if(value.tag==20 || value.tag==21) return true; if(value.tag!=11 || !value.data.y) return false; for(Dynamic *d=ctx->dynamics;d;d=d->next) if(d==value.data.y) { '+owned+' } return false;')
            elif kind=='bigint': lines.append('  case '+str(index)+': return value.tag==8 && value.data.z!=NULL;')
            elif kind in ('text','unicode','bytes'):
                field='t' if kind=='text' else 'u';maximum=65535 if kind=='text' else 255 if kind=='bytes' else 1114111;nullable=t.get('nullable',False)
                lines.append('  case '+str(index)+': { if(value.tag!='+str(tag)+') return false; const Text *v=value.data.'+field+'; if(!v) return '+('true' if nullable else 'false')+'; if(v->size>1000000 || (v->size && !v->units)) return false; for(size_t i=0;i<v->size;i++) if(v->units[i]>'+str(maximum)+'u) return false; return true; }')
            else: lines.append('  case '+str(index)+': return value.tag=='+str(tag)+';')
        lines.extend(['  default: return false; } }',
          'static Value _globalCopy(Context *c,int index,Value value) { (void)index; if(value.tag==20 || value.tag==21) return _value_y(_dynamic_box(c,value.tag==20 ? '+c_string(repr(Type('jsnull')))+' : '+c_string(repr(Type('jsundefined')))+',_zero())); if((value.tag==4 && value.data.t) || (value.tag==5 && value.data.u)) { const Text *v=value.tag==4 ? value.data.t : value.data.u; const Text *copy=_new_text(c,v->units,v->size); if(value.tag==4) value.data.t=copy; else value.data.u=copy; } return value; }',
          'static Value _globalRead(Context *c,const char *name) { Project *p=(Project*)c->project; int i=_globalIndex(name); if(!p || i<0) { c->error="INVALID_GLOBAL"; return _zero(); } _log(c,"global_load",0,name,0); return p->slots[i]; }',
          'static void _globalWrite(Context *c,const char *name,Value value) { Project *p=(Project*)c->project; int i=_globalIndex(name); if(!p || i<0 || !_globalValid(c,i,value)) { c->error="INVALID_GLOBAL"; return; } value=_globalCopy(c,i,value); _log(c,"global_store",0,name,0); p->slots[i]=value; }',
          ('extern "C" ' if cpp else '')+('void project_release(Project *p) { if(!p) return; Allocation *a=p->ctx.allocations; while(a) { Allocation *next=a->info.next; if(a->info.cleanup) a->info.cleanup(a+1); free(a); a=next; } free(p); }' if has_bigint else 'void project_release(Project *p) { if(!p) return; Allocation *a=p->ctx.allocations; while(a) { Allocation *next=a->next; free(a); a=next; } free(p); }'),
          ('extern "C" ' if cpp else '')+'Project *newProject(const Value *initial,size_t n) { if(n!='+str(count)+' || (n && !initial)) return NULL; Project *p=(Project*)calloc(1,sizeof(Project)); if(!p) abort(); p->ctx.project=p; for(size_t i=0;i<n;i++) { if(!_globalValid(&p->ctx,(int)i,initial[i])) { project_release(p); return NULL; } p->slots[i]=_globalCopy(&p->ctx,(int)i,initial[i]); } return p; }'])
    if global_manifest is not None and has_bigint: lines=[line.replace('(void)index; if((value.tag==4', '(void)index; if(value.tag==8) { value.data.z=_bigCopy(c,value.data.z); return value; } if((value.tag==4') for line in lines]
    if effect_manifest is not None:
        lines.append(('extern "C" ' if cpp else 'extern ')+'unsigned char *SHA256(const unsigned char *,size_t,unsigned char *);')
        lines.append('static const EffectBinding *_effect_find(Context *c,const char *symbol) { for(size_t i=0;i<c->effect_count;i++) if(strcmp(c->effects[i].symbol,symbol)==0) return &c->effects[i]; return NULL; }')
        lines.append('static Value _effect(Context *c,const char *symbol,Value *args,size_t n,int tag) { const EffectBinding *b=_effect_find(c,symbol); if(!b || !b->callback) { c->error="INVALID_EFFECT_BINDING"; return _zero(); } Value v=b->callback(n,args); if(v.tag!=tag) { c->error="INVALID_EFFECT_RESULT"; return _zero(); } if(tag==5) { const Text *t=v.data.u; if(!t || t->size>1000000 || (t->size && !t->units)) { c->error="INVALID_EFFECT_RESULT"; return _zero(); } for(size_t i=0;i<t->size;i++) if(t->units[i]>255u) { c->error="INVALID_EFFECT_RESULT"; return _zero(); } v=_value_u(_new_text(c,t->units,t->size)); } return v; }')
        lines.append('static bool _validate_effects(const EffectBinding *bindings,size_t count) { if(count!='+str(len(effect_manifest['effects']))+' || (count && !bindings)) return false; for(size_t i=0;i<count;i++) { if(!bindings[i].symbol || !bindings[i].permitted || !bindings[i].callback || !bindings[i].artifact) return false; for(size_t j=0;j<i;j++) if(strcmp(bindings[i].symbol,bindings[j].symbol)==0) return false; }')
        for effect in effect_manifest['effects']:
            symbol=c_string(effect['symbol']);digest=bytes.fromhex(effect['artifactSha256']);arr=', '.join(str(x) for x in digest)
            lines.append('  { const EffectBinding *b=NULL; const unsigned char expected[32]={'+arr+'}; unsigned char actual[32]; for(size_t i=0;i<count;i++) if(strcmp(bindings[i].symbol,'+symbol+')==0) b=&bindings[i]; if(!b || !SHA256(b->artifact,b->artifact_size,actual)) return false; for(size_t i=0;i<32;i++) if(actual[i]!=expected[i]) return false; }')
        lines.extend(['  return true;','}'])
    for bits in ('32','64'):
        lines.append('static int'+bits+'_t _bits'+bits+'(uint'+bits+'_t x) { int'+bits+'_t r; memcpy(&r,&x,sizeof r); return r; }')
        for kind,symbol in (('add','+'),('sub','-'),('mul','*')): lines.append('static int'+bits+'_t _'+kind+bits+'(int'+bits+'_t a,int'+bits+'_t b) { return _bits'+bits+'((uint'+bits+'_t)a '+symbol+' (uint'+bits+'_t)b); }')
        lines.append('static int'+bits+'_t _div'+bits+'(Context *c,int'+bits+'_t a,int'+bits+'_t b) { if (!b) { c->error="java.lang.ArithmeticException"; return 0; } if (a==INT'+bits+'_MIN && b == -1) return INT'+bits+'_MIN; return a/b; }')
    if has_js:
        js_tags=('jsundefined','jsnull','jsobject','bool','i32','f64','text','jsfunction')+(('bigint',) if has_bigint else ())
        js_cases='if(strcmp(d->tag,'+c_string(repr(Type('jssymbol')))+')==0) { if(!d->value.data.s || d->value.data.s->owner!=c) { c->error="INVALID_INPUT"; return 0; } return 10; } '+ ' '.join('if(strcmp(d->tag,'+c_string(repr(Type(k)))+')==0) { '+('if(!d->value.data.f || d->value.data.f->owner!=c) { c->error="INVALID_INPUT"; return 0; } ' if k=='jsfunction' else '')+'return '+str(i+1)+'; }' for i,k in enumerate(js_tags))
        lines.extend([
          'static Value _value_s(JSSymbol *x) { Value v=_zero(); v.tag=22; v.data.s=x; return v; }',
          'static int _js_kind(Context *c,Dynamic *d) { if(!d) { c->error="INVALID_INPUT"; return 0; } '+js_cases+' c->error="UNSUPPORTED_JS_VALUE"; return 0; }',
          'static JSObj *_js_object_new(Context *c) { if(c->sequence>=10000) abort(); JSObj *o=(JSObj*)_alloc(c,sizeof(JSObj)); memset(o,0,sizeof *o); o->id=++c->sequence; o->owner=c; _log(c,"js_object_new",o->id,NULL,0); return o; }',
          'static bool _js_check(Context *c,JSObj *o) { if(!o || o->owner!=c) { c->error="INVALID_INPUT"; return false; } return true; }',
          'static bool _js_truthy(Context *c,Dynamic *d) { int k=_js_kind(c,d); if(k==1 || k==2) return false; if(k==3) return _js_check(c,d->value.data.j); if(k==8 || k==10) return true; if(k==4) return d->value.data.b; if(k==5) return d->value.data.i!=0; if(k==6) { double n; memcpy(&n,&d->value.data.d,8); return n!=0 && n==n; } if(k==7) return d->value.data.t && d->value.data.t->size>0; return false; }',
          'static const Text *_js_typeof(Context *c,Dynamic *d) { int k=_js_kind(c,d); if(c->error) return NULL; const char *s=k==1 ? "undefined" : k==2 || k==3 ? "object" : k==4 ? "boolean" : k==5 || k==6 ? "number" : k==8 ? "function" : k==10 ? "symbol" : "string"; size_t n=strlen(s); uint32_t *units=(uint32_t*)_alloc(c,n*sizeof(uint32_t)); for(size_t i=0;i<n;i++) units[i]=(unsigned char)s[i]; return _new_text(c,units,n); }',
          'static const Text *_js_to_property_key(Context *c,Dynamic *d) { int k=_js_kind(c,d); if(c->error) return NULL; if(k==7) return d->value.data.t; uint32_t units[32]; size_t n=0; if(k==5) { int64_t x=d->value.data.i; bool neg=x<0; if(neg) x=-x; do { units[n++]=(uint32_t)(48+x%10); x/=10; } while(x); if(neg) units[n++]=45; for(size_t i=0;i<n/2;i++) { uint32_t v=units[i]; units[i]=units[n-1-i]; units[n-1-i]=v; } } else { const char *s=k==1 ? "undefined" : k==2 ? "null" : k==4 ? (d->value.data.b ? "true" : "false") : NULL; if(!s) { c->error="UNSUPPORTED_JS_PROPERTY_KEY"; return NULL; } while(s[n]) { units[n]=(unsigned char)s[n]; n++; } } return _new_text(c,units,n); }',
          'static bool _js_strict_equal(Context *c,Dynamic *a,Dynamic *b) { int ak=_js_kind(c,a),bk=_js_kind(c,b); if(c->error) return false; if((ak==5 || ak==6) && (bk==5 || bk==6)) { double x,y; if(ak==5) x=(double)a->value.data.i; else memcpy(&x,&a->value.data.d,8); if(bk==5) y=(double)b->value.data.i; else memcpy(&y,&b->value.data.d,8); return x==y; } if(ak!=bk) return false; if(ak==1 || ak==2) return true; if(ak==3) { if(!_js_check(c,a->value.data.j) || !_js_check(c,b->value.data.j)) return false; return a->value.data.j==b->value.data.j; } if(ak==8) return a->value.data.f==b->value.data.f; if(ak==10) return a->value.data.s==b->value.data.s; if(ak==4) return a->value.data.b==b->value.data.b; if(ak==7) return _equal(a->value.data.t,b->value.data.t); c->error="UNSUPPORTED_JS_VALUE"; return false; }',
          'static void _js_set_prototype(Context *c,JSObj *o,Dynamic *v) { if(!_js_check(c,o)) return; if(o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return; } int k=_js_kind(c,v); if(c->error) return; JSObj *p=NULL; if(k==3) { p=v->value.data.j; if(!_js_check(c,p)) return; } else if(k!=2) { c->error="javascript.TypeError"; return; } if(o==c->js_default_prototype && p!=o->prototype) { c->error="javascript.TypeError"; return; } for(JSObj *x=p;x;x=x->prototype) if(x==o) { c->error="javascript.TypeError"; return; } _log(c,"js_prototype_set",o->id,NULL,0); o->prototype=p; }',
          'static void _js_set_literal_prototype(Context *c,JSObj *o,Dynamic *value) { if(!_js_check(c,o)) return; int k=_js_kind(c,value); if(c->error) return; if(k==2 || k==3) _js_set_prototype(c,o,value); }',
          'static JSProp *_js_find(JSObj *o,const Text *key) { for(JSProp *p=o->first;p;p=p->next) if(_equal(p->key,key)) return p; return NULL; }',
          'static size_t _js_accessor_units(JSProp *p) { return p && p->accessor ? (p->getter?p->getter->size:0)+(p->setter?p->setter->size:0)+((p->getter_cb || p->getter_dyn)?1+p->getter_count:0)+((p->setter_cb || p->setter_dyn)?1+p->setter_count:0) : 0; }',
          'static Dynamic *_js_call_builtin(Context *c,Dynamic *fn,Dynamic *receiver,Dynamic **args,size_t count) { int fk=_js_kind(c,fn),rk=_js_kind(c,receiver); if(c->error) return NULL; if(fk!=8) { c->error="javascript.TypeError"; return NULL; } if(fn->value.data.f->function) { c->error="UNSUPPORTED_FEATURE"; return NULL; } const char *name=fn->value.data.f->name; Dynamic *arg=count ? args[0] : _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); const char *sep=strchr(name,35); if(sep) { size_t len=(size_t)(sep-name); int category=len==6 && strncmp(name,"String",6)==0 ? 7 : len==7 && strncmp(name,"Boolean",7)==0 ? 4 : len==6 && strncmp(name,"Number",6)==0 ? 5 : 0; const char *method=sep+1; Dynamic *actual=receiver; int kind=rk; if(kind==3) { JSObj *o=receiver->value.data.j; if(o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return NULL; } if(!o->boxed) { c->error="javascript.TypeError"; return NULL; } actual=o->boxed; kind=_js_kind(c,actual); if(c->error) return NULL; } if(!category || (category==5 ? kind!=5 && kind!=6 : kind!=category)) { c->error="javascript.TypeError"; return NULL; } if(strcmp(method,"valueOf")==0) return actual; if(strcmp(method,"toString")!=0 || category==5 && count>0) { c->error="UNSUPPORTED_FEATURE"; return NULL; } if(kind==7) return actual; if(kind==6) { c->error="UNSUPPORTED_FEATURE"; return NULL; } const Text *str=_js_to_property_key(c,actual); if(c->error) return NULL; return _dynamic_box(c,'+c_string(repr(Type('text')))+',_value_t(str)); } if(strcmp(name,"isPrototypeOf")==0) { int ak=_js_kind(c,arg); if(c->error) return NULL; bool found=false; if(ak==3) { if(rk==1 || rk==2) { c->error="javascript.TypeError"; return NULL; } if(rk!=3) { c->error="UNSUPPORTED_FEATURE"; return NULL; } for(JSObj *x=arg->value.data.j->prototype;x;x=x->prototype) if(x==receiver->value.data.j) { found=true; break; } } return _dynamic_box(c,'+c_string(repr(Type('bool')))+',_value_b(found)); } if(strcmp(name,"toString")==0) { if(rk==10) { c->error="UNSUPPORTED_FEATURE"; return NULL; } const char *labels[]={"","Undefined","Null","Object","Boolean","Number","Number","String","Function"}; const char *label=labels[rk]; if(rk==3) { JSObj *o=receiver->value.data.j; if(o->intrinsic) label=o->intrinsic; else if(o->boxed) label=labels[_js_kind(c,o->boxed)]; } uint32_t chars[32]; size_t n=0; const char *start="[object "; while(*start) chars[n++]=(unsigned char)*start++; while(*label) chars[n++]=(unsigned char)*label++; chars[n++]=93; return _dynamic_box(c,'+c_string(repr(Type('text')))+',_value_t(_new_text(c,chars,n))); } if(rk==1 || rk==2) { c->error="javascript.TypeError"; return NULL; } if(rk!=3) { c->error="UNSUPPORTED_FEATURE"; return NULL; } if(strcmp(name,"valueOf")==0) return receiver; if(strcmp(name,"hasOwnProperty")==0 || strcmp(name,"propertyIsEnumerable")==0) { const Text *key=_js_to_property_key(c,arg); if(c->error) return NULL; JSObj *o=receiver->value.data.j; if(o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return NULL; } JSProp *p=_js_find(o,key); _log(c,"js_property_has",o->id,NULL,0); bool found=p && (strcmp(name,"hasOwnProperty")==0 || !p->non_enumerable); return _dynamic_box(c,'+c_string(repr(Type('bool')))+',_value_b(found)); } c->error="UNSUPPORTED_FEATURE"; return NULL; }',
          'static Dynamic *_js_function_new(Context *c,int arity,Dynamic *(*function)(Context*,JSObj*,Dynamic**,Value*),Value *captures,size_t count) { if(arity<0 || arity>64 || !function || count>64) { c->error="INVALID_INPUT"; return NULL; } if(c->sequence>=10000 || c->js_function_units+1+count>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } JSBuiltin *f=(JSBuiltin*)_alloc(c,sizeof(JSBuiltin)); memset(f,0,sizeof *f); f->owner=c; f->arity=arity; f->function=function; f->captures=captures; f->capture_count=count; c->js_function_units+=1+count; _log(c,"js_function_new",++c->sequence,NULL,0); return _dynamic_box(c,'+c_string(repr(Type('jsfunction')))+',_value_f(f)); }',
          'static Dynamic *_js_call(Context *c,Dynamic *fn,Dynamic *receiver,Dynamic **args,size_t count) { int kind=_js_kind(c,fn); if(c->error) return NULL; if(kind!=8) { c->error="javascript.TypeError"; return NULL; } JSBuiltin *f=fn->value.data.f; if(!f->function) return _js_call_builtin(c,fn,receiver,args,count); if(_js_kind(c,receiver)!=3) { if(!c->error) c->error="UNSUPPORTED_FEATURE"; return NULL; } Dynamic *passed[64]; for(int i=0;i<f->arity;i++) passed[i]=(size_t)i<count ? args[i] : _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); return f->function(c,receiver->value.data.j,passed,f->captures); }',
          'static bool _js_visible_key(Context *c,JSObj *o,const Text *key) { if(!o->intrinsic || _js_find(o,key)) return true; const char *names=NULL; '+''.join('if(strcmp(o->intrinsic,'+c_string(k)+')==0) names='+c_string(' '+ ' '.join(v)+' ')+'; ' for k,v in PRIMITIVE_PROTOTYPE_NAMES.items())+'if(!names) { c->error="UNSUPPORTED_FEATURE"; return false; } if(key->size>128) return true; char token[131]; token[0]=32; for(size_t i=0;i<key->size;i++) { if(key->units[i]>127) return true; token[i+1]=(char)key->units[i]; } token[key->size+1]=32; token[key->size+2]=0; if(strstr(names,token)) { c->error="UNSUPPORTED_FEATURE"; return false; } return true; } static bool _js_wrapper_fixed(Context *c,JSObj *o,const Text *key) { if(!o->boxed || _js_kind(c,o->boxed)!=7) return false; uint32_t length[]={108,101,110,103,116,104}; Text lk={6,length}; if(_equal(key,&lk)) return true; if(!key->size || key->size>7 || key->size>1 && key->units[0]==48) return false; size_t index=0; for(size_t i=0;i<key->size;i++) { uint32_t u=key->units[i]; if(u<48 || u>57) return false; index=index*10+u-48; } return index<o->boxed->value.data.t->size; }',
          'static Dynamic *_js_get_depth(Context *c,JSObj *o,const Text *key,int depth) { if(depth>128) { c->error="RESOURCE_LIMIT"; return NULL; } if(!_js_check(c,o) || !key) { if(!c->error) c->error="INVALID_INPUT"; return NULL; } _log(c,"js_property_get",o->id,NULL,0); for(JSObj *x=o;x;x=x->prototype) { if(!_js_visible_key(c,x,key)) return NULL; JSProp *p=_js_find(x,key); if(p) { if(p->builtin) return p->value; if(p->proto_accessor) return o->prototype ? _dynamic_box(c,'+c_string(repr(Type('jsobject')))+',_value_j(o->prototype)) : _dynamic_box(c,'+c_string(repr(Type('jsnull')))+',_zero()); if(p->accessor) return p->getter_dyn ? p->getter_dyn(c,_dynamic_box(c,'+c_string(repr(Type('jsobject')))+',_value_j(o)),p->getter_captures) : p->getter_cb ? p->getter_cb(c,o,p->getter_captures) : p->getter ? _js_get_depth(c,o,p->getter,depth+1) : _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); return p->value; } } return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); }',
          'static Dynamic *_js_object_get(Context *c,JSObj *o,const Text *key) { return _js_get_depth(c,o,key,0); }',
          'static bool _js_object_has(Context *c,JSObj *o,const Text *key,bool own) { if(!_js_check(c,o) || !key) { if(!c->error) c->error="INVALID_INPUT"; return false; } bool found=false; for(JSObj *x=o;x;x=own?NULL:x->prototype) { if(!_js_visible_key(c,x,key)) return false; if(_js_find(x,key)) { found=true; break; } } _log(c,"js_property_has",o->id,NULL,0); return found; }',
          'static JSProp *_js_property(Context *c,JSObj *o,const Text *key) { JSProp *p=_js_find(o,key); if(!p) { if(o->count+o->symbol_count+((o->iterator_symbol || o->iterator_accessor) ? 1 : 0)>=1000000 || c->key_units+key->size>1000000) abort(); p=(JSProp*)_alloc(c,sizeof(JSProp)); p->key=_new_text(c,key->units,key->size); p->value=NULL; p->getter=p->setter=NULL; p->getter_cb=NULL; p->setter_cb=NULL; p->getter_captures=p->setter_captures=NULL; p->getter_count=p->setter_count=0; p->accessor=p->non_enumerable=p->builtin=p->proto_accessor=false; p->next=NULL; if(o->last) o->last->next=p; else o->first=p; o->last=p; o->count++; c->key_units+=key->size; } return p; }',
          'static JSObj *_js_object_default_prototype(Context *c) { if(c->js_default_prototype) return c->js_default_prototype; const char *names[]={"constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"}; size_t units=0; for(size_t i=0;i<12;i++) units+=strlen(names[i]); if(c->key_units+units>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } JSObj *o=_js_object_new(c); if(c->error) return NULL; for(size_t i=0;i<12;i++) { uint32_t chars[32]; size_t n=strlen(names[i]); for(size_t j=0;j<n;j++) chars[j]=(unsigned char)names[i][j]; const Text *key=_new_text(c,chars,n); JSProp *p=_js_property(c,o,key); p->non_enumerable=true; p->proto_accessor=strcmp(names[i],"__proto__")==0; p->builtin=!p->proto_accessor; if(p->builtin) { JSBuiltin *f=(JSBuiltin*)_alloc(c,sizeof(JSBuiltin)); memset(f,0,sizeof *f); f->owner=c; f->name=names[i]; p->value=_dynamic_box(c,'+c_string(repr(Type('jsfunction')))+',_value_f(f)); } } c->js_default_prototype=o; return o; }',
          'static JSObj *_js_primitive_prototype(Context *c,int category) { JSObj *proto=c->js_primitive_prototypes[category]; if(!proto) { JSObj *root=_js_object_default_prototype(c); if(c->error) return NULL; if(c->key_units+15>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } proto=_js_object_new(c); proto->prototype=root; const char *labels[]={"String","Boolean","Number"}; const char *names[][2]={{"String#toString","String#valueOf"},{"Boolean#toString","Boolean#valueOf"},{"Number#toString","Number#valueOf"}}; proto->intrinsic=labels[category]; const char *methods[]={"toString","valueOf"}; for(size_t m=0;m<2;m++) { uint32_t units[8]; size_t n=strlen(methods[m]); for(size_t j=0;j<n;j++) units[j]=(unsigned char)methods[m][j]; Text key={n,units}; JSProp *p=_js_property(c,proto,&key); JSBuiltin *f=(JSBuiltin*)_alloc(c,sizeof(JSBuiltin)); memset(f,0,sizeof *f); f->owner=c; f->name=names[category][m]; p->value=_dynamic_box(c,'+c_string(repr(Type('jsfunction')))+',_value_f(f)); p->builtin=true; p->non_enumerable=true; } c->js_primitive_prototypes[category]=proto; } return proto; }',
          'static JSObj *_js_to_object(Context *c,Dynamic *v) { int kind=_js_kind(c,v); if(c->error) return NULL; if(kind==3) return v->value.data.j; if(kind==1 || kind==2) { c->error="javascript.TypeError"; return NULL; } int category=kind==7?0:kind==4?1:(kind==5 || kind==6)?2:-1; if(category<0) { c->error="UNSUPPORTED_FEATURE"; return NULL; } const Text *str=kind==7?v->value.data.t:NULL; size_t units=0; if(str) { if(str->size+1>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } for(size_t i=0;i<str->size;i++) { size_t n=i; do { units++; n/=10; } while(n); } if(c->key_units+units+6>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } } JSObj *proto=_js_primitive_prototype(c,category); if(c->error || !proto) return NULL; if(str && c->key_units+units+6>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } JSObj *o=_js_object_new(c); o->prototype=proto; o->boxed=v; if(str) { uint32_t length[]={108,101,110,103,116,104}; Text lk={6,length}; JSProp *p=_js_property(c,o,&lk); p->non_enumerable=true; p->value=_dynamic_box(c,'+c_string(repr(Type('i32')))+',_value_i((int32_t)str->size)); for(size_t i=0;i<str->size;i++) { uint32_t key[16]; size_t n=0,k=i; do { key[n++]=(uint32_t)(48+k%10); k/=10; } while(k); for(size_t j=0;j<n/2;j++) { uint32_t t=key[j]; key[j]=key[n-1-j]; key[n-1-j]=t; } Text kt={n,key}; p=_js_property(c,o,&kt); p->value=_dynamic_box(c,'+c_string(repr(Type('text')))+',_value_t(_new_text(c,&str->units[i],1))); } } return o; }',
          'static void _js_set_depth(Context *c,JSObj *o,const Text *key,Dynamic *value,int depth) { if(o && key && (o->intrinsic || _js_wrapper_fixed(c,o,key))) { c->error="UNSUPPORTED_FEATURE"; return; } if(depth>128) { c->error="RESOURCE_LIMIT"; return; } if(!_js_check(c,o) || !key || !value) { if(!c->error) c->error="INVALID_INPUT"; return; } for(JSObj *x=o;x;x=x->prototype) { if(!_js_visible_key(c,x,key)) return; JSProp *p=_js_find(x,key); if(p) { if(p->proto_accessor) { _log(c,"js_property_set",o->id,NULL,0); int kind=_js_kind(c,value); if(kind==2 || kind==3) _js_set_prototype(c,o,value); return; } if(p->accessor) { _log(c,"js_property_set",o->id,NULL,0); if(p->setter_dyn) p->setter_dyn(c,_dynamic_box(c,'+c_string(repr(Type('jsobject')))+',_value_j(o)),value,p->setter_captures); else if(p->setter_cb) p->setter_cb(c,o,value,p->setter_captures); else if(p->setter) _js_set_depth(c,o,p->setter,value,depth+1); return; } break; } } JSProp *p=_js_property(c,o,key); _log(c,"js_property_set",o->id,NULL,0); p->value=value; }',
          'static void _js_object_set(Context *c,JSObj *o,const Text *key,Dynamic *value) { if(o && key && (o->intrinsic || _js_wrapper_fixed(c,o,key))) { c->error="UNSUPPORTED_FEATURE"; return; } _js_set_depth(c,o,key,value,0); }',
          'static void _js_object_define_data(Context *c,JSObj *o,const Text *key,Dynamic *value) { if(o && key && (o->intrinsic || _js_wrapper_fixed(c,o,key))) { c->error="UNSUPPORTED_FEATURE"; return; } if(!_js_check(c,o) || !key || !value) { if(!c->error) c->error="INVALID_INPUT"; return; } JSProp *p=_js_property(c,o,key); c->js_accessor_units-=_js_accessor_units(p); _log(c,"js_property_define",o->id,NULL,0); p->accessor=p->non_enumerable=p->builtin=p->proto_accessor=false; p->getter=p->setter=NULL; p->getter_cb=NULL; p->setter_cb=NULL; p->getter_dyn=NULL; p->setter_dyn=NULL; p->getter_count=p->setter_count=0; p->value=value; }',
          'static void _js_object_define_forward_accessor(Context *c,JSObj *o,const Text *key,const char *mode,const Text *field) { if(o && key && (o->intrinsic || _js_wrapper_fixed(c,o,key))) { c->error="UNSUPPORTED_FEATURE"; return; } if(!_js_check(c,o) || !key || !field) { if(!c->error) c->error="INVALID_INPUT"; return; } JSProp *p=_js_find(o,key); if(p && (p->getter_dyn || p->setter_dyn)) { c->error="UNSUPPORTED_FEATURE"; return; } const Text *getter=p && p->accessor ? p->getter : NULL, *setter=p && p->accessor ? p->setter : NULL; if(strcmp(mode,"get")==0) getter=field; else setter=field; size_t units=c->js_accessor_units-_js_accessor_units(p)+(getter?getter->size:0)+(setter?setter->size:0)+(p && p->accessor && strcmp(mode,"get")!=0 && p->getter_cb ? 1+p->getter_count : 0)+(p && p->accessor && strcmp(mode,"set")!=0 && p->setter_cb ? 1+p->setter_count : 0); if(units>1000000) { c->error="RESOURCE_LIMIT"; return; } p=_js_property(c,o,key); _log(c,"js_accessor_define",o->id,NULL,0); if(!p->accessor) { p->getter_cb=NULL; p->setter_cb=NULL; p->getter_count=p->setter_count=0; } if(strcmp(mode,"get")==0) { p->getter_cb=NULL; p->getter_count=0; } else { p->setter_cb=NULL; p->setter_count=0; } p->accessor=true; p->non_enumerable=p->builtin=p->proto_accessor=false; p->getter=getter; p->setter=setter; p->value=NULL; c->js_accessor_units=units; }',
          'static void _js_object_define_callable_accessor(Context *c,JSObj *o,const Text *key,const char *mode,Dynamic *(*get)(Context*,JSObj*,Value*),void (*set)(Context*,JSObj*,Dynamic*,Value*),Value *captures,size_t count) { if(o && key && (o->intrinsic || _js_wrapper_fixed(c,o,key))) { c->error="UNSUPPORTED_FEATURE"; return; } if(!_js_check(c,o) || !key || count>64) { if(!c->error) c->error="INVALID_INPUT"; return; } JSProp *p=_js_find(o,key); if(p && (p->getter_dyn || p->setter_dyn)) { c->error="UNSUPPORTED_FEATURE"; return; } size_t previous=_js_accessor_units(p); size_t other=0; if(p && p->accessor) other=strcmp(mode,"get")==0 ? (p->setter?p->setter->size:0)+(p->setter_cb?1+p->setter_count:0) : (p->getter?p->getter->size:0)+(p->getter_cb?1+p->getter_count:0); size_t units=c->js_accessor_units-previous+other+1+count; if(units>1000000) { c->error="RESOURCE_LIMIT"; return; } p=_js_property(c,o,key); if(!p->accessor) { p->getter=p->setter=NULL; p->getter_cb=NULL; p->setter_cb=NULL; p->getter_count=p->setter_count=0; } _log(c,"js_accessor_define",o->id,NULL,0); p->accessor=true; p->non_enumerable=p->builtin=p->proto_accessor=false; p->value=NULL; if(strcmp(mode,"get")==0) { p->getter=NULL; p->getter_cb=get; p->getter_captures=captures; p->getter_count=count; } else { p->setter=NULL; p->setter_cb=set; p->setter_captures=captures; p->setter_count=count; } c->js_accessor_units=units; }',
          'static bool _js_object_delete(Context *c,JSObj *o,const Text *key) { if(o && o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return false; } if(!_js_check(c,o) || !key) { if(!c->error) c->error="INVALID_INPUT"; return false; } _log(c,"js_property_delete",o->id,NULL,0); if(_js_wrapper_fixed(c,o,key)) return false; JSProp *prev=NULL,*p=o->first; while(p && !_equal(p->key,key)) { prev=p; p=p->next; } if(p) { if(prev) prev->next=p->next; else o->first=p->next; if(o->last==p) o->last=prev; o->count--; c->key_units-=key->size; c->js_accessor_units-=_js_accessor_units(p); } return true; }',
          'static int64_t _js_index(const Text *key) { if(!key->size || key->size>10 || (key->size>1 && key->units[0]==48)) return -1; int64_t n=0; for(size_t i=0;i<key->size;i++) { if(key->units[i]<48 || key->units[i]>57) return -1; n=n*10+(int64_t)(key->units[i]-48); } return n<4294967295LL ? n : -1; }',
          'static Dynamic *_js_receiver_this(Context *c,Dynamic *receiver,bool sloppy) { int kind=_js_kind(c,receiver); if(c->error || !sloppy || kind==3) return receiver; if(kind==1 || kind==2) { c->error="UNSUPPORTED_FEATURE"; return NULL; } JSObj *boxed=_js_to_object(c,receiver); if(c->error) return NULL; return _dynamic_box(c,'+c_string(repr(Type('jsobject')))+',_value_j(boxed)); } static void _js_object_define_receiver_accessor(Context *c,JSObj *o,const Text *key,const char *mode,Dynamic *(*get)(Context*,Dynamic*,Value*),void (*set)(Context*,Dynamic*,Dynamic*,Value*),Value *captures,size_t count,bool sloppy) { if(o && key && (o->intrinsic || _js_wrapper_fixed(c,o,key))) { c->error="UNSUPPORTED_FEATURE"; return; } if(!_js_check(c,o) || !key || count>64) { if(!c->error) c->error="INVALID_INPUT"; return; } JSProp *p=_js_find(o,key); size_t previous=_js_accessor_units(p), other=0; if(p && p->accessor) other=strcmp(mode,"get")==0 ? (p->setter?p->setter->size:0)+((p->setter_cb || p->setter_dyn)?1+p->setter_count:0) : (p->getter?p->getter->size:0)+((p->getter_cb || p->getter_dyn)?1+p->getter_count:0); size_t units=c->js_accessor_units-previous+other+1+count; if(units>1000000) { c->error="RESOURCE_LIMIT"; return; } p=_js_property(c,o,key); if(c->error) return; if(!p->accessor) { p->getter=p->setter=NULL; p->getter_cb=NULL; p->setter_cb=NULL; p->getter_dyn=NULL; p->setter_dyn=NULL; p->getter_count=p->setter_count=0; } p->accessor=true; p->non_enumerable=p->builtin=p->proto_accessor=false; p->value=NULL; if(strcmp(mode,"get")==0) { p->getter=NULL; p->getter_cb=NULL; p->getter_dyn=get; p->getter_sloppy=sloppy; p->getter_captures=captures; p->getter_count=count; } else { p->setter=NULL; p->setter_cb=NULL; p->setter_dyn=set; p->setter_sloppy=sloppy; p->setter_captures=captures; p->setter_count=count; } c->js_accessor_units=units; _log(c,"js_accessor_define",o->id,NULL,0); } static Dynamic *_js_object_get_receiver(Context *c,JSObj *o,const Text *key,Dynamic *receiver) { if(!_js_check(c,o) || !key) return NULL; int kind=_js_kind(c,receiver); if(c->error) return NULL; for(JSObj *x=o;x;x=x->prototype) { if(!_js_visible_key(c,x,key)) return NULL; JSProp *p=_js_find(x,key); if(!p) continue; _log(c,"js_property_get",o->id,NULL,0); if(p->builtin) return p->value; if(p->proto_accessor) { if(kind!=3) { c->error="UNSUPPORTED_FEATURE"; return NULL; } JSObj *parent=receiver->value.data.j->prototype; return parent ? _dynamic_box(c,'+c_string(repr(Type('jsobject')))+',_value_j(parent)) : _dynamic_box(c,'+c_string(repr(Type('jsnull')))+',_zero()); } if(p->accessor) { if(p->getter_dyn) { Dynamic *r=_js_receiver_this(c,receiver,p->getter_sloppy); return c->error ? NULL : p->getter_dyn(c,r,p->getter_captures); } if(p->getter_cb || p->getter) { if(kind!=3) { c->error="UNSUPPORTED_FEATURE"; return NULL; } return p->getter_cb ? p->getter_cb(c,receiver->value.data.j,p->getter_captures) : _js_object_get(c,receiver->value.data.j,p->getter); } return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); } return p->value; } _log(c,"js_property_get",o->id,NULL,0); return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); } static bool _js_object_set_receiver(Context *c,JSObj *o,const Text *key,Dynamic *value,Dynamic *receiver) { if(!_js_check(c,o) || !key || !value) return false; int kind=_js_kind(c,receiver); _js_kind(c,value); if(c->error) return false; for(JSObj *x=o;x;x=x->prototype) { if(!_js_visible_key(c,x,key)) return false; JSProp *p=_js_find(x,key); if(!p) continue; if(p->proto_accessor) { c->error="UNSUPPORTED_FEATURE"; return false; } if(p->accessor) { _log(c,"js_property_set",o->id,NULL,0); if(p->setter_dyn) { Dynamic *r=_js_receiver_this(c,receiver,p->setter_sloppy); if(!c->error) p->setter_dyn(c,r,value,p->setter_captures); return !c->error; } if(p->setter_cb || p->setter) { if(kind!=3) { c->error="UNSUPPORTED_FEATURE"; return false; } if(p->setter_cb) p->setter_cb(c,receiver->value.data.j,value,p->setter_captures); else _js_object_set(c,receiver->value.data.j,p->setter,value); return !c->error; } return false; } break; } if(kind!=3) return false; JSObj *target=receiver->value.data.j; JSProp *own=_js_find(target,key); if(own && (own->accessor || own->proto_accessor)) return false; if(own && own->builtin) { c->error="UNSUPPORTED_FEATURE"; return false; } bool non_enumerable=own && own->non_enumerable; _js_object_define_data(c,target,key,value); if(c->error) return false; if(non_enumerable) _js_find(target,key)->non_enumerable=true; return true; }',
          'static bool _js_primitive_set_receiver(Context *c,Dynamic *receiver,const Text *key,Dynamic *value) { int kind=_js_kind(c,receiver); _js_kind(c,value); if(c->error || !key) return false; if(kind==3) return _js_object_set_receiver(c,receiver->value.data.j,key,value,receiver); if(kind==1 || kind==2) { c->error="javascript.TypeError"; return false; } int category=kind==7?0:kind==4?1:(kind==5 || kind==6)?2:-1; if(category<0) { c->error="UNSUPPORTED_FEATURE"; return false; } if(kind==7) { const Text *str=receiver->value.data.t; uint32_t length_units[]={108,101,110,103,116,104}; Text length_key={6,length_units}; if(_equal(key,&length_key)) return false; if(key->size && key->size<=7 && (key->size==1 || key->units[0]!=48)) { size_t index=0; bool valid=true; for(size_t i=0;i<key->size;i++) { uint32_t x=key->units[i]; if(x<48 || x>57) { valid=false; break; } index=index*10+x-48; } if(valid && index<str->size) return false; } } JSObj *proto=_js_primitive_prototype(c,category); if(c->error) return false; return _js_object_set_receiver(c,proto,key,value,receiver); }',
          'static Dynamic *_js_primitive_get_receiver(Context *c,Dynamic *v,const Text *key) { int kind=_js_kind(c,v); if(c->error || !key) return NULL; if(kind==3) return _js_object_get(c,v->value.data.j,key); if(kind==1 || kind==2) { c->error="javascript.TypeError"; return NULL; } int category=kind==7?0:kind==4?1:(kind==5 || kind==6)?2:-1; if(category<0) { c->error="UNSUPPORTED_FEATURE"; return NULL; } if(kind==7) { const Text *str=v->value.data.t; uint32_t length_units[]={108,101,110,103,116,104}; Text length_key={6,length_units}; if(_equal(key,&length_key)) return _dynamic_box(c,'+c_string(repr(Type('i32')))+',_value_i((int32_t)str->size)); if(key->size && key->size<=7 && (key->size==1 || key->units[0]!=48)) { size_t index=0; bool valid=true; for(size_t i=0;i<key->size;i++) { uint32_t x=key->units[i]; if(x<48 || x>57) { valid=false; break; } index=index*10+x-48; } if(valid && index<str->size) return _dynamic_box(c,'+c_string(repr(Type('text')))+',_value_t(_new_text(c,&str->units[index],1))); } } JSObj *proto=_js_primitive_prototype(c,category); if(c->error) return NULL; return _js_object_get_receiver(c,proto,key,v); }',
          'static JSIter *_js_object_keys(Context *c,JSObj *o) { if(!_js_check(c,o)) return NULL; if(o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return NULL; } size_t units=0; for(JSProp *p=o->first;p;p=p->next) if(!p->non_enumerable) units+=p->key->size+1; if(c->sequence>=10000 || c->js_iterator_units+units>1000000) abort(); const Text **keys=(const Text**)_alloc(c,o->count*sizeof(Text*)), **tmp=(const Text**)_alloc(c,o->count*sizeof(Text*)); size_t n=0; for(JSProp *p=o->first;p;p=p->next) if(!p->non_enumerable) keys[n++]=p->key; for(size_t w=1;w<n;w*=2) { for(size_t l=0;l<n;l+=2*w) { size_t m=l+w<n?l+w:n, r=l+2*w<n?l+2*w:n, i=l,j=m; for(size_t k=l;k<r;k++) { int64_t a=i<m?_js_index(keys[i]):-1, b=j<r?_js_index(keys[j]):-1; bool take=i<m && (j==r || (a>=0 && (b<0 || a<=b)) || (a<0 && b<0)); tmp[k]=take?keys[i++]:keys[j++]; } } const Text **swap=keys; keys=tmp; tmp=swap; } JSIter *it=(JSIter*)_alloc(c,sizeof(JSIter)); memset(it,0,sizeof *it); it->id=++c->sequence; it->owner=c; it->keys=keys; it->count=n; it->index=0; it->done=false; c->js_iterator_units+=units; _log(c,"js_keys_iterator",o->id,NULL,0); return it; }',
          'static Dynamic *_js_object_get_iterator_symbol(Context *c,JSObj *o) { if(!_js_check(c,o)) return NULL; _log(c,"js_iterator_symbol_get",o->id,NULL,0); for(JSObj *x=o;x;x=x->prototype) { if(x->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return NULL; } if(x->iterator_accessor) return x->iterator_accessor->getter_cb ? x->iterator_accessor->getter_cb(c,o,x->iterator_accessor->getter_captures) : _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); if(x->iterator_symbol) return x->iterator_symbol; } return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); }',
          'static Dynamic *_js_object_get_prototype(Context *c,JSObj *o) { if(!_js_check(c,o)) return NULL; _log(c,"js_prototype_get",o->id,NULL,0); return o->prototype ? _dynamic_box(c,'+c_string(repr(Type('jsobject')))+',_value_j(o->prototype)) : _dynamic_box(c,'+c_string(repr(Type('jsnull')))+',_zero()); }',
          'static bool _js_object_has_iterator_symbol(Context *c,JSObj *o) { if(!_js_check(c,o)) return false; bool found=false; for(JSObj *x=o;x;x=x->prototype) { if(x->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return false; } if(x->iterator_symbol || x->iterator_accessor) { found=true; break; } } _log(c,"js_iterator_symbol_has_inherited",o->id,NULL,0); return found; }',
          'static bool _js_object_has_own_iterator_symbol(Context *c,JSObj *o) { if(!_js_check(c,o)) return false; if(o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return false; } _log(c,"js_iterator_symbol_has",o->id,NULL,0); return o->iterator_symbol!=NULL || o->iterator_accessor!=NULL; }',
          'static void _js_object_set_iterator_symbol(Context *c,JSObj *o,Dynamic *v) { if(o && (o->boxed || o->intrinsic)) { c->error="UNSUPPORTED_FEATURE"; return; } if(!_js_check(c,o) || !v) { if(!c->error) c->error="INVALID_INPUT"; return; } for(JSObj *x=o;x;x=x->prototype) { if(x->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return; } if(x->iterator_accessor) { _log(c,"js_iterator_symbol_set",o->id,NULL,0); if(x->iterator_accessor->setter_cb) x->iterator_accessor->setter_cb(c,o,v,x->iterator_accessor->setter_captures); return; } if(x->iterator_symbol) break; } if(!o->iterator_symbol && !o->iterator_accessor && (o->count+o->symbol_count>=1000000 || c->key_units+1>1000000)) { c->error="RESOURCE_LIMIT"; return; } _log(c,"js_iterator_symbol_set",o->id,NULL,0); if(!o->iterator_symbol) { c->key_units++; o->iterator_order=++o->symbol_serial; } o->iterator_symbol=v; }',
          'static bool _js_object_delete_iterator_symbol(Context *c,JSObj *o) { if(o && (o->boxed || o->intrinsic)) { c->error="UNSUPPORTED_FEATURE"; return false; } if(!_js_check(c,o)) return false; _log(c,"js_iterator_symbol_delete",o->id,NULL,0); if(o->iterator_symbol || o->iterator_accessor) { c->js_accessor_units-=_js_accessor_units(o->iterator_accessor); o->iterator_symbol=NULL; o->iterator_accessor=NULL; o->iterator_order=0; c->key_units--; } return true; }',
          'static void _js_object_define_iterator_symbol(Context *c,JSObj *o,Dynamic *v) { if(o && (o->boxed || o->intrinsic)) { c->error="UNSUPPORTED_FEATURE"; return; } if(!_js_check(c,o) || !v) { if(!c->error) c->error="INVALID_INPUT"; return; } bool fresh=!o->iterator_symbol && !o->iterator_accessor; if(fresh && (o->count+o->symbol_count>=1000000 || c->key_units+1>1000000)) { c->error="RESOURCE_LIMIT"; return; } _log(c,"js_iterator_symbol_define",o->id,NULL,0); if(fresh) { c->key_units++; o->iterator_order=++o->symbol_serial; } c->js_accessor_units-=_js_accessor_units(o->iterator_accessor); o->iterator_accessor=NULL; o->iterator_symbol=v; }',
          'static void _js_object_define_callable_iterator_accessor(Context *c,JSObj *o,const char *mode,Dynamic *(*get)(Context*,JSObj*,Value*),void (*set)(Context*,JSObj*,Dynamic*,Value*),Value *captures,size_t count) { if(o && (o->boxed || o->intrinsic)) { c->error="UNSUPPORTED_FEATURE"; return; } if(!_js_check(c,o) || count>64) { if(!c->error) c->error="INVALID_INPUT"; return; } bool fresh=!o->iterator_symbol && !o->iterator_accessor; if(fresh && (o->count+o->symbol_count>=1000000 || c->key_units+1>1000000)) { c->error="RESOURCE_LIMIT"; return; } JSProp prior; memset(&prior,0,sizeof prior); if(o->iterator_accessor) prior=*o->iterator_accessor; JSProp next=prior; next.accessor=true; if(strcmp(mode,"get")==0) { next.getter_cb=get; next.getter_captures=captures; next.getter_count=count; } else { next.setter_cb=set; next.setter_captures=captures; next.setter_count=count; } size_t units=c->js_accessor_units-_js_accessor_units(&prior)+_js_accessor_units(&next); if(units>1000000) { c->error="RESOURCE_LIMIT"; return; } JSProp *target=(JSProp*)_alloc(c,sizeof(JSProp)); *target=next; _log(c,"js_iterator_symbol_accessor",o->id,NULL,0); if(fresh) { c->key_units++; o->iterator_order=++o->symbol_serial; } c->js_accessor_units=units; o->iterator_accessor=target; o->iterator_symbol=NULL; }',
          'static Dynamic *_js_symbol_new(Context *c,Dynamic *description) { int kind=_js_kind(c,description); if(c->error) return NULL; if(kind==10) { c->error="javascript.TypeError"; return NULL; } const Text *text=kind==1 ? NULL : _js_to_property_key(c,description); if(c->error) return NULL; size_t units=text ? text->size : 0; if(c->js_symbol_units+units>1000000 || c->sequence>=10000) { c->error="RESOURCE_LIMIT"; return NULL; } JSSymbol *symbol=(JSSymbol*)_alloc(c,sizeof(JSSymbol)); symbol->owner=c; symbol->id=++c->sequence; c->js_symbol_units+=units; _log(c,"js_symbol_new",symbol->id,NULL,0); return _dynamic_box(c,'+c_string(repr(Type('jssymbol')))+',_value_s(symbol)); } static Dynamic *_js_symbol_iterator(Context *c) { if(!c->js_iterator_symbol) { uint32_t chars[]={83,121,109,98,111,108,46,105,116,101,114,97,116,111,114}; Text text={15,chars}; Dynamic description; memset(&description,0,sizeof description); description.tag='+c_string(repr(Type('text')))+'; description.value=_value_t(&text); Dynamic *value=_js_symbol_new(c,&description); if(c->error) return NULL; c->js_iterator_symbol=value->value.data.s; } return _dynamic_box(c,'+c_string(repr(Type('jssymbol')))+',_value_s(c->js_iterator_symbol)); } static Dynamic *_js_to_property_key_value(Context *c,Dynamic *value) { int kind=_js_kind(c,value); if(c->error) return NULL; if(kind==10) return value; const Text *key=_js_to_property_key(c,value); if(c->error) return NULL; return _dynamic_box(c,'+c_string(repr(Type('text')))+',_value_t(key)); } static JSSymbol *_js_symbol_key(Context *c,Dynamic *key) { if(_js_kind(c,key)!=10) { if(!c->error) c->error="INVALID_INPUT"; return NULL; } return key->value.data.s; } static JSProp *_js_symbol_find(JSObj *o,JSSymbol *symbol) { for(JSProp *p=o->symbol_first;p;p=p->next) if(p->symbol==symbol) return p; return NULL; }',
          'static Dynamic *_js_object_get_symbol(Context *c,JSObj *o,Dynamic *key) { JSSymbol *symbol=_js_symbol_key(c,key); if(c->error) return NULL; if(symbol==c->js_iterator_symbol) return _js_object_get_iterator_symbol(c,o); if(!_js_check(c,o)) return NULL; for(JSObj *x=o;x;x=x->prototype) { if(x->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return NULL; } JSProp *p=_js_symbol_find(x,symbol); if(p) { _log(c,"js_symbol_get",o->id,NULL,0); if(p->accessor) return p->getter_cb ? p->getter_cb(c,o,p->getter_captures) : _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); return p->value; } } _log(c,"js_symbol_get",o->id,NULL,0); return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); } static bool _js_object_has_symbol(Context *c,JSObj *o,Dynamic *key,bool own) { JSSymbol *symbol=_js_symbol_key(c,key); if(c->error) return false; if(symbol==c->js_iterator_symbol) return own ? _js_object_has_own_iterator_symbol(c,o) : _js_object_has_iterator_symbol(c,o); if(!_js_check(c,o)) return false; bool found=false; for(JSObj *x=o;x;x=own?NULL:x->prototype) { if(x->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return false; } if(_js_symbol_find(x,symbol)) { found=true; break; } } _log(c,"js_symbol_has",o->id,NULL,0); return found; }',
          'static JSProp *_js_symbol_property(Context *c,JSObj *o,JSSymbol *symbol) { JSProp *p=_js_symbol_find(o,symbol); if(p) return p; if(o->count+o->symbol_count+((o->iterator_symbol || o->iterator_accessor)?1:0)>=1000000 || c->key_units+1>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } p=(JSProp*)_alloc(c,sizeof(JSProp)); memset(p,0,sizeof *p); p->symbol=symbol; p->symbol_order=++o->symbol_serial; if(o->symbol_last) o->symbol_last->next=p; else o->symbol_first=p; o->symbol_last=p; o->symbol_count++; c->key_units++; return p; } static void _js_object_set_symbol(Context *c,JSObj *o,Dynamic *key,Dynamic *value,bool define) { JSSymbol *symbol=_js_symbol_key(c,key); if(c->error) return; if(symbol==c->js_iterator_symbol) { if(define) _js_object_define_iterator_symbol(c,o,value); else _js_object_set_iterator_symbol(c,o,value); return; } if(!_js_check(c,o) || !value) return; if(o->boxed || o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return; } if(!define) for(JSObj *x=o;x;x=x->prototype) { if(x->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return; } JSProp *p=_js_symbol_find(x,symbol); if(p) { if(p->accessor) { _log(c,"js_symbol_set",o->id,NULL,0); if(p->setter_cb) p->setter_cb(c,o,value,p->setter_captures); return; } break; } } JSProp *p=_js_symbol_property(c,o,symbol); if(c->error) return; c->js_accessor_units-=_js_accessor_units(p); _log(c,define?"js_symbol_define":"js_symbol_set",o->id,NULL,0); p->value=value; p->accessor=false; p->getter_cb=NULL; p->setter_cb=NULL; p->getter_count=p->setter_count=0; }',
          'static bool _js_object_delete_symbol(Context *c,JSObj *o,Dynamic *key) { JSSymbol *symbol=_js_symbol_key(c,key); if(c->error) return false; if(symbol==c->js_iterator_symbol) return _js_object_delete_iterator_symbol(c,o); if(!_js_check(c,o)) return false; if(o->boxed || o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return false; } _log(c,"js_symbol_delete",o->id,NULL,0); JSProp *prev=NULL,*p=o->symbol_first; while(p && p->symbol!=symbol) { prev=p; p=p->next; } if(p) { if(prev) prev->next=p->next; else o->symbol_first=p->next; if(o->symbol_last==p) o->symbol_last=prev; o->symbol_count--; c->key_units--; c->js_accessor_units-=_js_accessor_units(p); } return true; }',
          'static void _js_object_define_callable_symbol_accessor(Context *c,JSObj *o,Dynamic *key,const char *mode,Dynamic *(*get)(Context*,JSObj*,Value*),void (*set)(Context*,JSObj*,Dynamic*,Value*),Value *captures,size_t count) { JSSymbol *symbol=_js_symbol_key(c,key); if(c->error) return; if(symbol==c->js_iterator_symbol) { _js_object_define_callable_iterator_accessor(c,o,mode,get,set,captures,count); return; } if(!_js_check(c,o) || count>64) return; if(o->boxed || o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return; } JSProp *old=_js_symbol_find(o,symbol); JSProp prior; memset(&prior,0,sizeof prior); if(old && old->accessor) prior=*old; JSProp next=prior; next.accessor=true; if(strcmp(mode,"get")==0) { next.getter_cb=get; next.getter_captures=captures; next.getter_count=count; } else { next.setter_cb=set; next.setter_captures=captures; next.setter_count=count; } size_t units=c->js_accessor_units-_js_accessor_units(&prior)+_js_accessor_units(&next); if(units>1000000) { c->error="RESOURCE_LIMIT"; return; } JSProp *p=_js_symbol_property(c,o,symbol); if(c->error) return; JSProp *link=p->next; size_t symbol_order=p->symbol_order; *p=next; p->symbol=symbol; p->symbol_order=symbol_order; p->next=link; _log(c,"js_symbol_accessor",o->id,NULL,0); c->js_accessor_units=units; }',
          'static JSIter *_js_object_symbol_keys(Context *c,JSObj *o) { if(!_js_check(c,o)) return NULL; if(o->intrinsic) { c->error="UNSUPPORTED_FEATURE"; return NULL; } size_t count=o->symbol_count+(o->iterator_order?1:0); if(c->sequence>=10000 || c->js_iterator_units+count>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } Dynamic **keys=(Dynamic**)_alloc(c,count*sizeof(Dynamic*)); size_t i=0; bool pending=o->iterator_order!=0; for(JSProp *p=o->symbol_first;p;p=p->next) { if(pending && o->iterator_order<p->symbol_order) { keys[i++]=_js_symbol_iterator(c); pending=false; if(c->error) return NULL; } keys[i++]=_dynamic_box(c,'+c_string(repr(Type('jssymbol')))+',_value_s(p->symbol)); if(c->error) return NULL; } if(pending) { keys[i++]=_js_symbol_iterator(c); if(c->error) return NULL; } if(c->sequence>=10000) { c->error="RESOURCE_LIMIT"; return NULL; } JSIter *it=(JSIter*)_alloc(c,sizeof(JSIter)); memset(it,0,sizeof *it); it->id=++c->sequence; it->owner=c; it->symbol_key_mode=true; it->symbol_keys=keys; it->count=count; c->js_iterator_units+=count; _log(c,"js_symbol_keys_iterator",o->id,NULL,0); return it; }',
          'static Dynamic *_js_object_get_property(Context *c,JSObj *o,Dynamic *k) { int t=_js_kind(c,k); if(c->error) return NULL; if(t==10) return _js_object_get_symbol(c,o,k); if(t==7) return _js_object_get(c,o,k->value.data.t); c->error="INVALID_INPUT"; return NULL; } static bool _js_object_has_property(Context *c,JSObj *o,Dynamic *k,bool own) { int t=_js_kind(c,k); if(c->error) return false; if(t==10) return _js_object_has_symbol(c,o,k,own); if(t==7) return _js_object_has(c,o,k->value.data.t,own); c->error="INVALID_INPUT"; return false; } static bool _js_object_delete_property(Context *c,JSObj *o,Dynamic *k) { int t=_js_kind(c,k); if(c->error) return false; if(t==10) return _js_object_delete_symbol(c,o,k); if(t==7) return _js_object_delete(c,o,k->value.data.t); c->error="INVALID_INPUT"; return false; } static void _js_object_set_property(Context *c,JSObj *o,Dynamic *k,Dynamic *v,bool define) { int t=_js_kind(c,k); if(c->error) return; if(t==10) { _js_object_set_symbol(c,o,k,v,define); return; } if(t==7) { if(define) _js_object_define_data(c,o,k->value.data.t,v); else _js_object_set(c,o,k->value.data.t,v); return; } c->error="INVALID_INPUT"; } static void _js_object_define_callable_property_accessor(Context *c,JSObj *o,Dynamic *k,const char *mode,Dynamic *(*get)(Context*,JSObj*,Value*),void (*set)(Context*,JSObj*,Dynamic*,Value*),Value *captures,size_t count) { int t=_js_kind(c,k); if(c->error) return; if(t==10) { _js_object_define_callable_symbol_accessor(c,o,k,mode,get,set,captures,count); return; } if(t==7) { _js_object_define_callable_accessor(c,o,k->value.data.t,mode,get,set,captures,count); return; } c->error="INVALID_INPUT"; }',
          'static Dynamic *_js_primitive_get(Context *c,Dynamic *value,const Text *key) { int kind=_js_kind(c,value); if(c->error) return NULL; if(!key) { c->error="INVALID_INPUT"; return NULL; } if(kind==3) return _js_object_get(c,value->value.data.j,key); if(kind==1 || kind==2) { c->error="javascript.TypeError"; return NULL; } if((kind==4 || kind==5 || kind==6) && key->size>0 && key->size<=7 && (key->size==1 || key->units[0]!=48)) { bool digits=true; for(size_t i=0;i<key->size;i++) if(key->units[i]<48 || key->units[i]>57) digits=false; if(digits) { Text empty={0,NULL}; Dynamic boxed; memset(&boxed,0,sizeof boxed); boxed.tag='+c_string(repr(Type('text')))+'; boxed.value=_value_t(&empty); return _js_primitive_get(c,&boxed,key); } } if(kind==7) { const Text *str=value->value.data.t; uint32_t length[]={108,101,110,103,116,104}; Text length_key={6,length}; if(_equal(key,&length_key)) return _dynamic_box(c,'+c_string(repr(Type('i32')))+',_value_i((int32_t)str->size)); if(key->size>0 && key->size<=7 && (key->size==1 || key->units[0]!=48)) { size_t index=0; bool valid=true; for(size_t i=0;i<key->size;i++) { uint32_t x=key->units[i]; if(x<48 || x>57) { valid=false; break; } index=index*10+x-48; } if(valid && index<str->size) return _dynamic_box(c,'+c_string(repr(Type('text')))+',_value_t(_new_text(c,&str->units[index],1))); if(valid && (!c->js_default_prototype || !_js_find(c->js_default_prototype,key))) return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); if(valid) { JSProp *p=_js_find(c->js_default_prototype,key); if(p && !p->accessor && !p->builtin && !p->proto_accessor && p->value) return p->value; } } } c->error="UNSUPPORTED_FEATURE"; return NULL; }',
          'static JSObj *_js_require_object(Context *c,Dynamic *v) { if(_js_kind(c,v)!=3) { if(!c->error) c->error="javascript.TypeError"; return NULL; } return _js_check(c,v->value.data.j) ? v->value.data.j : NULL; }',
          'static Dynamic *_js_iterator_dynamic_next(Context *c,JSObj *o,Value *captures) { Dynamic *receiver=_dynamic_box(c,'+c_string(repr(Type('jsobject')))+',_value_j(o)); return _js_call(c,captures[0].data.y,receiver,NULL,0); }',
          'static Dynamic *_js_iterator_dynamic_close(Context *c,JSObj *o,Value *captures) { (void)captures; uint32_t units[]={114,101,116,117,114,110}; Text key={6,units}; Dynamic *method=_js_object_get(c,o,&key); if(c->error) return NULL; int kind=_js_kind(c,method); if(c->error) return NULL; Dynamic *receiver=_dynamic_box(c,'+c_string(repr(Type('jsobject')))+',_value_j(o)); return kind==1 || kind==2 ? receiver : _js_call(c,method,receiver,NULL,0); }',
          'static JSIter *_js_user_iterator_new(Context *c,JSObj *receiver,Dynamic *(*next)(Context*,JSObj*,Value*),Dynamic *(*close)(Context*,JSObj*,Value*),Value *captures,size_t count) { if(!_js_check(c,receiver) || !next || count>64) { if(!c->error) c->error="INVALID_INPUT"; return NULL; } if(c->sequence>=10000 || c->js_iterator_units+1+count>1000000) { c->error="RESOURCE_LIMIT"; return NULL; } JSIter *it=(JSIter*)_alloc(c,sizeof(JSIter)); memset(it,0,sizeof *it); it->id=++c->sequence; it->owner=c; it->receiver=receiver; it->next=next; it->close=close; it->captures=captures; c->js_iterator_units+=1+count; _log(c,"js_user_iterator",receiver->id,NULL,0); return it; }',
          'static JSIter *_js_iterator_from_object(Context *c,JSObj *o) { if(!_js_check(c,o)) return NULL; uint32_t units[]={110,101,120,116}; Text key={4,units}; Dynamic *next=_js_object_get(c,o,&key); if(c->error) return NULL; Value *captures=(Value*)_alloc(c,sizeof(Value)); captures[0]=_value_y(next); return _js_user_iterator_new(c,o,_js_iterator_dynamic_next,_js_iterator_dynamic_close,captures,0); }',
          'static Dynamic *_js_iterator_next(Context *c,JSIter *it) { if(!it || it->owner!=c) { c->error="INVALID_INPUT"; return NULL; } _log(c,"js_iterator_next",it->id,NULL,0); if(it->next) { if(it->done) return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); Dynamic *result=it->next(c,it->receiver,it->captures); if(c->error) return NULL; if(_js_kind(c,result)!=3) { if(!c->error) c->error="javascript.TypeError"; return NULL; } JSObj *o=result->value.data.j; uint32_t doneChars[]={100,111,110,101}; Text doneKey={4,doneChars}; Dynamic *done=_js_object_get(c,o,&doneKey); if(c->error) return NULL; if(_js_truthy(c,done)) { it->done=true; return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); } if(c->error) return NULL; uint32_t valueChars[]={118,97,108,117,101}; Text valueKey={5,valueChars}; return _js_object_get(c,o,&valueKey); } if(it->done || it->index>=it->count) { it->done=true; return _dynamic_box(c,'+c_string(repr(Type('jsundefined')))+',_zero()); } if(it->symbol_key_mode) return it->symbol_keys[it->index++]; return _dynamic_box(c,'+c_string(repr(Type('text')))+',_value_t(it->keys[it->index++])); }',
          'static bool _js_iterator_done(Context *c,JSIter *it) { if(!it || it->owner!=c) { c->error="INVALID_INPUT"; return false; } return it->done; }',
          'static void _js_iterator_close(Context *c,JSIter *it) { if(!it || it->owner!=c) { c->error="INVALID_INPUT"; return; } _log(c,"js_iterator_close",it->id,NULL,0); bool was_done=it->done; it->done=true; if(!was_done && it->close) { Dynamic *result=it->close(c,it->receiver,it->captures); if(c->error) return; if(_js_kind(c,result)!=3) { if(!c->error) c->error="javascript.TypeError"; return; } } it->done=true; }'])
    for fn in functions.values():
        params=['Context *_ctx']+[typename(p['type'])+' '+v(p['id']) for p in fn['params']]
        lines.append('static '+typename(fn['returns'])+' _f'+fn['id']+'('+', '.join(params)+');')
    callback_guard='' if global_manifest is None else 'if(!_ctx->callback_graph || strcmp(_ctx->callback_graph, '+c_string(graph_id)+')!=0) { _ctx->error="UNSUPPORTED_FEATURE"; return NULL; } ' 
    callback_guard_void='' if global_manifest is None else 'if(!_ctx->callback_graph || strcmp(_ctx->callback_graph, '+c_string(graph_id)+')!=0) { _ctx->error="UNSUPPORTED_FEATURE"; return; } '
    for fid,mode in accessor_functions.items():
        fn=functions[fid]; start=1 if mode=='get' else 2
        captures=[f'_captures[{i}].data.{variant(p["type"])}' for i,p in enumerate(fn['params'][start:])]
        args=['_ctx','_receiver']+(['_value'] if mode=='set' else [])+captures
        if mode=='get': lines.append('static Dynamic *_jsg'+fid+'(Context *_ctx,JSObj *_receiver,Value *_captures) { '+callback_guard+'return _f'+fid+'('+', '.join(args)+'); }')
        else: lines.append('static void _jss'+fid+'(Context *_ctx,JSObj *_receiver,Dynamic *_value,Value *_captures) { '+callback_guard_void+'_f'+fid+'('+', '.join(args)+'); }')
    for fid,mode in receiver_functions.items():
        fn=functions[fid];start=1 if mode=='get' else 2;captures=[f'_captures[{i}].data.{variant(p["type"])}' for i,p in enumerate(fn['params'][start:])];args=['_ctx','_receiver']+(['_value'] if mode=='set' else [])+captures
        if mode=='get': lines.append('static Dynamic *_jsrg'+fid+'(Context *_ctx,Dynamic *_receiver,Value *_captures) { '+callback_guard+'return _f'+fid+'('+', '.join(args)+'); }')
        else: lines.append('static void _jsrs'+fid+'(Context *_ctx,Dynamic *_receiver,Dynamic *_value,Value *_captures) { '+callback_guard_void+'_f'+fid+'('+', '.join(args)+'); }')
    for fid,arity in user_functions.items():
        fn=functions[fid];captures=[f'_captures[{i}].data.{variant(p["type"])}' for i,p in enumerate(fn['params'][1+arity:])]
        args=['_ctx','_receiver']+['_args['+str(i)+']' for i in range(arity)]+captures
        lines.append('static Dynamic *_jsf'+fid+'(Context *_ctx,JSObj *_receiver,Dynamic **_args,Value *_captures) { '+callback_guard+'return _f'+fid+'('+', '.join(args)+'); }')
    if has_js and has_bigint:
        for i,line in enumerate(lines):
            if line.startswith('static bool _js_truthy('): line=line.replace('if(k==8 || k==10) return true;', 'if(k==8 || k==10) return true; if(k==9) return d->value.data.z && mpz_sgn(d->value.data.z->value)!=0;')
            if line.startswith('static const Text *_js_typeof('): line=line.replace('k==10 ? "symbol" : "string"', 'k==10 ? "symbol" : k==9 ? "bigint" : "string"')
            if line.startswith('static const Text *_js_to_property_key('): line=line.replace('if(k==7) return d->value.data.t;', 'if(k==7) return d->value.data.t; if(k==9) { if(!d->value.data.z) { c->error="INVALID_INPUT"; return NULL; } char raw[4100]; mpz_get_str(raw,10,d->value.data.z->value); size_t size=strlen(raw); uint32_t *chars=(uint32_t*)_alloc(c,size*sizeof(uint32_t)); for(size_t i=0;i<size;i++) chars[i]=(unsigned char)raw[i]; return _new_text(c,chars,size); }')
            if line.startswith('static bool _js_strict_equal('): line=line.replace('if(ak==4) return a->value.data.b==b->value.data.b;', 'if(ak==9) return a->value.data.z && b->value.data.z && mpz_cmp(a->value.data.z->value,b->value.data.z->value)==0; if(ak==4) return a->value.data.b==b->value.data.b;')
            if line.startswith(('static JSObj *_js_to_object(', 'static JSObj *_js_primitive_prototype(', 'static Dynamic *_js_primitive_get_receiver(', 'static bool _js_primitive_set_receiver(')):
                line=line.replace('(kind==5 || kind==6)?2:-1', '(kind==5 || kind==6)?2:kind==9?3:-1')
                line=line.replace('const char *labels[]={"String","Boolean","Number"};', 'const char *labels[]={"String","Boolean","Number","BigInt"};')
                line=line.replace('{"Number#toString","Number#valueOf"}};', '{"Number#toString","Number#valueOf"},{"BigInt#toString","BigInt#valueOf"}};')
            if line.startswith('static Dynamic *_js_call_builtin('):
                line=line.replace('len==6 && strncmp(name,"Number",6)==0 ? 5 : 0', 'len==6 && strncmp(name,"Number",6)==0 ? 5 : len==6 && strncmp(name,"BigInt",6)==0 ? 9 : 0')
                line=line.replace('category==5 && count>0', '(category==5 || category==9) && count>0')
                line=line.replace('const char *label=labels[rk];', 'const char *label=rk==9 ? "BigInt" : labels[rk];')
                line=line.replace('else if(o->boxed) label=labels[_js_kind(c,o->boxed)];', 'else if(o->boxed) { int bk=_js_kind(c,o->boxed); label=bk==9 ? "BigInt" : labels[bk]; }')
            if line.startswith('static Dynamic *_js_primitive_get('): line=line.replace('kind==4 || kind==5 || kind==6', 'kind==4 || kind==5 || kind==6 || kind==9')
            lines[i]=line
    if has_jump: lines.append('typedef struct { const char *target; size_t depth; Value args['+str(max(1,max_jump_args))+']; Value *refs['+str(max(1,max_jump_args))+']; } JumpState;')
    def frame(region):
        if not has_jump: return []
        return ['  JumpState _jump = {0};']+['  Value _s'+slot['id']+' = _zero();' for slot in frame_slots(region)]
    for fn in functions.values():
        scope={p['id']:p['type'] for p in fn['params']};params=['Context *_ctx']+[typename(p['type'])+' '+v(p['id']) for p in fn['params']]
        lines.append('static '+typename(fn['returns'])+' _f'+fn['id']+'('+', '.join(params)+') {');lines.append('  bool _completion=false; Value _completion_value=_zero();');lines.extend(frame(fn['body']));lines.extend(lower(fn['body'],scope,'  ',required=True,returns=fn['returns']));lines.append('  abort();');lines.append('}')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('static Value _execute(Context *_ctx'+''.join(', '+a for a in args)+') {');lines.append('  bool _completion=false; Value _completion_value=_zero();');lines.extend(frame(instructions));lines.extend(lower(instructions,{},'  ',top=True,required=True));lines.append('  abort();');lines.append('}')
    if global_manifest is not None: args+=['Project *project']
    if effect_manifest is not None: args+=['const EffectBinding *effectBindings','size_t effectCount']
    if cpp: lines.append('extern "C" {')
    lines.append('Result run('+(', '.join(args) if args else 'void')+') {')
    if global_manifest is not None: lines.append('  if(!project || project->ctx.project!=project) { Result bad={"INVALID_GLOBAL", _zero(), NULL, 0, NULL, false}; return bad; } Context *ctxp=&project->ctx; ctxp->error=NULL; ctxp->exception=NULL; size_t eventStart=ctxp->event_count;')
    else: lines.append('  Context ctx = {0};')
    for op in inputs:
        if op['type'].kind=='ref':
            arg=v(op['id']);allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]];condition=' && '.join('strcmp(owned->kind,'+c_string(cid)+')!=0' for cid in allowed)
            lines.append('  '+('if ('+arg+') ' if op['type'].nullable else '')+'{ Obj *owned=ctxp->objects; while(owned && owned!='+arg+') owned=owned->next; if(!owned || ('+condition+')) { Result bad={"INVALID_INPUT", _zero(), NULL, 0, NULL, false}; return bad; } }')
    for op in inputs:
        if op['type'].kind=='dict':
            arg=v(op['id']);tag={'bool':1,'i32':2,'i64':3,'unicode':5,'ref':6,'bigint':8,'f64':9,'dynamic':11}[op['type'].element.kind]; nominal_check=(' || !owned->nominal || strcmp(owned->nominal,'+c_string(op['type'].element.nominal)+')!=0' if tag==6 else '')
            lines.append('  '+('if ('+arg+') ' if op['type'].nullable else '')+'{ Dict *owned=ctxp->dictionaries; while(owned && owned!='+arg+') owned=owned->next; if(!owned || owned->tag!='+str(tag)+nominal_check+') { Result bad={"INVALID_INPUT", _zero(), NULL, 0, NULL, false}; return bad; } }')
    for op in inputs:
        if op['type'].kind=='array':
            arg=v(op['id']);tag={'bool':1,'i32':2,'i64':3,'f64':9,'dynamic':11}[op['type'].element.kind]
            lines.append('  '+('if ('+arg+') ' if op['type'].nullable else '')+'{ Arr *owned=ctxp->arrays; while(owned && owned!='+arg+') owned=owned->next; if(!owned || owned->tag!='+str(tag)+') { Result bad={"INVALID_INPUT", _zero(), NULL, 0, NULL, false}; return bad; } }')
    for op in inputs:
        if op['type'].kind=='address':
            arg=v(op['id']);tag={'bool':1,'i32':2,'i64':3}[op['type'].element.kind]
            lines.append('  '+('if ('+arg+') ' if op['type'].nullable else '')+'{ Addr *owned=ctxp->addresses; while(owned && owned!='+arg+') owned=owned->next; if(!owned || owned->tag!='+str(tag)+') { Result bad={"INVALID_INPUT", _zero(), NULL, 0, NULL, false}; return bad; } }')
    if effect_manifest is not None:
        lines.append('  if (!_validate_effects(effectBindings,effectCount)) { Result bad={"INVALID_EFFECT_BINDING", _zero(), NULL, 0, NULL}; return bad; }')
        lines.append('  '+('ctxp->effects=effectBindings; ctxp->effect_count=effectCount;' if global_manifest is not None else 'ctx.effects=effectBindings; ctx.effect_count=effectCount;'))
    for op in inputs:
        if op['type'].kind=='bigint':
            arg=v(op['id']); context='ctxp' if global_manifest is not None else '&ctx'
            lines.append('  if (!'+arg+') { Result bad={"INVALID_INPUT", _zero(), NULL, 0, NULL}; return bad; }')
            lines.append('  '+arg+' = _bigCopy('+context+', '+arg+');')
        if op['type'].kind in ('text','unicode','bytes'):
            arg=v(op['id']);maximum='65535u' if op['type'].kind=='text' else '255u' if op['type'].kind=='bytes' else '1114111u'
            if not op['type'].nullable: lines.append('  if (!'+arg+') { Result bad={"INVALID_INPUT", _zero(), NULL, 0, NULL}; return bad; }')
            lines.append('  if ('+arg+' && ('+arg+'->size>1000000 || ('+arg+'->size && !'+arg+'->units))) { Result bad={"INVALID_INPUT", _zero(), NULL, 0, NULL}; return bad; }')
            lines.append('  if ('+arg+') for(size_t i=0;i<'+arg+'->size;i++) if ('+arg+'->units[i]>'+maximum+') { Result bad={"INVALID_INPUT", _zero(), NULL, 0, NULL}; return bad; }')
    if _owned_aggregate:
        roots=[v(op['id']) for op in inputs if op['type'].kind=='ref' and op['type'].nullable]
        lines.append('  { Obj *roots[]={'+(', '.join(roots) if roots else 'NULL')+'}; if(!_claim_owned(ctxp,roots,'+str(len(roots))+')) { Result bad={ctxp->error, _zero(), NULL, 0, NULL, false}; return bad; } }')
    if global_manifest is not None:
        lines.append('  const char *previousGraph=ctxp->callback_graph; ctxp->callback_graph='+c_string(graph_id)+';')
        lines.extend(['  Value value = _execute(ctxp'+(' , '+values if values else '')+');', '  ctxp->callback_graph=previousGraph; if(ctxp->exception) value=_value_e(ctxp->exception); Result result = {ctxp->error, value, NULL, ctxp->event_count-eventStart, ctxp->events ? ctxp->events+eventStart : NULL, true}; return result;', '}'])
    else: lines.extend(['  Value value = _execute(&ctx'+(' , '+values if values else '')+');', '  if(ctx.exception) value=_value_e(ctx.exception); Result result = {ctx.error, value, ctx.allocations, ctx.event_count, ctx.events}; return result;', '}'])
    if cpp: lines.append('}')
    return '\n'.join(lines)+'\n'


def emit_cpp(program, *, effect_manifest=None, global_manifest=None): return emit_c(program,cpp=True,effect_manifest=effect_manifest,global_manifest=global_manifest)
