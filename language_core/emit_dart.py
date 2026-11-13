"""Experimental Dart VM portable-min lowering with BigInt bridge."""
from .codec import fail
from .emission import validate_emittable

def emit_dart(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}
    exported={sid for m in p['modules'] for sid in m['exports']}
    dt={'i32':'BigInt','i64':'BigInt','bool':'bool','unit':'void'}
    def ty(t):
        k=types[t]['kind']
        if k not in dt: fail('UNSUPPORTED_FEATURE','Dart emitter type')
        return dt[k]
    def var(x): return '_v'+x
    def fun(x): return ('f' if x in exported else '_f')+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k in ('i32','i64'): return "BigInt.parse('"+v+"')"
        fail('UNSUPPORTED_FEATURE','Dart emitter literal type')
    lines=['class ArithmeticException implements Exception {}', 'BigInt _div(BigInt a, BigInt b, int bits) {', '  if (b == BigInt.zero) throw ArithmeticException();', '  return (a ~/ b).toSigned(bits);', '}']
    for m in p['modules']:
        for f in m['functions']:
            ft=types[symbols[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append(ty(ft['returns'])+' '+fun(f['symbol'])+'('+', '.join(ty(t)+' _a'+str(i) for i,t in enumerate(ft['params']))+') {')
            values={}
            for bid in ids:
                b=blocks[bid]
                for q in b['parameters']: values[q['id']]=q['type']
                for oid in b['operations']:
                    r=operations[oid]['result']
                    if r: values[r['id']]=r['type']
            for key,t in values.items(): lines.append('  '+ty(t)+' '+var(key)+' = '+('false' if types[t]['kind']=='bool' else 'BigInt.zero')+';')
            for i,q in enumerate(entry['parameters']): lines.append('  '+var(q['id'])+' = _a'+str(i)+';')
            lines += ['  var _pc = '+str(numbers[f['entry']])+';', '  while (true) {', '    switch (_pc) {']
            def edge(oid,target,args,indent):
                for i,(q,x) in enumerate(zip(blocks[target]['parameters'],args)): lines.append(indent+'final _tmp'+oid+'_'+str(i)+' = '+var(x)+';')
                for i,q in enumerate(blocks[target]['parameters']): lines.append(indent+var(q['id'])+' = _tmp'+oid+'_'+str(i)+';')
                lines.append(indent+'_pc = '+str(numbers[target])+';'); lines.append(indent+'continue;')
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
                    elif code in ('eq','lt'): expr='('+var(ins[0])+(' == ' if code=='eq' else ' < ')+var(ins[1])+')'
                    else: expr='('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*'}[code]+' '+var(ins[1])+').toSigned('+types[result['type']]['kind'][1:]+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr+';')
            lines += ['      default: throw StateError("invalid program counter");', '    }', '  }', '}']
    return '\n'.join(lines)+'\n'
