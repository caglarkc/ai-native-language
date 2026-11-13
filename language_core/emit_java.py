"""R-independent Java 21 emitter for the validated primitive CFG subset."""
from .codec import fail
from .emission import validate_emittable

def emit_java(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}
    exported={sid for m in p['modules'] for sid in m['exports']}
    jt={'i32':'int','i64':'long','bool':'boolean','unit':'void'}
    def ty(t):
        k=types[t]['kind']
        if k not in jt: fail('UNSUPPORTED_FEATURE','Java emitter type')
        return jt[k]
    def var(x): return '_v'+x
    def fun(x): return 'f'+x
    def val(l):
        kind=types[l['type']]['kind']; v=l['value']
        if kind=='bool': return 'true' if v else 'false'
        if kind=='i32': return 'Integer.MIN_VALUE' if v=='-2147483648' else v
        if kind=='i64': return 'Long.MIN_VALUE' if v=='-9223372036854775808' else v+'L'
        fail('UNSUPPORTED_FEATURE','Java literal type')
    lines=['public final class Program {']
    for m in p['modules']:
        for f in m['functions']:
            ft=types[symbols[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append('  public static '+ty(ft['returns'])+' '+fun(f['symbol'])+'('+', '.join(ty(t)+' _a'+str(i) for i,t in enumerate(ft['params']))+') {')
            values={}
            for bid in ids:
                b=blocks[bid]
                for q in b['parameters']: values[q['id']]=q['type']
                for oid in b['operations']:
                    r=operations[oid]['result']
                    if r: values[r['id']]=r['type']
            for key,t in values.items():
                k=types[t]['kind']; default='false' if k=='bool' else '0'
                lines.append('    '+ty(t)+' '+var(key)+' = '+default+';')
            for i,q in enumerate(entry['parameters']): lines.append('    '+var(q['id'])+' = _a'+str(i)+';')
            lines += ['    int _pc = '+str(numbers[f['entry']])+';', '    while (true) {', '      switch (_pc) {']
            def edge(oid,target,args,indent):
                targetblock=blocks[target]
                for i,(q,x) in enumerate(zip(targetblock['parameters'],args)): lines.append(indent+ty(q['type'])+' _tmp'+oid+'_'+str(i)+' = '+var(x)+';')
                for i,q in enumerate(targetblock['parameters']): lines.append(indent+var(q['id'])+' = _tmp'+oid+'_'+str(i)+';')
                lines.append(indent+'_pc = '+str(numbers[target])+';'); lines.append(indent+'continue;')
            for bid in ids:
                b=blocks[bid]; lines.append('        case '+str(numbers[bid])+' -> {')
                for oid in b['operations']+[b['terminator']]:
                    o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='          '
                    if code=='return': lines.append(indent+'return'+(' '+var(ins[0]) if ins else '')+';'); continue
                    if code=='branch': edge(oid,a['target'],ins,indent); continue
                    if code=='cond_branch':
                        n=a['trueCount']; lines.append(indent+'if ('+var(ins[0])+') {'); edge(oid,a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(oid,a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                    if code=='const': expr=val(literals[a['literal']])
                    elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                    else: expr='('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*','div':'/','eq':'==','lt':'<'}[code]+' '+var(ins[1])+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr+';')
                lines.append('        }')
            lines += ['        default -> throw new AssertionError();','      }','    }','  }']
    lines.append('}')
    return '\n'.join(lines)+'\n'
