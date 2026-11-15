"""Experimental Dart VM multi-entry source with a shared project state."""
import hashlib
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_dart_v02 import emit_dart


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
    init='\nProjectState newInitializedProject() => ProjectState({'+', '.join(values)+'});\n'
    return {'source':prefix+'\n'.join(parts)+init,'public':names,'status':'unverified'}
