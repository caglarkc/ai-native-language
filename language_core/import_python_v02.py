"""Import an explicit Python Heap/Text runtime subset into experimental P 0.2."""
import ast
import re
import secrets
from .codec import fail
from .schema_v02 import validate
from .values_v02 import Text

def import_python(source,*,program_id=None):
    if not isinstance(source,str): fail('INVALID_FORMAT','source')
    try:
        if len(source.encode('utf-8'))>1024*1024: fail('RESOURCE_LIMIT','source size')
        tree=ast.parse(source,mode='exec');compile(tree,'<source>','exec')
    except (SyntaxError,UnicodeError,ValueError,RecursionError): fail('INVALID_FORMAT','Python source')
    imports=set();function=None
    for node in tree.body:
        if isinstance(node,ast.ImportFrom) and node.level==0 and node.module=='language_core.values_v02':
            for item in node.names:
                if item.name not in ('Heap','Type','Text') or item.asname or item.name in imports: fail('UNSUPPORTED_FEATURE','runtime import')
                imports.add(item.name)
        elif isinstance(node,ast.FunctionDef) and function is None: function=node
        else: fail('UNSUPPORTED_FEATURE','top-level source')
    if function is None or 'Heap' not in imports or 'Type' not in imports or function.name in imports or function.returns is not None or function.decorator_list or function.args.args or function.args.posonlyargs or function.args.kwonlyargs or function.args.vararg or function.args.kwarg or getattr(function,'type_params',[]): fail('UNSUPPORTED_FEATURE','entry form')
    body=function.body
    if not body or not isinstance(body[0],ast.Assign) or len(body[0].targets)!=1 or not isinstance(body[0].targets[0],ast.Name) or not isinstance(body[0].value,ast.Call) or not isinstance(body[0].value.func,ast.Name) or body[0].value.func.id!='Heap' or body[0].value.args or body[0].value.keywords: fail('UNSUPPORTED_FEATURE','heap initialization')
    heap=body[0].targets[0].id
    if heap in ('Heap','Type','Text'): fail('INVALID_PROGRAM','runtime shadowing')
    issued=set()
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in issued: issued.add(value);return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident(); declarations=[]; tail=[]; class_ids={}
    def method(call,name): return isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and isinstance(call.func.value,ast.Name) and call.func.value.id==heap and call.func.attr==name and not call.keywords
    for stmt in body[1:]:
        call=stmt.value if isinstance(stmt,ast.Expr) else None
        if method(call,'define_class'):
            if tail or len(call.args)!=2 or not isinstance(call.args[0],ast.Constant) or not isinstance(call.args[0].value,str) or not isinstance(call.args[1],ast.Dict): fail('UNSUPPORTED_FEATURE','class declaration')
            name=call.args[0].value
            if not name or name in class_ids: fail('INVALID_PROGRAM','duplicate class')
            class_ids[name]=ident();declarations.append((name,call.args[1]));continue
        tail.append(stmt)
    def descriptor(expr):
        if not isinstance(expr,ast.Call) or not isinstance(expr.func,ast.Name) or expr.func.id!='Type' or expr.keywords or not 1<=len(expr.args)<=3 or any(not isinstance(x,ast.Constant) for x in expr.args): fail('UNSUPPORTED_FEATURE','field type')
        args=[x.value for x in expr.args];kind=args[0]
        if kind in ('bool','i32','i64') and len(args)==1: return {'kind':kind}
        if kind=='text' and len(args)==3 and args[1] is None and type(args[2]) is bool: return {'kind':'text','nullable':args[2]}
        if kind=='text' and len(args)==1: return {'kind':'text','nullable':False}
        if kind=='ref' and len(args) in (2,3) and args[1] in class_ids and (len(args)==2 or type(args[2]) is bool): return {'kind':'ref','nominal':class_ids[args[1]],'nullable':args[2] if len(args)==3 else False}
        fail('UNSUPPORTED_FEATURE','field type')
    classes=[]; schemas={}
    for name,fields in declarations:
        entries={}
        for key,value in zip(fields.keys,fields.values):
            if not isinstance(key,ast.Constant) or not isinstance(key.value,str) or key.value in entries: fail('INVALID_PROGRAM','field name')
            entries[key.value]=descriptor(value)
        schemas[name]=entries;classes.append({'id':class_ids[name],'name':name,'fields':[{'name':k,'type':entries[k]} for k in sorted(entries)]})
    classes.sort(key=lambda x:x['id']); scope={};instructions=[]
    def expr(node):
        if isinstance(node,ast.Name) and node.id in scope: return scope[node.id]
        if isinstance(node,ast.Constant):
            value=node.value;vid=ident()
            if type(value) is bool: t={'kind':'bool'}
            elif type(value) is int:
                if not -(1<<63)<=value<(1<<63): fail('INVALID_PROGRAM','integer range')
                t={'kind':'i32' if -(1<<31)<=value<(1<<31) else 'i64'};value=str(value)
            else: fail('UNSUPPORTED_FEATURE','literal')
            instructions.append({'op':'const','id':vid,'type':t,'value':value});return vid,t
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name) and node.func.value.id=='Text' and node.func.attr=='from_string' and 'Text' in imports and len(node.args)==1 and not node.keywords and isinstance(node.args[0],ast.Constant) and isinstance(node.args[0].value,str):
            vid=ident();instructions.append({'op':'text','id':vid,'units':list(Text.from_string(node.args[0].value).units)});return vid,{'kind':'text','nullable':False}
        if method(node,'allocate') and len(node.args)==2 and isinstance(node.args[0],ast.Constant) and node.args[0].value in class_ids and isinstance(node.args[1],ast.Dict):
            name=node.args[0].value;fields={}
            for key,value in zip(node.args[1].keys,node.args[1].values):
                if not isinstance(key,ast.Constant) or not isinstance(key.value,str) or key.value in fields: fail('INVALID_PROGRAM','allocation field')
                fields[key.value]=expr(value)[0]
            vid=ident();instructions.append({'op':'alloc','id':vid,'class':class_ids[name],'fields':fields});return vid,{'kind':'ref','nominal':class_ids[name],'nullable':False}
        if method(node,'load') and len(node.args)==2 and isinstance(node.args[1],ast.Constant) and isinstance(node.args[1].value,str):
            obj,t=expr(node.args[0]); field=node.args[1].value
            if t.get('kind')!='ref': fail('INVALID_PROGRAM','load receiver')
            name=next((n for n,i in class_ids.items() if i==t['nominal']),None)
            if name is None or field not in schemas[name]: fail('UNRESOLVED_BINDING','load field')
            vid=ident();instructions.append({'op':'load','id':vid,'object':obj,'field':field});return vid,schemas[name][field]
        fail('UNSUPPORTED_FEATURE','Python 0.2 expression')
    for index,stmt in enumerate(tail):
        if isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name):
            name=stmt.targets[0].id
            if name in scope or name in (heap,'Heap','Type','Text'): fail('UNSUPPORTED_FEATURE','reassignment or runtime shadowing')
            scope[name]=expr(stmt.value)
        elif isinstance(stmt,ast.Expr) and method(stmt.value,'store') and len(stmt.value.args)==3 and isinstance(stmt.value.args[1],ast.Constant) and isinstance(stmt.value.args[1].value,str):
            obj,_=expr(stmt.value.args[0]);value,_=expr(stmt.value.args[2]);instructions.append({'op':'store','object':obj,'field':stmt.value.args[1].value,'value':value})
        elif isinstance(stmt,ast.Return) and stmt.value is not None and index==len(tail)-1:
            value,_=expr(stmt.value);instructions.append({'op':'return','value':value})
        else: fail('UNSUPPORTED_FEATURE','Python 0.2 statement')
    if not instructions or instructions[-1]['op']!='return': fail('UNSUPPORTED_FEATURE','explicit return required')
    return validate({'programId':program_id,'revision':revision,'classes':classes,'instructions':instructions})
