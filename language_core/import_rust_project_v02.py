"""Bounded Rust same-module include! graph, parsed before scalar lowering.

No compiler name/type binding or Cargo features are claimed. The root and all
included files contain only ordinary scalar functions and literal include!s.
"""
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from .codec import fail
from .import_syntax_v02 import import_syntax


def import_rust_include(sources,*,root_source,entry_source,entry_name,program_id=None,timeout=20):
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or root_source not in sources or entry_source not in sources: fail('INVALID_FORMAT','Rust source context')
    helper=Path(__file__).parent/'tree_sitter'/'parse.py';dependencies=Path(__file__).resolve().parent.parent/'.agent-local'/'tree-sitter'
    if not dependencies.is_dir(): fail('UNSUPPORTED_FEATURE','Tree-sitter dependencies unavailable')
    trees={};raws={};total=0
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.endswith('.rs') or not isinstance(source,str) or path.startswith('/') or '\\' in path or any(x in ('','.','..') for x in path.split('/')): fail('INVALID_FORMAT','Rust source path')
        try: raw=source.encode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','Rust source Unicode')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Rust source size')
        request=json.dumps({'language':'rust','source':source},ensure_ascii=False,separators=(',',':')).encode('utf-8')
        try: result=subprocess.run([sys.executable,'-I',str(helper)],input=request,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Rust parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','Rust parser unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','Rust parser or grammar')
        try: trees[path]=json.loads(result.stdout);raws[path]=raw
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Rust AST')
    active=set();visited=set();pieces=[];entry_names=[]
    def visit(path,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Rust include depth')
        if path in active: fail('UNSUPPORTED_FEATURE','Rust include cycle')
        if path in visited: fail('UNSUPPORTED_FEATURE','Rust repeated include')
        if path not in trees: fail('UNRESOLVED_BINDING','Rust included source')
        active.add(path);visited.add(path);raw=raws[path]
        for item in trees[path]['children']:
            node=item['node'];piece=raw[node['start']:node['end']].decode('utf-8')
            if node['type']=='function_item':
                fields=[x['node'] for x in node['children'] if x['field']=='name']
                if len(fields)!=1: fail('INVALID_FORMAT','Rust function name')
                if path==entry_source: entry_names.append(raw[fields[0]['start']:fields[0]['end']].decode('utf-8'))
                pieces.append(piece);continue
            match=re.fullmatch(r'include!\s*\(\s*"([A-Za-z0-9_./-]+)"\s*\)\s*;',piece)
            if node['type']!='expression_statement' or not match: fail('UNSUPPORTED_FEATURE','Rust source item')
            target=posixpath.normpath(posixpath.join(posixpath.dirname(path),match.group(1)))
            if target.startswith('../') or target.startswith('/'): fail('INVALID_FORMAT','Rust include path')
            visit(target,depth+1)
        active.remove(path)
    visit(root_source)
    if visited!=set(sources): fail('UNRESOLVED_BINDING','unused Rust source')
    if entry_name is not None and entry_name not in entry_names: fail('UNRESOLVED_BINDING','Rust entry source')
    if entry_name is None and len(pieces)!=1: fail('UNSUPPORTED_FEATURE','choose Rust entry')
    return import_syntax('\n'.join(pieces)+'\n',language='rust',entry_name=entry_name,program_id=program_id,timeout=timeout)
