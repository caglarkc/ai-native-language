"""Experimental Go primitive CFG lowering; independent oracle pending."""
from .codec import fail
from .emission import validate_emittable

def emit_go(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}
    exported={sid for m in p['modules'] for sid in m['exports']}
    gt={'i32':'int32','i64':'int64','bool':'bool','unit':''}
    def ty(t):
        k=types[t]['kind']
        if k not in gt: fail('UNSUPPORTED_FEATURE','Go emitter type')
        return gt[k]
    def var(x): return '_v'+x
    def fun(x): return ('F' if x in exported else 'f')+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k in ('i32','i64'): return gt[k]+'('+v+')'
        fail('UNSUPPORTED_FEATURE','Go emitter literal type')
    lines=['package program', '', 'type ArithmeticException struct{}', 'func _div32(a, b int32) int32 { if b == 0 { panic(ArithmeticException{}) }; return a / b }', 'func _div64(a, b int64) int64 { if b == 0 { panic(ArithmeticException{}) }; return a / b }']
    for m in p['modules']:
        for f in m['functions']:
            ft=types[symbols[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append('func '+fun(f['symbol'])+'('+', '.join('_a'+str(i)+' '+ty(t) for i,t in enumerate(ft['params']))+') '+ty(ft['returns'])+' {')
            values={}
            for bid in ids:
                b=blocks[bid]
                for q in b['parameters']: values[q['id']]=q['type']
                for oid in b['operations']:
                    r=operations[oid]['result']
                    if r: values[r['id']]=r['type']
            for key,t in values.items(): lines.append('  var '+var(key)+' '+ty(t)+'; _ = '+var(key))
            for i,q in enumerate(entry['parameters']): lines.append('  '+var(q['id'])+' = _a'+str(i))
            lines += ['  _pc := '+str(numbers[f['entry']]), '  for {', '    switch _pc {']
            def edge(target,args,indent):
                params=blocks[target]['parameters']
                if params: lines.append(indent+', '.join(var(q['id']) for q in params)+' = '+', '.join(map(var,args)))
                lines.append(indent+'_pc = '+str(numbers[target])); lines.append(indent+'continue')
            for bid in ids:
                b=blocks[bid]; lines.append('    case '+str(numbers[bid])+':')
                for oid in b['operations']+[b['terminator']]:
                    o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='      '
                    if code=='return': lines.append(indent+'return'+(' '+var(ins[0]) if ins else '')); continue
                    if code=='branch': edge(a['target'],ins,indent); continue
                    if code=='cond_branch':
                        n=a['trueCount']; lines.append(indent+'if '+var(ins[0])+' {'); edge(a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                    if code=='const': expr=val(literals[a['literal']])
                    elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                    elif code=='div': expr='_div'+types[result['type']]['kind'][1:]+'('+', '.join(map(var,ins))+')'
                    else: expr='('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[code]+' '+var(ins[1])+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr)
            lines += ['    default: panic("invalid program counter")', '    }', '  }', '}']
    return '\n'.join(lines)+'\n'
