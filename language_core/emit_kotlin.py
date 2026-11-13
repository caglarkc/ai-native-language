"""Experimental Kotlin/JVM primitive CFG lowering; compiler/oracle pending."""
from .codec import fail
from .emission import validate_emittable

def emit_kotlin(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}
    exported={sid for m in p['modules'] for sid in m['exports']}
    kt={'i32':'Int','i64':'Long','bool':'Boolean','unit':'Unit'}
    def ty(t):
        k=types[t]['kind']
        if k not in kt: fail('UNSUPPORTED_FEATURE','Kotlin emitter type')
        return kt[k]
    def var(x): return '_v'+x
    def fun(x): return 'f'+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k=='i32': return 'Int.MIN_VALUE' if v=='-2147483648' else v
        if k=='i64': return 'Long.MIN_VALUE' if v=='-9223372036854775808' else v+'L'
        fail('UNSUPPORTED_FEATURE','Kotlin emitter literal type')
    lines=['object Program {']
    for m in p['modules']:
        for f in m['functions']:
            ft=types[symbols[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append(('  @JvmStatic fun ' if f['symbol'] in exported else '  private fun ')+fun(f['symbol'])+'('+', '.join('_a'+str(i)+': '+ty(t) for i,t in enumerate(ft['params']))+'): '+ty(ft['returns'])+' {')
            values={}
            for bid in ids:
                b=blocks[bid]
                for q in b['parameters']: values[q['id']]=q['type']
                for oid in b['operations']:
                    r=operations[oid]['result']
                    if r: values[r['id']]=r['type']
            for key,t in values.items(): lines.append('    var '+var(key)+': '+ty(t)+' = '+('false' if types[t]['kind']=='bool' else '0L' if types[t]['kind']=='i64' else '0'))
            for i,q in enumerate(entry['parameters']): lines.append('    '+var(q['id'])+' = _a'+str(i))
            lines += ['    var _pc = '+str(numbers[f['entry']]), '    while (true) {', '      when (_pc) {']
            def edge(oid,target,args,indent):
                for i,(q,x) in enumerate(zip(blocks[target]['parameters'],args)): lines.append(indent+'val _tmp'+oid+'_'+str(i)+' = '+var(x))
                for i,q in enumerate(blocks[target]['parameters']): lines.append(indent+var(q['id'])+' = _tmp'+oid+'_'+str(i))
                lines.append(indent+'_pc = '+str(numbers[target])); lines.append(indent+'continue')
            for bid in ids:
                b=blocks[bid]; lines.append('        '+str(numbers[bid])+' -> {')
                for oid in b['operations']+[b['terminator']]:
                    o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='          '
                    if code=='return': lines.append(indent+'return'+(' '+var(ins[0]) if ins else '')); continue
                    if code=='branch': edge(oid,a['target'],ins,indent); continue
                    if code=='cond_branch':
                        n=a['trueCount']; lines.append(indent+'if ('+var(ins[0])+') {'); edge(oid,a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(oid,a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                    if code=='const': expr=val(literals[a['literal']])
                    elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                    else: expr='('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*','div':'/','eq':'==','lt':'<'}[code]+' '+var(ins[1])+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr)
                lines.append('        }')
            lines += ['        else -> throw AssertionError()', '      }', '    }', '  }']
    lines.append('}')
    return '\n'.join(lines)+'\n'
