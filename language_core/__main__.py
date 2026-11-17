"""Local inspection and deterministic source export for experimental graphs."""
import argparse
import os
import sys
import tempfile
from pathlib import Path, PurePosixPath
from .codec import CoreError, MAX_PACKAGE, canonical, decode, parse
from .graph import validate
from .emit_java import emit_java
from .emit_python import emit_python
from .emit_javascript import emit_javascript, emit_typescript
from .emit_ruby import emit_ruby
from .emit_kotlin import emit_kotlin
from .emit_go import emit_go
from .emit_swift import emit_swift
from .emit_dart import emit_dart
from .emit_c import emit_c, emit_cpp
from .emit_rust import emit_rust
from .emit_csharp import emit_csharp
from .emit_php import emit_php
from .emit_lua import emit_lua
from .emit_r import emit_r
from .emit_amd64 import emit_amd64
from .import_python import import_python
from .import_java import import_java
from .import_java_v02 import import_java as import_java_v02
from .import_python_v02 import import_python as import_python_v02
from .import_python_str_v02 import import_python as import_python_str_v02
from .emit_python_v02 import emit_python as emit_python_v02
from .emit_python_str_v02 import emit_python_str
from .emit_javascript_v02 import emit_javascript as emit_javascript_v02
from .emit_typescript_v02 import emit_typescript as emit_typescript_v02
from .import_c import import_c
from .emission import export_map
from .targets_v02 import capabilities, emit_source, emit_collection_entry_source
from .region_inventory_v02 import inventory
from .source_project import capabilities as source_capabilities

def read_bounded(path,limit=MAX_PACKAGE):
    with open(path,'rb') as f:
        data=f.read(limit+1)
    if len(data)>limit: raise CoreError('RESOURCE_LIMIT','input too large')
    return data

def read_javascript_graph_sources(manifest,root_path):
    if not isinstance(manifest,dict) or not isinstance(manifest.get('sources'),list) or not 1<=len(manifest['sources'])<=100:
        raise CoreError('INVALID_FORMAT','JavaScript graph manifest')
    root=Path(root_path).resolve(strict=True)
    if not root.is_dir(): raise CoreError('INVALID_FORMAT','JavaScript graph source root')
    sources={};total=0
    for record in manifest['sources']:
        if not isinstance(record,dict) or not isinstance(record.get('path'),str): raise CoreError('INVALID_FORMAT','JavaScript source record')
        name=record['path']
        if not name or PurePosixPath(name).is_absolute() or '\\' in name or any(part in ('','.','..') for part in name.split('/')) or name in sources: raise CoreError('INVALID_FORMAT','JavaScript graph relative path')
        path=(root/name).resolve(strict=True)
        if not path.is_relative_to(root): raise CoreError('INVALID_FORMAT','JavaScript graph path escapes root')
        raw=read_bounded(path,1024*1024);total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: raise CoreError('RESOURCE_LIMIT','JavaScript graph size')
        sources[name]=raw
    return sources

def main(argv=None):
    parser=argparse.ArgumentParser(description='Experimental 0.1 language core')
    sub=parser.add_subparsers(dest='command',required=True)
    inspect=sub.add_parser('inspect'); inspect.add_argument('package')
    sub.add_parser('targets-v02')
    sub.add_parser('source-profiles')
    inventory_parser=sub.add_parser('inventory-v02'); inventory_parser.add_argument('program')
    v2emit=sub.add_parser('emit-v02'); v2emit.add_argument('program'); v2emit.add_argument('--target',required=True); v2emit.add_argument('--output',required=True)
    mapping=sub.add_parser('export-map'); mapping.add_argument('program'); mapping.add_argument('--target',required=True)
    imp=sub.add_parser('import-python'); imp.add_argument('source'); imp.add_argument('--output',required=True)
    jimp=sub.add_parser('import-java'); jimp.add_argument('source'); jimp.add_argument('--java'); jimp.add_argument('--output',required=True)
    ps2=sub.add_parser('import-python-str-v02'); ps2.add_argument('source'); ps2.add_argument('--entry'); ps2.add_argument('--output',required=True)
    p2=sub.add_parser('import-python-v02'); p2.add_argument('source'); p2.add_argument('--output',required=True)
    j2=sub.add_parser('import-java-v02'); j2.add_argument('source'); j2.add_argument('--java'); j2.add_argument('--entry'); j2.add_argument('--output',required=True)
    jgraph=sub.add_parser('import-java-graph-v02'); jgraph.add_argument('manifest'); jgraph.add_argument('entries'); jgraph.add_argument('--root',required=True); jgraph.add_argument('--jar',action='append',default=[]); jgraph.add_argument('--java'); jgraph.add_argument('--output',required=True)
    js_single=sub.add_parser('import-javascript-v02'); js_single.add_argument('source'); js_single.add_argument('signature'); js_single.add_argument('--entry'); js_single.add_argument('--numeric-coercion',choices=('closed','extended'),default='closed'); js_single.add_argument('--date-profile',choices=('closed','locked-utc','locked-utc-clock','realm-utc'),default='closed'); js_single.add_argument('--standalone-realm',action='store_true'); js_single.add_argument('--standalone-clock',action='store_true'); js_timezone=js_single.add_mutually_exclusive_group(); js_timezone.add_argument('--standalone-timezone-offset',type=int,metavar='MINUTES'); js_timezone.add_argument('--standalone-timezone-rules',action='store_true'); js_single.add_argument('--output',required=True)
    js_graph=sub.add_parser('import-javascript-graph-v02'); js_graph.add_argument('manifest'); js_graph.add_argument('--root',required=True); js_graph.add_argument('--output',required=True)
    js_collection=sub.add_parser('import-javascript-graph-collection-v02'); js_collection.add_argument('manifest'); js_collection.add_argument('entries'); js_collection.add_argument('--root',required=True); js_collection.add_argument('--output',required=True)
    js_verify=sub.add_parser('verify-javascript-sources-v02'); js_verify.add_argument('collection'); js_verify.add_argument('--module',required=True); js_verify.add_argument('--entry',required=True); js_verify.add_argument('--root',required=True); js_verify.add_argument('--output',required=True)
    script=sub.add_parser('import-javascript-script-v02'); script.add_argument('source'); script.add_argument('signatures'); script.add_argument('entries'); script.add_argument('--output',required=True)
    ts_script=sub.add_parser('import-typescript-script-v02'); ts_script.add_argument('source'); ts_script.add_argument('entries'); ts_script.add_argument('--number-profile',choices=('i32','f64'),default='i32'); ts_script.add_argument('--output',required=True)
    project_emit=sub.add_parser('emit-javascript-project-v02'); project_emit.add_argument('collection'); project_emit.add_argument('--source-only',action='store_true'); project_emit.add_argument('--output',required=True)
    local_model=sub.add_parser('review-local-mlx-javascript-v02'); local_model.add_argument('program'); local_model.add_argument('--request',required=True); local_model.add_argument('--transaction-id',required=True); local_model.add_argument('--model',required=True); local_model.add_argument('--manifest',required=True); local_model.add_argument('--python',required=True); local_model.add_argument('--max-tokens',type=int,default=512); local_model.add_argument('--timeout',type=int,default=50); local_model.add_argument('--output',required=True)
    model_request=sub.add_parser('javascript-proposal-request-v02'); model_request.add_argument('program'); model_request.add_argument('--request',required=True); model_request.add_argument('--output',required=True)
    model_review=sub.add_parser('review-javascript-proposal-v02'); model_review.add_argument('program'); model_review.add_argument('response'); model_review.add_argument('--request',required=True); model_review.add_argument('--transaction-id',required=True); model_review.add_argument('--output',required=True)
    review=sub.add_parser('review-javascript-edit-v02'); review.add_argument('program'); review.add_argument('edits'); review.add_argument('--request',required=True); review.add_argument('--transaction-id',required=True); review.add_argument('--output',required=True)
    accept=sub.add_parser('accept-javascript-review-v02'); accept.add_argument('program'); accept.add_argument('review'); accept.add_argument('--output',required=True)
    entry_emit=sub.add_parser('emit-entry-v02'); entry_emit.add_argument('collection'); entry_emit.add_argument('--module',required=True); entry_emit.add_argument('--entry',required=True); entry_emit.add_argument('--target',required=True); entry_emit.add_argument('--output',required=True)
    jse2=sub.add_parser('emit-javascript-v02'); jse2.add_argument('program'); jse2.add_argument('--effect-manifest'); jse2.add_argument('--output',required=True)
    tse2=sub.add_parser('emit-typescript-v02'); tse2.add_argument('program'); tse2.add_argument('--output',required=True)
    spe2=sub.add_parser('emit-python-str-v02'); spe2.add_argument('program'); spe2.add_argument('--output',required=True)
    e2=sub.add_parser('emit-python-v02'); e2.add_argument('program'); e2.add_argument('--output',required=True)
    cimp=sub.add_parser('import-c'); cimp.add_argument('source'); cimp.add_argument('--clang'); cimp.add_argument('--output',required=True)
    cppimp=sub.add_parser('import-cpp'); cppimp.add_argument('source'); cppimp.add_argument('--clang'); cppimp.add_argument('--output',required=True)
    emit=sub.add_parser('emit'); emit.add_argument('program'); emit.add_argument('--target',choices=('java','python','javascript','typescript','ruby','kotlin','go','swift','dart','c','cpp','rust','csharp','php','lua','r','amd64-sysv'),required=True); emit.add_argument('--output',required=True)
    args=parser.parse_args(argv)
    try:
        if args.command=='inspect':
            sections=decode(read_bounded(args.package))
            print(canonical({'sections':[{'kind':kind,'flags':flags,'bytes':len(payload)} for kind,flags,payload in sections]}).decode())
        elif args.command=='inventory-v02':
            print(canonical(inventory(parse(read_bounded(args.program)))).decode())
        elif args.command=='source-profiles':
            print(canonical(source_capabilities()).decode())
        elif args.command=='targets-v02':
            print(canonical(capabilities()).decode())
        elif args.command=='export-map':
            print(canonical(export_map(parse(read_bounded(args.program)),args.target)).decode())
        else:
            if args.command in ('import-python','import-python-v02','import-python-str-v02','import-java','import-java-v02','import-c','import-cpp'):
                try: source=read_bounded(args.source).decode('utf-8')
                except UnicodeError: raise CoreError('INVALID_FORMAT','source is not UTF-8')
                result=canonical(import_python(source) if args.command=='import-python' else import_python_v02(source) if args.command=='import-python-v02' else import_python_str_v02(source,entry_name=args.entry) if args.command=='import-python-str-v02' else import_java(source,Path(args.source).name,java=args.java) if args.command=='import-java' else import_java_v02(source,Path(args.source).name,java=args.java,entry_signature=args.entry) if args.command=='import-java-v02' else import_c(source,clang=args.clang,language='cpp' if args.command=='import-cpp' else 'c'))
            elif args.command=='import-javascript-v02':
                from .import_javascript_ast_v02 import import_javascript
                try: source=read_bounded(args.source).decode('utf-8')
                except UnicodeError: raise CoreError('INVALID_FORMAT','source is not UTF-8')
                result=canonical(import_javascript(source,signature=parse(read_bounded(args.signature)),entry_name=args.entry,numeric_coercion=args.numeric_coercion,date_profile=args.date_profile,standalone_realm=args.standalone_realm,standalone_clock=args.standalone_clock,standalone_timezone_offset=args.standalone_timezone_offset,standalone_timezone_rules=args.standalone_timezone_rules))
            elif args.command in ('import-javascript-graph-v02','import-javascript-graph-collection-v02'):
                from .import_javascript_graph_v02 import import_javascript_graph, import_javascript_graph_collection
                manifest=parse(read_bounded(args.manifest))
                sources=read_javascript_graph_sources(manifest,args.root)
                if args.command=='import-javascript-graph-v02':
                    result=canonical(import_javascript_graph(manifest,sources)['program'])
                else:
                    result=canonical(import_javascript_graph_collection(manifest,sources,parse(read_bounded(args.entries))))
            elif args.command=='import-javascript-script-v02':
                from .import_javascript_script_v02 import import_javascript_script_collection
                try: source=read_bounded(args.source).decode('utf-8')
                except UnicodeError: raise CoreError('INVALID_FORMAT','source is not UTF-8')
                result=canonical(import_javascript_script_collection(source,signatures=parse(read_bounded(args.signatures)),entries=parse(read_bounded(args.entries))))
            elif args.command=='import-typescript-script-v02':
                from .import_typescript_script_v02 import import_typescript_script_collection
                try: source=read_bounded(args.source).decode('utf-8')
                except UnicodeError: raise CoreError('INVALID_FORMAT','source is not UTF-8')
                result=canonical(import_typescript_script_collection(source,entries=parse(read_bounded(args.entries)),number_profile=args.number_profile))
            elif args.command=='verify-javascript-sources-v02':
                from .multi_project_v02 import MultiProject
                document=parse(read_bounded(args.collection));collection=document.get('collection',document) if isinstance(document,dict) else document
                project=MultiProject(collection);snapshot=project.snapshot()
                entries=[e for m in snapshot['modules'] if m['name']==args.module for e in m['exports'] if e['name']==args.entry]
                if len(entries)!=1: raise CoreError('UNRESOLVED_BINDING','public entry')
                manifest=entries[0].get('sourceManifest')
                if not isinstance(manifest,dict) or not {'format','entryModule','entry','sources','signatures'}<=set(manifest) or not isinstance(manifest['sources'],list) or not 1<=len(manifest['sources'])<=100: raise CoreError('UNSUPPORTED_FEATURE','JavaScript source manifest required')
                sources=read_javascript_graph_sources(manifest,args.root)
                project.verify_sources(args.module,args.entry,sources)
                result=canonical({'status':'source-hashes-verified','module':args.module,'entry':args.entry,'sourceManifestHash':entries[0]['sourceManifestHash']})
            elif args.command=='import-java-graph-v02':
                from .import_java_graph_v02 import import_java_graph_collection
                manifest=parse(read_bounded(args.manifest));entries=parse(read_bounded(args.entries))
                if not isinstance(manifest,dict) or not isinstance(manifest.get('sources'),list): raise CoreError('INVALID_FORMAT','Java graph manifest')
                root=Path(args.root).resolve(strict=True)
                if not root.is_dir(): raise CoreError('INVALID_FORMAT','Java graph source root')
                def rooted(name):
                    if not isinstance(name,str) or not name or PurePosixPath(name).is_absolute() or '\\' in name or any(part in ('','.','..') for part in name.split('/')): raise CoreError('INVALID_FORMAT','Java graph relative path')
                    path=(root/name).resolve(strict=True)
                    if not path.is_relative_to(root): raise CoreError('INVALID_FORMAT','Java graph path escapes root')
                    return path
                sources={}
                for record in manifest['sources']:
                    if not isinstance(record,dict) or not isinstance(record.get('path'),str) or record['path'] in sources: raise CoreError('INVALID_FORMAT','Java graph source record')
                    sources[record['path']]=read_bounded(rooted(record['path']))
                jars={}
                for argument in args.jar:
                    if '=' not in argument: raise CoreError('INVALID_FORMAT','Java dependency argument')
                    coordinate,path=argument.split('=',1)
                    if not coordinate or not path or coordinate in jars: raise CoreError('INVALID_FORMAT','Java dependency argument')
                    jars[coordinate]=read_bounded(path)
                build=manifest.get('build');files=None
                if build is not None:
                    if not isinstance(build,dict): raise CoreError('INVALID_FORMAT','Java build context')
                    descriptor=build.get('descriptor')
                    if descriptor is not None:
                        if not isinstance(descriptor,dict) or not isinstance(descriptor.get('path'),str): raise CoreError('INVALID_FORMAT','Java build descriptor')
                        files={descriptor['path']:read_bounded(rooted(descriptor['path']))}
                result=canonical(import_java_graph_collection(manifest,sources,entries,java=args.java,dependency_artifacts=jars if build is not None or jars else None,build_files=files))
            elif args.command=='emit-javascript-project-v02':
                from .emit_javascript_project_v02 import emit_javascript_project
                document=parse(read_bounded(args.collection)); collection=document.get('collection',document) if isinstance(document,dict) else document
                project=emit_javascript_project(collection)
                result=project['source'].encode('utf-8') if args.source_only else canonical(project)
            elif args.command=='review-local-mlx-javascript-v02':
                from .project_pipeline_v02 import local_mlx_javascript_review
                result=canonical(local_mlx_javascript_review(parse(read_bounded(args.program)),args.request,args.transaction_id,model_path=args.model,manifest_path=args.manifest,python_path=args.python,max_tokens=args.max_tokens,timeout_seconds=args.timeout))
            elif args.command=='javascript-proposal-request-v02':
                from .project_pipeline_v02 import javascript_edit_provider_request
                result=canonical(javascript_edit_provider_request(parse(read_bounded(args.program)),args.request))
            elif args.command=='review-javascript-proposal-v02':
                from .project_pipeline_v02 import review_javascript_proposal
                result=canonical(review_javascript_proposal(parse(read_bounded(args.program)),args.request,parse(read_bounded(args.response)),args.transaction_id))
            elif args.command=='review-javascript-edit-v02':
                from .project_pipeline_v02 import review_javascript_edit
                result=canonical(review_javascript_edit(parse(read_bounded(args.program)),args.request,parse(read_bounded(args.edits)),args.transaction_id))
            elif args.command=='accept-javascript-review-v02':
                from .project_pipeline_v02 import accept_javascript_review
                result=canonical(accept_javascript_review(parse(read_bounded(args.program)),parse(read_bounded(args.review))))
            elif args.command=='emit-entry-v02':
                document=parse(read_bounded(args.collection));collection=document.get('collection',document) if isinstance(document,dict) else document
                result=canonical(emit_collection_entry_source(collection,args.module,args.entry,args.target))
            elif args.command=='emit-v02':
                result=emit_source(parse(read_bounded(args.program)),args.target).encode('utf-8')
            elif args.command in ('emit-python-v02','emit-python-str-v02','emit-javascript-v02','emit-typescript-v02'):
                emitter=emit_python_v02 if args.command=='emit-python-v02' else emit_python_str if args.command=='emit-python-str-v02' else emit_typescript_v02 if args.command=='emit-typescript-v02' else emit_javascript_v02
                program=parse(read_bounded(args.program))
                if args.command=='emit-javascript-v02' and args.effect_manifest:
                    result=emitter(program,effect_manifest=parse(read_bounded(args.effect_manifest))).encode('utf-8')
                else: result=emitter(program).encode('utf-8')
            else:
                p=parse(read_bounded(args.program)); validate(p)
                result={'java':emit_java,'python':emit_python,'javascript':emit_javascript,'typescript':emit_typescript,'ruby':emit_ruby,'kotlin':emit_kotlin,'go':emit_go,'swift':emit_swift,'dart':emit_dart,'c':emit_c,'cpp':emit_cpp,'rust':emit_rust,'csharp':emit_csharp,'php':emit_php,'lua':emit_lua,'r':emit_r,'amd64-sysv':emit_amd64}[args.target](p).encode('utf-8')
            # Build completely in the destination directory, then publish without
            # replacing an existing path. Failed staging is never exposed as output.
            destination=Path(args.output)
            fd,staged=tempfile.mkstemp(prefix='.language-core-',dir=destination.parent)
            try:
                with os.fdopen(fd,'wb') as f: f.write(result); f.flush(); os.fsync(f.fileno())
                os.link(staged,destination)
            finally:
                os.unlink(staged)
    except (CoreError,OSError) as error:
        print(getattr(error,'code','IO_FAILURE')+': '+str(error),file=sys.stderr); return 1
    return 0

if __name__=='__main__': sys.exit(main())
