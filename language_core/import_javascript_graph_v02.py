"""Closed ES-module graph importer for explicit i32/boolean signatures.

Imports are statically bound to supplied artifacts. Module-level state permits
bounded pure bool/i32 let/const initializers; dynamic import and module effects
are rejected. Node/Acorn remain unbound external tooling.
"""
import copy
import hashlib
import json
import math
import struct
import posixpath
import shutil
import subprocess
from pathlib import Path
from .codec import canonical,fail
from .import_javascript_ast_v02 import import_javascript
from .schema_v02 import validate


def import_javascript_graph(manifest,sources,*,program_id=None,node=None,_collection=False):
    fields={'format','entryModule','entry','sources','signatures'};optional={'runtimeInitialization','runtimeRoot','numberProfile','numericCoercion','dateProfile','effectManifest'}
    if not isinstance(manifest,dict) or not fields<=set(manifest) or set(manifest)-fields-optional or manifest['format']!='0.1': fail('INVALID_FORMAT','JavaScript graph manifest')
    if type(manifest.get('runtimeInitialization',False)) is not bool or 'runtimeRoot' in manifest and (not manifest.get('runtimeInitialization',False) or not isinstance(manifest['runtimeRoot'],str)): fail('INVALID_FORMAT','JavaScript runtime initialization')
    numeric_coercion=manifest.get('numericCoercion','closed')
    if numeric_coercion not in ('closed','extended'): fail('INVALID_FORMAT','JavaScript numeric coercion profile')
    date_profile=manifest.get('dateProfile','closed')
    if date_profile not in ('closed','locked-utc','locked-utc-clock','realm-utc','dynamic-realm'): fail('INVALID_FORMAT','JavaScript graph Date profile')
    if date_profile=='dynamic-realm' and not _collection: fail('UNSUPPORTED_FEATURE','dynamic Date requires shared realm collection')
    if _collection and date_profile=='locked-utc-clock' and 'effectManifest' not in manifest: fail('UNRESOLVED_BINDING','JavaScript graph clock effect contract')
    number_profile=manifest.get('numberProfile','i32')
    if number_profile not in ('i32','f64'): fail('INVALID_FORMAT','JavaScript number profile')
    records=manifest['sources'];signatures=copy.deepcopy(manifest['signatures'])
    if not isinstance(records,list) or not 1<=len(records)<=100 or not isinstance(sources,dict) or not isinstance(signatures,dict): fail('INVALID_FORMAT','JavaScript graph sources')
    executable=node or shutil.which('node');parser=Path(__file__).parent/'javascript'/'parse_module.cjs'
    if not executable or not (parser.parent/'node_modules'/'acorn'/'package.json').is_file(): fail('UNSUPPORTED_FEATURE','Node or Acorn unavailable')
    trees={};names=[];total=0
    for record in records:
        if not isinstance(record,dict) or set(record)!={'path','sha256'}: fail('INVALID_FORMAT','JavaScript source record')
        path=record['path'];digest=record['sha256']
        if not isinstance(path,str) or not path or path.startswith('/') or '\\' in path or any(x in ('','.','..') for x in path.split('/')): fail('INVALID_FORMAT','JavaScript source path')
        raw=sources.get(path)
        if not isinstance(raw,bytes) or not isinstance(digest,str) or hashlib.sha256(raw).hexdigest()!=digest: fail('INTEGRITY_FAILURE','JavaScript source artifact')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','JavaScript graph size')
        try: raw.decode('utf-8');result=subprocess.run([executable,str(parser)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,check=False)
        except UnicodeError: fail('INVALID_FORMAT','JavaScript source Unicode')
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','JavaScript parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','Node unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','JavaScript module syntax')
        try: trees[path]=json.loads(result.stdout)
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','JavaScript parser response')
        names.append(path)
    if names!=sorted(set(names)) or set(sources)!=set(names) or set(signatures)!=set(names): fail('INVALID_FORMAT','JavaScript source set')
    functions={};global_vars={};exports={};imports={};import_order={};aliases={};module_globals={};module_values={};state=[];module_steps={}
    def static_value(node,path,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','JavaScript initializer depth')
        kind=node.get('type')
        if kind=='Literal' and node.get('value') is None and node.get('raw')=='null': return None
        if kind=='Literal' and type(node.get('value')) is bool: return node['value']
        if kind=='Literal' and type(node.get('value')) in (int,float):
            value=node['value']
            if type(value) is int and 0<=value<(1<<31) and number_profile=='i32': return value
            try: value=float(value)
            except (OverflowError,ValueError): fail('UNSUPPORTED_FEATURE','JavaScript initializer number')
            if not math.isfinite(value): fail('UNSUPPORTED_FEATURE','JavaScript nonfinite initializer')
            return value
        if kind=='Identifier' and node.get('name') in module_values[path]: return module_values[path][node['name']]
        if kind=='UnaryExpression' and node.get('operator')=='-' and node.get('argument',{}).get('type')=='Literal':
            value=node['argument'].get('value')
            if type(value) is int and 0<value<=1<<31 and number_profile=='i32': return -value
            if type(value) in (int,float):
                try: value=-float(value)
                except (OverflowError,ValueError): fail('UNSUPPORTED_FEATURE','JavaScript initializer number')
                if not math.isfinite(value): fail('UNSUPPORTED_FEATURE','JavaScript nonfinite initializer')
                return value
        if kind=='UnaryExpression' and node.get('operator')=='!':
            value=static_value(node['argument'],path,depth+1)
            if type(value) is not bool: fail('UNSUPPORTED_FEATURE','JavaScript initializer truthiness')
            return not value
        if kind=='LogicalExpression' and node.get('operator') in ('&&','||'):
            left=static_value(node['left'],path,depth+1)
            if type(left) is not bool: fail('UNSUPPORTED_FEATURE','JavaScript initializer truthiness')
            if node['operator']=='&&' and not left or node['operator']=='||' and left: return left
            right=static_value(node['right'],path,depth+1)
            if type(right) is not bool: fail('UNSUPPORTED_FEATURE','JavaScript initializer logical type')
            return right
        if kind=='ConditionalExpression':
            condition=static_value(node['test'],path,depth+1)
            if type(condition) is not bool: fail('UNSUPPORTED_FEATURE','JavaScript initializer truthiness')
            return static_value(node['consequent'] if condition else node['alternate'],path,depth+1)
        if kind=='BinaryExpression' and node.get('operator') in ('===','!==','<','>','<=','>='):
            left=static_value(node['left'],path,depth+1);right=static_value(node['right'],path,depth+1);op=node['operator']
            numeric=type(left) in (int,float) and type(right) in (int,float)
            if not numeric and (type(left)!=type(right) or type(left) is not bool or op not in ('===','!==')): fail('UNSUPPORTED_FEATURE','JavaScript initializer comparison')
            if op=='===': return left==right
            if op=='!==': return left!=right
            if op=='<': return left<right
            if op=='>': return left>right
            if op=='<=': return left<=right
            return left>=right
        fail('UNSUPPORTED_FEATURE','JavaScript global initializer')
    def add_decl(path,decl,exported):
        kind=decl.get('type')
        if kind=='FunctionDeclaration':
            if decl.get('async') or decl.get('generator') or not isinstance(decl.get('id'),dict): fail('UNSUPPORTED_FEATURE','JavaScript function form')
            name=decl['id']['name'];key=(path,name)
            if key in functions or name in module_globals[path]: fail('CONFLICT','JavaScript binding')
            functions[key]=decl
            if exported: exports[path][name]=('function',key)
        elif kind=='VariableDeclaration':
            if decl.get('kind') not in ('let','const'): fail('UNSUPPORTED_FEATURE','JavaScript global declaration')
            for var in decl['declarations']:
                ident=var.get('id',{});init=var.get('init')
                if ident.get('type')!='Identifier' or not isinstance(init,dict): fail('UNSUPPORTED_FEATURE','JavaScript global initializer')
                name=ident['name'];key=(path,name)
                if name in module_globals[path] or key in functions: fail('CONFLICT','JavaScript binding')
                value=static_value(init,path);kind='dynamic' if value is None else 'bool' if type(value) is bool else 'f64' if type(value) is float else 'i32'
                module_values[path][name]=value
                binding={'name':path+'::'+name,'kind':kind,'mutable':decl['kind']=='let'}
                if kind=='dynamic': binding['objectOnly']=True
                module_globals[path][name]=binding;global_vars[key]=binding;state.append({'name':binding['name'],'type':{'kind':kind},'initial':{'kind':'jsnull'} if kind=='dynamic' else value if kind=='bool' else struct.pack('>d',value).hex() if kind=='f64' else str(value),**({'constraint':'js-object-or-nullish'} if kind=='dynamic' else {})})
                if exported: exports[path][name]=('global',key)
        else: fail('UNSUPPORTED_FEATURE','JavaScript module initialization')
    for path in names:
        exports[path]={};imports[path]=set();import_order[path]=[];aliases[path]={};module_globals[path]={};module_values[path]={};module_steps[path]=[];after_runtime=False
        for decl in trees[path].get('body',[]):
            k=decl.get('type')
            if k=='ExpressionStatement' and decl.get('expression',{}).get('type')=='CallExpression':
                call=decl['expression'];callee=call.get('callee',{})
                if not manifest.get('runtimeInitialization',False) or not _collection or callee.get('type')!='Identifier' or call.get('optional') or not isinstance(call.get('arguments'),list): fail('UNSUPPORTED_FEATURE','JavaScript runtime initializer call')
                module_steps[path].append(copy.deepcopy(call));after_runtime=True;continue
            if (after_runtime or manifest.get('runtimeInitialization',False) and _collection) and k=='ExpressionStatement' and decl.get('expression',{}).get('type')=='AssignmentExpression':
                assignment=decl['expression'];target=assignment.get('left',{})
                if assignment.get('operator')!='=' or target.get('type')!='Identifier' or target['name'] not in module_globals[path] or not module_globals[path][target['name']]['mutable']: fail('UNSUPPORTED_FEATURE','JavaScript runtime global assignment')
                module_steps[path].append(copy.deepcopy(assignment));after_runtime=True;continue
            if (after_runtime or manifest.get('runtimeInitialization',False) and _collection) and k in ('IfStatement','WhileStatement','ForStatement'):
                def supported_step(statement,depth=0,loops=0):
                    if depth>64: fail('RESOURCE_LIMIT','JavaScript initializer control depth')
                    kind=statement.get('type')
                    if kind=='BlockStatement':
                        for child in statement.get('body',[]): supported_step(child,depth+1,loops)
                    elif kind=='IfStatement':
                        supported_step(statement['consequent'],depth+1,loops)
                        if statement.get('alternate') is not None: supported_step(statement['alternate'],depth+1,loops)
                    elif kind in ('WhileStatement','ForStatement'):
                        if kind=='ForStatement':
                            for part in (statement.get('init'),statement.get('update')):
                                if part is not None: supported_step({'type':'ExpressionStatement','expression':part},depth+1,loops)
                        supported_step(statement['body'],depth+1,loops+1)
                    elif kind=='TryStatement':
                        if statement.get('handler') is not None or statement.get('finalizer') is None: fail('UNSUPPORTED_FEATURE','JavaScript initializer catch or missing finally')
                        supported_step(statement['block'],depth+1,loops);supported_step(statement['finalizer'],depth+1,loops)
                    elif kind in ('BreakStatement','ContinueStatement'):
                        if not loops or statement.get('label') is not None: fail('UNSUPPORTED_FEATURE','JavaScript initializer loop control')
                    elif kind=='ExpressionStatement':
                        assignment=statement.get('expression',{});target=assignment.get('left',{})
                        if assignment.get('type')!='AssignmentExpression' or assignment.get('operator')!='=' or target.get('type')!='Identifier' or target['name'] not in module_globals[path] or not module_globals[path][target['name']]['mutable']: fail('UNSUPPORTED_FEATURE','JavaScript initializer control statement')
                    else: fail('UNSUPPORTED_FEATURE','JavaScript initializer control statement')
                supported_step(decl);module_steps[path].append(copy.deepcopy(decl));after_runtime=True;continue
            if after_runtime: fail('UNSUPPORTED_FEATURE','JavaScript statement after runtime initializer')
            if k=='ImportDeclaration': continue
            if k=='ExportNamedDeclaration':
                if decl.get('source') is not None: fail('UNSUPPORTED_FEATURE','JavaScript re-export')
                if decl.get('declaration') is not None: add_decl(path,decl['declaration'],True)
            else: add_decl(path,decl,False)
        for decl in trees[path]['body']:
            if decl.get('type')=='ExportNamedDeclaration' and decl.get('declaration') is None:
                for spec in decl.get('specifiers',[]):
                    local=spec['local']['name'];public=spec['exported']['name'];key=(path,local)
                    value=('function',key) if key in functions else ('global',key) if key in global_vars else None
                    if value is None or public in exports[path]: fail('UNRESOLVED_BINDING','JavaScript export')
                    exports[path][public]=value
    # Keep the narrow object-only contract only when every source assignment
    # is syntactically an ordinary object or a nullish literal. Other writes
    # require the general dynamic global contract.
    for (path,_),fn in functions.items():
        pending=[fn['body']]
        while pending:
            node=pending.pop()
            if isinstance(node,dict):
                if node.get('type')=='AssignmentExpression' and node.get('left',{}).get('type')=='Identifier':
                    binding=module_globals[path].get(node['left'].get('name'));rhs=node.get('right',{})
                    if binding and binding.get('objectOnly'):
                        safe=rhs.get('type')=='ObjectExpression' or rhs.get('type')=='Literal' and rhs.get('value') is None and rhs.get('raw')=='null'
                        if not safe: binding['objectOnly']=False
                pending.extend(node.values())
            elif isinstance(node,list): pending.extend(node)
    for item in state:
        if item.get('constraint')=='js-object-or-nullish' and not global_vars[next(key for key,binding in global_vars.items() if binding['name']==item['name'])].get('objectOnly'):
            del item['constraint']
    for path in names:
        for decl in trees[path]['body']:
            if decl.get('type')!='ImportDeclaration': continue
            specifier=decl.get('source',{}).get('value')
            if not isinstance(specifier,str) or not specifier.startswith('./') and not specifier.startswith('../'): fail('UNSUPPORTED_FEATURE','JavaScript external import')
            target=posixpath.normpath(posixpath.join(posixpath.dirname(path),specifier))
            if target not in trees: fail('UNRESOLVED_BINDING','JavaScript import source')
            imports[path].add(target)
            if target not in import_order[path]: import_order[path].append(target)
            for spec in decl.get('specifiers',[]):
                if spec.get('type')!='ImportSpecifier': fail('UNSUPPORTED_FEATURE','JavaScript import form')
                public=spec['imported']['name'];local=spec['local']['name']
                if local in aliases[path] or (path,local) in functions or local in module_globals[path]: fail('CONFLICT','JavaScript import binding')
                if public not in exports[target]: fail('UNRESOLVED_BINDING','JavaScript imported symbol')
                aliases[path][local]=exports[target][public]
    visiting=set();done=set();order=[]
    def visit(path):
        if path in visiting:
            if manifest.get('runtimeInitialization',False): fail('UNSUPPORTED_FEATURE','JavaScript cyclic module initialization')
            return
        if path in done: return
        visiting.add(path)
        for dep in import_order[path]: visit(dep)
        visiting.remove(path);done.add(path);order.append(path)
    if not isinstance(manifest['entryModule'],str) or not isinstance(manifest['entry'],str): fail('INVALID_FORMAT','JavaScript graph entry')
    root=manifest.get('runtimeRoot',manifest['entryModule'])
    if root not in trees: fail('UNRESOLVED_BINDING','JavaScript runtime root')
    visit(root);reachable=set(done)
    if manifest.get('runtimeInitialization',False) and reachable!=set(trees): fail('UNSUPPORTED_FEATURE','JavaScript runtime initializer requires reachable graph')
    for path in names: visit(path)
    # Validate the supplied signature table before adding private wrappers.
    for path in names:
        if not isinstance(signatures.get(path),dict) or set(signatures[path])!={name for mod,name in functions if mod==path}: fail('INVALID_FORMAT','JavaScript function signatures')
    def source_mentions(name):
        pending=list(trees.values())
        while pending:
            obj=pending.pop()
            if isinstance(obj,dict):
                if obj.get('type')=='Identifier' and obj.get('name')==name: return True
                pending.extend(obj.values())
            elif isinstance(obj,list): pending.extend(obj)
        return False
    runtime_steps=[];synthetic_exports=set()
    for path in order:
        for call in module_steps[path]:
            if call.get('type') in ('AssignmentExpression','IfStatement','WhileStatement','ForStatement'):
                internal='__p_init_assignment_'+hashlib.sha256((path+'\0'+str(len(runtime_steps))).encode('utf-8')).hexdigest()
                if (path,internal) in functions or internal in module_globals[path] or internal in aliases[path] or source_mentions(internal): fail('CONFLICT','JavaScript initializer name')
                statement={'type':'ExpressionStatement','expression':call} if call['type']=='AssignmentExpression' else call
                fn={'type':'FunctionDeclaration','id':{'type':'Identifier','name':internal},'params':[],'body':{'type':'BlockStatement','body':[statement,{'type':'ReturnStatement','argument':{'type':'Literal','value':0}}]}}
                functions[(path,internal)]=fn;signatures[path][internal]={'params':[],'returns':'i32'}
                exports[path][internal]=('function',(path,internal));synthetic_exports.add((path,internal));runtime_steps.append({'module':path,'name':internal});continue
            name=call['callee']['name']
            binding=aliases[path].get(name,('function',(path,name)))
            if binding[0]!='function' or binding[1] not in functions: fail('UNRESOLVED_BINDING','JavaScript initializer function')
            target_path,target_name=binding[1]
            sig=signatures[target_path].get(target_name) if isinstance(signatures[target_path],dict) else None
            if not isinstance(sig,dict): fail('UNSUPPORTED_FEATURE','JavaScript initializer signature')
            if call['arguments']:
                internal='__p_init_call_'+hashlib.sha256((path+'\0'+str(len(runtime_steps))).encode('utf-8')).hexdigest();temporary=internal+'_result'
                if (path,internal) in functions or internal in module_globals[path] or internal in aliases[path] or source_mentions(internal) or source_mentions(temporary): fail('CONFLICT','JavaScript initializer name')
                ident=lambda name:{'type':'Identifier','name':name}
                fn={'type':'FunctionDeclaration','id':ident(internal),'params':[],'body':{'type':'BlockStatement','body':[{'type':'VariableDeclaration','kind':'const','declarations':[{'type':'VariableDeclarator','id':ident(temporary),'init':call}]},{'type':'ReturnStatement','argument':{'type':'Literal','value':0}}]}}
                functions[(path,internal)]=fn;signatures[path][internal]={'params':[],'returns':'i32'};binding=('function',(path,internal));target_path,target_name=binding[1]
            elif sig.get('params')!=[]: fail('UNSUPPORTED_FEATURE','JavaScript initializer signature')
            public=target_name
            if exports[target_path].get(target_name)!=('function',binding[1]):
                public='__p_init_'+hashlib.sha256((target_path+'\0'+target_name).encode('utf-8')).hexdigest()
                if public in exports[target_path] and (target_path,public) not in synthetic_exports: fail('CONFLICT','JavaScript initializer name')
                exports[target_path][public]=('function',binding[1]);synthetic_exports.add((target_path,public))
            runtime_steps.append({'module':target_path,'name':public})
    entry=exports.get(manifest['entryModule'],{}).get(manifest['entry'])
    if entry is None or entry[0]!='function': fail('UNRESOLVED_BINDING','JavaScript public entry')
    encoded={key:'p_'+hashlib.sha256((key[0]+'\0'+key[1]).encode('utf-8')).hexdigest() for key in functions};all_signatures={}
    for path in names:
        table=signatures[path];expected={name for mod,name in functions if mod==path}
        if not isinstance(table,dict) or set(table)!=expected: fail('INVALID_FORMAT','JavaScript function signatures')
        for name,sig in table.items(): all_signatures[encoded[(path,name)]]=sig
    global_bindings={};combined=[]
    for key,fn in sorted(functions.items()):
        path,name=key;fn=copy.deepcopy(fn);reserved={n for mod,n in functions if mod==path}|set(aliases[path])|set(module_globals[path]);locals_=set();stack=[(fn['body'],None)]
        def collect_binding(pattern):
            if pattern is None: return
            if not isinstance(pattern,dict): fail('INVALID_FORMAT','JavaScript binding pattern')
            kind=pattern.get('type')
            if kind=='Identifier': locals_.add(pattern['name']);return
            if kind=='AssignmentPattern': collect_binding(pattern.get('left'));return
            if kind=='RestElement': collect_binding(pattern.get('argument'));return
            if kind=='ArrayPattern':
                for element in pattern.get('elements',[]): collect_binding(element)
                return
            if kind=='ObjectPattern':
                for prop in pattern.get('properties',[]): collect_binding(prop.get('argument') if prop.get('type')=='RestElement' else prop.get('value'))
                return
            fail('UNSUPPORTED_FEATURE','JavaScript binding pattern')
        for param in fn.get('params',[]): collect_binding(param)
        while stack:
            obj,parent=stack.pop()
            if isinstance(obj,dict):
                kind=obj.get('type')
                if kind in ('ClassDeclaration','ClassExpression'): fail('UNSUPPORTED_FEATURE','nested JavaScript class scope')
                if kind in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'):
                    if obj.get('async') or obj.get('generator'): fail('UNSUPPORTED_FEATURE','async JavaScript nested function')
                    if obj.get('id') is not None: collect_binding(obj['id'])
                    for param in obj.get('params',[]): collect_binding(param)
                if kind=='VariableDeclarator': collect_binding(obj.get('id'))
                if kind=='CatchClause': collect_binding(obj.get('param'))
                stack.extend((value,obj) for value in obj.values())
            elif isinstance(obj,list): stack.extend((value,parent) for value in obj)
        if locals_ & reserved: fail('UNSUPPORTED_FEATURE','JavaScript binding shadow')
        bindings={n:('function',(path,n)) for mod,n in functions if mod==path};bindings.update({n:('global',(path,n)) for n in module_globals[path]});bindings.update(aliases[path])
        replacements={}
        for local,(kind,target) in bindings.items():
            if kind=='function': replacements[local]=encoded[target]
            else:
                encoded_global='g_'+hashlib.sha256((path+'\0'+local).encode('utf-8')).hexdigest();binding=copy.copy(global_vars[target]);binding['mutable']=binding['mutable'] and target[0]==path
                global_bindings[encoded_global]=binding;replacements[local]=encoded_global
        def rewrite(obj):
            if isinstance(obj,dict):
                kind=obj.get('type')
                if kind=='Identifier' and obj.get('name') in replacements: obj['name']=replacements[obj['name']]
                elif kind=='MemberExpression' and not obj.get('computed'):
                    rewrite(obj.get('object'))
                elif kind=='Property' and not obj.get('computed'):
                    rewrite(obj.get('value'))
                else:
                    for v in obj.values(): rewrite(v)
            elif isinstance(obj,list):
                for v in obj: rewrite(v)
        fn['id']['name']=encoded[key];rewrite(fn['body']);combined.append(fn)
    selected=encoded[entry[1]];main=all_signatures[selected]
    if not isinstance(main,dict) or set(main)!={'params','returns'}: fail('INVALID_FORMAT','JavaScript entry signature')
    if _collection:
        # Module lexical bindings have already been renamed; unbound names
        # resolve through the shared realm rather than fixed builtins.
        mentioned=set();pending=[combined]
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('type')=='Identifier' and item.get('name') in ('Object','Symbol','Reflect'): mentioned.add(item['name'])
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        for name in mentioned & {'Object','Symbol'}:
            global_bindings[name]={'kind':'dynamic','mutable':True,'scriptProperty':name,'scriptIntrinsic':True}
        if 'Reflect' in mentioned: global_bindings['Reflect']={'kind':'dynamic','mutable':True,'scriptProperty':'Reflect'}
        if date_profile=='dynamic-realm': global_bindings['Date']={'kind':'dynamic','mutable':True,'scriptProperty':'Date','scriptIntrinsic':True}
    sig={'params':main['params'],'returns':main['returns'],'helpers':{name:value for name,value in all_signatures.items() if name!=selected}};metadata={}
    graph_seed=hashlib.sha256(json.dumps({'tree':combined,'signatures':all_signatures,'globals':global_bindings},sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('utf-8')).digest() if _collection else None
    program=import_javascript('',signature=sig,entry_name=selected,program_id=program_id,node=executable,_tree={'body':combined,'sourceType':'module'},symbol_metadata=metadata,global_bindings=global_bindings,_identity_seed=graph_seed,numeric_coercion=numeric_coercion,date_profile=date_profile)
    program['entryName']=manifest['entryModule']+'::'+manifest['entry'];validate(program)
    if 'effectManifest' in manifest:
        from .effects_v02 import validate_effect_manifest
        validate_effect_manifest(program,manifest['effectManifest'])
    symbols={path+'::'+name:{'id':metadata[encoded[(path,name)]],'public':any(value==('function',(path,name)) and (path,exported) not in synthetic_exports for exported,value in exports[path].items()),'source':path} for path,name in sorted(functions)}
    return {'program':program,'imports':{p:sorted(v) for p,v in sorted(imports.items())},'symbols':symbols,'state':{'format':'0.1','globals':sorted(state,key=lambda x:x['name'])},'initializers':runtime_steps,'sourceManifestHash':hashlib.sha256(canonical(manifest)).hexdigest(),'status':'unverified'}


def import_javascript_graph_collection(manifest,sources,entries):
    from .multi_project_v02 import validate_collection, _revision
    if not isinstance(entries,list) or not 1<=len(entries)<=1000: fail('INVALID_FORMAT','JavaScript public entries')
    modules={};graph=None;state=None;runtime_steps=None
    if manifest.get('runtimeInitialization',False) and any(not isinstance(entry,dict) or entry.get('module')!=manifest.get('entryModule') for entry in entries): fail('UNSUPPORTED_FEATURE','JavaScript runtime initializers require root public entries')
    pending=list(entries);seen=set();index=0
    while index<len(pending):
        entry=pending[index];index+=1
        if not isinstance(entry,dict) or set(entry)!={'module','name'} or not isinstance(entry['module'],str) or not isinstance(entry['name'],str): fail('INVALID_FORMAT','JavaScript public entry')
        key=(entry['module'],entry['name'])
        if key in seen: continue
        seen.add(key)
        selected=copy.deepcopy(manifest);selected['entryModule']=entry['module'];selected['entry']=entry['name']
        if manifest.get('runtimeInitialization',False): selected['runtimeRoot']=manifest.get('runtimeRoot',manifest['entryModule'])
        result=import_javascript_graph(selected,sources,_collection=True)
        if runtime_steps is None: runtime_steps=result['initializers'];pending.extend(runtime_steps)
        elif runtime_steps!=result['initializers']: fail('CONFLICT','JavaScript runtime initialization changed')
        if graph is not None and (graph!=result['imports'] or state!=result['state']): fail('CONFLICT','JavaScript source graph changed')
        graph=result['imports'];state=result['state'];module=entry['module']
        record=modules.setdefault(module,{'name':module,'exports':[],'dependencies':[],'effects':[],'sourceImports':graph[module]})
        record['exports'].append({'name':entry['name'],'sourceManifestHash':result['sourceManifestHash'],'sourceManifest':selected,'symbols':result['symbols'],'program':result['program']})
    for record in modules.values(): record['exports'].sort(key=lambda x:x['name'])
    collection={'format':'0.1','revision':_revision(),'modules':[modules[k] for k in sorted(modules)],'state':state}
    if runtime_steps: collection['initializers']=runtime_steps
    return {'collection':validate_collection(collection,allow_initializers=True),'imports':graph,'status':'unverified'}
