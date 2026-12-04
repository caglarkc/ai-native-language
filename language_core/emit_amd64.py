"""Experimental x86-64 SysV integer CFG lowering (GNU assembler syntax).

ABI: P integers/bools occupy the normal first six integer argument registers;
return uses RAX for value bits and RDX for error (0 success, 1 division by zero).
No stack arguments, ref values, external calls or non-SysV targets are supported.
"""
from .codec import fail
from .emission import validate_emittable

def emit_amd64(p):
    validate_emittable(p)
    types={x['id']:x for x in p['types']}; lits={x['id']:x for x in p['literals']}; ops={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}; syms={x['id']:x for x in p['symbols']}; funcs=[f for m in p['modules'] for f in m['functions']]
    exported={sid for m in p['modules'] for sid in m['exports']}
    registers64=['%rdi','%rsi','%rdx','%rcx','%r8','%r9']; registers32=['%edi','%esi','%edx','%ecx','%r8d','%r9d']
    def fun(x): return 'f'+x
    lines=['.text']
    for f in funcs:
        ft=types[syms[f['symbol']]['type']]; region=next(x for x in p['regions'] if x['id']==f['regions'][0]); ids=region['blocks']; entry=blocks[f['entry']]
        if len(ft['params'])>6: fail('UNSUPPORTED_FEATURE','AMD64 stack arguments')
        for t in ft['params']+[ft['returns']]:
            if types[t]['kind'] not in ('bool','i32','i64','unit'): fail('UNSUPPORTED_FEATURE','AMD64 type')
        values={}
        for bid in ids:
            b=blocks[bid]
            for q in b['parameters']: values[q['id']]=q['type']
            for oid in b['operations']:
                r=ops[oid]['result']
                if r: values[r['id']]=r['type']
        slots={v: -8*(i+1) for i,v in enumerate(values)}; max_args=max((len(blocks[bid]['parameters']) for bid in ids),default=0); temps=[-8*(len(slots)+i+1) for i in range(max_args)]; frame=((len(slots)+max_args)*8+15)//16*16; prefix='.L'+f['symbol']; end=prefix+'_exit'
        def kind(v): return types[values[v]]['kind']
        def slot(v): return str(slots[v])+'(%rbp)'
        def load(v, reg64='%rax', reg32='%eax'):
            lines.append('  mov'+('q' if kind(v)=='i64' else 'l')+' '+slot(v)+', '+(reg64 if kind(v)=='i64' else reg32))
        def save(v): lines.append('  mov'+('q %rax, ' if kind(v)=='i64' else 'l %eax, ')+slot(v))
        def edge(target,args):
            for i,v in enumerate(args): load(v); lines.append('  movq %rax, '+str(temps[i])+'(%rbp)')
            for i,q in enumerate(blocks[target]['parameters']):
                lines.append('  movq '+str(temps[i])+'(%rbp), %rax'); save(q['id'])
            lines.append('  jmp '+prefix+'_b'+target)
        if f['symbol'] in exported: lines.append('.globl '+fun(f['symbol']))
        lines += ['.type '+fun(f['symbol'])+', @function',fun(f['symbol'])+':','  pushq %rbp','  movq %rsp, %rbp']
        if frame: lines.append('  subq $'+str(frame)+', %rsp')
        for i,q in enumerate(entry['parameters']): lines.append('  mov'+('q '+registers64[i] if kind(q['id'])=='i64' else 'l '+registers32[i])+', '+slot(q['id']))
        lines.append('  jmp '+prefix+'_b'+f['entry'])
        for bid in ids:
            b=blocks[bid]; lines.append(prefix+'_b'+bid+':')
            for oid in b['operations']+[b['terminator']]:
                o=ops[oid]; code=o['opcode']; a=o['attributes']; ins=o['inputs']; result=o['result']; rid=result['id'] if result else None
                if code=='return':
                    if ins: load(ins[0])
                    else: lines.append('  xorl %eax, %eax')
                    lines += ['  xorl %edx, %edx', '  jmp '+end]; continue
                if code=='branch': edge(a['target'],ins); continue
                if code=='cond_branch':
                    n=a['trueCount']; load(ins[0]); lines += ['  testl %eax, %eax','  jz '+prefix+'_false'+oid]; edge(a['trueTarget'],ins[1:1+n]); lines.append(prefix+'_false'+oid+':'); edge(a['falseTarget'],ins[1+n:]); continue
                if code=='const':
                    l=lits[a['literal']]; k=types[l['type']]['kind']; v=l['value']
                    if k=='bool': value=1 if v else 0
                    elif k in ('i32','i64'): value=int(v)%(1<<int(k[1:]))
                    else: fail('UNSUPPORTED_FEATURE','AMD64 literal type')
                    lines.append('  movabsq $'+str(value)+', %rax'); save(rid); continue
                if code=='call':
                    if len(ins)>6: fail('UNSUPPORTED_FEATURE','AMD64 stack arguments')
                    for i,v in enumerate(ins): load(v,registers64[i],registers32[i])
                    lines += ['  call '+fun(a['callee']), '  testq %rdx, %rdx', '  jnz '+end]
                    if rid: save(rid)
                    continue
                load(ins[0]); wide=kind(ins[0])=='i64'; suffix='q' if wide else 'l'; left='%rax' if wide else '%eax'; right='%rcx' if wide else '%ecx'
                load(ins[1],'%rcx','%ecx')
                if code in ('add','sub','mul'):
                    lines.append('  '+{'add':'add','sub':'sub','mul':'imul'}[code]+suffix+' '+right+', '+left)
                elif code in ('eq','lt'):
                    lines += ['  cmp'+suffix+' '+right+', '+left, '  '+('sete' if code=='eq' else 'setl')+' %al', '  movzbl %al, %eax']
                elif code=='div':
                    special=prefix+'_min'+oid; done=prefix+'_divdone'+oid; minimum=-(1<<(63 if wide else 31))
                    lines += ['  test'+suffix+' '+right+', '+right,'  jz '+prefix+'_zero', '  cmp'+suffix+' $-1, '+right, '  jne '+special, '  movabsq $'+str(minimum)+', %r11', '  cmp'+suffix+' '+('%r11' if wide else '%r11d')+', '+left, '  je '+done, special+':', '  '+('cqto' if wide else 'cltd'), '  idiv'+suffix+' '+right, done+':']
                else: fail('UNSUPPORTED_FEATURE','AMD64 opcode')
                save(rid)
        lines += [prefix+'_zero:', '  movq $1, %rdx', '  xorl %eax, %eax',end+':','  leave','  ret', '.size '+fun(f['symbol'])+', .-'+fun(f['symbol'])]
    lines.append('.section .note.GNU-stack,"",@progbits')
    return '\n'.join(lines)+'\n'
