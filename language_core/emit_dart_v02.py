"""Experimental Dart lowering for primitive P/0.2 functions and regions."""
from .codec import fail
from .schema_v02 import materialize
from .values_v02 import Type


def emit_dart(program):
    classes,instructions=materialize(program)
    if classes: fail('UNSUPPORTED_FEATURE','Dart 0.2 classes')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    inputs=[op for op in instructions if op['op']=='input']
    names={'bool':'bool','i32':'int','i64':'int','unit':'void'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','Dart 0.2 type')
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
                if not top: fail('UNSUPPORTED_FEATURE','Dart 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','Dart 0.2 nonterminal return')
                out.append(indent+('return '+v(op['value'])+';' if kind=='return' else 'return null;' if top else 'return;'));continue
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
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']): fail('UNSUPPORTED_FEATURE','Dart CFG without normal exit')
                for block in op['blocks']:
                    for p in block['params']:
                        typ=typename(p['type']);out.append(indent+typ+' '+v(p['id'])+' = '+('false' if typ=='bool' else '0')+';')
                if kind=='cfg':
                    typ=typename(op['type']);out.append(indent+typ+' '+v(op['id'])+' = '+('false' if typ=='bool' else '0')+';')
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(p,arg) in enumerate(zip(params,args)): lines.append(level+'final _edge'+uid+'_'+str(i)+' = '+v(arg)+';')
                    for i,p in enumerate(params): lines.append(level+v(p['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target])+';',level+'continue cfg'+uid+';']);return lines
                for p,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(p['id'])+' = '+v(arg)+';')
                out.extend([indent+'int _pc'+uid+' = '+str(numbers[op['entry']])+';',indent+'cfg'+uid+': while (true) {',indent+'  switch (_pc'+uid+') {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'    case '+str(numbers[block['id']])+': {');out.extend(lower(block['body'],local,indent+'      ',top=top));term=block['term'];level=indent+'      '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'break cfg'+uid+';'])
                    elif term['kind']=='yieldUnit': out.append(level+'break cfg'+uid+';')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                    out.append(indent+'    }')
                out.extend([indent+'    default: throw StateError("invalid CFG program counter");',indent+'  }',indent+'}'])
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='const':
                t=op['type'];typename(t);value=op['value'];expression=('true' if value else 'false') if t.kind=='bool' else str(value)
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                expression=('_div('+v(op['left'])+', '+v(op['right'])+', '+operand.kind[1:]+')') if kind=='div' else ('_wrap('+v(op['left'])+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+v(op['right'])+', '+operand.kind[1:]+')') if kind in ('add','sub','mul') else v(op['left'])+' '+{'eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if kind=='callUnit': out.append(indent+expression+';');continue
            else: fail('UNSUPPORTED_FEATURE','Dart 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = '+expression+';')
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','Dart 0.2 explicit terminal return required')
        return out
    lines=['class VMThrow implements Exception { final String type; VMThrow(this.type); }',
           'int _wrap(int x,int bits) => x.toSigned(bits);',
           'int _div(int a,int b,int bits) { if(b==0) throw VMThrow("java.lang.ArithmeticException"); if(bits==64 && a==(-9223372036854775807-1) && b == -1) return a; return (a ~/ b).toSigned(bits); }']
    for fn in functions.values():
        scope={};params=[]
        for p in fn['params']: scope[p['id']]=p['type'];params.append(typename(p['type'])+' '+v(p['id']))
        lines.append(typename(fn['returns'])+' _f'+fn['id']+'('+', '.join(params)+') {');lines.extend(lower(fn['body'],scope,'  ',required=True));lines.append('}')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('Object? _execute('+', '.join(args)+') {');lines.extend(lower(instructions,{},'  ',top=True,required=True));lines.append('}')
    lines.extend(['Map<String,Object?> run('+', '.join(args)+') {', '  try { return {"kind":"return", "value":_execute('+values+'), "events":<Object>[]}; }', '  on VMThrow catch(e) { return {"kind":"throw", "value":e.type, "events":<Object>[]}; }', '}'])
    return '\n'.join(lines)+'\n'
