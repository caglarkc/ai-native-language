"""go/parser + go/types bound scalar function import for P/0.2.

Only a closed single-file package is accepted. Division, imports, pointer, interface, goroutine and unsupported effects
are rejected. Locals and condition-only loops are restricted.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from .codec import fail
from .schema_v02 import validate


def import_go(source,*,entry_name=None,program_id=None,go=None,timeout=30,byte_strings=False,source_context=None,entry_source=None):
    if type(byte_strings) is not bool: fail('INVALID_FORMAT','Go byte string profile')
    if not isinstance(source,str): fail('INVALID_FORMAT','Go source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','Go source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','Go source size')
    payload=raw;mode=[]
    if source_context is not None:
        if not isinstance(source_context,dict) or not 1<=len(source_context)<=100 or not all(isinstance(k,str) and k and isinstance(v,str) for k,v in source_context.items()): fail('INVALID_FORMAT','Go source context')
        if entry_source is None:
            if len(source_context)!=1: fail('INVALID_FORMAT','Go entry source required')
            entry_source=next(iter(source_context))
        if entry_source not in source_context or source_context[entry_source]!=source: fail('INVALID_FORMAT','Go entry source')
        entries=[];total=0
        for path,content in sorted(source_context.items()):
            try: encoded=content.encode('utf-8')
            except UnicodeError: fail('INVALID_FORMAT','Go source Unicode')
            total+=len(encoded)
            if len(encoded)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Go source context')
            entries.append({'path':path,'source':content})
        payload=json.dumps(entries,ensure_ascii=False,separators=(',',':')).encode('utf-8');mode=['multi']
    elif entry_source is not None: fail('INVALID_FORMAT','Go entry source')
    executable=go or shutil.which('go')
    if not executable: fail('UNSUPPORTED_FEATURE','Go toolchain unavailable')
    root=Path(__file__).resolve().parent.parent;cache=root/'.agent-local'/'go-import-cache';cache.mkdir(parents=True,exist_ok=True)
    env=os.environ.copy();env.update({'GOCACHE':str(cache),'GOTOOLCHAIN':'local','GOWORK':'off','GO111MODULE':'off','GOPROXY':'off'})
    try: result=subprocess.run([executable,'run',str(Path(__file__).parent/'go'/'extract.go')]+mode,input=payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,env=env)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Go parser deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Go toolchain unavailable')
    if result.returncode: fail('UNSUPPORTED_FEATURE','Go syntax, types or subset unsupported')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','Go AST size')
    try: parsed=json.loads(result.stdout);nodes=parsed['functions']
    except (KeyError,ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Go extractor response')
    if not isinstance(nodes,list) or not nodes or len(nodes)>1000: fail('RESOURCE_LIMIT','Go function count')
    if not byte_strings:
        stack=[nodes]
        while stack:
            item=stack.pop()
            if isinstance(item,dict):
                if item.get('type')=='bytes' or item.get('returns')=='bytes': fail('UNSUPPORTED_FEATURE','Go byte string profile required')
                stack.extend(item.values())
            elif isinstance(item,list): stack.extend(item)
    entries=[n for n in nodes if n['public'] and (entry_name is None or n['name']==entry_name) and (entry_source is None or n['source']==entry_source)]
    if len(entries)!=1: fail('UNSUPPORTED_FEATURE','choose one exported Go entry')
    if any(param['type']=='bytes' for param in entries[0]['params']): fail('UNSUPPORTED_FEATURE','Go byte-string entry input lacks P boundary validation')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident()
    def descriptor(kind): return {'kind':'unicode','nullable':False} if kind=='bytes' else {'kind':kind}
    signatures={n['name']:(ident(),[p['type'] for p in n['params']],n['returns']) for n in nodes}
    def expression(node,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Go expression depth')
        k=node['kind'];t=node['type']
        if k=='variable':
            if node['name'] not in scope: fail('UNRESOLVED_BINDING','Go variable')
            return scope[node['name']]
        if k=='literal':
            out=ident();region.append({'op':'unicode','id':out,'points':node['value']} if t=='bytes' else {'op':'const','id':out,'type':descriptor(t),'value':node['value']});return out,t
        if k=='length':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind!='bytes': fail('INVALID_PROGRAM','Go string length')
            out=ident();region.append({'op':'unicodeLength','id':out,'text':value});return out,'i32'
        if k=='not':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind!='bool': fail('INVALID_PROGRAM','Go boolean operand')
            out=ident();region.append({'op':'not','id':out,'value':value});return out,'bool'
        if k=='call':
            if node['callee'] not in signatures: fail('UNRESOLVED_BINDING','Go call target')
            fid,expected,returns=signatures[node['callee']];args=[expression(x,region,scope,depth+1) for x in node['args']]
            if [t for _,t in args]!=expected or returns!=t: fail('INVALID_PROGRAM','Go call signature')
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[x for x,_ in args]});return out,returns
        if k=='binary':
            op=node['op'];left,lt=expression(node['left'],region,scope,depth+1)
            if op in ('and','or'):
                if lt!='bool': fail('INVALID_PROGRAM','Go boolean operand')
                right_body=[];right,rt=expression(node['right'],right_body,scope,depth+1)
                if rt!='bool': fail('INVALID_PROGRAM','Go boolean operand')
                entry=ident();yes=ident();no=ident();out=ident();literal=ident();is_and=op=='and';constant={'op':'const','id':literal,'type':{'kind':'bool'},'value':not is_and}
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':right_body if is_and else [constant],'term':{'kind':'yield','value':right if is_and else literal}},{'id':no,'params':[],'body':[constant] if is_and else right_body,'term':{'kind':'yield','value':literal if is_and else right}}]
                blocks.sort(key=lambda x:x['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
            right,rt=expression(node['right'],region,scope,depth+1)
            if lt!=rt: fail('INVALID_PROGRAM','Go operand types')
            if op=='div': fail('UNSUPPORTED_FEATURE','Go panic semantics for division')
            if lt=='bytes' and op not in ('add','eq','ne'): fail('UNSUPPORTED_FEATURE','Go string ordering')
            if op in ('gt','le'): left,right=right,left
            operation={'add':'add','sub':'sub','mul':'mul','eq':'eq','ne':'eq','lt':'lt','gt':'lt','le':'lt','ge':'lt'}.get(op)
            if operation is None: fail('UNSUPPORTED_FEATURE','Go binary operation')
            if lt=='bytes' and op=='add': operation='unicodeConcat'
            out=ident();region.append({'op':operation,'id':out,'left':left,'right':right})
            if op in ('ne','le','ge'):
                inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
            return out,t
        fail('UNSUPPORTED_FEATURE','Go expression')
    def statements(node,scope,returns,depth=0,*,branch=False,loop=False):
        if depth>64: fail('RESOURCE_LIMIT','Go control depth')
        k=node['kind'];region=[]
        if k=='sequence':
            for item in node['items']: region.extend(statements(item,scope,returns,depth+1,branch=branch,loop=loop))
        elif k=='local':
            name=node['name'];is_new=node['new']
            if is_new and name in scope or not is_new and name not in scope: fail('UNRESOLVED_BINDING','Go local binding')
            if branch and not is_new: fail('UNSUPPORTED_FEATURE','Go branch assignment')
            value,t=expression(node['value'],region,scope)
            if t!=node['type'] or not is_new and scope[name][1]!=t: fail('INVALID_PROGRAM','Go local type')
            scope[name]=(value,t)
        elif k=='loop':
            if branch: fail('UNSUPPORTED_FEATURE','Go loop in branch')
            names=list(scope);state=[];inner={}
            for name in names:
                initial,t=scope[name];slot=ident();result=ident();state.append({'id':slot,'initial':initial,'result':result});inner[name]=(slot,t)
            condition=[];test,t=expression(node['condition'],condition,inner)
            if t!='bool': fail('INVALID_PROGRAM','Go loop condition')
            body_scope=dict(inner);body=statements(node['body'],body_scope,returns,depth+1,loop=True)
            region.append({'op':'loop','state':state,'condition':condition,'test':test,'body':body,'next':[body_scope[n][0] for n in names]})
            for name,item in zip(names,state): scope[name]=(item['result'],scope[name][1])
        elif k=='return':
            value,t=expression(node['value'],region,scope)
            if t!=returns: fail('INVALID_PROGRAM','Go return type')
            region.append({'op':'return','value':value})
        elif k=='if':
            condition,t=expression(node['condition'],region,scope)
            if t!='bool': fail('INVALID_PROGRAM','Go condition type')
            region.append({'op':'if','condition':condition,'then':statements(node['then'],dict(scope),returns,depth+1,branch=True,loop=loop),'else':statements(node['else'],dict(scope),returns,depth+1,branch=True,loop=loop)})
        else: fail('UNSUPPORTED_FEATURE','Go statement')
        return region
    functions=[]
    for n in nodes:
        fid,kinds,returns=signatures[n['name']];scope={};params=[]
        for p,t in zip(n['params'],kinds):
            value=ident();scope[p['name']]=(value,t);params.append({'id':value,'type':descriptor(t)})
        functions.append({'op':'function','id':fid,'params':params,'returns':descriptor(returns),'body':statements(n['body'],scope,returns)})
    selected=entries[0];fid,kinds,returns=signatures[selected['name']];inputs=[{'op':'input','id':ident(),'type':descriptor(t)} for t in kinds];out=ident()
    return validate({'programId':program_id,'revision':revision,'entryName':selected['name'],'classes':[],'instructions':functions+inputs+[{'op':'call','id':out,'callee':fid,'args':[x['id'] for x in inputs]},{'op':'return','value':out}]})
