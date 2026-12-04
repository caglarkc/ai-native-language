"""TypeScript compiler/Acorn-bound typed source importer.

The default numeric profile is i32 Number inputs excluding -0; the optional
f64 profile carries binary64 inputs. TypeScript syntax support remains partial. String signatures
use non-null UTF-16 text; dynamic public inputs have target-specific ABI limits.
"""
import json
import shutil
import subprocess
from pathlib import Path
from .codec import fail
from .import_javascript_ast_v02 import import_javascript


def import_typescript(source,*,entry_name=None,program_id=None,node=None,number_profile="i32",date_profile="closed",numeric_coercion="closed"):
    if number_profile not in ('i32','f64'): fail('INVALID_FORMAT','TypeScript number profile')
    if date_profile not in ('closed','locked-utc','locked-utc-clock','realm-utc','dynamic-realm'): fail('INVALID_FORMAT','TypeScript Date profile')
    if numeric_coercion not in ('closed','extended'): fail('INVALID_FORMAT','TypeScript numeric coercion profile')
    if not isinstance(source,str): fail('INVALID_FORMAT','TypeScript source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','TypeScript source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    executable=node or shutil.which('node')
    if not executable: fail('UNSUPPORTED_FEATURE','Node runtime unavailable')
    parser=Path(__file__).parent/'javascript'/'parse_typescript.cjs'
    if not (parser.parent/'node_modules'/'typescript'/'package.json').is_file(): fail('UNSUPPORTED_FEATURE','TypeScript compiler dependency unavailable')
    try: result=subprocess.run([executable,str(parser)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','TypeScript compiler deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','Node runtime unavailable')
    if result.returncode: fail('UNSUPPORTED_FEATURE','TypeScript syntax, types or profile unsupported')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','TypeScript parser output')
    try: parsed=json.loads(result.stdout);signatures=parsed['signatures'];js=parsed['source']
    except (KeyError,ValueError,TypeError,UnicodeError,RecursionError): fail('INVALID_FORMAT','TypeScript parser response')
    if not isinstance(signatures,dict) or not signatures or not isinstance(js,str): fail('INVALID_FORMAT','TypeScript signatures')
    if number_profile=='f64':
        for item in signatures.values():
            item['params']=['f64' if kind=='i32' else kind for kind in item['params']]
            if item['returns']=='i32': item['returns']='f64'
    if entry_name is None:
        if len(signatures)!=1: fail('UNSUPPORTED_FEATURE','TypeScript entry selection')
        entry_name=next(iter(signatures))
    if entry_name not in signatures: fail('UNRESOLVED_BINDING','TypeScript entry')
    main=signatures[entry_name];signature={'params':main['params'],'returns':main['returns'],'helpers':{name:value for name,value in signatures.items() if name!=entry_name}}
    return import_javascript(js,signature=signature,entry_name=entry_name,program_id=program_id,node=executable,date_profile=date_profile,numeric_coercion=numeric_coercion)
