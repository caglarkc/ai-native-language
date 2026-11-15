"""Experimental Rust lowering for a primitive P/0.2 region subset.

Generated source is unverified and rejects non-primitive values and effects.
"""
from .codec import fail
from .schema_v02 import materialize
from .values_v02 import Type


def emit_rust(program):
    classes,instructions=materialize(program)
    if classes: fail('UNSUPPORTED_FEATURE','Rust 0.2 classes')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    inputs=[op for op in instructions if op['op']=='input']
    names={'bool':'bool','i32':'i32','i64':'i64','unit':'()'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','Rust 0.2 type')
        return names[t.kind]
    def v(key): return '_v'+key
    def terminal(region):
        if not region: return False
        op=region[-1]
        return op['op'] in ('return','returnUnit') or op['op']=='if' and terminal(op['then']) and terminal(op['else'])
    sequence=0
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
                    if top: value='Value::'+{'bool':'Bool','i32':'I32','i64':'I64'}[t.kind]+'('+value+')'
                else: value='Value::Unit' if top else '()'
                out.append(indent+'return Ok('+value+');');continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Rust 0.2 unreachable continuation')
                out.append(indent+'if '+v(op['condition'])+' {');out.extend(lower(op['then'],dict(scope),indent+'    ',top=top));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'    ',top=top));out.append(indent+'}');continue
            if kind=='loop':
                local=dict(scope);sequence+=1;uid=str(sequence)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+'let mut '+v(item['id'])+': '+typename(t)+' = '+v(item['initial'])+';')
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Rust 0.2 unconditional loop condition completion')
                out.append(indent+'loop {');out.extend(lower(op['condition'],local,indent+'    ',top=top));out.append(indent+'    if !'+v(op['test'])+' { break; }')
                local_body=dict(local);out.extend(lower(op['body'],local_body,indent+'    ',top=top))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'    let _next'+uid+'_'+str(i)+': '+typename(local[item['id']])+' = '+v(value)+';')
                    for i,item in enumerate(op['state']): out.append(indent+'    '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+'let '+v(item['result'])+': '+typename(t)+' = '+v(item['id'])+';')
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']): fail('UNSUPPORTED_FEATURE','Rust 0.2 CFG without normal exit')
                for block in op['blocks']:
                    for param in block['params']:
                        typ=typename(param['type']);default='false' if typ=='bool' else '0';out.append(indent+'let mut '+v(param['id'])+': '+typ+' = '+default+';')
                if kind=='cfg':
                    typ=typename(op['type']);default='false' if typ=='bool' else '0';out.append(indent+'let mut '+v(op['id'])+': '+typ+' = '+default+';')
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(param,arg) in enumerate(zip(params,args)): lines.append(level+'let _edge'+uid+'_'+str(i)+': '+typename(param['type'])+' = '+v(arg)+';')
                    for i,param in enumerate(params): lines.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target])+';',level+"continue 'cfg"+uid+';']);return lines
                for param,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(param['id'])+' = '+v(arg)+';')
                out.extend([indent+'let mut _pc'+uid+': usize = '+str(numbers[op['entry']])+';',indent+"'cfg"+uid+': loop {',indent+'    match _pc'+uid+' {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'        '+str(numbers[block['id']])+' => {')
                    out.extend(lower(block['body'],local,indent+'            ',top=top));term=block['term'];level=indent+'            '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+"break 'cfg"+uid+';'])
                    elif term['kind']=='yieldUnit': out.append(level+"break 'cfg"+uid+';')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if '+v(term['condition'])+' {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'    '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'    '));out.append(level+'}')
                    out.append(indent+'        },')
                out.extend([indent+'        _ => panic!("invalid CFG program counter"),',indent+'    }',indent+'}'])
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='const':
                t=op['type'];typename(t);value=op['value'];expression=('true' if value else 'false') if t.kind=='bool' else (typename(t)+'::MIN' if value==-(1<<(int(t.kind[1:])-1)) else str(value)+'_'+typename(t))
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                expression=('_div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')?') if kind=='div' else v(op['left'])+'.wrapping_'+{'add':'add','sub':'sub','mul':'mul'}[kind]+'('+v(op['right'])+')' if kind in ('add','sub','mul') else v(op['left'])+' '+{'eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')?'
                if kind=='callUnit': out.append(indent+expression+';');continue
            else: fail('UNSUPPORTED_FEATURE','Rust 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+'let '+v(op['id'])+': '+typename(t)+' = '+expression+';')
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Rust 0.2 explicit terminal return required')
        return out
    lines=['#[derive(Debug, Clone, PartialEq)]','pub enum Value { Bool(bool), I32(i32), I64(i64), Unit }',
           'fn _div32(a:i32,b:i32)->Result<i32,String> { if b==0 { return Err("java.lang.ArithmeticException".into()); } Ok(a.wrapping_div(b)) }',
           'fn _div64(a:i64,b:i64)->Result<i64,String> { if b==0 { return Err("java.lang.ArithmeticException".into()); } Ok(a.wrapping_div(b)) }']
    for fn in functions.values():
        scope={};params=[]
        for param in fn['params']: scope[param['id']]=param['type'];params.append(v(param['id'])+': '+typename(param['type']))
        lines.append('fn _f'+fn['id']+'('+', '.join(params)+') -> Result<'+typename(fn['returns'])+',String> {');lines.extend(lower(fn['body'],scope,'    ',required=True));lines.append('}')
    args=[v(op['id'])+': '+typename(op['type']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('pub fn run('+', '.join(args)+') -> Result<Value,String> {');lines.extend(lower(instructions,{},'    ',top=True,required=True));lines.append('}')
    return '\n'.join(lines)+'\n'
