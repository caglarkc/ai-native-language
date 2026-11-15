"""Experimental C11/C++ source lowering for primitive P/0.2 regions.

Requires two's-complement exact-width integer types. Rich values and effects
are explicitly rejected; the generated ABI is experimental.
"""
from .codec import fail
from .schema_v02 import materialize
from .values_v02 import Type


def emit_c(program, *, cpp=False):
    if type(cpp) is not bool: fail('INVALID_FORMAT','C++ option')
    classes,instructions=materialize(program)
    if classes: fail('UNSUPPORTED_FEATURE','C 0.2 classes')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    inputs=[op for op in instructions if op['op']=='input']
    names={'bool':'bool','i32':'int32_t','i64':'int64_t','unit':'void'}
    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE','C 0.2 type')
        return names[t.kind]
    def v(key): return '_v'+key
    def terminal(region):
        if not region: return False
        op=region[-1]
        return op['op'] in ('return','returnUnit') or op['op']=='if' and terminal(op['then']) and terminal(op['else'])
    sequence=0
    def lower(region,scope,indent,*,top=False,required=False,returns=None):
        nonlocal sequence
        out=[]
        def guard(level):
            if top: return level+'if (_ctx->error) return _zero();'
            if returns.kind=='unit': return level+'if (_ctx->error) return;'
            return level+'if (_ctx->error) return 0;'
        for index,op in enumerate(region):
            kind=op['op']
            if kind in ('function','input'):
                if not top: fail('UNSUPPORTED_FEATURE','C 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type'];typename(op['type'])
                continue
            if kind in ('return','returnUnit'):
                if index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C 0.2 nonterminal return')
                if top:
                    if kind=='return':
                        t=scope[op['value']];out.append(indent+'return _value_'+{'bool':'b','i32':'i','i64':'l'}[t.kind]+'('+v(op['value'])+');')
                    else: out.append(indent+'return _zero();')
                else: out.append(indent+('return '+v(op['value'])+';' if kind=='return' else 'return;'))
                continue
            if kind=='if':
                if terminal(op['then']) and terminal(op['else']) and index!=len(region)-1: fail('UNSUPPORTED_FEATURE','C 0.2 unreachable continuation')
                out.append(indent+'if ('+v(op['condition'])+') {');out.extend(lower(op['then'],dict(scope),indent+'  ',top=top,returns=returns));out.append(indent+'} else {');out.extend(lower(op['else'],dict(scope),indent+'  ',top=top,returns=returns));out.append(indent+'}');continue
            if kind=='loop':
                sequence+=1;uid=str(sequence);local=dict(scope)
                for item in op['state']:
                    t=scope[item['initial']];local[item['id']]=t;out.append(indent+typename(t)+' '+v(item['id'])+' = '+v(item['initial'])+';')
                if terminal(op['condition']): fail('UNSUPPORTED_FEATURE','C 0.2 unconditional loop condition completion')
                out.append(indent+'while (true) {');out.extend(lower(op['condition'],local,indent+'  ',top=top,returns=returns));out.append(indent+'  if (!'+v(op['test'])+') break;')
                body_scope=dict(local);out.extend(lower(op['body'],body_scope,indent+'  ',top=top,returns=returns))
                if not terminal(op['body']):
                    for i,(item,value) in enumerate(zip(op['state'],op['next'])): out.append(indent+'  '+typename(local[item['id']])+' _next'+uid+'_'+str(i)+' = '+v(value)+';')
                    for i,item in enumerate(op['state']): out.append(indent+'  '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                out.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t;out.append(indent+typename(t)+' '+v(item['result'])+' = '+v(item['id'])+';')
                continue
            if kind in ('cfg','cfgUnit'):
                sequence+=1;uid=str(sequence);blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                if not any(b['term']['kind'] in ('yield','yieldUnit') and not terminal(b['body']) for b in op['blocks']): fail('UNSUPPORTED_FEATURE','C 0.2 CFG without normal exit')
                for block in op['blocks']:
                    for param in block['params']: out.append(indent+typename(param['type'])+' '+v(param['id'])+' = 0;')
                if kind=='cfg': out.append(indent+typename(op['type'])+' '+v(op['id'])+' = 0;')
                def edge(target,args,level):
                    params=blocks[target]['params'];lines=[]
                    for i,(param,arg) in enumerate(zip(params,args)): lines.append(level+typename(param['type'])+' _edge'+uid+'_'+str(i)+' = '+v(arg)+';')
                    for i,param in enumerate(params): lines.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.extend([level+'_pc'+uid+' = '+str(numbers[target])+';',level+'continue;']);return lines
                for param,arg in zip(blocks[op['entry']]['params'],op['args']): out.append(indent+v(param['id'])+' = '+v(arg)+';')
                out.extend([indent+'int _pc'+uid+' = '+str(numbers[op['entry']])+';',indent+'while (true) {',indent+'  switch (_pc'+uid+') {'])
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']});out.append(indent+'    case '+str(numbers[block['id']])+': {');out.extend(lower(block['body'],local,indent+'      ',top=top,returns=returns));term=block['term'];level=indent+'      '
                    if terminal(block['body']): pass
                    elif term['kind']=='yield': out.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'goto _end'+uid+';'])
                    elif term['kind']=='yieldUnit': out.append(level+'goto _end'+uid+';')
                    elif term['kind']=='jump': out.extend(edge(term['target'],term['args'],level))
                    else:
                        out.append(level+'if ('+v(term['condition'])+') {');out.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '));out.append(level+'} else {');out.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '));out.append(level+'}')
                    out.append(indent+'    }')
                out.extend([indent+'    default: abort();',indent+'  }',indent+'}',indent+'_end'+uid+':;'])
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            checked=False
            if kind=='const':
                t=op['type'];typename(t);value=op['value'];expression=('true' if value else 'false') if t.kind=='bool' else ('INT64_MIN' if value==-(1<<63) else str(value)+'LL') if t.kind=='i64' else ('INT32_MIN' if value==-(1<<31) else str(value))
            elif kind=='not': t=Type('bool');expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','eq','lt'):
                operand=scope[op['left']];typename(operand);t=Type('bool') if kind in ('eq','lt') else operand
                expression=('_'+kind+operand.kind[1:]+'('+('_ctx, ' if kind=='div' else '')+v(op['left'])+', '+v(op['right'])+')') if kind in ('add','sub','mul','div') else v(op['left'])+' '+{'eq':'==','lt':'<'}[kind]+' '+v(op['right']);checked=kind=='div'
            elif kind in ('call','callUnit'):
                t=functions[op['callee']]['returns'];typename(t);expression='_f'+op['callee']+'(_ctx'+''.join(', '+v(x) for x in op['args'])+')';checked=True
                if kind=='callUnit': out.extend([indent+expression+';',guard(indent)]);continue
            else: fail('UNSUPPORTED_FEATURE','C 0.2 operation '+kind)
            scope[op['id']]=t;out.append(indent+typename(t)+' '+v(op['id'])+' = '+expression+';')
            if checked: out.append(guard(indent))
        if required and not terminal(region): fail('UNSUPPORTED_FEATURE','C 0.2 explicit terminal return required')
        return out
    lines=['#include <stdbool.h>','#include <stdint.h>','#include <limits.h>','#include <stdlib.h>','#include <string.h>',
           '#if INT32_MIN != (-2147483647 - 1) || INT64_MIN != (-9223372036854775807LL - 1)', '#error two_complement_required', '#endif',
           'typedef struct { const char *error; } Context;', 'typedef struct { int tag; union { bool b; int32_t i; int64_t l; } data; } Value;', 'typedef struct { const char *error; Value value; } Result;', 'static Value _zero(void) { Value v; memset(&v,0,sizeof v); return v; }', 'static Value _value_b(bool x) { Value v=_zero(); v.tag=1; v.data.b=x; return v; }', 'static Value _value_i(int32_t x) { Value v=_zero(); v.tag=2; v.data.i=x; return v; }', 'static Value _value_l(int64_t x) { Value v=_zero(); v.tag=3; v.data.l=x; return v; }']
    for bits in ('32','64'):
        lines.append('static int'+bits+'_t _bits'+bits+'(uint'+bits+'_t x) { int'+bits+'_t r; memcpy(&r,&x,sizeof r); return r; }')
        for kind,symbol in (('add','+'),('sub','-'),('mul','*')): lines.append('static int'+bits+'_t _'+kind+bits+'(int'+bits+'_t a,int'+bits+'_t b) { return _bits'+bits+'((uint'+bits+'_t)a '+symbol+' (uint'+bits+'_t)b); }')
        lines.append('static int'+bits+'_t _div'+bits+'(Context *c,int'+bits+'_t a,int'+bits+'_t b) { if (!b) { c->error="java.lang.ArithmeticException"; return 0; } if (a==INT'+bits+'_MIN && b == -1) return INT'+bits+'_MIN; return a/b; }')
    for fn in functions.values():
        params=['Context *_ctx']+[typename(p['type'])+' '+v(p['id']) for p in fn['params']]
        lines.append('static '+typename(fn['returns'])+' _f'+fn['id']+'('+', '.join(params)+');')
    for fn in functions.values():
        scope={p['id']:p['type'] for p in fn['params']};params=['Context *_ctx']+[typename(p['type'])+' '+v(p['id']) for p in fn['params']]
        lines.append('static '+typename(fn['returns'])+' _f'+fn['id']+'('+', '.join(params)+') {');lines.extend(lower(fn['body'],scope,'  ',required=True,returns=fn['returns']));lines.append('}')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs];values=', '.join(v(op['id']) for op in inputs)
    lines.append('static Value _execute(Context *_ctx'+''.join(', '+a for a in args)+') {');lines.extend(lower(instructions,{},'  ',top=True,required=True));lines.append('}')
    if cpp: lines.append('extern "C" {')
    lines.extend(['Result run('+(', '.join(args) if args else 'void')+') {', '  Context ctx = {0};', '  Value value = _execute(&ctx'+(' , '+values if values else '')+');', '  Result result = {ctx.error, value}; return result;', '}'])
    if cpp: lines.append('}')
    return '\n'.join(lines)+'\n'


def emit_cpp(program): return emit_c(program,cpp=True)
