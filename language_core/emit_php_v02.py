"""Experimental PHP/GMP lowering of primitive P/0.2 regions."""
from .codec import fail
from .schema_v02 import materialize
from .values_v02 import Type


def emit_php(program):
    classes,instructions=materialize(program)
    if classes: fail('UNSUPPORTED_FEATURE','PHP 0.2 classes')
    functions={x['id']:x for x in instructions if x['op']=='function'}
    inputs=[x for x in instructions if x['op']=='input']
    def v(key): return '$_v'+key
    def check(t):
        if t.kind not in ('bool','i32','i64','unit'): fail('UNSUPPORTED_FEATURE','PHP 0.2 type')
    sequence=0
    def lower(region,scope,indent):
        nonlocal sequence
        out=[]
        for op in region:
            k=op['op']
            if k=='function': continue
            if k=='input': scope[op['id']]=op['type'];check(op['type']);out.append(indent+v(op['id'])+' = $_in'+str(inputs.index(op))+';');continue
            if k=='const':
                t=op['type'];check(t);x=op['value'];expr=('true' if x else 'false') if t.kind=='bool' else "gmp_init('"+str(x)+"',10)"
            elif k=='not': t=Type('bool');expr='!'+v(op['value'])
            elif k in ('add','sub','mul','div','eq','lt'):
                a=v(op['left']);b=v(op['right']);operand=scope[op['left']];check(operand);t=Type('bool') if k in ('eq','lt') else operand
                if k=='eq' and operand.kind=='bool': expr=a+' === '+b
                elif k in ('eq','lt'): expr='gmp_cmp('+a+', '+b+') '+('=== 0' if k=='eq' else '< 0')
                elif k=='div': expr='_div('+a+', '+b+', '+operand.kind[1:]+')'
                else: expr='_wrap(gmp_'+{'add':'add','sub':'sub','mul':'mul'}[k]+'('+a+', '+b+'), '+operand.kind[1:]+')'
            elif k in ('call','callUnit'):
                t=functions[op['callee']]['returns'];check(t);expr='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if k=='callUnit': out.append(indent+expr+';');continue
            elif k=='return': out.append(indent+'return '+v(op['value'])+';');continue
            elif k=='returnUnit': out.append(indent+'return null;');continue
            elif k=='if': out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  '));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  '));out.append(indent+'}');continue
            elif k=='loop':
                local=dict(scope)
                for item in op['state']: local[item['id']]=scope[item['initial']];out.append(indent+v(item['id'])+' = '+v(item['initial'])+';')
                out.append(indent+'while (true) {');out.extend(lower(op['condition'],local,indent+'  '));out.append(indent+'  if (!'+v(op['test'])+') break;');out.extend(lower(op['body'],dict(local),indent+'  '))
                if op['state']: out.append(indent+'  ['+', '.join(v(x['id']) for x in op['state'])+'] = ['+', '.join(v(x) for x in op['next'])+'];')
                out.append(indent+'}')
                for item in op['state']: scope[item['result']]=local[item['id']];out.append(indent+v(item['result'])+' = '+v(item['id'])+';')
                continue
            elif k in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    if params: lines.append(level+'['+', '.join(v(p['id']) for p in params)+'] = ['+', '.join(v(x) for x in args)+'];')
                    lines.extend([level+'$_pc'+uid+' = '+str(numbers[target])+';',level+'continue 2;']);return lines
                entry=blocks[op['entry']]
                if entry['params']: out.append(indent+'['+', '.join(v(p['id']) for p in entry['params'])+'] = ['+', '.join(v(x) for x in op['args'])+'];')
                out.extend([indent+'$_pc'+uid+' = '+str(numbers[op['entry']])+';',indent+'while (true) {',indent+'  switch ($_pc'+uid+') {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'    case '+str(numbers[block['id']])+':');out.extend(lower(block['body'],local,indent+'      '));term=block['term'];level=indent+'      '
                    if term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'break 2;'])
                    elif term['kind']=='yieldUnit': out.append(level+'break 2;')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else: out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                out.extend([indent+'    default: throw new LogicException("invalid CFG program counter");',indent+'  }',indent+'}'])
                if k=='cfg': scope[op['id']]=op['type'];check(op['type'])
                continue
            else: fail('UNSUPPORTED_FEATURE','PHP 0.2 operation '+k)
            scope[op['id']]=t;out.append(indent+v(op['id'])+' = '+expr+';')
        return out
    lines=['<?php','declare(strict_types=1);','class VMThrow extends Exception { public string $kind; function __construct(string $kind) { parent::__construct($kind); $this->kind=$kind; } }',
           'function _wrap(GMP $x,int $bits): GMP { $m=gmp_pow(2,$bits); $h=gmp_pow(2,$bits-1); return gmp_sub(gmp_mod(gmp_add($x,$h),$m),$h); }',
           'function _div(GMP $a,GMP $b,int $bits): GMP { if(gmp_cmp($b,0)===0) throw new VMThrow("java.lang.ArithmeticException"); return _wrap(gmp_div_q($a,$b,GMP_ROUND_ZERO),$bits); }']
    for fn in functions.values():
        for p in fn['params']: check(p['type'])
        check(fn['returns']);lines.append('function _f'+fn['id']+'('+', '.join(v(p['id']) for p in fn['params'])+') {');lines.extend(lower(fn['body'],{p['id']:p['type'] for p in fn['params']},'  '));lines.append('  return null;');lines.append('}')
    args=['$_in'+str(i) for i in range(len(inputs))]
    lines.append('function _execute('+', '.join(args)+') {');lines.extend(lower(instructions,{},'  '));lines.extend(['  return null;', '}'])
    lines.append('function run('+', '.join(args)+') {')
    for i,op in enumerate(inputs):
        t=op['type'];check(t);a=args[i]
        if t.kind=='bool': condition='!is_bool('+a+')'
        else:
            bits=int(t.kind[1:]);condition='!('+a+' instanceof GMP) || gmp_cmp('+a+", gmp_init('"+str(-(1<<(bits-1)))+"',10))<0 || gmp_cmp("+a+", gmp_init('"+str(1<<(bits-1))+"',10))>=0"
        lines.append('  if ('+condition+') throw new InvalidArgumentException("invalid input");')
    lines.extend(['  try { return ["kind"=>"return","value"=>_execute('+', '.join(args)+'),"events"=>[]]; }','  catch (VMThrow $e) { return ["kind"=>"throw","value"=>$e->kind,"events"=>[]]; }','}'])
    return '\n'.join(lines)+'\n'
