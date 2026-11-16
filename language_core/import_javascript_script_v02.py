"""Closed JavaScript script importer with realm-backed top-level var bindings.

The host must configure a realm before project initializers.  The accepted
profile has function declarations and var declarations with literal initializers;
function globals are static entry points and their object properties are not
modeled.  Other top-level statements and dynamic initialization are rejected.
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
    functions=[];declarations=[];names=set();strict=False;directive=True
    for item in tree.get('body',[]):
        if directive and item.get('type')=='ExpressionStatement' and isinstance(item.get('directive'),str):
            strict |= item['directive']=='use strict';continue
        directive=False
        if item.get('type')=='FunctionDeclaration':
            if item.get('async') or item.get('generator') or not isinstance(item.get('id'),dict): fail('UNSUPPORTED_FEATURE','JavaScript script function')
            functions.append(item);continue
        if item.get('type')!='VariableDeclaration' or item.get('kind')!='var': fail('UNSUPPORTED_FEATURE','JavaScript script top-level statement')
        for decl in item.get('declarations',[]):
            target=decl.get('id',{});name=target.get('name')
            if target.get('type')!='Identifier' or not isinstance(name,str) or name in ('globalThis','undefined','Object','Symbol','Reflect'):
                fail('UNSUPPORTED_FEATURE','JavaScript script global name')
            names.add(name);declarations.append((name,decl.get('init')))
    fn_names=[x['id']['name'] for x in functions]
    if not functions or len(fn_names)!=len(set(fn_names)) or names.intersection(fn_names) or set(signatures)!=set(fn_names) or not set(entries)<=set(fn_names): fail('INVALID_FORMAT','JavaScript script functions and signatures')
    # Dynamic observation of function declaration properties is outside this profile.
    pending=list(functions)
    while pending:
        x=pending.pop()
        if isinstance(x,dict):
            if x.get('type')=='MemberExpression' and x.get('object',{}).get('type')=='Identifier' and x['object'].get('name')=='globalThis':
                prop=x.get('property',{});name=prop.get('name') if not x.get('computed') else prop.get('value') if prop.get('type')=='Literal' else None
                if not isinstance(name,str) or name not in names: fail('UNSUPPORTED_FEATURE','JavaScript script global observation')
                pending.extend(value for key,value in x.items() if key!='object');continue
            if x.get('type')=='Identifier' and x.get('name')=='globalThis': fail('UNSUPPORTED_FEATURE','JavaScript script global object escape')
            pending.extend(x.values())
        elif isinstance(x,list): pending.extend(x)
    bindings={name:{'kind':'dynamic','mutable':True,'scriptProperty':name} for name in names}
    source_tree={'type':'Program','sourceType':'module' if strict else 'script','body':functions}
    seed=hashlib.sha256(canonical({'source':hashlib.sha256(raw).hexdigest(),'signatures':signatures,'profile':'javascript-script-vars-0.1'})).digest()
    source_hash=hashlib.sha256(canonical({'source':hashlib.sha256(raw).hexdigest(),'signatures':signatures,'profile':'javascript-script-vars-0.1'})).hexdigest()
    exports=[]
    for name in sorted(entries):
        signature=copy.deepcopy(signatures[name]);signature['helpers']={k:copy.deepcopy(v) for k,v in signatures.items() if k!=name}
        program=import_javascript('',signature=signature,entry_name=name,_tree=copy.deepcopy(source_tree),global_bindings=bindings,_identity_seed=seed)
        exports.append({'name':name,'sourceManifestHash':source_hash,'program':program})
    initializers=[]
    if names:
        init_name='__p_script_var_initialize'
        if init_name in signatures: fail('CONFLICT','JavaScript initializer name')
        init=import_javascript('function __p_script_var_initialize() { return true; }',signature={'params':[],'returns':'bool'})
        used=set()
        def ident():
            while True:
                v=secrets.token_hex(16)
                if v!='0'*32 and v not in used: used.add(v);return v
        def units(value):
            data=value.encode('utf-16-le','surrogatepass');return [data[i] | data[i+1]<<8 for i in range(0,len(data),2)]
        body=[];obj=ident();receiver=ident();body.extend([{'op':'jsGlobalObject','id':obj},{'op':'dynamicBox','id':receiver,'value':obj}]);keys={}
        for name in sorted(names):
            key=ident();present=ident();missing=ident();undefined=ident();keys[name]=key
            body.extend([{'op':'text','id':key,'units':units(name)},{'op':'jsObjectHasOwn','id':present,'object':obj,'key':key},{'op':'not','id':missing,'value':present},{'op':'if','condition':missing,'then':[{'op':'jsUndefined','id':undefined},{'op':'jsObjectDefineDataDescriptor','object':obj,'key':key,'value':undefined,'writable':True,'enumerable':True,'configurable':False}],'else':[]}])
        for name,node in declarations:
            if node is None: continue
            value=ident();kind=node.get('type')
            if kind=='Literal' and node.get('bigint') is not None: fail('UNSUPPORTED_FEATURE','JavaScript script BigInt initializer')
            if kind=='Literal' and node.get('value') is None and node.get('raw')=='null': body.append({'op':'jsNull','id':value})
            elif kind=='Identifier' and node.get('name')=='undefined' and 'undefined' not in names: body.append({'op':'jsUndefined','id':value})
            else:
                raw_value=node.get('value') if kind=='Literal' else None
                if kind=='UnaryExpression' and node.get('operator')=='-' and node.get('argument',{}).get('type')=='Literal':
                    raw_value=node['argument'].get('value');raw_value=-raw_value if type(raw_value) is int and raw_value!=0 else None
                if type(raw_value) is bool: body.append({'op':'const','id':value,'type':{'kind':'bool'},'value':raw_value})
                elif type(raw_value) is int and -(1<<31)<=raw_value<(1<<31): body.append({'op':'const','id':value,'type':{'kind':'i32'},'value':str(raw_value)})
                elif isinstance(raw_value,str) and kind=='Literal': body.append({'op':'text','id':value,'units':units(raw_value)})
                else: fail('UNSUPPORTED_FEATURE','JavaScript script var initializer')
                boxed=ident();body.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed
            applied=ident();body.append({'op':'jsObjectSetReceiver','id':applied,'object':obj,'key':keys[name],'value':value,'receiver':receiver})
            if strict:
                failed=ident();body.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
        function=next(x for x in init['instructions'] if x['op']=='function');function['body']=body+function['body'];validate(init)
        exports.append({'name':init_name,'sourceManifestHash':source_hash,'program':init});initializers=[{'module':'script','name':init_name}]
    collection={'format':'0.1','revision':secrets.token_hex(16),'modules':[{'name':'script','exports':sorted(exports,key=lambda x:x['name']),'dependencies':[],'effects':[]}],'state':{'format':'0.1','globals':[]}}
    if initializers: collection['initializers']=initializers
    return {'collection':validate_collection(collection,allow_initializers=True),'status':'unverified','profile':'javascript-script-vars-0.1'}
