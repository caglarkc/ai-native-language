"""Experimental Swift multi-entry source with a shared project state."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_swift_v02 import emit_swift
from .schema_v02 import materialize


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
    def swift(value): return 'String(decoding: ['+', '.join(str(x) for x in value.encode('utf-8'))+'], as: UTF8.self)'
    classes={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own)
    api=['public func objectHandle(_ state:ProjectState,_ object:Obj) throws -> ObjectHandle { guard state.heap.objects[ObjectIdentifier(object)] === object else { throw VMError.thrown("INVALID_INPUT") }; return ObjectHandle(state.heap,object) }', 'public func newObject(_ state:ProjectState,_ kind:String,_ fields:[String:Value]) throws -> ObjectHandle {']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','f64','unicode') or t.nullable for t in fields.values()): continue
        keys=', '.join(swift(name) for name in fields)
        api.append('  if kind == '+swift(cid)+' { guard Set(fields.keys)==Set<String>(['+keys+']) else { throw VMError.thrown("INVALID_INPUT") }')
        for name,t in fields.items():
            if t.kind=='unicode': api.append('    guard case let .unicode(value)? = fields['+swift(name)+'], let value=value, value.count<=1000000, value.allSatisfy({ $0>=0 && $0<=1114111 }) else { throw VMError.thrown("INVALID_INPUT") }')
            else: api.append('    guard case .'+t.kind+'? = fields['+swift(name)+'] else { throw VMError.thrown("INVALID_INPUT") }')
        api.append('    guard let object=try state.heap.allocate(kind,fields) else { throw VMError.thrown("INVALID_INPUT") }; return ObjectHandle(state.heap,object) }')
    api.extend(['  throw VMError.thrown("UNSUPPORTED_OBJECT_CLASS")','}', 'public func objectFields(_ state:ProjectState,_ handle:ObjectHandle) throws -> [String:Value] { guard handle.owner === state.heap else { throw VMError.thrown("INVALID_INPUT") }; return handle.value.fields }'])
    init='\npublic func newInitializedProject() throws -> ProjectState { return try ProjectState(['+(', '.join(values) if values else ':')+']) }\n'
    return {'source':prefix+'\n'.join(parts)+'\n'.join(api)+init,'public':names,'status':'unverified'}
