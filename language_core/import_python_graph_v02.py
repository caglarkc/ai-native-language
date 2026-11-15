"""Closed-world Python source graph importer with bounded initialization.

Supplied modules are bound statically. Typed globals and an opt-in bounded
runtime initialization profile are supported; general module execution,
relative/wildcard imports, decorators and dynamic imports are rejected.
"""
import ast
import copy
import hashlib
from .codec import canonical, fail
from .schema_v02 import validate
from .import_python_str_v02 import import_python
from .values_v02 import UnicodeText, Float64


def import_python_graph(manifest,sources,*,program_id=None,_collection=False):
    required={'format','entryModule','entry','sources'}; optional={'integerSemantics','floatSemantics','projectHandles','runtimeInitialization','runtimeRoot'}
    if not isinstance(manifest,dict) or not required<=set(manifest) or set(manifest)-required-optional or manifest['format']!='0.1': fail('INVALID_FORMAT','Python graph manifest')
    if type(manifest.get('projectHandles',False)) is not bool or type(manifest.get('runtimeInitialization',False)) is not bool: fail('INVALID_FORMAT','Python project options')
    if not isinstance(manifest['entryModule'],str) or not isinstance(manifest['entry'],str): fail('INVALID_FORMAT','Python graph entry')
    runtime_root=manifest.get('runtimeRoot',manifest['entryModule'])
    if not isinstance(runtime_root,str) or 'runtimeRoot' in manifest and not manifest.get('runtimeInitialization',False): fail('INVALID_FORMAT','Python runtime root')
    semantics=manifest.get('integerSemantics','i32')
    if semantics not in ('i32','bigint-4096'): fail('UNSUPPORTED_FEATURE','Python integer semantics')
    integer_profile='bigint' if semantics=='bigint-4096' else 'i32'
    float_semantics=manifest.get('floatSemantics','disabled')
    if float_semantics not in ('disabled','python-f64'): fail('UNSUPPORTED_FEATURE','Python float semantics')
    float_profile=float_semantics=='python-f64'
    records=manifest['sources']
    if not isinstance(records,list) or not 1<=len(records)<=100 or not isinstance(sources,dict): fail('INVALID_FORMAT','Python graph sources')
    trees={};paths={};names=[];total=0
    for item in records:
        if not isinstance(item,dict) or set(item)!={'path','module','sha256'}: fail('INVALID_FORMAT','Python graph source')
        path=item['path'];module=item['module'];digest=item['sha256']
        if not isinstance(path,str) or not path or path.startswith('/') or '\\' in path or any(x in ('','.','..') for x in path.split('/')): fail('INVALID_FORMAT','Python graph path')
        if not isinstance(module,str) or not module or any(not x.isidentifier() for x in module.split('.')) or module in trees: fail('INVALID_FORMAT','Python module name')
        raw=sources.get(path)
        if not isinstance(raw,bytes) or not isinstance(digest,str) or hashlib.sha256(raw).hexdigest()!=digest: fail('INTEGRITY_FAILURE','Python source artifact')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Python graph size')
        try: tree=ast.parse(raw.decode('utf-8'),filename=path);compile(tree,path,'exec')
        except (SyntaxError,UnicodeError,ValueError,RecursionError): fail('INVALID_FORMAT','Python graph syntax')
        trees[module]=tree;paths[module]=path;names.append(path)
    if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','Python source set')
    # Resolve supplied imports before evaluating any supported initializer.
    dependencies={module:[] for module in trees}
    for module,tree in trees.items():
        for node in tree.body:
            if isinstance(node,ast.Import):
                for alias in node.names:
                    if alias.name not in trees: fail('UNSUPPORTED_FEATURE','Python module import')
                    if alias.name not in dependencies[module]: dependencies[module].append(alias.name)
            elif isinstance(node,ast.ImportFrom) and node.module!='__future__':
                if node.level or node.module not in trees: fail('UNSUPPORTED_FEATURE','Python import')
                if node.module not in dependencies[module]: dependencies[module].append(node.module)
    order=[];active=set();visited=set();cyclic=[False]
    def initialize_order(module):
        if module in active:
            if manifest.get('runtimeInitialization',False): fail('UNSUPPORTED_FEATURE','Python cyclic runtime initialization')
            cyclic[0]=True;return
        if module in visited: return
        active.add(module)
        for dependency in dependencies[module]: initialize_order(dependency)
        active.remove(module);visited.add(module);order.append(module)
    if manifest['entryModule'] not in trees or runtime_root not in trees: fail('UNRESOLVED_BINDING','Python entry module')
    initialize_order(runtime_root);reachable=set(visited)
    for module in trees: initialize_order(module)
    if cyclic[0]:
        for tree in trees.values():
            for node in tree.body:
                if isinstance(node,ast.ImportFrom) and node.module!='__future__': fail('UNSUPPORTED_FEATURE','Python cyclic from import')
                if isinstance(node,(ast.AnnAssign,ast.Assign,ast.If)) and any(isinstance(child,ast.Attribute) for child in ast.walk(node)): fail('UNSUPPORTED_FEATURE','Python cyclic initializer module access')
    def cross_write(node):
        return isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Attribute) or isinstance(node,ast.If) and any(cross_write(child) for child in node.body+node.orelse)
    cross_effects=any(cross_write(node) for tree in trees.values() for node in tree.body)
    if cross_effects and manifest.get('runtimeInitialization',False): fail('UNSUPPORTED_FEATURE','Python runtime initializer cross-module static effect')
    if cross_effects and reachable!=set(trees): fail('UNSUPPORTED_FEATURE','Python initializer effects require reachable source graph')
    if cross_effects:
        for tree in trees.values():
            wrote=False
            for node in tree.body:
                if cross_write(node): wrote=True
                elif wrote and isinstance(node,(ast.Import,ast.ImportFrom)) and getattr(node,'module',None)!='__future__': fail('UNSUPPORTED_FEATURE','Python import after initializer side effect')
    functions={};classes={};imports={};bindings={};module_aliases={};globals_by_module={};initial_values={}
    def initializer(node,module,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Python initializer depth')
        if isinstance(node,ast.Constant) and type(node.value) in (bool,int,float,str): return node.value
        if isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name):
            dependency=module_aliases[module].get(node.value.id)
            if dependency is None or node.attr not in globals_by_module[dependency]: fail('UNRESOLVED_BINDING','Python initializer module global')
            value=initial_values[globals_by_module[dependency][node.attr]['name']]
            return value.to_string() if isinstance(value,UnicodeText) else value.to_float() if isinstance(value,Float64) else value
        if isinstance(node,ast.Name) and node.id in globals_by_module[module]:
            value=initial_values[globals_by_module[module][node.id]['name']]
            return value.to_string() if isinstance(value,UnicodeText) else value.to_float() if isinstance(value,Float64) else value
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.Not):
            value=initializer(node.operand,module,depth+1)
            if type(value) is not bool: fail('UNSUPPORTED_FEATURE','Python initializer boolean type')
            return not value
        if isinstance(node,ast.BoolOp) and isinstance(node.op,(ast.And,ast.Or)):
            for operand in node.values:
                value=initializer(operand,module,depth+1)
                if type(value) is not bool: fail('UNSUPPORTED_FEATURE','Python initializer boolean type')
                if isinstance(node.op,ast.And) and not value: return False
                if isinstance(node.op,ast.Or) and value: return True
            return isinstance(node.op,ast.And)
        if isinstance(node,ast.IfExp):
            condition=initializer(node.test,module,depth+1)
            if type(condition) is not bool: fail('UNSUPPORTED_FEATURE','Python initializer condition type')
            return initializer(node.body if condition else node.orelse,module,depth+1)
        if isinstance(node,ast.Compare):
            left=initializer(node.left,module,depth+1)
            for operator,operand in zip(node.ops,node.comparators):
                right=initializer(operand,module,depth+1)
                if type(left)!=type(right) or type(left) not in (int,float,str,bool): fail('UNSUPPORTED_FEATURE','Python initializer comparison type')
                if isinstance(operator,ast.Eq): result=left==right
                elif isinstance(operator,ast.NotEq): result=left!=right
                elif isinstance(operator,ast.Lt): result=left<right
                elif isinstance(operator,ast.LtE): result=left<=right
                elif isinstance(operator,ast.Gt): result=left>right
                elif isinstance(operator,ast.GtE): result=left>=right
                else: fail('UNSUPPORTED_FEATURE','Python initializer comparison')
                if not result: return False
                left=right
            return True
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            value=initializer(node.operand,module,depth+1)
            if type(value) not in (int,float): fail('UNSUPPORTED_FEATURE','Python initializer unary type')
            return value if isinstance(node.op,ast.UAdd) else -value
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod)):
            left=initializer(node.left,module,depth+1);right=initializer(node.right,module,depth+1)
            if type(left)!=type(right) or type(left) not in (int,float,str): fail('UNSUPPORTED_FEATURE','Python initializer binary type')
            if type(left) is str and not isinstance(node.op,ast.Add): fail('UNSUPPORTED_FEATURE','Python initializer string operation')
            if type(left) is int and isinstance(node.op,ast.Div): fail('UNSUPPORTED_FEATURE','Python integer division initializer')
            if type(left) is float and isinstance(node.op,(ast.FloorDiv,ast.Mod)): fail('UNSUPPORTED_FEATURE','Python float initializer operation')
            if type(left) is int and (left.bit_length()>13607 or right.bit_length()>13607): fail('RESOURCE_LIMIT','Python initializer integer')
            if type(left) is str and len(left)+len(right)>1000000: fail('RESOURCE_LIMIT','Python initializer string')
            try:
                if isinstance(node.op,ast.Add): return left+right
                if isinstance(node.op,ast.Sub): return left-right
                if isinstance(node.op,ast.Mult): return left*right
                if isinstance(node.op,ast.Div): return left/right
                if isinstance(node.op,ast.FloorDiv): return left//right
                return left%right
            except (ArithmeticError,ValueError,OverflowError): fail('UNSUPPORTED_FEATURE','Python initializer exception')
        fail('UNSUPPORTED_FEATURE','Python global initializer')
    def store_initializer(module,name,kind,node,*,evaluation_module=None):
        value=initializer(node,module if evaluation_module is None else evaluation_module)
        if kind=='f64' and type(value) is float: value=Float64.from_float(value)
        elif kind=='unicode' and type(value) is str: value=UnicodeText.from_string(value)
        elif kind=='bigint' and type(value) is int:
            from .values_v02 import bounded_bigint
            bounded_bigint(value)
        elif kind=='i32' and type(value) is int and -(1<<31)<=value<(1<<31): pass
        elif kind=='bool' and type(value) is bool: pass
        else: fail('UNSUPPORTED_FEATURE','Python global initializer type')
        key=module+'::'+name;globals_by_module[module][name]={'name':key,'kind':kind};initial_values[key]=value
    runtime_steps=[];generated_initializers={module:[] for module in trees}
    def source_mentions(name):
        return any(isinstance(node,ast.Name) and node.id==name or isinstance(node,ast.Attribute) and node.attr==name for tree in trees.values() for node in ast.walk(tree))
    if manifest.get('runtimeInitialization',False) and reachable!=set(trees): fail('UNSUPPORTED_FEATURE','Python runtime initializer requires reachable graph')
    for module in order:
        tree=trees[module];imports[module]=set();bindings[module]={};module_aliases[module]={};globals_by_module[module]={};local=set()
        from collections import deque
        pending=deque(tree.body);after_runtime_call=False
        while pending:
            node=pending.popleft()
            has_attribute=any(isinstance(child,ast.Attribute) for child in ast.walk(node)) if isinstance(node,(ast.AnnAssign,ast.Assign,ast.If)) else False
            if manifest.get('runtimeInitialization',False) and not after_runtime_call and isinstance(node,ast.AnnAssign) and has_attribute and _collection:
                if not isinstance(node.target,ast.Name) or not isinstance(node.annotation,ast.Name) or node.value is None: fail('UNSUPPORTED_FEATURE','Python runtime global declaration')
                name=node.target.id;kind={'str':'unicode','int':integer_profile,'bool':'bool',**({'float':'f64'} if float_profile else {})}.get(node.annotation.id)
                if not kind or name in globals_by_module[module]: fail('UNSUPPORTED_FEATURE','Python runtime global declaration')
                zero={'unicode':'','bigint':0,'i32':0,'bool':False,'f64':0.0}[kind]
                store_initializer(module,name,kind,ast.Constant(value=zero))
                node=ast.Assign(targets=[copy.deepcopy(node.target)],value=node.value);after_runtime_call=True
            if manifest.get('runtimeInitialization',False) and not after_runtime_call and isinstance(node,(ast.AnnAssign,ast.Assign,ast.If)) and has_attribute and not (_collection and isinstance(node,(ast.Assign,ast.If))): fail('UNSUPPORTED_FEATURE','Python runtime initializer cross-module static read')
            if isinstance(node,ast.Expr) and isinstance(node.value,ast.Call) and not node.value.keywords:
                target=node.value.func;key=None
                if isinstance(target,ast.Name): key=bindings[module].get(target.id,(module,target.id))
                elif isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id in module_aliases[module]: key=(module_aliases[module][target.value.id],target.attr)
                if not manifest.get('runtimeInitialization',False) or not _collection or key not in functions: fail('UNSUPPORTED_FEATURE','Python runtime initializer call')
                fn=functions[key]
                if not node.value.args:
                    if fn.args.posonlyargs or fn.args.args or fn.args.kwonlyargs or fn.args.vararg or fn.args.kwarg: fail('UNSUPPORTED_FEATURE','Python initializer arguments')
                    runtime_steps.append({'module':key[0],'name':key[1]})
                else:
                    internal='__p_init_call_'+hashlib.sha256((module+'\0'+str(len(runtime_steps))).encode('utf-8')).hexdigest()
                    temporary=internal+'_result'
                    if (module,internal) in functions or (module,internal) in classes or internal in globals_by_module[module] or internal in bindings[module] or internal in module_aliases[module] or source_mentions(internal) or source_mentions(temporary): fail('CONFLICT','Python initializer name')
                    body=[ast.Assign(targets=[ast.Name(id=temporary,ctx=ast.Store())],value=copy.deepcopy(node.value)),ast.Return(value=ast.Constant(value=0))]
                    wrapper=ast.FunctionDef(name=internal,args=ast.arguments(posonlyargs=[],args=[],kwonlyargs=[],kw_defaults=[],defaults=[]),body=body,decorator_list=[],returns=ast.Name(id='int',ctx=ast.Load()))
                    generated_initializers[module].append(wrapper);functions[(module,internal)]=wrapper;runtime_steps.append({'module':module,'name':internal})
                after_runtime_call=True;continue
            if (after_runtime_call or manifest.get('runtimeInitialization',False) and _collection and (isinstance(node,ast.While) or isinstance(node,(ast.Assign,ast.If)) and any(isinstance(child,ast.Attribute) for child in ast.walk(node)))) and isinstance(node,(ast.Assign,ast.If,ast.While)):
                names=set()
                def runtime_assignments(item,depth=0,loops=0):
                    if depth>64: fail('RESOURCE_LIMIT','Python runtime initializer branch depth')
                    if isinstance(item,ast.Pass): return
                    if isinstance(item,(ast.Break,ast.Continue)):
                        if not loops: fail('UNSUPPORTED_FEATURE','Python runtime initializer loop control')
                        return
                    if isinstance(item,ast.If):
                        for child in item.body+item.orelse: runtime_assignments(child,depth+1,loops)
                        return
                    if isinstance(item,ast.While):
                        if item.orelse: fail('UNSUPPORTED_FEATURE','Python runtime initializer loop else')
                        for child in item.body: runtime_assignments(child,depth+1,loops+1)
                        return
                    if not isinstance(item,ast.Assign) or len(item.targets)!=1 or not isinstance(item.targets[0],ast.Name): fail('UNSUPPORTED_FEATURE','Python runtime initializer statement')
                    name=item.targets[0].id
                    if name not in globals_by_module[module]: fail('UNSUPPORTED_FEATURE','Python runtime initializer requires declared global')
                    names.add(name)
                runtime_assignments(node)
                internal='__p_init_statement_'+hashlib.sha256((module+'\0'+str(len(runtime_steps))).encode('utf-8')).hexdigest()
                if (module,internal) in functions or (module,internal) in classes or internal in globals_by_module[module] or internal in bindings[module] or internal in module_aliases[module] or source_mentions(internal): fail('CONFLICT','Python initializer name')
                body=([ast.Global(names=sorted(names))] if names else [])+[copy.deepcopy(node),ast.Return(value=ast.Constant(value=0))]
                fn=ast.FunctionDef(name=internal,args=ast.arguments(posonlyargs=[],args=[],kwonlyargs=[],kw_defaults=[],defaults=[]),body=body,decorator_list=[],returns=ast.Name(id='int',ctx=ast.Load()))
                generated_initializers[module].append(fn);functions[(module,internal)]=fn;runtime_steps.append({'module':module,'name':internal});after_runtime_call=True;continue
            if after_runtime_call and not isinstance(node,ast.Pass): fail('UNSUPPORTED_FEATURE','Python statements after runtime initializer call')
            if isinstance(node,ast.If):
                def safe_branch(items,depth=0):
                    if depth>64: fail('RESOURCE_LIMIT','Python initializer branch depth')
                    return all(isinstance(item,(ast.Assign,ast.Pass)) or isinstance(item,ast.If) and safe_branch(item.body,depth+1) and safe_branch(item.orelse,depth+1) for item in items)
                if not safe_branch(node.body) or not safe_branch(node.orelse): fail('UNSUPPORTED_FEATURE','Python initializer branch statements')
                condition=initializer(node.test,module)
                if type(condition) is not bool: fail('UNSUPPORTED_FEATURE','Python initializer condition type')
                pending.extendleft(reversed(node.body if condition else node.orelse))
                continue
            if isinstance(node,ast.Pass): continue
            if isinstance(node,ast.FunctionDef):
                if node.name in local: fail('CONFLICT','duplicate Python function')
                local.add(node.name);functions[(module,node.name)]=node
            elif isinstance(node,ast.ClassDef):
                if node.name in {'len','str','int','bool','float','IndexError','ZeroDivisionError','ValueError','TypeError','OverflowError','KeyError','AssertionError','RuntimeError'}: fail('UNSUPPORTED_FEATURE','Python builtin class shadowing')
                if node.name in local: fail('CONFLICT','duplicate Python class')
                local.add(node.name);classes[(module,node.name)]=node
            elif isinstance(node,ast.AnnAssign) and isinstance(node.target,ast.Name) and isinstance(node.annotation,ast.Name) and node.value is not None:
                name=node.target.id;kind={'str':'unicode','int':integer_profile,'bool':'bool',**({'float':'f64'} if float_profile else {})}.get(node.annotation.id)
                if not kind or name in globals_by_module[module]: fail('UNSUPPORTED_FEATURE','Python global declaration')
                store_initializer(module,name,kind,node.value)
            elif isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Attribute) and isinstance(node.targets[0].value,ast.Name):
                target=node.targets[0];dependency=module_aliases[module].get(target.value.id)
                if dependency is None or target.attr not in globals_by_module[dependency]: fail('UNRESOLVED_BINDING','Python initializer module global')
                binding=globals_by_module[dependency][target.attr]
                store_initializer(dependency,target.attr,binding['kind'],node.value,evaluation_module=module)
            elif isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                name=node.targets[0].id
                if name not in globals_by_module[module]: fail('UNSUPPORTED_FEATURE','Python untyped module assignment')
                store_initializer(module,name,globals_by_module[module][name]['kind'],node.value)
            elif isinstance(node,ast.ImportFrom) and node.module=='__future__' and node.level==0 and [(a.name,a.asname) for a in node.names]==[('annotations',None)]: continue
            elif isinstance(node,ast.ImportFrom):
                if node.level or node.module not in trees or any(a.name=='*' for a in node.names): fail('UNSUPPORTED_FEATURE','Python import')
                imports[module].add(node.module)
                for alias in node.names:
                    name=alias.asname or alias.name
                    if name in bindings[module] or name in module_aliases[module]: fail('CONFLICT','Python import binding')
                    bindings[module][name]=(node.module,alias.name)
            elif isinstance(node,ast.Import):
                for alias in node.names:
                    if alias.name not in trees or ('.' in alias.name and alias.asname is None): fail('UNSUPPORTED_FEATURE','Python module import')
                    name=alias.asname or alias.name
                    if name in bindings[module] or name in module_aliases[module]: fail('CONFLICT','Python import binding')
                    module_aliases[module][name]=alias.name;imports[module].add(alias.name)
            else: fail('UNSUPPORTED_FEATURE','Python module initialization')
        all_globals=set(globals_by_module[module])
        reserved={'len','str','int','bool','float','isinstance','IndexError','ZeroDivisionError','ValueError','TypeError','OverflowError','KeyError','AssertionError','RuntimeError','LookupError','ArithmeticError','Exception','BaseException'}
        if reserved & (local | set(bindings[module]) | set(module_aliases[module]) | all_globals): fail('UNSUPPORTED_FEATURE','Python builtin module binding shadowing')
        if local & (set(bindings[module])|set(module_aliases[module])|all_globals) or all_globals & (set(bindings[module])|set(module_aliases[module])): fail('CONFLICT','Python module binding shadow')
    for module,items in bindings.items():
        for target in items.values():
            if target not in functions and target not in classes: fail('UNRESOLVED_BINDING','Python imported symbol')
    for module,nodes in generated_initializers.items(): trees[module].body.extend(nodes)
    synthetic_initializers=set()
    for step in runtime_steps:
        module,name=step['module'],step['name']
        if name.startswith('_'):
            internal='__p_init_'+hashlib.sha256((module+'\0'+name).encode('utf-8')).hexdigest()
            key=(module,internal)
            if (key in functions and key not in synthetic_initializers) or key in classes or internal in globals_by_module[module] or internal in bindings[module] or internal in module_aliases[module] or source_mentions(internal): fail('CONFLICT','Python initializer name')
            functions[key]=functions[(module,name)];synthetic_initializers.add(key);step['name']=internal
    visiting=set();done=set()
    def visit(module):
        if module in visiting:
            if not cyclic[0]: fail('UNSUPPORTED_FEATURE','Python cyclic import')
            return
        if module in done: return
        visiting.add(module)
        for dep in imports[module]: visit(dep)
        visiting.remove(module);done.add(module)
    for module in trees: visit(module)
    encoded={key:'p_'+hashlib.sha256((key[0]+'\0'+key[1]).encode('utf-8')).hexdigest() for key in functions}
    class_encoded={key:'c_'+hashlib.sha256((key[0]+'\0'+key[1]).encode('utf-8')).hexdigest() for key in classes}
    if len(set(encoded.values()) | set(class_encoded.values()))!=len(encoded)+len(class_encoded): fail('CONFLICT','Python symbol collision')
    entry=(manifest['entryModule'],manifest['entry'])
    if entry not in functions or entry[1].startswith('_') and not (_collection and entry in synthetic_initializers): fail('UNRESOLVED_BINDING','Python public entry')
    global_encoded={(module,name):'g_'+hashlib.sha256((module+'\0'+name).encode('utf-8')).hexdigest() for module,items in globals_by_module.items() for name in items}
    global_bindings={global_encoded[(module,name)]:binding for module,items in globals_by_module.items() for name,binding in items.items()}
    rewritten=[];class_visiting=set();class_done=set()
    def add_class(key):
        if key in class_done: return
        if key in class_visiting: fail('UNSUPPORTED_FEATURE','Python class inheritance cycle')
        class_visiting.add(key);module,name=key;original=classes[key];cls=copy.deepcopy(original);cls.name=class_encoded[key]
        if cls.bases:
            if any(not isinstance(item,ast.Name) for item in cls.bases): fail('UNSUPPORTED_FEATURE','Python base class binding')
            builtin_exceptions={'IndexError','ZeroDivisionError','ValueError','TypeError','OverflowError','KeyError','AssertionError','RuntimeError','LookupError','ArithmeticError','Exception','BaseException'}
            resolved=[]
            for item in cls.bases:
                alias=item.id;base=bindings[module].get(alias,(module,alias))
                if alias in builtin_exceptions:
                    if len(cls.bases)!=1: fail('UNSUPPORTED_FEATURE','Python exception multiple inheritance')
                    resolved.append(item);continue
                if base not in classes: fail('UNRESOLVED_BINDING','Python base class')
                prior=trees[module].body[:trees[module].body.index(original)]
                if base[0]==module:
                    if classes[base] not in prior: fail('UNRESOLVED_BINDING','Python base initialized later')
                elif not any(isinstance(item,ast.ImportFrom) and item.module==base[0] and any((a.asname or a.name)==alias and a.name==base[1] for a in item.names) for item in prior): fail('UNRESOLVED_BINDING','Python base imported later')
                add_class(base);resolved.append(ast.Name(id=class_encoded[base],ctx=ast.Load()))
            cls.bases=resolved
        rewritten.append(cls);class_visiting.remove(key);class_done.add(key)
    for key in sorted(classes): add_class(key)
    for (module,name),original in sorted(functions.items()):
        prior=trees[module].body[:trees[module].body.index(original)]
        for annotation in [a.annotation for a in original.args.args]+[original.returns]:
            if isinstance(annotation,ast.Name):
                alias=annotation.id;key=bindings[module].get(alias,(module,alias))
                if key in classes:
                    if key[0]==module and classes[key] not in prior: fail('UNRESOLVED_BINDING','Python annotation class initialized later')
                    if key[0]!=module and not any(isinstance(item,ast.ImportFrom) and item.module==key[0] and any((a.asname or a.name)==alias and a.name==key[1] for a in item.names) for item in prior): fail('UNRESOLVED_BINDING','Python annotation imported later')
        fn=copy.deepcopy(original);local={a.arg for a in fn.args.args};declared=set()
        for node in ast.walk(fn):
            if isinstance(node,ast.Global): declared.update(node.names)
        if any(name not in globals_by_module[module] for name in declared): fail('UNRESOLVED_BINDING','Python global declaration')
        for node in ast.walk(fn):
            if isinstance(node,ast.Name) and isinstance(node.ctx,ast.Store): local.add(node.id)
            if node is not fn and isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)): fail('UNSUPPORTED_FEATURE','nested Python scope')
        local-=declared
        class Rewrite(ast.NodeTransformer):
            def visit_Global(self,node): return None
            def visit_Name(self,node):
                if node.id in globals_by_module[module] and (node.id not in local or node.id in declared):
                    return ast.copy_location(ast.Name(id=global_encoded[(module,node.id)],ctx=node.ctx),node)
                if isinstance(node.ctx,ast.Load) and node.id not in local:
                    key=bindings[module].get(node.id,(module,node.id))
                    if key in class_encoded: return ast.copy_location(ast.Name(id=class_encoded[key],ctx=ast.Load()),node)
                return node
            def visit_Attribute(self,node):
                if isinstance(node.value,ast.Name) and node.value.id in module_aliases[module] and node.value.id not in local and node.attr in globals_by_module[module_aliases[module][node.value.id]]:
                    if not isinstance(node.ctx,ast.Load): fail('UNSUPPORTED_FEATURE','Python imported global write')
                    return ast.copy_location(ast.Name(id=global_encoded[(module_aliases[module][node.value.id],node.attr)],ctx=ast.Load()),node)
                return self.generic_visit(node)
            def visit_Call(self,node):
                node=self.generic_visit(node)
                if isinstance(node.func,ast.Name) and node.func.id not in local:
                    key=bindings[module].get(node.func.id,(module,node.func.id))
                    if key in encoded or key in class_encoded: node.func=ast.copy_location(ast.Name(id=encoded.get(key,class_encoded.get(key)),ctx=ast.Load()),node.func)
                elif isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name):
                    alias=node.func.value.id
                    if alias in module_aliases[module] and alias not in local:
                        key=(module_aliases[module][alias],node.func.attr)
                        if key not in encoded and key not in class_encoded: fail('UNRESOLVED_BINDING','Python module symbol')
                        node.func=ast.copy_location(ast.Name(id=encoded.get(key,class_encoded.get(key)),ctx=ast.Load()),node.func)
                return node
        fn.name=encoded[(module,name)];rewritten.append(Rewrite().visit(fn))
    combined=ast.fix_missing_locations(ast.Module(body=rewritten,type_ignores=[]));metadata={}
    program=import_python(ast.unparse(combined),entry_name=encoded[entry],program_id=program_id,symbol_metadata=metadata,global_bindings=global_bindings,integer_profile=integer_profile,float_profile=float_profile,project_handles=manifest.get('projectHandles',False),nominal_namespace=hashlib.sha256(canonical(records)).hexdigest())
    program['entryName']=entry[0]+'.'+entry[1];validate(program)
    symbols={module+'.'+name:{'id':metadata[encoded[(module,name)]],'source':paths[module],'public':not name.startswith('_')} for module,name in sorted(functions)}
    graph={module:sorted(items) for module,items in sorted(imports.items())}
    state_manifest={'format':'0.1','globals':[{'name':binding['name'],'type':({'kind':'unicode','nullable':False} if binding['kind']=='unicode' else {'kind':binding['kind']})} for _,binding in sorted(global_bindings.items(),key=lambda x:x[1]['name'])]}
    return {'program':program,'imports':graph,'symbols':symbols,'stateManifest':state_manifest,'initialValues':initial_values,'initializers':runtime_steps,'sourceManifestHash':hashlib.sha256(canonical(manifest)).hexdigest(),'status':'unverified'}


def import_python_graph_collection(manifest,sources,entries):
    """Import selected public functions from the same closed source graph."""
    from .multi_project_v02 import validate_collection, _revision
    if not isinstance(entries,list) or not 1<=len(entries)<=1000: fail('INVALID_FORMAT','Python public entries')
    modules={};graph=None;state_manifest=None;initial_values=None;runtime_steps=None
    if manifest.get('runtimeInitialization',False) and any(not isinstance(entry,dict) or entry.get('module')!=manifest.get('entryModule') for entry in entries): fail('UNSUPPORTED_FEATURE','Python runtime initializers require root public entries')
    pending=list(entries);seen=set();index=0
    while index<len(pending):
        entry=pending[index];index+=1
        if not isinstance(entry,dict) or set(entry)!={'module','name'} or not isinstance(entry['module'],str) or not isinstance(entry['name'],str): fail('INVALID_FORMAT','Python public entry')
        key=(entry['module'],entry['name'])
        if key in seen: continue
        seen.add(key)
        selected=copy.deepcopy(manifest);selected['entryModule']=entry['module'];selected['entry']=entry['name']
        if manifest.get('runtimeInitialization',False): selected['runtimeRoot']=manifest.get('runtimeRoot',manifest['entryModule'])
        result=import_python_graph(selected,sources,_collection=True)
        if runtime_steps is None:
            runtime_steps=result['initializers'];pending.extend(runtime_steps)
        elif runtime_steps!=result['initializers']: fail('CONFLICT','Python runtime initialization changed')
        if graph is not None and result['imports']!=graph: fail('CONFLICT','Python source graph changed')
        graph=result['imports'];module=entry['module']
        if state_manifest is not None and (state_manifest!=result['stateManifest'] or initial_values!=result['initialValues']): fail('CONFLICT','Python source initialization changed')
        state_manifest=result['stateManifest'];initial_values=result['initialValues']
        record=modules.setdefault(module,{'name':module,'exports':[],'dependencies':[],'effects':[],'sourceImports':graph[module]})
        record['exports'].append({'name':entry['name'],'sourceManifestHash':result['sourceManifestHash'],'sourceManifest':selected,'symbols':result['symbols'],'program':result['program']})
    for record in modules.values(): record['exports'].sort(key=lambda x:x['name'])
    stored=[]
    for declaration in state_manifest['globals']:
        value=initial_values[declaration['name']];kind=declaration['type']['kind']
        stored.append({'name':declaration['name'],'type':declaration['type'],'initial':list(value.points) if kind=='unicode' else format(value.bits,'016x') if kind=='f64' else str(value) if kind in ('i32','bigint') else value})
    collection={'format':'0.1','revision':_revision(),'modules':[modules[k] for k in sorted(modules)],'state':{'format':'0.1','globals':stored}}
    if runtime_steps: collection['initializers']=runtime_steps
    return {'collection':validate_collection(collection,allow_initializers=True),'imports':graph,'stateManifest':state_manifest,'initialValues':initial_values,'status':'unverified'}
