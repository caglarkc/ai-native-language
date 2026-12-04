"""go/parser + go/types bound scalar function import for P/0.2.

Only a closed single-file package is accepted. Division, imports, pointer, interface, goroutine and unsupported effects
are rejected. Locals and scalar loops are restricted; unsupported control and effects are rejected.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path
from .codec import fail


def import_go(source,*,entry_name=None,program_id=None,go=None,timeout=30,byte_strings=False,source_context=None,entry_source=None,symbol_metadata=None):
    if type(byte_strings) is not bool: fail('INVALID_FORMAT','Go byte string profile')
    if not isinstance(source,str): fail('INVALID_FORMAT','Go source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','Go source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','Go source size')
    payload=raw;mode=[]
    if source_context is not None:
        if not isinstance(source_context,dict) or not 1<=len(source_context)<=100 or not all(isinstance(k,str) and k and isinstance(v,str) for k,v in source_context.items()): fail('INVALID_FORMAT','Go source context')
        if entry_source is None:
            if len(source_context)!=1: fail('INVALID_FORMAT','Go entry source required')
            entry_source=next(iter(source_context))
        if entry_source not in source_context or source_context[entry_source]!=source: fail('INVALID_FORMAT','Go entry source')
        entries=[];total=0
        for path,content in sorted(source_context.items()):
            try: encoded=content.encode('utf-8')
            except UnicodeError: fail('INVALID_FORMAT','Go source Unicode')
            total+=len(encoded)
            if len(encoded)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Go source context')
            entries.append({'path':path,'source':content})
        payload=json.dumps(entries,ensure_ascii=False,separators=(',',':')).encode('utf-8');mode=['multi']
    elif entry_source is not None: fail('INVALID_FORMAT','Go entry source')
    executable=go or shutil.which('go')
    if not executable: fail('UNSUPPORTED_FEATURE','Go toolchain unavailable')
    root=Path(__file__).resolve().parent.parent;cache=root/'.agent-local'/'go-import-cache';cache.mkdir(parents=True,exist_ok=True)
    env=os.environ.copy();env.update({'GOCACHE':str(cache),'GOTOOLCHAIN':'local','GOWORK':'off','GO111MODULE':'off','GOPROXY':'off'})
    try: result=subprocess.run([executable,'run',str(Path(__file__).parent/'go'/'extract.go'),str(Path(__file__).parent/'go'/'graph.go')]+mode,input=payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,env=env)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Go parser deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Go toolchain unavailable')
    if result.returncode: fail('UNSUPPORTED_FEATURE','Go syntax, types or subset unsupported')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','Go AST size')
    try: parsed=json.loads(result.stdout);nodes=parsed['functions']
    except (KeyError,ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Go extractor response')
    if not isinstance(nodes,list) or not nodes or len(nodes)>1000: fail('RESOURCE_LIMIT','Go function count')
    if not byte_strings:
        stack=[nodes]
        while stack:
            item=stack.pop()
            if isinstance(item,dict):
                if item.get('type') in ('bytes','slice:bytes') or item.get('returns') in ('bytes','slice:bytes'): fail('UNSUPPORTED_FEATURE','Go byte string profile required')
                stack.extend(item.values())
            elif isinstance(item,list): stack.extend(item)
    entries=[n for n in nodes if n['public'] and (entry_name is None or n['name']==entry_name) and (entry_source is None or n['source']==entry_source)]
    if len(entries)!=1: fail('UNSUPPORTED_FEATURE','choose one exported Go entry')
    from .lower_scalar_v02 import lower_scalar
    return lower_scalar(nodes,entry_name=entries[0]['name'],program_id=program_id,symbol_metadata=symbol_metadata)
