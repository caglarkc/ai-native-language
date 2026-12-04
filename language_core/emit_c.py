"""Experimental C/C++ portable-min lowering using unsigned bit-pattern ABI.

A tagged PResult represents return or the supported division exception. Signed
arithmetic never invokes C signed-overflow or signed-division undefined behavior.
"""
from .codec import fail
from .emission import validate_emittable

def emit_c(p, *, cpp=False):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}; funcs=[f for m in p['modules'] for f in m['functions']]
    exported={sid for m in p['modules'] for sid in m['exports']}
    value_types={q['id']:q['type'] for b in p['blocks'] for q in b['parameters']}
    value_types.update({o['result']['id']:o['result']['type'] for o in p['operations'] if o['result'] is not None})
    ct={'i32':'uint32_t','i64':'uint64_t','bool':'bool'}
    def ty(t):
        k=types[t]['kind']
        if k not in ct: fail('UNSUPPORTED_FEATURE','C emitter type')
        return ct[k]
    def var(x): return '_v'+x
    def fun(x): return 'f'+x
    def result(error,value): return ('PResult{' if cpp else '(PResult){')+error+', '+value+'}'
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k in ('i32','i64'):
            bits=int(k[1:]); return 'UINT'+str(bits)+'_C('+str(int(v)%(1<<bits))+')'
        fail('UNSUPPORTED_FEATURE','C emitter literal type')
    lines=['#include <stdint.h>','#include <stdbool.h>','typedef struct { bool threw; uint64_t value; } PResult;']
    for bits in (32,64):
        t='uint'+str(bits)+'_t'; sign='UINT'+str(bits)+'_C('+str(1<<(bits-1))+')'; zero='UINT'+str(bits)+'_C(0)'
        lines += ['static PResult _div'+str(bits)+'('+t+' a, '+t+' b) {', '  if (b == 0) return '+result('true','0')+';', '  bool negative = ((a ^ b) & '+sign+') != 0;', '  '+t+' x = (a & '+sign+') ? ('+t+')('+zero+' - a) : a;', '  '+t+' y = (b & '+sign+') ? ('+t+')('+zero+' - b) : b;', '  '+t+' q = x / y;', '  if (negative) q = ('+t+')('+zero+' - q);', '  return '+result('false','q')+';', '}']
    def signature(f):
        ft=types[symbols[f['symbol']]['type']]
        args=', '.join(ty(t)+' _a'+str(i) for i,t in enumerate(ft['params']))
        return ('' if f['symbol'] in exported else 'static ')+'PResult '+fun(f['symbol'])+'('+ (args if args else 'void')+')'
    for f in funcs: lines.append(signature(f)+';')
    for f in funcs:
        region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
        lines.append(signature(f)+' {'); values={}
        for bid in ids:
            b=blocks[bid]
            for q in b['parameters']: values[q['id']]=q['type']
            for oid in b['operations']:
                r=operations[oid]['result']
                if r: values[r['id']]=r['type']
        for key,t in values.items(): lines.append('  '+ty(t)+' '+var(key)+' = 0; (void)'+var(key)+';')
        for i,q in enumerate(entry['parameters']): lines.append('  '+var(q['id'])+' = _a'+str(i)+';')
        lines += ['  int _pc = '+str(numbers[f['entry']])+';', '  for (;;) {', '    switch (_pc) {']
        def edge(oid,target,args,indent):
            for i,(q,x) in enumerate(zip(blocks[target]['parameters'],args)): lines.append(indent+ty(q['type'])+' _tmp'+oid+'_'+str(i)+' = '+var(x)+';')
            for i,q in enumerate(blocks[target]['parameters']): lines.append(indent+var(q['id'])+' = _tmp'+oid+'_'+str(i)+';')
            lines.append(indent+'_pc = '+str(numbers[target])+';'); lines.append(indent+'continue;')
        for bid in ids:
            b=blocks[bid]; lines.append('      case '+str(numbers[bid])+': {')
            for oid in b['operations']+[b['terminator']]:
                o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; r=o['result']; indent='        '
                if code=='return': lines.append(indent+'return '+result('false',var(ins[0]) if ins else '0')+';'); continue
                if code=='branch': edge(oid,a['target'],ins,indent); continue
                if code=='cond_branch':
                    n=a['trueCount']; lines.append(indent+'if ('+var(ins[0])+') {'); edge(oid,a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(oid,a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                if code in ('call','div'):
                    expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')' if code=='call' else '_div'+types[r['type']]['kind'][1:]+'('+', '.join(map(var,ins))+')'
                    tmp='_call'+oid; lines.append(indent+'PResult '+tmp+' = '+expr+';'); lines.append(indent+'if ('+tmp+'.threw) return '+tmp+';')
                    if r: lines.append(indent+var(r['id'])+' = ('+ty(r['type'])+')'+tmp+'.value;')
                    continue
                if code=='const': expr=val(literals[a['literal']])
                elif code=='lt':
                    inp_type=value_types[ins[0]]
                    bits=int(types[inp_type]['kind'][1:]); sign='UINT'+str(bits)+'_C('+str(1<<(bits-1))+')'; expr='(('+var(ins[0])+' ^ '+sign+') < ('+var(ins[1])+' ^ '+sign+'))'
                else: expr='('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*','eq':'=='}[code]+' '+var(ins[1])+')'
                lines.append(indent+var(r['id'])+' = '+expr+';')
            lines.append('      }')
        lines += ['      default: return '+result('true','0')+';', '    }', '  }', '}']
    return '\n'.join(lines)+'\n'

def emit_cpp(p): return emit_c(p,cpp=True)
