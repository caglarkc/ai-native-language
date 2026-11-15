"""Experimental Swift multi-entry source with a shared project state."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_swift_v02 import emit_swift


def emit_swift_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_swift(entry['program'],global_manifest=manifest);match=re.search(r'\nprivate func (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','Swift emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Swift runtime mismatch')
            ids=set(re.findall(r'func (_f[0-9a-f]{32})\(',tail))
            if ids & function_ids: fail('CONFLICT','function identity collision')
            function_ids.update(ids);tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('public func run(', 'public func '+public+'(')
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key='String(decoding: ['+', '.join(str(x) for x in name.encode('utf-8'))+'], as: UTF8.self)'
        if kind=='bool': expression='.bool('+('true' if value else 'false')+')'
        elif kind=='bytes': expression='.bytes(['+', '.join(str(x) for x in value.units)+'])'
        elif kind=='unicode': expression='.unicode(['+', '.join(str(x) for x in value.points)+'])'
        elif kind=='f64': expression='.f64(0x'+format(value.bits,'016x')+')'
        elif kind=='bigint': expression='.bigint(BigInt("'+str(value)+'")!)'
        elif kind=='i32': expression='.i32('+('Int32.min' if value==-(1<<31) else str(value))+')'
        elif kind=='i64': expression='.i64('+('Int64.min' if value==-(1<<63) else str(value))+')'
        else: fail('UNSUPPORTED_FEATURE','Swift project global initializer')
        values.append(key+': '+expression)
    init='\npublic func newInitializedProject() throws -> ProjectState { return try ProjectState(['+', '.join(values)+']) }\n'
    return {'source':prefix+'\n'.join(parts)+init,'public':names,'status':'unverified'}
