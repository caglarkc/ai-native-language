"""Experimental Swift primitive CFG lowering with checked division bridge."""
from .codec import fail
from .emission import validate_emittable

def emit_swift(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}
    exported={sid for m in p['modules'] for sid in m['exports']}
    st={'i32':'Int32','i64':'Int64','bool':'Bool','unit':'Void'}
    def ty(t):
        k=types[t]['kind']
        if k not in st: fail('UNSUPPORTED_FEATURE','Swift emitter type')
        return st[k]
    def var(x): return '_v'+x
    def fun(x): return 'f'+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k in ('i32','i64'): return st[k]+'.min' if v==str(-(1<<(int(k[1:])-1))) else st[k]+'('+v+')'
        fail('UNSUPPORTED_FEATURE','Swift emitter literal type')
    lines=['public enum ArithmeticException: Error { case divisionByZero }', 'func _div32(_ a: Int32, _ b: Int32) throws -> Int32 {', '  if b == 0 { throw ArithmeticException.divisionByZero }', '  if a == Int32.min && b == -1 { return Int32.min }', '  return a / b', '}', 'func _div64(_ a: Int64, _ b: Int64) throws -> Int64 {', '  if b == 0 { throw ArithmeticException.divisionByZero }', '  if a == Int64.min && b == -1 { return Int64.min }', '  return a / b', '}']
    for m in p['modules']:
        for f in m['functions']:
            ft=types[symbols[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append(('public func ' if f['symbol'] in exported else 'private func ')+fun(f['symbol'])+'('+', '.join('_ _a'+str(i)+': '+ty(t) for i,t in enumerate(ft['params']))+') throws -> '+ty(ft['returns'])+' {')
            values={}
            for bid in ids:
                b=blocks[bid]
                for q in b['parameters']: values[q['id']]=q['type']
                for oid in b['operations']:
                    r=operations[oid]['result']
                    if r: values[r['id']]=r['type']
            for key,t in values.items(): lines.append('  var '+var(key)+': '+ty(t)+' = '+('false' if types[t]['kind']=='bool' else '0'))
            for i,q in enumerate(entry['parameters']): lines.append('  '+var(q['id'])+' = _a'+str(i))
            lines += ['  var _pc = '+str(numbers[f['entry']]), '  while true {', '    switch _pc {']
            def edge(target,args,indent):
                params=blocks[target]['parameters']
                if len(params)==1: lines.append(indent+var(params[0]['id'])+' = '+var(args[0]))
                elif params: lines.append(indent+'('+', '.join(var(q['id']) for q in params)+') = ('+', '.join(map(var,args))+')')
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
                    elif code=='call': expr='try '+fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                    elif code=='div': expr='try _div'+types[result['type']]['kind'][1:]+'('+', '.join(map(var,ins))+')'
                    else: expr='('+var(ins[0])+' '+{'add':'&+','sub':'&-','mul':'&*','eq':'==','lt':'<'}[code]+' '+var(ins[1])+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr)
            lines += ['    default: fatalError("invalid program counter")', '    }', '  }', '}']
    return '\n'.join(lines)+'\n'
