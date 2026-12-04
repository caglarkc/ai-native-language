"""Explicit source-project manifest and conservative import dispatch.

This is not a complete project/build importer: profiles accept only documented
subsets; Java can attribute one selected class against multiple source units. Every source is bound by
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
from .import_c_v02 import import_c as import_c02
from .import_javascript_ast_v02 import import_javascript
from .import_typescript_v02 import import_typescript
from .import_go_v02 import import_go
from .import_ruby_v02 import import_ruby
from .import_swift_v02 import import_swift
from .import_dart_v02 import import_dart
from .import_syntax_v02 import import_syntax
from .import_r_v02 import import_r
from .import_amd64_v02 import import_amd64

_HASH=re.compile(r'[0-9a-f]{64}\Z')
_PROFILES={
    ('amd64-sysv','0.2','amd64-register'): 'AMD64 SysV straight-line register subset',
    ('r','0.2','r-i32-syntax'): 'R numeric/logical syntactic subset',
    ('csharp','0.2','csharp-scalar-syntax'): 'C# syntactic primitive subset',
    ('kotlin','0.2','kotlin-scalar-syntax'): 'Kotlin syntactic primitive subset',
    ('rust','0.2','rust-scalar-syntax'): 'Rust syntactic primitive subset',
    ('php','0.2','php-scalar-syntax'): 'PHP 64-bit syntactic primitive subset',
    ('lua','0.2','lua-scalar-syntax'): 'Lua 64-bit syntactic primitive subset',
    ('dart','0.2','dart-vm-scalar'): 'Dart VM analyzer-bound scalar subset',
    ('swift','0.2','swift-scalar'): 'Swift typed AST scalar subset',
    ('ruby','0.2','ruby-i32'): 'Ripper-bound closed-world Ruby i32/boolean subset',
    ('go','0.2','go-byte-string'): 'Go scalar and byte-string subset; explicit bounded byte values',
    ('go','0.2','go-scalar'): 'Go typed scalar single-file subset',
    ('typescript','0.2','typescript-i32'): 'TypeScript-checked i32/boolean function subset',
    ('typescript','0.2','typescript-f64'): 'TypeScript-checked binary64 function subset',
    ('typescript','0.2','typescript-date-clock'): 'TypeScript locked Date intrinsic with explicit clock effect',
    ('typescript','0.2','typescript-date-realm'): 'TypeScript locked Date constructor with dynamic setter realm subset',
    ('typescript','0.2','typescript-date-utc'): 'TypeScript locked Date intrinsic numeric timestamp subset',
    ('javascript','0.2','javascript-f64'): 'JavaScript Acorn-bound binary64 function subset',
    ('javascript','0.2','javascript-tonumber'): 'JavaScript experimental ToNumber function subset',
    ('javascript','0.2','javascript-date-clock'): 'JavaScript locked Date intrinsic with explicit clock effect',
    ('javascript','0.2','javascript-date-realm'): 'JavaScript locked Date constructor with dynamic setter realm subset',
    ('javascript','0.2','javascript-date-utc'): 'JavaScript locked Date intrinsic numeric timestamp subset',
    ('javascript','0.2','javascript-i32'): 'JavaScript Acorn-bound i32/boolean function subset',
    ('java','0.1','java-scalar'): 'Java single-file bound scalar subset',
    ('java','0.2','java-region'): 'Java single-file bound region subset',
    ('python','0.1','python-portable'): 'Python portable numeric bridge subset',
    ('python','0.2','python-heap'): 'Python explicit heap runtime subset',
    ('python','0.2','python-unicode'): 'Python Unicode string subset',
    ('c','0.2','c-region'): 'C clang-bound direct region scalar subset',
    ('cpp','0.2','cpp-region'): 'C++ clang-bound direct region scalar subset',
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
    if not isinstance(manifest,dict) or not {'format','language','semantic','profile','entry','sources'} <= set(manifest) or set(manifest)-{'format','language','semantic','profile','entry','entrySource','librarySource','rootSource','rustSourceMode','rustProjectHandles','cProjectHandles','cNominalNamespace','cProjectAggregateOwnership','cBoxedFields','rustNominalNamespace','rustUsizeBits','rWarningEffect','signature','bundleSignatures','sources'}: fail('INVALID_FORMAT','source manifest fields')
    if manifest['format']!='0.1': fail('UNSUPPORTED_VERSION','source manifest')
    language=manifest['language'];semantic=manifest['semantic'];profile=manifest['profile'];entry=manifest['entry']
    if not all(isinstance(x,str) for x in (language,semantic,profile)): fail('INVALID_FORMAT','source profile')
    if (language,semantic,profile) not in _PROFILES: fail('UNSUPPORTED_FEATURE','source profile unavailable')
    if 'rWarningEffect' in manifest and ((language,semantic,profile)!=('r','0.2','r-i32-syntax') or not isinstance(manifest['rWarningEffect'],str) or not manifest['rWarningEffect'] or _size(manifest['rWarningEffect'])>4096): fail('INVALID_FORMAT','R warning effect symbol')
    if 'cBoxedFields' in manifest and ((language,semantic,profile) not in (('c','0.2','c-region'),('cpp','0.2','cpp-region')) or 'cNominalNamespace' not in manifest or not isinstance(manifest['cBoxedFields'],list) or len(manifest['cBoxedFields'])>1000 or any(not isinstance(x,str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*',x) for x in manifest['cBoxedFields']) or manifest['cBoxedFields']!=sorted(set(manifest['cBoxedFields']))): fail('INVALID_FORMAT','C boxed field policy')
    if 'cProjectAggregateOwnership' in manifest and ((language,semantic,profile) not in (('c','0.2','c-region'),('cpp','0.2','cpp-region')) or type(manifest['cProjectAggregateOwnership']) is not bool or manifest['cProjectAggregateOwnership'] and manifest.get('cProjectHandles') is not True): fail('INVALID_FORMAT','C aggregate ownership policy')
    if 'cNominalNamespace' in manifest and ((language,semantic,profile) not in (('c','0.2','c-region'),('cpp','0.2','cpp-region')) or manifest.get('cProjectHandles') is not True or not isinstance(manifest['cNominalNamespace'],str) or not manifest['cNominalNamespace'] or _size(manifest['cNominalNamespace'])>4096): fail('INVALID_FORMAT','C nominal namespace')
    if 'cProjectHandles' in manifest and ((language,semantic,profile) not in (('c','0.2','c-region'),('cpp','0.2','cpp-region')) or type(manifest['cProjectHandles']) is not bool): fail('INVALID_FORMAT','C project handle mode')
    if 'rustUsizeBits' in manifest and ((language,semantic,profile)!=('rust','0.2','rust-scalar-syntax') or type(manifest['rustUsizeBits']) is not int or manifest['rustUsizeBits'] not in (32,64)): fail('INVALID_FORMAT','Rust usize target width')
    if entry is not None and (not isinstance(entry,str) or not entry or _size(entry)>4096): fail('INVALID_FORMAT','source entry')
    if entry is not None and (language,semantic,profile) not in (('java','0.2','java-region'),('python','0.2','python-unicode'),('javascript','0.2','javascript-i32'),('javascript','0.2','javascript-f64'),('javascript','0.2','javascript-tonumber'),('javascript','0.2','javascript-date-utc'),('javascript','0.2','javascript-date-clock'),('javascript','0.2','javascript-date-realm'),('typescript','0.2','typescript-i32'),('typescript','0.2','typescript-f64'),('typescript','0.2','typescript-date-utc'),('typescript','0.2','typescript-date-clock'),('typescript','0.2','typescript-date-realm'),('c','0.2','c-region'),('cpp','0.2','cpp-region'),('go','0.2','go-scalar'),('go','0.2','go-byte-string'),('ruby','0.2','ruby-i32'),('swift','0.2','swift-scalar'),('dart','0.2','dart-vm-scalar'),('csharp','0.2','csharp-scalar-syntax'),('kotlin','0.2','kotlin-scalar-syntax'),('rust','0.2','rust-scalar-syntax'),('php','0.2','php-scalar-syntax'),('lua','0.2','lua-scalar-syntax'),('r','0.2','r-i32-syntax'),('amd64-sysv','0.2','amd64-register')): fail('UNSUPPORTED_FEATURE','entry selection for profile')
    if (language,semantic,profile) in (('javascript','0.2','javascript-i32'),('javascript','0.2','javascript-f64'),('javascript','0.2','javascript-tonumber'),('javascript','0.2','javascript-date-utc'),('javascript','0.2','javascript-date-clock'),('javascript','0.2','javascript-date-realm'),('ruby','0.2','ruby-i32'),('lua','0.2','lua-scalar-syntax'),('r','0.2','r-i32-syntax'),('amd64-sysv','0.2','amd64-register')):
        if 'signature' not in manifest: fail('INVALID_FORMAT','source signature required')
    elif 'signature' in manifest: fail('UNSUPPORTED_FEATURE','source signature for profile')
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
    entry_source=manifest.get('entrySource')
    if entry_source is not None and (not isinstance(entry_source,str) or entry_source not in names): fail('INVALID_FORMAT','entry source')
    if len(records)>1:
        if (language,semantic,profile) not in (('java','0.2','java-region'),('go','0.2','go-scalar'),('go','0.2','go-byte-string'),('csharp','0.2','csharp-scalar-syntax'),('ruby','0.2','ruby-i32'),('swift','0.2','swift-scalar'),('dart','0.2','dart-vm-scalar'),('kotlin','0.2','kotlin-scalar-syntax'),('php','0.2','php-scalar-syntax'),('lua','0.2','lua-scalar-syntax'),('r','0.2','r-i32-syntax'),('rust','0.2','rust-scalar-syntax'),('amd64-sysv','0.2','amd64-register'),('c','0.2','c-region'),('cpp','0.2','cpp-region')): fail('UNSUPPORTED_FEATURE','multi-file source project profile unavailable')
        if len(records)>100: fail('RESOURCE_LIMIT','source count')
        if entry_source is None: fail('INVALID_FORMAT','entry source required')
        if language=='java':
            basenames=[PurePosixPath(name).name for name in names]
            if len(set(basenames))!=len(basenames): fail('INVALID_FORMAT','duplicate Java filename')
    elif entry_source is not None and entry_source!=names[0]: fail('INVALID_FORMAT','entry source')
    if 'librarySource' in manifest and (language!='dart' or len(records)<2 or manifest['librarySource'] not in names): fail('INVALID_FORMAT','Dart library source')
    if language=='dart' and len(records)>1 and 'librarySource' not in manifest: fail('INVALID_FORMAT','Dart library source required')
    if 'rootSource' in manifest and (language!='rust' or len(records)<2 or manifest['rootSource'] not in names): fail('INVALID_FORMAT','Rust root source')
    if language=='rust' and len(records)>1 and 'rootSource' not in manifest: fail('INVALID_FORMAT','Rust root source required')
    if 'rustSourceMode' in manifest and (language!='rust' or len(records)<2 or manifest['rustSourceMode'] not in ('include','modules')): fail('INVALID_FORMAT','Rust source mode')
    if 'rustProjectHandles' in manifest and (language!='rust' or type(manifest['rustProjectHandles']) is not bool or len(records)>1 and manifest.get('rustSourceMode','include')!='include'): fail('INVALID_FORMAT','Rust project handle mode')
    if 'rustNominalNamespace' in manifest and (language!='rust' or not isinstance(manifest['rustNominalNamespace'],str) or not re.fullmatch(r'[0-9a-f]{64}',manifest['rustNominalNamespace']) or len(records)>1 and manifest.get('rustSourceMode','include')!='include'): fail('INVALID_FORMAT','Rust nominal namespace')
    if 'bundleSignatures' in manifest and (language!='amd64-sysv' or len(records)<2 or not isinstance(manifest['bundleSignatures'],dict) or set(manifest['bundleSignatures'])!=set(names)): fail('INVALID_FORMAT','assembly bundle signatures')
    if language=='amd64-sysv' and len(records)>1 and ('bundleSignatures' not in manifest or manifest['bundleSignatures'].get(entry_source)!=manifest['signature']): fail('INVALID_FORMAT','assembly bundle signatures required')
    return hashlib.sha256(canonical(manifest)).hexdigest()


def import_project(manifest,sources,*,program_id=None,java=None,clang=None,symbol_metadata=None):
    manifest_hash=validate_manifest(manifest,sources)
    language=manifest['language'];semantic=manifest['semantic'];profile=manifest['profile'];record=next(r for r in manifest['sources'] if r['path']==manifest.get('entrySource',manifest['sources'][0]['path']))
    try: source=sources[record['path']].decode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','source is not UTF-8')
    filename=PurePosixPath(record['path']).name
    if (language,semantic,profile)==('amd64-sysv','0.2','amd64-register') and len(manifest['sources'])>1:
        from .import_amd64_project_v02 import import_amd64_bundle
        try: context={r['path']:sources[r['path']].decode('ascii') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','assembly context is not ASCII')
        program=import_amd64_bundle(context,signatures=manifest['bundleSignatures'],entry_source=record['path'],entry_name=manifest['entry'],program_id=program_id,clang=clang)
    elif (language,semantic,profile)==('amd64-sysv','0.2','amd64-register'): program=import_amd64(source,signature=manifest['signature'],program_id=program_id,entry_name=manifest['entry'],clang=clang)
    elif (language,semantic,profile)==('r','0.2','r-i32-syntax') and len(manifest['sources'])>1:
        from .import_r_project_v02 import import_r_bundle
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','R context is not UTF-8')
        program=import_r_bundle(context,entry_source=record['path'],entry_name=manifest['entry'],signature=manifest['signature'],program_id=program_id,warning_symbol=manifest.get('rWarningEffect'))
    elif (language,semantic,profile)==('r','0.2','r-i32-syntax'): program=import_r(source,signature=manifest['signature'],program_id=program_id,entry_name=manifest['entry'],warning_symbol=manifest.get('rWarningEffect'))
    elif (language,semantic,profile)==('csharp','0.2','csharp-scalar-syntax') and len(manifest['sources'])>1:
        from .import_csharp_project_v02 import import_csharp_partial
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','C# context is not UTF-8')
        program=import_csharp_partial(context,entry_source=record['path'],entry_name=manifest['entry'],program_id=program_id)
    elif semantic=='0.2' and profile==language+'-scalar-syntax' and language in ('kotlin','php','lua') and len(manifest['sources'])>1:
        from .import_syntax_project_v02 import import_syntax_bundle
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','source bundle is not UTF-8')
        program=import_syntax_bundle(context,language=language,entry_source=record['path'],entry_name=manifest['entry'],signature=manifest.get('signature'),program_id=program_id)
    elif (language,semantic,profile)==('rust','0.2','rust-scalar-syntax') and len(manifest['sources'])>1:
        from .import_rust_project_v02 import import_rust_include,import_rust_modules
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','Rust context is not UTF-8')
        importer=import_rust_modules if manifest.get('rustSourceMode')=='modules' else import_rust_include
        options={'rust_usize_bits':manifest.get('rustUsizeBits')}
        if importer is import_rust_include: options.update({'project_handles':manifest.get('rustProjectHandles',False),'nominal_namespace':manifest.get('rustNominalNamespace')})
        program=importer(context,root_source=manifest['rootSource'],entry_source=record['path'],entry_name=manifest['entry'],program_id=program_id,**options)
    elif semantic=='0.2' and profile==language+'-scalar-syntax' and language in ('csharp','kotlin','rust','php','lua'): program=import_syntax(source,language=language,program_id=program_id,entry_name=manifest['entry'],signature=manifest.get('signature'),project_handles=manifest.get('rustProjectHandles',False),nominal_namespace=manifest.get('rustNominalNamespace'),rust_usize_bits=manifest.get('rustUsizeBits'))
    elif (language,semantic,profile)==('dart','0.2','dart-vm-scalar') and len(manifest['sources'])>1:
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','Dart context is not UTF-8')
        program=import_dart(source,program_id=program_id,entry_name=manifest['entry'],source_context=context,library_source=manifest['librarySource'],entry_source=record['path'])
    elif (language,semantic,profile)==('dart','0.2','dart-vm-scalar'): program=import_dart(source,program_id=program_id,entry_name=manifest['entry'])
    elif (language,semantic,profile)==('swift','0.2','swift-scalar') and len(manifest['sources'])>1:
        from .import_swift_project_v02 import import_swift_bundle
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','Swift context is not UTF-8')
        program=import_swift_bundle(context,entry_source=record['path'],entry_name=manifest['entry'],program_id=program_id)
    elif (language,semantic,profile)==('swift','0.2','swift-scalar'): program=import_swift(source,program_id=program_id,entry_name=manifest['entry'])
    elif (language,semantic,profile)==('ruby','0.2','ruby-i32') and len(manifest['sources'])>1:
        from .import_ruby_project_v02 import import_ruby_bundle
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','Ruby context is not UTF-8')
        program=import_ruby_bundle(context,entry_source=record['path'],entry_name=manifest['entry'],signature=manifest['signature'],program_id=program_id)
    elif (language,semantic,profile)==('ruby','0.2','ruby-i32'): program=import_ruby(source,signature=manifest['signature'],program_id=program_id,entry_name=manifest['entry'])
    elif language=='go' and semantic=='0.2' and profile in ('go-scalar','go-byte-string'):
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','Go context is not UTF-8')
        program=import_go(source,program_id=program_id,entry_name=manifest['entry'],byte_strings=profile=='go-byte-string',source_context=context if len(context)>1 else None,entry_source=record['path'] if len(context)>1 else None,symbol_metadata=symbol_metadata)
    elif language=='typescript' and semantic=='0.2' and profile in ('typescript-i32','typescript-f64','typescript-date-utc','typescript-date-clock','typescript-date-realm'): program=import_typescript(source,program_id=program_id,entry_name=manifest['entry'],number_profile='f64' if profile=='typescript-f64' else 'i32',date_profile='realm-utc' if profile=='typescript-date-realm' else 'locked-utc-clock' if profile=='typescript-date-clock' else 'locked-utc' if profile=='typescript-date-utc' else 'closed',numeric_coercion='extended' if profile in ('typescript-date-utc','typescript-date-clock','typescript-date-realm') else 'closed')
    elif language=='javascript' and semantic=='0.2' and profile in ('javascript-i32','javascript-f64','javascript-tonumber','javascript-date-utc','javascript-date-clock','javascript-date-realm'): program=import_javascript(source,signature=manifest['signature'],program_id=program_id,entry_name=manifest['entry'],numeric_coercion='extended' if profile in ('javascript-tonumber','javascript-date-utc','javascript-date-clock','javascript-date-realm') else 'closed',date_profile='realm-utc' if profile=='javascript-date-realm' else 'locked-utc-clock' if profile=='javascript-date-clock' else 'locked-utc' if profile=='javascript-date-utc' else 'closed')
    elif (language,semantic,profile)==('java','0.1','java-scalar'): program=java01(source,filename,java=java,program_id=program_id)
    elif (language,semantic,profile)==('java','0.2','java-region'):
        try: context={PurePosixPath(r['path']).name:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','Java context is not UTF-8')
        program=java02(source,filename,java=java,program_id=program_id,entry_signature=manifest['entry'],source_context=context)
    elif (language,semantic,profile)==('python','0.1','python-portable'): program=python01(source,program_id=program_id)
    elif (language,semantic,profile)==('python','0.2','python-heap'): program=python_heap02(source,program_id=program_id)
    elif (language,semantic,profile)==('python','0.2','python-unicode'): program=python_unicode02(source,program_id=program_id,entry_name=manifest['entry'])
    elif semantic=='0.2' and language in ('c','cpp') and len(manifest['sources'])>1:
        from .import_c_project_v02 import import_c_translation_units
        try: context={r['path']:sources[r['path']].decode('utf-8') for r in manifest['sources']}
        except UnicodeError: fail('INVALID_FORMAT','C context is not UTF-8')
        program=import_c_translation_units(context,language=language,entry_source=record['path'],entry_name=manifest['entry'],program_id=program_id,clang=clang,project_handles=manifest.get('cProjectHandles',False),nominal_namespace=manifest.get('cNominalNamespace'),aggregate_ownership=manifest.get('cProjectAggregateOwnership',False),boxed_fields=manifest.get('cBoxedFields'))
    elif semantic=='0.2' and language in ('c','cpp'): program=import_c02(source,clang=clang,program_id=program_id,language=language,entry_name=manifest['entry'],project_handles=manifest.get('cProjectHandles',False),nominal_namespace=manifest.get('cNominalNamespace'),aggregate_ownership=manifest.get('cProjectAggregateOwnership',False),boxed_fields=manifest.get('cBoxedFields'))
    else: program=import_c(source,clang=clang,program_id=program_id,language=language)
    if language=='go' and symbol_metadata is not None and len(manifest['sources'])==1:
        for symbol in symbol_metadata.values(): symbol['source']=record['path']
    return {'program':program,'sourceManifestHash':manifest_hash,'semantic':semantic,'profile':profile,'entrySource':record['path'],'scope':('multi-class-static-subset' if len(manifest['sources'])>1 else 'selected-class-only') if language=='java' and semantic=='0.2' else 'multi-file-package-subset' if language=='go' and len(manifest['sources'])>1 else 'multi-file-partial-class-syntax-subset' if language=='csharp' and len(manifest['sources'])>1 else 'multi-file-function-bundle-subset' if language in ('ruby','swift','kotlin','php','lua','r') and len(manifest['sources'])>1 else 'multi-file-part-library-subset' if language=='dart' and len(manifest['sources'])>1 else ('multi-file-module-syntax-subset' if manifest.get('rustSourceMode')=='modules' else 'multi-file-include-syntax-subset') if language=='rust' and len(manifest['sources'])>1 else 'multi-file-independent-register-bundle' if language=='amd64-sysv' and len(manifest['sources'])>1 else 'multi-file-external-function-subset' if language in ('c','cpp') and len(manifest['sources'])>1 else 'single-file-subset','status':'unverified'}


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
