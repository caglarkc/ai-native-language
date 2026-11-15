"""Local inspection and deterministic source export for experimental graphs."""
import argparse
import os
import sys
import tempfile
from pathlib import Path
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
from .targets_v02 import capabilities, emit_source
from .region_inventory_v02 import inventory
from .source_project import capabilities as source_capabilities

def read_bounded(path):
    with open(path,'rb') as f:
        data=f.read(MAX_PACKAGE+1)
    if len(data)>MAX_PACKAGE: raise CoreError('RESOURCE_LIMIT','input too large')
    return data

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
    jse2=sub.add_parser('emit-javascript-v02'); jse2.add_argument('program'); jse2.add_argument('--output',required=True)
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
            elif args.command=='emit-v02':
                result=emit_source(parse(read_bounded(args.program)),args.target).encode('utf-8')
            elif args.command in ('emit-python-v02','emit-python-str-v02','emit-javascript-v02','emit-typescript-v02'):
                emitter=emit_python_v02 if args.command=='emit-python-v02' else emit_python_str if args.command=='emit-python-str-v02' else emit_typescript_v02 if args.command=='emit-typescript-v02' else emit_javascript_v02
                result=emitter(parse(read_bounded(args.program))).encode('utf-8')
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
