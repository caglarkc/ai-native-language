"""Bounded GNU x86-64 SysV scalar assembly source profile for P/0.2.

The caller supplies an ABI signature. One straight-line register-only function
is accepted; memory, flags as results, stack, control flow, calls and external
symbols are rejected. The local clang assembler validates the accepted source.
"""
import re
import secrets
import shutil
import subprocess
from .codec import fail
from .schema_v02 import validate

_NAME=r'[A-Za-z_][A-Za-z0-9_]*'


def import_amd64(source,*,signature,entry_name=None,program_id=None,clang=None,timeout=20):
    if not isinstance(source,str): fail('INVALID_FORMAT','assembly source')
    try: raw=source.encode('ascii')
    except UnicodeError: fail('UNSUPPORTED_FEATURE','assembly source characters')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','assembly source size')
    if not isinstance(signature,dict) or set(signature)!={'params','returns'} or not isinstance(signature['params'],list) or len(signature['params'])>6 or any(x not in ('i32','i64','bool') for x in signature['params']) or signature['returns'] not in ('i32','i64','bool'): fail('INVALID_FORMAT','assembly signature')
    lines=[x.split('#',1)[0].strip() for x in source.splitlines()];lines=[x for x in lines if x]
    if any(re.match(r'(?:j(?:mp|e|ne|l|ge|g|le))\s+',line) or re.fullmatch(r'\.L[A-Za-z0-9_.$]*:',line) for line in lines):
        from .import_amd64_cfg_v02 import import_amd64_cfg
        return import_amd64_cfg(source,signature=signature,entry_name=entry_name,program_id=program_id,clang=clang,timeout=timeout)
    label=None;global_name=None;instructions=[];ended=False
    for line in lines:
        match=re.fullmatch(r'\.globl\s+('+_NAME+r')',line)
        if match:
            if global_name is not None or label is not None: fail('UNSUPPORTED_FEATURE','assembly export')
            global_name=match.group(1);continue
        if line=='.text':
            if label is not None: fail('UNSUPPORTED_FEATURE','assembly section')
            continue
        match=re.fullmatch(r'\.type\s+('+_NAME+r')\s*,\s*@function',line)
        if match:
            if label is not None or global_name!=match.group(1): fail('UNSUPPORTED_FEATURE','assembly type')
            continue
        match=re.fullmatch('('+_NAME+r'):',line)
        if match:
            if label is not None or global_name!=match.group(1): fail('UNSUPPORTED_FEATURE','assembly label')
            label=match.group(1);continue
        if ended:
            if re.fullmatch(r'\.size\s+'+re.escape(label)+r'\s*,\s*\.-'+re.escape(label),line) or line=='.section .note.GNU-stack,"",@progbits': continue
            fail('UNSUPPORTED_FEATURE','assembly trailing content')
        if label is None: fail('UNSUPPORTED_FEATURE','assembly instruction placement')
        if line in ('ret','retq'): ended=True;continue
        instructions.append(line)
    if label is None or global_name!=label or not ended or not instructions or entry_name is not None and entry_name!=label: fail('UNSUPPORTED_FEATURE','assembly function form')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident();inputs=[{'op':'input','id':ident(),'type':{'kind':t}} for t in signature['params']];region=[];current=None
    regs32=['%edi','%esi','%edx','%ecx','%r8d','%r9d'];regs64=['%rdi','%rsi','%rdx','%rcx','%r8','%r9']
    def operand(register,width):
        if register==('%eax' if width==32 else '%rax'):
            if current is None: fail('UNRESOLVED_BINDING','assembly result register')
            if (width==64 and current[1]!='i64') or (width==32 and current[1] not in ('i32','bool')): fail('UNSUPPORTED_FEATURE','assembly result width')
            return current
        regs=regs32 if width==32 else regs64
        if register not in regs or regs.index(register)>=len(inputs): fail('UNSUPPORTED_FEATURE','assembly operand register')
        item=inputs[regs.index(register)];t=item['type']['kind']
        if (width==64 and t!='i64') or (width==32 and t not in ('i32','bool')): fail('UNSUPPORTED_FEATURE','assembly operand width')
        return item['id'],t
    for line in instructions:
        if line in ('xorl %eax, %eax','xorl %eax,%eax','xorq %rax, %rax','xorq %rax,%rax'):
            width=32 if line.startswith('xorl') else 64;t=signature['returns']
            if width==64 and t!='i64' or width==32 and t not in ('i32','bool'): fail('UNSUPPORTED_FEATURE','assembly zero width')
            value=ident();region.append({'op':'const','id':value,'type':{'kind':t},'value':False if t=='bool' else '0'});current=(value,t);continue
        match=re.fullmatch(r'(mov|add|sub|imul)(l|q)\s+([^,\s]+)\s*,\s*(%eax|%rax)',line)
        if not match: fail('UNSUPPORTED_FEATURE','assembly instruction')
        op,suffix,argument,dest=match.groups();width=32 if suffix=='l' else 64
        if dest!=('%eax' if width==32 else '%rax'): fail('UNSUPPORTED_FEATURE','assembly destination width')
        if op=='mov' and argument.startswith('$'):
            literal=argument[1:]
            if not re.fullmatch(r'-?(?:0|[1-9][0-9]*)',literal) or len(literal)>20: fail('UNSUPPORTED_FEATURE','assembly literal')
            number=int(literal);t=signature['returns']
            if (width==64 and t!='i64') or (width==32 and t not in ('i32','bool')) or not -(1<<(width-1))<=number<(1<<(width-1)) or t=='bool' and number not in (0,1): fail('UNSUPPORTED_FEATURE','assembly literal type')
            value=ident();region.append({'op':'const','id':value,'type':{'kind':t},'value':bool(number) if t=='bool' else str(number)});current=(value,t)
        elif op=='mov': current=operand(argument,width)
        else:
            if current is None: fail('UNRESOLVED_BINDING','assembly result register')
            left,lt=current
            if argument.startswith('$'):
                literal=argument[1:]
                if not re.fullmatch(r'-?(?:0|[1-9][0-9]*)',literal) or len(literal)>11: fail('UNSUPPORTED_FEATURE','assembly arithmetic immediate')
                number=int(literal);limit=32 if width==64 else width
                if not -(1<<(limit-1))<=number<(1<<(limit-1)) or (lt!='i32' if width==32 else lt!='i64'): fail('UNSUPPORTED_FEATURE','assembly arithmetic immediate')
                right=ident();rt=lt;region.append({'op':'const','id':right,'type':{'kind':lt},'value':str(number)})
            else: right,rt=operand(argument,width)
            if lt!=rt or lt not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','assembly arithmetic type')
            value=ident();region.append({'op':{'add':'add','sub':'sub','imul':'mul'}[op],'id':value,'left':left,'right':right});current=(value,lt)
    if current is None or current[1]!=signature['returns']: fail('INVALID_PROGRAM','assembly result type')
    executable=clang or shutil.which('clang')
    if not executable: fail('UNSUPPORTED_FEATURE','clang unavailable')
    try: result=subprocess.run([executable,'--target=x86_64-unknown-linux-gnu','-c','-x','assembler','-o','/dev/null','-'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','assembler deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','clang unavailable')
    if result.returncode: fail('INVALID_FORMAT','assembler rejected source')
    return validate({'programId':program_id,'revision':revision,'entryName':label,'classes':[],'instructions':inputs+region+[{'op':'return','value':current[0]}]})
