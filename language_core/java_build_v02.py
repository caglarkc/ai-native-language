"""Pinned, caller-supplied Java classpath and explicit effect bindings.

This does not execute Maven/Gradle or download dependencies. Build systems must
supply their resolved artifacts and explicit adapters; javac only attributes
sources, with annotation processing disabled. External behavior is delegated.
"""
import hashlib
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath
from .codec import CoreError, fail

_COORD=re.compile(r'[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+:[A-Za-z0-9_.+\-]+(?::[A-Za-z0-9_.-]+)?\Z')
_JAVA=re.compile(r'((?:[A-Za-z_$][A-Za-z0-9_$]*\.)+[A-Za-z_$][A-Za-z0-9_$]*)\.([A-Za-z_$][A-Za-z0-9_$]*)\((?:(?:int|long|boolean)(?:,(?:int|long|boolean))*)?\)\Z')
_KIND={'int':'i32','long':'i64','boolean':'bool'}


def validate_java_build(build, artifacts, build_files=None):
    required={'system','dependencies','bindings'}
    if not isinstance(build,dict) or not required<=set(build) or set(build)-required-{'descriptor','resolution'} or build['system'] not in ('maven','gradle','resolved'): fail('INVALID_FORMAT','Java resolved build context')
    if 'descriptor' not in build and build_files is not None: fail('INVALID_FORMAT','unexpected Java build files')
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
    if 'resolution' in build: validate_resolution(build['resolution'],set(records))
    if 'descriptor' in build: validate_build_descriptor(build,build_files,set(records))
    result={};symbols=set()
    for binding in bindings:
        if not isinstance(binding,dict) or set(binding) not in ({'java','dependency','symbol','params','returns','artifactSha256','permission'},{'java','dependency','symbol','params','returns','artifactSha256','permission','javaReturns'}): fail('INVALID_FORMAT','Java external binding')
        if 'javaReturns' in binding and (binding['javaReturns']!='void' or binding['returns']!={'kind':'bool'}): fail('INVALID_FORMAT','Java void effect acknowledgement')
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



def validate_resolution(resolution,coordinates,source_paths=None):
    """Validate a caller-supplied resolved dependency graph and source roots.

    The graph is provenance supplied by the caller; it is not proof that a
    particular build tool evaluated its input correctly.
    """
    if not isinstance(resolution,dict) or set(resolution)!={'format','sourceRoots','direct','edges'} or resolution['format']!='0.1': fail('INVALID_FORMAT','Java resolved project model')
    roots=resolution['sourceRoots'];direct=resolution['direct'];edges=resolution['edges']
    if not isinstance(roots,list) or not 1<=len(roots)<=100 or not all(isinstance(root,str) and (root=='.' or root and not root.startswith('/') and '\\' not in root and all(part not in ('','.','..') for part in root.split('/'))) for root in roots) or roots!=sorted(set(roots)): fail('INVALID_FORMAT','Java source roots')
    if any(a=='.' or b.startswith(a+'/') for a in roots for b in roots if a!=b): fail('CONFLICT','overlapping Java source roots')
    if not isinstance(direct,list) or not all(isinstance(c,str) for c in direct) or direct!=sorted(set(direct)) or not set(direct)<=coordinates: fail('INVALID_FORMAT','Java direct dependencies')
    if not isinstance(edges,list) or len(edges)>10000: fail('INVALID_FORMAT','Java dependency graph')
    pairs=[];adj={name:[] for name in coordinates}
    for edge in edges:
        if not isinstance(edge,dict) or set(edge)!={'from','to'} or not isinstance(edge['from'],str) or not isinstance(edge['to'],str) or edge['from'] not in coordinates or edge['to'] not in coordinates or edge['from']==edge['to']: fail('INVALID_FORMAT','Java dependency edge')
        pair=(edge['from'],edge['to']);pairs.append(pair);adj[pair[0]].append(pair[1])
    if pairs!=sorted(set(pairs)): fail('INVALID_FORMAT','Java dependency edge order')
    reached=set();pending=list(direct)
    while pending:
        node=pending.pop()
        if node not in reached: reached.add(node);pending.extend(adj[node])
    if reached!=coordinates: fail('UNRESOLVED_BINDING','Java dependency graph has unreachable artifacts')
    if source_paths is not None:
        if any(not isinstance(path,str) or sum(root=='.' or path.startswith(root+'/') for root in roots)!=1 for path in source_paths): fail('UNRESOLVED_BINDING','Java source outside resolved roots')
    return resolution


def validate_build_descriptor(build,files,coordinates):
    descriptor=build['descriptor']
    if not isinstance(descriptor,dict) or set(descriptor)!={'kind','path','sha256'} or descriptor['kind'] not in ('maven-pom','gradle-lock') or not isinstance(files,dict): fail('INVALID_FORMAT','Java build descriptor')
    if (descriptor['kind'],build['system']) not in (('maven-pom','maven'),('gradle-lock','gradle')): fail('INVALID_FORMAT','Java build descriptor system')
    path=descriptor['path'];digest=descriptor['sha256']
    if not isinstance(path,str) or not path or PurePosixPath(path).is_absolute() or '\\' in path or any(part in ('','.','..') for part in path.split('/')): fail('INVALID_FORMAT','Java build descriptor path')
    raw=files.get(path)
    if set(files)!={path} or not isinstance(raw,bytes) or not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest) or hashlib.sha256(raw).hexdigest()!=digest: fail('INTEGRITY_FAILURE','Java build descriptor hash')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','Java build descriptor size')
    try: text=raw.decode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','Java build descriptor encoding')
    if descriptor['kind']=='maven-pom':
        if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper(): fail('UNSUPPORTED_FEATURE','Maven XML declarations')
        try: root=ET.fromstring(text)
        except ET.ParseError: fail('INVALID_FORMAT','Maven POM')
        def local(tag): return tag.rsplit('}',1)[-1]
        namespace=root.tag.split('}',1)[0][1:] if root.tag.startswith('{') else ''
        if local(root.tag)!='project' or namespace not in ('','http://maven.apache.org/POM/4.0.0'): fail('INVALID_FORMAT','Maven POM root')
        if any((element.tag.split('}',1)[0][1:] if element.tag.startswith('{') else '')!=namespace for element in root.iter()): fail('UNSUPPORTED_FEATURE','foreign Maven XML namespace')
        children={}
        for child in root:
            name=local(child.tag)
            if name in children: fail('INVALID_FORMAT','duplicate Maven POM section')
            children[name]=child
        if any(name in children for name in ('parent','dependencyManagement','profiles','modules')): fail('UNSUPPORTED_FEATURE','Maven inherited or conditional dependencies')
        dependencies=children.get('dependencies');direct=set()
        if dependencies is not None:
            for item in dependencies:
                if local(item.tag)!='dependency': fail('INVALID_FORMAT','Maven dependency')
                fields={}
                for child in item:
                    name=local(child.tag)
                    if len(child): fail('UNSUPPORTED_FEATURE','nested Maven dependency field')
                    if name in fields: fail('INVALID_FORMAT','duplicate Maven dependency field')
                    fields[name]=(child.text or '').strip()
                if set(fields)-{'groupId','artifactId','version','classifier','type','scope'} or fields.get('type','jar')!='jar' or fields.get('scope','compile')!='compile': fail('UNSUPPORTED_FEATURE','Maven dependency form')
                coordinate=':'.join(fields.get(name,'') for name in ('groupId','artifactId','version'))
                if fields.get('classifier'): coordinate+=':'+fields['classifier']
                if not _COORD.fullmatch(coordinate) or coordinate in direct: fail('UNSUPPORTED_FEATURE','Maven unresolved dependency')
                direct.add(coordinate)
        if not direct<=coordinates: fail('UNRESOLVED_BINDING','Maven direct dependency missing from classpath')
        if 'resolution' in build and set(build['resolution'].get('direct',[]))!=direct: fail('INCOMPATIBLE_BUNDLE','Maven direct dependency graph')
    else:
        locked=set();empty_compile=False
        for raw_line in text.splitlines():
            line=raw_line.strip()
            if not line or line.startswith('#'): continue
            if line.startswith('empty='):
                configs=line[6:].split(',')
                if any(not c or not re.fullmatch(r'[A-Za-z0-9_.-]+',c) for c in configs): fail('INVALID_FORMAT','Gradle empty configurations')
                if 'compileClasspath' in configs: empty_compile=True
                continue
            if line.count('=')!=1: fail('INVALID_FORMAT','Gradle lock line')
            coordinate,configurations=line.split('=',1);configs=configurations.split(',')
            if not _COORD.fullmatch(coordinate) or len(coordinate.split(':'))!=3 or any(not c or not re.fullmatch(r'[A-Za-z0-9_.-]+',c) for c in configs): fail('UNSUPPORTED_FEATURE','Gradle lock entry')
            if 'compileClasspath' in configs:
                if coordinate in locked: fail('INVALID_FORMAT','duplicate Gradle lock entry')
                locked.add(coordinate)
        if locked!=coordinates or empty_compile and locked: fail('INCOMPATIBLE_BUNDLE','Gradle compile classpath lock')


def resolved_java_build(build,artifacts,build_files=None):
    """Context manager yielding a temporary verified classpath and bindings."""
    import contextlib
    import os
    import tempfile
    from pathlib import Path

    @contextlib.contextmanager
    def context():
        records,bindings=validate_java_build(build,artifacts,build_files)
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
    required={'system','dependencies','bindings'}
    if not isinstance(build,dict) or not required<=set(build) or set(build)-required-{'descriptor','resolution'} or build['system'] not in ('maven','gradle','resolved') or not isinstance(build['bindings'],list): fail('INVALID_FORMAT','Java resolved build context')
    declarations={}
    for binding in build['bindings']:
        if not isinstance(binding,dict) or set(binding) not in ({'java','dependency','symbol','params','returns','artifactSha256','permission'},{'java','dependency','symbol','params','returns','artifactSha256','permission','javaReturns'}) or not isinstance(binding['symbol'],str) or binding['symbol'] in declarations: fail('INVALID_FORMAT','Java external binding')
        if 'javaReturns' in binding and (binding['javaReturns']!='void' or binding['returns']!={'kind':'bool'}): fail('INVALID_FORMAT','Java void effect acknowledgement')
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
