"""Closed-world, explicit P/0.2 function linker (experimental).

Bindings replace calls to caller-local stub functions with target functions.
The link is static; linked calls use the same P heap. It is not a module
loader or foreign-effect ABI.
"""
import copy
from .codec import fail
from .multi_project_v02 import validate_collection, _revision
from .schema_v02 import validate

_PURE={'input','function','const','bytes','bytesConcat','bytesLength','bytesToUnicode','i32ToI64','i64ToI32','text','unicode','unicodeConcat','unicodeLength','unicodeAt','unicodeEquals','textEquals','textOrElse','concat','length','charAt','codePointLength','codePointAt','not','add','sub','mul','div','eq','lt','f64','i32ToF64','f64RoundF32','f64Neg','f64Add','f64Sub','f64Mul','f64Div','f64DivIEEE','f64Eq','f64Lt','f64Le','f64Gt','f64Ge','globalLoad','globalStore','effectCall','call','callUnit','return','returnUnit','if','cfg','cfgUnit','alloc','load','store','arrayNew','arrayLength','arrayLoad','arrayStore'}


# These nodes retain their local IDs and are validated again after linking.
_PURE.update({'floorDiv','mod','i32ToBigint','bigintToIndex','unicodeAtBig',
              'dynamicBox','dynamicIs','dynamicUnbox','dynamicRefIs','dynamicRefUnbox',
              'dictNew','dictKeyAt','dictLength','dictGet','dictSet','dictDelete','dictContains',
              'arrayAppend','arrayPop','loop','try','throw','throwValue','exceptionNew',
              'exceptionMessage','exceptionIs','cfgJump','stateScope','stateGet','stateSet','virtualCall'})

def _functions(program):
    return {x['id']:x for x in program['instructions'] if x['op']=='function'}

def _walk(value):
    stack=[value]
    while stack:
        x=stack.pop()
        if isinstance(x,dict):
            if 'op' in x:
                if x['op'] not in _PURE: fail('UNSUPPORTED_FEATURE','linker operation subset')
                yield x
            stack.extend(x.values())
        elif isinstance(x,list): stack.extend(x)

def _signature(fn):
    return ([p['type'] for p in fn['params']],fn['returns'])

def link_collection(collection,bindings):
    """Return a linked snapshot and its explicit bindings, preserving source origins.

    Bindings are `{fromModule,fromEntry,stub,toModule,toEntry,symbol}`. Each
    ID names a function, or `@entry` selects the target public wrapper. Every
    stub call is replaced;
    signatures must agree. Input snapshots remain unchanged.
    """
    validate_collection(collection)
    if not isinstance(bindings,list) or not bindings or len(bindings)>1000: fail('INVALID_FORMAT','link bindings')
    entries={(m['name'],e['name']):e for m in collection['modules'] for e in m['exports']}
    funcs={};seen=set();classes={}
    for key,entry in entries.items():
        p=entry['program']
        for cls in p['classes']:
            if cls['id'] in classes and classes[cls['id']]!=cls: fail('INCOMPATIBLE_BUNDLE','class definition conflict')
            classes[cls['id']]=copy.deepcopy(cls)
        for _ in _walk(p['instructions']): pass
        funcs[key]=_functions(p)
        for fid in funcs[key]:
            if fid in seen: fail('CONFLICT','function identities collide across modules')
            seen.add(fid)
    replacements={};records=[]
    for b in bindings:
        if not isinstance(b,dict) or set(b)!={'fromModule','fromEntry','stub','toModule','toEntry','symbol'}: fail('INVALID_FORMAT','link binding fields')
        src=(b['fromModule'],b['fromEntry']);dst=(b['toModule'],b['toEntry'])
        try:
            symbol=b['symbol']
            if symbol=='@entry':
                roots=[op['callee'] for op in entries[dst]['program']['instructions'] if op.get('op')=='call']
                if len(roots)!=1: fail('UNRESOLVED_BINDING','ambiguous public entry wrapper')
                symbol=roots[0]
            stub_id=b['stub']
            if isinstance(stub_id,str) and stub_id.startswith('@name:'):
                stub_id=entries[src]['symbols'][stub_id[6:]]['id']
            stub=funcs[src][stub_id];target=funcs[dst][symbol]
        except (KeyError,TypeError): fail('UNRESOLVED_BINDING','link function')
        if src==dst or _signature(stub)!=_signature(target): fail('INCOMPATIBLE_BUNDLE','link function signature')
        if not any(op['op'] in ('call','callUnit') and op['callee']==stub_id or op['op']=='virtualCall' and stub_id in op['candidates'].values() for op in _walk(entries[src]['program']['instructions'])): fail('UNRESOLVED_BINDING','stub has no calls')
        if stub_id in replacements: fail('CONFLICT','duplicate link stub')
        replacements[stub_id]=symbol;records.append(copy.deepcopy(b))
    if any(v in replacements for v in replacements.values()): fail('UNSUPPORTED_FEATURE','link to another stub')
    all_functions=[]
    for key in sorted(funcs):
        for fid in sorted(funcs[key]):
            if fid not in replacements: all_functions.append(copy.deepcopy(funcs[key][fid]))
    for fn in all_functions:
        for op in _walk(fn):
            if op['op'] in ('call','callUnit') and op['callee'] in replacements: op['callee']=replacements[op['callee']]
            if op['op']=='virtualCall': op['candidates']={nominal:replacements.get(callee,callee) for nominal,callee in op['candidates'].items()}
    linked=copy.deepcopy(collection)
    for module in linked['modules']:
        for entry in module['exports']:
            if 'symbols' in entry: entry['symbols']={name:meta for name,meta in entry['symbols'].items() if meta['id'] not in replacements}
            program=entry['program'];root=[op for op in program['instructions'] if op['op']!='function']
            for op in _walk(root):
                if op['op'] in ('call','callUnit') and op['callee'] in replacements: op['callee']=replacements[op['callee']]
                if op['op']=='virtualCall': op['candidates']={nominal:replacements.get(callee,callee) for nominal,callee in op['candidates'].items()}
            program['classes']=[copy.deepcopy(classes[k]) for k in sorted(classes)];program['instructions']=copy.deepcopy(all_functions)+root;program['revision']=_revision();validate(program)
    linked['revision']=_revision();validate_collection(linked)
    return {'collection':linked,'bindings':records,'status':'unverified'}

_GRAPH_MAGIC=b'AIGRPH02\n'

def encode_link_graph(collection,bindings):
    """Persist unlinked source programs and explicit edges, validating first."""
    import hashlib
    from .codec import canonical
    link_collection(collection,bindings)
    raw=canonical({'format':'0.1','collection':collection,'bindings':bindings})
    if len(raw)>128*1024*1024: fail('RESOURCE_LIMIT','link graph size')
    return _GRAPH_MAGIC+hashlib.sha256(raw).digest()+raw

def decode_link_graph(data):
    import hashlib
    from .codec import canonical,parse
    if not isinstance(data,bytes) or len(data)<len(_GRAPH_MAGIC)+32 or not data.startswith(_GRAPH_MAGIC): fail('INVALID_FORMAT','link graph header')
    checksum=data[len(_GRAPH_MAGIC):len(_GRAPH_MAGIC)+32];raw=data[len(_GRAPH_MAGIC)+32:]
    if hashlib.sha256(raw).digest()!=checksum: fail('INTEGRITY_FAILURE','link graph hash')
    graph=parse(raw)
    if canonical(graph)!=raw or not isinstance(graph,dict) or set(graph)!={'format','collection','bindings'} or graph['format']!='0.1': fail('INVALID_FORMAT','link graph fields')
    link_collection(graph['collection'],graph['bindings'])
    return graph

class LinkedProject:
    """Process-local revision edits, with link validation before accepting edits."""
    def __init__(self,collection,bindings):
        from .multi_project_v02 import MultiProject
        link_collection(collection,bindings)
        self._project=MultiProject(collection);self._bindings=copy.deepcopy(bindings)
    def snapshot(self): return self._project.snapshot()
    def apply(self,module,name,txid,expected_collection,expected_program,edits):
        from .multi_project_v02 import MultiProject
        candidate=MultiProject(self.snapshot())
        candidate.apply(module,name,txid,expected_collection,expected_program,edits)
        link_collection(candidate.snapshot(),self._bindings)
        return self._project.apply(module,name,txid,expected_collection,expected_program,edits)
    def emit(self,module,name,target,*,expected_collection,effect_manifest=None,global_manifest=None):
        from .targets_v02 import emit_source
        snapshot=self.snapshot()
        if snapshot['revision']!=expected_collection: fail('STALE_REVISION','collection revision changed')
        linked=link_collection(snapshot,self._bindings)['collection']
        for m in linked['modules']:
            if m['name']==module:
                for e in m['exports']:
                    if e['name']==name:
                        if effect_manifest is None and global_manifest is None: return emit_source(e['program'],target)
                        if target=='python':
                            from .emit_python_v02 import emit_python
                            return emit_python(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='javascript':
                            from .emit_javascript_v02 import emit_javascript
                            return emit_javascript(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='typescript':
                            from .emit_typescript_v02 import emit_typescript
                            return emit_typescript(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='go':
                            from .emit_go_v02 import emit_go
                            return emit_go(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='java':
                            from .emit_java_v02 import emit_java
                            return emit_java(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='ruby':
                            from .emit_ruby_v02 import emit_ruby
                            return emit_ruby(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='dart':
                            from .emit_dart_v02 import emit_dart
                            return emit_dart(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='swift':
                            from .emit_swift_v02 import emit_swift
                            return emit_swift(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='c':
                            from .emit_c_v02 import emit_c
                            return emit_c(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='cpp':
                            from .emit_c_v02 import emit_cpp
                            return emit_cpp(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='amd64-sysv':
                            from .emit_amd64_v02 import emit_amd64
                            return emit_amd64(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='csharp':
                            from .emit_csharp_v02 import emit_csharp
                            return emit_csharp(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='kotlin':
                            from .emit_kotlin_v02 import emit_kotlin
                            return emit_kotlin(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='rust':
                            from .emit_rust_v02 import emit_rust
                            return emit_rust(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='php':
                            from .emit_php_v02 import emit_php
                            return emit_php(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='lua':
                            from .emit_lua_v02 import emit_lua
                            return emit_lua(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if target=='r':
                            from .emit_r_v02 import emit_r
                            return emit_r(e['program'],effect_manifest=effect_manifest,global_manifest=global_manifest)
                        if global_manifest is not None: fail('UNSUPPORTED_FEATURE','global target unavailable')
                        if target=='lua':
                            from .emit_lua_v02 import emit_lua
                            return emit_lua(e['program'],effect_manifest=effect_manifest)
                        if target=='amd64-sysv':
                            from .emit_amd64_v02 import emit_amd64
                            return emit_amd64(e['program'],effect_manifest=effect_manifest)
                        if target=='c':
                            from .emit_c_v02 import emit_c
                            return emit_c(e['program'],effect_manifest=effect_manifest)
                        if target=='cpp':
                            from .emit_c_v02 import emit_cpp
                            return emit_cpp(e['program'],effect_manifest=effect_manifest)
                        if target=='rust':
                            from .emit_rust_v02 import emit_rust
                            return emit_rust(e['program'],effect_manifest=effect_manifest)
                        if target=='r':
                            from .emit_r_v02 import emit_r
                            return emit_r(e['program'],effect_manifest=effect_manifest)
                        if target=='dart':
                            from .emit_dart_v02 import emit_dart
                            return emit_dart(e['program'],effect_manifest=effect_manifest)
                        if target=='swift':
                            from .emit_swift_v02 import emit_swift
                            return emit_swift(e['program'],effect_manifest=effect_manifest)
                        if target=='kotlin':
                            from .emit_kotlin_v02 import emit_kotlin
                            return emit_kotlin(e['program'],effect_manifest=effect_manifest)
                        if target=='csharp':
                            from .emit_csharp_v02 import emit_csharp
                            return emit_csharp(e['program'],effect_manifest=effect_manifest)
                        if target=='php':
                            from .emit_php_v02 import emit_php
                            return emit_php(e['program'],effect_manifest=effect_manifest)
                        if target=='ruby':
                            from .emit_ruby_v02 import emit_ruby
                            return emit_ruby(e['program'],effect_manifest=effect_manifest)
                        if target=='go':
                            from .emit_go_v02 import emit_go
                            return emit_go(e['program'],effect_manifest=effect_manifest)
                        if target=='java':
                            from .emit_java_v02 import emit_java
                            return emit_java(e['program'],effect_manifest=effect_manifest)
                        if target=='javascript':
                            from .emit_javascript_v02 import emit_javascript
                            return emit_javascript(e['program'],effect_manifest=effect_manifest)
                        if target=='typescript':
                            from .emit_typescript_v02 import emit_typescript
                            return emit_typescript(e['program'],effect_manifest=effect_manifest)
                        fail('UNSUPPORTED_FEATURE','effect target unavailable')
        fail('UNRESOLVED_BINDING','public entry')
    def package(self,*,expected_collection):
        snapshot=self.snapshot()
        if snapshot['revision']!=expected_collection: fail('STALE_REVISION','collection revision changed')
        return encode_link_graph(snapshot,self._bindings)
