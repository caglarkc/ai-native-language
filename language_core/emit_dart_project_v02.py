"""Experimental Dart VM multi-entry source with a shared project state."""
import hashlib
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_dart_v02 import emit_dart
from .schema_v02 import materialize


def emit_dart_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix;klass='Program_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_dart(entry['program'],global_manifest=manifest);marker='class Program { late Heap _heap;'
            if source.count(marker)!=1: fail('INVALID_PROGRAM','Dart emitter layout')
            head,tail=source.split(marker,1)
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Dart runtime mismatch')
            tail='class '+klass+' { late Heap _heap;'+tail
            wrapper='\nMap<String,Object?> run(';position=tail.rfind(wrapper)
            if position<0: fail('INVALID_PROGRAM','Dart wrapper layout')
            tail=tail[:position]+tail[position:].replace(wrapper,'\nMap<String,Object?> '+public+'(',1).replace('=> Program().run(', '=> '+klass+'().run(',1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];raw=name.encode('utf-16-le');key='String.fromCharCodes(['+', '.join(str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'])'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='<int>['+', '.join(str(x) for x in value.units)+']'
        elif kind=='unicode': expression='<int>['+', '.join(str(x) for x in value.points)+']'
        elif kind=='f64': expression='F64(0x'+format(value.bits,'016x')[:8]+',0x'+format(value.bits,'016x')[8:]+')'
        elif kind=='bigint': expression='BigInt.parse("'+str(value)+'")'
        elif kind in ('i32','i64'): expression='(-9223372036854775807-1)' if value==-(1<<63) else str(value)
        else: fail('UNSUPPORTED_FEATURE','Dart project global initializer')
        values.append(key+': '+expression)
    def dart(value):
        raw=value.encode('utf-16-le','surrogatepass')
        return 'String.fromCharCodes(['+', '.join(str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'])'
    classes={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own)
    api=['Object? _objectFieldValue(String kind,Object? value) { if(kind=="bool" && value is bool) return value; if(kind=="i32" && value is int && value>=-2147483648 && value<=2147483647) return value; if(kind=="i64" && value is int) return value; if(kind=="bigint" && value is BigInt) return _big(value); if(kind=="f64" && value is F64) return value; if(kind=="unicode" && value is List<int> && value.length<=1000000 && value.every((x)=>x>=0 && x<=1114111)) return List<int>.unmodifiable(value); throw ArgumentError("invalid object field"); }', 'ObjectHandle newObject(ProjectState state,String kind,Map<String,Object?> fields) {']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode') or t.nullable for t in fields.values()): continue
        keys=', '.join(dart(name) for name in fields);checks=', '.join(dart(name)+': _objectFieldValue('+dart(t.kind)+',fields['+dart(name)+'])' for name,t in fields.items())
        api.append('  if(kind=='+dart(cid)+') { if(fields.length!='+str(len(fields))+' || !fields.keys.toSet().containsAll(<String>{'+keys+'})) throw ArgumentError("invalid object fields"); return ObjectHandle._(state.heap,state.heap.allocate(kind,<String,Object?>{'+checks+'})); }')
    api.extend(['  throw ArgumentError("unsupported object class");','}', 'Map<String,Object?> objectFields(ProjectState state,ObjectHandle handle) { if(!identical(state.heap,handle._owner)) throw ArgumentError("invalid object handle"); return Map.unmodifiable(handle._value.fields); }'])
    init='\nProjectState newInitializedProject() => ProjectState({'+', '.join(values)+'});\n'
    return {'source':prefix+'\n'.join(parts)+'\n'.join(api)+init,'public':names,'status':'unverified'}
