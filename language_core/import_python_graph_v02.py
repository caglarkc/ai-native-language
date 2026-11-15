"""Closed-world, function-only Python Unicode source module graph importer.

Imports bind supplied modules statically; module execution, mutable globals,
relative/wildcard imports, decorators and dynamic import behavior are rejected.
"""
import ast
import copy
import hashlib
from .codec import canonical, fail
from .schema_v02 import validate
from .import_python_str_v02 import import_python


def import_python_graph(manifest,sources,*,program_id=None):
    if not isinstance(manifest,dict) or set(manifest)!={'format','entryModule','entry','sources'} or manifest['format']!='0.1': fail('INVALID_FORMAT','Python graph manifest')
    if not isinstance(manifest['entryModule'],str) or not isinstance(manifest['entry'],str): fail('INVALID_FORMAT','Python graph entry')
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
    functions={};imports={};bindings={};module_aliases={}
    for module,tree in trees.items():
        imports[module]=set();bindings[module]={};module_aliases[module]={};local=set()
        for node in tree.body:
            if isinstance(node,ast.FunctionDef):
                if node.name in local: fail('CONFLICT','duplicate Python function')
                local.add(node.name);functions[(module,node.name)]=node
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
        if local & (set(bindings[module])|set(module_aliases[module])): fail('CONFLICT','Python module binding shadow')
    for module,items in bindings.items():
        for target in items.values():
            if target not in functions: fail('UNRESOLVED_BINDING','Python imported function')
    visiting=set();done=set()
    def visit(module):
        if module in visiting: fail('UNSUPPORTED_FEATURE','Python cyclic import')
        if module in done: return
        visiting.add(module)
        for dep in imports[module]: visit(dep)
        visiting.remove(module);done.add(module)
    for module in trees: visit(module)
    encoded={key:'p_'+hashlib.sha256((key[0]+'\0'+key[1]).encode('utf-8')).hexdigest() for key in functions}
    if len(set(encoded.values()))!=len(encoded): fail('CONFLICT','Python symbol collision')
    entry=(manifest['entryModule'],manifest['entry'])
    if entry not in functions or entry[1].startswith('_'): fail('UNRESOLVED_BINDING','Python public entry')
    rewritten=[]
    for (module,name),original in sorted(functions.items()):
        fn=copy.deepcopy(original);local={a.arg for a in fn.args.args}
        for node in ast.walk(fn):
            if isinstance(node,ast.Name) and isinstance(node.ctx,ast.Store): local.add(node.id)
            if node is not fn and isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)): fail('UNSUPPORTED_FEATURE','nested Python scope')
        class Rewrite(ast.NodeTransformer):
            def visit_Call(self,node):
                node=self.generic_visit(node)
                if isinstance(node.func,ast.Name) and node.func.id not in local:
                    key=bindings[module].get(node.func.id,(module,node.func.id))
                    if key in encoded: node.func=ast.copy_location(ast.Name(id=encoded[key],ctx=ast.Load()),node.func)
                elif isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name):
                    alias=node.func.value.id
                    if alias in module_aliases[module] and alias not in local:
                        key=(module_aliases[module][alias],node.func.attr)
                        if key not in encoded: fail('UNRESOLVED_BINDING','Python module function')
                        node.func=ast.copy_location(ast.Name(id=encoded[key],ctx=ast.Load()),node.func)
                return node
        fn.name=encoded[(module,name)];rewritten.append(Rewrite().visit(fn))
    combined=ast.fix_missing_locations(ast.Module(body=rewritten,type_ignores=[]));metadata={}
    program=import_python(ast.unparse(combined),entry_name=encoded[entry],program_id=program_id,symbol_metadata=metadata)
    program['entryName']=entry[0]+'.'+entry[1];validate(program)
    symbols={module+'.'+name:{'id':metadata[encoded[(module,name)]],'source':paths[module],'public':not name.startswith('_')} for module,name in sorted(functions)}
    graph={module:sorted(items) for module,items in sorted(imports.items())}
    return {'program':program,'imports':graph,'symbols':symbols,'sourceManifestHash':hashlib.sha256(canonical(manifest)).hexdigest(),'status':'unverified'}


def import_python_graph_collection(manifest,sources,entries):
    """Import selected public functions from the same closed source graph."""
    from .multi_project_v02 import validate_collection, _revision
    if not isinstance(entries,list) or not 1<=len(entries)<=1000: fail('INVALID_FORMAT','Python public entries')
    modules={};graph=None
    for entry in entries:
        if not isinstance(entry,dict) or set(entry)!={'module','name'} or not isinstance(entry['module'],str) or not isinstance(entry['name'],str): fail('INVALID_FORMAT','Python public entry')
        selected=copy.deepcopy(manifest);selected['entryModule']=entry['module'];selected['entry']=entry['name']
        result=import_python_graph(selected,sources)
        if graph is not None and result['imports']!=graph: fail('CONFLICT','Python source graph changed')
        graph=result['imports'];module=entry['module']
        record=modules.setdefault(module,{'name':module,'exports':[],'dependencies':[],'effects':[],'sourceImports':graph[module]})
        record['exports'].append({'name':entry['name'],'sourceManifestHash':result['sourceManifestHash'],'sourceManifest':selected,'symbols':result['symbols'],'program':result['program']})
    for record in modules.values(): record['exports'].sort(key=lambda x:x['name'])
    return {'collection':validate_collection({'format':'0.1','revision':_revision(),'modules':[modules[k] for k in sorted(modules)]}),'imports':graph,'status':'unverified'}
