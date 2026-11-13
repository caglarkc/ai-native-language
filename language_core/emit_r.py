"""Experimental R scalar portable-min lowering; requires the gmp package."""
from .codec import fail
from .emission import validate_emittable

def emit_r(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; funcs=[f for m in p['modules'] for f in m['functions']]
    exported={sid for m in p['modules'] for sid in m['exports']}
    def var(x): return '.v'+x
    def fun(x): return 'f'+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'TRUE' if v else 'FALSE'
        if k in ('i32','i64'): return 'gmp::as.bigz("'+v+'")'
        fail('UNSUPPORTED_FEATURE','R emitter literal type')
    lines=['local({', '  if (!requireNamespace("gmp", quietly = TRUE)) stop("gmp package required")', '  .wrap <- function(x, bits) {', '    modulus <- gmp::as.bigz(2)^bits; half <- gmp::as.bigz(2)^(bits - 1L)', '    ((x + half) %% modulus) - half', '  }', '  .div <- function(a, b, bits) {', '    if (b == 0) stop(structure(list(message="division by zero"), class=c("ArithmeticException", "error", "condition")))', '    q <- abs(a) %/% abs(b)', '    if ((a < 0) != (b < 0)) q <- -q', '    .wrap(q, bits)', '  }']
    for f in funcs:
        region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
        lines.append('  '+fun(f['symbol'])+' <- function('+', '.join('.a'+str(i) for i in range(len(entry['parameters'])))+') {')
        for i,q in enumerate(entry['parameters']): lines.append('    '+var(q['id'])+' <- .a'+str(i))
        lines += ['    .pc <- '+str(numbers[f['entry']])+'L', '    repeat {']
        def edge(oid,target,args,indent):
            params=blocks[target]['parameters']
            if params: lines.append(indent+'.tmp'+oid+' <- list('+', '.join(map(var,args))+')')
            for i,q in enumerate(params): lines.append(indent+var(q['id'])+' <- .tmp'+oid+'[['+str(i+1)+'L]]')
            lines.append(indent+'.pc <- '+str(numbers[target])+'L'); lines.append(indent+'next')
        value_types={q['id']:q['type'] for b in p['blocks'] for q in b['parameters']}; value_types.update({o['result']['id']:o['result']['type'] for o in p['operations'] if o['result'] is not None})
        for index,bid in enumerate(ids):
            b=blocks[bid]; lines.append('      '+('if' if index==0 else 'else if')+' (.pc == '+str(numbers[bid])+'L) {')
            for oid in b['operations']+[b['terminator']]:
                o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='        '
                if code=='return': lines.append(indent+'return('+ (var(ins[0]) if ins else 'NULL') +')'); continue
                if code=='branch': edge(oid,a['target'],ins,indent); continue
                if code=='cond_branch':
                    n=a['trueCount']; lines.append(indent+'if ('+var(ins[0])+') {'); edge(oid,a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'} else {'); edge(oid,a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'}'); continue
                if code=='const': expr=val(literals[a['literal']])
                elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                elif code=='div': expr='.div('+', '.join(map(var,ins))+', '+types[result['type']]['kind'][1:]+'L)'
                elif code in ('eq','lt'):
                    kind=types[value_types[ins[0]]]['kind']
                    if kind not in ('bool','i32','i64'): fail('UNSUPPORTED_FEATURE','R equality type')
                    expr='as.logical('+var(ins[0])+(' == ' if code=='eq' else ' < ')+var(ins[1])+')'
                else: expr='.wrap('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*'}[code]+' '+var(ins[1])+', '+types[result['type']]['kind'][1:]+'L)'
                lines.append(indent+(var(result['id'])+' <- ' if result else '')+expr)
            lines.append('      }')
        lines += ['      else stop("invalid program counter")', '    }', '  }']
    lines.append('  list('+', '.join(fun(f['symbol'])+' = '+fun(f['symbol']) for f in funcs if f['symbol'] in exported)+')')
    lines.append('})')
    return ('\n'.join(lines)+'\n').replace('      }\n      else', '      } else')
