"""Experimental Rust primitive CFG lowering with explicit error results."""
from .codec import fail
from .emission import validate_emittable

def emit_rust(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; symbols={x['id']:x for x in p['symbols']}
    exported={sid for m in p['modules'] for sid in m['exports']}
    rt={'i32':'i32','i64':'i64','bool':'bool','unit':'()'}
    def ty(t):
        k=types[t]['kind']
        if k not in rt: fail('UNSUPPORTED_FEATURE','Rust emitter type')
        return rt[k]
    def var(x): return '_v'+x
    def fun(x): return 'f'+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k in ('i32','i64'): return k+'::MIN' if v==str(-(1<<(int(k[1:])-1))) else v+k
        fail('UNSUPPORTED_FEATURE','Rust emitter literal type')
    lines=['#[derive(Debug, Clone, Copy)]', 'pub enum ArithmeticException { DivisionByZero }', 'fn _div32(a: i32, b: i32) -> Result<i32, ArithmeticException> {', '  if b == 0 { Err(ArithmeticException::DivisionByZero) } else { Ok(a.wrapping_div(b)) }', '}', 'fn _div64(a: i64, b: i64) -> Result<i64, ArithmeticException> {', '  if b == 0 { Err(ArithmeticException::DivisionByZero) } else { Ok(a.wrapping_div(b)) }', '}']
    for m in p['modules']:
        for f in m['functions']:
            ft=types[symbols[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
            lines.append(('pub fn ' if f['symbol'] in exported else 'fn ')+fun(f['symbol'])+'('+', '.join('_a'+str(i)+': '+ty(t) for i,t in enumerate(ft['params']))+') -> Result<'+ty(ft['returns'])+', ArithmeticException> {')
            values={}
            for bid in ids:
                b=blocks[bid]
                for q in b['parameters']: values[q['id']]=q['type']
                for oid in b['operations']:
                    r=operations[oid]['result']
                    if r: values[r['id']]=r['type']
            for key,t in values.items(): lines.append('  let mut '+var(key)+': '+ty(t)+' = '+('false' if types[t]['kind']=='bool' else '0')+';')
            for i,q in enumerate(entry['parameters']): lines.append('  '+var(q['id'])+' = _a'+str(i)+';')
            lines += ['  let mut _pc: usize = '+str(numbers[f['entry']])+';', '  loop {', '    match _pc {']
            def edge(oid,target,args,indent):
                for i,(q,x) in enumerate(zip(blocks[target]['parameters'],args)): lines.append(indent+'let _tmp'+oid+'_'+str(i)+' = '+var(x)+';')
                for i,q in enumerate(blocks[target]['parameters']): lines.append(indent+var(q['id'])+' = _tmp'+oid+'_'+str(i)+';')
                lines.append(indent+'_pc = '+str(numbers[target])+';'); lines.append(indent+'continue;')
            for bid in ids:
                b=blocks[bid]; lines.append('      '+str(numbers[bid])+' => {')
                for oid in b['operations']+[b['terminator']]:
                    o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='        '
                    if code=='return': lines.append(indent+'return Ok('+ (var(ins[0]) if ins else '()') +');'); continue
                    if code=='branch': edge(oid,a['target'],ins,indent); continue
                    if code=='cond_branch':
                        n=a['trueCount']; lines.append(indent+'if '+var(ins[0])+' {'); edge(oid,a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(oid,a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                    if code=='const': expr=val(literals[a['literal']])
                    elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')?'
                    elif code=='div': expr='_div'+types[result['type']]['kind'][1:]+'('+', '.join(map(var,ins))+')?'
                    elif code in ('eq','lt'): expr='('+var(ins[0])+(' == ' if code=='eq' else ' < ')+var(ins[1])+')'
                    else: expr=var(ins[0])+'.wrapping_'+{'add':'add','sub':'sub','mul':'mul'}[code]+'('+var(ins[1])+')'
                    lines.append(indent+(var(result['id'])+' = ' if result else '')+expr+';')
                lines.append('      },')
            lines += ['      _ => panic!("invalid program counter"),', '    }', '  }', '}']
    return '\n'.join(lines)+'\n'
