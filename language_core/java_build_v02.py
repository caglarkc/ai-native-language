"""Pinned, caller-supplied Java classpath and explicit effect bindings.

This does not execute Maven/Gradle or download dependencies. Build systems must
supply their resolved artifacts and explicit adapters; javac only attributes
sources, with annotation processing disabled. External behavior is delegated.
"""
import hashlib
import io
import re
import zipfile
from .codec import CoreError, fail

_COORD=re.compile(r'[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+:[A-Za-z0-9_.+\-]+(?::[A-Za-z0-9_.-]+)?\Z')
_JAVA=re.compile(r'((?:[A-Za-z_$][A-Za-z0-9_$]*\.)+[A-Za-z_$][A-Za-z0-9_$]*)\.([A-Za-z_$][A-Za-z0-9_$]*)\((?:(?:int|long|boolean)(?:,(?:int|long|boolean))*)?\)\Z')
_KIND={'int':'i32','long':'i64','boolean':'bool'}


def validate_java_build(build, artifacts):
    if not isinstance(build,dict) or set(build)!={'system','dependencies','bindings'} or build['system'] not in ('maven','gradle','resolved'): fail('INVALID_FORMAT','Java resolved build context')
    deps=build['dependencies'];bindings=build['bindings']
    if not isinstance(deps,list) or len(deps)>100 or not isinstance(bindings,list) or len(bindings)>100 or not isinstance(artifacts,dict): fail('INVALID_FORMAT','Java build artifacts')
    records={};classes={};total=0
    for item in deps:
        if not isinstance(item,dict) or set(item)!={'coordinate','sha256'}: fail('INVALID_FORMAT','Java dependency record')
        coordinate=item['coordinate'];digest=item['sha256']
        if not isinstance(coordinate,str) or not _COORD.fullmatch(coordinate) or coordinate in records: fail('INVALID_FORMAT','Java dependency coordinate')
        raw=artifacts.get(coordinate)
        if not isinstance(raw,bytes) or not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest) or hashlib.sha256(raw).hexdigest()!=digest: fail('INTEGRITY_FAILURE','Java dependency hash')
        total+=len(raw)
        if len(raw)>64*1024*1024 or total>256*1024*1024: fail('RESOURCE_LIMIT','Java dependency size')
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as jar:
                entries=jar.infolist()
                if len(entries)>100000: fail('RESOURCE_LIMIT','Java dependency entries')
                names=set()
                for entry in entries:
                    name=entry.filename
                    if name in names: fail('INVALID_FORMAT','duplicate Java dependency entry')
                    names.add(name)
                    if name.startswith('META-INF/versions/') and name.endswith('.class'): fail('UNSUPPORTED_FEATURE','multi-release Java dependency')
                    if name=='module-info.class': fail('UNSUPPORTED_FEATURE','Java module path dependency')
                    if name.upper()=='META-INF/MANIFEST.MF':
                        if entry.file_size>65536: fail('RESOURCE_LIMIT','Java dependency manifest')
                        manifest=jar.read(entry).decode('utf-8','replace').replace('\r\n','\n').replace('\r','\n').replace('\n ','')
                        if any(line.lower().startswith('class-path:') for line in manifest.split('\n')): fail('UNSUPPORTED_FEATURE','Java dependency manifest classpath')
                    if name.endswith('.class') and not name.startswith('META-INF/') and not name.endswith('/package-info.class'):
                        parts=name[:-6].split('/')
                        if not parts or any(not re.fullmatch(r'[A-Za-z_$][A-Za-z0-9_$]*',part) for part in parts): fail('UNSUPPORTED_FEATURE','Java dependency class path')
                        binary='.'.join(parts)
                        if binary in classes: fail('CONFLICT','duplicate Java dependency class')
                        classes[binary]=coordinate
        except CoreError: raise
        except (zipfile.BadZipFile,RuntimeError,ValueError,OSError): fail('INVALID_FORMAT','Java dependency archive')
        records[coordinate]=raw
    if set(artifacts)!=set(records): fail('INVALID_FORMAT','extra Java dependency artifact')
    result={};symbols=set()
    for binding in bindings:
        if not isinstance(binding,dict) or set(binding)!={'java','dependency','symbol','params','returns','artifactSha256','permission'}: fail('INVALID_FORMAT','Java external binding')
        signature=binding['java'];coordinate=binding['dependency'];symbol=binding['symbol'];permission=binding['permission'];digest=binding['artifactSha256']
        if not isinstance(signature,str) or not _JAVA.fullmatch(signature) or signature in result: fail('INVALID_FORMAT','Java external signature')
        owner=signature.split('(',1)[0].rsplit('.',1)[0]
        if owner.startswith(('java.','javax.','jdk.','sun.')) or classes.get(owner)!=coordinate: fail('UNRESOLVED_BINDING','Java dependency class provenance')
        if not isinstance(symbol,str) or not symbol or len(symbol.encode('utf-8'))>4096 or symbol in symbols or not isinstance(permission,str) or not permission or len(permission.encode('utf-8'))>4096 or not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest): fail('INVALID_FORMAT','Java effect contract')
        names=signature.split('(',1)[1][:-1];types=[] if not names else names.split(',')
        expected=[{'kind':_KIND[name]} for name in types]
        if binding['params']!=expected or binding['returns'] not in ({'kind':'bool'},{'kind':'i32'},{'kind':'i64'}): fail('INCOMPATIBLE_BUNDLE','Java external signature contract')
        result[signature]=binding;symbols.add(symbol)
    return records,result


def resolved_java_build(build,artifacts):
    """Context manager yielding a temporary verified classpath and bindings."""
    import contextlib
    import os
    import tempfile
    from pathlib import Path

    @contextlib.contextmanager
    def context():
        records,bindings=validate_java_build(build,artifacts)
        root=Path(__file__).resolve().parent.parent/'.agent-local'
        root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='java-classpath-',dir=root) as directory:
            paths=[]
            for i,record in enumerate(build['dependencies']):
                path=Path(directory)/(str(i)+'.jar');path.write_bytes(records[record['coordinate']]);paths.append(str(path))
            yield os.pathsep.join(paths),bindings
    return context()


def effect_manifest_from_build(build,program):
    """Derive the exact per-program adapter contract stored in source provenance."""
    if not isinstance(build,dict) or set(build)!={'system','dependencies','bindings'} or build['system'] not in ('maven','gradle','resolved') or not isinstance(build['bindings'],list): fail('INVALID_FORMAT','Java resolved build context')
    declarations={}
    for binding in build['bindings']:
        if not isinstance(binding,dict) or set(binding)!={'java','dependency','symbol','params','returns','artifactSha256','permission'} or not isinstance(binding['symbol'],str) or binding['symbol'] in declarations: fail('INVALID_FORMAT','Java external binding')
        declarations[binding['symbol']]={k:binding[k] for k in ('symbol','params','returns','artifactSha256','permission')}
    used=set();pending=[program['instructions']]
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if node.get('op')=='effectCall': used.add(node['symbol'])
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
    if not used<=set(declarations): fail('UNRESOLVED_BINDING','Java effect provenance')
    result={'format':'0.1','effects':[declarations[name] for name in sorted(used)]}
    from .effects_v02 import validate_effect_manifest
    validate_effect_manifest(program,result)
    return result
