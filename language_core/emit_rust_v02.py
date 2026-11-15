"""Experimental Rust lowering for a primitive P/0.2 region subset.

Generated source is unverified and rejects abrupt return in try regions.
"""
from .cfg_terminal_v02 import cfg_terminates
from .codec import fail
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type


def emit_rust(program, *, effect_manifest=None, global_manifest=None, _owned_aggregate=False, _callback_graph=None):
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
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','bytes','text','unicode','dynamic') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','Rust shared global type')
    import json
    has_exception=any(('"'+name+'"') in json.dumps(program,sort_keys=True) for name in ('exceptionNew','exceptionMessage','exceptionIs','throwValue')) or '"bind":' in json.dumps(program,sort_keys=True)
    has_bigint='"bigint"' in json.dumps(program,sort_keys=True) or global_manifest is not None and any(x['type']['kind']=='bigint' for x in global_manifest['globals'])
    classes,instructions=materialize(program)
    encoded_program=json.dumps(program,sort_keys=True)
    if ('"jsPrimitiveGet"' in encoded_program or '"jsToObject"' in encoded_program) and '"try"' in encoded_program: fail('UNSUPPORTED_FEATURE','primitive property runtime errors inside try')
    reject_dict_abi(instructions,allow_object_handles=global_manifest is not None,allow_scalar_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','Rust address input requires project state')
    if any(op['op']=='input' and op['type'].kind=='array' and (op['type'].element.nullable or op['type'].element.kind not in ('bool','i32','i64','f64','dynamic')) for op in instructions): fail('UNSUPPORTED_FEATURE','Rust array input ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    if global_manifest is not None:
        if effect_manifest is not None: fail('UNSUPPORTED_FEATURE','Rust shared effect callback context')
        import hashlib
        from .codec import canonical
        graph_id=_callback_graph or hashlib.sha256(canonical({'classes':program['classes'],'functions':sorted((x for x in program['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
    inputs=[op for op in instructions if op['op']=='input']
    if global_manifest is not None and any(op['type'].kind in ('jsobject','jsiterator','dynamic') for op in inputs): fail('UNSUPPORTED_FEATURE','Rust shared JavaScript raw or dynamic input')
    names={'bool':'bool','i32':'i32','i64':'i64','text':'Option<std::rc::Rc<Vec<u16>>>','unicode':'Option<std::rc::Rc<Vec<i32>>>','bytes':'Option<std::rc::Rc<Vec<i32>>>','bigint':'num_bigint::BigInt','f64':'u64','ref':'Option<std::rc::Rc<std::cell::RefCell<Obj>>>','array':'Option<std::rc::Rc<std::cell::RefCell<Arr>>>','dict':'Option<std::rc::Rc<std::cell::RefCell<Dict>>>','address':'Option<std::rc::Rc<Addr>>','dynamic':'std::rc::Rc<Dynamic>','exception':'std::rc::Rc<PException>','unit':'()','jsobject':'usize','jsiterator':'usize'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','Rust 0.2 type')
        return names[t.kind]
    def v(key): return '_v'+key
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind
    def terminal(region):
        if not region: return False
        op=region[-1]
        if op['op'] in ('stateScope','jsIteratorGuardThrow','jsIteratorGuard'): return terminal(op['body'])
        if op['op']=='cfgUnit': return cfg_terminates(op,terminal)
        if op['op']=='try':
            handlers=op['handlers'].values() if isinstance(op['handlers'],dict) else (h['body'] for h in op['handlers'])
            return terminal(op['finally']) or terminal(op['body']) and all(terminal(h) for h in handlers)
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
    def rust_string(s): return 'String::from_utf8(vec!['+', '.join(str(x) for x in s.encode('utf-8'))+']).unwrap()'
    pending=[instructions];has_control=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('cfgJump','jsIteratorGuardThrow','jsIteratorGuard') or item.get('op')=='try' and contains_return([item]): has_control=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    pending=[instructions];has_guard=False;ambiguous_guard_errors=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op') in ('jsIteratorGuardThrow','jsIteratorGuard'): has_guard=True
            if item.get('op') in ('throwValue','effectCall') or item.get('op')=='throw' and item.get('type') in ('RESOURCE_LIMIT','INVALID_INPUT','UNSUPPORTED_FEATURE'): ambiguous_guard_errors=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    if has_guard and ambiguous_guard_errors: fail('UNSUPPORTED_FEATURE','Rust iterator guard cannot classify arbitrary external error payloads')
    has_exception=has_exception or has_control
    variants={'bool':'Bool','i32':'I32','i64':'I64','bigint':'Bigint','f64':'F64','text':'Text','unicode':'Unicode','bytes':'Bytes','ref':'Ref','array':'Array','dict':'Dict','address':'Address','dynamic':'Dynamic','exception':'Exception','jsobject':'JSObject','jsiterator':'JSIterator'}
    def wrap(t,value): return 'Value::'+variants[t.kind]+'('+value+'.clone())'
    def unwrap(t,value): return '(match '+value+' { Value::'+variants[t.kind]+'(x) => x, _ => panic!("invalid completion value") })'
    sequence=0;slot_types={}
    def lower(region,scope,indent,*,top=False,required=False):
        nonlocal sequence
        out=[]
        for index,op in enumerate(region):
            kind=op['op']
            if kind in ('input','function'):
                if not top: fail('UNSUPPORTED_FEATURE','Rust 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Rust 0.2 nonterminal return')
                if kind=='return':
                    value=v(op['value']);t=scope[op['value']]
                    if has_control or top: value=wrap(t,value)
                else: value='Value::Unit' if top or has_control else '()'
                out.append(indent+('return Err(PError::Return('+value+'));' if has_control else 'return Ok('+value+');'));continue
            if kind=='stateScope':
                out.append(indent+'{')
                for slot in op['slots']:
                    slot_types[slot['id']]=slot['type'];out.append(indent+'    let _s'+slot['id']+' = std::rc::Rc::new(std::cell::RefCell::new('+v(slot['initial'])+'.clone()));')
                out.extend(lower(op['body'],dict(scope),indent+'    ',top=top));out.append(indent+'}');continue
            if kind=='stateGet':
                t=slot_types[op['slot']];scope[op['id']]=t;out.append(indent+'let '+v(op['id'])+': '+typename(t)+' = _s'+op['slot']+'.borrow().clone();');continue
            if kind=='stateSet':
                out.append(indent+'*_s'+op['slot']+'.borrow_mut() = '+v(op['value'])+'.clone();');continue
            if kind=='cfgJump':
                if not has_control: fail('UNSUPPORTED_FEATURE','Rust CFG jump')
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])};args=[]
                for i,arg in enumerate(op['args']):
                    if i in refs:
                        slot=refs[i];t=slot_types[slot]
                        args.append('JumpArg::Cell({ let cell = _s'+slot+'.clone(); Rc::new(move || '+wrap(t,'(*cell.borrow())')+') })')
                    else: args.append('JumpArg::Value('+wrap(scope[arg],v(arg))+')')
                out.append(indent+'return Err(PError::Jump('+rust_string(op['target'])+', vec!['+', '.join(args)+']));');continue
            if kind=='throwValue':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Rust nonterminal throw')
                out.append(indent+'return Err(PError::Object('+v(op['value'])+'.clone()));');continue
            if kind=='throw':
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Rust 0.2 nonterminal throw')
                out.append(indent+'return Err('+rust_string(op['type'])+('.into()' if has_exception else '')+');');continue
            if kind=='jsIteratorGuard':
                sequence+=1;uid=str(sequence);iterator=v(op['iterator']);pending='_iteratorPending'+uid;error='_iteratorError'+uid;out.append(indent+'let '+pending+': Result<(),PError> = (|| {');out.extend(lower(op['body'],dict(scope),indent+'    ',top=top));out.append(indent+'    Ok(())');out.append(indent+'})();');out.append(indent+'if let Err('+error+') = '+pending+' {');out.append(indent+'    if matches!(&'+error+', PError::Return(_) | PError::Jump(_, _)) {');out.append(indent+'        let skip = matches!(&'+error+', PError::Jump(target,_) if target == &'+rust_string(op['continueTarget'])+');');out.append(indent+'        let done = { _heap.borrow_mut().js_iterator_done('+iterator+')? }; if !skip && !done { _js_iterator_close(_heap, '+iterator+')?; }');out.append(indent+'        return Err('+error+');');out.append(indent+'    }');out.append(indent+'    if matches!('+error+'.kind(), "RESOURCE_LIMIT" | "INVALID_INPUT" | "UNSUPPORTED_FEATURE") { return Err('+error+'); }');out.append(indent+'    if let Err(_closeError'+uid+') = (|| { let done = { _heap.borrow_mut().js_iterator_done('+iterator+')? }; if !done { _js_iterator_close(_heap, '+iterator+')?; } Ok::<(),PError>(()) })() { if matches!(_closeError'+uid+'.kind(), "RESOURCE_LIMIT" | "INVALID_INPUT" | "UNSUPPORTED_FEATURE") { return Err(_closeError'+uid+'); } }');out.append(indent+'    return Err('+error+');');out.append(indent+'}');continue
            if kind=='jsIteratorGuardThrow':
                sequence+=1;uid=str(sequence);out.append(indent+'let _iteratorPending'+uid+': Result<(),PError> = (|| {');out.extend(lower(op['body'],dict(scope),indent+'    ',top=top));out.append(indent+'    Ok(())');out.append(indent+'})();');out.append(indent+'if let Err(_iteratorError'+uid+') = _iteratorPending'+uid+' {');out.append(indent+'    if matches!(&_iteratorError'+uid+', PError::Return(_) | PError::Jump(_, _)) || matches!(_iteratorError'+uid+'.kind(), "RESOURCE_LIMIT" | "INVALID_INPUT" | "UNSUPPORTED_FEATURE") { return Err(_iteratorError'+uid+'); }');out.append(indent+'    if let Err(_closeError'+uid+') = (|| { let done = { _heap.borrow_mut().js_iterator_done('+v(op['iterator'])+')? }; if !done { _js_iterator_close(_heap, '+v(op['iterator'])+')?; } Ok::<(),PError>(()) })() { if matches!(_closeError'+uid+'.kind(), "RESOURCE_LIMIT" | "INVALID_INPUT" | "UNSUPPORTED_FEATURE") { return Err(_closeError'+uid+'); } }');out.append(indent+'    return Err(_iteratorError'+uid+');');out.append(indent+'}');continue
            if kind=='try':
                if not has_control and contains_return([op]): fail('UNSUPPORTED_FEATURE','Rust return in try region')
                sequence+=1;uid=str(sequence);out.append(indent+'let mut _pending'+uid+': Result<(),String> = (|| {')
                out.extend(lower(op['body'],dict(scope),indent+'    '));out.append(indent+'    Ok(())');out.append(indent+'})();')
                handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(h['type'],h['body'],True,h.get('bind')) for h in op['handlers']]
                if handlers:
                    out.append(indent+'if let Some(_error'+uid+') = _pending'+uid+'.clone().err() {')
                    for i,(name,body,poly,bind) in enumerate(handlers):
                        if has_exception: test='_matches_error(&_error'+uid+', &'+rust_string(name)+')' if poly else '_error'+uid+'.kind() == '+rust_string(name)
                        else: test='_matches(&_error'+uid+', &'+rust_string(name)+')' if poly else '_error'+uid+' == '+rust_string(name)
                        out.append(indent+'    '+('if' if i==0 else 'else if')+' '+test+' {');local=dict(scope)
                        if bind is not None:
                            out.append(indent+'        let '+v(bind)+' = match &_error'+uid+' { PError::Object(value)=>value.clone(), _=>panic!("exception payload unavailable") };');local[bind]=Type('exception')
                        out.append(indent+'        _pending'+uid+' = (|| {');out.extend(lower(body,local,indent+'            '));out.append(indent+'            Ok(())');out.append(indent+'        })();');out.append(indent+'    }')
                    out.append(indent+'}')
                out.append(indent+'let _final'+uid+': Result<(),String> = (|| {');out.extend(lower(op['finally'],dict(scope),indent+'    '));out.append(indent+'    Ok(())');out.append(indent+'})();')
                out.append(indent+'_final'+uid+'?;');out.append(indent+'_pending'+uid+'?;');continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Rust 0.2 unreachable continuation')
                out.append(indent+'if '+v(op['condition'])+' {');out.extend(lower(op['then'],dict(scope),indent+'    ',top=top));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'    ',top=top));out.append(indent+'}');continue
            if kind=='loop':
                local=dict(scope);sequence+=1;uid=str(sequence)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+'let mut '+v(item['id'])+': '+typename(t)+' = '+v(item['initial'])+'.clone();')
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Rust 0.2 unconditional loop condition completion')
                out.append(indent+'loop {');out.extend(lower(op['condition'],local,indent+'    ',top=top));out.append(indent+'    if !'+v(op['test'])+' { break; }')
                local_body=dict(local);out.extend(lower(op['body'],local_body,indent+'    ',top=top))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'    let _next'+uid+'_'+str(i)+': '+typename(local[item['id']])+' = '+v(value)+'.clone();')
                    for i,item in enumerate(op['state']): out.append(indent+'    '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+'let '+v(item['result'])+': '+typename(t)+' = '+v(item['id'])+'.clone();')
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']) and not (kind=='cfgUnit' and index==len(region)-1 and terminal([op])): fail('UNSUPPORTED_FEATURE','Rust 0.2 CFG without normal exit')
                for block in op['blocks']:
                    for param in block['params']:
                        typ=typename(param['type']);default='false' if typ=='bool' else '0' if typ in ('i32','i64','u64','usize') else 'num_bigint::BigInt::from(0)' if typ=='num_bigint::BigInt' else 'None' if typ.startswith('Option<') else 'std::rc::Rc::new(Dynamic { tag: String::new(), value: Value::Bool(false) })' if typ=='std::rc::Rc<Dynamic>' else None
                        if default is None: fail('UNSUPPORTED_FEATURE','Rust CFG parameter initialization')
                        out.append(indent+'let mut '+v(param['id'])+': '+typ+' = '+default+';')
                if kind=='cfg':
                    typ=typename(op['type']);default='false' if typ=='bool' else '0' if typ in ('i32','i64','u64','usize') else 'num_bigint::BigInt::from(0)' if typ=='num_bigint::BigInt' else 'None' if typ.startswith('Option<') else 'std::rc::Rc::new(Dynamic { tag: String::new(), value: Value::Bool(false) })' if typ=='std::rc::Rc<Dynamic>' else None
                    if default is None: fail('UNSUPPORTED_FEATURE','Rust CFG result initialization')
                    out.append(indent+'let mut '+v(op['id'])+': '+typ+' = '+default+';')
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(param,arg) in enumerate(zip(params,args)): lines.append(level+'let _edge'+uid+'_'+str(i)+': '+typename(param['type'])+' = '+v(arg)+'.clone();')
                    for i,param in enumerate(params): lines.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target])+';',level+"continue 'cfg"+uid+';']);return lines
                for param,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(param['id'])+' = '+v(arg)+'.clone();')
                if has_control:
                    out.extend([indent+'let mut _pc'+uid+': usize = '+str(numbers[op['entry']])+';',indent+'let mut _done'+uid+' = false;',indent+"'cfg"+uid+': loop {',indent+'    let _result'+uid+': Result<(),PError> = (|| {',indent+'        match _pc'+uid+' {'])
                    def control_edge(target,args,level):
                        params=blocks[target]['params'];lines=[]
                        for i,(param,arg) in enumerate(zip(params,args)): lines.append(level+'let _edge'+uid+'_'+str(i)+': '+typename(param['type'])+' = '+v(arg)+'.clone();')
                        for i,param in enumerate(params): lines.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i)+';')
                        lines.append(level+'_pc'+uid+' = '+str(numbers[target])+';');return lines
                    for block in op['blocks']:
                        local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'            '+str(numbers[block['id']])+' => {')
                        out.extend(lower(block['body'],local,indent+'                ',top=top));term=block['term'];level=indent+'                '
                        if terminal(block['body']): pass
                        elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+'.clone();',level+'_done'+uid+' = true;'])
                        elif term['kind']=='yieldUnit': out.append(level+'_done'+uid+' = true;')
                        elif term['kind']=='jump': out.extend(control_edge(term['target'],term['args'],level))
                        else:
                            out.append(level+'if '+v(term['condition'])+' {');out.extend(control_edge(term['trueTarget'],term['trueArgs'],level+'    '));out.append(level+'} else {');out.extend(control_edge(term['falseTarget'],term['falseArgs'],level+'    '));out.append(level+'}')
                        out.append(indent+'            },')
                    out.extend([indent+'            _ => panic!("invalid CFG program counter"),',indent+'        }',indent+'        Ok(())',indent+'    })();',indent+'    match _result'+uid+' {',indent+'        Ok(()) => {},',indent+'        Err(PError::Jump(_target,_args)) => {'])
                    for j,block in enumerate(op['blocks']):
                        level=indent+'            ';out.append(level+('if' if j==0 else 'else if')+' _target == '+rust_string(block['id'])+' {')
                        for i,param in enumerate(block['params']): out.append(level+'    '+v(param['id'])+' = '+unwrap(param['type'],'_args['+str(i)+'].resolve()')+';')
                        out.append(level+'    _pc'+uid+' = '+str(numbers[block['id']])+';');out.append(level+'}')
                    out.extend([indent+'            else { return Err(PError::Jump(_target,_args)); }',indent+'        },',indent+'        Err(e) => return Err(e),',indent+'    }',indent+"    if _done"+uid+" { break 'cfg"+uid+"; }",indent+'}'])
                    if kind=='cfgUnit' and terminal([op]): out.append(indent+'panic!("unreachable CFG exit");')
                    if kind=='cfg': scope[op['id']]=op['type']
                    continue
                out.extend([indent+'let mut _pc'+uid+': usize = '+str(numbers[op['entry']])+';',indent+"'cfg"+uid+': loop {',indent+'    match _pc'+uid+' {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'        '+str(numbers[block['id']])+' => {')
                    out.extend(lower(block['body'],local,indent+'            ',top=top));term=block['term'];level=indent+'            '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+'.clone();',level+"break 'cfg"+uid+';'])
                    elif term['kind']=='yieldUnit': out.append(level+"break 'cfg"+uid+';')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if '+v(term['condition'])+' {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'    '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'    '));out.append(level+'}')
                    out.append(indent+'        },')
                out.extend([indent+'        _ => panic!("invalid CFG program counter"),',indent+'    }',indent+'}'])
                if kind=='cfgUnit' and terminal([op]): out.append(indent+'panic!("unreachable CFG exit");')
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='virtualCall':
                first=next(iter(op['candidates'].values()));t=functions[first]['returns'];typename(t);sequence+=1;uid=str(sequence);out.append(indent+'let _class'+uid+' = _heap.borrow().object_class(&'+v(op['receiver'])+')?;');out.append(indent+'let '+v(op['id'])+': '+typename(t)+';')
                for i,(nominal,callee) in enumerate(sorted(op['candidates'].items())):
                    args=''.join(', '+v(x)+'.clone()' for x in [op['receiver']]+op['args']);out.append(indent+('if' if i==0 else 'else if')+' _class'+uid+' == '+rust_string(nominal)+' { '+v(op['id'])+' = _f'+callee+'(_heap'+args+')?; }')
                out.append(indent+'else { panic!("invalid virtual target") }');scope[op['id']]=t;continue
            if kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];expression='_as_'+t.kind+'(_global_read(_heap, '+rust_string(op['name'])+')?)'
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                t=op['type'];variants={'bool':'Bool','i32':'I32','i64':'I64','bigint':'Bigint','f64':'F64','bytes':'Bytes','text':'Text','unicode':'Unicode','dynamic':'Dynamic'}
                out.append(indent+'_global_write(_heap, '+rust_string(op['name'])+', Value::'+variants[t.kind]+'('+v(op['value'])+'.clone()))?;');continue
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                t=op['type'];variants={'bool':'Bool','i32':'I32','i64':'I64','bytes':'Bytes'}
                args=['Value::'+variants[param.kind]+'('+v(arg)+'.clone())' for arg,param in zip(op['args'],op['params'])]
                expression='_as_'+t.kind+'(_effect(_heap, '+rust_string(op['symbol'])+', vec!['+', '.join(args)+'], '+rust_string(t.kind)+')?)'
            elif kind=='const':
                t=op['type'];typename(t);value=op['value'];expression='_big(num_bigint::BigInt::parse_bytes('+rust_string(str(value))+'.as_bytes(),10).unwrap())' if t.kind=='bigint' else 'None' if t.kind in ('text','unicode','ref','array','address') else ('true' if value else 'false') if t.kind=='bool' else (typename(t)+'::MIN' if value==-(1<<(int(t.kind[1:])-1)) else str(value)+'_'+typename(t))
            elif kind=='text': t=Type('text');expression='Some(std::rc::Rc::new(vec!['+', '.join(str(x)+'u16' for x in op['units'])+']))'
            elif kind=='f64': t=Type('f64');expression='0x'+op['bits']+'_u64'
            elif kind=='f64Neg': t=Type('f64');expression=v(op['value'])+' ^ (1_u64 << 63)'
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                t=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');expression=('_f64_compare' if t.kind=='bool' else '_f64_op')+'('+v(op['left'])+', '+v(op['right'])+', '+rust_string(kind)+')?'
            elif kind=='bigintToIndex': t=Type('i32');expression='_big_index(&'+v(op['value'])+')?'
            elif kind=='i64ToI32': t=Type('i32');expression=v(op['value'])+' as i32'
            elif kind=='i32ToI64': t=Type('i64');expression='i64::from('+v(op['value'])+')'
            elif kind=='i32ToBigint': t=Type('bigint');expression='num_bigint::BigInt::from('+v(op['value'])+')'
            elif kind=='unicodeAtBig': t=Type('unicode');expression='_unicode_at_big(&'+v(op['text'])+', &'+v(op['index'])+')?'
            elif kind=='bytes': t=Type('bytes');expression='Some(std::rc::Rc::new(vec!['+', '.join(str(x)+'i32' for x in op['units'])+']))'
            elif kind=='bytesConcat': t=Type('bytes');expression='_unicode_concat(&'+v(op['left'])+', &'+v(op['right'])+')?'
            elif kind=='bytesLength': t=Type('i32');expression=v(op['text'])+'.as_ref().unwrap().len() as i32'
            elif kind=='bytesToUnicode': t=Type('unicode');expression=v(op['text'])+'.clone()'
            elif kind=='unicode': t=Type('unicode');expression='Some(std::rc::Rc::new(vec!['+', '.join(str(x)+'i32' for x in op['points'])+']))'
            elif kind=='concat': t=Type('text');expression='_concat(&'+v(op['left'])+', &'+v(op['right'])+')?'
            elif kind=='length': t=Type('i32');expression='_text(&'+v(op['text'])+')?.len() as i32'
            elif kind=='charAt': t=Type('i32');expression='_char_at(&'+v(op['text'])+', '+v(op['index'])+')?'
            elif kind=='textUnitAt': t=Type('text');expression='Some(Rc::new(vec![_char_at(&'+v(op['text'])+', '+v(op['index'])+')? as u16]))'
            elif kind=='codePointLength': t=Type('i32');expression='_code_point_length(&'+v(op['text'])+')?'
            elif kind=='codePointAt': t=Type('text');expression='_code_point_at(&'+v(op['text'])+', '+v(op['index'])+')?'
            elif kind=='textOrElse': t=Type('text');expression=v(op['text'])+'.clone().or_else(|| '+v(op['fallback'])+'.clone())'
            elif kind=='textEquals': t=Type('bool');expression='Some(_text(&'+v(op['left'])+')?.clone()) == '+v(op['right'])
            elif kind=='unicodeConcat': t=Type('unicode');expression='_unicode_concat(&'+v(op['left'])+', &'+v(op['right'])+')?'
            elif kind=='unicodeLength': t=Type('i32');expression=v(op['text'])+'.as_ref().unwrap().len() as i32'
            elif kind=='unicodeAt': t=Type('unicode');expression='_unicode_at(&'+v(op['text'])+', '+v(op['index'])+')?'
            elif kind=='unicodeEquals': t=Type('bool');expression=v(op['left'])+' == '+v(op['right'])
            elif kind=='exceptionNew': t=Type('exception');expression='Rc::new(PException { kind:'+rust_string(op['name'])+', ancestors:vec!['+', '.join(rust_string(x) for x in op['ancestors'])+'], message:'+v(op['message'])+'.as_ref().unwrap().as_ref().clone() })'
            elif kind=='exceptionMessage': t=Type('unicode');expression='Some(Rc::new('+v(op['value'])+'.message.clone()))'
            elif kind=='exceptionIs': t=Type('bool');expression='_matches_exception(&'+v(op['value'])+', &'+rust_string(op['name'])+')'
            elif kind=='dynamicBox':
                t=Type('dynamic');source=scope[op['value']];variant={'bool':'Bool','i32':'I32','i64':'I64','bigint':'Bigint','f64':'F64','text':'Text','unicode':'Unicode','bytes':'Bytes','ref':'Ref','array':'Array','dict':'Dict','address':'Address','exception':'Exception','jsobject':'JSObject','jsiterator':'JSIterator'}[source.kind];expression='Rc::new(Dynamic { tag:'+rust_string(repr(source))+', value:Value::'+variant+'('+v(op['value'])+'.clone()) })'
            elif kind in ('jsUndefined','jsNull'): t=Type('dynamic');expression='Rc::new(Dynamic { tag:'+rust_string(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+', value:Value::'+('JSUndefined' if kind=='jsUndefined' else 'JSNull')+' })'
            elif kind=='jsFunctionNew':
                callback_check='' if global_manifest is None else 'if heap.borrow().callback_graph.as_deref()!=Some('+rust_string(graph_id)+'.as_str()) { return Err("UNSUPPORTED_FEATURE".into()) }; '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_function_capture_'+str(sequence)+'_'+str(i);out.append(indent+'let '+name+' = '+v(key)+'.clone();');names.append(name)
                weak='_function_heap_'+str(sequence);out.append(indent+'let '+weak+' = Rc::downgrade(_heap);')
                args=['&heap','receiver']+['_args['+str(i)+'].clone()' for i in range(op['arity'])]+[name+'.clone()' for name in names]
                closure='move |receiver,_args:Vec<Rc<Dynamic>>| { let heap='+weak+'.upgrade().ok_or("INVALID_INPUT")?; '+callback_check+'_f'+op['callee']+'('+', '.join(args)+') }'
                t=Type('dynamic');expression='_heap.borrow_mut().js_function_new('+str(op['arity'])+', Rc::new('+closure+'), '+str(len(names))+')?'
            elif kind in ('jsCallBuiltin','jsCall'): t=Type('dynamic');expression=('_heap.borrow_mut().js_call_builtin(' if kind=='jsCallBuiltin' else '_js_call(_heap, ')+ '&'+v(op['function'])+', &'+v(op['receiver'])+', vec!['+', '.join(v(x)+'.clone()' for x in op['args'])+'])?'
            elif kind=='jsObjectGetPrototype': t=Type('dynamic');expression='_heap.borrow_mut().js_object_get_prototype('+v(op['object'])+')?'
            elif kind=='jsObjectNew': t=Type('jsobject');expression='_heap.borrow_mut().js_object_new()?'
            elif kind in ('jsObjectGetIteratorSymbol','jsObjectHasIteratorSymbol','jsObjectHasOwnIteratorSymbol','jsObjectDeleteIteratorSymbol'):
                t=Type('dynamic' if kind=='jsObjectGetIteratorSymbol' else 'bool');method={'jsObjectGetIteratorSymbol':'js_object_get_iterator_symbol','jsObjectHasIteratorSymbol':'js_object_has_iterator_symbol','jsObjectHasOwnIteratorSymbol':'js_object_has_own_iterator_symbol','jsObjectDeleteIteratorSymbol':'js_object_delete_iterator_symbol'}[kind];expression=('_js_object_get_iterator_symbol(_heap, '+v(op['object'])+')?' if kind=='jsObjectGetIteratorSymbol' else '_heap.borrow_mut().'+method+'('+v(op['object'])+')?')
            elif kind=='jsObjectSetIteratorSymbol': out.append(indent+'_js_object_set_iterator_symbol(_heap, '+v(op['object'])+', '+v(op['value'])+'.clone())?;');continue
            elif kind=='jsObjectDefineIteratorSymbol': out.append(indent+'_heap.borrow_mut().js_object_define_iterator_symbol('+v(op['object'])+', '+v(op['value'])+'.clone())?;');continue
            elif kind=='jsToObject': t=Type('jsobject');expression='_heap.borrow_mut().js_to_object(&'+v(op['value'])+')?'
            elif kind=='jsPrimitiveGet': t=Type('dynamic');expression='_js_primitive_get(_heap, &'+v(op['value'])+', &'+v(op['key'])+')?'
            elif kind=='jsRequireObject': t=Type('jsobject');expression='_heap.borrow().js_require_object(&'+v(op['value'])+')?'
            elif kind=='jsIteratorFromObject':
                t=Type('jsiterator');expression='_js_iterator_from_object(_heap, '+v(op['object'])+')?'
            elif kind=='jsObjectDefaultPrototype': t=Type('jsobject');expression='_heap.borrow_mut().js_object_default_prototype()?'
            elif kind in ('jsTruthy','jsTypeof','jsStrictEqual','jsToPropertyKey'):
                t=Type('text' if kind in ('jsTypeof','jsToPropertyKey') else 'bool');args='&'+v(op['left'])+', &'+v(op['right']) if kind=='jsStrictEqual' else '&'+v(op['value']);expression='_heap.borrow().'+{'jsTruthy':'js_truthy','jsTypeof':'js_typeof','jsStrictEqual':'js_strict_equal','jsToPropertyKey':'js_to_property_key'}[kind]+'('+args+')?'
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                t=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'js_object_get','jsObjectHas':'js_object_has','jsObjectHasOwn':'js_object_has','jsObjectDelete':'js_object_delete'}[kind];expression=('_js_object_get(_heap, '+v(op['object'])+', &'+v(op['key'])+')?' if kind=='jsObjectGet' else '_heap.borrow_mut().'+method+'('+v(op['object'])+', &'+v(op['key'])+(', true' if kind=='jsObjectHasOwn' else ', false' if kind=='jsObjectHas' else '')+')?')
            elif kind in ('jsObjectSet','jsObjectDefineData'): out.append(indent+('_js_object_set(_heap, ' if kind=='jsObjectSet' else '_heap.borrow_mut().js_object_define_data(')+v(op['object'])+', &'+v(op['key'])+', '+v(op['value'])+'.clone())?;');continue
            elif kind=='jsObjectDefineForwardAccessor': out.append(indent+'_heap.borrow_mut().js_object_define_forward_accessor('+v(op['object'])+', &'+v(op['key'])+', '+rust_string(op['mode'])+', &'+v(op['field'])+')?;');continue
            elif kind in ('jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor'):
                callback_check='' if global_manifest is None else 'if heap.borrow().callback_graph.as_deref()!=Some('+rust_string(graph_id)+'.as_str()) { return Err("UNSUPPORTED_FEATURE".into()) }; '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_accessor_capture_'+str(sequence)+'_'+str(i);out.append(indent+'let '+name+' = '+v(key)+'.clone();');names.append(name)
                weak='_accessor_heap_'+str(sequence);out.append(indent+'let '+weak+' = Rc::downgrade(_heap);')
                args=['&heap','receiver']+(['value'] if op['mode']=='set' else [])+[name+'.clone()' for name in names]
                closure='move |receiver'+(', value' if op['mode']=='set' else '')+'| { let heap='+weak+'.upgrade().ok_or("INVALID_INPUT")?; '+callback_check+'_f'+op['callee']+'('+', '.join(args)+') }'
                target=('JSGetter::Call { f:Rc::new('+closure+'), captures:'+str(len(names))+' }' if op['mode']=='get' else 'JSSetter::Call { f:Rc::new('+closure+'), captures:'+str(len(names))+' }')
                method='js_object_define_callable_iterator_accessor' if kind=='jsObjectDefineCallableIteratorAccessor' else 'js_object_define_callable_accessor';key='' if kind=='jsObjectDefineCallableIteratorAccessor' else '&'+v(op['key'])+', ';out.append(indent+'_heap.borrow_mut().'+method+'('+v(op['object'])+', '+key+('Some('+target+'), None' if op['mode']=='get' else 'None, Some('+target+')')+')?;');continue
            elif kind=='jsObjectSetPrototype': out.append(indent+'_heap.borrow_mut().js_set_prototype('+v(op['object'])+', &'+v(op['prototype'])+')?;');continue
            elif kind=='jsObjectSetLiteralPrototype': out.append(indent+'_heap.borrow_mut().js_set_literal_prototype('+v(op['object'])+', &'+v(op['prototype'])+')?;');continue
            elif kind=='jsIteratorNewUser':
                callback_check='' if global_manifest is None else 'if heap.borrow().callback_graph.as_deref()!=Some('+rust_string(graph_id)+'.as_str()) { return Err("UNSUPPORTED_FEATURE".into()) }; '
                sequence+=1;names=[]
                for i,key in enumerate(op['captures']):
                    name='_iterator_capture_'+str(sequence)+'_'+str(i);out.append(indent+'let '+name+' = '+v(key)+'.clone();');names.append(name)
                def iterator_callback(fid,suffix):
                    weak='_iterator_heap_'+str(sequence)+'_'+suffix;out.append(indent+'let '+weak+' = Rc::downgrade(_heap);');captured=[]
                    for i,name in enumerate(names):
                        copy='_iterator_copy_'+str(sequence)+'_'+suffix+'_'+str(i);out.append(indent+'let '+copy+' = '+name+'.clone();');captured.append(copy+'.clone()')
                    return 'Rc::new(move |receiver| { let heap='+weak+'.upgrade().ok_or("INVALID_INPUT")?; '+callback_check+'_f'+fid+'('+', '.join(['&heap','receiver']+captured)+') })'
                next_fn=iterator_callback(op['nextFunction'],'next');close='None' if op['closeFunction'] is None else 'Some('+iterator_callback(op['closeFunction'],'close')+')';t=Type('jsiterator');expression='_heap.borrow_mut().js_user_iterator_new('+v(op['receiver'])+', '+next_fn+', '+close+', '+str(len(names))+')?'
            elif kind=='jsObjectKeys': t=Type('jsiterator');expression='_heap.borrow_mut().js_object_keys('+v(op['object'])+')?'
            elif kind in ('jsIteratorNext','jsIteratorDone'): t=Type('dynamic' if kind=='jsIteratorNext' else 'bool');expression=('_js_iterator_next(_heap, '+v(op['iterator'])+')?' if kind=='jsIteratorNext' else '_heap.borrow_mut().js_iterator_done('+v(op['iterator'])+')?')
            elif kind=='jsIteratorClose': out.append(indent+'_js_iterator_close(_heap, '+v(op['iterator'])+')?;');continue
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)];allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                arguments='&'+v(op['value'])+', &['+', '.join(rust_string(x) for x in tags)+'], &['+', '.join(rust_string(x) for x in allowed)+']'
                if kind=='dynamicRefIs': t=Type('bool');expression='_dynamic_ref_is('+arguments+')'
                else: t=op['type'];expression='_dynamic_ref_unbox('+arguments+')?'
            elif kind=='dynamicIs': t=Type('bool');expression=v(op['value'])+'.tag == '+rust_string(repr(op['type']))
            elif kind=='dynamicUnbox': t=op['type'];expression='_as_'+t.kind+'(_dynamic_unbox(&'+v(op['value'])+', '+rust_string(repr(t))+')?)'
            elif kind=='dictNew': t=Type('dict',element=op['element']);expression='_heap.borrow_mut().dict_new('+rust_string(dict_kind(op['element']))+')?'
            elif kind=='dictLength': t=Type('i32');expression='_heap.borrow_mut().dict_length(&'+v(op['dict'])+')?'
            elif kind=='dictKeyAt': t=Type('unicode');expression='_heap.borrow_mut().dict_key_at(&'+v(op['dict'])+', '+v(op['index'])+')?'
            elif kind=='dictContains': t=Type('bool');expression='_heap.borrow_mut().dict_contains(&'+v(op['dict'])+', &'+v(op['key'])+')?'
            elif kind=='dictGet': t=scope[op['dict']].element;expression='_as_'+t.kind+'(_heap.borrow_mut().dict_get(&'+v(op['dict'])+', &'+v(op['key'])+')?)'
            elif kind=='dictSet':
                t=scope[op['value']];out.append(indent+'_heap.borrow_mut().dict_set(&'+v(op['dict'])+', &'+v(op['key'])+', Value::'+{'bool':'Bool','i32':'I32','i64':'I64','bigint':'Bigint','f64':'F64','text':'Text','unicode':'Unicode','bytes':'Bytes','ref':'Ref','array':'Array','dict':'Dict','address':'Address','dynamic':'Dynamic','exception':'Exception'}[t.kind]+'('+v(op['value'])+'.clone()))?;');continue
            elif kind=='dictDelete': out.append(indent+'_heap.borrow_mut().dict_delete(&'+v(op['dict'])+', &'+v(op['key'])+')?;');continue
            elif kind=='addressFromArray': t=Type('address',element=scope[op['array']].element);expression='_heap.borrow_mut().address_array(&'+v(op['array'])+', '+v(op['index'])+')?'
            elif kind=='addressFromField': t=Type('address',element=classes[scope[op['object']].nominal][op['field']]);expression='_heap.borrow_mut().address_field(&'+v(op['object'])+', '+rust_string(op['field'])+')?'
            elif kind=='addressAdd': t=Type('address',element=scope[op['address']].element);expression='_heap.borrow_mut().address_add(&'+v(op['address'])+', '+v(op['delta'])+')?'
            elif kind=='addressLoad': t=scope[op['address']].element;expression='_as_'+t.kind+'(_heap.borrow_mut().address_load(&'+v(op['address'])+')?)'
            elif kind=='addressStore': out.append(indent+'_heap.borrow_mut().address_store(&'+v(op['address'])+', '+wrap(scope[op['value']],v(op['value']))+')?;');continue
            elif kind in ('addressEq','addressLt','addressDiff'): t=Type('i64' if kind=='addressDiff' else 'bool');expression='_heap.borrow().address_'+{'addressEq':'equal','addressLt':'less','addressDiff':'diff'}[kind]+'(&'+v(op['left'])+', &'+v(op['right'])+')?'
            elif kind=='addressInvalidate':
                name='array' if scope[op['base']].kind=='array' else 'object';out.append(indent+'_heap.borrow_mut().address_invalidate_'+name+'(&'+v(op['base'])+')?;');continue
            elif kind=='arrayNew': t=Type('array',element=op['element']);typename(op['element']);expression='_heap.borrow_mut().array_new('+rust_string(op['element'].kind)+', '+v(op['length'])+')?'
            elif kind=='arrayLength': t=Type('i32');expression='_heap.borrow_mut().array_length(&'+v(op['array'])+')?'
            elif kind=='arrayLoad':
                t=scope[op['array']].element;expression='_as_'+t.kind+'(_heap.borrow_mut().array_load(&'+v(op['array'])+', '+v(op['index'])+')?)'
            elif kind=='arrayAppend':
                t=scope[op['value']];out.append(indent+'_heap.borrow_mut().array_append(&'+v(op['array'])+', Value::'+{'bool':'Bool','i32':'I32','i64':'I64','bigint':'Bigint','f64':'F64','text':'Text','unicode':'Unicode','bytes':'Bytes','ref':'Ref','array':'Array','dict':'Dict','address':'Address','dynamic':'Dynamic','exception':'Exception'}[t.kind]+'('+v(op['value'])+'.clone()))?;');continue
            elif kind=='arrayPop': out.append(indent+'_heap.borrow_mut().array_pop(&'+v(op['array'])+')?;');continue
            elif kind=='arrayStore':
                t=scope[op['value']];out.append(indent+'_heap.borrow_mut().array_store(&'+v(op['array'])+', '+v(op['index'])+', Value::'+{'bool':'Bool','i32':'I32','i64':'I64','bigint':'Bigint','f64':'F64','text':'Text','unicode':'Unicode','bytes':'Bytes','ref':'Ref','array':'Array','dict':'Dict','address':'Address','dynamic':'Dynamic','exception':'Exception'}[t.kind]+'('+v(op['value'])+'.clone()))?;');continue
            elif kind=='alloc':
                t=Type('ref',op['class']);pairs=[]
                for field,key in op['fields'].items():
                    ft=scope[key];pairs.append('('+rust_string(field)+', Value::'+{'bool':'Bool','i32':'I32','i64':'I64','bigint':'Bigint','f64':'F64','text':'Text','unicode':'Unicode','bytes':'Bytes','ref':'Ref','array':'Array','dict':'Dict','address':'Address','dynamic':'Dynamic','exception':'Exception'}[ft.kind]+'('+v(key)+'.clone()))')
                expression='_heap.borrow_mut().allocate('+rust_string(op['class'])+', vec!['+', '.join(pairs)+'])?'
            elif kind=='load':
                t=classes[scope[op['object']].nominal][op['field']];expression='_as_'+t.kind+'(_heap.borrow_mut().load(&'+v(op['object'])+', '+rust_string(op['field'])+')?)'
            elif kind=='store':
                t=scope[op['value']];out.append(indent+'_heap.borrow_mut().store(&'+v(op['object'])+', '+rust_string(op['field'])+', Value::'+{'bool':'Bool','i32':'I32','i64':'I64','bigint':'Bigint','f64':'F64','text':'Text','unicode':'Unicode','bytes':'Bytes','ref':'Ref','array':'Array','dict':'Dict','address':'Address','dynamic':'Dynamic','exception':'Exception'}[t.kind]+'('+v(op['value'])+'.clone()))?;');continue
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                if operand.kind=='bigint':
                    a=v(op['left']);b=v(op['right']);expression=a+' '+{'eq':'==','lt':'<'}[kind]+' '+b if kind in ('eq','lt') else '_big_div(&'+a+', &'+b+', '+rust_string(kind)+')?' if kind in ('floorDiv','mod') else '_big(&'+a+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' &'+b+')'
                else: expression=('_ref_equal(&'+v(op['left'])+', &'+v(op['right'])+')') if kind=='eq' and operand.kind=='ref' else ('_arr_equal(&'+v(op['left'])+', &'+v(op['right'])+')') if kind=='eq' and operand.kind=='array' else ('_dict_equal(&'+v(op['left'])+', &'+v(op['right'])+')') if kind=='eq' and operand.kind=='dict' else ('_div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')?') if kind=='div' else v(op['left'])+'.wrapping_'+{'add':'add','sub':'sub','mul':'mul'}[kind]+'('+v(op['right'])+')' if kind in ('add','sub','mul') else v(op['left'])+' '+{'eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'(_heap'+''.join(', '+v(x)+'.clone()' for x in op['args'])+')?'
                if kind=='callUnit': out.append(indent+expression+';');continue
            else: fail('UNSUPPORTED_FEATURE','Rust 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+'let '+v(op['id'])+': '+typename(t)+' = '+expression+';')
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Rust 0.2 explicit terminal return required')
        return out
    lines=['use std::rc::Rc;', 'use std::cell::RefCell;',
           '#[derive(Debug, Clone)]','pub enum Value { Bool(bool), I32(i32), I64(i64), F64(u64), Text(Option<Rc<Vec<u16>>>), Unicode(Option<Rc<Vec<i32>>>), Bytes(Option<Rc<Vec<i32>>>), Ref(Option<Rc<RefCell<Obj>>>), Array(Option<Rc<RefCell<Arr>>>), Dict(Option<Rc<RefCell<Dict>>>), Address(Option<Rc<Addr>>), Dynamic(Rc<Dynamic>), Exception(Rc<PException>), JSObject(usize), JSIterator(usize), JSFunction(String), JSUserFunction(usize), JSUndefined, JSNull, Unit }',
           '#[derive(Debug)] pub struct Obj { id:usize, kind:String, fields:std::collections::HashMap<String,Value>, address_dead:bool, address_epoch:usize }', '#[derive(Debug)] pub struct Arr { id:usize, kind:String, values:Vec<Value>, address_dead:bool, address_epoch:usize }',
           '#[derive(Debug,Clone)] enum AddrBase { Array(Rc<RefCell<Arr>>), Field(Rc<RefCell<Obj>>,String) }', '#[derive(Debug)] pub struct Addr { base:AddrBase, offset:i64, epoch:usize, kind:String }',
           '#[derive(Debug,Clone)] pub struct PException { kind:String, ancestors:Vec<String>, message:Vec<i32> } impl PException { pub fn type_name(&self)->&str { &self.kind } pub fn ancestors(&self)->&[String] { &self.ancestors } pub fn message(&self)->&[i32] { &self.message } }',
           '#[derive(Debug)] pub struct Dynamic { tag:String, value:Value }',
           '#[derive(Clone)] enum JSGetter { Field(Rc<Vec<u16>>), Call { f:Rc<dyn Fn(usize)->Result<Rc<Dynamic>,String>>, captures:usize } }',
           '#[derive(Clone)] enum JSSetter { Field(Rc<Vec<u16>>), Call { f:Rc<dyn Fn(usize,Rc<Dynamic>)->Result<(),String>>, captures:usize } }',
           '#[derive(Clone)] enum JSProperty { Builtin(String), ProtoAccessor, Data(Rc<Dynamic>), Accessor { getter:Option<JSGetter>, setter:Option<JSSetter> } }',
           'impl JSProperty { fn units(&self)->usize { match self { Self::Data(_) | Self::Builtin(_) | Self::ProtoAccessor => 0, Self::Accessor{getter,setter} => getter.as_ref().map_or(0,|x| match x { JSGetter::Field(v)=>v.len(), JSGetter::Call{captures,..}=>1+captures })+setter.as_ref().map_or(0,|x| match x { JSSetter::Field(v)=>v.len(), JSSetter::Call{captures,..}=>1+captures }) } } }',
           'struct JSUserFunction { arity:usize, function:Rc<dyn Fn(usize,Vec<Rc<Dynamic>>)->Result<Rc<Dynamic>,String>> }',
           'enum JSCallStep { Value(Rc<Dynamic>), Call(Rc<dyn Fn(usize,Vec<Rc<Dynamic>>)->Result<Rc<Dynamic>,String>>,usize,Vec<Rc<Dynamic>>) }',
           'enum JSGetStep { Value(Rc<Dynamic>), Call(Rc<dyn Fn(usize)->Result<Rc<Dynamic>,String>>) }',
           'enum JSIteratorStep { Value(Rc<Dynamic>), Call(Rc<dyn Fn(usize)->Result<Rc<Dynamic>,String>>,usize) }',
           'type JSSetCall = Rc<dyn Fn(usize,Rc<Dynamic>)->Result<(),String>>;',
           '#[derive(Default)] struct JSObj { boxed:Option<Rc<Dynamic>>, intrinsic:Option<&\'static str>, prototype:Option<usize>, iterator_symbol:Option<JSProperty>, properties:std::collections::HashMap<Vec<u16>,JSProperty>, order:Vec<Vec<u16>>, non_enumerable:std::collections::HashSet<Vec<u16>> }',
           '#[derive(Default)] struct JSIter { keys:Vec<Vec<u16>>, index:usize, done:bool, receiver:usize, next:Option<Rc<dyn Fn(usize)->Result<Rc<Dynamic>,String>>>, close:Option<Rc<dyn Fn(usize)->Result<Rc<Dynamic>,String>>> }',
           'fn _dynamic_ref_is(x:&Rc<Dynamic>,tags:&[String],allowed:&[String])->bool { if !tags.contains(&x.tag) { return false } match &x.value { Value::Ref(Some(o))=>allowed.contains(&o.borrow().kind), _=>false } }',
           'fn _dynamic_ref_unbox(x:&Rc<Dynamic>,tags:&[String],allowed:&[String])->Result<Option<Rc<RefCell<Obj>>>,String> { if !_dynamic_ref_is(x,tags,allowed) { return Err("python.TypeError".into()) } match &x.value { Value::Ref(o)=>Ok(o.clone()), _=>unreachable!() } }',
           'fn _dynamic_unbox(x:&Rc<Dynamic>,tag:String)->Result<Value,String> { if x.tag!=tag { return Err("python.TypeError".into()) } Ok(x.value.clone()) }',
           '#[derive(Debug)] pub struct Dict { id:usize, kind:String, values:std::collections::HashMap<Vec<i32>,Value>, order:Vec<Vec<i32>> }',
           'pub struct Outcome { pub result:Result<Value,String>, pub events:Vec<Vec<String>> }',
           'static JS_HANDLE_ID:std::sync::atomic::AtomicUsize=std::sync::atomic::AtomicUsize::new(1); fn _js_handle_id()->Result<usize,String> { JS_HANDLE_ID.fetch_update(std::sync::atomic::Ordering::Relaxed,std::sync::atomic::Ordering::Relaxed,|x|x.checked_add(1)).map_err(|_|"RESOURCE_LIMIT".to_string()) }',
           '#[derive(Default)] struct Heap { callback_graph:Option<String>, objects:Vec<Rc<RefCell<Obj>>>, dictionaries:Vec<Rc<RefCell<Dict>>>, arrays:Vec<Rc<RefCell<Arr>>>, addresses:Vec<Rc<Addr>>, js_objects:std::collections::HashMap<usize,JSObj>, js_iterators:std::collections::HashMap<usize,JSIter>, js_iterator_units:usize, js_accessor_units:usize, js_default_prototype:Option<usize>, js_primitive_prototypes:std::collections::HashMap<&\'static str,usize>, js_builtin_functions:std::collections::HashSet<String>, js_user_functions:std::collections::HashMap<usize,JSUserFunction>, js_function_units:usize, sequence:usize, elements:usize, key_units:usize, events:Vec<Vec<String>>, effects:std::collections::HashMap<String,Rc<dyn Fn(Vec<Value>)->Result<Value,String>>>, globals:std::collections::HashMap<String,Value>, owned_roots:std::collections::HashMap<usize,usize>, owned_graphs:std::collections::HashMap<usize,std::collections::HashSet<usize>>, owned_edges:std::collections::HashMap<usize,std::collections::HashSet<String>> }',
           'impl Heap {',
           ' fn js_kind(&self,d:&Rc<Dynamic>)->Result<&\'static str,String> { '+''.join('if d.tag=='+rust_string(repr(Type(k)))+' { '+('if let Value::JSObject(id)=&d.value { if !self.js_objects.contains_key(id) { return Err("INVALID_INPUT".into()) } } else { return Err("INVALID_INPUT".into()) } ' if k=='jsobject' else 'match &d.value { Value::JSFunction(name) if self.js_builtin_functions.contains(name)=>(), Value::JSUserFunction(id) if self.js_user_functions.contains_key(id)=>(), _=>return Err("INVALID_INPUT".into()) } ' if k=='jsfunction' else '')+'return Ok("'+k+'") } ' for k in ('jsundefined','jsnull','jsobject','jsfunction','bool','i32','f64','text')+(('bigint',) if has_bigint else ()))+'Err("UNSUPPORTED_JS_VALUE".into()) }',
           ' fn js_truthy(&self,d:&Rc<Dynamic>)->Result<bool,String> { let k=self.js_kind(d)?; match (k,&d.value) { ("jsundefined",_) | ("jsnull",_) => Ok(false), ("jsobject",_) | ("jsfunction",_)=>Ok(true), ("bool",Value::Bool(x))=>Ok(*x), ("i32",Value::I32(x))=>Ok(*x!=0), ("f64",Value::F64(x))=>{ let n=f64::from_bits(*x); Ok(n!=0.0 && !n.is_nan()) }, ("text",Value::Text(Some(x)))=>Ok(!x.is_empty()), '+('( "bigint",Value::Bigint(x))=>Ok(x!=&num_bigint::BigInt::from(0)), ' if has_bigint else '')+'_=>Err("INVALID_INPUT".into()) } }',
           ' fn js_typeof(&self,d:&Rc<Dynamic>)->Result<Option<Rc<Vec<u16>>>,String> { let name=match self.js_kind(d)? { "jsundefined"=>"undefined", "jsnull" | "jsobject"=>"object", "jsfunction"=>"function", "bool"=>"boolean", "i32" | "f64"=>"number", "bigint"=>"bigint", "text"=>"string", _=>return Err("INVALID_INPUT".into()) }; Ok(Some(Rc::new(name.encode_utf16().collect()))) }',
           ' fn js_to_property_key(&self,d:&Rc<Dynamic>)->Result<Option<Rc<Vec<u16>>>,String> { let k=self.js_kind(d)?; if k=="text" { if let Value::Text(x)=&d.value { return Ok(x.clone()) } return Err("INVALID_INPUT".into()) } let s=match (k,&d.value) { ("jsundefined",_)=>"undefined".to_string(), ("jsnull",_)=>"null".to_string(), ("bool",Value::Bool(x))=>x.to_string(), ("i32",Value::I32(x))=>x.to_string(), '+('( "bigint",Value::Bigint(x))=>x.to_string(), ' if has_bigint else '')+'_=>return Err("UNSUPPORTED_JS_PROPERTY_KEY".into()) }; Ok(Some(Rc::new(s.encode_utf16().collect()))) }',
           ' fn js_strict_equal(&self,a:&Rc<Dynamic>,b:&Rc<Dynamic>)->Result<bool,String> { let ak=self.js_kind(a)?; let bk=self.js_kind(b)?; let number=|v:&Value| -> Option<f64> { match v { Value::I32(x)=>Some(*x as f64), Value::F64(x)=>Some(f64::from_bits(*x)), _=>None } }; if (ak=="i32" || ak=="f64") && (bk=="i32" || bk=="f64") { return Ok(number(&a.value).ok_or("INVALID_INPUT")?==number(&b.value).ok_or("INVALID_INPUT")?) } if ak!=bk { return Ok(false) } match (ak,&a.value,&b.value) { ("jsundefined",_,_) | ("jsnull",_,_)=>Ok(true), ("jsobject",Value::JSObject(x),Value::JSObject(y))=>Ok(x==y), ("jsfunction",Value::JSFunction(x),Value::JSFunction(y))=>Ok(x==y), ("jsfunction",Value::JSUserFunction(x),Value::JSUserFunction(y))=>Ok(x==y), ("jsfunction",_,_)=>Ok(false), ("bool",Value::Bool(x),Value::Bool(y))=>Ok(x==y), ("text",Value::Text(Some(x)),Value::Text(Some(y)))=>Ok(x==y), '+('( "bigint",Value::Bigint(x),Value::Bigint(y))=>Ok(x==y), ' if has_bigint else '')+'_=>Err("INVALID_INPUT".into()) } }',
           ' fn js_function_new(&mut self,arity:usize,function:Rc<dyn Fn(usize,Vec<Rc<Dynamic>>)->Result<Rc<Dynamic>,String>>,captures:usize)->Result<Rc<Dynamic>,String> { if self.sequence>=10000 || self.js_function_units+1+captures>1000000 { return Err("RESOURCE_LIMIT".into()) } self.sequence+=1; let id=_js_handle_id()?; self.js_user_functions.insert(id,JSUserFunction{arity,function}); self.js_function_units+=1+captures; self.log(vec!["js_function_new".into(),id.to_string()]); Ok(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsfunction')))+',value:Value::JSUserFunction(id)})) }',
           ' fn js_prepare_call(&mut self,fn_value:&Rc<Dynamic>,receiver:&Rc<Dynamic>,args:Vec<Rc<Dynamic>>)->Result<JSCallStep,String> { if self.js_kind(fn_value)?!="jsfunction" { return Err("javascript.TypeError".into()) } let id=match &fn_value.value { Value::JSFunction(_)=>return Ok(JSCallStep::Value(self.js_call_builtin(fn_value,receiver,args)?)), Value::JSUserFunction(id)=>*id, _=>return Err("INVALID_INPUT".into()) }; if self.js_kind(receiver)?!="jsobject" { return Err("UNSUPPORTED_FEATURE".into()) } let receiver=match &receiver.value { Value::JSObject(id)=>*id, _=>return Err("INVALID_INPUT".into()) }; let f=self.js_user_functions.get(&id).ok_or("INVALID_INPUT")?; let mut passed:Vec<Rc<Dynamic>>=args.into_iter().take(f.arity).collect(); while passed.len()<f.arity { passed.push(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsundefined')))+',value:Value::JSUndefined})) } Ok(JSCallStep::Call(f.function.clone(),receiver,passed)) }',
           ' fn js_call_builtin(&mut self,fn_value:&Rc<Dynamic>,receiver:&Rc<Dynamic>,args:Vec<Rc<Dynamic>>)->Result<Rc<Dynamic>,String> { let fk=self.js_kind(fn_value)?; let rk=self.js_kind(receiver)?; let name=if fk=="jsfunction" { if let Value::JSFunction(n)=&fn_value.value { n.as_str() } else { return Err("UNSUPPORTED_FEATURE".into()) } } else { return Err("javascript.TypeError".into()) }; let arg=args.first().cloned().unwrap_or_else(|| Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsundefined')))+',value:Value::JSUndefined})); let boolean=|x| Rc::new(Dynamic{tag:'+rust_string(repr(Type('bool')))+',value:Value::Bool(x)}); if name=="isPrototypeOf" { if self.js_kind(&arg)?!="jsobject" { return Ok(boolean(false)) } if rk=="jsnull" || rk=="jsundefined" { return Err("javascript.TypeError".into()) } let r=match &receiver.value { Value::JSObject(x)=>*x, _=>return Err("UNSUPPORTED_FEATURE".into()) }; let a=match &arg.value { Value::JSObject(x)=>*x, _=>return Err("INVALID_INPUT".into()) }; let mut x=self.js_objects.get(&a).ok_or("INVALID_INPUT")?.prototype; while let Some(id)=x { if id==r { return Ok(boolean(true)) } x=self.js_objects.get(&id).ok_or("INVALID_INPUT")?.prototype; } return Ok(boolean(false)) } if name=="toString" { let mut label=match rk { "jsnull"=>"Null", "jsundefined"=>"Undefined", "jsobject"=>"Object", "jsfunction"=>"Function", "bool"=>"Boolean", "i32" | "f64"=>"Number", "bigint"=>"BigInt", "text"=>"String", _=>return Err("INVALID_INPUT".into()) }; if let Value::JSObject(id)=&receiver.value { let o=self.js_objects.get(id).ok_or("INVALID_INPUT")?; if let Some(name)=o.intrinsic { label=name } else if let Some(boxed)=&o.boxed { label=match self.js_kind(boxed)? { "text"=>"String", "bool"=>"Boolean", "i32" | "f64"=>"Number", "bigint"=>"BigInt", _=>return Err("UNSUPPORTED_FEATURE".into()) } } } let text:Vec<u16>=format!("[object {}]",label).encode_utf16().collect(); return Ok(Rc::new(Dynamic{tag:'+rust_string(repr(Type('text')))+',value:Value::Text(Some(Rc::new(text)))})) } if rk=="jsnull" || rk=="jsundefined" { return Err("javascript.TypeError".into()) } let id=match &receiver.value { Value::JSObject(x)=>*x, _=>return Err("UNSUPPORTED_FEATURE".into()) }; if name=="valueOf" { return Ok(receiver.clone()) } if name=="hasOwnProperty" || name=="propertyIsEnumerable" { let key=self.js_to_property_key(&arg)?.ok_or("INVALID_INPUT")?; let o=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; if o.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let found=o.properties.contains_key(key.as_ref()) && (name=="hasOwnProperty" || !o.non_enumerable.contains(key.as_ref())); self.log(vec!["js_property_has".into(),id.to_string()]); return Ok(boolean(found)) } Err("UNSUPPORTED_FEATURE".into()) }',
           ' fn js_object_new(&mut self)->Result<usize,String> { if self.sequence>=10000 { return Err("RESOURCE_LIMIT".into()) } self.sequence+=1; let id=_js_handle_id()?; self.js_objects.insert(id,JSObj::default()); self.log(vec!["js_object_new".into(),id.to_string()]); Ok(id) }',
           ' fn js_to_object(&mut self,value:&Rc<Dynamic>)->Result<usize,String> { let kind=self.js_kind(value)?.to_owned(); if kind=="jsobject" { if let Value::JSObject(id)=&value.value { return Ok(*id) } return Err("INVALID_INPUT".into()) } if kind=="jsnull" || kind=="jsundefined" { return Err("javascript.TypeError".into()) } let category=match kind.as_str() { "text"=>"String", "bool"=>"Boolean", "i32" | "f64"=>"Number", "bigint"=>"BigInt", _=>return Err("UNSUPPORTED_FEATURE".into()) }; let str=if kind=="text" { match &value.value { Value::Text(Some(x))=>Some(x.clone()), _=>return Err("INVALID_INPUT".into()) } } else { None }; let mut units=0usize; if let Some(s)=&str { if s.len()+1>1000000 { return Err("RESOURCE_LIMIT".into()) } for i in 0..s.len() { units+=i.to_string().len() } if self.key_units+units+6>1000000 { return Err("RESOURCE_LIMIT".into()) } } let proto=if let Some(id)=self.js_primitive_prototypes.get(category) { *id } else { let root=self.js_object_default_prototype()?; let id=self.js_object_new()?; let p=self.js_objects.get_mut(&id).unwrap(); p.prototype=Some(root); p.intrinsic=Some(category); self.js_primitive_prototypes.insert(category,id); id }; if str.is_some() && self.key_units+units+6>1000000 { return Err("RESOURCE_LIMIT".into()) } let id=self.js_object_new()?; let o=self.js_objects.get_mut(&id).unwrap(); o.prototype=Some(proto); o.boxed=Some(value.clone()); if let Some(s)=str { let key:Vec<u16>="length".encode_utf16().collect(); o.order.push(key.clone()); o.non_enumerable.insert(key.clone()); o.properties.insert(key,JSProperty::Data(Rc::new(Dynamic{tag:'+rust_string(repr(Type('i32')))+',value:Value::I32(s.len() as i32)}))); for (i,unit) in s.iter().enumerate() { let key:Vec<u16>=i.to_string().encode_utf16().collect(); o.order.push(key.clone()); o.properties.insert(key,JSProperty::Data(Rc::new(Dynamic{tag:'+rust_string(repr(Type('text')))+',value:Value::Text(Some(Rc::new(vec![*unit])))}))); } self.key_units+=units+6; } Ok(id) }',
           ' fn js_object_default_prototype(&mut self)->Result<usize,String> { if let Some(id)=self.js_default_prototype { return Ok(id) } let names=["constructor","__defineGetter__","__defineSetter__","hasOwnProperty","__lookupGetter__","__lookupSetter__","isPrototypeOf","propertyIsEnumerable","toString","valueOf","__proto__","toLocaleString"]; let units:usize=names.iter().map(|x|x.len()).sum(); if self.key_units+units>1000000 { return Err("RESOURCE_LIMIT".into()) } let id=self.js_object_new()?; let obj=self.js_objects.get_mut(&id).unwrap(); for name in names { let key:Vec<u16>=name.encode_utf16().collect(); obj.order.push(key.clone()); obj.non_enumerable.insert(key.clone()); obj.properties.insert(key,if name=="__proto__" { JSProperty::ProtoAccessor } else { JSProperty::Builtin(name.to_owned()) }); } self.js_builtin_functions.extend(names.iter().filter(|&&n| n!="__proto__").map(|n|n.to_string())); self.key_units+=units; self.js_default_prototype=Some(id); Ok(id) }',
           ' fn js_set_prototype(&mut self,id:usize,v:&Rc<Dynamic>)->Result<(),String> { if !self.js_objects.contains_key(&id) { return Err("INVALID_INPUT".into()) } if self.js_objects.get(&id).unwrap().intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let kind=self.js_kind(v)?; let parent=match (kind,&v.value) { ("jsnull",_)=>None, ("jsobject",Value::JSObject(x))=>Some(*x), _=>return Err("javascript.TypeError".into()) }; if self.js_default_prototype==Some(id) && parent!=self.js_objects.get(&id).unwrap().prototype { return Err("javascript.TypeError".into()) } let mut cursor=parent; while let Some(x)=cursor { if x==id { return Err("javascript.TypeError".into()) } cursor=self.js_objects.get(&x).ok_or("INVALID_INPUT")?.prototype; } self.log(vec!["js_prototype_set".into(),id.to_string()]); self.js_objects.get_mut(&id).unwrap().prototype=parent; Ok(()) }',
           ' fn js_set_literal_prototype(&mut self,id:usize,value:&Rc<Dynamic>)->Result<(),String> { if !self.js_objects.contains_key(&id) { return Err("INVALID_INPUT".into()) } let k=self.js_kind(value)?; if k=="jsobject" || k=="jsnull" { self.js_set_prototype(id,value)?; } Ok(()) }',
           ' fn js_get_depth(&mut self,id:usize,key:&Option<Rc<Vec<u16>>>,depth:usize)->Result<JSGetStep,String> { if depth>128 { return Err("RESOURCE_LIMIT".into()) } let key=key.as_ref().ok_or("INVALID_INPUT")?; let mut cursor=Some(id); let mut result=None; while let Some(x)=cursor { let obj=self.js_objects.get(&x).ok_or("INVALID_INPUT")?; if obj.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } if let Some(value)=obj.properties.get(key.as_ref()) { result=Some(value.clone()); break } cursor=obj.prototype; } self.log(vec!["js_property_get".into(),id.to_string()]); match result { Some(JSProperty::Builtin(name))=>Ok(JSGetStep::Value(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsfunction')))+',value:Value::JSFunction(name)}))), Some(JSProperty::ProtoAccessor)=>{ let parent=self.js_objects.get(&id).ok_or("INVALID_INPUT")?.prototype; Ok(JSGetStep::Value(match parent { Some(p)=>Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsobject')))+',value:Value::JSObject(p)}), None=>Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsnull')))+',value:Value::JSNull}) })) }, Some(JSProperty::Data(v))=>Ok(JSGetStep::Value(v)), Some(JSProperty::Accessor{getter:Some(JSGetter::Field(field)),..})=>self.js_get_depth(id,&Some(field),depth+1), Some(JSProperty::Accessor{getter:Some(JSGetter::Call{f,..}),..})=>Ok(JSGetStep::Call(f)), _=>Ok(JSGetStep::Value(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsundefined')))+',value:Value::JSUndefined}))) } }',
           ' fn js_object_has(&mut self,id:usize,key:&Option<Rc<Vec<u16>>>,own:bool)->Result<bool,String> { let key=key.as_ref().ok_or("INVALID_INPUT")?; let mut cursor=Some(id); let mut found=false; while let Some(x)=cursor { let obj=self.js_objects.get(&x).ok_or("INVALID_INPUT")?; if obj.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } if obj.properties.contains_key(key.as_ref()) { found=true; break } cursor=if own { None } else { obj.prototype }; } self.log(vec!["js_property_has".into(),id.to_string()]); Ok(found) }',
           ' fn js_fresh(&self,id:usize,key:&Rc<Vec<u16>>)->Result<bool,String> { let wrapper=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; if wrapper.boxed.is_some() || wrapper.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let obj=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; let fresh=!obj.properties.contains_key(key.as_ref()); if fresh && (obj.properties.len()+usize::from(obj.iterator_symbol.is_some())>=1000000 || self.key_units+key.len()>1000000) { return Err("RESOURCE_LIMIT".into()) } Ok(fresh) }',
           ' fn js_set_depth(&mut self,id:usize,key:&Option<Rc<Vec<u16>>>,value:Rc<Dynamic>,depth:usize)->Result<Option<JSSetCall>,String> { let wrapper=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; if wrapper.boxed.is_some() || wrapper.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } if depth>128 { return Err("RESOURCE_LIMIT".into()) } let key=key.as_ref().ok_or("INVALID_INPUT")?; let mut cursor=Some(id); while let Some(x)=cursor { let obj=self.js_objects.get(&x).ok_or("INVALID_INPUT")?; if obj.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } if let Some(p)=obj.properties.get(key.as_ref()).cloned() { if matches!(&p,JSProperty::ProtoAccessor) { self.log(vec!["js_property_set".into(),id.to_string()]); let k=self.js_kind(&value)?; if k=="jsobject" || k=="jsnull" { self.js_set_prototype(id,&value)?; } return Ok(None) } if let JSProperty::Accessor{setter,..}=p { self.log(vec!["js_property_set".into(),id.to_string()]); return match setter { Some(JSSetter::Field(field))=>self.js_set_depth(id,&Some(field),value,depth+1), Some(JSSetter::Call{f,..})=>Ok(Some(f)), None=>Ok(None) } } break } cursor=obj.prototype; } let fresh=self.js_fresh(id,key)?; self.log(vec!["js_property_set".into(),id.to_string()]); let obj=self.js_objects.get_mut(&id).unwrap(); if fresh { obj.order.push(key.as_ref().clone()); self.key_units+=key.len(); } obj.properties.insert(key.as_ref().clone(),JSProperty::Data(value)); Ok(None) }',
           ' fn js_object_define_data(&mut self,id:usize,key:&Option<Rc<Vec<u16>>>,value:Rc<Dynamic>)->Result<(),String> { let key=key.as_ref().ok_or("INVALID_INPUT")?; let fresh=self.js_fresh(id,key)?; self.log(vec!["js_property_define".into(),id.to_string()]); let obj=self.js_objects.get_mut(&id).unwrap(); if fresh { obj.order.push(key.as_ref().clone()); self.key_units+=key.len(); } obj.non_enumerable.remove(key.as_ref()); if let Some(old)=obj.properties.insert(key.as_ref().clone(),JSProperty::Data(value)) { self.js_accessor_units-=old.units(); } Ok(()) }',
           ' fn js_object_define_forward_accessor(&mut self,id:usize,key:&Option<Rc<Vec<u16>>>,mode:&str,field:&Option<Rc<Vec<u16>>>)->Result<(),String> { let key=key.as_ref().ok_or("INVALID_INPUT")?; let field=field.as_ref().ok_or("INVALID_INPUT")?; let fresh=self.js_fresh(id,key)?; let old=self.js_objects.get(&id).unwrap().properties.get(key.as_ref()).cloned(); let (mut getter,mut setter)=match &old { Some(JSProperty::Accessor{getter,setter})=>(getter.clone(),setter.clone()), _=>(None,None) }; if mode=="get" { getter=Some(JSGetter::Field(field.clone())); } else { setter=Some(JSSetter::Field(field.clone())); } let next=JSProperty::Accessor{getter,setter}; let units=self.js_accessor_units-old.as_ref().map_or(0,|x|x.units())+next.units(); if units>1000000 { return Err("RESOURCE_LIMIT".into()) } self.log(vec!["js_accessor_define".into(),id.to_string()]); let obj=self.js_objects.get_mut(&id).unwrap(); if fresh { obj.order.push(key.as_ref().clone()); self.key_units+=key.len(); } obj.non_enumerable.remove(key.as_ref()); obj.properties.insert(key.as_ref().clone(),next); self.js_accessor_units=units; Ok(()) }',
           ' fn js_object_define_callable_accessor(&mut self,id:usize,key:&Option<Rc<Vec<u16>>>,get:Option<JSGetter>,set:Option<JSSetter>)->Result<(),String> { let key=key.as_ref().ok_or("INVALID_INPUT")?; let fresh=self.js_fresh(id,key)?; let old=self.js_objects.get(&id).unwrap().properties.get(key.as_ref()).cloned(); let (mut getter,mut setter)=match &old { Some(JSProperty::Accessor{getter,setter})=>(getter.clone(),setter.clone()), _=>(None,None) }; if get.is_some() { getter=get } else { setter=set }; let next=JSProperty::Accessor{getter,setter}; let units=self.js_accessor_units-old.as_ref().map_or(0,|x|x.units())+next.units(); if units>1000000 { return Err("RESOURCE_LIMIT".into()) } self.log(vec!["js_accessor_define".into(),id.to_string()]); let obj=self.js_objects.get_mut(&id).unwrap(); if fresh { obj.order.push(key.as_ref().clone()); self.key_units+=key.len(); } obj.non_enumerable.remove(key.as_ref()); obj.properties.insert(key.as_ref().clone(),next); self.js_accessor_units=units; Ok(()) }',
           ' fn js_object_delete(&mut self,id:usize,key:&Option<Rc<Vec<u16>>>)->Result<bool,String> { let wrapper=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; if wrapper.boxed.is_some() || wrapper.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let key=key.as_ref().ok_or("INVALID_INPUT")?; if !self.js_objects.contains_key(&id) { return Err("INVALID_INPUT".into()) } self.log(vec!["js_property_delete".into(),id.to_string()]); let obj=self.js_objects.get_mut(&id).unwrap(); if let Some(old)=obj.properties.remove(key.as_ref()) { self.js_accessor_units-=old.units(); self.key_units-=key.len(); obj.non_enumerable.remove(key.as_ref()); obj.order.retain(|x| x!=key.as_ref()); } Ok(true) }',
           ' fn js_index(key:&[u16])->Option<u64> { if key.is_empty() || key.len()>10 || key.len()>1 && key[0]==48 || key.iter().any(|x| *x<48 || *x>57) { return None } let n=key.iter().fold(0u64,|n,x| n*10+(*x-48) as u64); if n<4294967295 { Some(n) } else { None } }',
           ' fn js_object_keys(&mut self,id:usize)->Result<usize,String> { if self.js_objects.get(&id).ok_or("INVALID_INPUT")?.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let obj=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; let units:usize=obj.order.iter().filter(|k| !obj.non_enumerable.contains(*k)).map(|k| k.len()+1).sum(); if self.sequence>=10000 || self.js_iterator_units+units>1000000 { return Err("RESOURCE_LIMIT".into()) } let mut numeric:Vec<Vec<u16>>=obj.order.iter().filter(|k| !obj.non_enumerable.contains(*k) && Self::js_index(k).is_some()).cloned().collect(); numeric.sort_by_key(|k| Self::js_index(k)); numeric.extend(obj.order.iter().filter(|k| !obj.non_enumerable.contains(*k) && Self::js_index(k).is_none()).cloned()); self.sequence+=1; let it=self.sequence; self.js_iterators.insert(it,JSIter{keys:numeric,index:0,done:false,..Default::default()}); self.js_iterator_units+=units; self.log(vec!["js_keys_iterator".into(),id.to_string()]); Ok(it) }',
           ' fn js_object_get_iterator_symbol(&mut self,id:usize)->Result<JSGetStep,String> { let mut cursor=Some(id); let mut result=None; while let Some(x)=cursor { let obj=self.js_objects.get(&x).ok_or("INVALID_INPUT")?; if obj.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } if let Some(value)=&obj.iterator_symbol { result=Some(value.clone()); break } cursor=obj.prototype; } self.log(vec!["js_iterator_symbol_get".into(),id.to_string()]); match result { Some(JSProperty::Data(value))=>Ok(JSGetStep::Value(value)), Some(JSProperty::Accessor{getter:Some(JSGetter::Call{f,..}),..})=>Ok(JSGetStep::Call(f)), Some(JSProperty::Accessor{getter:None,..}) | None=>Ok(JSGetStep::Value(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsundefined')))+',value:Value::JSUndefined}))), _=>Err("INVALID_INPUT".into()) } }',
           ' fn js_object_get_prototype(&mut self,id:usize)->Result<Rc<Dynamic>,String> { let parent=self.js_objects.get(&id).ok_or("INVALID_INPUT")?.prototype; self.log(vec!["js_prototype_get".into(),id.to_string()]); Ok(match parent { Some(p)=>Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsobject')))+',value:Value::JSObject(p)}), None=>Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsnull')))+',value:Value::JSNull}) }) }',
           ' fn js_object_has_iterator_symbol(&mut self,id:usize)->Result<bool,String> { let mut cursor=Some(id); let mut found=false; while let Some(x)=cursor { let obj=self.js_objects.get(&x).ok_or("INVALID_INPUT")?; if obj.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } if obj.iterator_symbol.is_some() { found=true; break } cursor=obj.prototype; } self.log(vec!["js_iterator_symbol_has_inherited".into(),id.to_string()]); Ok(found) }',
           ' fn js_object_has_own_iterator_symbol(&mut self,id:usize)->Result<bool,String> { if self.js_objects.get(&id).ok_or("INVALID_INPUT")?.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let found=self.js_objects.get(&id).ok_or("INVALID_INPUT")?.iterator_symbol.is_some(); self.log(vec!["js_iterator_symbol_has".into(),id.to_string()]); Ok(found) }',
           ' fn js_object_set_iterator_symbol(&mut self,id:usize,value:Rc<Dynamic>)->Result<Option<JSSetCall>,String> { let wrapper=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; if wrapper.boxed.is_some() || wrapper.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let mut cursor=Some(id); while let Some(x)=cursor { let obj=self.js_objects.get(&x).ok_or("INVALID_INPUT")?; if obj.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } if let Some(descriptor)=obj.iterator_symbol.clone() { if let JSProperty::Accessor{setter,..}=descriptor { self.log(vec!["js_iterator_symbol_set".into(),id.to_string()]); return match setter { Some(JSSetter::Call{f,..})=>Ok(Some(f)), None=>Ok(None), _=>Err("INVALID_INPUT".into()) } } break } cursor=obj.prototype; } let obj=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; let fresh=obj.iterator_symbol.is_none(); if fresh && (obj.properties.len()>=1000000 || self.key_units+1>1000000) { return Err("RESOURCE_LIMIT".into()) } self.log(vec!["js_iterator_symbol_set".into(),id.to_string()]); if fresh { self.key_units+=1 } self.js_objects.get_mut(&id).unwrap().iterator_symbol=Some(JSProperty::Data(value)); Ok(None) }',
           ' fn js_object_delete_iterator_symbol(&mut self,id:usize)->Result<bool,String> { let wrapper=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; if wrapper.boxed.is_some() || wrapper.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let obj=self.js_objects.get_mut(&id).ok_or("INVALID_INPUT")?; if let Some(old)=obj.iterator_symbol.take() { self.key_units-=1; self.js_accessor_units-=old.units() }; self.log(vec!["js_iterator_symbol_delete".into(),id.to_string()]); Ok(true) }',
           ' fn js_object_define_iterator_symbol(&mut self,id:usize,value:Rc<Dynamic>)->Result<(),String> { let wrapper=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; if wrapper.boxed.is_some() || wrapper.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let obj=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; let old=obj.iterator_symbol.clone(); if old.is_none() && (obj.properties.len()>=1000000 || self.key_units+1>1000000) { return Err("RESOURCE_LIMIT".into()) } self.log(vec!["js_iterator_symbol_define".into(),id.to_string()]); if old.is_none() { self.key_units+=1 } else { self.js_accessor_units-=old.as_ref().unwrap().units() }; self.js_objects.get_mut(&id).unwrap().iterator_symbol=Some(JSProperty::Data(value)); Ok(()) }',
           ' fn js_object_define_callable_iterator_accessor(&mut self,id:usize,get:Option<JSGetter>,set:Option<JSSetter>)->Result<(),String> { let wrapper=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; if wrapper.boxed.is_some() || wrapper.intrinsic.is_some() { return Err("UNSUPPORTED_FEATURE".into()) } let obj=self.js_objects.get(&id).ok_or("INVALID_INPUT")?; let old=obj.iterator_symbol.clone(); let fresh=old.is_none(); if fresh && (obj.properties.len()>=1000000 || self.key_units+1>1000000) { return Err("RESOURCE_LIMIT".into()) } let (mut getter,mut setter)=match &old { Some(JSProperty::Accessor{getter,setter})=>(getter.clone(),setter.clone()), _=>(None,None) }; if get.is_some() { getter=get } else { setter=set }; let next=JSProperty::Accessor{getter,setter}; let units=self.js_accessor_units-old.as_ref().map_or(0,|x|x.units())+next.units(); if units>1000000 { return Err("RESOURCE_LIMIT".into()) } self.log(vec!["js_iterator_symbol_accessor".into(),id.to_string()]); if fresh { self.key_units+=1 } self.js_accessor_units=units; self.js_objects.get_mut(&id).unwrap().iterator_symbol=Some(next); Ok(()) }',
           ' fn js_require_object(&self,v:&Rc<Dynamic>)->Result<usize,String> { if self.js_kind(v)?!="jsobject" { return Err("javascript.TypeError".into()) } if let Value::JSObject(id)=&v.value { Ok(*id) } else { Err("INVALID_INPUT".into()) } }',
           ' fn js_user_iterator_new(&mut self,receiver:usize,next:Rc<dyn Fn(usize)->Result<Rc<Dynamic>,String>>,close:Option<Rc<dyn Fn(usize)->Result<Rc<Dynamic>,String>>>,captures:usize)->Result<usize,String> { if !self.js_objects.contains_key(&receiver) { return Err("INVALID_INPUT".into()) } if self.sequence>=10000 || self.js_iterator_units+1+captures>1000000 { return Err("RESOURCE_LIMIT".into()) } self.sequence+=1; let id=self.sequence; self.js_iterators.insert(id,JSIter{receiver,next:Some(next),close,..Default::default()}); self.js_iterator_units+=1+captures; self.log(vec!["js_user_iterator".into(),receiver.to_string()]); Ok(id) }',
           ' fn js_iterator_step(&mut self,id:usize)->Result<JSIteratorStep,String> { if !self.js_iterators.contains_key(&id) { return Err("INVALID_INPUT".into()) } self.log(vec!["js_iterator_next".into(),id.to_string()]); let it=self.js_iterators.get_mut(&id).unwrap(); if it.done { return Ok(JSIteratorStep::Value(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsundefined')))+',value:Value::JSUndefined}))) } if let Some(f)=&it.next { return Ok(JSIteratorStep::Call(f.clone(),it.receiver)) } if it.index>=it.keys.len() { it.done=true; return Ok(JSIteratorStep::Value(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsundefined')))+',value:Value::JSUndefined}))) } let key=it.keys[it.index].clone(); it.index+=1; Ok(JSIteratorStep::Value(Rc::new(Dynamic{tag:'+rust_string(repr(Type('text')))+',value:Value::Text(Some(Rc::new(key)))}))) }',
           ' fn js_iterator_done(&mut self,id:usize)->Result<bool,String> { Ok(self.js_iterators.get(&id).ok_or("INVALID_INPUT")?.done) }',
           ' fn js_iterator_prepare_close(&mut self,id:usize)->Result<Option<(Rc<dyn Fn(usize)->Result<Rc<Dynamic>,String>>,usize)>,String> { if !self.js_iterators.contains_key(&id) { return Err("INVALID_INPUT".into()) } self.log(vec!["js_iterator_close".into(),id.to_string()]); let it=self.js_iterators.get_mut(&id).unwrap(); let was_done=it.done; it.done=true; if !was_done { if let Some(f)=&it.close { return Ok(Some((f.clone(),it.receiver))) } } it.done=true; Ok(None) }',
           ' fn owned_fields(&self,kind:&str)->Result<Vec<String>,String> { '+''.join('if kind=='+rust_string(cid)+' { return Ok(vec!['+', '.join(rust_string(name) for name,t in fields.items() if t.kind=='ref')+']) } ' for cid,fields in classes.items() if all(t.kind in ('bool','i32','i64') or t.kind=='ref' and not t.nullable for t in fields.values()))+'Err("UNSUPPORTED_OWNED_LAYOUT".into()) }',
           ' fn claim_owned(&mut self,roots:Vec<Option<Rc<RefCell<Obj>>>>)->Result<(),String> { let mut plans=std::collections::HashMap::new(); let mut owners=std::collections::HashMap::new(); let mut edges:std::collections::HashMap<usize,std::collections::HashSet<String>>=std::collections::HashMap::new(); for root in roots.into_iter().flatten() { let root_id=root.borrow().id; if plans.contains_key(&root_id) { continue } let mut pending=vec![root]; let mut nodes=std::collections::HashSet::new(); while let Some(obj)=pending.pop() { if !self.objects.iter().any(|x| Rc::ptr_eq(x,&obj)) { return Err("INVALID_INPUT".into()) } let o=obj.borrow(); if o.address_dead { return Err("c.UndefinedBehavior".into()) } if !nodes.insert(o.id) { return Err("ALIASED_SUBOBJECT".into()) } if let Some(owner)=self.owned_roots.get(&o.id).or_else(|| owners.get(&o.id)) { if *owner!=root_id { return Err("SUBOBJECT_ALREADY_OWNED".into()) } } owners.insert(o.id,root_id); for field in self.owned_fields(&o.kind)? { let child=match o.fields.get(&field) { Some(Value::Ref(Some(x)))=>x.clone(), _=>return Err("INVALID_INPUT".into()) }; edges.entry(o.id).or_default().insert(field); pending.push(child); } } if let Some(old)=self.owned_graphs.get(&root_id) { if old!=&nodes { return Err("OWNED_GRAPH_CHANGED".into()) } } plans.insert(root_id,nodes); } self.owned_roots.extend(owners); self.owned_graphs.extend(plans); for (id,fields) in edges { self.owned_edges.entry(id).or_default().extend(fields); } Ok(()) }',
           ' fn log(&mut self,parts:Vec<String>) { if self.events.len()>=100000 { panic!("RESOURCE_LIMIT") } self.events.push(parts) }',
           ' fn object_class(&self,o:&Option<Rc<RefCell<Obj>>>)->Result<String,String> { let o=o.as_ref().ok_or("java.lang.NullPointerException")?; let kind=o.borrow().kind.clone(); Ok(kind) }',
           ' fn allocate(&mut self,kind:String,fields:Vec<(String,Value)>) -> Result<Option<Rc<RefCell<Obj>>>,String> { if self.sequence>=10000 { panic!("RESOURCE_LIMIT") } self.sequence+=1; let id=self.sequence; let o=Rc::new(RefCell::new(Obj{id,kind:kind.clone(),fields:fields.into_iter().collect(),address_dead:false,address_epoch:0})); self.objects.push(o.clone()); self.log(vec!["allocate".into(),id.to_string(),kind]); Ok(Some(o)) }',
           ' fn load(&mut self,o:&Option<Rc<RefCell<Obj>>>,field:String)->Result<Value,String> { let o=o.as_ref().ok_or_else(|| "java.lang.NullPointerException".to_string())?; let o=o.borrow(); if self.owned_roots.contains_key(&o.id) && o.address_dead { return Err("c.UndefinedBehavior".into()) } let result=o.fields.get(&field).expect("INVALID_PROGRAM").clone(); self.log(vec!["load".into(),o.id.to_string(),field]); Ok(result) }',
           ' fn store(&mut self,o:&Option<Rc<RefCell<Obj>>>,field:String,value:Value)->Result<(),String> { let o=o.as_ref().ok_or_else(|| "java.lang.NullPointerException".to_string())?; let mut o=o.borrow_mut(); if self.owned_roots.contains_key(&o.id) && o.address_dead { return Err("c.UndefinedBehavior".into()) } if self.owned_edges.get(&o.id).map_or(false,|x| x.contains(&field)) { match (o.fields.get(&field),&value) { (Some(Value::Ref(Some(a))),Value::Ref(Some(b))) if Rc::ptr_eq(a,b)=>(), _=>return Err("OWNED_SUBOBJECT_REBIND".into()) } } self.log(vec!["store".into(),o.id.to_string(),field.clone()]); o.fields.insert(field,value); Ok(()) }',
           ' fn dict_new(&mut self,kind:String)->Result<Option<Rc<RefCell<Dict>>>,String> { if self.sequence>=10000 { panic!("RESOURCE_LIMIT") } self.sequence+=1; let d=Rc::new(RefCell::new(Dict{id:self.sequence,kind,values:std::collections::HashMap::new(),order:Vec::new()})); self.dictionaries.push(d.clone()); self.log(vec!["dict_new".into(),self.sequence.to_string()]); Ok(Some(d)) }',
           ' fn dict_length(&mut self,d:&Option<Rc<RefCell<Dict>>>)->Result<i32,String> { let d=d.as_ref().ok_or("java.lang.NullPointerException")?.borrow(); self.log(vec!["dict_length".into(),d.id.to_string()]); Ok(d.values.len() as i32) }',
           ' fn dict_key_at(&mut self,d:&Option<Rc<RefCell<Dict>>>,i:i32)->Result<Option<Rc<Vec<i32>>>,String> { let d=d.as_ref().ok_or("java.lang.NullPointerException")?.borrow(); if i<0 || i as usize>=d.order.len() { return Err("python.IndexError".into()) } self.log(vec!["dict_key_at".into(),d.id.to_string(),i.to_string()]); Ok(Some(Rc::new(d.order[i as usize].clone()))) }',
           ' fn dict_contains(&mut self,d:&Option<Rc<RefCell<Dict>>>,k:&Option<Rc<Vec<i32>>>)->Result<bool,String> { let d=d.as_ref().ok_or("java.lang.NullPointerException")?.borrow(); let k=k.as_ref().ok_or("INVALID_PROGRAM")?; self.log(vec!["dict_contains".into(),d.id.to_string()]); Ok(d.values.contains_key(k.as_ref())) }',
           ' fn dict_get(&mut self,d:&Option<Rc<RefCell<Dict>>>,k:&Option<Rc<Vec<i32>>>)->Result<Value,String> { let d=d.as_ref().ok_or("java.lang.NullPointerException")?.borrow(); let k=k.as_ref().ok_or("INVALID_PROGRAM")?; let v=d.values.get(k.as_ref()).cloned().ok_or("python.KeyError")?; self.log(vec!["dict_get".into(),d.id.to_string()]); Ok(v) }',
           ' fn dict_set(&mut self,d:&Option<Rc<RefCell<Dict>>>,k:&Option<Rc<Vec<i32>>>,v:Value)->Result<(),String> { let mut d=d.as_ref().ok_or("java.lang.NullPointerException")?.borrow_mut(); let k=k.as_ref().ok_or("INVALID_PROGRAM")?; let fresh=!d.values.contains_key(k.as_ref()); if fresh && (self.elements>=1000000 || self.key_units+k.len()>1000000) { panic!("RESOURCE_LIMIT") } self.log(vec!["dict_set".into(),d.id.to_string()]); d.values.insert(k.as_ref().clone(),v); if fresh { self.elements+=1; self.key_units+=k.len(); d.order.push(k.as_ref().clone()) } Ok(()) }',
           ' fn dict_delete(&mut self,d:&Option<Rc<RefCell<Dict>>>,k:&Option<Rc<Vec<i32>>>)->Result<(),String> { let mut d=d.as_ref().ok_or("java.lang.NullPointerException")?.borrow_mut(); let k=k.as_ref().ok_or("INVALID_PROGRAM")?; if !d.values.contains_key(k.as_ref()) { return Err("python.KeyError".into()) } self.log(vec!["dict_delete".into(),d.id.to_string()]); d.values.remove(k.as_ref()); d.order.retain(|x| x!=k.as_ref()); self.elements-=1; self.key_units-=k.len(); Ok(()) }',
           ' fn array_new(&mut self,kind:String,n:i32)->Result<Option<Rc<RefCell<Arr>>>,String> { if n<0 { return Err("java.lang.NegativeArraySizeException".into()) } let n=n as usize; if n>1000000 || self.elements+n>1000000 || self.sequence>=10000 { panic!("RESOURCE_LIMIT") } let value=match kind.as_str() { "bool"=>Value::Bool(false), "i32"=>Value::I32(0), "i64"=>Value::I64(0), "f64"=>Value::F64(0), "text"=>Value::Text(None), "unicode"=>Value::Unicode(None), "ref"=>Value::Ref(None), "array"=>Value::Array(None), "dict"=>Value::Dict(None), "address"=>Value::Address(None), "dynamic"=>Value::Dynamic(Rc::new(Dynamic{tag:'+rust_string(repr(Type('bool')))+',value:Value::Bool(false)})), _=>panic!("INVALID_PROGRAM") }; self.sequence+=1; self.elements+=n; let id=self.sequence; let a=Rc::new(RefCell::new(Arr{id,kind,values:vec![value;n],address_dead:false,address_epoch:0})); self.arrays.push(a.clone()); self.log(vec!["array_new".into(),id.to_string(),n.to_string()]); Ok(Some(a)) }',
           ' fn array_length(&mut self,a:&Option<Rc<RefCell<Arr>>>)->Result<i32,String> { let a=a.as_ref().ok_or_else(|| "java.lang.NullPointerException".to_string())?; let a=a.borrow(); self.log(vec!["array_length".into(),a.id.to_string()]); Ok(a.values.len() as i32) }',
           ' fn array_load(&mut self,a:&Option<Rc<RefCell<Arr>>>,i:i32)->Result<Value,String> { let a=a.as_ref().ok_or_else(|| "java.lang.NullPointerException".to_string())?; let a=a.borrow(); if i<0 || i as usize>=a.values.len() { return Err("java.lang.ArrayIndexOutOfBoundsException".into()) } self.log(vec!["array_load".into(),a.id.to_string(),i.to_string()]); Ok(a.values[i as usize].clone()) }',
           ' fn address_mint(&mut self,base:AddrBase,offset:i64,epoch:usize,kind:String)->Result<Option<Rc<Addr>>,String> { if self.addresses.len()>=10000 { panic!("RESOURCE_LIMIT") }; let p=Rc::new(Addr{base,offset,epoch,kind}); self.addresses.push(p.clone()); Ok(Some(p)) }',
           ' fn address_check(&self,p:&Option<Rc<Addr>>)->Result<i64,String> { let p=p.as_ref().ok_or_else(|| "c.UndefinedBehavior".to_string())?; if !self.addresses.iter().any(|a| Rc::ptr_eq(a,p)) { panic!("foreign address") }; let (dead,epoch,n)=match &p.base { AddrBase::Array(a)=>{ let a=a.borrow(); (a.address_dead,a.address_epoch,a.values.len() as i64) }, AddrBase::Field(o,_)=>{ let o=o.borrow(); (o.address_dead,o.address_epoch,1) } }; if dead || epoch!=p.epoch || p.offset<0 || p.offset>n { return Err("c.UndefinedBehavior".into()) }; Ok(n) }',
           ' fn address_array(&mut self,a:&Option<Rc<RefCell<Arr>>>,i:i64)->Result<Option<Rc<Addr>>,String> { let a=a.as_ref().ok_or_else(|| "c.UndefinedBehavior".to_string())?; if !self.arrays.iter().any(|x| Rc::ptr_eq(x,a)) { panic!("foreign array") }; let (dead,epoch,n,kind)={ let x=a.borrow(); (x.address_dead,x.address_epoch,x.values.len() as i64,x.kind.clone()) }; if dead || i<0 || i>n { return Err("c.UndefinedBehavior".into()) }; self.address_mint(AddrBase::Array(a.clone()),i,epoch,kind) }',
           ' fn address_is(&self,p:&Rc<Addr>,kind:&str)->bool { self.addresses.iter().any(|a| Rc::ptr_eq(a,p)) && p.kind==kind }',
           ' fn address_field_kind(&self,nominal:&str,field:&str)->Result<String,String> { '+''.join('if nominal=='+rust_string(cid)+' && field=='+rust_string(name)+' { return Ok('+rust_string(t.kind)+') }; ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'Err("INVALID_INPUT".into()) }',
           ' fn address_field(&mut self,o:&Option<Rc<RefCell<Obj>>>,field:String)->Result<Option<Rc<Addr>>,String> { let o=o.as_ref().ok_or_else(|| "c.UndefinedBehavior".to_string())?; if !self.objects.iter().any(|x| Rc::ptr_eq(x,o)) { panic!("foreign object") }; let (dead,epoch,exists,nominal)={ let x=o.borrow(); (x.address_dead,x.address_epoch,x.fields.contains_key(&field),x.kind.clone()) }; if !exists { panic!("invalid field") }; if dead { return Err("c.UndefinedBehavior".into()) }; let kind=self.address_field_kind(&nominal,&field)?; self.address_mint(AddrBase::Field(o.clone(),field),0,epoch,kind) }',
           ' fn address_add(&mut self,p:&Option<Rc<Addr>>,d:i64)->Result<Option<Rc<Addr>>,String> { let n=self.address_check(p)?; let p=p.as_ref().unwrap(); if d < -p.offset || d > n-p.offset { return Err("c.UndefinedBehavior".into()) }; self.address_mint(p.base.clone(),p.offset+d,p.epoch,p.kind.clone()) }',
           ' fn address_load(&mut self,p:&Option<Rc<Addr>>)->Result<Value,String> { let n=self.address_check(p)?; let p=p.as_ref().unwrap(); if p.offset==n { return Err("c.UndefinedBehavior".into()) }; match &p.base { AddrBase::Array(a)=>self.array_load(&Some(a.clone()),p.offset as i32), AddrBase::Field(o,f)=>self.load(&Some(o.clone()),f.clone()) } }',
           ' fn address_store(&mut self,p:&Option<Rc<Addr>>,v:Value)->Result<(),String> { let n=self.address_check(p)?; let p=p.as_ref().unwrap(); if p.offset==n { return Err("c.UndefinedBehavior".into()) }; match &p.base { AddrBase::Array(a)=>self.array_store(&Some(a.clone()),p.offset as i32,v), AddrBase::Field(o,f)=>self.store(&Some(o.clone()),f.clone(),v) } }',
           ' fn address_pair(&self,a:&Option<Rc<Addr>>,b:&Option<Rc<Addr>>)->Result<(),String> { self.address_check(a)?; self.address_check(b)?; let a=a.as_ref().unwrap(); let b=b.as_ref().unwrap(); let same=match (&a.base,&b.base) { (AddrBase::Array(x),AddrBase::Array(y))=>Rc::ptr_eq(x,y), (AddrBase::Field(x,f),AddrBase::Field(y,g))=>Rc::ptr_eq(x,y) && f==g, _=>false }; if !same { return Err("c.UnsupportedPointerComparison".into()) }; Ok(()) }',
           ' fn address_equal(&self,a:&Option<Rc<Addr>>,b:&Option<Rc<Addr>>)->Result<bool,String> { if a.is_none() || b.is_none() { return Ok(a.is_none() && b.is_none()) }; self.address_pair(a,b)?; Ok(a.as_ref().unwrap().offset==b.as_ref().unwrap().offset) }',
           ' fn address_less(&self,a:&Option<Rc<Addr>>,b:&Option<Rc<Addr>>)->Result<bool,String> { self.address_pair(a,b)?; Ok(a.as_ref().unwrap().offset<b.as_ref().unwrap().offset) }',
           ' fn address_diff(&self,a:&Option<Rc<Addr>>,b:&Option<Rc<Addr>>)->Result<i64,String> { self.address_pair(a,b)?; Ok(a.as_ref().unwrap().offset-b.as_ref().unwrap().offset) }',
           ' fn address_invalidate_array(&mut self,a:&Option<Rc<RefCell<Arr>>>)->Result<(),String> { let a=a.as_ref().expect("invalid address base"); if !self.arrays.iter().any(|x| Rc::ptr_eq(x,a)) { panic!("foreign array") }; a.borrow_mut().address_dead=true; Ok(()) }',
           ' fn address_invalidate_object(&mut self,o:&Option<Rc<RefCell<Obj>>>)->Result<(),String> { let o=o.as_ref().expect("invalid address base"); if !self.objects.iter().any(|x| Rc::ptr_eq(x,o)) { panic!("foreign object") }; let id=o.borrow().id; if let Some(root)=self.owned_roots.get(&id) { if *root!=id { return Err("OWNED_SUBOBJECT_INVALIDATION".into()) } let graph=&self.owned_graphs[&id]; for obj in &self.objects { let mut obj=obj.borrow_mut(); if graph.contains(&obj.id) { obj.address_dead=true } } } else { o.borrow_mut().address_dead=true } Ok(()) }',
           ' fn array_append(&mut self,a:&Option<Rc<RefCell<Arr>>>,value:Value)->Result<(),String> { let a=a.as_ref().ok_or_else(|| "java.lang.NullPointerException".to_string())?; let mut a=a.borrow_mut(); if a.values.len()>=1000000 || self.elements>=1000000 { panic!("RESOURCE_LIMIT") } self.log(vec!["array_append".into(),a.id.to_string(),a.values.len().to_string()]); a.values.push(value); self.elements+=1; a.address_epoch+=1; Ok(()) }',
           ' fn array_pop(&mut self,a:&Option<Rc<RefCell<Arr>>>)->Result<(),String> { let a=a.as_ref().ok_or_else(|| "java.lang.NullPointerException".to_string())?; let mut a=a.borrow_mut(); if a.values.is_empty() { return Err("java.lang.ArrayIndexOutOfBoundsException".into()) } self.log(vec!["array_pop".into(),a.id.to_string(),(a.values.len()-1).to_string()]); a.values.pop(); self.elements-=1; a.address_epoch+=1; Ok(()) }',
           ' fn array_store(&mut self,a:&Option<Rc<RefCell<Arr>>>,i:i32,value:Value)->Result<(),String> { let a=a.as_ref().ok_or_else(|| "java.lang.NullPointerException".to_string())?; let mut a=a.borrow_mut(); if i<0 || i as usize>=a.values.len() { return Err("java.lang.ArrayIndexOutOfBoundsException".into()) } self.log(vec!["array_store".into(),a.id.to_string(),i.to_string()]); a.values[i as usize]=value; Ok(()) }',
           '}',
           'fn _ref_equal(a:&Option<Rc<RefCell<Obj>>>,b:&Option<Rc<RefCell<Obj>>>)->bool { match (a,b) { (None,None)=>true, (Some(a),Some(b))=>Rc::ptr_eq(a,b), _=>false } }',
           'fn _arr_equal(a:&Option<Rc<RefCell<Arr>>>,b:&Option<Rc<RefCell<Arr>>>)->bool { match (a,b) { (None,None)=>true, (Some(a),Some(b))=>Rc::ptr_eq(a,b), _=>false } }',
           'fn _dict_equal(a:&Option<Rc<RefCell<Dict>>>,b:&Option<Rc<RefCell<Dict>>>)->bool { match (a,b) { (None,None)=>true, (Some(a),Some(b))=>Rc::ptr_eq(a,b), _=>false } }',
           'fn _matches(mut thrown:&str,caught:&str)->bool { loop { if thrown==caught { return true } thrown=match thrown { "javascript.TypeError" => "javascript.Error", "java.lang.ArithmeticException" | "java.lang.NullPointerException" | "java.lang.NegativeArraySizeException" => "java.lang.RuntimeException", "java.lang.ArrayIndexOutOfBoundsException" | "java.lang.StringIndexOutOfBoundsException" => "java.lang.IndexOutOfBoundsException", "java.lang.IndexOutOfBoundsException" => "java.lang.RuntimeException", "java.lang.RuntimeException" => "java.lang.Exception", "java.lang.Exception" => "java.lang.Throwable", _ => return false }; } }',
           'fn _text(s:&Option<std::rc::Rc<Vec<u16>>>) -> Result<&std::rc::Rc<Vec<u16>>,String> { s.as_ref().ok_or_else(|| "java.lang.NullPointerException".into()) }',
           'fn _concat(a:&Option<std::rc::Rc<Vec<u16>>>,b:&Option<std::rc::Rc<Vec<u16>>>) -> Result<Option<std::rc::Rc<Vec<u16>>>,String> { let (a,b)=(_text(a)?,_text(b)?); if a.len()+b.len()>1000000 { panic!("RESOURCE_LIMIT") } let mut r=(**a).clone(); r.extend(b.iter()); Ok(Some(std::rc::Rc::new(r))) }',
           'fn _char_at(s:&Option<std::rc::Rc<Vec<u16>>>,i:i32) -> Result<i32,String> { let s=_text(s)?; if i<0 || i as usize>=s.len() { return Err("java.lang.StringIndexOutOfBoundsException".into()) } Ok(s[i as usize] as i32) }',
           'fn _width(s:&[u16],i:usize)->usize { if (0xd800..=0xdbff).contains(&s[i]) && i+1<s.len() && (0xdc00..=0xdfff).contains(&s[i+1]) { 2 } else { 1 } }',
           'fn _code_point_length(s:&Option<std::rc::Rc<Vec<u16>>>) -> Result<i32,String> { let s=_text(s)?; let (mut i,mut n)=(0,0); while i<s.len() { i+=_width(s,i); n+=1 } Ok(n) }',
           'fn _code_point_at(s:&Option<std::rc::Rc<Vec<u16>>>,index:i32) -> Result<Option<std::rc::Rc<Vec<u16>>>,String> { let s=_text(s)?; if index<0 { return Err("java.lang.StringIndexOutOfBoundsException".into()) } let (mut i,mut n)=(0,0); while i<s.len() { let w=_width(s,i); if n==index { return Ok(Some(std::rc::Rc::new(s[i..i+w].to_vec()))) } i+=w; n+=1 } Err("java.lang.StringIndexOutOfBoundsException".into()) }',
           'fn _unicode_concat(a:&Option<std::rc::Rc<Vec<i32>>>,b:&Option<std::rc::Rc<Vec<i32>>>) -> Result<Option<std::rc::Rc<Vec<i32>>>,String> { let (a,b)=(a.as_ref().unwrap(),b.as_ref().unwrap()); if a.len()+b.len()>1000000 { panic!("RESOURCE_LIMIT") } let mut r=(**a).clone(); r.extend(b.iter()); Ok(Some(std::rc::Rc::new(r))) }',
           'fn _unicode_at(s:&Option<std::rc::Rc<Vec<i32>>>,i:i32) -> Result<Option<std::rc::Rc<Vec<i32>>>,String> { let s=s.as_ref().unwrap(); let mut n=i as i64; if n<0 { n+=s.len() as i64 } if n<0 || n>=s.len() as i64 { return Err("python.IndexError".into()) } Ok(Some(std::rc::Rc::new(vec![s[n as usize]]))) }',
           'fn _div32(a:i32,b:i32)->Result<i32,String> { if b==0 { return Err("java.lang.ArithmeticException".into()); } Ok(a.wrapping_div(b)) }',
           'fn _div64(a:i64,b:i64)->Result<i64,String> { if b==0 { return Err("java.lang.ArithmeticException".into()); } Ok(a.wrapping_div(b)) }']
    if has_bigint:
        lines=[line.replace('I64(i64), F64(u64), Text(', 'I64(i64), F64(u64), Bigint(num_bigint::BigInt), Text(').replace('"i64"=>Value::I64(0), "f64"=>Value::F64(0),', '"i64"=>Value::I64(0), "f64"=>Value::F64(0), "bigint"=>Value::Bigint(num_bigint::BigInt::from(0)),') for line in lines]
        lines.extend(['fn _big(x:num_bigint::BigInt)->num_bigint::BigInt { if x.to_string().trim_start_matches(char::from(45)).len()>4096 { panic!("RESOURCE_LIMIT") } x }',
          'fn _big_div(a:&num_bigint::BigInt,b:&num_bigint::BigInt,kind:String)->Result<num_bigint::BigInt,String> { let zero=num_bigint::BigInt::from(0); if b==&zero { return Err("python.ZeroDivisionError".into()) }; let mut q=a/b; let mut r=a%b; if r!=zero && ((a<&zero)!=(b<&zero)) { q-=1; r+=b; } Ok(_big(if kind=="floorDiv" {q} else {r})) }',
          'fn _big_index(i:&num_bigint::BigInt)->Result<i32,String> { if i<&num_bigint::BigInt::from(i32::MIN) || i>&num_bigint::BigInt::from(i32::MAX) { return Err("python.IndexError".into()) }; i.to_string().parse::<i32>().map_err(|_|"python.IndexError".into()) }',
          'fn _unicode_at_big(s:&Option<Rc<Vec<i32>>>,i:&num_bigint::BigInt)->Result<Option<Rc<Vec<i32>>>,String> { if i<&num_bigint::BigInt::from(i32::MIN) || i>&num_bigint::BigInt::from(i32::MAX) { return Err("python.IndexError".into()) }; let n=i.to_string().parse::<i32>().map_err(|_|"python.IndexError".to_string())?; _unicode_at(s,n) }'])
    lines.extend(['fn _f64_op(a:u64,b:u64,k:String)->Result<u64,String> { let x=f64::from_bits(a); let y=f64::from_bits(b); if k=="f64Div" && y==0.0 { return Err("python.ZeroDivisionError".into()) }; let z=match k.as_str() { "f64Add"=>x+y, "f64Sub"=>x-y, "f64Mul"=>x*y, "f64Div"=>x/y, _=>panic!("INVALID_PROGRAM") }; Ok(z.to_bits()) }', 'fn _f64_compare(a:u64,b:u64,k:String)->Result<bool,String> { let x=f64::from_bits(a); let y=f64::from_bits(b); Ok(match k.as_str() { "f64Eq"=>x==y, "f64Lt"=>x<y, "f64Le"=>x<=y, "f64Gt"=>x>y, "f64Ge"=>x>=y, _=>panic!("INVALID_PROGRAM") }) }'])
    value_kinds=[('f64','F64'),('bool','Bool'),('i32','I32'),('i64','I64'),('text','Text'),('unicode','Unicode'),('bytes','Bytes'),('ref','Ref'),('array','Array'),('dict','Dict'),('address','Address'),('dynamic','Dynamic'),('exception','Exception'),('jsobject','JSObject'),('jsiterator','JSIterator')]
    if has_bigint: value_kinds.append(('bigint','Bigint'))
    for kind, variant in value_kinds:
        lines.append('fn _as_'+kind+'(v:Value)->'+names[kind]+' { if let Value::'+variant+'(x)=v { x } else { panic!("INVALID_PROGRAM") } }')
    if effect_manifest is not None:
        lines.insert(0,'use sha2::Digest;')
        lines.append('fn _effect(heap:&Rc<RefCell<Heap>>,symbol:String,args:Vec<Value>,kind:String)->Result<Value,String> { let adapter=heap.borrow().effects.get(&symbol).cloned().ok_or("INVALID_EFFECT_BINDING")?; let value=adapter(args)?; match (&value,kind.as_str()) { (Value::Bool(_),"bool") | (Value::I32(_),"i32") | (Value::I64(_),"i64") => Ok(value), (Value::Bytes(Some(b)),"bytes") if b.len()<=1000000 && b.iter().all(|v| *v>=0 && *v<=255) => Ok(value), _=>Err("INVALID_EFFECT_RESULT".into()) } }')
        lines.append('fn _bind_effects(artifacts:std::collections::HashMap<String,Vec<u8>>,adapters:std::collections::HashMap<String,Rc<dyn Fn(Vec<Value>)->Result<Value,String>>>,permissions:std::collections::HashSet<String>)->Result<std::collections::HashMap<String,Rc<dyn Fn(Vec<Value>)->Result<Value,String>>>,String> { if artifacts.len()!='+str(len(effect_manifest['effects']))+' || adapters.len()!='+str(len(effect_manifest['effects']))+' { return Err("INVALID_EFFECT_BINDING".into()) }; let mut out=std::collections::HashMap::new();')
        for effect in effect_manifest['effects']:
            symbol=rust_string(effect['symbol']);permission=rust_string(effect['permission']);digest=rust_string(effect['artifactSha256'])
            lines.append('    { let symbol='+symbol+'; if !permissions.contains(&'+permission+') { return Err("INVALID_EFFECT_BINDING".into()) }; let bytes=artifacts.get(&symbol).ok_or("INVALID_EFFECT_BINDING")?; if format!("{:x}",sha2::Sha256::digest(bytes))!='+digest+' { return Err("INVALID_EFFECT_BINDING".into()) }; let adapter=adapters.get(&symbol).cloned().ok_or("INVALID_EFFECT_BINDING")?; out.insert(symbol,adapter); }')
        lines.extend(['    Ok(out)','}'])
    if global_manifest is not None:
        import hashlib
        contract=hashlib.sha256(canonical(global_manifest)).hexdigest()
        lines.extend(['pub struct ArrayHandle { owner:Rc<RefCell<Heap>>, value:Rc<RefCell<Arr>> }', 'pub struct AddressHandle { owner:Rc<RefCell<Heap>>, value:Rc<Addr> }', 'pub struct DictionaryHandle { owner:Rc<RefCell<Heap>>, value:Rc<RefCell<Dict>> }', 'pub struct ObjectHandle { owner:Rc<RefCell<Heap>>, value:Rc<RefCell<Obj>> }', 'pub struct Project { heap:Rc<RefCell<Heap>>, contract:String }', 'fn _global_check(heap:Option<&Heap>,name:&str,value:&Value)->bool { match (name,value) {'])
        for declaration in global_manifest['globals']:
            raw=declaration['name'].encode('utf-8');name='String::from_utf8(vec!['+', '.join(str(x) for x in raw)+']).unwrap()';t=declaration['type'];kind=t['kind'];nullable=t.get('nullable',False)
            if kind=='dynamic':
                tags={k:rust_string(repr(Type(k))) for k in ('jsnull','jsundefined','bool','i32','i64','f64','text','jsobject','jsfunction')}
                check='matches!(value,Value::Dynamic(d) if match &d.value { Value::JSNull=>d.tag=='+tags['jsnull']+', Value::JSUndefined=>d.tag=='+tags['jsundefined']+', Value::Bool(_)=>d.tag=='+tags['bool']+', Value::I32(_)=>d.tag=='+tags['i32']+', Value::I64(_)=>d.tag=='+tags['i64']+', Value::F64(_)=>d.tag=='+tags['f64']+', Value::Text(Some(x))=>d.tag=='+tags['text']+' && x.len()<=1000000, Value::JSObject(id)=>d.tag=='+tags['jsobject']+' && heap.map_or(false,|h|h.js_objects.contains_key(id)), Value::JSUserFunction(id)=>d.tag=='+tags['jsfunction']+' && heap.map_or(false,|h|h.js_user_functions.contains_key(id)), _=>false })'
                if declaration.get('constraint')=='js-object-or-nullish': check='matches!(value,Value::Dynamic(d) if match &d.value { Value::JSNull=>d.tag=='+tags['jsnull']+', Value::JSUndefined=>d.tag=='+tags['jsundefined']+', Value::JSObject(id)=>d.tag=='+tags['jsobject']+' && heap.map_or(false,|h|h.js_objects.contains_key(id)), _=>false })'
            elif kind=='bigint': check='matches!(value,Value::Bigint(x) if x.to_string().trim_start_matches(\"-\").len()<=4096)'
            elif kind in ('bool','i32','i64','f64'): pattern={'bool':'Bool','i32':'I32','i64':'I64','f64':'F64'}[kind];check='matches!(value,Value::'+pattern+'(_))'
            elif kind=='bytes': check='matches!(value,Value::Bytes(Some(x)) if x.len()<=1000000 && x.iter().all(|v| *v>=0 && *v<=255))'
            elif kind=='unicode': check='matches!(value,Value::Unicode(Some(x)) if x.len()<=1000000 && x.iter().all(|v| *v>=0 && *v<=1114111))'+(' || matches!(value,Value::Unicode(None))' if nullable else '')
            else: check='matches!(value,Value::Text(Some(x)) if x.len()<=1000000)'+(' || matches!(value,Value::Text(None))' if nullable else '')
            lines.append('  (n,v) if n=='+name+' => '+check.replace('matches!(value,','matches!(v,')+',')
        lines.extend(['  _=>false } }', 'pub fn new_project(initial:std::collections::HashMap<String,Value>)->Result<Project,String> { if initial.len()!='+str(len(global_manifest['globals']))+' { return Err("INVALID_GLOBAL".into()) };'])
        for declaration in global_manifest['globals']:
            name=rust_string(declaration['name']);lines.append('  { let name='+name+'; let value=initial.get(&name).ok_or("INVALID_GLOBAL")?; if !_global_check(None,&name,value) { return Err("INVALID_GLOBAL".into()) } }')
        lines.extend(['  let heap=Rc::new(RefCell::new(Heap::default())); heap.borrow_mut().globals=initial; Ok(Project { heap,contract:'+rust_string(contract)+' })','}',
          'fn _global_read(heap:&Rc<RefCell<Heap>>,name:String)->Result<Value,String> { let mut h=heap.borrow_mut(); let value=h.globals.get(&name).cloned().ok_or("INVALID_GLOBAL")?; h.log(vec!["global_load".into(),name]); Ok(value) }',
          'fn _global_write(heap:&Rc<RefCell<Heap>>,name:String,value:Value)->Result<(),String> { if !_global_check(Some(&heap.borrow()),&name,&value) { return Err("INVALID_GLOBAL".into()) }; let mut h=heap.borrow_mut(); h.log(vec!["global_store".into(),name.clone()]); h.globals.insert(name,value); Ok(()) }'])
    lines.append('fn _js_object_get_iterator_symbol(heap:&Rc<RefCell<Heap>>,id:usize)->Result<Rc<Dynamic>,String> { let step={ heap.borrow_mut().js_object_get_iterator_symbol(id)? }; match step { JSGetStep::Value(value)=>Ok(value), JSGetStep::Call(callback)=>callback(id) } }')
    lines.append('fn _js_object_set_iterator_symbol(heap:&Rc<RefCell<Heap>>,id:usize,value:Rc<Dynamic>)->Result<(),String> { let callback={ heap.borrow_mut().js_object_set_iterator_symbol(id,value.clone())? }; if let Some(callback)=callback { callback(id,value)?; } Ok(()) }')
    lines.append('fn _js_iterator_from_object(heap:&Rc<RefCell<Heap>>,id:usize)->Result<usize,String> { let next=_js_object_get(heap,id,&Some(Rc::new("next".encode_utf16().collect())))?; let weak_next=Rc::downgrade(heap); let weak_close=Rc::downgrade(heap); let next_fn=Rc::new(move |receiver| { let h=weak_next.upgrade().ok_or("INVALID_INPUT")?; let value=Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsobject')))+',value:Value::JSObject(receiver)}); _js_call(&h,&next,&value,vec![]) }); let close_fn=Rc::new(move |receiver| { let h=weak_close.upgrade().ok_or("INVALID_INPUT")?; let method=_js_object_get(&h,receiver,&Some(Rc::new("return".encode_utf16().collect())))?; let value=Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsobject')))+',value:Value::JSObject(receiver)}); let kind=h.borrow().js_kind(&method)?; if kind=="jsundefined" || kind=="jsnull" { Ok(value) } else { _js_call(&h,&method,&value,vec![]) } }); let result=heap.borrow_mut().js_user_iterator_new(id,next_fn,Some(close_fn),0); result }')
    lines.append('fn _js_call(heap:&Rc<RefCell<Heap>>,fn_value:&Rc<Dynamic>,receiver:&Rc<Dynamic>,args:Vec<Rc<Dynamic>>)->Result<Rc<Dynamic>,String> { let step={ heap.borrow_mut().js_prepare_call(fn_value,receiver,args)? }; match step { JSCallStep::Value(v)=>Ok(v), JSCallStep::Call(f,o,args)=>f(o,args) } }')
    lines.extend(['fn _js_iterator_next(heap:&Rc<RefCell<Heap>>,id:usize)->Result<Rc<Dynamic>,String> { let step={ heap.borrow_mut().js_iterator_step(id)? }; match step { JSIteratorStep::Value(v)=>Ok(v), JSIteratorStep::Call(f,receiver)=>{ let result=f(receiver)?; let obj=match &result.value { Value::JSObject(o) if heap.borrow().js_kind(&result)?=="jsobject"=>*o, _=>return Err("javascript.TypeError".into()) }; let done=_js_object_get(heap,obj,&Some(Rc::new("done".encode_utf16().collect())))?; if heap.borrow().js_truthy(&done)? { heap.borrow_mut().js_iterators.get_mut(&id).ok_or("INVALID_INPUT")?.done=true; return Ok(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsundefined')))+',value:Value::JSUndefined})) } _js_object_get(heap,obj,&Some(Rc::new("value".encode_utf16().collect()))) } } }', 'fn _js_iterator_close(heap:&Rc<RefCell<Heap>>,id:usize)->Result<(),String> { let callback={ heap.borrow_mut().js_iterator_prepare_close(id)? }; if let Some((f,receiver))=callback { let result=f(receiver)?; if heap.borrow().js_kind(&result)?!="jsobject" { return Err("javascript.TypeError".into()) } heap.borrow_mut().js_iterators.get_mut(&id).ok_or("INVALID_INPUT")?.done=true; } Ok(()) }'])
    lines.append('fn _js_primitive_get(heap:&Rc<RefCell<Heap>>,value:&Rc<Dynamic>,key:&Option<Rc<Vec<u16>>>)->Result<Rc<Dynamic>,String> { let kind=heap.borrow().js_kind(value)?.to_owned(); if kind=="jsobject" { if let Value::JSObject(id)=&value.value { return _js_object_get(heap,*id,key) } return Err("INVALID_INPUT".into()) } if kind=="jsnull" || kind=="jsundefined" { return Err("javascript.TypeError".into()) } let key=key.as_ref().ok_or("INVALID_INPUT")?; if ["bool","i32","f64","bigint"].contains(&kind.as_str()) && !key.is_empty() && key.len()<=7 && (key.len()==1 || key[0]!=48) && key.iter().all(|x|*x>=48 && *x<=57) { return _js_primitive_get(heap,&Rc::new(Dynamic{tag:'+rust_string(repr(Type('text')))+',value:Value::Text(Some(Rc::new(vec![])))}),&Some(key.clone())) } if kind=="text" { if let Value::Text(Some(str))=&value.value { if key.as_slice()==[108,101,110,103,116,104] { return Ok(Rc::new(Dynamic{tag:'+rust_string(repr(Type('i32')))+',value:Value::I32(str.len() as i32)})) } if !key.is_empty() && key.len()<=7 && (key.len()==1 || key[0]!=48) && key.iter().all(|x|*x>=48 && *x<=57) { let index=key.iter().fold(0usize,|n,x|n*10+(*x-48) as usize); if index<str.len() { return Ok(Rc::new(Dynamic{tag:'+rust_string(repr(Type('text')))+',value:Value::Text(Some(Rc::new(vec![str[index]])))})) }; let h=heap.borrow(); if h.js_default_prototype.map_or(true,|id| h.js_objects.get(&id).map_or(false,|o| !o.properties.contains_key(key.as_ref()))) { return Ok(Rc::new(Dynamic{tag:'+rust_string(repr(Type('jsundefined')))+',value:Value::JSUndefined})) }; if let Some(id)=h.js_default_prototype { if let Some(JSProperty::Data(v))=h.js_objects.get(&id).and_then(|o|o.properties.get(key.as_ref())) { return Ok(v.clone()) } } } } } Err("UNSUPPORTED_FEATURE".into()) }')
    lines.extend(['fn _js_object_get(heap:&Rc<RefCell<Heap>>,id:usize,key:&Option<Rc<Vec<u16>>>)->Result<Rc<Dynamic>,String> { let step={ heap.borrow_mut().js_get_depth(id,key,0)? }; match step { JSGetStep::Value(v)=>Ok(v), JSGetStep::Call(f)=>f(id) } }', 'fn _js_object_set(heap:&Rc<RefCell<Heap>>,id:usize,key:&Option<Rc<Vec<u16>>>,value:Rc<Dynamic>)->Result<(),String> { let callback={ heap.borrow_mut().js_set_depth(id,key,value.clone(),0)? }; if let Some(f)=callback { f(id,value)?; } Ok(()) }'])
    for fn in functions.values():
        scope={};params=[]
        for param in fn['params']: scope[param['id']]=param['type'];params.append(v(param['id'])+': '+typename(param['type']))
        lines.append('fn _f'+fn['id']+'(_heap: &Rc<RefCell<Heap>>'+''.join(', '+p for p in params)+') -> Result<'+typename(fn['returns'])+',String> {')
        if has_control: lines.append('    let _result: Result<'+typename(fn['returns'])+',PError> = (|| {')
        lines.extend(lower(fn['body'],scope,'        ' if has_control else '    ',required=True))
        if has_control:
            lines.append('        panic!("unreachable function end")');lines.append('    })();')
            converted='match value { Value::Unit => (), _ => panic!("invalid unit completion") }' if fn['returns'].kind=='unit' else unwrap(fn['returns'],'value')
            lines.append('    match _result { Err(PError::Return(value)) => Ok('+converted+'), other => other }')
        lines.append('}')
    args=[v(op['id'])+': '+typename(op['type']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('fn _execute(_heap: &Rc<RefCell<Heap>>'+''.join(', '+a for a in args)+') -> Result<Value,String> {')
    for op in inputs:
        kind=op['type'].kind;arg=v(op['id'])
        if kind=='bigint': lines.append('    _big('+arg+'.clone());')
        if kind in ('text','unicode','bytes'):
            if not op['type'].nullable: lines.append('    if '+arg+'.is_none() { return Err("INVALID_INPUT".into()); }')
            lines.append('    if let Some(value)=&'+arg+' {')
            lines.append('        if value.len()>1000000 { return Err("INVALID_INPUT".into()); }')
            if kind=='bytes': lines.append('        if value.iter().any(|point| *point<0 || *point>255) { return Err("INVALID_INPUT".into()); }')
            if kind=='unicode': lines.append('        if value.iter().any(|point| *point<0 || *point>1114111) { return Err("INVALID_INPUT".into()); }')
            lines.append('    }')
    if has_control: lines.append('    let _result: Result<Value,PError> = (|| {')
    lines.extend(lower(instructions,{},'        ' if has_control else '    ',top=True,required=True))
    if has_control: lines.extend(['        panic!("unreachable execution end")','    })();','    match _result { Err(PError::Return(value)) => Ok(value), other => other }'])
    lines.append('}')
    args=[v(op['id'])+': '+(('Option<&' if op['type'].nullable else '&')+('ObjectHandle' if op['type'].kind=='ref' else 'DictionaryHandle' if op['type'].kind=='dict' else 'AddressHandle' if op['type'].kind=='address' else 'ArrayHandle')+('>' if op['type'].nullable else '') if op['type'].kind in ('ref','dict','array','address') else typename(op['type'])) for op in inputs]
    values=', '.join((v(op['id'])+'.map(|h| h.value.clone())' if op['type'].nullable else 'Some('+v(op['id'])+'.value.clone())') if op['type'].kind in ('ref','dict','array','address') else v(op['id']) for op in inputs)
    if global_manifest is not None: args+=['project:&Project']
    if effect_manifest is not None: args+=['effect_artifacts:std::collections::HashMap<String,Vec<u8>>','effect_adapters:std::collections::HashMap<String,Rc<dyn Fn(Vec<Value>)->Result<Value,String>>>','effect_permissions:std::collections::HashSet<String>']
    bind=' match _bind_effects(effect_artifacts,effect_adapters,effect_permissions) { Ok(v)=>heap.borrow_mut().effects=v, Err(e)=>return Outcome { result:Err(e), events:vec![] } };' if effect_manifest is not None else ''
    heap_init=('if project.contract!='+rust_string(contract)+' { return Outcome {result:Err("INVALID_GLOBAL".into()),events:vec![]} }; let heap=project.heap.clone(); let event_start=heap.borrow().events.len();' if global_manifest is not None else 'let heap=Rc::new(RefCell::new(Heap::default()));')
    for op in inputs:
        if op['type'].kind=='ref':
            arg=v(op['id']);allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
            heap_init+=(' if let Some('+arg+')='+arg+' {' if op['type'].nullable else '')+' if !Rc::ptr_eq(&'+arg+'.owner,&heap) || !['+', '.join(rust_string(cid) for cid in allowed)+'].contains(&'+arg+'.value.borrow().kind) { return Outcome {result:Err("INVALID_INPUT".into()),events:vec![]} };'+(' }' if op['type'].nullable else '')
    for op in inputs:
        if op['type'].kind=='dict':
            arg=v(op['id']);heap_init+=(' if let Some('+arg+')='+arg+' {' if op['type'].nullable else '')+' if !Rc::ptr_eq(&'+arg+'.owner,&heap) || '+arg+'.value.borrow().kind != '+rust_string(dict_kind(op['type'].element))+' { return Outcome {result:Err("INVALID_INPUT".into()),events:vec![]} };'+(' }' if op['type'].nullable else '')
    for op in inputs:
        if op['type'].kind=='array':
            arg=v(op['id']);heap_init+=(' if let Some('+arg+')='+arg+' {' if op['type'].nullable else '')+' if !Rc::ptr_eq(&'+arg+'.owner,&heap) || '+arg+'.value.borrow().kind != '+rust_string(op['type'].element.kind)+' { return Outcome {result:Err("INVALID_INPUT".into()),events:vec![]} };'+(' }' if op['type'].nullable else '')
    for op in inputs:
        if op['type'].kind=='address':
            arg=v(op['id']);heap_init+=(' if let Some('+arg+')='+arg+' {' if op['type'].nullable else '')+' if !Rc::ptr_eq(&'+arg+'.owner,&heap) || !heap.borrow().address_is(&'+arg+'.value,&'+rust_string(op['type'].element.kind)+') { return Outcome {result:Err("INVALID_INPUT".into()),events:vec![]} };'+(' }' if op['type'].nullable else '')
    events=('heap.borrow().events[event_start..].to_vec()' if global_manifest is not None else 'heap.borrow().events.clone()')
    claim=''
    if _owned_aggregate:
        roots=[v(op['id'])+'.map(|h| h.value.clone())' for op in inputs if op['type'].kind=='ref' and op['type'].nullable]
        claim=' if let Err(e)=heap.borrow_mut().claim_owned(vec!['+', '.join(roots)+']) { return Outcome {result:Err(e),events:vec![]} };'
    graph_enter=' let previous_graph=heap.borrow_mut().callback_graph.replace('+rust_string(graph_id)+');' if global_manifest is not None else ''
    graph_exit=' heap.borrow_mut().callback_graph=previous_graph;' if global_manifest is not None else ''
    lines.append('pub fn run('+', '.join(args)+') -> Outcome { '+heap_init+bind+claim+graph_enter+' let result=_execute(&heap'+(' , '+values if values else '')+');'+graph_exit+' let events='+events+'; Outcome { result, events } }')
    if has_exception:
        at=next(i for i,x in enumerate(lines) if x.startswith('use std::rc::Rc;'))+2
        lines[at:at]=[
          ('#[derive(Debug,Clone)] pub enum PError { Type(String), Object(Rc<PException>), Return(Value), Jump(String,Vec<JumpArg>) }' if has_control else '#[derive(Debug,Clone)] pub enum PError { Type(String), Object(Rc<PException>) }'),
          'impl From<String> for PError { fn from(x:String)->Self { PError::Type(x) } } impl From<&str> for PError { fn from(x:&str)->Self { PError::Type(x.to_string()) } }',
          ('impl PError { fn kind(&self)->&str { match self { PError::Type(x)=>x, PError::Object(x)=>&x.kind, _=>"" } } }' if has_control else 'impl PError { fn kind(&self)->&str { match self { PError::Type(x)=>x, PError::Object(x)=>&x.kind } } }'),
          'fn _matches_exception(e:&Rc<PException>,caught:&str)->bool { e.kind==caught || e.ancestors.iter().any(|x| x==caught) }',
          ('fn _matches_error(e:&PError,caught:&str)->bool { match e { PError::Type(x)=>_matches(x,caught), PError::Object(x)=>_matches_exception(x,caught), _=>false } }' if has_control else 'fn _matches_error(e:&PError,caught:&str)->bool { match e { PError::Type(x)=>_matches(x,caught), PError::Object(x)=>_matches_exception(x,caught) } }')]
        if has_control: lines[at:at]=['#[derive(Clone)] pub enum JumpArg { Value(Value), Cell(Rc<dyn Fn()->Value>) }',"impl std::fmt::Debug for JumpArg { fn fmt(&self,f:&mut std::fmt::Formatter<'_>)->std::fmt::Result { f.write_str(\"JumpArg\") } }",'impl JumpArg { fn resolve(&self)->Value { match self { JumpArg::Value(v)=>v.clone(), JumpArg::Cell(f)=>f() } } }']
        lines=[line.replace(',String>',',PError>') for line in lines]
    return '\n'.join(lines)+'\n'
