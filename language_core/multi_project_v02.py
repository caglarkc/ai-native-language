"""Experimental named P/0.2 module collection with source provenance.

Each public entry is an independent P program. Cross-entry calls, foreign
bindings and effect declarations are deliberately rejected, not inferred.
"""
import copy
import hashlib
import secrets
from .codec import canonical, fail, parse
from .schema_v02 import validate
from .source_project import import_project
from .targets_v02 import emit_source
from .transactions_v02 import MemoryProject, ID

_MAGIC=b'AIPROJ02\n'

def _name(value):
    if not isinstance(value,str) or not value or len(value.encode('utf-8'))>4096: fail('INVALID_FORMAT','module or public name')
    return value

def _revision():
    value=secrets.token_hex(16)
    while value=='0'*32: value=secrets.token_hex(16)
    return value

def validate_collection(collection,*,allow_initializers=False):
    if not isinstance(collection,dict) or set(collection) not in ({'format','revision','modules'},{'format','revision','modules','state'},{'format','revision','modules','state','initializers'}) or collection['format']!='0.1': fail('INVALID_FORMAT','collection fields')
    if 'initializers' in collection and not allow_initializers: fail('UNSUPPORTED_FEATURE','project initializer lowering unavailable')
    if not isinstance(collection['revision'],str) or not ID.fullmatch(collection['revision']): fail('INVALID_FORMAT','collection revision')
    if 'state' in collection:
        from .shared_project_v02 import decode_initial_state
        decode_initial_state(collection['state'])
    modules=collection['modules']
    if not isinstance(modules,list) or not 1<=len(modules)<=1000: fail('RESOURCE_LIMIT','module count')
    names=[];ids=set()
    for module in modules:
        if not isinstance(module,dict) or set(module) not in ({'name','exports','dependencies','effects'},{'name','exports','dependencies','effects','sourceImports'}): fail('INVALID_FORMAT','module fields')
        names.append(_name(module['name']))
        if module['dependencies']!=[] or module['effects']!=[]: fail('UNSUPPORTED_FEATURE','external dependency or effect binding')
        if 'sourceImports' in module:
            imports=module['sourceImports']
            if not isinstance(imports,list) or any(not isinstance(x,str) or not x for x in imports) or imports!=sorted(set(imports)): fail('INVALID_FORMAT','source import graph')
        exports=module['exports']
        if not isinstance(exports,list) or not 1<=len(exports)<=1000: fail('RESOURCE_LIMIT','export count')
        public=[]
        for entry in exports:
            if not isinstance(entry,dict) or set(entry) not in ({'name','sourceManifestHash','program'},{'name','sourceManifestHash','sourceManifest','program'},{'name','sourceManifestHash','sourceManifest','symbols','program'}): fail('INVALID_FORMAT','export fields')
            public.append(_name(entry['name']))
            h=entry['sourceManifestHash']
            if not isinstance(h,str) or len(h)!=64 or any(c not in '0123456789abcdef' for c in h): fail('INVALID_FORMAT','source hash')
            if 'sourceManifest' in entry:
                if not isinstance(entry['sourceManifest'],dict) or hashlib.sha256(canonical(entry['sourceManifest'])).hexdigest()!=h: fail('INTEGRITY_FAILURE','source manifest hash')
            validate(entry['program']);pid=entry['program']['programId']
            if 'symbols' in entry:
                symbols=entry['symbols'];functions={op['id'] for op in entry['program']['instructions'] if op['op']=='function'}
                if not isinstance(symbols,dict) or any(not isinstance(name,str) or not isinstance(v,dict) or set(v)!={'id','public','source'} or v['id'] not in functions or type(v['public']) is not bool or not isinstance(v['source'],str) for name,v in symbols.items()): fail('INVALID_FORMAT','source symbols')
            if pid in ids: fail('CONFLICT','duplicate program identity')
            ids.add(pid)
        if public!=sorted(set(public)): fail('INVALID_FORMAT','export ordering')
    if names!=sorted(set(names)): fail('INVALID_FORMAT','module ordering')
    if 'initializers' in collection:
        initializers=collection['initializers']
        if not isinstance(initializers,list) or not 1<=len(initializers)<=1000: fail('INVALID_FORMAT','project initializers')
        available={(module['name'],entry['name']):entry for module in modules for entry in module['exports']}
        for item in initializers:
            if not isinstance(item,dict) or set(item)!={'module','name'} or not all(isinstance(item[k],str) for k in item): fail('INVALID_FORMAT','project initializer entry')
            entry=available.get((item['module'],item['name']))
            if entry is None: fail('UNRESOLVED_BINDING','project initializer entry')
            if any(op['op']=='input' for op in entry['program']['instructions']): fail('INVALID_PROGRAM','initializer requires arguments')
    return collection

def import_collection(specs,sources):
    """Import named entries from separately validated source manifests."""
    if not isinstance(specs,list) or not specs or len(specs)>1000: fail('INVALID_FORMAT','module specifications')
    modules=[]
    for spec in specs:
        if not isinstance(spec,dict) or set(spec)!={'name','exports'} or not isinstance(spec['exports'],list) or not spec['exports']: fail('INVALID_FORMAT','module specification')
        exports=[]
        for item in spec['exports']:
            if not isinstance(item,dict) or set(item)!={'name','manifest'}: fail('INVALID_FORMAT','export specification')
            manifest=item['manifest']
            if not isinstance(manifest,dict) or not isinstance(manifest.get('sources'),list) or not isinstance(sources,dict): fail('INVALID_FORMAT','source manifest')
            try: selected={record['path']:sources[record['path']] for record in manifest['sources']}
            except (KeyError,TypeError): fail('UNRESOLVED_BINDING','source artifact missing')
            symbols={}
            result=import_project(manifest,selected,symbol_metadata=symbols)
            if result['semantic']!='0.2': fail('UNSUPPORTED_FEATURE','collection semantic')
            entry={'name':_name(item['name']),'sourceManifestHash':result['sourceManifestHash'],'sourceManifest':copy.deepcopy(manifest),'program':result['program']}
            if symbols: entry['symbols']=symbols
            exports.append(entry)
        exports.sort(key=lambda x:x['name'])
        modules.append({'name':_name(spec['name']),'exports':exports,'dependencies':[],'effects':[]})
    modules.sort(key=lambda x:x['name'])
    return validate_collection({'format':'0.1','revision':_revision(),'modules':modules})

def encode_collection(collection):
    validate_collection(collection,allow_initializers=True);raw=canonical(collection)
    if len(raw)>128*1024*1024: fail('RESOURCE_LIMIT','collection size')
    return _MAGIC+hashlib.sha256(raw).digest()+raw

def decode_collection(data):
    if not isinstance(data,bytes) or len(data)<len(_MAGIC)+32 or not data.startswith(_MAGIC): fail('INVALID_FORMAT','collection header')
    checksum=data[len(_MAGIC):len(_MAGIC)+32];raw=data[len(_MAGIC)+32:]
    if hashlib.sha256(raw).digest()!=checksum: fail('INTEGRITY_FAILURE','collection hash')
    value=parse(raw)
    if canonical(value)!=raw: fail('INVALID_FORMAT','noncanonical collection')
    return validate_collection(value,allow_initializers=True)

class MultiProject:
    """Process-local collection edits; no crash/concurrency or ledger persistence."""
    def __init__(self,collection):
        self._state=copy.deepcopy(validate_collection(collection,allow_initializers=True));self._projects={(m['name'],e['name']):MemoryProject(e['program']) for m in self._state['modules'] for e in m['exports']}
    def snapshot(self): return copy.deepcopy(self._state)
    def _entry(self,module,name):
        for m in self._state['modules']:
            if m['name']==module:
                for e in m['exports']:
                    if e['name']==name: return e
        fail('UNRESOLVED_BINDING','public entry')
    def apply(self,module,name,txid,expected_collection,expected_program,edits):
        if expected_collection!=self._state['revision']: fail('STALE_REVISION','collection revision changed')
        entry=self._entry(module,name)
        probe=MemoryProject(entry['program']);candidate=probe.apply(txid,expected_program,edits)
        staged=self.snapshot()
        for staged_module in staged['modules']:
            if staged_module['name']==module:
                for staged_entry in staged_module['exports']:
                    if staged_entry['name']==name: staged_entry['program']=candidate
        validate_collection(staged,allow_initializers=True)
        updated=self._projects[(module,name)].apply(txid,expected_program,edits)
        entry['program']=updated;self._state['revision']=_revision();return self.snapshot()
    def verify_sources(self,module,name,sources,*,dependency_artifacts=None,build_files=None):
        from .source_project import validate_manifest
        entry=self._entry(module,name)
        if 'sourceManifest' not in entry: fail('UNRESOLVED_BINDING','source manifest unavailable')
        manifest=entry['sourceManifest']
        java_required={'format','sourceLevel','sources','entryModule','entrySource','entry'}
        is_java=java_required<=set(manifest) and not set(manifest)-java_required-{'projectHandles','build'}
        if (dependency_artifacts is not None or build_files is not None) and not is_java: fail('INVALID_FORMAT','unexpected build artifacts')
        if is_java:
            if 'build' in manifest:
                from .java_build_v02 import validate_java_build
                validate_java_build(manifest['build'],dependency_artifacts,build_files)
            elif dependency_artifacts is not None or build_files is not None: fail('INVALID_FORMAT','unexpected Java build artifacts')
            records=manifest['sources']
            if not isinstance(records,list) or not isinstance(sources,dict): fail('INVALID_FORMAT','Java graph source set')
            names=[]
            for record in records:
                if not isinstance(record,dict) or set(record)!={'path','sha256'}: fail('INVALID_FORMAT','Java graph source record')
                name=record['path'];raw=sources.get(name)
                if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=record['sha256']: fail('INTEGRITY_FAILURE','Java source artifact')
                names.append(name)
            if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','Java graph source set')
            if 'build' in manifest and 'resolution' in manifest['build']:
                from .java_build_v02 import validate_resolution
                validate_resolution(manifest['build']['resolution'],{item['coordinate'] for item in manifest['build']['dependencies']},names)
        elif {'format','entryPackage','entry','byteStrings','sources'}<=set(manifest) and not set(manifest)-{'format','entryPackage','entry','byteStrings','sources','runtimeInitialization','runtimeRoot'}:
            from .import_go_graph_v02 import verify_go_graph_sources
            verify_go_graph_sources(manifest,sources)
        elif {'format','entryModule','entry','sources','signatures'}<=set(manifest) and not set(manifest)-{'format','entryModule','entry','sources','signatures','runtimeInitialization','runtimeRoot','numberProfile','numericCoercion','dateProfile','effectManifest'}:
            records=manifest['sources']
            if not isinstance(records,list) or not isinstance(sources,dict): fail('INVALID_FORMAT','JavaScript graph source set')
            names=[]
            for record in records:
                if not isinstance(record,dict) or set(record)!={'path','sha256'}: fail('INVALID_FORMAT','JavaScript graph source record')
                name=record['path'];raw=sources.get(name)
                if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=record['sha256']: fail('INTEGRITY_FAILURE','JavaScript source artifact')
                names.append(name)
            if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','JavaScript graph source set')
        elif {'format','entryModule','entry','sources'}<=set(manifest) and not set(manifest)-{'format','entryModule','entry','sources','runtimeInitialization','runtimeRoot','numberProfile','numericCoercion','dateProfile','effectManifest'} and manifest.get('sources') and set(manifest['sources'][0])=={'path','sha256'}:
            records=manifest['sources']
            if not isinstance(records,list) or not isinstance(sources,dict): fail('INVALID_FORMAT','TypeScript graph source set')
            names=[]
            for record in records:
                if not isinstance(record,dict) or set(record)!={'path','sha256'}: fail('INVALID_FORMAT','TypeScript graph source record')
                name=record['path'];raw=sources.get(name)
                if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=record['sha256']: fail('INTEGRITY_FAILURE','TypeScript source artifact')
                names.append(name)
            if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','TypeScript graph source set')
        elif {'format','entryModule','entry','sources'}<=set(manifest) and not set(manifest)-{'format','entryModule','entry','sources','integerSemantics','floatSemantics','projectHandles','runtimeInitialization','runtimeRoot'}:
            records=manifest['sources']
            if not isinstance(records,list) or not isinstance(sources,dict): fail('INVALID_FORMAT','Python graph source set')
            names=[]
            for record in records:
                if not isinstance(record,dict) or set(record)!={'path','module','sha256'}: fail('INVALID_FORMAT','Python graph source record')
                name=record['path'];raw=sources.get(name)
                if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=record['sha256']: fail('INTEGRITY_FAILURE','Python source artifact')
                names.append(name)
            if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','Python graph source set')
        elif validate_manifest(manifest,sources)!=entry['sourceManifestHash']: fail('INTEGRITY_FAILURE','source manifest hash')
        return True
    def emit(self,module,name,target,*,expected_collection):
        if expected_collection!=self._state['revision']: fail('STALE_REVISION','collection revision changed')
        if 'initializers' in self._state: fail('UNSUPPORTED_FEATURE','single entry emission omits project initializers')
        return emit_source(self._entry(module,name)['program'],target)
    def emit_project(self,target,*,expected_collection):
        if expected_collection!=self._state['revision']: fail('STALE_REVISION','collection revision changed')
        from .project_targets_v02 import emit_project_source
        return emit_project_source(self._state,target)
    def emit_java_project(self,*,expected_collection):
        if expected_collection!=self._state['revision']: fail('STALE_REVISION','collection revision changed')
        from .emit_java_project_v02 import emit_java_project
        return emit_java_project(self._state)
    def package(self,*,expected_collection):
        if expected_collection!=self._state['revision']: fail('STALE_REVISION','collection revision changed')
        return encode_collection(self._state)


def validate_shared_classes(collection):
    """Reject conflicting nominal layouts before sharing a heap."""
    from .schema_v02 import materialize
    classes={};parents={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program'])
            for name,fields in own.items():
                parent=getattr(own,'parents',{}).get(name)
                if name in classes and (classes[name]!=fields or parents.get(name)!=parent): fail('INCOMPATIBLE_BUNDLE','shared class conflict')
                classes[name]=fields;parents[name]=parent
    return classes


def shared_class_declarations(collection):
    """Union compatible nominal layouts for emission without changing IDs.

    Duplicate optional display names from distinct source modules are omitted
    only in the emitted view; persisted source programs remain unchanged.
    """
    validate_shared_classes(collection)
    merged={}
    for module in collection['modules']:
        for entry in module['exports']:
            for cls in entry['program']['classes']:
                old=merged.get(cls['id'])
                if old is not None and old!=cls: fail('INCOMPATIBLE_BUNDLE','shared class representation')
                merged[cls['id']]=copy.deepcopy(cls)
    seen=set();duplicates=set()
    for cls in merged.values():
        name=cls.get('name')
        if name is not None:
            if name in seen: duplicates.add(name)
            seen.add(name)
    for cls in merged.values():
        if cls.get('name') in duplicates: cls.pop('name')
    return [merged[key] for key in sorted(merged)]
