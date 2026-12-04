"""TypeScript compiler-resolved closed project graph, lowered via ES modules."""
import copy
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from .codec import canonical,fail
from .import_javascript_graph_v02 import import_javascript_graph


def import_typescript_graph(manifest,sources,*,program_id=None,node=None,_collection=False):
    required={'format','entryModule','entry','sources'};optional={'runtimeInitialization','runtimeRoot','numberProfile','numericCoercion','dateProfile','effectManifest'}
    if not isinstance(manifest,dict) or not required<=set(manifest) or set(manifest)-required-optional or manifest['format']!='0.1': fail('INVALID_FORMAT','TypeScript graph manifest')
    numeric_coercion=manifest.get('numericCoercion','closed')
    if numeric_coercion not in ('closed','extended'): fail('INVALID_FORMAT','TypeScript numeric coercion profile')
    number_profile=manifest.get('numberProfile','i32')
    if number_profile not in ('i32','f64'): fail('INVALID_FORMAT','TypeScript number profile')
    records=manifest['sources']
    if not isinstance(records,list) or not 1<=len(records)<=100 or not isinstance(sources,dict): fail('INVALID_FORMAT','TypeScript graph sources')
    payload=[];names=[];total=0
    for item in records:
        if not isinstance(item,dict) or set(item)!={'path','sha256'}: fail('INVALID_FORMAT','TypeScript source record')
        path=item['path'];raw=sources.get(path)
        if not isinstance(path,str) or not path.endswith('.ts') or path.startswith('/') or '\\' in path or any(x in ('','.','..') for x in path.split('/')): fail('INVALID_FORMAT','TypeScript path')
        if not isinstance(raw,bytes) or not isinstance(item['sha256'],str) or hashlib.sha256(raw).hexdigest()!=item['sha256']: fail('INTEGRITY_FAILURE','TypeScript source artifact')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','TypeScript graph size')
        try: content=raw.decode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','TypeScript Unicode')
        payload.append({'path':path,'source':content});names.append(path)
    if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','TypeScript source set')
    executable=node or shutil.which('node');parser=Path(__file__).parent/'javascript'/'parse_typescript_graph.cjs'
    if not executable or not (parser.parent/'node_modules'/'typescript'/'package.json').is_file(): fail('UNSUPPORTED_FEATURE','TypeScript compiler unavailable')
    try: result=subprocess.run([executable,str(parser)],input=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode('utf-8'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','TypeScript compiler deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Node unavailable')
    if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','TypeScript graph syntax, types or profile')
    try: output=json.loads(result.stdout);js={x['path']:x['source'].encode('utf-8') for x in output};signatures={x['path']:x['signatures'] for x in output}
    except (KeyError,ValueError,TypeError,UnicodeError,RecursionError): fail('INVALID_FORMAT','TypeScript graph response')
    if sorted(js)!=names or sorted(signatures)!=names: fail('INVALID_FORMAT','TypeScript source result')
    if number_profile=='f64':
        for table in signatures.values():
            for item in table.values():
                item['params']=['f64' if kind=='i32' else kind for kind in item['params']]
                if item['returns']=='i32': item['returns']='f64'
    transformed={'format':'0.1','entryModule':manifest['entryModule'],'entry':manifest['entry'],'sources':[{'path':p,'sha256':hashlib.sha256(js[p]).hexdigest()} for p in names],'signatures':signatures}
    if number_profile=='f64': transformed['numberProfile']='f64'
    if numeric_coercion=='extended': transformed['numericCoercion']='extended'
    for key in ('runtimeInitialization','runtimeRoot','dateProfile','effectManifest'):
        if key in manifest: transformed[key]=manifest[key]
    result=import_javascript_graph(transformed,js,program_id=program_id,node=executable,_collection=_collection);result['sourceManifestHash']=hashlib.sha256(canonical(manifest)).hexdigest();return result


def import_typescript_graph_collection(manifest,sources,entries):
    from .multi_project_v02 import validate_collection, _revision
    if not isinstance(entries,list) or not 1<=len(entries)<=1000: fail('INVALID_FORMAT','TypeScript public entries')
    modules={};graph=None;state=None;runtime_steps=None
    if manifest.get('runtimeInitialization',False) and any(not isinstance(entry,dict) or entry.get('module')!=manifest.get('entryModule') for entry in entries): fail('UNSUPPORTED_FEATURE','TypeScript runtime initializers require root public entries')
    pending=list(entries);seen=set();index=0
    while index<len(pending):
        entry=pending[index];index+=1
        if not isinstance(entry,dict) or set(entry)!={'module','name'} or not isinstance(entry['module'],str) or not isinstance(entry['name'],str): fail('INVALID_FORMAT','TypeScript public entry')
        key=(entry['module'],entry['name'])
        if key in seen: continue
        seen.add(key)
        selected=copy.deepcopy(manifest);selected['entryModule']=entry['module'];selected['entry']=entry['name']
        if manifest.get('runtimeInitialization',False): selected['runtimeRoot']=manifest.get('runtimeRoot',manifest['entryModule'])
        result=import_typescript_graph(selected,sources,_collection=True)
        if runtime_steps is None: runtime_steps=result['initializers'];pending.extend(runtime_steps)
        elif runtime_steps!=result['initializers']: fail('CONFLICT','TypeScript runtime initialization changed')
        if graph is not None and (graph!=result['imports'] or state!=result['state']): fail('CONFLICT','TypeScript source graph changed')
        graph=result['imports'];state=result['state'];module=entry['module']
        record=modules.setdefault(module,{'name':module,'exports':[],'dependencies':[],'effects':[],'sourceImports':graph[module]})
        record['exports'].append({'name':entry['name'],'sourceManifestHash':result['sourceManifestHash'],'sourceManifest':selected,'symbols':result['symbols'],'program':result['program']})
    for record in modules.values(): record['exports'].sort(key=lambda x:x['name'])
    collection={'format':'0.1','revision':_revision(),'modules':[modules[k] for k in sorted(modules)],'state':state}
    if runtime_steps: collection['initializers']=runtime_steps
    return {'collection':validate_collection(collection,allow_initializers=True),'imports':graph,'status':'unverified'}
