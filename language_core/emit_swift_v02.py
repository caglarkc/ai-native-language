"""Experimental Swift lowering for primitive P/0.2 functions and regions."""
from .codec import fail
from .schema_v02 import materialize
from .values_v02 import Type


def emit_swift(program):
    classes,instructions=materialize(program)
    if classes: fail('UNSUPPORTED_FEATURE','Swift 0.2 classes')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    inputs=[op for op in instructions if op['op']=='input']
    names={'bool':'Bool','i32':'Int32','i64':'Int64','unit':'Void'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','Swift 0.2 type')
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
            if kind in ('function','input'):
                if not top: fail('UNSUPPORTED_FEATURE','Swift 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Swift 0.2 nonterminal return')
                if kind=='return':
                    value=v(op['value']);t=scope[op['value']]
                    if top: value='.'+{'bool':'bool','i32':'i32','i64':'i64'}[t.kind]+'('+value+')'
                else: value='.unit' if top else '()'
                out.append(indent+'return '+value);continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Swift 0.2 unreachable continuation')
                out.append(indent+'if '+v(op['condition'])+' {');out.extend(lower(op['then'],dict(scope),indent+'    ',top=top));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'    ',top=top));out.append(indent+'}');continue
            if kind=='loop':
                sequence+=1;uid=str(sequence);local=dict(scope)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+'var '+v(item['id'])+': '+typename(t)+' = '+v(item['initial']))
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Swift 0.2 unconditional loop condition completion')
                out.append(indent+'while true {');out.extend(lower(op['condition'],local,indent+'    ',top=top));out.append(indent+'    if !'+v(op['test'])+' { break }')
                inner=dict(local);out.extend(lower(op['body'],inner,indent+'    ',top=top))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'    let _next'+uid+'_'+str(i)+' = '+v(value))
                    for i,item in enumerate(op['state']): out.append(indent+'    '+v(item['id'])+' = _next'+uid+'_'+str(i))
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+'let '+v(item['result'])+': '+typename(t)+' = '+v(item['id']))
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']): fail('UNSUPPORTED_FEATURE','Swift CFG without normal exit')
                for block in op['blocks']:
                    for p in block['params']:
                        typ=typename(p['type']);out.append(indent+'var '+v(p['id'])+': '+typ+' = '+('false' if typ=='Bool' else '0'))
                if kind=='cfg':
                    typ=typename(op['type']);out.append(indent+'var '+v(op['id'])+': '+typ+' = '+('false' if typ=='Bool' else '0'))
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(p,arg) in enumerate(zip(params,args)): lines.append(level+'let _edge'+uid+'_'+str(i)+' = '+v(arg))
                    for i,p in enumerate(params): lines.append(level+v(p['id'])+' = _edge'+uid+'_'+str(i))
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target]),level+'continue cfg'+uid]);return lines
                for p,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(p['id'])+' = '+v(arg))
                out.extend([indent+'var _pc'+uid+' = '+str(numbers[op['entry']]),indent+'cfg'+uid+': while true {',indent+'    switch _pc'+uid+' {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'    case '+str(numbers[block['id']])+':');out.extend(lower(block['body'],local,indent+'        ',top=top));term=block['term'];level=indent+'        '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value']),level+'break cfg'+uid])
                    elif term['kind']=='yieldUnit': out.append(level+'break cfg'+uid)
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if '+v(term['condition'])+' {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'    '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'    '));out.append(level+'}')
                out.extend([indent+'    default: fatalError("invalid CFG program counter")',indent+'    }',indent+'}'])
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='const':
                t=op['type'];typename(t);value=op['value'];expression=('true' if value else 'false') if t.kind=='bool' else ('Int64.min' if value==-(1<<63) else str(value)) if t.kind=='i64' else ('Int32.min' if value==-(1<<31) else str(value))
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                expression=('try _div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')') if kind=='div' else v(op['left'])+' '+{'add':'&+','sub':'&-','mul':'&*','eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='try _f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if kind=='callUnit': out.append(indent+expression);continue
            else: fail('UNSUPPORTED_FEATURE','Swift 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+'let '+v(op['id'])+': '+typename(t)+' = '+expression)
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Swift 0.2 explicit terminal return required')
        return out
    lines=['public enum Value { case bool(Bool), i32(Int32), i64(Int64), unit }','public enum VMError: Error { case thrown(String) }',
           'private func _div32(_ a:Int32,_ b:Int32) throws -> Int32 { if b == 0 { throw VMError.thrown("java.lang.ArithmeticException") }; if a == Int32.min && b == -1 { return Int32.min }; return a/b }',
           'private func _div64(_ a:Int64,_ b:Int64) throws -> Int64 { if b == 0 { throw VMError.thrown("java.lang.ArithmeticException") }; if a == Int64.min && b == -1 { return Int64.min }; return a/b }']
    for fn in functions.values():
        scope={};params=[]
        for p in fn['params']: scope[p['id']]=p['type'];params.append('_ '+v(p['id'])+': '+typename(p['type']))
        lines.append('private func _f'+fn['id']+'('+', '.join(params)+') throws -> '+typename(fn['returns'])+' {');lines.extend(lower(fn['body'],scope,'    ',required=True));lines.append('}')
    args=['_ '+v(op['id'])+': '+typename(op['type']) for op in inputs]
    lines.append('public func run('+', '.join(args)+') throws -> Value {');lines.extend(lower(instructions,{},'    ',top=True,required=True));lines.append('}')
    return '\n'.join(lines)+'\n'
