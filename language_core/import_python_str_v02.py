"""Import a conservative Python str expression subset into P 0.2 Unicode values."""
import ast
import re
import secrets
from .codec import fail
from .schema_v02 import validate

def import_python(source,*,program_id=None):
    if not isinstance(source,str): fail('INVALID_FORMAT','Python source')
    try:
        if len(source.encode('utf-8'))>1024*1024: fail('RESOURCE_LIMIT','source size')
        tree=ast.parse(source,mode='exec');compile(tree,'<source>','exec')
    except (SyntaxError,UnicodeError,ValueError,RecursionError): fail('INVALID_FORMAT','Python source')
    nodes=[n for n in tree.body if not (isinstance(n,ast.ImportFrom) and n.level==0 and n.module=='__future__' and [(x.name,x.asname) for x in n.names]==[('annotations',None)])]
    if len(nodes)!=1 or not isinstance(nodes[0],ast.FunctionDef): fail('UNSUPPORTED_FEATURE','one Python function required')
    fn=nodes[0];a=fn.args
    if fn.name in ('len','str','int','bool') or fn.decorator_list or getattr(fn,'type_params',[]) or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg or a.defaults or a.kw_defaults or len(a.args)>64 or len(fn.body)!=1 or not isinstance(fn.body[0],ast.Return) or fn.body[0].value is None: fail('UNSUPPORTED_FEATURE','Python function form')
    def annotation(node):
        name=node.id if isinstance(node,ast.Name) else node.value if isinstance(node,ast.Constant) and isinstance(node.value,str) else None
        if name not in ('str','int','bool'): fail('UNSUPPORTED_FEATURE','Python annotation')
        return {'str':'unicode','int':'i32','bool':'bool'}[name]
    returns=annotation(fn.returns);issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident();instructions=[];scope={}
    for arg in a.args:
        if arg.arg in ('len','str','int','bool'): fail('UNSUPPORTED_FEATURE','builtin shadowing')
        kind=annotation(arg.annotation);value=ident();t={'kind':'unicode','nullable':False} if kind=='unicode' else {'kind':kind};instructions.append({'op':'input','id':value,'type':t});scope[arg.arg]=(value,kind)
    def expr(node,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','expression depth')
        if isinstance(node,ast.Name) and node.id in scope: return scope[node.id]
        if isinstance(node,ast.Constant):
            value=node.value;vid=ident()
            if isinstance(value,str): instructions.append({'op':'unicode','id':vid,'points':[ord(c) for c in value]});return vid,'unicode'
            if type(value) is bool: instructions.append({'op':'const','id':vid,'type':{'kind':'bool'},'value':value});return vid,'bool'
            if type(value) is int and -(1<<31)<=value<(1<<31): instructions.append({'op':'const','id':vid,'type':{'kind':'i32'},'value':str(value)});return vid,'i32'
            fail('UNSUPPORTED_FEATURE','Python literal')
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub) and isinstance(node.operand,ast.Constant) and type(node.operand.value) is int: return expr(ast.Constant(value=-node.operand.value),depth+1)
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='len' and len(node.args)==1 and not node.keywords:
            value,kind=expr(node.args[0],depth+1)
            if kind!='unicode': fail('UNSUPPORTED_FEATURE','len operand')
            result=ident();instructions.append({'op':'unicodeLength','id':result,'text':value});return result,'i32'
        if isinstance(node,ast.Subscript):
            value,kind=expr(node.value,depth+1);index,t=expr(node.slice,depth+1)
            if kind!='unicode' or t!='i32': fail('UNSUPPORTED_FEATURE','string index')
            result=ident();instructions.append({'op':'unicodeAt','id':result,'text':value,'index':index});return result,'unicode'
        if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Add):
            left,lt=expr(node.left,depth+1);right,rt=expr(node.right,depth+1)
            if lt!='unicode' or rt!='unicode': fail('UNSUPPORTED_FEATURE','Python addition')
            result=ident();instructions.append({'op':'unicodeConcat','id':result,'left':left,'right':right});return result,'unicode'
        if isinstance(node,ast.Compare) and len(node.ops)==1 and isinstance(node.ops[0],ast.Eq):
            left,lt=expr(node.left,depth+1);right,rt=expr(node.comparators[0],depth+1)
            if lt!='unicode' or rt!='unicode': fail('UNSUPPORTED_FEATURE','Python equality')
            result=ident();instructions.append({'op':'unicodeEquals','id':result,'left':left,'right':right});return result,'bool'
        fail('UNSUPPORTED_FEATURE','Python str expression')
    value,t=expr(fn.body[0].value)
    if t!=returns: fail('INVALID_PROGRAM','return annotation mismatch')
    instructions.append({'op':'return','value':value});return validate({'programId':program_id,'revision':revision,'entryName':fn.name,'classes':[],'instructions':instructions})
