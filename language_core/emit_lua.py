"""Experimental Lua 5.5 integer CFG lowering; 64-bit integer runtime required."""
from .codec import fail
from .emission import validate_emittable

def emit_lua(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; literals={x['id']:x for x in p['literals']}; operations={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; funcs=[f for m in p['modules'] for f in m['functions']]
    exported={sid for m in p['modules'] for sid in m['exports']}
    def var(x): return '_v'+x
    def fun(x): return 'f'+x
    def val(l):
        k=types[l['type']]['kind']; v=l['value']
        if k=='bool': return 'true' if v else 'false'
        if k in ('i32','i64'): return 'math.mininteger' if v=='-9223372036854775808' else v
        fail('UNSUPPORTED_FEATURE','Lua emitter literal type')
    lines=['if math.maxinteger ~= 9223372036854775807 then error("64-bit Lua integers required") end', 'local function _wrap32(x) return ((x + 0x80000000) & 0xffffffff) - 0x80000000 end', 'local function _div(a,b,bits)', '  if b == 0 then error({kind="ArithmeticException"}) end', '  if a == math.mininteger and b == -1 then return math.mininteger end', '  local q = a // b', '  if a % b ~= 0 and ((a < 0) ~= (b < 0)) then q = q + 1 end', '  if bits == 32 then return _wrap32(q) end', '  return q', 'end']
    if funcs: lines.append('local '+', '.join(fun(f['symbol']) for f in funcs))
    for f in funcs:
        region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; numbers={b:i for i,b in enumerate(ids)}; entry=blocks[f['entry']]
        lines.append(fun(f['symbol'])+' = function('+', '.join('_a'+str(i) for i in range(len(entry['parameters'])))+')')
        values={}
        for bid in ids:
            b=blocks[bid]
            for q in b['parameters']: values[q['id']]=q['type']
            for oid in b['operations']:
                r=operations[oid]['result']
                if r: values[r['id']]=r['type']
        if len(values)+len(funcs)+len(entry['parameters'])>180: fail('RESOURCE_LIMIT','Lua local variable limit')
        if values: lines.append('  local '+', '.join(map(var,values)))
        for i,q in enumerate(entry['parameters']): lines.append('  '+var(q['id'])+' = _a'+str(i))
        lines += ['  local _pc = '+str(numbers[f['entry']]), '  while true do', '    repeat']
        def edge(target,args,indent):
            params=blocks[target]['parameters']
            if params: lines.append(indent+', '.join(var(q['id']) for q in params)+' = '+', '.join(map(var,args)))
            lines.append(indent+'_pc = '+str(numbers[target])); lines.append(indent+'break')
        for index,bid in enumerate(ids):
            b=blocks[bid]; lines.append('      '+('if' if index==0 else 'elseif')+' _pc == '+str(numbers[bid])+' then')
            for oid in b['operations']+[b['terminator']]:
                o=operations[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; indent='        '
                if code=='return': lines.append(indent+'return'+(' '+var(ins[0]) if ins else '')); continue
                if code=='branch': edge(a['target'],ins,indent); continue
                if code=='cond_branch':
                    n=a['trueCount']; lines.append(indent+'if '+var(ins[0])+' then'); edge(a['trueTarget'],ins[1:1+n],indent+'  '); lines.append(indent+'else'); edge(a['falseTarget'],ins[1+n:],indent+'  '); lines.append(indent+'end'); continue
                if code=='const': expr=val(literals[a['literal']])
                elif code=='call': expr=fun(a['callee'])+'('+', '.join(map(var,ins))+')'
                elif code=='div': expr='_div('+', '.join(map(var,ins))+', '+types[result['type']]['kind'][1:]+')'
                else:
                    expr='('+var(ins[0])+' '+{'add':'+','sub':'-','mul':'*','eq':'==','lt':'<'}[code]+' '+var(ins[1])+')'
                    if code in ('add','sub','mul') and types[result['type']]['kind']=='i32': expr='_wrap32('+expr+')'
                lines.append(indent+(var(result['id'])+' = ' if result else '')+expr)
        lines += ['      else', '        error("invalid program counter")', '      end', '    until true', '  end', 'end']
    lines.append('return {'+', '.join(fun(f['symbol'])+' = '+fun(f['symbol']) for f in funcs if f['symbol'] in exported)+'}')
    return '\n'.join(lines)+'\n'
