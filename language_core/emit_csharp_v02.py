"""Experimental C# source lowering for primitive P/0.2 regions.

The generated module has no source/provenance dependency. Unsupported values,
heap and exception regions are rejected. Compiler and runtime are unverified.
"""
from .codec import fail
from .schema_v02 import materialize
from .values_v02 import Type


def emit_csharp(program):
    classes,instructions=materialize(program)
    if classes: fail('UNSUPPORTED_FEATURE','C# 0.2 classes')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    inputs=[op for op in instructions if op['op']=='input']
    types={'bool':'bool','i32':'int','i64':'long','unit':'void'}
    def typename(t):
        if t.kind not in types: fail('UNSUPPORTED_FEATURE','C# 0.2 value type')
        return types[t.kind]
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
                if not top: fail('UNSUPPORTED_FEATURE','C# 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C# 0.2 nonterminal return')
                out.append(indent+('return '+v(op['value'])+';' if kind=='return' else 'return null;' if top else 'return;'));continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C# 0.2 unreachable continuation')
                out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  ',top=top));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  ',top=top));out.append(indent+'}');continue
            if kind=='loop':
                local=dict(scope);sequence+=1;uid=str(sequence)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+typename(t)+' '+v(item['id'])+' = '+v(item['initial'])+';')
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','C# 0.2 unconditional loop condition completion')
                out.append(indent+'while (true) {');out.extend(lower(op['condition'],local,indent+'  ',top=top));out.append(indent+'  if (!'+v(op['test'])+') break;')
                body_scope=dict(local);out.extend(lower(op['body'],body_scope,indent+'  ',top=top))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'  '+typename(local[item['id']])+' _next'+uid+'_'+str(i)+' = '+v(value)+';')
                    for i,item in enumerate(op['state']): out.append(indent+'  '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+typename(t)+' '+v(item['result'])+' = '+v(item['id'])+';')
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']): fail('UNSUPPORTED_FEATURE','C# 0.2 CFG without normal exit')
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
                out.extend([indent+'int _pc'+uid+' = '+str(numbers[op['entry']])+';',indent+'while (true) {',indent+'  switch (_pc'+uid+') {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'    case '+str(numbers[block['id']])+': {')
                    out.extend(lower(block['body'],local,indent+'      ',top=top));term=block['term'];level=indent+'      '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'goto _end'+uid+';'])
                    elif term['kind']=='yieldUnit': out.append(level+'goto _end'+uid+';')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                    out.append(indent+'    }')
                out.extend([indent+'    default: throw new System.InvalidOperationException("invalid CFG program counter");',indent+'  }',indent+'}',indent+'_end'+uid+':;'])
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='const':
                t=op['type'];typename(t);value=op['value']
                expression=('true' if value else 'false') if t.kind=='bool' else ('long.MinValue' if value==-(1<<63) else str(value)+'L') if t.kind=='i64' else ('int.MinValue' if value==-(1<<31) else str(value))
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                expression=('_div'+operand.kind[1:]+'('+v(op['left'])+', '+v(op['right'])+')') if kind=='div' else ('unchecked(' if kind in ('add','sub','mul') else '(')+v(op['left'])+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[kind]+' '+v(op['right'])+')'
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if kind=='callUnit': out.append(indent+expression+';');continue
            else: fail('UNSUPPORTED_FEATURE','C# 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = '+expression+';')
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','C# 0.2 explicit terminal return required')
        return out
    lines=['public static class Program {','  public sealed class Result { public string Kind; public object Value; public object[] Events; }',
           '  private static int _div32(int a, int b) { if (b == 0) throw new System.DivideByZeroException(); return a == int.MinValue && b == -1 ? int.MinValue : a / b; }',
           '  private static long _div64(long a, long b) { if (b == 0) throw new System.DivideByZeroException(); return a == long.MinValue && b == -1 ? long.MinValue : a / b; }']
    for fn in functions.values():
        scope={};params=[]
        for param in fn['params']: scope[param['id']]=param['type'];params.append(typename(param['type'])+' '+v(param['id']))
        lines.append('  private static '+typename(fn['returns'])+' _f'+fn['id']+'('+', '.join(params)+') {');lines.extend(lower(fn['body'],scope,'    ',required=True));lines.append('  }')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('  private static object _execute('+', '.join(args)+') {');lines.extend(lower(instructions,{},'    ',top=True,required=True));lines.append('  }')
    lines.extend(['  public static Result Run('+', '.join(args)+') {', '    try { return new Result { Kind = "return", Value = _execute('+values+'), Events = new object[0] }; }', '    catch (System.DivideByZeroException) { return new Result { Kind = "throw", Value = "java.lang.ArithmeticException", Events = new object[0] }; }', '  }', '}'])
    return '\n'.join(lines)+'\n'
