"""Clang-bound conservative C23/C++23 scalar import for Linux AMD64.

Signed arithmetic is intentionally rejected: C overflow is undefined, unlike P.
"""
import json
import re
import secrets
import shutil
import subprocess
from .codec import fail
from .graph import validate

def import_c(source, *, clang=None, program_id=None, timeout=20, language="c"):
    if language not in ("c","cpp"): fail("UNSUPPORTED_FEATURE","source language")
    if not isinstance(source,str): fail('INVALID_FORMAT','source must be text')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    if '#' in source: fail('UNSUPPORTED_FEATURE','preprocessor is not supported')
    exe=clang or shutil.which('clang')
    if not exe: fail('UNSUPPORTED_FEATURE','clang unavailable')
    try: done=subprocess.run([exe,'-target','x86_64-unknown-linux-gnu','-x','c' if language=='c' else 'c++','-nostdinc','-std=c2x' if language=='c' else '-std=c++23','-fsyntax-only','-Xclang','-ast-dump=json','-'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','clang deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','clang unavailable')
    if done.returncode!=0: fail('INVALID_FORMAT','C compiler rejected source')
    if len(done.stdout)>32*1024*1024: fail('RESOURCE_LIMIT','clang AST size')
    try: tree=json.loads(done.stdout)
    except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','clang AST')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x); return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    rev=ident(); module=ident(); primitive={k:ident() for k in ('bool','i32','i64','unit')}; mapping={'_Bool':'bool','bool':'bool','int':'i32','long':'i64'}
    records={'modules':[],'types':[{'id':v,'kind':k} for k,v in primitive.items()],'symbols':[],'literals':[],'operations':[],'regions':[],'blocks':[]}; defs=[]; signatures={}; names=set()
    for n in tree.get('inner',[]):
        if n.get('isImplicit'): continue
        if n.get('kind')!='FunctionDecl': fail('UNSUPPORTED_FEATURE','C top-level declaration')
        name=n.get('name'); children=n.get('inner',[]); params=[x for x in children if x.get('kind')=='ParmVarDecl']; bodies=[x for x in children if x.get('kind')=='CompoundStmt']
        if not isinstance(name,str) or name in names or len(bodies)!=1 or len(children)!=len(params)+1 or n.get('variadic') or n.get('storageClass') not in (None,'static','extern'): fail('UNSUPPORTED_FEATURE','C function declaration')
        names.add(name); rettype=n.get('type',{}).get('qualType','').split(' (',1)[0]
        if rettype not in mapping: fail('UNSUPPORTED_FEATURE','C return type')
        try: pts=[primitive[mapping[x['type']['qualType']]] for x in params]
        except KeyError: fail('UNSUPPORTED_FEATURE','C parameter type')
        if len(params)>64: fail('RESOURCE_LIMIT','C parameter count')
        ret=primitive[mapping[rettype]]; sid=ident(); tid=ident(); records['types'].append({'id':tid,'kind':'function','params':pts,'returns':ret}); records['symbols'].append({'id':sid,'name':name,'scope':module,'type':tid,'kind':'function'}); defs.append((n,params,bodies[0],sid,pts,ret)); signatures[n['id']]=(sid,pts,ret)
    if len(defs)>1000: fail('RESOURCE_LIMIT','C function count')
    functions=[]
    for node,params,body,sid,pts,ret in defs:
        statements=body.get('inner',[])
        if len(statements)!=1 or statements[0].get('kind') not in ('ReturnStmt','IfStmt'): fail('UNSUPPORTED_FEATURE','C function body')
        bid=ident(); region=ident(); values=[]; scope={}; order=[]
        for param,t in zip(params,pts):
            vid=ident(); values.append({'id':vid,'type':t});scope[param['id']]=(vid,t)
        def expr(n,depth=0,condition=False):
            if depth>64: fail('RESOURCE_LIMIT','C expression depth')
            kind=n.get('kind'); children=n.get('inner',[]); typename=n.get('type',{}).get('qualType')
            if kind in ('ParenExpr','ImplicitCastExpr') and len(children)==1:
                if kind=='ImplicitCastExpr' and (n.get('castKind') not in ('LValueToRValue','NoOp') or n.get('type',{}).get('qualType')!=children[0].get('type',{}).get('qualType')): fail('UNSUPPORTED_FEATURE','C implicit conversion')
                return expr(children[0],depth+1,condition)
            if kind=='DeclRefExpr':
                ref=n.get('referencedDecl',{}).get('id')
                if ref not in scope: fail('UNRESOLVED_BINDING','C parameter')
                return scope[ref]
            if kind=='BinaryOperator' and condition and n.get('opcode') in ('<','==') and len(children)==2:
                left,lt=expr(children[0],depth+1);right,rt=expr(children[1],depth+1)
                if lt!=rt or n['opcode']=='<' and lt not in (primitive['i32'],primitive['i64']): fail('UNSUPPORTED_FEATURE','C comparison conversion')
                oid=ident();vid=ident();records['operations'].append({'id':oid,'opcode':'lt' if n['opcode']=='<' else 'eq','inputs':[left,right],'result':{'id':vid,'type':primitive['bool']},'attributes':{},'regions':[]});order.append(oid);return vid,primitive['bool']
            if kind=='CallExpr' and children:
                callee=children[0]
                if callee.get('kind')!='ImplicitCastExpr' or callee.get('castKind')!='FunctionToPointerDecay' or len(callee.get('inner',[]))!=1: fail('UNSUPPORTED_FEATURE','indirect C call')
                target=callee['inner'][0]
                if target.get('kind')!='DeclRefExpr': fail('UNSUPPORTED_FEATURE','indirect C call')
                target_id=target.get('referencedDecl',{}).get('id')
                if target_id not in signatures: fail('UNRESOLVED_BINDING','C call target')
                target_symbol,expected,out=signatures[target_id]; operands=[expr(x,depth+1) for x in children[1:]]
                if [t for _,t in operands]!=expected: fail('UNSUPPORTED_FEATURE','C argument conversion')
                oid=ident();vid=ident();records['operations'].append({'id':oid,'opcode':'call','inputs':[v for v,_ in operands],'result':{'id':vid,'type':out},'attributes':{'callee':target_symbol},'regions':[]});order.append(oid);return vid,out
            if kind=='UnaryOperator' and n.get('opcode')=='-' and len(children)==1 and children[0].get('kind')=='IntegerLiteral':
                n=dict(children[0]);n['value']='-'+n['value'];kind='IntegerLiteral';typename=n.get('type',{}).get('qualType')
            if kind=='CXXBoolLiteralExpr' and typename=='bool':
                t=primitive['bool']; lid=ident();oid=ident();vid=ident();records['literals'].append({'id':lid,'type':t,'value':n['value']});records['operations'].append({'id':oid,'opcode':'const','inputs':[],'result':{'id':vid,'type':t},'attributes':{'literal':lid},'regions':[]});order.append(oid);return vid,t
            if kind=='IntegerLiteral' and typename in ('int','long'):
                value=n['value']; t=primitive[mapping[typename]]; bits=32 if typename=='int' else 64
                if not -(1<<(bits-1))<=int(value)<(1<<(bits-1)): fail('INVALID_PROGRAM','C literal range')
                lid=ident();oid=ident();vid=ident();records['literals'].append({'id':lid,'type':t,'value':value}); records['operations'].append({'id':oid,'opcode':'const','inputs':[],'result':{'id':vid,'type':t},'attributes':{'literal':lid},'regions':[]});order.append(oid);return vid,t
            fail('UNSUPPORTED_FEATURE','C expression or signed arithmetic')
        block_order=[]
        def emit_block(statement,block_id,block_args,depth=0):
            nonlocal order
            if depth>64: fail('RESOURCE_LIMIT','C control depth')
            if statement.get('kind')=='CompoundStmt':
                nested=statement.get('inner',[])
                if len(nested)!=1: fail('UNSUPPORTED_FEATURE','C block form')
                statement=nested[0]
            order=[];block_order.append(block_id); kind=statement.get('kind'); children=statement.get('inner',[])
            if kind=='ReturnStmt' and len(children)==1:
                out,t=expr(children[0])
                if t!=ret: fail('UNSUPPORTED_FEATURE','C return conversion')
                term=ident(); records['operations'].append({'id':term,'opcode':'return','inputs':[out],'result':None,'attributes':{},'regions':[]}); records['blocks'].append({'id':block_id,'parameters':block_args,'operations':order,'terminator':term})
            elif kind=='IfStmt' and len(children)==3:
                condition,t=expr(children[0],condition=True)
                if t!=primitive['bool']: fail('UNSUPPORTED_FEATURE','C truthiness conversion')
                yes=ident();no=ident();term=ident();records['operations'].append({'id':term,'opcode':'cond_branch','inputs':[condition],'result':None,'attributes':{'trueTarget':yes,'falseTarget':no,'trueCount':0},'regions':[]});records['blocks'].append({'id':block_id,'parameters':block_args,'operations':order,'terminator':term})
                emit_block(children[1],yes,[],depth+1);emit_block(children[2],no,[],depth+1)
            else: fail('UNSUPPORTED_FEATURE','C statement')
        emit_block(statements[0],bid,values)
        records['regions'].append({'id':region,'blocks':block_order});functions.append({'symbol':sid,'entry':bid,'regions':[region]})
    records['modules'].append({'id':module,'name':'c_module' if language=='c' else 'cpp_module','imports':[],'exports':[sid for n,_,_,sid,_,_ in defs if n.get('storageClass')!='static'],'functions':functions})
    result={'programId':program_id,'revision':rev,**records}
    for key in records: result[key].sort(key=lambda x:x['id'])
    return validate(result)
