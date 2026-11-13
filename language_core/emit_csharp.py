"""Experimental C# primitive CFG lowering with explicit overflow semantics."""
from .codec import fail
from .emission import validate_emittable

def emit_csharp(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}
    exported={sid for m in p['modules'] for sid in m['exports']}
    ct={'i32':'int','i64':'long','bool':'bool','unit':'void'}
    def ty(t):
        k=types[t]['kind']
        if k not in ct: fail('UNSUPPORTED_FEATURE','C# emitter type')
        return ct[k]
    def var(x): return '_v'+x
    def fun(x): return 'F'+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k=='i32': return 'int.MinValue' if v=='-2147483648' else v
        if k=='i64': return 'long.MinValue' if v=='-9223372036854775808' else v+'L'
        fail('UNSUPPORTED_FEATURE','C# emitter literal type')
    lines=['using System;', 'public static class Program {', '  static int _div32(int a, int b) { if (b == 0) throw new ArithmeticException(); if (a == int.MinValue && b == -1) return int.MinValue; return a / b; }', '  static long _div64(long a, long b) { if (b == 0) throw new ArithmeticException(); if (a == long.MinValue && b == -1) return long.MinValue; return a / b; }']
    for m in p['modules']:
        for f in m['functions']:
            ft=types[symbols[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append(('  public static ' if f['symbol'] in exported else '  private static ')+ty(ft['returns'])+' '+fun(f['symbol'])+'('+', '.join(ty(t)+' _a'+str(i) for i,t in enumerate(ft['params']))+') {')
            values={}
            for bid in ids:
                b=blocks[bid]
                for q in b['parameters']: values[q['id']]=q['type']
                for oid in b['operations']:
                    r=operations[oid]['result']
                    if r: values[r['id']]=r['type']
            for key,t in values.items(): lines.append('    '+ty(t)+' '+var(key)+' = '+('false' if types[t]['kind']=='bool' else '0')+';')
            for i,q in enumerate(entry['parameters']): lines.append('    '+var(q['id'])+' = _a'+str(i)+';')
            lines += ['    int _pc = '+str(numbers[f['entry']])+';', '    while (true) {', '      switch (_pc) {']
            def edge(oid,target,args,indent):
                for i,(q,x) in enumerate(zip(blocks[target]['parameters'],args)): lines.append(indent+ty(q['type'])+' _tmp'+oid+'_'+str(i)+' = '+var(x)+';')
                for i,q in enumerate(blocks[target]['parameters']): lines.append(indent+var(q['id'])+' = _tmp'+oid+'_'+str(i)+';')
                lines.append(indent+'_pc = '+str(numbers[target])+';'); lines.append(indent+'continue;')
            for bid in ids:
                b=blocks[bid]; lines.append('        case '+str(numbers[bid])+': {')
                for oid in b['operations']+[b['terminator']]:
                    o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='          '
                    if code=='return': lines.append(indent+'return'+(' '+var(ins[0]) if ins else '')+';'); continue
                    if code=='branch': edge(oid,a['target'],ins,indent); continue
                    if code=='cond_branch':
                        n=a['trueCount']; lines.append(indent+'if ('+var(ins[0])+') {'); edge(oid,a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(oid,a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                    if code=='const': expr=val(literals[a['literal']])
                    elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                    elif code=='div': expr='_div'+types[result['type']]['kind'][1:]+'('+', '.join(map(var,ins))+')'
                    else:
                        expr='('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[code]+' '+var(ins[1])+')'
                        if code in ('add','sub','mul'): expr='unchecked'+expr
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr+';')
                lines.append('        }')
            lines += ['        default: throw new InvalidOperationException();', '      }', '    }', '  }']
    lines.append('}')
    return '\n'.join(lines)+'\n'
