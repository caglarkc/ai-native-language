"""Experimental source-to-P importer for a deliberately small Python subset.

Only annotated scalar functions with a single return expression are accepted.
Arithmetic and calls are rejected because Python integers/effects do not match
portable-min semantics without an explicit source-level bridge.
"""
import ast
import secrets
from .codec import fail
from .graph import validate

def import_python(source, *, program_id=None):
    if not isinstance(source,str): fail('INVALID_FORMAT','source must be text')
    try: size=len(source.encode('utf-8'))
    except UnicodeError: fail('INVALID_FORMAT','invalid source Unicode')
    if size>1024*1024: fail('RESOURCE_LIMIT','source size')
    try:
        tree=ast.parse(source,mode='exec')
        compile(tree,'<source>','exec')
    except (SyntaxError,ValueError,RecursionError) as e: fail('INVALID_FORMAT','invalid Python source')
    issued=set()
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in issued: issued.add(value); return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or len(program_id)!=32 or any(x not in '0123456789abcdef' for x in program_id) or program_id=='0'*32: fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    rev=ident(); module=ident(); primitive={k:ident() for k in ('bool','i32','i64','unit')}; type_records=[{'id':v,'kind':k} for k,v in primitive.items()]; symbols=[]; modules=[]; literals=[]; operations=[]; regions=[]; blocks=[]; functions=[]
    future_annotations=any(isinstance(n,ast.ImportFrom) and n.module=='__future__' and any(a.name=='annotations' for a in n.names) for n in tree.body)
    def annotation(node):
        if isinstance(node,ast.Name):
            key=node.id
            if key in ('i32','i64') and not future_annotations: fail('UNSUPPORTED_FEATURE','integer annotations must be deferred or quoted')
        elif isinstance(node,ast.Constant) and isinstance(node.value,str): key=node.value
        else: fail('UNSUPPORTED_FEATURE','explicit scalar annotation required')
        if key not in ('bool','i32','i64'): fail('UNSUPPORTED_FEATURE','Python annotation')
        return primitive[key]
    defs=[]; names=set()
    for node in tree.body:
        if isinstance(node,ast.ImportFrom) and node.module=='__future__' and [(a.name,a.asname) for a in node.names]==[('annotations',None)]: continue
        if not isinstance(node,ast.FunctionDef) or node.decorator_list or getattr(node,'type_params',[]):
            fail('UNSUPPORTED_FEATURE','only plain functions supported')
        if node.name in names: fail('INVALID_PROGRAM','duplicate function name')
        names.add(node.name)
        a=node.args
        if a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg or a.defaults or a.kw_defaults or len(a.args)>64: fail('UNSUPPORTED_FEATURE','parameter form')
        if len(node.body)!=1 or not isinstance(node.body[0],ast.Return) or node.body[0].value is None: fail('UNSUPPORTED_FEATURE','function body')
        params=[annotation(x.annotation) for x in a.args]; ret=annotation(node.returns); tid=ident(); sid=ident()
        type_records.append({'id':tid,'kind':'function','params':params,'returns':ret}); symbols.append({'id':sid,'name':node.name,'scope':module,'type':tid,'kind':'function'}); defs.append((node,sid,params,ret))
    if len(defs)>1000: fail('RESOURCE_LIMIT','function count')
    for node,sid,params,ret in defs:
        bid=ident(); region=ident(); args=[]; names_to_values={}; opids=[]
        for arg,t in zip(node.args.args,params):
            vid=ident(); args.append({'id':vid,'type':t}); names_to_values[arg.arg]=(vid,t)
        def expression(expr,depth=0):
            if depth>64: fail('RESOURCE_LIMIT','expression depth')
            if isinstance(expr,ast.Name) and expr.id in names_to_values: return names_to_values[expr.id]
            if isinstance(expr,ast.Constant):
                value=expr.value
                if type(value) is bool: t=primitive['bool']; data=value
                elif type(value) is int:
                    t=ret if ret in (primitive['i32'],primitive['i64']) else primitive['i32']; bits=32 if t==primitive['i32'] else 64
                    if not -(1<<(bits-1))<=value<(1<<(bits-1)): fail('INVALID_PROGRAM','literal out of range')
                    data=str(value)
                else: fail('UNSUPPORTED_FEATURE','literal')
                lid=ident(); oid=ident(); vid=ident(); literals.append({'id':lid,'type':t,'value':data}); operations.append({'id':oid,'opcode':'const','inputs':[],'result':{'id':vid,'type':t},'attributes':{'literal':lid},'regions':[]}); opids.append(oid); return vid,t
            if isinstance(expr,ast.UnaryOp) and isinstance(expr.op,ast.USub) and isinstance(expr.operand,ast.Constant) and type(expr.operand.value) is int: return expression(ast.Constant(value=-expr.operand.value),depth+1)
            if isinstance(expr,ast.Compare) and len(expr.ops)==1 and isinstance(expr.ops[0],(ast.Eq,ast.Lt)):
                left,lt=expression(expr.left,depth+1); right,rt=expression(expr.comparators[0],depth+1)
                if lt!=rt or (isinstance(expr.ops[0],ast.Lt) and lt not in (primitive['i32'],primitive['i64'])): fail('INVALID_PROGRAM','comparison types')
                oid=ident(); vid=ident(); operations.append({'id':oid,'opcode':'eq' if isinstance(expr.ops[0],ast.Eq) else 'lt','inputs':[left,right],'result':{'id':vid,'type':primitive['bool']},'attributes':{},'regions':[]}); opids.append(oid); return vid,primitive['bool']
            fail('UNSUPPORTED_FEATURE','Python expression or effect')
        out,t=expression(node.body[0].value)
        if t!=ret: fail('INVALID_PROGRAM','return annotation mismatch')
        term=ident(); operations.append({'id':term,'opcode':'return','inputs':[out],'result':None,'attributes':{},'regions':[]}); blocks.append({'id':bid,'parameters':args,'operations':opids,'terminator':term}); regions.append({'id':region,'blocks':[bid]}); functions.append({'symbol':sid,'entry':bid,'regions':[region]})
    modules.append({'id':module,'name':'python_module','imports':[],'exports':[sid for _,sid,_,_ in defs],'functions':functions})
    result={'programId':program_id,'revision':rev,'modules':modules,'types':type_records,'symbols':symbols,'literals':literals,'operations':operations,'regions':regions,'blocks':blocks}
    for name in ('modules','types','symbols','literals','operations','regions','blocks'): result[name].sort(key=lambda x:x['id'])
    return validate(result)
