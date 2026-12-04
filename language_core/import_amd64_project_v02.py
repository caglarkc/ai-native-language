"""Bounded bundle of independent AMD64 SysV register-only functions.

Each artifact has its own explicit ABI signature. Calls and symbol linkage
between artifacts are excluded; all functions are retained in the P program.
"""
import re
import secrets
from .codec import fail
from .import_amd64_v02 import import_amd64
from .schema_v02 import validate


def import_amd64_bundle(sources,*,signatures,entry_source,entry_name=None,program_id=None,clang=None,timeout=20):
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or not isinstance(signatures,dict) or set(sources)!=set(signatures) or entry_source not in sources: fail('INVALID_FORMAT','assembly bundle context')
    programs={};names=set();used=set();total=0
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.endswith(('.s','.S')) or not isinstance(source,str): fail('INVALID_FORMAT','assembly bundle file')
        try: raw=source.encode('ascii')
        except UnicodeError: fail('UNSUPPORTED_FEATURE','assembly source characters')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','assembly source size')
        program=import_amd64(source,signature=signatures[path],entry_name=entry_name if path==entry_source else None,clang=clang,timeout=timeout)
        if program['entryName'] in names: fail('CONFLICT','assembly duplicate symbol')
        names.add(program['entryName']);programs[path]=program
        ids={op['id'] for op in program['instructions'] if 'id' in op}
        if used & ids: fail('CONFLICT','assembly value identity collision')
        used.update(ids)
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in used: used.add(value);return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    elif program_id in used: fail('CONFLICT','assembly program identity collision')
    else: used.add(program_id)
    revision=ident();functions=[];selected=None
    for path,program in sorted(programs.items()):
        inputs=[op for op in program['instructions'] if op['op']=='input'];body=[op for op in program['instructions'] if op['op']!='input'];fid=ident()
        functions.append({'op':'function','id':fid,'params':[{'id':x['id'],'type':x['type']} for x in inputs],'returns':{'kind':signatures[path]['returns']},'body':body})
        if path==entry_source: selected=(fid,inputs,program['entryName'])
    fid,original,name=selected;inputs=[{'op':'input','id':ident(),'type':x['type']} for x in original];result=ident()
    return validate({'programId':program_id,'revision':revision,'entryName':name,'classes':[],'instructions':functions+inputs+[{'op':'call','id':result,'callee':fid,'args':[x['id'] for x in inputs]},{'op':'return','value':result}]})
