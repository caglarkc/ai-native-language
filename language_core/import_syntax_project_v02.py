"""Closed multi-file same-namespace function bundles for scalar profiles.

A single explicitly declared Kotlin package or PHP namespace is supported,
including their bounded class subsets.
No dynamic loading, module initialization, imports or build-system semantics
are inferred. Every supplied source is parsed and participates.
"""
import json
import re
import subprocess
import sys
from pathlib import Path
from .codec import fail
from .import_syntax_v02 import import_syntax
from .syntax_namespace_v02 import namespace_units


def import_syntax_bundle(sources,*,language,entry_source,entry_name,signature=None,program_id=None,timeout=20):
    specs={'kotlin':('.kt','function_declaration'),'php':('.php','function_definition'),'lua':('.lua','function_declaration')}
    if language not in specs: fail('UNSUPPORTED_FEATURE','source bundle language')
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or entry_source not in sources: fail('INVALID_FORMAT','source bundle context')
    helper=Path(__file__).parent/'tree_sitter'/'parse.py';dependencies=Path(__file__).resolve().parent.parent/'.agent-local'/'tree-sitter'
    if not dependencies.is_dir(): fail('UNSUPPORTED_FEATURE','Tree-sitter dependencies unavailable')
    suffix,expected=specs[language];parts=[];entry_names=[];total=0;namespace=None
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.endswith(suffix) or not isinstance(source,str): fail('INVALID_FORMAT','source bundle file')
        try: raw=source.encode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','source bundle Unicode')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','source bundle size')
        request=json.dumps({'language':language,'source':source},ensure_ascii=False,separators=(',',':')).encode('utf-8')
        try: result=subprocess.run([sys.executable,'-I',str(helper)],input=request,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','source bundle parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','source bundle parser unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','source bundle parser or grammar')
        try: root=json.loads(result.stdout)
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','source bundle AST')
        units=[x['node'] for x in root['children']]
        if language=='php':
            if not units or units[0]['type']!='php_tag' or raw[units[0]['start']:units[0]['end']]!=b'<?php': fail('UNSUPPORTED_FEATURE','PHP source tag')
            units=units[1:]
        current,units=namespace_units(language,units,raw)
        if namespace is None: namespace=current
        elif namespace!=current: fail('UNRESOLVED_BINDING','source bundle namespace')
        if not units or any(node['type']!=expected and not (language in ('kotlin','php') and node['type']=='class_declaration') for node in units): fail('UNSUPPORTED_FEATURE','source bundle declarations')
        for node in units:
            names=[x['node'] for x in node['children'] if x['field']=='name']
            if len(names)!=1: fail('UNSUPPORTED_FEATURE','source bundle function name')
            name=raw[names[0]['start']:names[0]['end']].decode('utf-8')
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name): fail('UNSUPPORTED_FEATURE','source bundle function name')
            piece=raw[node['start']:node['end']].decode('utf-8')
            if language=='lua' and not re.match(r'^function\s+',piece): fail('UNSUPPORTED_FEATURE','Lua file-local function')
            if path==entry_source and node['type']==expected: entry_names.append(name.lower() if language=='php' else name)
            parts.append(piece)
    key=entry_name.lower() if language=='php' and isinstance(entry_name,str) else entry_name
    if key is not None and key not in entry_names: fail('UNRESOLVED_BINDING','source bundle entry')
    if key is None and (len(parts)!=1 or len(entry_names)!=1): fail('UNSUPPORTED_FEATURE','choose source bundle entry')
    merged=('<?php\n' if language=='php' else '')+'\n'.join(parts)+'\n'
    return import_syntax(merged,language=language,entry_name=entry_name,signature=signature,program_id=program_id,timeout=timeout)
