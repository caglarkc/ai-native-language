"""Closed R source bundle containing only scalar function assignments."""
import json
import shutil
import subprocess
from pathlib import Path
from .codec import fail
from .import_r_v02 import import_r


def import_r_bundle(sources,*,entry_source,entry_name,signature,program_id=None,node=None,timeout=20,warning_symbol=None):
    if not isinstance(sources,dict) or not 1<=len(sources)<=100 or entry_source not in sources: fail('INVALID_FORMAT','R source bundle')
    exe=node or shutil.which('node');parser=Path(__file__).parent/'javascript'/'parse_r.cjs'
    if not exe or not (parser.parent/'node_modules'/'@davisvaughan'/'tree-sitter-r'/'package.json').is_file(): fail('UNSUPPORTED_FEATURE','R grammar dependency unavailable')
    parts=[];entry_names=[];total=0
    for path,source in sorted(sources.items()):
        if not isinstance(path,str) or not path.lower().endswith('.r') or not isinstance(source,str): fail('INVALID_FORMAT','R source bundle file')
        try: raw=source.encode('ascii')
        except UnicodeError: fail('UNSUPPORTED_FEATURE','R source character')
        total+=len(raw)+1
        if total>1024*1024: fail('RESOURCE_LIMIT','R source bundle size')
        try: result=subprocess.run([exe,str(parser)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','R parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','R parser unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','R source grammar')
        try: tree=json.loads(result.stdout);units=[x['node'] for x in tree['children']]
        except (KeyError,ValueError,TypeError,UnicodeError,RecursionError): fail('INVALID_FORMAT','R AST')
        if not units: fail('UNSUPPORTED_FEATURE','R source declarations')
        for item in units:
            fields={x['field']:x['node'] for x in item['children'] if x['field'] in ('lhs','rhs')}
            if item.get('type')!='binary_operator' or item.get('operator')!='<-' or set(fields)!={'lhs','rhs'} or fields['lhs']['type']!='identifier' or fields['rhs']['type']!='function_definition': fail('UNSUPPORTED_FEATURE','R source declaration')
            if path==entry_source: entry_names.append(raw[fields['lhs']['start']:fields['lhs']['end']].decode('ascii'))
        parts.append(source)
    if entry_name is not None and entry_name not in entry_names: fail('UNRESOLVED_BINDING','R entry source')
    if entry_name is None and (len(parts)!=1 or len(entry_names)!=1): fail('UNSUPPORTED_FEATURE','choose R entry')
    return import_r('\n'.join(parts),signature=signature,entry_name=entry_name,program_id=program_id,node=exe,timeout=timeout,warning_symbol=warning_symbol)
