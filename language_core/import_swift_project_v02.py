"""Bounded multi-file Swift function bundle with compiler validation.

Each source must contain only top-level functions, with no file-private access,
directives or attributes. The combined source is type-checked by swiftc.
"""
import json
import re
import shutil
import subprocess
from .codec import fail
from .import_swift_v02 import import_swift


def import_swift_bundle(sources,*,entry_source,entry_name=None,program_id=None,swiftc=None,timeout=20):
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or entry_source not in sources: fail('INVALID_FORMAT','Swift source context')
    exe=swiftc or shutil.which('swiftc')
    if not exe: fail('UNSUPPORTED_FEATURE','Swift compiler unavailable')
    parts=[];entry_names=[];total=0
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.endswith('.swift') or not isinstance(source,str): fail('INVALID_FORMAT','Swift source context')
        try: raw=source.encode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','Swift source Unicode')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Swift source size')
        if '#' in source or '@' in source or re.search(r'\b(?:private|fileprivate)\b',source): fail('UNSUPPORTED_FEATURE','Swift file-specific source')
        try: result=subprocess.run([exe,'-dump-parse','-dump-ast-format','json','-'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Swift parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','Swift compiler unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','Swift source parse')
        try: tree=json.loads(result.stdout);items=tree['items']
        except (KeyError,ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Swift parse AST')
        if not isinstance(items,list) or not items or any(item.get('_kind')!='func_decl' for item in items): fail('UNSUPPORTED_FEATURE','Swift file declarations')
        try: names=[item['name']['base_name']['name'] for item in items]
        except (KeyError,TypeError): fail('INVALID_FORMAT','Swift function name')
        if path==entry_source: entry_names=names
        parts.append(source)
    if entry_name is not None and entry_name not in entry_names: fail('UNRESOLVED_BINDING','Swift entry source')
    if entry_name is None and (len(parts)!=1 or len(entry_names)!=1): fail('UNSUPPORTED_FEATURE','choose Swift entry')
    return import_swift('\n'.join(parts),entry_name=entry_name,program_id=program_id,swiftc=exe,timeout=timeout)
