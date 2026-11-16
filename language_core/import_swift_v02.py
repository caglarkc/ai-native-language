"""Swift compiler-typed AST import for a conservative primitive P/0.2 subset.

The AST JSON format is compiler-version specific. Trapping arithmetic,
external bindings, objects and unhandled source syntax are rejected.
"""
import json
import re
import secrets
import shutil
import subprocess
from .codec import fail
from .schema_v02 import validate
from .lower_cfg_v02 import lower_cfg

_TYPES={'$ss5Int32VD':'i32','$ss5Int64VD':'i64','$sSbD':'bool'}
_OPS={
    's:s17FixedWidthIntegerPsE2apoiyxx_xtFZ':'add',
    's:s17FixedWidthIntegerPsE2asoiyxx_xtFZ':'sub',
    's:s17FixedWidthIntegerP2amoiyxx_xtFZ':'mul',
    's:s5Int32V2eeoiySbAB_ABtFZ':'eq','s:s5Int64V2eeoiySbAB_ABtFZ':'eq','s:Sb2eeoiyS2b_SbtFZ':'eq',
    's:s5Int32V1loiySbAB_ABtFZ':'lt','s:s5Int64V1loiySbAB_ABtFZ':'lt',
}


def import_swift(source,*,entry_name=None,program_id=None,swiftc=None,timeout=20):
    if not isinstance(source,str): fail('INVALID_FORMAT','Swift source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','Swift source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','Swift source size')
    if '#' in source or '@' in source: fail('UNSUPPORTED_FEATURE','Swift directives or attributes')
    executable=swiftc or shutil.which('swiftc')
    if not executable: fail('UNSUPPORTED_FEATURE','Swift compiler unavailable')
    try: done=subprocess.run([executable,'-dump-ast','-dump-ast-format','json','-'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Swift compiler deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Swift compiler unavailable')
    if done.returncode: fail('INVALID_FORMAT','Swift compiler rejected source')
    if len(done.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','Swift AST size')
    try: tree=json.loads(done.stdout)
    except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Swift AST response')
    version=tree.get('compiler_version',{})
    if (version.get('major'),version.get('minor'))!=('6','3'): fail('UNSUPPORTED_VERSION','Swift AST format')
    nodes=tree.get('items')
    if not isinstance(nodes,list) or not nodes or len(nodes)>1000 or any(x.get('_kind')!='func_decl' for x in nodes): fail('UNSUPPORTED_FEATURE','Swift top-level source')
    def typ(t):
        if t not in _TYPES: fail('UNSUPPORTED_FEATURE','Swift value type')
        return _TYPES[t]
    issued=set()
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in issued: issued.add(value);return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident();signatures={};names=set()
    for fn in nodes:
        try:
            name=fn['name']['base_name']['name'];usr=fn['usr'];parameters=fn['params'].get('params',[]);labels=fn['name'].get('args',[])
            if not isinstance(name,str) or name in names or not isinstance(usr,str) or usr in signatures or len(parameters)>64 or labels!=['']*len(parameters) or fn.get('thrown_type') or fn.get('async') or fn.get('generic_signature') or fn.get('attrs'): fail('UNSUPPORTED_FEATURE','Swift function form')
            names.add(name);kinds=[typ(p['interface_type']) for p in parameters]
            if any(p.get('default_arg') or p.get('variadic') or p.get('inout') for p in parameters): fail('UNSUPPORTED_FEATURE','Swift parameter form')
            names_of_params=[p['name']['base_name']['name'] for p in parameters]
            if len(names_of_params)!=len(set(names_of_params)): fail('INVALID_PROGRAM','Swift parameter names')
            signatures[usr]=(ident(),kinds,typ(fn['result']),name)
        except (KeyError,TypeError): fail('INVALID_FORMAT','Swift function AST')
    entries=[n for n in nodes if entry_name is None or n['name']['base_name']['name']==entry_name]
    if len(entries)!=1: fail('UNSUPPORTED_FEATURE','choose Swift entry')
    def expr(node,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Swift expression depth')
        k=node.get('_kind');t=typ(node.get('type'))
        if k=='single_value_stmt_expr':
            switch=node.get('stmt',{})
            if switch.get('_kind')!='switch_stmt': fail('UNSUPPORTED_FEATURE','Swift value statement')
            selector,selector_type=expr(switch['subject_expr'],region,scope,depth+1)
            if selector_type not in ('bool','i32','i64'): fail('UNSUPPORTED_FEATURE','Swift switch value selector')
            tests=[];blocks=[];default=None;bool_patterns=set();only_bool=True
            source_cases=switch.get('cases',[])
            if not source_cases: fail('UNSUPPORTED_FEATURE','Swift switch value cases')
            for case_index,case in enumerate(source_cases):
                labels=case.get('case_label_items',[]);body=case.get('body',{});elements=body.get('elements',[])
                if case.get('_kind')!='case_stmt' or not labels or body.get('_kind')!='brace_stmt' or len(elements)!=1 or elements[0].get('_kind')!='then_stmt' or not elements[0].get('implicit'): fail('UNSUPPORTED_FEATURE','Swift switch value arm')
                arm_region=[];arm_value,arm_type=expr(elements[0]['result'],arm_region,dict(scope),depth+1)
                if arm_type!=t: fail('UNSUPPORTED_FEATURE','Swift switch value type')
                arm_id=ident();blocks.append({'id':arm_id,'params':[],'body':arm_region,'term':{'kind':'yield','value':arm_value}})
                for label in labels:
                    if label.get('_kind')!='case_label_item' or 'where_expr' in label: fail('UNSUPPORTED_FEATURE','Swift switch value guard')
                    if label.get('default') is True:
                        if default is not None or case_index+1!=len(source_cases) or len(labels)!=1: fail('UNSUPPORTED_FEATURE','Swift switch value default')
                        default=arm_id;continue
                    pattern=label.get('pattern',{})
                    if pattern.get('_kind')=='pattern_bool' and selector_type=='bool' and pattern.get('value') in ('true','false'):
                        literal={'_kind':'boolean_literal_expr','type':'$sSbD','value':pattern['value']};bool_patterns.add(pattern['value'])
                    else:
                        only_bool=False;match=pattern.get('match_expr',{});args=match.get('args',{}).get('args',[])
                        if pattern.get('_kind')!='pattern_expr' or match.get('_kind')!='binary_expr' or match.get('fn',{}).get('decl',{}).get('decl_usr')!='s:s2teoiySbx_xtSQRzlF' or len(args)!=2: fail('UNSUPPORTED_FEATURE','Swift switch value pattern')
                        literal=args[0].get('expr',{})
                        if literal.get('_kind')!='integer_literal_expr' or literal.get('type')!=switch['subject_expr'].get('type'): fail('UNSUPPORTED_FEATURE','Swift switch value literal')
                    tests.append((literal,arm_id))
            if default is None and selector_type=='bool' and only_bool and bool_patterns=={'true','false'} and tests:
                default=tests[-1][1];tests=tests[:-1]
            if default is None: fail('UNSUPPORTED_FEATURE','Swift switch value exhaustiveness')
            test_ids=[ident() for _ in tests]
            for index,(literal,arm_id) in enumerate(tests):
                test_region=[];right,rt=expr(literal,test_region,scope,depth+1)
                if rt!=selector_type: fail('UNSUPPORTED_FEATURE','Swift switch value pattern type')
                equal=ident();test_region.append({'op':'eq','id':equal,'left':selector,'right':right});other=test_ids[index+1] if index+1<len(tests) else default
                blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':{'kind':'branch','condition':equal,'trueTarget':arm_id,'trueArgs':[],'falseTarget':other,'falseArgs':[]}})
            result=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':t},'entry':test_ids[0] if test_ids else default,'args':[],'blocks':blocks});return result,t
        if k=='load_expr':
            value,kind=expr(node['sub_expr'],region,scope,depth+1)
            if kind!=t: fail('INVALID_PROGRAM','Swift load type')
            return value,kind
        if k=='declref_expr':
            decl=node.get('decl',{});name=decl.get('base_name')
            if decl.get('decl_usr') or name not in scope: fail('UNRESOLVED_BINDING','Swift local')
            return scope[name]
        if k=='integer_literal_expr':
            value=node.get('value')
            if t not in ('i32','i64') or not isinstance(value,str) or not re.fullmatch(r'[0-9]+',value) or len(value)>19: fail('INVALID_PROGRAM','Swift integer literal')
            value=int(value)*(-1 if node.get('negative') else 1);bits=32 if t=='i32' else 64
            if not -(1<<(bits-1))<=value<(1<<(bits-1)): fail('INVALID_PROGRAM','Swift integer range')
            out=ident();region.append({'op':'const','id':out,'type':{'kind':t},'value':str(value)});return out,t
        if k=='boolean_literal_expr' and t=='bool' and node.get('value') in ('true','false'):
            out=ident();region.append({'op':'const','id':out,'type':{'kind':'bool'},'value':node['value']=='true'});return out,'bool'
        if k=='call_expr':
            target=node.get('fn',{}).get('decl',{}).get('decl_usr')
            if target not in signatures: fail('UNRESOLVED_BINDING','Swift call target')
            fid,expected,returns,_=signatures[target];arguments=node.get('args',{}).get('args',[])
            if any(a.get('label') for a in arguments): fail('UNSUPPORTED_FEATURE','Swift argument label')
            args=[expr(a['expr'],region,scope,depth+1) for a in arguments]
            if [kind for _,kind in args]!=expected or returns!=t: fail('INVALID_PROGRAM','Swift call signature')
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[v for v,_ in args]});return out,t
        if k=='ternary_expr':
            condition,ct=expr(node['cond_expr'],region,scope,depth+1)
            if ct!='bool': fail('INVALID_PROGRAM','Swift conditional type')
            yes_body=[];yes_value,yes_type=expr(node['then_expr'],yes_body,scope,depth+1)
            no_body=[];no_value,no_type=expr(node['else_expr'],no_body,scope,depth+1)
            if yes_type!=no_type or yes_type!=t: fail('INVALID_PROGRAM','Swift conditional branches')
            entry=ident();yes=ident();no=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},
                    {'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_value}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':t},'entry':entry,'args':[],'blocks':blocks});return out,t
        if k=='binary_expr':
            fn=node.get('fn',{});decl=fn.get('fn',{}).get('decl',{});usr=decl.get('decl_usr');op=_OPS.get(usr)
            args=node.get('args',{}).get('args',[])
            if usr in ('s:Sb2aaoiyS2b_SbyKXKtKFZ','s:Sb2oooiyS2b_SbyKXKtKFZ'):
                if len(args)!=2 or t!='bool' or args[1].get('expr',{}).get('_kind')!='autoclosure_expr': fail('INVALID_PROGRAM','Swift logical form')
                left,lt=expr(args[0]['expr'],region,scope,depth+1);rhs=[];right,rt=expr(args[1]['expr']['single_expr_body'],rhs,scope,depth+1)
                if lt!='bool' or rt!='bool': fail('INVALID_PROGRAM','Swift logical type')
                is_and=usr=='s:Sb2aaoiyS2b_SbyKXKtKFZ';short=ident();constant=[{'op':'const','id':short,'type':{'kind':'bool'},'value':not is_and}]
                entry=ident();yes=ident();no=ident();out=ident()
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                        {'id':yes,'params':[],'body':rhs if is_and else constant,'term':{'kind':'yield','value':right if is_and else short}},
                        {'id':no,'params':[],'body':constant if is_and else rhs,'term':{'kind':'yield','value':short if is_and else right}}]
                blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
            if not op: fail('UNSUPPORTED_FEATURE','Swift trapping or unresolved operator')
            if len(args)!=2: fail('INVALID_PROGRAM','Swift binary arguments')
            left,lt=expr(args[0]['expr'],region,scope,depth+1);right,rt=expr(args[1]['expr'],region,scope,depth+1)
            if lt!=rt or op in ('add','sub','mul','lt') and lt not in ('i32','i64') or t!=('bool' if op in ('eq','lt') else lt): fail('INVALID_PROGRAM','Swift binary types')
            # Require the exact standard-library overload for comparisons.
            usr=decl['decl_usr']
            if op in ('eq','lt') and (lt=='i32' and 'Int32' not in usr or lt=='i64' and 'Int64' not in usr or lt=='bool' and usr!='s:Sb2eeoiyS2b_SbtFZ'): fail('UNRESOLVED_BINDING','Swift operator overload')
            out=ident();region.append({'op':op,'id':out,'left':left,'right':right});return out,t
        fail('UNSUPPORTED_FEATURE','Swift expression')
    def statement(node,scope,returns,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Swift control depth')
        k=node.get('_kind');region=[]
        if k=='brace_stmt':
            for item in node.get('elements',[]): region.extend(statement(item,scope,returns,depth+1))
        elif k=='return_stmt':
            value,t=expr(node['result'],region,scope)
            if t!=returns: fail('INVALID_PROGRAM','Swift return type')
            region.append({'op':'return','value':value})
        elif k=='if_stmt':
            conditions=node.get('conditions',[])
            if len(conditions)!=1 or not node.get('else_stmt'): fail('UNSUPPORTED_FEATURE','Swift conditional form')
            value,t=expr(conditions[0],region,scope)
            if t!='bool': fail('INVALID_PROGRAM','Swift condition type')
            region.append({'op':'if','condition':value,'then':statement(node['then_stmt'],dict(scope),returns,depth+1),'else':statement(node['else_stmt'],dict(scope),returns,depth+1)})
        else: fail('UNSUPPORTED_FEATURE','Swift statement')
        return region
    functions=[]
    try:
        for fn in nodes:
            fid,kinds,returns,_=signatures[fn['usr']];scope={};params=[]
            for p,t in zip(fn['params'].get('params',[]),kinds):
                name=p['name']['base_name']['name'];value=ident();scope[name]=(value,t);params.append({'id':value,'type':{'kind':t}})
            pending=[fn['body']];has_loop=False;local_names=set(scope)
            while pending:
                item=pending.pop()
                if isinstance(item,dict):
                    if item.get('_kind') in ('while_stmt','repeat_while_stmt','defer_stmt','switch_stmt'): has_loop=True
                    if item.get('_kind')=='var_decl':
                        name=item.get('name',{}).get('base_name',{}).get('name')
                        if not isinstance(name,str) or name in local_names: fail('UNSUPPORTED_FEATURE','Swift local shadowing')
                        local_names.add(name)
                    pending.extend(item.values())
                elif isinstance(item,list): pending.extend(item)
            def cfg_record(item,depth=0):
                if depth>64: fail('RESOURCE_LIMIT','Swift CFG depth')
                kind=item.get('_kind')
                if kind=='brace_stmt':
                    elements=item.get('elements',[]);out=[];index=0
                    while index<len(elements):
                        part=elements[index]
                        if part.get('_kind')=='defer_stmt':
                            declaration=part.get('temp_decl',{});cleanup=declaration.get('body')
                            if declaration.get('_kind')!='func_decl' or not declaration.get('implicit') or not isinstance(cleanup,dict) or cleanup.get('_kind')!='brace_stmt': fail('UNSUPPORTED_FEATURE','Swift defer form')
                            remainder={'_kind':'brace_stmt','elements':elements[index+1:]}
                            out.append({'kind':'try','stateful':True,'body':cfg_record(remainder,depth+1),'finally':cfg_record(cleanup,depth+1)})
                            break
                        if part.get('_kind')=='pattern_binding_decl':
                            if index+1>=len(elements) or elements[index+1].get('_kind')!='var_decl': fail('UNSUPPORTED_FEATURE','Swift local declaration')
                            out.append({'kind':'local','binding':part,'variable':elements[index+1]});index+=2;continue
                        out.append(cfg_record(part,depth+1));index+=1
                    return {'kind':'sequence','items':out}
                if kind=='switch_stmt':
                    name='@switch_'+ident();cases=[];bool_patterns=set();subject=item.get('subject_expr')
                    if not isinstance(subject,dict) or typ(subject.get('type')) not in ('bool','i32','i64'): fail('UNSUPPORTED_FEATURE','Swift switch selector')
                    for case in item.get('cases',[]):
                        labels=case.get('case_label_items',[])
                        if case.get('_kind')!='case_stmt' or not labels or not isinstance(case.get('body'),dict): fail('UNSUPPORTED_FEATURE','Swift switch case')
                        body=cfg_record(case['body'],depth+1);body={'kind':'sequence','items':[body,{'kind':'break'}]}
                        for index,label in enumerate(labels):
                            if label.get('_kind')!='case_label_item' or 'where_expr' in label: fail('UNSUPPORTED_FEATURE','Swift switch guard')
                            if label.get('default') is True: condition=None
                            else:
                                pattern=label.get('pattern',{})
                                if pattern.get('_kind')=='pattern_bool' and subject.get('type')=='$sSbD' and pattern.get('value') in ('true','false'):
                                    value={'_kind':'boolean_literal_expr','type':'$sSbD','value':pattern['value']};bool_patterns.add(pattern['value'])
                                else:
                                    match=pattern.get('match_expr',{});args=match.get('args',{}).get('args',[])
                                    if pattern.get('_kind')!='pattern_expr' or match.get('_kind')!='binary_expr' or match.get('fn',{}).get('decl',{}).get('decl_usr')!='s:s2teoiySbx_xtSQRzlF' or len(args)!=2: fail('UNSUPPORTED_FEATURE','Swift switch pattern')
                                    value=args[0].get('expr',{})
                                    if value.get('_kind')!='integer_literal_expr' or value.get('type')!=subject.get('type'): fail('UNSUPPORTED_FEATURE','Swift switch literal')
                                condition={'synthetic':'switchEq','name':name,'case':value}
                            cases.append({'condition':condition,'body':body if index+1==len(labels) else {'kind':'sequence','items':[]}})
                    operation={'kind':'switch','cases':cases,'dropNames':[name]}
                    if bool_patterns=={'true','false'} and all(case['condition'] is not None for case in cases): operation['exhaustiveLast']=len(cases)-1
                    return {'kind':'sequence','items':[{'kind':'local','synthetic':'switchInit','name':name,'source':subject},operation]}
                if kind=='while_stmt':
                    conditions=item.get('conditions',[])
                    if len(conditions)!=1: fail('UNSUPPORTED_FEATURE','Swift loop condition')
                    return {'kind':'loop','condition':conditions[0],'body':cfg_record(item['body'],depth+1)}
                if kind=='repeat_while_stmt':
                    if not isinstance(item.get('cond'),dict) or not isinstance(item.get('body'),dict): fail('UNSUPPORTED_FEATURE','Swift repeat condition')
                    return {'kind':'loop','condition':item['cond'],'body':cfg_record(item['body'],depth+1),'postTest':True}
                if kind=='if_stmt':
                    conditions=item.get('conditions',[])
                    if len(conditions)!=1: fail('UNSUPPORTED_FEATURE','Swift branch condition')
                    return {'kind':'if','condition':conditions[0],'then':cfg_record(item['then_stmt'],depth+1),'else':cfg_record(item['else_stmt'],depth+1) if item.get('else_stmt') else {'kind':'sequence','items':[]}}
                if kind in ('break_stmt','continue_stmt'):
                    location=item.get('range',{})
                    if not isinstance(location.get('start'),int) or location.get('start')!=location.get('end'): fail('UNSUPPORTED_FEATURE','Swift labeled control')
                    return {'kind':'break' if kind=='break_stmt' else 'continue'}
                if kind=='return_stmt': return {'kind':'return','source':item}
                if kind=='assign_expr': return {'kind':'local','source':item}
                fail('UNSUPPORTED_FEATURE','Swift CFG statement')
            def cfg_leaf(item,local,depth):
                if item.get('synthetic')=='switchInit':
                    region=[];value,t=expr(item['source'],region,local,depth);local[item['name']]=(value,t);return region
                if 'binding' in item:
                    binding=item['binding'];variable=item['variable'];entries=binding.get('pattern_entries',[])
                    if len(entries)!=1: fail('UNSUPPORTED_FEATURE','Swift local binding')
                    entry=entries[0];pattern=entry.get('pattern',{})
                    if pattern.get('_kind')=='pattern_typed': pattern=pattern.get('sub_pattern',{})
                    name=pattern.get('name',{}).get('base_name',{}).get('name')
                    if pattern.get('_kind')!='pattern_named' or name!=variable.get('name',{}).get('base_name',{}).get('name') or name in local: fail('UNSUPPORTED_FEATURE','Swift local binding')
                    initial=entry.get('processed_init')
                    if not isinstance(initial,dict): fail('UNSUPPORTED_FEATURE','Swift local initializer')
                    region=[];value,t=expr(initial,region,local,depth)
                    if t!=typ(variable.get('interface_type')): fail('UNSUPPORTED_FEATURE','Swift local type')
                    local[name]=(value,t);return region
                source=item['source']
                if source['_kind']=='return_stmt': return statement(source,local,returns,depth)
                target=source.get('dest',{});name=target.get('decl',{}).get('base_name')
                if target.get('_kind')!='declref_expr' or target.get('decl',{}).get('decl_usr') or name not in local: fail('UNSUPPORTED_FEATURE','Swift local assignment')
                region=[];value,t=expr(source['src'],region,local,depth)
                if t!=local[name][1]: fail('UNSUPPORTED_FEATURE','Swift assignment type')
                local[name]=(value,t);return region
            def cfg_expression(node,region,local):
                if node.get('synthetic')=='switchEq':
                    left,t=local[node['name']];right,rt=expr(node['case'],region,local)
                    if t!=rt or t not in ('bool','i32','i64'): fail('UNSUPPORTED_FEATURE','Swift switch case type')
                    value=ident();region.append({'op':'eq','id':value,'left':left,'right':right});return value,'bool'
                return expr(node,region,local)
            body=lower_cfg(cfg_record(fn['body']),scope,ident=ident,expression=cfg_expression,leaf=cfg_leaf) if has_loop else statement(fn['body'],scope,returns)
            functions.append({'op':'function','id':fid,'params':params,'returns':{'kind':returns},'body':body})
        selected=entries[0];fid,kinds,returns,name=signatures[selected['usr']];inputs=[{'op':'input','id':ident(),'type':{'kind':t}} for t in kinds];out=ident()
        return validate({'programId':program_id,'revision':revision,'entryName':name,'classes':[],'instructions':functions+inputs+[{'op':'call','id':out,'callee':fid,'args':[x['id'] for x in inputs]},{'op':'return','value':out}]})
    except (KeyError,TypeError,IndexError,AttributeError,RecursionError): fail('INVALID_FORMAT','Swift AST structure')
