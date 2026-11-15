"""Closed C/C++ external-function translation-unit bundle.

Each file is independently checked by clang, then declarations and definitions
are resolved together. File-local linkage, headers and build flags are excluded.
"""
import json
import re
import shutil
import subprocess
from .codec import fail
from .import_c_v02 import import_c


def import_c_translation_units(sources,*,language,entry_source,entry_name,program_id=None,clang=None,timeout=20,project_handles=False,nominal_namespace=None,aggregate_ownership=False,boxed_fields=None):
    if language not in ('c','cpp'): fail('UNSUPPORTED_FEATURE','C bundle language')
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or entry_source not in sources: fail('INVALID_FORMAT','C source context')
    exe=clang or shutil.which('clang')
    if not exe: fail('UNSUPPORTED_FEATURE','clang unavailable')
    suffixes=('.c',) if language=='c' else ('.cc','.cpp','.cxx');parts=[];entry_names=[];total=0
    options=[exe,'-target','x86_64-unknown-linux-gnu','-x','c' if language=='c' else 'c++','-nostdinc','-std=c2x' if language=='c' else '-std=c++23','-fsyntax-only','-Xclang','-ast-dump=json','-']
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.endswith(suffixes) or not isinstance(source,str): fail('INVALID_FORMAT','C source context')
        try: raw=source.encode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','C source Unicode')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','C source size')
        if '#' in source or re.search(r'\b(?:static|inline|constexpr)\b',source): fail('UNSUPPORTED_FEATURE','C file-specific linkage or preprocessing')
        try: result=subprocess.run(options,input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','clang deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','clang unavailable')
        if result.returncode or len(result.stdout)>32*1024*1024: fail('UNSUPPORTED_FEATURE','C translation unit')
        try: tree=json.loads(result.stdout)
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','C translation unit AST')
        if path==entry_source:
            entry_names=[n.get('name') for n in tree.get('inner',[]) if n.get('kind')=='FunctionDecl' and any(x.get('kind')=='CompoundStmt' for x in n.get('inner',[]))]
        parts.append(source)
    if entry_name is not None and entry_name not in entry_names: fail('UNRESOLVED_BINDING','C entry source')
    if entry_name is None and (len(parts)!=1 or len(entry_names)!=1): fail('UNSUPPORTED_FEATURE','choose C entry')
    return import_c('\n'.join(parts),language=language,entry_name=entry_name,program_id=program_id,clang=exe,timeout=timeout,project_handles=project_handles,nominal_namespace=nominal_namespace,aggregate_ownership=aggregate_ownership,boxed_fields=boxed_fields)
