"""Experimental Go lowering for primitive P/0.2 functions and control flow.

The output has no external source/provenance dependency. Non-primitive values,
heap effects and exception regions are rejected until they have a Go runtime.
"""
from .codec import fail
from .schema_v02 import materialize
from .values_v02 import Type


def emit_go(program):
    classes, instructions = materialize(program)
    if classes: fail('UNSUPPORTED_FEATURE','Go 0.2 classes')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    inputs=[op for op in instructions if op['op']=='input']
    types={'bool':'bool','i32':'int32','i64':'int64','unit':''}
    def typename(t):
        if t.kind not in types: fail('UNSUPPORTED_FEATURE','Go 0.2 value type')
        return types[t.kind]
    def v(key): return '_v'+key
    def terminal(region):
        if not region: return False
        op=region[-1]
        return op['op'] in ('return','returnUnit') or op['op']=='if' and terminal(op['then']) and terminal(op['else'])
    sequence=0
    def lower(region,scope,indent,*,top=False,required=False):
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
                lines.append(indent+('return '+v(op['value']) if kind=='return' else 'return nil' if top else 'return'));continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Go 0.2 unreachable continuation')
                lines.append(indent+'if '+v(op['condition'])+' {');lines.extend(lower(op['then'],dict(scope),indent+'\t',top=top));lines.append(indent+'} else {');lines.extend(lower(op['else'],dict(scope),indent+'\t',top=top));lines.append(indent+'}');continue
            if kind=='loop':
                local=dict(scope)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;lines.append(indent+'var '+v(item['id'])+' '+typename(t)+' = '+v(item['initial']));lines.append(indent+'_ = '+v(item['id']))
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','Go 0.2 unconditional loop condition completion')
                lines.append(indent+'for {');lines.extend(lower(op['condition'],local,indent+'\t',top=top));lines.append(indent+'\tif !'+v(op['test'])+' { break }')
                body_scope=dict(local);lines.extend(lower(op['body'],body_scope,indent+'\t',top=top))
                if op['state'] and not terminal(op['body']): lines.append(indent+'\t'+', '.join(v(x['id']) for x in op['state'])+' = '+', '.join(v(x) for x in op['next']))
                lines.append(indent+'}')
                for item in op['state']: define(local[item['id']],item['result'],v(item['id']))
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']): fail('UNSUPPORTED_FEATURE','Go 0.2 CFG without normal exit')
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
                lines.extend([indent+'_pc'+uid+' := '+str(numbers[op['entry']]),indent+'_cfg'+uid+':',indent+'for {',indent+'\tswitch _pc'+uid+' {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});lines.append(indent+'\tcase '+str(numbers[block['id']])+':')
                    lines.extend(lower(block['body'],local,indent+'\t\t',top=top));term=block['term'];level=indent+'\t\t'
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': lines.extend([level+v(op['id'])+' = '+v(term['value']),level+'break _cfg'+uid])
                    elif term['kind']=='yieldUnit': lines.append(level+'break _cfg'+uid)
                    elif term['kind']=='jump': lines.extend(edge(term['target'],term['args'],level))
                    else:
                        lines.append(level+'if '+v(term['condition'])+' {');lines.extend(edge(term['trueTarget'],term['trueArgs'],level+'\t'));lines.append(level+'} else {');lines.extend(edge(term['falseTarget'],term['falseArgs'],level+'\t'));lines.append(level+'}')
                lines.extend([indent+'\tdefault: panic("invalid CFG program counter")',indent+'\t}',indent+'}'])
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='const':
                t=op['type'];typename(t)
                if t.kind=='unit': fail('UNSUPPORTED_FEATURE','Go 0.2 constant')
                value=op['value'];expression=('true' if value else 'false') if t.kind=='bool' else str(value)
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','eq','lt'):
                operand=scope[op['left']];typename(operand)
                t=Type('bool') if kind in ('eq','lt') else operand
                expression=('_div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')') if kind=='div' else v(op['left'])+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if kind=='callUnit': lines.append(indent+expression);continue
            else: fail('UNSUPPORTED_FEATURE','Go 0.2 operation '+kind)
            define(t,op['id'],expression)
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Go 0.2 explicit terminal return required')
        return lines
    lines=['package program','', 'type Result struct { Kind string; Value any; Events []any }', 'type vmThrow struct { kind string }',
           'func _div32(a, b int32) int32 { if b == 0 { panic(vmThrow{"java.lang.ArithmeticException"}) }; return a / b }',
           'func _div64(a, b int64) int64 { if b == 0 { panic(vmThrow{"java.lang.ArithmeticException"}) }; return a / b }']
    for fn in functions.values():
        scope={};params=[]
        for param in fn['params']: scope[param['id']]=param['type'];params.append(v(param['id'])+' '+typename(param['type']))
        lines.append('func _f'+fn['id']+'('+', '.join(params)+') '+typename(fn['returns'])+' {')
        for param in fn['params']: lines.append('\t_ = '+v(param['id']))
        lines.extend(lower(fn['body'],scope,'\t',required=True));lines.append('}')
    args=[v(op['id'])+' '+typename(op['type']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('func _execute('+', '.join(args)+') any {');lines.extend(lower(instructions,{},'\t',top=True,required=True));lines.append('}')
    lines.extend(['func Run('+', '.join(args)+') (result Result) {', '\tdefer func() { if value := recover(); value != nil { if thrown, ok := value.(vmThrow); ok { result = Result{Kind:"throw", Value:thrown.kind, Events:[]any{}} } else { panic(value) } } }()', '\treturn Result{Kind:"return", Value:_execute('+values+'), Events:[]any{}}', '}'])
    return '\n'.join(lines)+'\n'
