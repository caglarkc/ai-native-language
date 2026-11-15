"""Shared lowering for typed scalar source extractor records into P/0.2."""
import re
import secrets
from .codec import fail
from .schema_v02 import validate


def lower_scalar(nodes,*,entry_name,program_id=None,symbol_metadata=None,allow_internal=False):
    entries=[n for n in nodes if (allow_internal or n.get('public',True)) and n['name']==entry_name]
    if len(entries)!=1: fail('UNRESOLVED_BINDING','scalar entry')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident()
    def descriptor(kind): return {'kind':kind}
    signatures={n['name']:(ident(),[p['type'] for p in n['params']],n['returns']) for n in nodes}
    def expression(node,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Scalar expression depth')
        k=node['kind'];t=node['type']
        if k=='global':
            out=ident();region.append({'op':'globalLoad','id':out,'name':node['name'],'type':descriptor(t)});return out,t
        if k=='variable':
            if node['name'] not in scope: fail('UNRESOLVED_BINDING','Scalar variable')
            return scope[node['name']]
        if k=='literal':
            out=ident();region.append({'op':'bytes','id':out,'units':node['value']} if t=='bytes' else {'op':'const','id':out,'type':descriptor(t),'value':node['value']});return out,t
        if k=='length':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind!='bytes': fail('INVALID_PROGRAM','Scalar string length')
            out=ident();region.append({'op':'bytesLength','id':out,'text':value});return out,'i32'
        if k=='not':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind!='bool': fail('INVALID_PROGRAM','Scalar boolean operand')
            out=ident();region.append({'op':'not','id':out,'value':value});return out,'bool'
        if k=='call':
            if node['callee'] not in signatures: fail('UNRESOLVED_BINDING','Scalar call target')
            fid,expected,returns=signatures[node['callee']];args=[expression(x,region,scope,depth+1) for x in node['args']]
            if [t for _,t in args]!=expected or returns!=t: fail('INVALID_PROGRAM','Scalar call signature')
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[x for x,_ in args]});return out,returns
        if k=='conditional':
            condition,ct=expression(node['condition'],region,scope,depth+1)
            if ct!='bool': fail('INVALID_PROGRAM','Scalar conditional type')
            yes_body=[];yes_value,yes_type=expression(node['then'],yes_body,scope,depth+1)
            no_body=[];no_value,no_type=expression(node['else'],no_body,scope,depth+1)
            if yes_type!=t or no_type!=t: fail('INVALID_PROGRAM','Scalar conditional branches')
            entry=ident();yes=ident();no=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},
                    {'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_value}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':descriptor(t),'entry':entry,'args':[],'blocks':blocks});return out,t
        if k=='binary':
            op=node['op'];left,lt=expression(node['left'],region,scope,depth+1)
            if op in ('and','or'):
                if lt!='bool': fail('INVALID_PROGRAM','Scalar boolean operand')
                right_body=[];right,rt=expression(node['right'],right_body,scope,depth+1)
                if rt!='bool': fail('INVALID_PROGRAM','Scalar boolean operand')
                entry=ident();yes=ident();no=ident();out=ident();literal=ident();is_and=op=='and';constant={'op':'const','id':literal,'type':{'kind':'bool'},'value':not is_and}
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':right_body if is_and else [constant],'term':{'kind':'yield','value':right if is_and else literal}},{'id':no,'params':[],'body':[constant] if is_and else right_body,'term':{'kind':'yield','value':literal if is_and else right}}]
                blocks.sort(key=lambda x:x['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
            right,rt=expression(node['right'],region,scope,depth+1)
            if lt!=rt: fail('INVALID_PROGRAM','Scalar operand types')
            if op=='div': fail('UNSUPPORTED_FEATURE','Scalar panic semantics for division')
            if lt=='bytes' and op not in ('add','eq','ne'): fail('UNSUPPORTED_FEATURE','Scalar string ordering')
            if op in ('gt','le'): left,right=right,left
            operation={'add':'add','sub':'sub','mul':'mul','eq':'eq','ne':'eq','lt':'lt','gt':'lt','le':'lt','ge':'lt'}.get(op)
            if operation is None: fail('UNSUPPORTED_FEATURE','Scalar binary operation')
            if lt=='bytes' and op=='add': operation='bytesConcat'
            out=ident();region.append({'op':operation,'id':out,'left':left,'right':right})
            if op in ('ne','le','ge'):
                inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
            return out,t
        fail('UNSUPPORTED_FEATURE','Scalar expression')
    expansion=[0]
    def changes_local(node):
        pending=[node]
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('kind')=='local' and not item.get('new'): return True
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        return False
    def flatten_sequence(items, depth=0):
        # Extractors use unique binding identities, so nested lexical blocks can
        # share this continuation without introducing source-name collisions.
        if depth>64: fail('RESOURCE_LIMIT','Scalar control depth')
        result=[]
        for item in items:
            if item.get('kind')=='sequence': result.extend(flatten_sequence(item['items'],depth+1))
            else: result.append(item)
            if len(result)>20000: fail('RESOURCE_LIMIT','Scalar control expansion')
        return result
    def statements(node,scope,returns,depth=0,*,branch=False,loop=False):
        if depth>64: fail('RESOURCE_LIMIT','Scalar control depth')
        k=node['kind'];region=[]
        if k=='sequence':
            items=flatten_sequence(node['items']);expansion[0]+=len(items)
            if expansion[0]>20000: fail('RESOURCE_LIMIT','Scalar control expansion')
            for position,item in enumerate(items):
                if item.get('kind')=='if' and changes_local(item):
                    if loop:
                        region.extend(statements(item,scope,returns,depth+1,loop=True));continue
                    condition,t=expression(item['condition'],region,scope)
                    if t!='bool': fail('INVALID_PROGRAM','Scalar condition type')
                    tail=items[position+1:]
                    yes={'kind':'sequence','items':[item['then'],*tail]};no={'kind':'sequence','items':[item['else'],*tail]}
                    region.append({'op':'if','condition':condition,'then':statements(yes,dict(scope),returns,depth+1),'else':statements(no,dict(scope),returns,depth+1)})
                    return region
                region.extend(statements(item,scope,returns,depth+1,branch=branch,loop=loop))
        elif k=='local':
            name=node['name'];is_new=node['new']
            if is_new and name in scope or not is_new and name not in scope: fail('UNRESOLVED_BINDING','Scalar local binding')
            if branch and not is_new: fail('UNSUPPORTED_FEATURE','Scalar branch assignment')
            value,t=expression(node['value'],region,scope)
            if t!=node['type'] or not is_new and scope[name][1]!=t: fail('INVALID_PROGRAM','Scalar local type')
            scope[name]=(value,t)
        elif k=='loop':
            if branch: fail('UNSUPPORTED_FEATURE','Scalar loop in branch')
            names=list(scope);state=[];inner={}
            for name in names:
                initial,t=scope[name];slot=ident();result=ident();state.append({'id':slot,'initial':initial,'result':result});inner[name]=(slot,t)
            condition=[];test,t=expression(node['condition'],condition,inner)
            if t!='bool': fail('INVALID_PROGRAM','Scalar loop condition')
            body_scope=dict(inner);body=statements(node['body'],body_scope,returns,depth+1,loop=True)
            region.append({'op':'loop','state':state,'condition':condition,'test':test,'body':body,'next':[body_scope[n][0] for n in names]})
            for name,item in zip(names,state): scope[name]=(item['result'],scope[name][1])
        elif k=='globalSet':
            value,t=expression(node['value'],region,scope)
            if t!=node['type']: fail('INVALID_PROGRAM','Scalar global assignment')
            region.append({'op':'globalStore','name':node['name'],'type':descriptor(t),'value':value})
        elif k=='return':
            value,t=expression(node['value'],region,scope)
            if t!=returns: fail('INVALID_PROGRAM','Scalar return type')
            region.append({'op':'return','value':value})
        elif k=='if':
            condition,t=expression(node['condition'],region,scope)
            if t!='bool': fail('INVALID_PROGRAM','Scalar condition type')
            if loop and changes_local(node):
                changed=set();pending=[node]
                while pending:
                    item=pending.pop()
                    if isinstance(item,dict):
                        if item.get('kind')=='local' and not item.get('new'): changed.add(item['name'])
                        if item.get('kind')=='return': fail('UNSUPPORTED_FEATURE','Scalar loop branch return')
                        pending.extend(item.values())
                    elif isinstance(item,list): pending.extend(item)
                if len(changed)!=1: fail('UNSUPPORTED_FEATURE','Scalar loop branch multiple assignments')
                name=next(iter(changed))
                if name not in scope: fail('UNRESOLVED_BINDING','Scalar loop branch local')
                yes_scope=dict(scope);no_scope=dict(scope)
                yes_body=statements(node['then'],yes_scope,returns,depth+1,loop=True)
                no_body=statements(node['else'],no_scope,returns,depth+1,loop=True)
                entry=ident();yes=ident();no=ident();result=ident()
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                        {'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_scope[name][0]}},
                        {'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_scope[name][0]}}]
                blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':descriptor(scope[name][1]),'entry':entry,'args':[],'blocks':blocks});scope[name]=(result,scope[name][1])
            else:
                region.append({'op':'if','condition':condition,'then':statements(node['then'],dict(scope),returns,depth+1,branch=True,loop=loop),'else':statements(node['else'],dict(scope),returns,depth+1,branch=True,loop=loop)})
        else: fail('UNSUPPORTED_FEATURE','Scalar statement')
        return region
    def cfg_statements(node,initial_scope,returns):
        # Each edge carries all live scalar bindings. Unique source binding IDs
        # keep lexical block locals distinct; joins retain only incoming names.
        blocks=[]
        def block_for(scope):
            if len(blocks)>=1024: fail('RESOURCE_LIMIT','Scalar CFG blocks')
            block={'id':ident(),'params':[],'body':[],'term':None};local={}
            for name,(_,kind) in scope.items():
                pid=ident();block['params'].append({'id':pid,'type':descriptor(kind)});local[name]=(pid,kind)
            blocks.append(block);return block,local
        def edge(block,target,scope,names):
            if block['term'] is not None: fail('INVALID_PROGRAM','Scalar CFG terminator')
            block['term']={'kind':'jump','target':target['id'],'args':[scope[name][0] for name in names]}
        def compile_items(items,block,scope,continuation,loop_stack,depth=0):
            if depth>128: fail('RESOURCE_LIMIT','Scalar CFG depth')
            items=flatten_sequence(items)
            for position,item in enumerate(items):
                kind=item['kind'];tail=items[position+1:]
                if kind in ('local','globalSet'):
                    block['body'].extend(statements(item,scope,returns,depth+1));continue
                if kind=='return':
                    block['body'].extend(statements(item,scope,returns,depth+1));block['term']={'kind':'yieldUnit'};return
                if kind in ('break','continue'):
                    if not loop_stack: fail('INVALID_PROGRAM','Scalar loop control')
                    target,names=loop_stack[-1][0 if kind=='break' else 1]
                    edge(block,target,scope,names);return
                if kind=='if':
                    condition,t=expression(item['condition'],block['body'],scope)
                    if t!='bool': fail('INVALID_PROGRAM','Scalar condition type')
                    names=list(scope);yes,ys=block_for(scope);no,ns=block_for(scope);join,joined=block_for(scope)
                    args=[scope[n][0] for n in names]
                    block['term']={'kind':'branch','condition':condition,'trueTarget':yes['id'],'trueArgs':args,'falseTarget':no['id'],'falseArgs':args}
                    compile_items([item['then']],yes,ys,(join,names),loop_stack,depth+1)
                    compile_items([item['else']],no,ns,(join,names),loop_stack,depth+1)
                    compile_items(tail,join,joined,continuation,loop_stack,depth+1);return
                if kind=='loop':
                    names=list(scope);header,hs=block_for(scope);body,bs=block_for(scope);post,ps=block_for(scope);after,ats=block_for(scope)
                    edge(block,header,scope,names)
                    test,t=expression(item['condition'],header['body'],hs)
                    if t!='bool': fail('INVALID_PROGRAM','Scalar loop condition')
                    args=[hs[n][0] for n in names]
                    header['term']={'kind':'branch','condition':test,'trueTarget':body['id'],'trueArgs':args,'falseTarget':after['id'],'falseArgs':args}
                    stack=loop_stack+[((after,names),(post,names))]
                    compile_items([item['body']],body,bs,(post,names),stack,depth+1)
                    compile_items([item.get('post',{'kind':'sequence','items':[]})],post,ps,(header,names),loop_stack,depth+1)
                    compile_items(tail,after,ats,continuation,loop_stack,depth+1);return
                fail('UNSUPPORTED_FEATURE','Scalar CFG statement')
            if continuation is None: block['term']={'kind':'yieldUnit'}
            else: edge(block,continuation[0],scope,continuation[1])
        entry,scope=block_for(initial_scope)
        compile_items([node],entry,scope,None,[])
        blocks.sort(key=lambda b:b['id'])
        return [{'op':'cfgUnit','entry':entry['id'],'args':[value for value,_ in initial_scope.values()],'blocks':blocks}]
    functions=[]
    for n in nodes:
        fid,kinds,returns=signatures[n['name']];scope={};params=[]
        for p,t in zip(n['params'],kinds):
            value=ident();scope[p['name']]=(value,t);params.append({'id':value,'type':descriptor(t)})
        # Go and Dart records can use the same CFG machinery, including nested
        # branches and all live locals; post executes on continue but not break.
        functions.append({'op':'function','id':fid,'params':params,'returns':descriptor(returns),'body':cfg_statements(n['body'],scope,returns)})
    if symbol_metadata is not None:
        if not isinstance(symbol_metadata,dict) or symbol_metadata: fail('INVALID_FORMAT','symbol metadata output')
        symbol_metadata.update({n['name']:{'id':signatures[n['name']][0],'public':n.get('public',True),'source':n.get('source','')} for n in nodes})
    selected=entries[0];fid,kinds,returns=signatures[selected['name']];inputs=[{'op':'input','id':ident(),'type':descriptor(t)} for t in kinds];out=ident()
    return validate({'programId':program_id,'revision':revision,'entryName':selected['name'],'classes':[],'instructions':functions+inputs+[{'op':'call','id':out,'callee':fid,'args':[x['id'] for x in inputs]},{'op':'return','value':out}]})
