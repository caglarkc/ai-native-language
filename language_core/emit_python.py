"""Experimental portable-min Python lowering; independent verification pending."""
from .codec import fail
from .emission import validate_emittable

def emit_python(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}
    def var(x): return '_v'+x
    def fun(x): return 'f'+x
    lines=['class ArithmeticException(Exception):', '    pass', '', 'def _wrap(value, bits):', '    return (value + (1 << (bits - 1))) % (1 << bits) - (1 << (bits - 1))', '', 'def _div(a, b, bits):', '    if b == 0:', '        raise ArithmeticException()', '    q = abs(a) // abs(b)', '    return _wrap(-q if (a < 0) != (b < 0) else q, bits)', '']
    for m in p['modules']:
        for f in m['functions']:
            region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append('def '+fun(f['symbol'])+'('+', '.join('_a'+str(i) for i in range(len(entry['parameters'])))+'):')
            for i,q in enumerate(entry['parameters']): lines.append('    '+var(q['id'])+' = _a'+str(i))
            lines += ['    _pc = '+str(numbers[f['entry']]), '    while True:']
            def edge(target,args,indent):
                targetblock=blocks[target]; params=targetblock['parameters']
                if params: lines.append(indent+', '.join(var(q['id']) for q in params)+' = '+', '.join(var(x) for x in args))
                lines.append(indent+'_pc = '+str(numbers[target])); lines.append(indent+'continue')
            for index,bid in enumerate(ids):
                b=blocks[bid]; lines.append('        '+('if' if index==0 else 'elif')+' _pc == '+str(numbers[bid])+':')
                for oid in b['operations']+[b['terminator']]:
                    o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='            '
                    if code=='return': lines.append(indent+'return'+(' '+var(ins[0]) if ins else '')); continue
                    if code=='branch': edge(a['target'],ins,indent); continue
                    if code=='cond_branch':
                        n=a['trueCount']; lines.append(indent+'if '+var(ins[0])+':'); edge(a['trueTarget'],ins[1:1+n],indent+'    '); lines.append(indent+'else:'); edge(a['falseTarget'],ins[1+n:],indent+'    '); continue
                    if code=='const':
                        l=literals[a['literal']]; kind=types[l['type']]['kind']; value=l['value']
                        if kind=='bool': expr='True' if value else 'False'
                        elif kind in ('i32','i64'): expr=value
                        else: fail('UNSUPPORTED_FEATURE','Python emitter literal type')
                    elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                    elif code in ('eq','lt'): expr='('+var(ins[0])+(' == ' if code=='eq' else ' < ')+var(ins[1])+')'
                    else:
                        bits=types[result['type']]['kind'][1:]
                        if code=='div': expr='_div('+var(ins[0])+', '+var(ins[1])+', '+bits+')'
                        else: expr='_wrap('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*'}[code]+' '+var(ins[1])+', '+bits+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr)
            lines += ['        else:', '            raise RuntimeError("invalid program counter")', '']
    return '\n'.join(lines)+'\n'
