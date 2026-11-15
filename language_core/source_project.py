"""Explicit source-project manifest and conservative import dispatch.

This is not a project/build importer: the current implementations accept exactly
one source and only their documented language subsets. Every source is bound by
bytes and digest before invoking a frontend; unsupported profiles fail closed.
"""
import hashlib
import re
from pathlib import PurePosixPath
from .codec import canonical, fail
from .import_java import import_java as java01
from .import_java_v02 import import_java as java02
from .import_python import import_python as python01
from .import_python_v02 import import_python as python_heap02
from .import_python_str_v02 import import_python as python_unicode02
from .import_c import import_c

_HASH=re.compile(r'[0-9a-f]{64}\Z')
_PROFILES={
    ('java','0.1','java-scalar'): 'Java single-file bound scalar subset',
    ('java','0.2','java-region'): 'Java single-file bound region subset',
    ('python','0.1','python-portable'): 'Python portable numeric bridge subset',
    ('python','0.2','python-heap'): 'Python explicit heap runtime subset',
    ('python','0.2','python-unicode'): 'Python Unicode string subset',
    ('c','0.1','c-scalar'): 'C clang-bound scalar subset',
    ('cpp','0.1','cpp-scalar'): 'C++ clang-bound scalar subset',
}
def _size(value):
    try: return len(value.encode('utf-8'))
    except UnicodeError: fail('INVALID_FORMAT','source manifest Unicode')

_LANGUAGES=('javascript','python','typescript','java','csharp','cpp','c','rust','php','go','kotlin','lua','amd64-sysv','swift','ruby','dart','r')


def capabilities():
    return [{'language':name,'profiles':[{'semantic':semantic,'profile':profile,'status':'experimental','verified':False}
             for language,semantic,profile in sorted(_PROFILES) if language==name]} for name in _LANGUAGES]


def validate_manifest(manifest, sources):
    if not isinstance(manifest,dict) or set(manifest)!={'format','language','semantic','profile','entry','sources'}: fail('INVALID_FORMAT','source manifest fields')
    if manifest['format']!='0.1': fail('UNSUPPORTED_VERSION','source manifest')
    language=manifest['language'];semantic=manifest['semantic'];profile=manifest['profile'];entry=manifest['entry']
    if not all(isinstance(x,str) for x in (language,semantic,profile)): fail('INVALID_FORMAT','source profile')
    if (language,semantic,profile) not in _PROFILES: fail('UNSUPPORTED_FEATURE','source profile unavailable')
    if entry is not None and (not isinstance(entry,str) or not entry or _size(entry)>4096): fail('INVALID_FORMAT','source entry')
    if entry is not None and (language,semantic,profile) not in (('java','0.2','java-region'),('python','0.2','python-unicode')): fail('UNSUPPORTED_FEATURE','entry selection for profile')
    records=manifest['sources']
    if not isinstance(records,list) or not records or len(records)>10000 or not isinstance(sources,dict): fail('INVALID_FORMAT','source records')
    names=[];total=0
    for record in records:
        if not isinstance(record,dict) or set(record)!={'path','sha256'}: fail('INVALID_FORMAT','source record')
        name=record['path'];digest=record['sha256']
        if not isinstance(name,str) or not name or _size(name)>4096 or '\\' in name or '\x00' in name: fail('INVALID_FORMAT','source path')
        path=PurePosixPath(name)
        if path.is_absolute() or any(part in ('.','..','') for part in name.split('/')) or path.as_posix()!=name: fail('INVALID_FORMAT','source path')
        if not isinstance(digest,str) or not _HASH.fullmatch(digest): fail('INVALID_FORMAT','source hash')
        raw=sources.get(name)
        if not isinstance(raw,bytes): fail('UNRESOLVED_BINDING','source artifact missing')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','source size')
        if hashlib.sha256(raw).hexdigest()!=digest: fail('INTEGRITY_FAILURE','source artifact hash')
        names.append(name)
    if names!=sorted(set(names)) or set(sources)!=set(names): fail('INVALID_FORMAT','source set or ordering')
    if len(records)!=1: fail('UNSUPPORTED_FEATURE','multi-file source project')
    return hashlib.sha256(canonical(manifest)).hexdigest()


def import_project(manifest,sources,*,program_id=None,java=None,clang=None):
    manifest_hash=validate_manifest(manifest,sources)
    language=manifest['language'];semantic=manifest['semantic'];profile=manifest['profile'];record=manifest['sources'][0]
    try: source=sources[record['path']].decode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','source is not UTF-8')
    filename=PurePosixPath(record['path']).name
    if (language,semantic,profile)==('java','0.1','java-scalar'): program=java01(source,filename,java=java,program_id=program_id)
    elif (language,semantic,profile)==('java','0.2','java-region'): program=java02(source,filename,java=java,program_id=program_id,entry_signature=manifest['entry'])
    elif (language,semantic,profile)==('python','0.1','python-portable'): program=python01(source,program_id=program_id)
    elif (language,semantic,profile)==('python','0.2','python-heap'): program=python_heap02(source,program_id=program_id)
    elif (language,semantic,profile)==('python','0.2','python-unicode'): program=python_unicode02(source,program_id=program_id,entry_name=manifest['entry'])
    else: program=import_c(source,clang=clang,program_id=program_id,language=language)
    return {'program':program,'sourceManifestHash':manifest_hash,'semantic':semantic,'profile':profile,'status':'unverified'}


def import_package(source_manifest,sources,package_manifest,core,artifacts,*,program_id=None,java=None,clang=None):
    """Import and encode P with explicit package binding; source R is not stored.

    The returned source-manifest hash is separate metadata, not embedded in the
    package and not an attestation of source/semantic equivalence.
    """
    from .package import write_package as write01
    from .package_v02 import write_package as write02
    imported=import_project(source_manifest,sources,program_id=program_id,java=java,clang=clang)
    writer=write01 if imported['semantic']=='0.1' else write02
    package=writer(imported['program'],package_manifest,core,artifacts)
    return {'package':package,'sha256':hashlib.sha256(package).hexdigest(),
            'sourceManifestHash':imported['sourceManifestHash'],'status':'unverified'}
