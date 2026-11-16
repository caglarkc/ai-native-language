"""Compiler-checked TypeScript script profile routed through the JS realm importer."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from .codec import canonical, fail
from .import_javascript_script_v02 import import_javascript_script_collection
from .multi_project_v02 import validate_collection


def import_typescript_script_collection(source, *, entries, number_profile='i32', node=None):
    if not isinstance(source,str) or number_profile not in ('i32','f64'):
        fail('INVALID_FORMAT','TypeScript script input')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','TypeScript source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','TypeScript source size')
    executable=node or shutil.which('node')
    parser=Path(__file__).parent/'javascript'/'parse_typescript.cjs'
    package=parser.parent/'node_modules'/'typescript'/'package.json'
    if not executable or not package.is_file(): fail('UNSUPPORTED_FEATURE','TypeScript compiler dependency unavailable')
    try:
        result=subprocess.run([executable,str(parser),'--script'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','TypeScript parser deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','TypeScript parser invocation failed')
    if result.returncode: fail('UNSUPPORTED_FEATURE','TypeScript compiler rejected script profile')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','TypeScript parser response')
    try:
        parsed=json.loads(result.stdout);version=json.loads(package.read_text(encoding='utf-8'))['version']
        js=parsed['source'];signatures=parsed['signatures']
    except (ValueError,UnicodeError,KeyError,TypeError,OSError,RecursionError): fail('INVALID_FORMAT','TypeScript parser response')
    if not isinstance(js,str) or not isinstance(signatures,dict) or not isinstance(version,str): fail('INVALID_FORMAT','TypeScript parser response')
    if number_profile=='f64':
        for signature in signatures.values():
            signature['params']=['f64' if kind=='i32' else kind for kind in signature['params']]
            if signature['returns']=='i32': signature['returns']='f64'
    imported=import_javascript_script_collection(js,signatures=signatures,entries=entries,node=executable)
    collection=imported['collection'];source_hash=hashlib.sha256(raw).hexdigest()
    for module in collection['modules']:
        for entry in module['exports']:
            manifest=entry.get('sourceManifest')
            if manifest is None:
                manifest={'format':'0.1','profile':'typescript-script-vars-0.1','transpiledSourceManifestHash':entry['sourceManifestHash']}
                entry['sourceManifest']=manifest
            manifest['typescriptSourceSha256']=source_hash
            manifest['typescriptCompilerVersion']=version
            manifest['typescriptNumberProfile']=number_profile
            entry['sourceManifestHash']=hashlib.sha256(canonical(manifest)).hexdigest()
    validate_collection(collection,allow_initializers=True)
    imported['profile']='typescript-script-vars-0.1'
    return imported
