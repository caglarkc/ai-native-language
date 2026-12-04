"""Restricted SysV assembly branches and accumulator flow lowered to P CFG."""
import re
import secrets
import shutil
import subprocess
from .codec import fail
from .schema_v02 import validate

_NAME=r'[A-Za-z_][A-Za-z0-9_]*'
_LABEL=r'[A-Za-z_.$][A-Za-z0-9_.$]*'


def import_amd64_cfg(source,*,signature,entry_name=None,program_id=None,clang=None,timeout=20):
    lines=[x.split('#',1)[0].strip() for x in source.splitlines()]
    lines=[x for x in lines if x]
    global_name=None;entry=None;blocks=[];labels={};current=None;finished=False
    def new_block(label=None):
        nonlocal current
        if len(blocks)>=1024: fail('RESOURCE_LIMIT','assembly CFG blocks')
        current={'labels':[],'instructions':[],'term':None};blocks.append(current)
        if label is not None: add_label(label)
    def add_label(label):
        if label in labels: fail('INVALID_PROGRAM','duplicate assembly label')
        labels[label]=len(blocks)-1;current['labels'].append(label)
    for line in lines:
        match=re.fullmatch(r'\.globl\s+('+_NAME+r')',line)
        if match and entry is None and global_name is None: global_name=match.group(1);continue
        if line=='.text' and entry is None: continue
        if entry is None and global_name and re.fullmatch(r'\.type\s+'+re.escape(global_name)+r'\s*,\s*@function',line): continue
        if entry is not None and re.fullmatch(r'\.size\s+'+re.escape(entry)+r'\s*,\s*\.-'+re.escape(entry),line): finished=True;continue
        if entry is not None and line=='.section .note.GNU-stack,"",@progbits': finished=True;continue
        if finished: fail('UNSUPPORTED_FEATURE','assembly trailing content')
        match=re.fullmatch('('+_LABEL+r'):',line)
        if match:
            label=match.group(1)
            if entry is None:
                if label!=global_name: fail('UNSUPPORTED_FEATURE','assembly entry')
                entry=label;new_block(label)
            elif current['term'] is not None or current['instructions']:
                new_block(label)
            else: add_label(label)
            continue
        if entry is None: fail('UNSUPPORTED_FEATURE','assembly instruction placement')
        if current['term'] is not None: new_block()
        if line in ('ret','retq'): current['term']=('return',);continue
        branch=re.fullmatch(r'(jmp|je|jne|jl|jge|jg|jle)\s+('+_LABEL+r')',line)
        if branch:
            op,target=branch.groups();current['term']=(op,target);continue
        current['instructions'].append(line)
    if entry is None or entry!=global_name or entry_name is not None and entry!=entry_name or not blocks: fail('UNSUPPORTED_FEATURE','assembly function')
    for block in blocks:
        if block['term'] and len(block['term'])==2 and block['term'][1] not in labels: fail('UNRESOLVED_BINDING','assembly branch target')
    issued=set()
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in issued: issued.add(value);return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident();params=[{'op':'input','id':ident(),'type':{'kind':t}} for t in signature['params']]
    input_nodes=params
    if signature['returns'] not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','assembly CFG return type')
    successors=[]
    for index,block in enumerate(blocks):
        term=block['term']
        if term is None:
            if index+1>=len(blocks): fail('UNSUPPORTED_FEATURE','assembly fallthrough')
            successors.append([index+1])
        elif term[0]=='return': successors.append([])
        elif term[0]=='jmp': successors.append([labels[term[1]]])
        else:
            if index+1>=len(blocks): fail('UNSUPPORTED_FEATURE','assembly conditional fallthrough')
            successors.append([labels[term[1]],index+1])
    reachable=set();pending=[0]
    while pending:
        index=pending.pop()
        if index in reachable: continue
        reachable.add(index);pending.extend(successors[index])
    if len(reachable)!=len(blocks): fail('UNSUPPORTED_FEATURE','unreachable assembly block')
    predecessors=[[] for _ in blocks]
    for index,edges in enumerate(successors):
        for target in edges: predecessors[target].append(index)
    defines=[any(re.match(r'mov[ql]\s+',line) for line in block['instructions']) for block in blocks]
    available=[True]*len(blocks);available[0]=False
    while True:
        updated=[False if i==0 else all(available[p] or defines[p] for p in predecessors[i]) for i in range(len(blocks))]
        if updated==available: break
        available=updated
    initial=ident();ids=[ident() for _ in blocks];registers=[ident() for _ in blocks];output=[]
    regs32=['%edi','%esi','%edx','%ecx','%r8d','%r9d'];regs64=['%rdi','%rsi','%rdx','%rcx','%r8','%r9']
    def argument(register,width):
        regs=regs32 if width==32 else regs64
        if register not in regs or regs.index(register)>=len(params): fail('UNSUPPORTED_FEATURE','assembly operand register')
        parameter=params[regs.index(register)];kind=parameter['type']['kind']
        if kind!=('i32' if width==32 else 'i64'): fail('UNSUPPORTED_FEATURE','assembly operand width')
        return parameter['id'],kind
    def constant(raw,kind,body,*,immediate32=False):
        if not re.fullmatch(r'-?(?:0|[1-9][0-9]*)',raw) or len(raw)>20: fail('UNSUPPORTED_FEATURE','assembly immediate')
        value=int(raw);bits=32 if kind=='i32' or immediate32 else 64
        if not -(1<<(bits-1))<=value<(1<<(bits-1)): fail('UNSUPPORTED_FEATURE','assembly immediate range')
        out=ident();body.append({'op':'const','id':out,'type':{'kind':kind},'value':str(value)});return out
    for index,block in enumerate(blocks):
        region=[];result=registers[index] if available[index] else None;comparison=None;instructions=block['instructions'];term=block['term']
        if term is None:
            if index+1>=len(blocks): fail('UNSUPPORTED_FEATURE','assembly fallthrough')
            term=('fallthrough',)
        for position,line in enumerate(instructions):
            cmp=re.fullmatch(r'cmp(l|q)\s+\$(-?(?:0|[1-9][0-9]*))\s*,\s*(%[a-z0-9]+)',line)
            if cmp:
                if comparison is not None or position!=len(instructions)-1 or term[0] not in ('je','jne','jl','jge','jg','jle'): fail('UNSUPPORTED_FEATURE','assembly flags lifetime')
                width=32 if cmp.group(1)=='l' else 64
                register=cmp.group(3);kind='i32' if width==32 else 'i64'
                if register==('%eax' if width==32 else '%rax'):
                    if result is None or signature['returns']!=kind: fail('UNRESOLVED_BINDING','assembly accumulator')
                    left=result
                else: left,kind=argument(register,width)
                right=constant(cmp.group(2),kind,region,immediate32=width==64)
                comparison=(left,right,kind);continue
            match=re.fullmatch(r'(mov|add|sub|imul)(l|q)\s+([^,\s]+)\s*,\s*(%eax|%rax)',line)
            if not match or comparison is not None: fail('UNSUPPORTED_FEATURE','assembly CFG instruction')
            op,suffix,operand,dest=match.groups();width=32 if suffix=='l' else 64;kind='i32' if width==32 else 'i64'
            if dest!=('%eax' if width==32 else '%rax') or signature['returns']!=kind: fail('UNSUPPORTED_FEATURE','assembly result width')
            if operand.startswith('$'): value=constant(operand[1:],kind,region,immediate32=op!='mov' and width==64)
            elif operand==dest:
                if result is None: fail('UNRESOLVED_BINDING','assembly accumulator')
                value=result
            else: value,_=argument(operand,width)
            if op=='mov': result=value
            else:
                if result is None: fail('UNRESOLVED_BINDING','assembly block result')
                out=ident();region.append({'op':{'add':'add','sub':'sub','imul':'mul'}[op],'id':out,'left':result,'right':value});result=out
        k=term[0]
        if k=='return':
            if result is None: fail('UNRESOLVED_BINDING','assembly block return')
            region.append({'op':'return','value':result});terminator={'kind':'yieldUnit'}
        elif k in ('jmp','fallthrough'):
            target=ids[labels[term[1]]] if k=='jmp' else ids[index+1]
            terminator={'kind':'jump','target':target,'args':[result if result is not None else initial]}
        else:
            if comparison is None or index+1>=len(blocks): fail('UNSUPPORTED_FEATURE','assembly conditional branch')
            left,right,_=comparison
            if k in ('jg','jle'): left,right=right,left
            condition=ident();region.append({'op':'eq' if k in ('je','jne') else 'lt','id':condition,'left':left,'right':right})
            if k in ('jne','jge','jle'):
                negated=ident();region.append({'op':'not','id':negated,'value':condition});condition=negated
            carried=[result if result is not None else initial]
            terminator={'kind':'branch','condition':condition,'trueTarget':ids[labels[term[1]]],'trueArgs':carried,'falseTarget':ids[index+1],'falseArgs':carried}
        output.append({'id':ids[index],'params':[{'id':registers[index],'type':{'kind':signature['returns']}}],'body':region,'term':terminator})
    output.sort(key=lambda b:b['id'])
    seed={'op':'const','id':initial,'type':{'kind':signature['returns']},'value':'0'}
    program={'programId':program_id,'revision':revision,'entryName':entry,'classes':[],'instructions':input_nodes+[seed,{'op':'cfgUnit','entry':ids[0],'args':[initial],'blocks':output}]}
    executable=clang or shutil.which('clang')
    if not executable: fail('UNSUPPORTED_FEATURE','clang unavailable')
    try: assembled=subprocess.run([executable,'--target=x86_64-unknown-linux-gnu','-c','-x','assembler','-o','/dev/null','-'],input=source.encode('ascii'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','assembler deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','assembler unavailable')
    if assembled.returncode: fail('INVALID_FORMAT','assembler rejected source')
    return validate(program)
