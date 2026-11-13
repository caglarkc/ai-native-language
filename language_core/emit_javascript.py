"""Experimental Node JavaScript portable-min lowering using BigInt."""
from .codec import fail
from .emission import validate_emittable

def emit_javascript(p, *, typescript=False):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; names=[]
    exported={sid for m in p['modules'] for sid in m['exports']}
    def var(x): return '_v'+x
    def fun(x): return 'f'+x
    div_signature='function _div(a: bigint, b: bigint, bits: number): bigint {' if typescript else 'function _div(a, b, bits) {'
    lines=['class ArithmeticException extends Error {}', div_signature, '  if (b === 0n) throw new ArithmeticException();', '  return BigInt.asIntN(bits, a / b);', '}']
    for m in p['modules']:
        for f in m['functions']:
            name=fun(f['symbol']);
            if f['symbol'] in exported: names.append(name)
            region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            def ts_type(t):
                kind=types[t]['kind']
                if kind=='bool': return 'boolean'
                if kind in ('i32','i64'): return 'bigint'
                fail('UNSUPPORTED_FEATURE','TypeScript emitter type')
            args=[]
            for i,q in enumerate(entry['parameters']): args.append('_a'+str(i)+(': '+ts_type(q['type']) if typescript else ''))
            lines.append('function '+name+'('+', '.join(args)+') {')
            values={}
            for bid in ids:
                b=blocks[bid]
                for q in b['parameters']: values[q['id']]=q['type']
                for oid in b['operations']:
                    r=operations[oid]['result']
                    if r: values[r['id']]=r['type']
            if typescript:
                for key,t in values.items(): lines.append('  let '+var(key)+': '+ts_type(t)+' = '+('false' if ts_type(t)=='boolean' else '0n')+';')
            elif values: lines.append('  let '+', '.join(map(var,values))+';')
            for i,q in enumerate(entry['parameters']): lines.append('  '+var(q['id'])+' = _a'+str(i)+';')
            lines += ['  let _pc = '+str(numbers[f['entry']])+';', '  while (true) {', '    switch (_pc) {']
            def edge(target,args,indent):
                params=blocks[target]['parameters']
                if params: lines.append(indent+'['+', '.join(var(q['id']) for q in params)+'] = ['+', '.join(map(var,args))+'];')
                lines.append(indent+'_pc = '+str(numbers[target])+';'); lines.append(indent+'continue;')
            for bid in ids:
                b=blocks[bid]; lines.append('      case '+str(numbers[bid])+': {')
                for oid in b['operations']+[b['terminator']]:
                    o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='        '
                    if code=='return': lines.append(indent+'return'+(' '+var(ins[0]) if ins else '')+';'); continue
                    if code=='branch': edge(a['target'],ins,indent); continue
                    if code=='cond_branch':
                        n=a['trueCount']; lines.append(indent+'if ('+var(ins[0])+') {'); edge(a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                    if code=='const':
                        l=literals[a['literal']]; kind=types[l['type']]['kind']; value=l['value']
                        if kind=='bool': expr='true' if value else 'false'
                        elif kind in ('i32','i64'): expr=value+'n'
                        else: fail('UNSUPPORTED_FEATURE','JavaScript emitter literal type')
                    elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                    elif code in ('eq','lt'): expr='('+var(ins[0])+(' === ' if code=='eq' else ' < ')+var(ins[1])+')'
                    else:
                        bits=types[result['type']]['kind'][1:]
                        if code=='div': expr='_div('+var(ins[0])+', '+var(ins[1])+', '+bits+')'
                        else: expr='BigInt.asIntN('+bits+', '+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*'}[code]+' '+var(ins[1])+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr+';')
                lines.append('      }')
            lines += ['      default: throw new Error("invalid program counter");', '    }', '  }', '}']
    if typescript: lines.append('export {ArithmeticException'+''.join(', '+n for n in names)+'};')
    else: lines.append('module.exports = {ArithmeticException'+''.join(', '+n for n in names)+'};')
    return '\n'.join(lines)+'\n'

def emit_typescript(p):
    return emit_javascript(p, typescript=True)
