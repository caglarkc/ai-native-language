"""Bounded Rust same-module include! graph, parsed before scalar lowering.

No compiler name/type binding or Cargo features are claimed. The root and all
included files contain a closed set of functions, supported struct/impl items,
and literal include!s.
"""
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from .codec import fail
from .import_syntax_v02 import import_syntax


def import_rust_include(sources,*,root_source,entry_source,entry_name,program_id=None,timeout=20,project_handles=False,nominal_namespace=None,rust_usize_bits=None):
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
    active=set();visited=set();pieces=[];entry_names=[];function_count=0
    def visit(path,depth=0):
        nonlocal function_count
        if depth>64: fail('RESOURCE_LIMIT','Rust include depth')
        if path in active: fail('UNSUPPORTED_FEATURE','Rust include cycle')
        if path in visited: fail('UNSUPPORTED_FEATURE','Rust repeated include')
        if path not in trees: fail('UNRESOLVED_BINDING','Rust included source')
        active.add(path);visited.add(path);raw=raws[path];pending_attribute=False
        for item in trees[path]['children']:
            node=item['node'];piece=raw[node['start']:node['end']].decode('utf-8')
            if pending_attribute and node['type']!='struct_item': fail('UNSUPPORTED_FEATURE','Rust attribute across include')
            pending_attribute=node['type']=='attribute_item'
            if node['type']=='function_item':
                function_count+=1
                fields=[x['node'] for x in node['children'] if x['field']=='name']
                if len(fields)!=1: fail('INVALID_FORMAT','Rust function name')
                if path==entry_source: entry_names.append(raw[fields[0]['start']:fields[0]['end']].decode('utf-8'))
                pieces.append(piece);continue
            if node['type'] in ('attribute_item','struct_item','impl_item'):
                pieces.append(piece);continue
            match=re.fullmatch(r'include!\s*\(\s*"([A-Za-z0-9_./-]+)"\s*\)\s*;',piece)
            if node['type']!='expression_statement' or not match: fail('UNSUPPORTED_FEATURE','Rust source item')
            target=posixpath.normpath(posixpath.join(posixpath.dirname(path),match.group(1)))
            if target.startswith('../') or target.startswith('/'): fail('INVALID_FORMAT','Rust include path')
            visit(target,depth+1)
        if pending_attribute: fail('UNSUPPORTED_FEATURE','Rust attribute at include boundary')
        active.remove(path)
    visit(root_source)
    if visited!=set(sources): fail('UNRESOLVED_BINDING','unused Rust source')
    if entry_name is not None and entry_name not in entry_names: fail('UNRESOLVED_BINDING','Rust entry source')
    if entry_name is None and function_count!=1: fail('UNSUPPORTED_FEATURE','choose Rust entry')
    return import_syntax('\n'.join(pieces)+'\n',language='rust',entry_name=entry_name,program_id=program_id,timeout=timeout,project_handles=project_handles,nominal_namespace=nominal_namespace,rust_usize_bits=rust_usize_bits)


def import_rust_modules(sources,*,root_source,entry_source,entry_name,program_id=None,timeout=20,rust_usize_bits=None):
    """Import a closed Rust `mod name;` tree of scalar functions.

    Qualified calls may enter only explicitly public child modules and public
    functions. Cargo, inline modules, imports and function values are rejected.
    """
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or root_source not in sources or entry_source not in sources or not isinstance(entry_name,str): fail('INVALID_FORMAT','Rust module context')
    helper=Path(__file__).parent/'tree_sitter'/'parse.py';dependencies=Path(__file__).resolve().parent.parent/'.agent-local'/'tree-sitter'
    if not dependencies.is_dir(): fail('UNSUPPORTED_FEATURE','Tree-sitter dependencies unavailable')
    trees={};raws={};total=0
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.endswith('.rs') or not isinstance(source,str) or path.startswith('/') or '\\' in path or any(x in ('','.','..') for x in path.split('/')): fail('INVALID_FORMAT','Rust module source path')
        try: raw=source.encode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','Rust module source Unicode')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Rust module source size')
        request=json.dumps({'language':'rust','source':source},ensure_ascii=False,separators=(',',':')).encode('utf-8')
        try: result=subprocess.run([sys.executable,'-I',str(helper)],input=request,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Rust parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','Rust parser unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','Rust parser or grammar')
        try: trees[path]=json.loads(result.stdout);raws[path]=raw
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Rust AST')
    def children(node): return [x['node'] for x in node['children']]
    def field(node,name):
        values=[x['node'] for x in node['children'] if x['field']==name]
        if len(values)!=1: fail('UNSUPPORTED_FEATURE','Rust module AST field')
        return values[0]
    def text(path,node): return raws[path][node['start']:node['end']].decode('utf-8')
    modules={};functions={};visited=set()
    def visit(path,module,base,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Rust module depth')
        if path not in trees or path in visited or module in modules: fail('UNRESOLVED_BINDING','Rust module source')
        visited.add(path);modules[module]=path
        for node in children(trees[path]):
            if node['type']=='mod_item':
                name=text(path,field(node,'name'));piece=text(path,node)
                if not re.fullmatch(r'pub\s+mod\s+'+re.escape(name)+r'\s*;',piece) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name): fail('UNSUPPORTED_FEATURE','Rust module declaration')
                choices=[posixpath.join(base,name+'.rs'),posixpath.join(base,name,'mod.rs')];found=[x for x in choices if x in trees]
                if len(found)!=1: fail('UNRESOLVED_BINDING','Rust module source ambiguity')
                visit(found[0],module+(name,),posixpath.join(base,name),depth+1)
            elif node['type']=='function_item':
                name=text(path,field(node,'name'));key=module+(name,)
                if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name) or key in functions: fail('CONFLICT','Rust function identity')
                visible=any(n['type']=='visibility_modifier' and text(path,n)=='pub' for n in children(node))
                functions[key]=(path,node,visible)
            else: fail('UNSUPPORTED_FEATURE','Rust module item')
    visit(root_source,(),posixpath.dirname(root_source))
    if visited!=set(sources): fail('UNRESOLVED_BINDING','unused Rust module source')
    entries=[key for key,(path,_,_) in functions.items() if path==entry_source and key[-1]==entry_name]
    if len(entries)!=1: fail('UNRESOLVED_BINDING','Rust module entry')
    names={key:'pmod_'+str(i) for i,key in enumerate(sorted(functions))};pieces=[]
    for key,(path,node,_) in sorted(functions.items()):
        module=key[:-1];replacements=[(field(node,'name')['start'],field(node,'name')['end'],names[key])];stack=[node]
        while stack:
            item=stack.pop();stack.extend(children(item))
            if item['type'] in ('let_declaration','parameter'):
                pattern=field(item,'pattern')
                if pattern['type']!='identifier' or tuple([*module,text(path,pattern)]) in functions: fail('UNSUPPORTED_FEATURE','Rust function shadowing')
            if item['type']!='call_expression': continue
            target=field(item,'function')
            if target['type']=='field_expression': continue
            if target['type'] not in ('identifier','scoped_identifier'): fail('UNSUPPORTED_FEATURE','Rust module call target')
            spelling=text(path,target)
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*',spelling): fail('UNSUPPORTED_FEATURE','Rust module call path')
            parts=spelling.split('::');callee=module+tuple(parts)
            if callee not in functions or len(parts)>1 and not functions[callee][2]: fail('UNRESOLVED_BINDING','Rust module function')
            replacements.append((target['start'],target['end'],names[callee]))
        chunk=raws[path][node['start']:node['end']]
        for start,end,replacement in sorted(replacements,reverse=True): chunk=chunk[:start-node['start']]+replacement.encode()+chunk[end-node['start']:]
        pieces.append(chunk.decode('utf-8'))
    return import_syntax('\n'.join(pieces)+'\n',language='rust',entry_name=names[entries[0]],program_id=program_id,timeout=timeout,rust_usize_bits=rust_usize_bits)
