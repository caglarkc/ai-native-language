"""Javac-bound import of conservative Java 21 static scalar functions."""
import json
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from .codec import fail
from .graph import validate

def import_java(source, filename, *, java=None, program_id=None, timeout=20):
    if not isinstance(source,str): fail('INVALID_FORMAT','source must be text')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    if not isinstance(filename,str) or not re.fullmatch(r'[A-Za-z_$][A-Za-z0-9_$]*\.java',filename): fail('INVALID_FORMAT','Java filename')
    exe=java or shutil.which('java')
    if not exe: fail('UNSUPPORTED_FEATURE','JDK 21 unavailable')
    helper=Path(__file__).parent/'java'/'Extract.java'
    try:
        completed=subprocess.run([exe,'--source','21',str(helper),filename],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','javac deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','JDK unavailable')
    if completed.returncode!=0:
        message=completed.stderr.decode('utf-8','replace')
        if 'UNSUPPORTED_FEATURE:' in message: fail('UNSUPPORTED_FEATURE',message.split('UNSUPPORTED_FEATURE:',1)[1].strip()[:256])
        fail('UNSUPPORTED_FEATURE','JDK extraction failed')
    if len(completed.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','extractor output')
    try: parsed=json.loads(completed.stdout)
    except (UnicodeError,ValueError): fail('INVALID_FORMAT','extractor response')
    issued=set()
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in issued: issued.add(value); return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident(); module=ident(); primitive={x:ident() for x in ('bool','i32','i64','unit')}; mapping={'boolean':'bool','int':'i32','long':'i64'}
    records={'modules':[],'types':[{'id':v,'kind':k} for k,v in primitive.items()],'symbols':[],'literals':[],'operations':[],'regions':[],'blocks':[]}; defs=[]; signatures={}
    methods=parsed['methods']
    if len(methods)>1000: fail('RESOURCE_LIMIT','method count')
    for m in methods:
        sid=ident(); tid=ident(); params=[primitive[mapping[x['type']]] for x in m['params']]; ret=primitive[mapping[m['type']]]
        records['types'].append({'id':tid,'kind':'function','params':params,'returns':ret}); records['symbols'].append({'id':sid,'name':m['name'],'scope':module,'type':tid,'kind':'function'}); defs.append((m,sid,params,ret)); signatures[m['signature']]=(sid,params,ret)
    functions=[]
    for m,sid,params,ret in defs:
        bid=ident(); region=ident(); arguments=[]; scope={}; order=[]
        for param,t in zip(m['params'],params):
            vid=ident(); arguments.append({'id':vid,'type':t}); scope[param['name']]=(vid,t)
        def expression(x,depth=0):
            if depth>64: fail('RESOURCE_LIMIT','expression depth')
            kind=x['kind']; t=primitive[mapping[x['type']]]
            if kind=='parameter': return scope[x['name']]
            if kind=='literal':
                value=x['value']; value=(value=='true') if x['type']=='boolean' else value
                lid=ident(); oid=ident(); vid=ident(); records['literals'].append({'id':lid,'type':t,'value':value}); records['operations'].append({'id':oid,'opcode':'const','inputs':[],'result':{'id':vid,'type':t},'attributes':{'literal':lid},'regions':[]}); order.append(oid); return vid,t
            if kind=='binary':
                l,lt=expression(x['left'],depth+1); r,rt=expression(x['right'],depth+1)
                if lt!=rt: fail('UNSUPPORTED_FEATURE','numeric promotion')
                oid=ident(); vid=ident(); records['operations'].append({'id':oid,'opcode':x['op'],'inputs':[l,r],'result':{'id':vid,'type':t},'attributes':{},'regions':[]}); order.append(oid); return vid,t
            if kind=='call':
                if x['callee'] not in signatures: fail('UNRESOLVED_BINDING','call target')
                callee,expected,out=signatures[x['callee']]; operands=[expression(v,depth+1) for v in x['args']]
                if [typ for _,typ in operands]!=expected or out!=t: fail('INVALID_PROGRAM','call signature')
                oid=ident(); vid=ident(); records['operations'].append({'id':oid,'opcode':'call','inputs':[v for v,_ in operands],'result':{'id':vid,'type':t},'attributes':{'callee':callee},'regions':[]}); order.append(oid); return vid,t
            fail('UNSUPPORTED_FEATURE','Java expression')
        block_order=[]
        def emit_block(statement,block_id,block_args,depth=0):
            nonlocal order
            if depth>64: fail('RESOURCE_LIMIT','control-flow depth')
            order=[]; block_order.append(block_id)
            if statement['kind']=='return':
                value,t=expression(statement['expression'])
                if t!=ret: fail('INVALID_PROGRAM','return type')
                term=ident(); records['operations'].append({'id':term,'opcode':'return','inputs':[value],'result':None,'attributes':{},'regions':[]}); records['blocks'].append({'id':block_id,'parameters':block_args,'operations':order,'terminator':term})
            elif statement['kind']=='if':
                condition,t=expression(statement['condition'])
                if t!=primitive['bool']: fail('INVALID_PROGRAM','condition type')
                yes=ident(); no=ident(); term=ident(); records['operations'].append({'id':term,'opcode':'cond_branch','inputs':[condition],'result':None,'attributes':{'trueTarget':yes,'falseTarget':no,'trueCount':0},'regions':[]}); records['blocks'].append({'id':block_id,'parameters':block_args,'operations':order,'terminator':term})
                emit_block(statement['then'],yes,[],depth+1); emit_block(statement['else'],no,[],depth+1)
            else: fail('UNSUPPORTED_FEATURE','Java statement')
        if m['body']['kind']=='loop':
            loop=m['body']; names=[item['name'] for item in m['params']]
            for initializer in loop['initializers']:
                name=initializer['name']
                if name in scope: fail('INVALID_PROGRAM','duplicate local')
                value,t=expression(initializer['expression'])
                if t!=primitive[mapping[initializer['type']]]: fail('INVALID_PROGRAM','local type')
                scope[name]=(value,t); names.append(name)
            initial=[scope[n][0] for n in names]; loop_types=[scope[n][1] for n in names]; entry_operations=order
            def parameters(): return [{'id':ident(),'type':t} for t in loop_types]
            header=ident(); body=ident(); exit_block=ident(); hp=parameters(); bp=parameters(); ep=parameters()
            term=ident(); records['operations'].append({'id':term,'opcode':'branch','inputs':initial,'result':None,'attributes':{'target':header},'regions':[]}); records['blocks'].append({'id':bid,'parameters':arguments,'operations':entry_operations,'terminator':term});block_order.append(bid)
            scope.update({n:(q['id'],q['type']) for n,q in zip(names,hp)}); order=[];block_order.append(header)
            condition,t=expression(loop['condition'])
            if t!=primitive['bool']: fail('INVALID_PROGRAM','loop condition')
            values=[scope[n][0] for n in names];term=ident();records['operations'].append({'id':term,'opcode':'cond_branch','inputs':[condition]+values+values,'result':None,'attributes':{'trueTarget':body,'falseTarget':exit_block,'trueCount':len(values)},'regions':[]}); records['blocks'].append({'id':header,'parameters':hp,'operations':order,'terminator':term})
            scope.update({n:(q['id'],q['type']) for n,q in zip(names,bp)});order=[];block_order.append(body)
            for assignment in loop['assignments']:
                name=assignment['name']
                if name not in scope: fail('UNRESOLVED_BINDING','loop parameter')
                value,t=expression(assignment['expression'])
                if t!=scope[name][1]: fail('INVALID_PROGRAM','assignment type')
                scope[name]=(value,t)
            term=ident();records['operations'].append({'id':term,'opcode':'branch','inputs':[scope[n][0] for n in names],'result':None,'attributes':{'target':header},'regions':[]});records['blocks'].append({'id':body,'parameters':bp,'operations':order,'terminator':term})
            scope.update({n:(q['id'],q['type']) for n,q in zip(names,ep)});emit_block(loop['after'],exit_block,ep)
        else: emit_block(m['body'],bid,arguments)
        records['regions'].append({'id':region,'blocks':block_order});functions.append({'symbol':sid,'entry':bid,'regions':[region]})
    records['modules'].append({'id':module,'name':parsed['class'],'imports':[],'exports':[sid for m,sid,_,_ in defs if m['public']],'functions':functions})
    result={'programId':program_id,'revision':revision,**records}
    for key in records: result[key].sort(key=lambda x:x['id'])
    return validate(result)
