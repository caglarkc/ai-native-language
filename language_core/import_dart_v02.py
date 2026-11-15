"""Dart analyzer-bound single-file scalar import for experimental P/0.2.

The profile is Dart VM native signed 64-bit integers and booleans. Web numeric
semantics, imports, objects and unhandled syntax are not represented.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path
from .codec import fail
from .lower_scalar_v02 import lower_scalar


def import_dart(source,*,entry_name=None,program_id=None,dart=None,timeout=30,source_context=None,library_source=None,entry_source=None):
    if not isinstance(source,str): fail('INVALID_FORMAT','Dart source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','Dart source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','Dart source size')
    mode=[];payload=raw
    if source_context is not None:
        if not isinstance(source_context,dict) or not 1<=len(source_context)<=100 or library_source not in source_context or entry_source not in source_context or source_context[entry_source]!=source: fail('INVALID_FORMAT','Dart source context')
        total=0;files=[]
        for path,content in sorted(source_context.items()):
            if not isinstance(path,str) or not isinstance(content,str): fail('INVALID_FORMAT','Dart context source')
            try: data=content.encode('utf-8')
            except UnicodeError: fail('INVALID_FORMAT','Dart context Unicode')
            total+=len(data)
            if len(data)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','Dart source context')
            files.append({'path':path,'source':content})
        payload=json.dumps({'root':library_source,'files':files},ensure_ascii=False,separators=(',',':')).encode('utf-8');mode=['multi']
    elif library_source is not None or entry_source is not None: fail('INVALID_FORMAT','Dart context options')
    executable=dart or shutil.which('dart')
    if not executable: fail('UNSUPPORTED_FEATURE','Dart runtime unavailable')
    root=Path(__file__).resolve().parent.parent;directory=Path(__file__).parent/'dart_parser';config=directory/'.dart_tool'/'package_config.json';script=directory/'extract.dart'
    if not config.is_file(): fail('UNSUPPORTED_FEATURE','Dart analyzer dependencies unavailable')
    env=os.environ.copy();env['PUB_CACHE']=str(root/'.agent-local'/'dart-pub-cache')
    try:
        result=subprocess.run([executable,'--packages='+str(config),str(script)]+mode,input=payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,cwd=directory,env=env)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','Dart analyzer deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Dart runtime unavailable')
    if result.returncode: fail('UNSUPPORTED_FEATURE','Dart syntax, types or subset unsupported')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','Dart AST size')
    try: nodes=json.loads(result.stdout)['functions']
    except (KeyError,ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','Dart analyzer response')
    if not isinstance(nodes,list) or not nodes or len(nodes)>1000: fail('RESOURCE_LIMIT','Dart function count')
    entries=[n for n in nodes if n.get('public') and (entry_name is None or n['name']==entry_name) and (entry_source is None or n.get('source')==entry_source)]
    if len(entries)!=1: fail('UNSUPPORTED_FEATURE','choose one public Dart entry')
    return lower_scalar(nodes,entry_name=entries[0]['name'],program_id=program_id)
