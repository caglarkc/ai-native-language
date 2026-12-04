"""Experimental PHP portable-min lowering; requires PHP GMP extension."""
from .codec import fail
from .emission import validate_emittable

def emit_php(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}
    def ty(t):
        k=types[t]['kind']
        if k in ('i32','i64'): return 'GMP'
        if k=='bool': return 'bool'
        if k=='unit': return 'void'
        fail('UNSUPPORTED_FEATURE','PHP emitter type')
    def var(x): return '$_v'+x
    def fun(x): return 'f'+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k in ('i32','i64'): return "gmp_init('"+v+"', 10)"
        fail('UNSUPPORTED_FEATURE','PHP emitter literal type')
    lines=['<?php', 'declare(strict_types=1);', 'class ArithmeticException extends Exception {}', 'function _wrap(GMP $x, int $bits): GMP {', '  $m = gmp_pow(2, $bits); $half = gmp_pow(2, $bits - 1);', '  return gmp_sub(gmp_mod(gmp_add($x, $half), $m), $half);', '}', 'function _div(GMP $a, GMP $b, int $bits): GMP {', '  if (gmp_cmp($b, 0) === 0) throw new ArithmeticException();', '  return _wrap(gmp_div_q($a, $b, GMP_ROUND_ZERO), $bits);', '}']
    for m in p['modules']:
        for f in m['functions']:
            ft=types[symbols[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append('function '+fun(f['symbol'])+'('+', '.join(ty(t)+' $_a'+str(i) for i,t in enumerate(ft['params']))+'): '+ty(ft['returns'])+' {')
            for i,q in enumerate(entry['parameters']): lines.append('  '+var(q['id'])+' = $_a'+str(i)+';')
            lines += ['  $_pc = '+str(numbers[f['entry']])+';', '  while (true) {', '    switch ($_pc) {']
            def edge(oid,target,args,indent):
                for i,(q,x) in enumerate(zip(blocks[target]['parameters'],args)): lines.append(indent+'$_tmp'+oid+'_'+str(i)+' = '+var(x)+';')
                for i,q in enumerate(blocks[target]['parameters']): lines.append(indent+var(q['id'])+' = $_tmp'+oid+'_'+str(i)+';')
                lines.append(indent+'$_pc = '+str(numbers[target])+';'); lines.append(indent+'continue 2;')
            value_types={q['id']:q['type'] for b in p['blocks'] for q in b['parameters']}; value_types.update({o['result']['id']:o['result']['type'] for o in p['operations'] if o['result'] is not None})
            for bid in ids:
                b=blocks[bid]; lines.append('      case '+str(numbers[bid])+':')
                for oid in b['operations']+[b['terminator']]:
                    o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='        '
                    if code=='return': lines.append(indent+'return'+(' '+var(ins[0]) if ins else '')+';'); continue
                    if code=='branch': edge(oid,a['target'],ins,indent); continue
                    if code=='cond_branch':
                        n=a['trueCount']; lines.append(indent+'if ('+var(ins[0])+') {'); edge(oid,a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(oid,a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                    if code=='const': expr=val(literals[a['literal']])
                    elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                    elif code=='div': expr='_div('+', '.join(map(var,ins))+', '+types[result['type']]['kind'][1:]+')'
                    elif code in ('eq','lt'):
                        kind=types[value_types[ins[0]]]['kind']
                        if kind in ('i32','i64'): expr='(gmp_cmp('+', '.join(map(var,ins))+') '+('===' if code=='eq' else '<')+' 0)'
                        elif kind=='bool' and code=='eq': expr='('+var(ins[0])+' === '+var(ins[1])+')'
                        else: fail('UNSUPPORTED_FEATURE','PHP equality type')
                    else: expr='_wrap(gmp_'+{'add':'add','sub':'sub','mul':'mul'}[code]+'('+', '.join(map(var,ins))+'), '+types[result['type']]['kind'][1:]+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr+';')
            lines += ['      default: throw new LogicException("invalid program counter");', '    }', '  }', '}']
    return '\n'.join(lines)+'\n'
