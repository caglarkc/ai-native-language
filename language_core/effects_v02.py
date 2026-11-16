"""Explicit host adapter contracts for experimental P/0.2 effect calls.

The supplied callable is trusted host code: the artifact hash verifies supplied
bytes, not the callable's implementation or determinism. No adapter is loaded
or executed automatically.
"""
import hashlib
from .codec import fail
from .schema_v02 import materialize, _type
from .runtime_v02 import evaluate


def run_with_effects(program,manifest,artifacts,adapters,permissions,*,arguments=None,max_steps=100000,max_objects=10000,return_heap=False,max_bigint_digits=4096):
    if not isinstance(manifest,dict) or set(manifest)!={'format','effects'} or manifest['format']!='0.1' or not isinstance(manifest['effects'],list): fail('INVALID_FORMAT','effect manifest')
    if not isinstance(artifacts,dict) or not isinstance(adapters,dict) or not isinstance(permissions,(set,frozenset)): fail('INVALID_FORMAT','effect bindings')
    contracts={}
    for item in manifest['effects']:
        if not isinstance(item,dict) or set(item)!={'symbol','params','returns','artifactSha256','permission'}: fail('INVALID_FORMAT','effect contract')
        symbol=item['symbol'];permission=item['permission'];digest=item['artifactSha256']
        if not isinstance(symbol,str) or not symbol or len(symbol.encode('utf-8'))>4096 or not isinstance(permission,str) or not permission or len(permission.encode('utf-8'))>4096: fail('INVALID_FORMAT','effect identity')
        if symbol in contracts: fail('CONFLICT','duplicate effect symbol')
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest): fail('INVALID_FORMAT','adapter digest')
        if not isinstance(item['params'],list) or len(item['params'])>64: fail('INVALID_FORMAT','effect parameters')
        params=[_type(t) for t in item['params']];returns=_type(item['returns'])
        if any(t.kind not in ('bool','i32','i64','bytes') for t in params+[returns]): fail('UNSUPPORTED_FEATURE','effect contract type')
        if permission not in permissions: fail('UNSUPPORTED_FEATURE','effect permission denied')
        raw=artifacts.get(symbol);callback=adapters.get(symbol)
        if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=digest: fail('INTEGRITY_FAILURE','adapter artifact hash')
        if not callable(callback): fail('UNRESOLVED_BINDING','effect adapter')
        contracts[symbol]=(params,returns,callback)
    classes,instructions=materialize(program);stack=[instructions];handlers={};used=set()
    while stack:
        node=stack.pop()
        if isinstance(node,dict):
            if node.get('op')=='effectCall':
                symbol=node['symbol']
                if symbol not in contracts: fail('UNRESOLVED_BINDING','effect symbol')
                params,returns,callback=contracts[symbol]
                if node['params']!=params or node['type']!=returns: fail('INCOMPATIBLE_BUNDLE','effect signature')
                handlers[node['id']]=callback;used.add(symbol)
            stack.extend(node.values())
        elif isinstance(node,list): stack.extend(node)
    if used!=set(contracts) or set(adapters)!=used or set(artifacts)!=used: fail('INVALID_FORMAT','unused or extra effect binding')
    return evaluate(classes,instructions,arguments=arguments,max_steps=max_steps,max_objects=max_objects,return_heap=return_heap,effect_handlers=handlers,max_bigint_digits=max_bigint_digits)

def validate_effect_manifest(program,manifest):
    """Check the declared symbols and P call signatures without executing code."""
    if not isinstance(manifest,dict) or set(manifest)!={'format','effects'} or manifest['format']!='0.1' or not isinstance(manifest['effects'],list): fail('INVALID_FORMAT','effect manifest')
    contracts={}
    for item in manifest['effects']:
        if not isinstance(item,dict) or set(item)!={'symbol','params','returns','artifactSha256','permission'}: fail('INVALID_FORMAT','effect contract')
        symbol=item['symbol'];permission=item['permission'];digest=item['artifactSha256']
        if not isinstance(symbol,str) or not symbol or not isinstance(permission,str) or not permission or len(symbol.encode('utf-8'))>4096 or len(permission.encode('utf-8'))>4096: fail('INVALID_FORMAT','effect identity')
        if symbol in contracts: fail('CONFLICT','duplicate effect symbol')
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest): fail('INVALID_FORMAT','adapter digest')
        if not isinstance(item['params'],list) or len(item['params'])>64: fail('INVALID_FORMAT','effect parameters')
        params=[_type(t) for t in item['params']];returns=_type(item['returns'])
        if any(t.kind not in ('bool','i32','i64','bytes') for t in params+[returns]): fail('UNSUPPORTED_FEATURE','effect contract type')
        contracts[symbol]=(params,returns)
    _,instructions=materialize(program);stack=[instructions];used=set()
    while stack:
        node=stack.pop()
        if isinstance(node,dict):
            if node.get('op')=='effectCall':
                symbol=node['symbol']
                if symbol not in contracts: fail('UNRESOLVED_BINDING','effect symbol')
                if (node['params'],node['type'])!=contracts[symbol]: fail('INCOMPATIBLE_BUNDLE','effect signature')
                used.add(symbol)
            stack.extend(node.values())
        elif isinstance(node,list): stack.extend(node)
    if used!=set(contracts): fail('INVALID_FORMAT','unused effect contract')
    return program

def bind_effects(manifest,artifacts,adapters,permissions):
    """Bind trusted callbacks only after exact permission and byte checks."""
    if not isinstance(artifacts,dict) or not isinstance(adapters,dict) or not isinstance(permissions,(set,frozenset)): fail('INVALID_FORMAT','effect bindings')
    names={item['symbol'] for item in manifest['effects']}
    if set(artifacts)!=names or set(adapters)!=names: fail('INVALID_FORMAT','unused or extra effect binding')
    for item in manifest['effects']:
        symbol=item['symbol']
        if item['permission'] not in permissions: fail('UNSUPPORTED_FEATURE','effect permission denied')
        if not isinstance(artifacts[symbol],bytes) or hashlib.sha256(artifacts[symbol]).hexdigest()!=item['artifactSha256']: fail('INTEGRITY_FAILURE','adapter artifact hash')
        if not callable(adapters[symbol]): fail('UNRESOLVED_BINDING','effect adapter')
    # The artifact hash and permission authorize a callable, but do not ensure
    # that its Python return value satisfies the P signature.  Check both ends
    # of every call, including callbacks invoked later through a shared heap.
    from .values_v02 import Heap
    checker=Heap()
    wrapped={}
    for item in manifest['effects']:
        symbol=item['symbol'];callback=adapters[symbol]
        params=tuple(_type(t) for t in item['params']);returns=_type(item['returns'])
        def checked(*args,_callback=callback,_params=params,_returns=returns):
            if len(args)!=len(_params): fail('INVALID_PROGRAM','effect argument count')
            for typ,value in zip(_params,args): checker._check(typ,value)
            value=_callback(*args)
            checker._check(_returns,value)
            return value
        wrapped[symbol]=checked
    return wrapped


def project_effect_manifests(collection):
    """Resolve hashed entry provenance to exact, compatible effect contracts.

    Callers must validate the collection first, including sourceManifestHash.
    Explicit effectManifest permits non-Java source profiles to carry the same
    contract; when Java build provenance is also present, both must agree.
    """
    from .java_build_v02 import effect_manifest_from_build
    entries={}; contracts={}
    for module in collection['modules']:
        for entry in module['exports']:
            source=entry.get('sourceManifest',{})
            if not isinstance(source,dict): fail('INVALID_FORMAT','effect source provenance')
            declared=source.get('effectManifest')
            build=source.get('build')
            derived=effect_manifest_from_build(build,entry['program']) if build is not None else None
            if declared is not None:
                validate_effect_manifest(entry['program'],declared)
                if derived is not None and declared!=derived: fail('INCOMPATIBLE_BUNDLE','effect provenance conflict')
            selected=declared if declared is not None else derived
            if selected is None:
                validate_effect_manifest(entry['program'],{'format':'0.1','effects':[]})
                continue
            for item in selected['effects']:
                previous=contracts.get(item['symbol'])
                if previous is not None and previous!=item: fail('INCOMPATIBLE_BUNDLE','project effect conflict')
                contracts[item['symbol']]=item
            if selected['effects']: entries[module['name']+'::'+entry['name']]=selected
    return entries, {'format':'0.1','effects':[contracts[name] for name in sorted(contracts)]}
