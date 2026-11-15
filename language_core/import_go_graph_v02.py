"""Closed Go source package graph extraction with go/parser + go/types.

Only supplied packages and the existing scalar subset are accepted. No build
configuration, standard library, external dependencies or code execution is used.
"""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path, PurePosixPath
from .codec import canonical, fail
from .lower_scalar_v02 import lower_scalar


def verify_go_graph_sources(manifest,sources):
    if not isinstance(manifest,dict) or not isinstance(manifest.get('sources'),list) or not isinstance(sources,dict): fail('INVALID_FORMAT','Go graph sources')
    names=[]
    for record in manifest['sources']:
        if not isinstance(record,dict) or set(record)!={'path','package','sha256'}: fail('INVALID_FORMAT','Go graph source')
        path=record['path'];raw=sources.get(path)
        if not isinstance(path,str) or not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=record['sha256']: fail('INTEGRITY_FAILURE','Go source artifact')
        names.append(path)
    if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','Go graph source set')
    return True

def import_go_graph(manifest,sources,*,program_id=None,go=None,timeout=30):
    if not isinstance(manifest,dict) or set(manifest)!={'format','entryPackage','entry','byteStrings','sources'} or manifest['format']!='0.1': fail('INVALID_FORMAT','Go graph manifest')
    if not isinstance(manifest['entryPackage'],str) or not manifest['entryPackage'] or not isinstance(manifest['entry'],str) or not manifest['entry'] or type(manifest['byteStrings']) is not bool: fail('INVALID_FORMAT','Go graph entry')
    records=manifest['sources']
    if not isinstance(records,list) or not 1<=len(records)<=100 or not isinstance(sources,dict): fail('INVALID_FORMAT','Go graph sources')
    names=[];payload=[];total=0
    for item in records:
        if not isinstance(item,dict) or set(item)!={'path','package','sha256'}: fail('INVALID_FORMAT','Go graph source record')
        path=item['path'];package=item['package'];digest=item['sha256']
        if not isinstance(path,str) or not path or PurePosixPath(path).is_absolute() or '\\' in path or any(x in ('','.','..') for x in path.split('/')): fail('INVALID_FORMAT','Go source path')
        if not isinstance(package,str) or not package or len(package.encode('utf-8'))>4096: fail('INVALID_FORMAT','Go package path')
        if not isinstance(digest,str) or len(digest)!=64 or any(x not in '0123456789abcdef' for x in digest): fail('INVALID_FORMAT','Go source hash')
        raw=sources.get(path)
        if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=digest: fail('INTEGRITY_FAILURE','Go source artifact')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Go graph source size')
        try: source=raw.decode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','Go source Unicode')
        names.append(path);payload.append({'path':path,'package':package,'source':source})
    if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','Go graph source set')
    executable=go or shutil.which('go')
    if not executable: fail('UNSUPPORTED_FEATURE','Go toolchain unavailable')
    root=Path(__file__).resolve().parent.parent;cache=root/'.agent-local'/'go-import-cache';cache.mkdir(parents=True,exist_ok=True)
    env=os.environ.copy();env.update({'GOCACHE':str(cache),'GOTOOLCHAIN':'local','GOWORK':'off','GO111MODULE':'off','GOPROXY':'off'})
    files=Path(__file__).parent/'go'
    try: result=subprocess.run([executable,'run',str(files/'extract.go'),str(files/'graph.go'),'graph'],input=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode('utf-8'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,env=env)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Go graph parser deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Go toolchain unavailable')
    if result.returncode: fail('UNSUPPORTED_FEATURE','Go package graph or source subset unsupported')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','Go graph AST size')
    try: parsed=json.loads(result.stdout);nodes=parsed['functions'];imports=parsed['imports'];globals_=parsed['globals']
    except (KeyError,ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Go graph extractor response')
    if not isinstance(nodes,list) or not nodes or len(nodes)>1000 or not isinstance(imports,dict) or not isinstance(globals_,list) or len(globals_)>10000: fail('RESOURCE_LIMIT','Go graph function count')
    if not manifest['byteStrings']:
        if any(isinstance(x,dict) and isinstance(x.get('type'),dict) and x['type'].get('kind')=='bytes' for x in globals_): fail('UNSUPPORTED_FEATURE','Go byte string profile required')
        stack=[nodes,globals_]
        while stack:
            value=stack.pop()
            if isinstance(value,dict):
                if value.get('type')=='bytes' or value.get('returns')=='bytes': fail('UNSUPPORTED_FEATURE','Go byte string profile required')
                stack.extend(value.values())
            elif isinstance(value,list): stack.extend(value)
    nodes.sort(key=lambda x:x['name']);symbols={};entry=manifest['entryPackage']+'::'+manifest['entry']
    program=lower_scalar(nodes,entry_name=entry,program_id=program_id,symbol_metadata=symbols)
    graph={key:sorted(value) for key,value in sorted(imports.items())}
    globals_.sort(key=lambda x:x['name']);state={'format':'0.1','globals':globals_}
    from .shared_project_v02 import decode_initial_state
    decode_initial_state(state)
    return {'program':program,'state':state,'sourceManifestHash':hashlib.sha256(canonical(manifest)).hexdigest(),'imports':graph,'symbols':symbols,'status':'unverified'}


def import_go_graph_collection(manifest,sources,entries):
    """Import selected public entries from one checked source package graph."""
    from .multi_project_v02 import validate_collection, _revision
    import copy
    if not isinstance(entries,list) or not 1<=len(entries)<=1000: fail('INVALID_FORMAT','Go public entries')
    modules={};graph=None;state=None
    for entry in entries:
        if not isinstance(entry,dict) or set(entry)!={'package','name'} or not isinstance(entry['package'],str) or not isinstance(entry['name'],str): fail('INVALID_FORMAT','Go public entry')
        selected=copy.deepcopy(manifest);selected['entryPackage']=entry['package'];selected['entry']=entry['name']
        result=import_go_graph(selected,sources)
        if graph is not None and result['imports']!=graph: fail('CONFLICT','Go source graph changed')
        graph=result['imports'];package=entry['package']
        if state is not None and state!=result['state']: fail('CONFLICT','Go source initialization changed')
        state=result['state']
        module=modules.setdefault(package,{'name':package,'exports':[],'dependencies':[],'effects':[],'sourceImports':graph[package]})
        module['exports'].append({'name':entry['name'],'sourceManifestHash':result['sourceManifestHash'],'sourceManifest':selected,'symbols':result['symbols'],'program':result['program']})
    for module in modules.values(): module['exports'].sort(key=lambda x:x['name'])
    collection={'format':'0.1','revision':_revision(),'modules':[modules[k] for k in sorted(modules)],'state':state}
    return {'collection':validate_collection(collection),'imports':graph,'status':'unverified'}
