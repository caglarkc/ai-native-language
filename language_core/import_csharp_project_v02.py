"""Closed C# partial static class fragments, parsed before scalar lowering.

A single matching block or file-scoped namespace and bounded sealed instance
classes are supported. No compiler binding, using directives or general project
build semantics are claimed. Every supplied fragment must participate.
"""
import json
import re
import subprocess
import sys
from pathlib import Path
from .codec import fail
from .import_syntax_v02 import import_syntax
from .syntax_namespace_v02 import namespace_units


def import_csharp_partial(sources,*,entry_source,entry_name=None,program_id=None,timeout=20):
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or entry_source not in sources: fail('INVALID_FORMAT','C# source context')
    helper=Path(__file__).parent/'tree_sitter'/'parse.py';dependencies=Path(__file__).resolve().parent.parent/'.agent-local'/'tree-sitter'
    if not dependencies.is_dir(): fail('UNSUPPORTED_FEATURE','Tree-sitter dependencies unavailable')
    classname=None;visibility=None;namespace=None;members=[];instance_classes=[];entry_names=[];total=0
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.endswith('.cs') or not isinstance(source,str): fail('INVALID_FORMAT','C# source context')
        try: raw=source.encode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','C# source Unicode')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','C# source size')
        request=json.dumps({'language':'csharp','source':source},ensure_ascii=False,separators=(',',':')).encode('utf-8')
        try: result=subprocess.run([sys.executable,'-I',str(helper)],input=request,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','C# parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','C# parser unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','C# parser or grammar')
        try: root=json.loads(result.stdout)
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','C# AST')
        def children(node): return [x['node'] for x in node['children']]
        def field(node,name):
            found=[x['node'] for x in node['children'] if x['field']==name]
            if len(found)!=1: fail('UNSUPPORTED_FEATURE','C# partial class field')
            return found[0]
        def text(node): return raw[node['start']:node['end']].decode('utf-8')
        current_namespace,units=namespace_units('csharp',children(root),raw)
        if namespace is None: namespace=current_namespace
        elif namespace!=current_namespace: fail('UNRESOLVED_BINDING','C# partial namespace identity')
        if not units or any(unit['type']!='class_declaration' for unit in units): fail('UNSUPPORTED_FEATURE','C# project class declarations')
        for cls in units:
            parts=children(cls);mods=[text(x) for x in parts if x['type']=='modifier']
            if 'static' not in mods:
                instance_classes.append(text(cls));continue
            if len(mods)!=len(set(mods)) or not {'static','partial'}<=set(mods) or set(mods)-{'public','internal','static','partial'} or {'public','internal'}<=set(mods): fail('UNSUPPORTED_FEATURE','C# partial class modifiers')
            if any(x['type'] not in ('modifier','identifier','declaration_list') for x in parts): fail('UNSUPPORTED_FEATURE','C# partial class form')
            current=text(field(cls,'name'));access='public' if 'public' in mods else 'internal'
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',current): fail('UNSUPPORTED_FEATURE','C# partial class name')
            if classname is None: classname=current;visibility=access
            elif classname!=current or visibility!=access: fail('UNRESOLVED_BINDING','C# partial class identity')
            for member in children(field(cls,'body')):
                if member['type']!='method_declaration': fail('UNSUPPORTED_FEATURE','C# partial class member')
                members.append(text(member))
                if path==entry_source: entry_names.append(text(field(member,'name')))
    if classname is None: fail('UNRESOLVED_BINDING','C# partial entry class')
    if entry_name is not None and entry_name not in entry_names: fail('UNRESOLVED_BINDING','C# entry source')
    if entry_name is None and (len(members)!=1 or len(entry_names)!=1): fail('UNSUPPORTED_FEATURE','choose C# entry')
    merged='\n'.join(instance_classes)+'\n'+visibility+' static class '+classname+' {\n'+'\n'.join(members)+'\n}'
    return import_syntax(merged,language='csharp',entry_name=entry_name,program_id=program_id,timeout=timeout)
