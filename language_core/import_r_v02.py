"""R Tree-sitter source subset for scalar P/0.2 under explicit input domains.

The R profile admits finite whole numeric doubles in i32 range excluding negative zero, and booleans;
NA/NaN, alternate dispatch, environment overrides and arithmetic are excluded.
A closed named-list subset uses copy-on-replacement value semantics.
This grammar parser is not R's parser or a type checker.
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


def import_r(source,*,signature,entry_name=None,program_id=None,node=None,timeout=20):
    if not isinstance(source,str): fail('INVALID_FORMAT','R source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','R source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    exe=node or shutil.which('node');parser=Path(__file__).parent/'javascript'/'parse_r.cjs'
    if not exe or not (parser.parent/'node_modules'/'@davisvaughan'/'tree-sitter-r'/'package.json').is_file(): fail('UNSUPPORTED_FEATURE','R grammar dependency unavailable')
    try: result=subprocess.run([exe,str(parser)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','R grammar deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','R parser unavailable')
    if result.returncode: fail('UNSUPPORTED_FEATURE','R syntax or grammar')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','R AST size')
    try: tree=json.loads(result.stdout)
    except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','R parser response')
    if not isinstance(signature,dict) or set(signature) not in ({'params','returns'},{'params','returns','helpers'}): fail('INVALID_FORMAT','R signature')
    def sig(value):
        if not isinstance(value,dict) or set(value)!={'params','returns'} or not isinstance(value['params'],list) or len(value['params'])>64 or any(x not in ('i32','bool') for x in value['params']) or value['returns'] not in ('i32','bool'): fail('INVALID_FORMAT','R signature')
        return value['params'],value['returns']
    main_sig=sig({'params':signature['params'],'returns':signature['returns']});helpers=signature.get('helpers',{})
    if not isinstance(helpers,dict) or len(helpers)>1000: fail('INVALID_FORMAT','R helper signatures')
    def children(n): return [x['node'] for x in n['children']]
    def field(n,name):
        values=[x['node'] for x in n['children'] if x['field']==name]
        if len(values)!=1: fail('UNSUPPORTED_FEATURE','R AST field')
        return values[0]
    def text(n): return raw[n['start']:n['end']].decode('ascii')
    units=children(tree)
    if not units or len(units)>1000: fail('UNSUPPORTED_FEATURE','R functions')
    records=[];names=set()
    for node in units:
        if node['type']!='binary_operator' or node.get('operator')!='<-': fail('UNSUPPORTED_FEATURE','R top-level assignment')
        lhs=field(node,'lhs');rhs=field(node,'rhs')
        if lhs['type']!='identifier' or rhs['type']!='function_definition': fail('UNSUPPORTED_FEATURE','R function form')
        name=text(lhs)
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',name) or name=='return' or name in names: fail('INVALID_PROGRAM','R function name')
        names.add(name);params=[]
        for param in children(field(rhs,'parameters')):
            if param['type']=='comma': continue
            if param['type']!='parameter' or len(children(param))!=1: fail('UNSUPPORTED_FEATURE','R parameter form')
            var=field(param,'name')
            if var['type']!='identifier' or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',text(var)): fail('UNSUPPORTED_FEATURE','R parameter name')
            params.append(text(var))
        if len(params)>64 or len(set(params))!=len(params): fail('INVALID_PROGRAM','R parameters')
        records.append({'name':name,'params':params,'body':field(rhs,'body')})
    if entry_name is None:
        if len(records)!=1: fail('UNSUPPORTED_FEATURE','R entry selection')
        entry_name=records[0]['name']
    if entry_name not in names or set(helpers)!=names-{entry_name}: fail('UNRESOLVED_BINDING','R helper signatures')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident();functions={};list_shapes={};class_ids={};class_fields={}
    def descriptor(kind):
        return {'kind':'ref','nominal':class_ids[kind.split(':',1)[1]],'nullable':False} if kind.startswith(('list:','env:')) else {'kind':kind}
    for r in records:
        kinds,returns=main_sig if r['name']==entry_name else sig(helpers[r['name']])
        if len(kinds)!=len(r['params']) or set(r['params'])&names: fail('INVALID_PROGRAM','R function signature')
        functions[r['name']]=(ident(),kinds,returns)
    def expression(node,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','R expression depth')
        k=node['type'];value=text(node)
        if k=='extract_operator' and node.get('operator')=='$':
            target=field(node,'lhs');member=field(node,'rhs')
            if member['type']!='identifier': fail('UNSUPPORTED_FEATURE','R list field')
            obj,t=expression(target,region,scope,depth+1);name=text(member);fields=class_fields.get(t.split(':',1)[1],[]) if t.startswith(('list:','env:')) else []
            matches=[item for item in fields if item[0]==name]
            if len(matches)!=1: fail('UNSUPPORTED_FEATURE','R missing or partially matched list field')
            out=ident();region.append({'op':'load','id':out,'object':obj,'field':name});return out,matches[0][1]
        if k=='call' and field(node,'function')['type']=='identifier' and text(field(node,'function'))=='list2env':
            if 'list2env' in scope or 'list2env' in functions or 'emptyenv' in scope or 'emptyenv' in functions: fail('UNSUPPORTED_FEATURE','R masked environment constructor')
            args=[arg for arg in children(field(node,'arguments')) if arg['type']!='comma']
            if len(args)!=2 or any(arg['type']!='argument' for arg in args) or len(children(args[0]))!=1 or len(children(args[1]))!=2 or text(field(args[1],'name'))!='parent': fail('UNSUPPORTED_FEATURE','R environment constructor arguments')
            parent=field(args[1],'value')
            if parent['type']!='call' or field(parent,'function')['type']!='identifier' or text(field(parent,'function'))!='emptyenv' or children(field(parent,'arguments')): fail('UNSUPPORTED_FEATURE','R environment parent')
            value,t=expression(field(args[0],'value'),region,scope,depth+1)
            if not t.startswith('list:'): fail('UNSUPPORTED_FEATURE','R environment initial bindings')
            name=t.split(':',1)[1];values={}
            for field_name,_ in class_fields[name]:
                loaded=ident();region.append({'op':'load','id':loaded,'object':value,'field':field_name});values[field_name]=loaded
            out=ident();region.append({'op':'alloc','id':out,'class':class_ids[name],'fields':values});return out,'env:'+name
        if k=='call' and field(node,'function')['type']=='identifier' and text(field(node,'function'))=='list':
            if 'list' in scope or 'list' in functions: fail('UNSUPPORTED_FEATURE','R masked list function')
            values={};types={}
            for arg in children(field(node,'arguments')):
                if arg['type']=='comma': continue
                if arg['type']!='argument' or len(children(arg))!=2: fail('UNSUPPORTED_FEATURE','R named list argument')
                key=field(arg,'name');value_node=field(arg,'value');name=text(key)
                if key['type']!='identifier' or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',name) or name in values: fail('UNSUPPORTED_FEATURE','R list field name')
                value,t=expression(value_node,region,scope,depth+1);values[name]=value;types[name]=t
            shape=tuple(sorted(types.items()))
            if shape not in list_shapes:
                name='RList_'+str(len(list_shapes));list_shapes[shape]=name;class_ids[name]=ident();class_fields[name]=list(shape)
            name=list_shapes[shape];out=ident();region.append({'op':'alloc','id':out,'class':class_ids[name],'fields':values});return out,'list:'+name
        if k=='identifier':
            if value not in scope: fail('UNRESOLVED_BINDING','R variable')
            return scope[value]
        if k in ('true','false'):
            out=ident();region.append({'op':'const','id':out,'type':{'kind':'bool'},'value':k=='true'});return out,'bool'
        if k=='float':
            if not re.fullmatch(r'(?:0|[1-9][0-9]*)',value) or len(value)>10 or int(value)>=1<<31: fail('UNSUPPORTED_FEATURE','R numeric literal')
            out=ident();region.append({'op':'const','id':out,'type':{'kind':'i32'},'value':value});return out,'i32'
        if k=='unary_operator':
            op=node.get('operator');child=field(node,'rhs')
            if op=='-' and child['type']=='float':
                raw_value=text(child)
                if not re.fullmatch(r'(?:0|[1-9][0-9]*)',raw_value) or len(raw_value)>10 or int(raw_value)>1<<31: fail('UNSUPPORTED_FEATURE','R numeric literal')
                out=ident();region.append({'op':'const','id':out,'type':{'kind':'i32'},'value':str(-int(raw_value))});return out,'i32'
            if op=='!':
                value_id,t=expression(child,region,scope,depth+1)
                if t!='bool': fail('UNSUPPORTED_FEATURE','R logical operand')
                out=ident();region.append({'op':'not','id':out,'value':value_id});return out,'bool'
        if k=='binary_operator' and node.get('operator') in ('&&','||'):
            left,lt=expression(field(node,'lhs'),region,scope,depth+1)
            if lt!='bool': fail('UNSUPPORTED_FEATURE','R logical operand')
            rhs=[];right,rt=expression(field(node,'rhs'),rhs,scope,depth+1)
            if rt!='bool': fail('UNSUPPORTED_FEATURE','R logical operand')
            is_and=node['operator']=='&&';short=ident();constant=[{'op':'const','id':short,'type':{'kind':'bool'},'value':not is_and}]
            entry=ident();yes=ident();no=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':rhs if is_and else constant,'term':{'kind':'yield','value':right if is_and else short}},
                    {'id':no,'params':[],'body':constant if is_and else rhs,'term':{'kind':'yield','value':short if is_and else right}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
        if k=='binary_operator' and node.get('operator') in ('==','!=','<','>','<=','>='):
            operator=node['operator'];left,lt=expression(field(node,'lhs'),region,scope,depth+1);right,rt=expression(field(node,'rhs'),region,scope,depth+1)
            if lt.startswith(('list:','env:')) or rt.startswith(('list:','env:')): fail('UNSUPPORTED_FEATURE','R compound comparison')
            if lt!=rt or operator not in ('==','!=') and lt!='i32': fail('UNSUPPORTED_FEATURE','R comparison types')
            if operator in ('>','<='): left,right=right,left
            out=ident();region.append({'op':'eq' if operator in ('==','!=') else 'lt','id':out,'left':left,'right':right})
            if operator in ('!=','<=','>='):
                inverse=ident();region.append({'op':'not','id':inverse,'value':out});out=inverse
            return out,'bool'
        if k=='call':
            target=field(node,'function')
            if target['type']!='identifier': fail('UNSUPPORTED_FEATURE','R dynamic call')
            name=text(target)
            if name in scope or name not in functions: fail('UNRESOLVED_BINDING','R call binding')
            args=[]
            for arg in children(field(node,'arguments')):
                if arg['type']=='comma': continue
                if arg['type']!='argument' or len(children(arg))!=1: fail('UNSUPPORTED_FEATURE','R argument form')
                arg_value=field(arg,'value')
                if text(arg).strip()!=text(arg_value).strip(): fail('UNSUPPORTED_FEATURE','R named argument')
                args.append(expression(arg_value,region,scope,depth+1))
            fid,expected,returns=functions[name]
            if [t for _,t in args]!=expected: fail('INVALID_PROGRAM','R call signature')
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[x for x,_ in args]});return out,returns
        fail('UNSUPPORTED_FEATURE','R expression')
    def statement(node,scope,returns,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','R control depth')
        if node['type']=='braced_expression':
            parts=children(node)
            if len(parts)!=1: fail('UNSUPPORTED_FEATURE','R body form')
            return statement(parts[0],scope,returns,depth+1)
        region=[]
        if node['type']=='if_statement':
            condition,t=expression(field(node,'condition'),region,scope)
            if t!='bool': fail('UNSUPPORTED_FEATURE','R truthiness')
            region.append({'op':'if','condition':condition,'then':statement(field(node,'consequence'),dict(scope),returns,depth+1),'else':statement(field(node,'alternative'),dict(scope),returns,depth+1)});return region
        if node['type']=='call' and text(field(node,'function'))=='return':
            args=[x for x in children(field(node,'arguments')) if x['type']!='comma']
            if len(args)!=1 or args[0]['type']!='argument': fail('UNSUPPORTED_FEATURE','R return')
            node=field(args[0],'value')
        value,t=expression(node,region,scope)
        if t!=returns: fail('INVALID_PROGRAM','R return type')
        region.append({'op':'return','value':value});return region
    def list_block(node,scope,returns):
        parts=children(node);region=[]
        for index,item in enumerate(parts):
            if item['type']=='binary_operator' and item.get('operator')=='<-':
                left=field(item,'lhs');right=field(item,'rhs')
                if left['type']=='identifier':
                    name=text(left)
                    if name in functions or name in ('list','list2env','emptyenv'): fail('UNSUPPORTED_FEATURE','R local function masking')
                    value,t=expression(right,region,scope)
                    if name in scope and scope[name][1]!=t: fail('UNSUPPORTED_FEATURE','R local type change')
                    scope[name]=(value,t)
                elif left['type']=='extract_operator' and left.get('operator')=='$':
                    target=field(left,'lhs');member=field(left,'rhs')
                    if target['type']!='identifier' or member['type']!='identifier' or text(target) not in scope: fail('UNSUPPORTED_FEATURE','R list replacement target')
                    obj,t=scope[text(target)];fields=class_fields.get(t.split(':',1)[1],[]) if t.startswith(('list:','env:')) else [];name=text(member);match=[item for item in fields if item[0]==name]
                    if len(match)!=1: fail('UNSUPPORTED_FEATURE','R list replacement field')
                    value,kind=expression(right,region,scope)
                    if kind!=match[0][1]: fail('UNSUPPORTED_FEATURE','R list field type change')
                    if t.startswith('env:'):
                        if index==len(parts)-1: fail('UNSUPPORTED_FEATURE','R assignment implicit return')
                        region.append({'op':'store','object':obj,'field':name,'value':value});continue
                    copied={}
                    for field_name,_ in fields:
                        if field_name==name: copied[field_name]=value
                        else:
                            loaded=ident();region.append({'op':'load','id':loaded,'object':obj,'field':field_name});copied[field_name]=loaded
                    replacement=ident();region.append({'op':'alloc','id':replacement,'class':class_ids[t.split(':',1)[1]],'fields':copied});scope[text(target)]=(replacement,t)
                else: fail('UNSUPPORTED_FEATURE','R assignment target')
                if index==len(parts)-1: fail('UNSUPPORTED_FEATURE','R assignment implicit return')
            elif index==len(parts)-1: region.extend(statement(item,scope,returns))
            else: fail('UNSUPPORTED_FEATURE','R list block statement')
        return region
    definitions=[]
    for record in records:
        fid,kinds,returns=functions[record['name']];scope={};params=[]
        for name,t in zip(record['params'],kinds):
            value=ident();scope[name]=(value,t);params.append({'id':value,'type':{'kind':t}})
        def cfg_record(n,depth=0,implicit=False):
            if depth>64: fail('RESOURCE_LIMIT','R CFG depth')
            kind=n['type'];parts=children(n)
            if kind=='braced_expression':
                return {'kind':'sequence','items':[cfg_record(item,depth+1,implicit and index==len(parts)-1) for index,item in enumerate(parts)]}
            if kind=='while_statement':
                return {'kind':'loop','condition':field(n,'condition'),'body':cfg_record(field(n,'body'),depth+1)}
            if kind=='if_statement':
                if implicit: fail('UNSUPPORTED_FEATURE','R implicit conditional return')
                alternatives=[x['node'] for x in n['children'] if x['field']=='alternative']
                if len(alternatives)>1: fail('UNSUPPORTED_FEATURE','R CFG else')
                return {'kind':'if','condition':field(n,'condition'),'then':cfg_record(field(n,'consequence'),depth+1),'else':cfg_record(alternatives[0],depth+1) if alternatives else {'kind':'sequence','items':[]}}
            if kind in ('break','next'): return {'kind':'break' if kind=='break' else 'continue'}
            if kind=='binary_operator' and n.get('operator')=='<-': return {'kind':'local','source':n}
            if kind=='call' and text(field(n,'function'))=='return' or implicit: return {'kind':'return','source':n}
            fail('UNSUPPORTED_FEATURE','R CFG statement')
        def cfg_leaf(item,local,depth):
            source=item['source']
            if item['kind']=='return': return statement(source,local,returns,depth)
            left=field(source,'lhs');right=field(source,'rhs');name=text(left)
            if left['type']!='identifier' or name not in local: fail('UNSUPPORTED_FEATURE','R CFG unbound assignment')
            region=[];value,t=expression(right,region,local,depth+1)
            if t!=local[name][1]: fail('UNSUPPORTED_FEATURE','R CFG assignment type')
            local[name]=(value,t);return region
        pending=[record['body']];has_loop=False
        while pending:
            current=pending.pop()
            if current['type']=='while_statement': has_loop=True;break
            pending.extend(children(current))
        body=lower_cfg(cfg_record(record['body'],implicit=True),scope,ident=ident,expression=expression,leaf=cfg_leaf) if has_loop else list_block(record['body'],scope,returns) if record['body']['type']=='braced_expression' and len(children(record['body']))>1 else statement(record['body'],scope,returns)
        definitions.append({'op':'function','id':fid,'params':params,'returns':{'kind':returns},'body':body})
    fid,kinds,returns=functions[entry_name];inputs=[{'op':'input','id':ident(),'type':{'kind':t}} for t in kinds];out=ident()
    return validate({'programId':program_id,'revision':revision,'entryName':entry_name,'classes':sorted([{'id':class_ids[name],'name':name,'fields':[{'name':field,'type':descriptor(kind)} for field,kind in fields]} for name,fields in class_fields.items()],key=lambda item:item['id']),'instructions':definitions+inputs+[{'op':'call','id':out,'callee':fid,'args':[x['id'] for x in inputs]},{'op':'return','value':out}]})
