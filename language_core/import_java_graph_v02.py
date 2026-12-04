"""Javac-attributed static-class call graph and selected public entries."""
import copy
import hashlib
from pathlib import PurePosixPath
from .codec import canonical,fail
from .import_java_v02 import import_java
from .multi_project_v02 import validate_collection,_revision


def import_java_graph_collection(manifest,sources,entries,*,java=None,dependency_artifacts=None,build_files=None):
    required={'format','sourceLevel','sources'};optional={'projectHandles','build'}
    if not isinstance(manifest,dict) or not required<=set(manifest) or set(manifest)-required-optional or manifest['format']!='0.1' or manifest['sourceLevel'] not in (17,21): fail('INVALID_FORMAT','Java graph manifest')
    if 'build' not in manifest and (dependency_artifacts is not None or build_files is not None): fail('INVALID_FORMAT','unexpected Java build artifacts')
    if type(manifest.get('projectHandles',False)) is not bool: fail('INVALID_FORMAT','Java project handles')
    records=manifest['sources']
    if not isinstance(records,list) or not 1<=len(records)<=100 or not isinstance(sources,dict) or not isinstance(entries,list) or not 1<=len(entries)<=1000: fail('INVALID_FORMAT','Java graph sources')
    names=[];context={};paths={};total=0
    for item in records:
        if not isinstance(item,dict) or set(item)!={'path','sha256'}: fail('INVALID_FORMAT','Java graph source')
        path=item['path'];raw=sources.get(path)
        if not isinstance(path,str) or not path or path.startswith('/') or '\\' in path or any(x in ('','.','..') for x in path.split('/')): fail('INVALID_FORMAT','Java source path')
        if path in context or not isinstance(raw,bytes) or not isinstance(item['sha256'],str) or hashlib.sha256(raw).hexdigest()!=item['sha256']: fail('INTEGRITY_FAILURE','Java source artifact')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Java graph size')
        try: context[path]=raw.decode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','Java source Unicode')
        paths[path]=path;names.append(path)
    if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','Java source set')
    modules={};edges=None;classes=None;state=None;effect_manifests={}
    if 'build' in manifest:
        from .java_build_v02 import resolved_java_build
        build_context=resolved_java_build(manifest['build'],dependency_artifacts,build_files)
    else:
        from contextlib import nullcontext
        build_context=nullcontext((None,{}))
    with build_context as (classpath,external_bindings):
        if 'build' in manifest and 'resolution' in manifest['build']:
            from .java_build_v02 import validate_resolution
            validate_resolution(manifest['build']['resolution'],{item['coordinate'] for item in manifest['build']['dependencies']},names)
        for entry in entries:
            if not isinstance(entry,dict) or set(entry)!={'module','source','signature'} or not all(isinstance(entry[k],str) and entry[k] for k in entry): fail('INVALID_FORMAT','Java public entry')
            base=entry['source']
            if paths.get(base)!=entry['source']: fail('UNRESOLVED_BINDING','Java entry source')
            metadata={};program=import_java(context[base],base,java=java,source_level=manifest['sourceLevel'],entry_signature=entry['signature'],source_context=context,graph_metadata=metadata,stateful=True,project_handles=manifest.get('projectHandles',False),nominal_namespace=hashlib.sha256(canonical({'sourceLevel':manifest['sourceLevel'],'sources':records})).hexdigest(),_classpath=classpath,_external_bindings=external_bindings)
            current={x['class']:paths.get(x['file']) for x in metadata['classSources']}
            if current.get(entry['module'])!=entry['source'] or len(current)!=len(context) or any(v is None for v in current.values()): fail('UNRESOLVED_BINDING','Java class source')
            candidates=[name for name,item in metadata['symbols'].items() if item['public'] and name.startswith(entry['module']+'.') and (name==entry['signature'] or name.endswith('.'+entry['signature']))]
            if len(candidates)!=1: fail('UNRESOLVED_BINDING','Java public signature')
            normalized=sorted((x['from'],x['to']) for x in metadata['dependencies'])
            if any(a not in current or b not in current for a,b in normalized): fail('UNRESOLVED_BINDING','Java external dependency')
            globals_=[]
            for item in metadata['globals']:
                if not isinstance(item,dict) or set(item)!={'name','type','initial'} or item['type'] not in ('int','long','boolean','double','float'): fail('INVALID_FORMAT','Java static field')
                kind={'int':'i32','long':'i64','boolean':'bool','double':'f64','float':'f64'}[item['type']]
                initial=(item['initial']=='true') if kind=='bool' else item['initial']
                globals_.append({'name':item['name'],'type':{'kind':kind},'initial':initial,**({'constraint':'binary32'} if item['type']=='float' else {})})
            globals_.sort(key=lambda x:x['name']);current_state={'format':'0.1','globals':globals_}
            from .shared_project_v02 import decode_initial_state
            decode_initial_state(current_state)
            if edges is not None and (edges!=normalized or classes!=current or state!=current_state): fail('CONFLICT','Java attributed graph changed')
            edges=normalized;classes=current;state=current_state;module=entry['module'];imports=sorted({b for a,b in edges if a==module})
            selected=copy.deepcopy(manifest);selected.update({'entryModule':module,'entrySource':entry['source'],'entry':entry['signature']})
            symbols={}
            for name,item in metadata['symbols'].items():
                owner=name.split('(',1)[0].rsplit('.',1)[0]
                sources_for_owner=[candidate for candidate in current if owner==candidate or owner.startswith(candidate+'.')]
                if not sources_for_owner: fail('UNRESOLVED_BINDING','Java method owner')
                source_owner=max(sources_for_owner,key=len)
                symbols[name]={'id':item['id'],'public':item['public'],'source':current[source_owner]}
            record=modules.setdefault(module,{'name':module,'exports':[],'dependencies':[],'effects':[],'sourceImports':imports})
            record['exports'].append({'name':entry['signature'],'sourceManifestHash':hashlib.sha256(canonical(selected)).hexdigest(),'sourceManifest':selected,'symbols':symbols,'program':program})
            if 'build' in manifest:
                from .java_build_v02 import effect_manifest_from_build
                effect_manifests[module+'::'+entry['signature']]=effect_manifest_from_build(manifest['build'],program)
    for record in modules.values(): record['exports'].sort(key=lambda x:x['name'])
    collection={'format':'0.1','revision':_revision(),'modules':[modules[k] for k in sorted(modules)],'state':state}
    result={'collection':validate_collection(collection),'imports':{name:sorted({b for a,b in edges if a==name}) for name in sorted(classes)},'classSources':classes,'status':'unverified'}
    if 'build' in manifest: result['effectManifests']=effect_manifests
    return result
