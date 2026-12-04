"""Ripper-bound, closed-world Ruby boolean/i32 function subset to P/0.2.

Entry inputs are Boolean or signed i32 Integer values. Runtime method
monkey-patching, ambient receiver overrides and all unhandled syntax are outside
this experimental closed-world profile and must not be assumed equivalent.
"""
import json
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from .codec import fail
from .schema_v02 import validate
from .lower_cfg_v02 import lower_cfg


def import_ruby(source,*,signature,entry_name=None,program_id=None,ruby=None,timeout=20):
    if not isinstance(source,str): fail('INVALID_FORMAT','Ruby source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','Ruby source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    exe=ruby or shutil.which('ruby')
    if not exe: fail('UNSUPPORTED_FEATURE','Ruby runtime unavailable')
    try: result=subprocess.run([exe,str(Path(__file__).parent/'ruby'/'parse.rb')],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Ruby parser deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Ruby runtime unavailable')
    if result.returncode: fail('INVALID_FORMAT','Ruby parse failed')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','Ruby AST size')
    try: tree=json.loads(result.stdout)
    except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Ruby parser response')
    if not isinstance(signature,dict) or set(signature) not in ({'params','returns'},{'params','returns','helpers'}): fail('INVALID_FORMAT','Ruby signature')
    def sig(value):
        if not isinstance(value,dict) or set(value)!={'params','returns'} or not isinstance(value['params'],list) or len(value['params'])>64 or any(x not in ('i32','bool') for x in value['params']) or value['returns'] not in ('i32','bool'): fail('INVALID_FORMAT','Ruby signature')
        return value['params'],value['returns']
    main_sig=sig({'params':signature['params'],'returns':signature['returns']});helpers=signature.get('helpers',{})
    if not isinstance(helpers,dict) or len(helpers)>1000: fail('INVALID_FORMAT','Ruby helper signatures')
    if not isinstance(tree,list) or len(tree)!=2 or tree[0]!='program' or not isinstance(tree[1],list) or not tree[1] or len(tree[1])>1000 or any(not isinstance(x,list) or x[0]!='def' for x in tree[1]): fail('UNSUPPORTED_FEATURE','Ruby top-level functions')
    nodes=tree[1];names=[n[1][1] for n in nodes]
    if len(names)!=len(set(names)): fail('INVALID_PROGRAM','duplicate Ruby method')
    if entry_name is None:
        if len(names)!=1: fail('UNSUPPORTED_FEATURE','Ruby entry selection')
        entry_name=names[0]
    if entry_name not in names or set(helpers)!=set(names)-{entry_name}: fail('UNRESOLVED_BINDING','Ruby method signatures')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident();signatures={}
    for node in nodes:
        name=node[1][1];args,returns=main_sig if name==entry_name else sig(helpers[name]);p=node[2]
        if p[0]=='paren': p=p[1]
        if not isinstance(p,list) or p[0]!='params' or len(p)!=8 or any(x is not None for x in p[2:]): fail('UNSUPPORTED_FEATURE','Ruby parameter form')
        params=p[1] or []
        if len(params)!=len(args) or any(x[0]!='@ident' for x in params): fail('INVALID_PROGRAM','Ruby parameters')
        ids=[x[1] for x in params]
        if len(ids)!=len(set(ids)) or set(ids)&set(names): fail('UNSUPPORTED_FEATURE','Ruby method shadowing')
        body=node[3]
        if body[0]!='bodystmt' or any(x is not None for x in body[2:]): fail('UNSUPPORTED_FEATURE','Ruby rescue or ensure')
        signatures[name]=(ident(),args,returns)
    def expression(node,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Ruby expression depth')
        if not isinstance(node,list) or not node: fail('INVALID_FORMAT','Ruby expression AST')
        k=node[0]
        if k=='case':
            subject=node[1];selector=None;selector_type=None
            if subject is not None:
                selector,selector_type=expression(subject,region,scope,depth+1)
                if selector_type not in ('bool','i32'): fail('UNSUPPORTED_FEATURE','Ruby case value subject')
            clause=node[2];tests=[];blocks=[];default=None;result_type=None;bool_patterns=set();only_bool=True
            while clause is not None:
                if not isinstance(clause,list) or not clause: fail('UNSUPPORTED_FEATURE','Ruby case value clause')
                if clause[0]=='else': labels=None;body=clause[1];following=None
                elif clause[0]=='when' and len(clause)==4 and isinstance(clause[1],list) and clause[1]: labels=clause[1];body=clause[2];following=clause[3]
                else: fail('UNSUPPORTED_FEATURE','Ruby case value clause')
                if not isinstance(body,list) or len(body)!=1: fail('UNSUPPORTED_FEATURE','Ruby case value body')
                arm_region=[];arm_value,t=expression(body[0],arm_region,dict(scope),depth+1)
                if t not in ('bool','i32') or result_type is not None and t!=result_type: fail('UNSUPPORTED_FEATURE','Ruby case value type')
                result_type=t;arm_id=ident();blocks.append({'id':arm_id,'params':[],'body':arm_region,'term':{'kind':'yield','value':arm_value}})
                if labels is None:
                    if default is not None: fail('UNSUPPORTED_FEATURE','Ruby case value else')
                    default=arm_id
                else:
                    for label in labels:
                        literal=isinstance(label,list) and (label[0]=='@int' or label[0]=='unary' and len(label)==3 and label[1]=='-@' and isinstance(label[2],list) and label[2][0]=='@int' or label[0]=='var_ref' and label[1][:2] in (['@kw','true'],['@kw','false']))
                        if selector is not None and not literal: fail('UNSUPPORTED_FEATURE','Ruby case value matcher')
                        if literal and label[0]=='var_ref': bool_patterns.add(label[1][1])
                        else: only_bool=False
                        tests.append((label,arm_id))
                clause=following
            if default is None and selector_type=='bool' and only_bool and bool_patterns=={'true','false'} and tests:
                default=tests[-1][1];tests=tests[:-1]
            if default is None: fail('UNSUPPORTED_FEATURE','Ruby case value exhaustiveness')
            test_ids=[ident() for _ in tests]
            for index,(label,arm_id) in enumerate(tests):
                test_region=[];right,t=expression(label,test_region,scope,depth+1)
                if selector is None:
                    if t=='bool': condition=right
                    elif t=='i32': condition=ident();test_region.append({'op':'const','id':condition,'type':{'kind':'bool'},'value':True})
                    else: fail('UNSUPPORTED_FEATURE','Ruby case value truthiness')
                else:
                    condition=ident();test_region.append({'op':'eq','id':condition,'left':selector,'right':right} if selector_type==t else {'op':'const','id':condition,'type':{'kind':'bool'},'value':False})
                other=test_ids[index+1] if index+1<len(tests) else default
                blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':{'kind':'branch','condition':condition,'trueTarget':arm_id,'trueArgs':[],'falseTarget':other,'falseArgs':[]}})
            result=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':result_type},'entry':test_ids[0] if test_ids else default,'args':[],'blocks':blocks});return result,result_type
        if k=='var_ref':
            token=node[1]
            if token[0]=='@ident':
                if token[1] not in scope: fail('UNRESOLVED_BINDING','Ruby local')
                return scope[token[1]]
            if token[0]=='@kw' and token[1] in ('true','false'):
                out=ident();region.append({'op':'const','id':out,'type':{'kind':'bool'},'value':token[1]=='true'});return out,'bool'
        if k=='@int':
            raw=node[1]
            if not re.fullmatch(r'(?:0|[1-9][0-9]*)',raw) or len(raw)>10 or int(raw)>=(1<<31): fail('UNSUPPORTED_FEATURE','Ruby integer literal')
            out=ident();region.append({'op':'const','id':out,'type':{'kind':'i32'},'value':raw});return out,'i32'
        if k=='unary':
            if node[1]=='-@' and node[2][0]=='@int':
                raw=node[2][1]
                if not re.fullmatch(r'(?:0|[1-9][0-9]*)',raw) or len(raw)>10 or int(raw)>1<<31: fail('UNSUPPORTED_FEATURE','Ruby integer literal')
                out=ident();region.append({'op':'const','id':out,'type':{'kind':'i32'},'value':str(-int(raw))});return out,'i32'
            if node[1]=='!':
                value,t=expression(node[2],region,scope,depth+1)
                if t!='bool': fail('UNSUPPORTED_FEATURE','Ruby truthiness')
                out=ident();region.append({'op':'not','id':out,'value':value});return out,'bool'
        if k=='binary' and node[2] in ('&&','||','and','or'):
            left,lt=expression(node[1],region,scope,depth+1)
            if lt!='bool': fail('UNSUPPORTED_FEATURE','Ruby truthiness')
            rhs=[];right,rt=expression(node[3],rhs,scope,depth+1)
            if rt!='bool': fail('UNSUPPORTED_FEATURE','Ruby logical operand')
            is_and=node[2] in ('&&','and');short=ident();constant=[{'op':'const','id':short,'type':{'kind':'bool'},'value':not is_and}]
            entry=ident();yes=ident();no=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':rhs if is_and else constant,'term':{'kind':'yield','value':right if is_and else short}},
                    {'id':no,'params':[],'body':constant if is_and else rhs,'term':{'kind':'yield','value':short if is_and else right}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
        if k=='ifop':
            condition,t=expression(node[1],region,scope,depth+1)
            if t!='bool': fail('UNSUPPORTED_FEATURE','Ruby truthiness')
            yes_body=[];yes_value,yes_type=expression(node[2],yes_body,scope,depth+1)
            no_body=[];no_value,no_type=expression(node[3],no_body,scope,depth+1)
            if yes_type!=no_type: fail('UNSUPPORTED_FEATURE','Ruby conditional type')
            entry=ident();yes=ident();no=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},
                    {'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_value}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':yes_type},'entry':entry,'args':[],'blocks':blocks});return out,yes_type
        if k=='binary' and node[2] in ('==','!=','<','>','<=','>='):
            left,lt=expression(node[1],region,scope,depth+1);right,rt=expression(node[3],region,scope,depth+1);operator=node[2]
            if lt!=rt or operator not in ('==','!=') and lt!='i32': fail('UNSUPPORTED_FEATURE','Ruby comparison types')
            if operator in ('>','<='): left,right=right,left
            out=ident();region.append({'op':'eq' if operator in ('==','!=') else 'lt','id':out,'left':left,'right':right})
            if operator in ('!=','<=','>='):
                inverse=ident();region.append({'op':'not','id':inverse,'value':out});out=inverse
            return out,'bool'
        if k=='method_add_arg' and node[1][0]=='fcall' and node[2][0]=='arg_paren':
            name=node[1][1][1];argument=node[2][1]
            if name in scope or name not in signatures: fail('UNRESOLVED_BINDING','Ruby call target')
            if argument is None: nodes=[]
            elif argument[0]=='args_add_block' and argument[2] is False: nodes=argument[1]
            else: fail('UNSUPPORTED_FEATURE','Ruby call arguments')
            fid,expected,returns=signatures[name];args=[expression(x,region,scope,depth+1) for x in nodes]
            if [t for _,t in args]!=expected: fail('INVALID_PROGRAM','Ruby call signature')
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[x for x,_ in args]});return out,returns
        fail('UNSUPPORTED_FEATURE','Ruby expression')
    def result_statement(items,scope,returns,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Ruby control depth')
        if not isinstance(items,list) or len(items)!=1: fail('UNSUPPORTED_FEATURE','Ruby function body')
        node=items[0];region=[]
        if node[0]=='if':
            value,t=expression(node[1],region,scope)
            if t!='bool': fail('UNSUPPORTED_FEATURE','Ruby truthiness')
            if not isinstance(node[3],list) or node[3][0]!='else': fail('UNSUPPORTED_FEATURE','Ruby conditional else')
            region.append({'op':'if','condition':value,'then':result_statement(node[2],dict(scope),returns,depth+1),'else':result_statement(node[3][1],dict(scope),returns,depth+1)})
        else:
            if node[0]=='return':
                args=node[1]
                if not isinstance(args,list) or args[0]!='args_add_block' or args[2] is not False or len(args[1])!=1: fail('UNSUPPORTED_FEATURE','Ruby return')
                node=args[1][0]
            value,t=expression(node,region,scope)
            if t!=returns: fail('INVALID_PROGRAM','Ruby return type')
            region.append({'op':'return','value':value})
        return region
    functions=[]
    for node in nodes:
        name=node[1][1];fid,kinds,returns=signatures[name];p=node[2][1] if node[2][0]=='paren' else node[2];parameters=p[1] or [];scope={};params=[]
        for param,t in zip(parameters,kinds):
            value=ident();scope[param[1]]=(value,t);params.append({'id':value,'type':{'kind':t}})
        def cfg_items(items,depth=0,implicit=False):
            if depth>64 or not isinstance(items,list): fail('UNSUPPORTED_FEATURE','Ruby CFG body')
            output=[]
            for index,item in enumerate(items):
                if not isinstance(item,list) or not item: fail('UNSUPPORTED_FEATURE','Ruby CFG statement')
                kind=item[0]
                if kind=='begin':
                    spec=item[1]
                    if not isinstance(spec,list) or len(spec)!=5 or spec[0]!='bodystmt' or spec[2] is not None or spec[3] is not None or not isinstance(spec[4],list) or spec[4][0]!='ensure': fail('UNSUPPORTED_FEATURE','Ruby CFG rescue or ensure')
                    def writes(value):
                        found=set();pending=[value]
                        while pending:
                            entry=pending.pop()
                            if isinstance(entry,list):
                                if entry and entry[0]=='assign' and isinstance(entry[1],list) and entry[1][0]=='var_field' and entry[1][1][0]=='@ident': found.add(entry[1][1][1])
                                pending.extend(entry)
                        return found
                    cleanup=spec[4][1];stateful=bool(writes(spec[1])|writes(cleanup))
                    output.append({'kind':'try','stateful':stateful,'body':cfg_items(spec[1],depth+1),'finally':cfg_items(cleanup,depth+1)});continue
                if kind=='void_stmt' or not implicit and kind=='var_ref' and item[1][:2]==['@kw','nil']: continue
                if kind=='case':
                    if implicit and index==len(items)-1:
                        pending=item[2];value_form=True
                        while pending is not None:
                            if not isinstance(pending,list) or not pending: value_form=False;break
                            if pending[0]=='when' and len(pending)==4: body=pending[2];pending=pending[3]
                            elif pending[0]=='else' and len(pending)==2: body=pending[1];pending=None
                            else: value_form=False;break
                            if not isinstance(body,list) or len(body)!=1 or not isinstance(body[0],list) or body[0][0]=='return': value_form=False;break
                        if value_form: output.append({'kind':'return','source':item});continue
                    name='@case_'+ident();subject=item[1]
                    clause=item[2];cases=[];bool_patterns=set();only_bool=True;has_default=False
                    while clause is not None:
                        if not isinstance(clause,list) or not clause: fail('UNSUPPORTED_FEATURE','Ruby case clause')
                        if clause[0]=='else':
                            if len(clause)!=2: fail('UNSUPPORTED_FEATURE','Ruby case else')
                            has_default=True;cases.append({'condition':None,'body':{'kind':'sequence','items':[cfg_items(clause[1],depth+1),{'kind':'switchExit'}]}});break
                        if clause[0]!='when' or len(clause)!=4 or not isinstance(clause[1],list) or not clause[1]: fail('UNSUPPORTED_FEATURE','Ruby case when')
                        body={'kind':'sequence','items':[cfg_items(clause[2],depth+1),{'kind':'switchExit'}]}
                        for position,value in enumerate(clause[1]):
                            literal=isinstance(value,list) and (value[0]=='@int' or value[0]=='unary' and len(value)==3 and value[1]=='-@' and isinstance(value[2],list) and value[2][0]=='@int' or value[0]=='var_ref' and value[1][:2] in (['@kw','true'],['@kw','false']))
                            if subject is not None and not literal: fail('UNSUPPORTED_FEATURE','Ruby case matcher')
                            if literal and value[0]=='var_ref': bool_patterns.add(value[1][1])
                            else: only_bool=False
                            condition={'synthetic':'rubyCaseTruthy','value':value} if subject is None else {'synthetic':'rubyCaseEq','name':name,'value':value}
                            cases.append({'condition':condition,'body':body if position+1==len(clause[1]) else {'kind':'sequence','items':[]}})
                        clause=clause[3]
                    operation={'kind':'switch','cases':cases,'dropNames':[name] if subject is not None else [],'unlabeledBreak':False};exhaustive=subject is not None and not has_default and only_bool and bool_patterns=={'true','false'}
                    if subject is not None: output.append({'kind':'local','source':{'synthetic':'rubyCaseInit','name':name,'value':subject,'exhaustive':exhaustive,'operation':operation}})
                    output.append(operation);continue
                if kind in ('while','until','while_mod','until_mod'):
                    if implicit and index==len(items)-1: fail('UNSUPPORTED_FEATURE','Ruby implicit loop result')
                    condition=['unary','!',item[1]] if kind in ('until','until_mod') else item[1]
                    if kind in ('while_mod','until_mod'):
                        payload=item[2];post=isinstance(payload,list) and payload and payload[0]=='begin'
                        if post:
                            spec=payload[1]
                            if not isinstance(spec,list) or len(spec)!=5 or spec[0]!='bodystmt' or spec[2] is not None or spec[3] is not None: fail('UNSUPPORTED_FEATURE','Ruby modifier loop rescue')
                            body=cfg_items(spec[1],depth+1) if spec[4] is None else cfg_items([payload],depth+1)
                        else: body=cfg_items([payload],depth+1)
                    else: body=cfg_items(item[2],depth+1);post=False
                    output.append({'kind':'loop','condition':condition,'body':body,'postTest':post});continue
                if kind=='if':
                    other=item[3]
                    if other is not None and (not isinstance(other,list) or other[0]!='else'): fail('UNSUPPORTED_FEATURE','Ruby CFG else')
                    if implicit and index==len(items)-1: fail('UNSUPPORTED_FEATURE','Ruby implicit conditional return')
                    output.append({'kind':'if','condition':item[1],'then':cfg_items(item[2],depth+1),'else':cfg_items(other[1],depth+1) if other else {'kind':'sequence','items':[]}});continue
                if kind in ('break','next'):
                    if len(item)!=2 or item[1]!=[]: fail('UNSUPPORTED_FEATURE','Ruby loop control value')
                    output.append({'kind':'break' if kind=='break' else 'continue'});continue
                if kind=='assign': output.append({'kind':'local','source':item});continue
                if kind=='return' or implicit and index==len(items)-1: output.append({'kind':'return','source':item});continue
                fail('UNSUPPORTED_FEATURE','Ruby CFG statement')
            return {'kind':'sequence','items':output}
        def cfg_leaf(item,local,depth):
            source=item['source']
            if isinstance(source,dict) and source.get('synthetic')=='rubyCaseInit':
                region=[];value,t=expression(source['value'],region,local,depth)
                if t not in ('bool','i32'): fail('UNSUPPORTED_FEATURE','Ruby case subject')
                if t=='bool' and source['exhaustive']: source['operation']['exhaustiveLast']=len(source['operation']['cases'])-1
                local[source['name']]=(value,t);return region
            if item['kind']=='return': return result_statement([source],local,returns,depth)
            target=source[1]
            if not isinstance(target,list) or len(target)!=2 or target[0]!='var_field' or target[1][0]!='@ident': fail('UNSUPPORTED_FEATURE','Ruby CFG assignment')
            name=target[1][1]
            if name not in local: fail('UNSUPPORTED_FEATURE','Ruby CFG unbound assignment')
            region=[];value,t=expression(source[2],region,local,depth+1)
            if t!=local[name][1]: fail('UNSUPPORTED_FEATURE','Ruby CFG assignment type')
            local[name]=(value,t);return region
        def cfg_expression(node,region,local):
            if isinstance(node,dict) and node.get('synthetic')=='rubyCaseTruthy':
                value,t=expression(node['value'],region,local)
                if t=='bool': return value,'bool'
                if t=='i32': result=ident();region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':True});return result,'bool'
                fail('UNSUPPORTED_FEATURE','Ruby case truthiness')
            if isinstance(node,dict) and node.get('synthetic')=='rubyCaseEq':
                left,t=local[node['name']];right,rt=expression(node['value'],region,local)
                value=ident();region.append({'op':'eq','id':value,'left':left,'right':right} if t==rt else {'op':'const','id':value,'type':{'kind':'bool'},'value':False});return value,'bool'
            return expression(node,region,local)
        pending=[node[3][1]];has_loop=False
        while pending:
            item=pending.pop()
            if isinstance(item,list):
                if item and item[0] in ('while','until','while_mod','until_mod','begin','case'): has_loop=True;break
                pending.extend(item)
        body=lower_cfg(cfg_items(node[3][1],implicit=True),scope,ident=ident,expression=cfg_expression,leaf=cfg_leaf) if has_loop else result_statement(node[3][1],scope,returns)
        functions.append({'op':'function','id':fid,'params':params,'returns':{'kind':returns},'body':body})
    fid,kinds,returns=signatures[entry_name];inputs=[{'op':'input','id':ident(),'type':{'kind':t}} for t in kinds];out=ident()
    return validate({'programId':program_id,'revision':revision,'entryName':entry_name,'classes':[],'instructions':functions+inputs+[{'op':'call','id':out,'callee':fid,'args':[x['id'] for x in inputs]},{'op':'return','value':out}]})
