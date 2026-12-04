"""Experimental source-to-P importer for a deliberately small Python subset.

Annotated scalar functions may contain nested if/else or a restricted typed loop.
Arithmetic is accepted only through explicitly imported portable integer bridge
functions; statically bound calls to functions in the same module are accepted.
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
    future_annotations=any(isinstance(n,ast.ImportFrom) and n.module=='__future__' and n.level==0 and any(a.name=='annotations' for a in n.names) for n in tree.body)
    def annotation(node):
        if isinstance(node,ast.Name):
            key=node.id
            if key in ('i32','i64') and not future_annotations: fail('UNSUPPORTED_FEATURE','integer annotations must be deferred or quoted')
        elif isinstance(node,ast.Constant) and isinstance(node.value,str): key=node.value
        else: fail('UNSUPPORTED_FEATURE','explicit scalar annotation required')
        if key not in ('bool','i32','i64'): fail('UNSUPPORTED_FEATURE','Python annotation')
        return primitive[key]
    defs=[]; names=set(); imports=set()
    bridge={op+'_'+kind:(op,primitive[kind]) for op in ('add','sub','mul','div') for kind in ('i32','i64')}
    for node in tree.body:
        if isinstance(node,ast.ImportFrom) and node.module=='__future__' and node.level==0 and [(a.name,a.asname) for a in node.names]==[('annotations',None)]: continue
        if isinstance(node,ast.ImportFrom) and node.module=='language_core.runtime' and node.level==0:
            for item in node.names:
                if item.asname is not None or item.name not in bridge or item.name in imports: fail('UNSUPPORTED_FEATURE','runtime bridge import')
                imports.add(item.name)
            continue
        if not isinstance(node,ast.FunctionDef) or node.decorator_list or getattr(node,'type_params',[]):
            fail('UNSUPPORTED_FEATURE','only plain functions supported')
        if node.name in names or node.name in ('bool','i32','i64','unit'): fail('INVALID_PROGRAM','duplicate or reserved function name')
        names.add(node.name)
        a=node.args
        if a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg or a.defaults or a.kw_defaults or len(a.args)>64: fail('UNSUPPORTED_FEATURE','parameter form')
        if not (len(node.body)==1 and isinstance(node.body[0],(ast.Return,ast.If)) or len(node.body)>=2 and isinstance(node.body[-2],ast.While) and isinstance(node.body[-1],ast.Return) and all(isinstance(x,ast.Assign) for x in node.body[:-2])): fail('UNSUPPORTED_FEATURE','function body')
        params=[annotation(x.annotation) for x in a.args]; ret=annotation(node.returns); tid=ident(); sid=ident()
        type_records.append({'id':tid,'kind':'function','params':params,'returns':ret}); symbols.append({'id':sid,'name':node.name,'scope':module,'type':tid,'kind':'function'}); defs.append((node,sid,params,ret))
    if len(defs)>1000: fail('RESOURCE_LIMIT','function count')
    if names & imports: fail('INVALID_PROGRAM','function shadows runtime bridge')
    signatures={node.name:(sid,params,ret) for node,sid,params,ret in defs}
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
            if isinstance(expr,ast.Call) and isinstance(expr.func,ast.Name) and not expr.keywords:
                name=expr.func.id
                if name in names_to_values: fail('UNRESOLVED_BINDING','local shadows call target')
                if name in imports:
                    code,expected=bridge[name]
                    if len(expr.args)!=2: fail('INVALID_PROGRAM','bridge arity')
                    operands=[expression(arg,depth+1) for arg in expr.args]
                    if any(t!=expected for _,t in operands): fail('INVALID_PROGRAM','bridge operand type')
                    oid=ident(); vid=ident(); operations.append({'id':oid,'opcode':code,'inputs':[v for v,_ in operands],'result':{'id':vid,'type':expected},'attributes':{},'regions':[]}); opids.append(oid); return vid,expected
                if name in signatures:
                    callee,params,returns=signatures[name]
                    operands=[expression(arg,depth+1) for arg in expr.args]
                    if [t for _,t in operands]!=params: fail('INVALID_PROGRAM','call signature')
                    oid=ident(); vid=ident(); operations.append({'id':oid,'opcode':'call','inputs':[v for v,_ in operands],'result':{'id':vid,'type':returns},'attributes':{'callee':callee},'regions':[]}); opids.append(oid); return vid,returns
                fail('UNRESOLVED_BINDING','unknown Python call')
            if isinstance(expr,ast.Compare) and len(expr.ops)==1 and isinstance(expr.ops[0],(ast.Eq,ast.Lt)):
                left,lt=expression(expr.left,depth+1); right,rt=expression(expr.comparators[0],depth+1)
                if lt!=rt or (isinstance(expr.ops[0],ast.Lt) and lt not in (primitive['i32'],primitive['i64'])): fail('INVALID_PROGRAM','comparison types')
                oid=ident(); vid=ident(); operations.append({'id':oid,'opcode':'eq' if isinstance(expr.ops[0],ast.Eq) else 'lt','inputs':[left,right],'result':{'id':vid,'type':primitive['bool']},'attributes':{},'regions':[]}); opids.append(oid); return vid,primitive['bool']
            fail('UNSUPPORTED_FEATURE','Python expression or effect')
        block_order=[]
        def emit_block(statements, block_id, block_args, depth=0):
            nonlocal opids
            if depth>64: fail('RESOURCE_LIMIT','control-flow depth')
            if len(statements)!=1: fail('UNSUPPORTED_FEATURE','branch must explicitly return')
            statement=statements[0]; opids=[]; block_order.append(block_id)
            if isinstance(statement,ast.Return) and statement.value is not None:
                out,t=expression(statement.value)
                if t!=ret: fail('INVALID_PROGRAM','return annotation mismatch')
                term=ident(); operations.append({'id':term,'opcode':'return','inputs':[out],'result':None,'attributes':{},'regions':[]}); blocks.append({'id':block_id,'parameters':block_args,'operations':opids,'terminator':term})
            elif isinstance(statement,ast.If) and statement.orelse:
                condition,t=expression(statement.test)
                if t!=primitive['bool']: fail('INVALID_PROGRAM','condition must be bool')
                yes=ident(); no=ident(); term=ident()
                operations.append({'id':term,'opcode':'cond_branch','inputs':[condition],'result':None,'attributes':{'trueTarget':yes,'falseTarget':no,'trueCount':0},'regions':[]}); blocks.append({'id':block_id,'parameters':block_args,'operations':opids,'terminator':term})
                emit_block(statement.body,yes,[],depth+1); emit_block(statement.orelse,no,[],depth+1)
            else: fail('UNSUPPORTED_FEATURE','explicit return or if/else required')
        if len(node.body)>=2:
            loop=node.body[-2]
            if loop.orelse or not loop.body: fail('UNSUPPORTED_FEATURE','loop else or empty body')
            names_in_order=[a.arg for a in node.args.args]
            for initial_assignment in node.body[:-2]:
                if len(initial_assignment.targets)!=1 or not isinstance(initial_assignment.targets[0],ast.Name): fail('UNSUPPORTED_FEATURE','initial assignment')
                name=initial_assignment.targets[0].id
                if name in imports or name in signatures: fail('UNSUPPORTED_FEATURE','assignment shadows a call target')
                value,t=expression(initial_assignment.value)
                if name in names_to_values and names_to_values[name][1]!=t: fail('INVALID_PROGRAM','assignment type')
                if name not in names_to_values: names_in_order.append(name)
                names_to_values[name]=(value,t)
            initial=[names_to_values[n][0] for n in names_in_order]; loop_types=[names_to_values[n][1] for n in names_in_order]; entry_operations=opids
            def parameters(): return [{'id':ident(),'type':t} for t in loop_types]
            header=ident(); body=ident(); exit_block=ident(); hp=parameters(); bp=parameters(); ep=parameters()
            term=ident(); operations.append({'id':term,'opcode':'branch','inputs':initial,'result':None,'attributes':{'target':header},'regions':[]}); blocks.append({'id':bid,'parameters':args,'operations':entry_operations,'terminator':term}); block_order.append(bid)
            names_to_values.update({n:(q['id'],q['type']) for n,q in zip(names_in_order,hp)}); opids=[]; block_order.append(header)
            condition,t=expression(loop.test)
            if t!=primitive['bool']: fail('INVALID_PROGRAM','loop condition must be bool')
            inputs=[names_to_values[n][0] for n in names_in_order]; term=ident();operations.append({'id':term,'opcode':'cond_branch','inputs':[condition]+inputs+inputs,'result':None,'attributes':{'trueTarget':body,'falseTarget':exit_block,'trueCount':len(inputs)},'regions':[]}); blocks.append({'id':header,'parameters':hp,'operations':opids,'terminator':term})
            names_to_values.update({n:(q['id'],q['type']) for n,q in zip(names_in_order,bp)}); opids=[];block_order.append(body)
            for statement in loop.body:
                if not isinstance(statement,ast.Assign) or len(statement.targets)!=1 or not isinstance(statement.targets[0],ast.Name) or statement.targets[0].id not in names_to_values: fail('UNSUPPORTED_FEATURE','loop assignment')
                name=statement.targets[0].id; value,t=expression(statement.value)
                if t!=names_to_values[name][1]: fail('INVALID_PROGRAM','assignment type')
                names_to_values[name]=(value,t)
            term=ident();operations.append({'id':term,'opcode':'branch','inputs':[names_to_values[n][0] for n in names_in_order],'result':None,'attributes':{'target':header},'regions':[]});blocks.append({'id':body,'parameters':bp,'operations':opids,'terminator':term})
            names_to_values.update({n:(q['id'],q['type']) for n,q in zip(names_in_order,ep)}); emit_block([node.body[-1]],exit_block,ep)
        else: emit_block(node.body,bid,args)
        regions.append({'id':region,'blocks':block_order}); functions.append({'symbol':sid,'entry':bid,'regions':[region]})
    modules.append({'id':module,'name':'python_module','imports':[],'exports':[sid for _,sid,_,_ in defs],'functions':functions})
    result={'programId':program_id,'revision':rev,'modules':modules,'types':type_records,'symbols':symbols,'literals':literals,'operations':operations,'regions':regions,'blocks':blocks}
    for name in ('modules','types','symbols','literals','operations','regions','blocks'): result[name].sort(key=lambda x:x['id'])
    return validate(result)
