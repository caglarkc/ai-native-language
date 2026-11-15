"""Closed multi-file Ruby function bundle using Ripper for each artifact.

Files contain only top-level method definitions. Require/load, code at load
time, monkey-patching and general Ruby project initialization are excluded.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path
from .codec import fail
from .import_ruby_v02 import import_ruby


def import_ruby_bundle(sources,*,entry_source,entry_name,signature,program_id=None,ruby=None,timeout=20):
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or entry_source not in sources: fail('INVALID_FORMAT','Ruby source context')
    exe=ruby or shutil.which('ruby')
    if not exe: fail('UNSUPPORTED_FEATURE','Ruby runtime unavailable')
    helper=Path(__file__).parent/'ruby'/'parse.rb';parts=[];entry_names=[];total=0
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.endswith('.rb') or not isinstance(source,str): fail('INVALID_FORMAT','Ruby source context')
        try: raw=source.encode('utf-8')
        except UnicodeError: fail('INVALID_FORMAT','Ruby source Unicode')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Ruby source size')
        if re.search(r'(?m)^__END__\s*$',source) or re.search(r'(?im)^\s*#\s*(?:encoding|coding)\s*[:=]',source): fail('UNSUPPORTED_FEATURE','Ruby source directive')
        try: result=subprocess.run([exe,str(helper)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Ruby parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','Ruby parser unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','Ruby parser or grammar')
        try: tree=json.loads(result.stdout)
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Ruby AST')
        if not isinstance(tree,list) or len(tree)!=2 or tree[0]!='program' or not isinstance(tree[1],list) or not tree[1] or any(not isinstance(n,list) or not n or n[0]!='def' for n in tree[1]): fail('UNSUPPORTED_FEATURE','Ruby file declarations')
        if path==entry_source: entry_names=[n[1][1] for n in tree[1]]
        parts.append(source)
    if entry_name is not None and entry_name not in entry_names: fail('UNRESOLVED_BINDING','Ruby entry source')
    if entry_name is None and (len(entry_names)!=1 or len(parts)!=1): fail('UNSUPPORTED_FEATURE','choose Ruby entry')
    return import_ruby('\n'.join(parts),signature=signature,entry_name=entry_name,program_id=program_id,ruby=exe,timeout=timeout)
