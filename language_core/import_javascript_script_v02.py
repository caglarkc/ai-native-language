"""Closed JavaScript script importer with realm-backed top-level var bindings.

The host must configure a realm before project initializers.  The accepted
profile supports bounded declarations, initialization and control flow. Function
globals are realm properties with signed-call adapters; general function-object
properties, mutable intrinsic bindings and other dynamic behavior are rejected.
"""
import copy
import hashlib
import json
import secrets
import shutil
import subprocess
from pathlib import Path

from .codec import canonical, fail
from .import_javascript_ast_v02 import import_javascript
from .multi_project_v02 import validate_collection
from .schema_v02 import validate
from .javascript_intrinsics_v02 import JS_WELL_KNOWN_SYMBOL_NAMES


def import_javascript_script_collection(source, *, signatures, entries, node=None):
    if not isinstance(source,str) or not isinstance(signatures,dict) or not isinstance(entries,list) or not entries or any(not isinstance(x,str) or not x for x in entries) or len(set(entries))!=len(entries):
        fail('INVALID_FORMAT','JavaScript script contract')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','JavaScript script Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','JavaScript script size')
    executable=node or shutil.which('node');parser=Path(__file__).parent/'javascript'/'parse.cjs'
    if not executable or not (parser.parent/'node_modules'/'acorn'/'package.json').is_file(): fail('UNSUPPORTED_FEATURE','Node or Acorn unavailable')
    try: result=subprocess.run([executable,str(parser)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','JavaScript parser deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Node unavailable')
    if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','JavaScript script syntax')
    try: tree=json.loads(result.stdout)
    except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','JavaScript parser response')
    error_intrinsics=('Error','TypeError','RangeError','ReferenceError','SyntaxError','URIError','EvalError','AggregateError','Array','String','JSON','Map','Set','Number','Boolean','BigInt','RegExp','Math','Promise','parseInt','parseFloat');used_errors=set()
    pending_date=[tree];date_used=False
    while pending_date:
        item=pending_date.pop()
        if isinstance(item,dict):
            if item.get('type')=='Identifier' and item.get('name')=='Date': date_used=True
            if item.get('type')=='Identifier' and item.get('name') in error_intrinsics: used_errors.add(item['name'])
            pending_date.extend(item.values())
        elif isinstance(item,list): pending_date.extend(item)
    functions=[];declarations=[];steps=[];names=set();lexical={};strict=False;directive=True
    def register_var(decl):
        target=decl.get('id',{});name=target.get('name')
        if target.get('type')!='Identifier' or not isinstance(name,str) or name in ('globalThis','undefined','NaN','Infinity','Object','Symbol','Reflect','Date',*error_intrinsics):
            fail('UNSUPPORTED_FEATURE','JavaScript script global name')
        if name in lexical: fail('CONFLICT','JavaScript script global lexical binding')
        names.add(name)
        return name
    def assignment(name,value):
        return {'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':{'type':'Identifier','name':name},'right':copy.deepcopy(value)}}
    def rewrite_nested(statement,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','JavaScript script statement depth')
        kind=statement.get('type')
        if kind=='VariableDeclaration':
            if statement.get('kind')!='var': fail('UNSUPPORTED_FEATURE','JavaScript nested script lexical declaration')
            body=[]
            for decl in statement.get('declarations',[]):
                name=register_var(decl)
                if decl.get('init') is not None: body.append(assignment(name,decl['init']))
            return {'type':'BlockStatement','body':body}
        if kind=='BlockStatement':
            body=[]
            for child in statement.get('body',[]):
                updated=rewrite_nested(child,depth+1)
                if child.get('type')=='VariableDeclaration': body.extend(updated['body'])
                else: body.append(updated)
            return dict(statement,body=body)
        out=copy.deepcopy(statement)
        if kind=='IfStatement':
            out['consequent']=rewrite_nested(statement['consequent'],depth+1)
            if statement.get('alternate') is not None: out['alternate']=rewrite_nested(statement['alternate'],depth+1)
        elif kind in ('WhileStatement','ForStatement'):
            if kind=='ForStatement' and isinstance(statement.get('init'),dict) and statement['init'].get('type')=='VariableDeclaration':
                init=statement['init'];decls=init.get('declarations',[])
                if init.get('kind')!='var' or len(decls)!=1: fail('UNSUPPORTED_FEATURE','JavaScript script for declaration')
                name=register_var(decls[0]);value=decls[0].get('init');out['init']=assignment(name,value)['expression'] if value is not None else None
            out['body']=rewrite_nested(statement['body'],depth+1)
        elif kind=='TryStatement':
            out['block']=rewrite_nested(statement['block'],depth+1)
            if statement.get('handler') is not None: out['handler']=dict(statement['handler'],body=rewrite_nested(statement['handler']['body'],depth+1))
            if statement.get('finalizer') is not None: out['finalizer']=rewrite_nested(statement['finalizer'],depth+1)
        return out
    for item in tree.get('body',[]):
        if item.get('type')=='EmptyStatement': directive=False;continue
        if directive and item.get('type')=='ExpressionStatement' and isinstance(item.get('directive'),str):
            strict |= item['directive']=='use strict';continue
        directive=False
        if item.get('type')=='FunctionDeclaration':
            if item.get('generator') or not isinstance(item.get('id'),dict): fail('UNSUPPORTED_FEATURE','JavaScript script function')
            if item.get('async'):
                if any(param.get('type')!='Identifier' for param in item.get('params',[])): fail('UNSUPPORTED_FEATURE','JavaScript async declaration parameter profile')
                pending_async=[item.get('body')]
                while pending_async:
                    part=pending_async.pop()
                    if isinstance(part,list): pending_async.extend(part);continue
                    if not isinstance(part,dict): continue
                    if part.get('type')=='AwaitExpression': fail('UNSUPPORTED_FEATURE','JavaScript await continuation unavailable')
                    pending_async.extend(part.values())
            functions.append(item);continue
        if item.get('type') in ('IfStatement','WhileStatement','ForStatement','TryStatement','BlockStatement') or item.get('type')=='ExpressionStatement' and item.get('expression',{}).get('type') in ('AssignmentExpression','CallExpression'):
            updated=rewrite_nested(item)
            if item.get('type')=='BlockStatement': updated={'type':'IfStatement','test':{'type':'Literal','value':True,'raw':'true'},'consequent':updated,'alternate':None}
            steps.append(('statement',updated));continue
        if item.get('type')!='VariableDeclaration' or item.get('kind') not in ('var','let','const'): fail('UNSUPPORTED_FEATURE','JavaScript script top-level statement')
        declaration_kind=item['kind']
        for decl in item.get('declarations',[]):
            target=decl.get('id',{});name=target.get('name')
            if target.get('type')!='Identifier' or not isinstance(name,str) or name in ('globalThis','undefined','NaN','Infinity','Object','Symbol','Reflect','Date',*error_intrinsics):
                fail('UNSUPPORTED_FEATURE','JavaScript script global name')
            if declaration_kind=='var':
                if name in lexical: fail('CONFLICT','JavaScript script global lexical binding')
                names.add(name)
            else:
                if name in names or name in lexical or declaration_kind=='const' and decl.get('init') is None: fail('CONFLICT','JavaScript script lexical declaration')
                lexical[name]=declaration_kind
            declarations.append((name,decl.get('init'),declaration_kind));steps.append(('declaration',(name,decl.get('init'),declaration_kind)))
    fn_names=[x['id']['name'] for x in functions]
    if any(fn.get('async') and signatures.get(fn['id']['name'],{}).get('returns')!='dynamic' for fn in functions): fail('UNSUPPORTED_FEATURE','async JavaScript entry requires dynamic result')
    if not functions or len(fn_names)!=len(set(fn_names)) or set(fn_names).intersection(({'globalThis','undefined','NaN','Infinity','Object','Symbol','Reflect','Date'} | set(error_intrinsics))) or (names|set(lexical)).intersection(fn_names) or set(signatures)!=set(fn_names) or not set(entries)<=set(fn_names): fail('INVALID_FORMAT','JavaScript script functions and signatures')
    # Function-object backing is opt-in while target support is incomplete.
    function_properties=False;pending=list(functions)+[node for kind,step in steps for node in (step if kind=='declaration' else (step,))]
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('type')=='MemberExpression' and item.get('object',{}).get('type')=='Identifier' and item['object'].get('name') in fn_names: function_properties=True
            if item.get('type')=='CallExpression' and item.get('callee',{}).get('type')=='MemberExpression' and item['callee'].get('object',{}).get('name')=='Reflect':
                arguments=item.get('arguments',[])
                if arguments and arguments[0].get('type')=='Identifier' and arguments[0].get('name') in fn_names: function_properties=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    # The bounded realm profile only exposes declared globals and scalar intrinsics.
    pending=list(functions)
    while pending:
        x=pending.pop()
        if isinstance(x,dict):
            if x.get('type')=='AssignmentExpression' and x.get('operator')=='=' and x.get('left',{}).get('type')=='Identifier' and x['left'].get('name')=='Reflect':
                pending.append(x.get('right'));continue
            if x.get('type')=='MemberExpression' and x.get('object',{}).get('type')=='Identifier' and x['object'].get('name')=='globalThis':
                prop=x.get('property',{});name=prop.get('name') if not x.get('computed') else prop.get('value') if prop.get('type')=='Literal' else None
                if not isinstance(name,str) or name not in names | set(fn_names) | ({'undefined','NaN','Infinity','Object','Symbol','Date'} | set(error_intrinsics)): fail('UNSUPPORTED_FEATURE','JavaScript script global observation')
                pending.extend(value for key,value in x.items() if key!='object');continue
            if x.get('type')=='MemberExpression' and x.get('object',{}).get('type')=='Identifier' and x['object'].get('name') in ('Object','Symbol'):
                prop=x.get('property',{});symbol_iterator=x['object']['name']=='Symbol' and not x.get('computed') and prop.get('type')=='Identifier' and prop.get('name') in ('iterator',*JS_WELL_KNOWN_SYMBOL_NAMES)
                object_set_prototype=x['object']['name']=='Object' and not x.get('computed') and prop.get('type')=='Identifier' and prop.get('name') in ('setPrototypeOf','is')
                if not symbol_iterator and not object_set_prototype: fail('UNSUPPORTED_FEATURE','JavaScript intrinsic function properties')
            if x.get('type')=='MemberExpression' and x.get('object',{}).get('type')=='Identifier' and x['object'].get('name')=='Reflect':
                prop=x.get('property',{});name=prop.get('name') if not x.get('computed') else prop.get('value') if prop.get('type')=='Literal' else None
                if name not in ('get','set','has','deleteProperty','getPrototypeOf','setPrototypeOf','defineProperty','isExtensible','preventExtensions','apply','construct','getOwnPropertyDescriptor','ownKeys'): fail('UNSUPPORTED_FEATURE','JavaScript Reflect intrinsic property')
                pending.extend(value for key,value in x.items() if key!='object');continue
            if x.get('type')=='Identifier' and x.get('name')=='Reflect': fail('UNSUPPORTED_FEATURE','JavaScript Reflect object escape')
            if x.get('type')=='Identifier' and x.get('name')=='globalThis': fail('UNSUPPORTED_FEATURE','JavaScript script global object escape')
            pending.extend(x.values())
        elif isinstance(x,list): pending.extend(x)
    bindings={name:{'kind':'dynamic','mutable':True,'scriptProperty':name} for name in names}
    bindings.update({name:{'kind':'dynamic','mutable':True,'scriptProperty':name,'scriptIntrinsic':True} for name in ('Object','Symbol')})
    if date_used: bindings['Date']={'kind':'dynamic','mutable':True,'scriptProperty':'Date','scriptIntrinsic':True}
    bindings.update({name:{'kind':'dynamic','mutable':True,'scriptProperty':name,'scriptIntrinsic':True} for name in used_errors})
    bindings['Reflect']={'kind':'dynamic','mutable':True,'scriptProperty':'Reflect'}
    bindings.update({name:{'kind':'dynamic','mutable':True,'scriptProperty':name,'scriptFunction':True,'scriptInstantiated':True} for name in fn_names})
    bindings.update({name:{'name':'script::lexical::'+name,'kind':'dynamic','mutable':kind=='let','lexicalFlag':'script::lexical-init::'+name} for name,kind in lexical.items()})
    source_tree={'type':'Program','sourceType':'module' if strict else 'script','body':functions}
    seed=hashlib.sha256(canonical({'source':hashlib.sha256(raw).hexdigest(),'signatures':signatures,'profile':'javascript-script-vars-0.1'})).digest()
    source_hash=hashlib.sha256(canonical({'source':hashlib.sha256(raw).hexdigest(),'signatures':signatures,'profile':'javascript-script-vars-0.1'})).hexdigest()
    exports=[];initializers=[];common_bindings=bindings;common_signatures=copy.deepcopy(signatures);init_body=None
    if functions or names or lexical or steps:
        init_name='__p_script_var_initialize'
        if init_name in signatures: fail('CONFLICT','JavaScript initializer name')
        def ident_node(name): return {'type':'Identifier','name':name}
        init_statements=[];temporary_count=0
        init_aliases={name:'__p_lex_init_'+hashlib.sha256(name.encode('utf-8')).hexdigest() for name in lexical}
        if any(alias in source or alias in signatures or alias in names or alias in lexical for alias in init_aliases.values()): fail('CONFLICT','JavaScript lexical initializer alias')
        function_nodes={fn['id']['name']:fn for fn in functions}
        def check_static_call(name):
            stack=[name];seen=set()
            while stack:
                current=stack.pop()
                if current in seen: continue
                seen.add(current);pending=[function_nodes[current]['body']]
                while pending:
                    item=pending.pop()
                    if isinstance(item,dict):
                        kind=item.get('type')
                        if kind in ('NewExpression','FunctionExpression','ArrowFunctionExpression','ClassExpression','AwaitExpression','YieldExpression'): fail('UNSUPPORTED_FEATURE','JavaScript script initializer callback graph')
                        if kind=='CallExpression':
                            callee=item.get('callee',{})
                            if callee.get('type')=='Identifier' and callee.get('name') in function_nodes: stack.append(callee['name'])
                            elif callee.get('type')!='Identifier' or callee.get('name') not in ('Object','Symbol'): fail('UNSUPPORTED_FEATURE','JavaScript script initializer dynamic call')
                        pending.extend(item.values())
                    elif isinstance(item,list): pending.extend(item)
        for step_kind,step in steps:
            if step_kind=='declaration':
                name,node,declaration_kind=step
                if node is None:
                    if declaration_kind=='var': continue
                    node=ident_node('undefined')
            else:
                statement=step;node=statement.get('expression',statement);name=None;declaration_kind=None
            pending=[node]
            while pending:
                item=pending.pop()
                if isinstance(item,dict):
                    if item.get('type')=='AssignmentExpression' and item.get('operator')=='=' and item.get('left',{}).get('type')=='Identifier' and item['left'].get('name')=='Reflect':
                        pending.append(item.get('right'));continue
                    if step_kind=='statement' and item.get('type') in ('VariableDeclaration','FunctionDeclaration','ThrowStatement'): fail('UNSUPPORTED_FEATURE','JavaScript nested script declaration or throw')
                    if item.get('type') in ('NewExpression','FunctionExpression','ArrowFunctionExpression','ClassExpression','AwaitExpression','YieldExpression'):
                        fail('UNSUPPORTED_FEATURE','JavaScript script initializer callable')
                    if item.get('type')=='CallExpression':
                        callee=item.get('callee',{})
                        if item.get('optional') or callee.get('type')!='Identifier' or callee.get('name') not in set(function_nodes) | {'Object','Symbol'}: fail('UNSUPPORTED_FEATURE','JavaScript script initializer call')
                        if callee['name'] in function_nodes: check_static_call(callee['name'])
                    if item.get('type')=='MemberExpression' and item.get('object',{}).get('type')=='Identifier' and item['object'].get('name')=='globalThis':
                        prop=item.get('property',{});key=prop.get('name') if not item.get('computed') else prop.get('value') if prop.get('type')=='Literal' else None
                        if not isinstance(key,str) or key not in names | set(fn_names) | ({'undefined','NaN','Infinity','Object','Symbol','Date'} | set(error_intrinsics)): fail('UNSUPPORTED_FEATURE','JavaScript script initializer global observation')
                        pending.extend(value for key,value in item.items() if key!='object');continue
                    if item.get('type')=='MemberExpression' and item.get('object',{}).get('type')=='Identifier' and item['object'].get('name') in ('Object','Symbol'):
                        prop=item.get('property',{})
                        if not (item['object']['name']=='Object' and not item.get('computed') and prop.get('type')=='Identifier' and prop.get('name') in ('setPrototypeOf','is')): fail('UNSUPPORTED_FEATURE','JavaScript intrinsic function properties')
                    if item.get('type')=='MemberExpression' and item.get('object',{}).get('type')=='Identifier' and item['object'].get('name')=='Reflect':
                        prop=item.get('property',{});key=prop.get('name') if not item.get('computed') else prop.get('value') if prop.get('type')=='Literal' else None
                        if key not in ('get','set','has','deleteProperty','getPrototypeOf','setPrototypeOf','defineProperty','isExtensible','preventExtensions','apply','construct','getOwnPropertyDescriptor','ownKeys'): fail('UNSUPPORTED_FEATURE','JavaScript Reflect intrinsic property')
                        pending.extend(value for key,value in item.items() if key!='object');continue
                    if item.get('type')=='Identifier' and item.get('name')=='Reflect': fail('UNSUPPORTED_FEATURE','JavaScript Reflect object escape')
                    if item.get('type')=='Identifier' and item.get('name')=='globalThis': fail('UNSUPPORTED_FEATURE','JavaScript script initializer global object escape')
                    pending.extend(item.values())
                elif isinstance(item,list): pending.extend(item)
            if step_kind=='declaration':
                target=init_aliases[name] if declaration_kind!='var' else name
                init_statements.append({'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':ident_node(target),'right':copy.deepcopy(node)}})
            elif node.get('type')=='CallExpression':
                temporary_count+=1;temporary='__p_init_result_'+str(temporary_count)
                if temporary in names or temporary in lexical or temporary in fn_names or temporary in source: fail('CONFLICT','JavaScript script initializer temporary')
                init_statements.append({'type':'VariableDeclaration','kind':'const','declarations':[{'type':'VariableDeclarator','id':ident_node(temporary),'init':copy.deepcopy(node)}]})
            else: init_statements.append(copy.deepcopy(statement))
        init_statements.append({'type':'ReturnStatement','argument':{'type':'Literal','value':True,'raw':'true'}})
        static_functions=copy.deepcopy(functions)
        for function_node in static_functions:
            if function_node.get('async'): function_node['async']=False
        init_tree={'type':'Program','sourceType':'module' if strict else 'script','body':[{'type':'FunctionDeclaration','id':ident_node(init_name),'params':[],'async':False,'generator':False,'body':{'type':'BlockStatement','body':init_statements}}]+static_functions}
        init_bindings=copy.deepcopy(bindings)
        for name,alias in init_aliases.items(): init_bindings[alias]=dict(bindings[name],lexicalInitializer=True)
        init_signature={'params':[],'returns':'bool','helpers':copy.deepcopy(signatures)}
        common_signatures[init_name]={'params':[],'returns':'bool'}
        source_tree=init_tree;common_bindings=init_bindings
        function_symbols={}
        init=import_javascript('',signature=init_signature,entry_name=init_name,_tree=copy.deepcopy(source_tree),global_bindings=common_bindings,_identity_seed=seed,symbol_metadata=function_symbols,date_profile='dynamic-realm' if date_used else 'closed')
        used=set()
        def ident():
            while True:
                v=secrets.token_hex(16)
                if v!='0'*32 and v not in used: used.add(v);return v
        def units(value):
            data=value.encode('utf-16-le','surrogatepass');return [data[i] | data[i+1]<<8 for i in range(0,len(data),2)]
        body=[];obj=ident();receiver=ident();body.extend([{'op':'jsGlobalObject','id':obj},{'op':'dynamicBox','id':receiver,'value':obj}]);keys={}
        wrappers=[]
        for name in fn_names:
            signature=signatures[name];wrapper=ident();receiver_param=ident();params=[{'id':receiver_param,'type':{'kind':'dynamic'}}];operations=[];args=[]
            for kind in signature['params']:
                param=ident();value=ident();params.append({'id':param,'type':{'kind':'dynamic'}})
                if kind=='dynamic': args.append(param)
                elif kind=='f64':
                    operations.append({'op':'jsNumberToF64','id':value,'value':param});args.append(value)
                else:
                    operations.append({'op':'dynamicUnbox','id':value,'value':param,'type':{'kind':'text','nullable':False} if kind=='text' else {'kind':kind}});args.append(value)
            result=ident();operations.append({'op':'call','id':result,'callee':function_symbols[name],'args':args})
            if signature['returns']=='dynamic': operations.append({'op':'return','value':result})
            else:
                boxed=ident();operations.extend([{'op':'dynamicBox','id':boxed,'value':result},{'op':'return','value':boxed}])
            wrappers.append({'op':'function','id':wrapper,'params':params,'returns':{'kind':'dynamic'},'body':operations})
            key=ident();value=ident();source_fn=function_nodes[name];source_body=source_fn['body']['body'];fn_strict=strict or bool(source_body and source_body[0].get('directive')=='use strict')
            create={'op':'jsAsyncFunctionNew' if source_fn.get('async') else 'jsFunctionNewObject' if function_properties else 'jsFunctionNewReceiver','id':value,'callee':wrapper,'arity':len(signature['params']),'captures':[],'thisMode':'strict' if fn_strict else 'sloppy'}
            if source_fn.get('async'): create['name']=name
            elif function_properties: create.update(name=name,constructible=True)
            body.extend([{'op':'text','id':key,'units':units(name)},create,{'op':'jsObjectDefineDataDescriptor','object':obj,'key':key,'value':value,'writable':True,'enumerable':True,'configurable':False}])
        for name in sorted(names):
            key=ident();present=ident();missing=ident();undefined=ident();keys[name]=key
            body.extend([{'op':'text','id':key,'units':units(name)},{'op':'jsObjectHasOwn','id':present,'object':obj,'key':key},{'op':'not','id':missing,'value':present},{'op':'if','condition':missing,'then':[{'op':'jsUndefined','id':undefined},{'op':'jsObjectDefineDataDescriptor','object':obj,'key':key,'value':undefined,'writable':True,'enumerable':True,'configurable':False}],'else':[]}])
        function=next(x for x in init['instructions'] if x['op']=='function');function['body']=body+function['body'];init_body=copy.deepcopy(function['body']);init['instructions']=wrappers+init['instructions'];validate(init)
        init_manifest={'format':'0.1','profile':'javascript-script-var-initializer','sourceHash':source_hash}
        exports.append({'name':init_name,'sourceManifestHash':hashlib.sha256(canonical(init_manifest)).hexdigest(),'sourceManifest':init_manifest,'program':init});initializers=[{'module':'script','name':init_name}]
    for name in sorted(entries):
        signature=copy.deepcopy(common_signatures[name]);signature['helpers']={k:copy.deepcopy(v) for k,v in common_signatures.items() if k!=name}
        program=import_javascript('',signature=signature,entry_name=name,_tree=copy.deepcopy(source_tree),global_bindings=common_bindings,_identity_seed=seed,date_profile='dynamic-realm' if date_used else 'closed')
        if init_body is not None:
            function=next(x for x in program['instructions'] if x['op']=='function');function['body']=copy.deepcopy(init_body);program['instructions']=copy.deepcopy(wrappers)+program['instructions']
            # Public calls resolve the live global binding, just like source calls.
            instructions=program['instructions'];inputs=[x for x in instructions if x['op']=='input'];obj=ident();key=ident();callee=ident();receiver=ident();result=ident();unboxed=ident()
            dispatch=[{'op':'jsGlobalObject','id':obj},{'op':'text','id':key,'units':units(name)},{'op':'jsObjectGet','id':callee,'object':obj,'key':key},{'op':'jsUndefined','id':receiver}];args=[]
            for parameter in inputs:
                if parameter['type']['kind']=='dynamic': args.append(parameter['id'])
                else:
                    value=ident();dispatch.append({'op':'dynamicBox','id':value,'value':parameter['id']});args.append(value)
            dispatch.append({'op':'jsCall','id':result,'function':callee,'receiver':receiver,'args':args})
            if signature['returns']=='dynamic': dispatch.append({'op':'return','value':result})
            else: dispatch.extend([{'op':'dynamicUnbox','id':unboxed,'value':result,'type':{'kind':'text','nullable':False} if signature['returns']=='text' else {'kind':signature['returns']}},{'op':'return','value':unboxed}])
            program['instructions']=instructions[:-2]+dispatch;validate(program)
        exports.append({'name':name,'sourceManifestHash':source_hash,'program':program})
    collection={'format':'0.1','revision':secrets.token_hex(16),'modules':[{'name':'script','exports':sorted(exports,key=lambda x:x['name']),'dependencies':[],'effects':[]}],'state':{'format':'0.1','globals':sorted([item for name in lexical for item in ({'name':'script::lexical::'+name,'type':{'kind':'dynamic'},'initial':{'kind':'jsundefined'}},{'name':'script::lexical-init::'+name,'type':{'kind':'bool'},'initial':False})],key=lambda x:x['name'])}}
    if initializers: collection['initializers']=initializers
    return {'collection':validate_collection(collection,allow_initializers=True),'status':'unverified','profile':'javascript-script-vars-0.1'}
