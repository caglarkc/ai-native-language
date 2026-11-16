"""Experimental Dart VM multi-entry source with a shared project state."""
import hashlib
import copy
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_dart_v02 import emit_dart
from .schema_v02 import materialize
from .values_v02 import Type


def emit_dart_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    encoded_collection=canonical(collection)
    realm_clock=any(marker in encoded_collection for marker in (b'"dynamic-realm"',b'"jsDateConstructor"',b'"jsConstruct"')) or b'"op":"jsDateParseExtended"' in encoded_collection or b'"op":"jsDateNew"' in encoded_collection and b'"op":"jsCall"' in encoded_collection
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={}
    from .effects_v02 import project_effect_manifests
    _,effect_union=project_effect_manifests(collection)
    effect_manifest=effect_union if effect_union['effects'] else None
    if effect_manifest is not None and collection.get('initializers') and not guard_lifecycle: fail('UNSUPPORTED_FEATURE','Dart effect initializer requires private lifecycle entries')
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix;klass='Program_'+suffix
            if module['name']+'::'+entry['name'] in internal_entries: public='_'+public;klass='_'+klass
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            source=emit_dart(program,global_manifest=manifest,effect_manifest=effect_manifest,_allow_extra_effects=effect_manifest is not None,_owned_aggregate=owned,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=True,_realm_clock=realm_clock);marker='class Program { late Heap _heap;'
            if source.count(marker)!=1: fail('INVALID_PROGRAM','Dart emitter layout')
            head,tail=source.split(marker,1)
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Dart runtime mismatch')
            tail='class '+klass+' { late Heap _heap;'+tail
            wrapper='\nMap<String,Object?> run(';position=tail.rfind(wrapper)
            if position<0: fail('INVALID_PROGRAM','Dart wrapper layout')
            tail=tail[:position]+tail[position:].replace(wrapper,'\nMap<String,Object?> '+public+'(',1).replace('=> Program().run(', '=> '+klass+'().run(',1)
            if guard_lifecycle and module['name']+'::'+entry['name'] not in internal_entries:
                marker='_state=projectState; _heap=projectState.heap;'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','Dart project lifecycle layout')
                tail=tail.replace(marker,'if(projectState.initializationState!=0) throw StateError("CONFLICT: project initialization unavailable"); '+marker,1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];raw=name.encode('utf-16-le');key='String.fromCharCodes(['+', '.join(str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'])'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='<int>['+', '.join(str(x) for x in value.units)+']'
        elif kind=='unicode': expression='<int>['+', '.join(str(x) for x in value.points)+']'
        elif kind=='f64': expression='F64(0x'+format(value.bits,'016x')[:8]+',0x'+format(value.bits,'016x')[8:]+')'
        elif kind=='bigint': expression='BigInt.parse("'+str(value)+'")'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='Dynamic('+repr(repr(Type(value.type.kind)))+',null)'
        elif kind in ('i32','i64'): expression='(-9223372036854775807-1)' if value==-(1<<63) else str(value)
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression='_UnsignedSliceInitial('+str(value['kind']=='goUnsignedSliceNil').lower()+',<BigInt>['+', '.join('BigInt.parse("'+x+'")' for x in value.get('values',[]))+'])'
        else: fail('UNSUPPORTED_FEATURE','Dart project global initializer')
        values.append(key+': '+expression)
    def dart(value):
        raw=value.encode('utf-16-le','surrogatepass')
        return 'String.fromCharCodes(['+', '.join(str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'])'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    tags=', '.join(dart(repr(Type(k)))+': '+dart(k) for k in ('bool','i32','i64','bigint','f64','unicode'))
    kinds=', '.join(dart(k)+': '+dart(repr(Type(k))) for k in ('bool','i32','i64','bigint','f64','unicode'))
    api=['Object? _objectFieldValue(String kind,Object? value) { if(kind=="dynamic") { final tags=<String,String>{'+tags+'}; if(value is! Dynamic || !tags.containsKey(value.tag)) throw ArgumentError("invalid dynamic value"); return Dynamic(value.tag,_objectFieldValue(tags[value.tag]!,value.value)); } if(kind=="bool" && value is bool) return value; if(kind=="i32" && value is int && value>=-2147483648 && value<=2147483647) return value; if(kind=="i64" && value is int) return value; if(kind=="bigint" && value is BigInt) return _big(value); if(kind=="f64" && value is F64) return value; if(kind=="unicode" && value is List<int> && value.length<=1000000 && value.every((x)=>x>=0 && x<=1114111)) return List<int>.unmodifiable(value); throw ArgumentError("invalid object field"); }', 'Object? _objectRefField(ProjectState state,Object? value,Set<String> allowed,bool nullable) { if(value==null && nullable) return null; if(value is! ObjectHandle || !identical(value._owner,state.heap) || !allowed.contains(value._value.kind)) throw ArgumentError("invalid object field"); return value._value; }', 'ObjectHandle newObject(ProjectState state,String kind,Map<String,Object?> fields) {']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode','ref','array') or t.nullable and t.kind!='ref' or t.kind=='array' and (t.element.kind!='bigint' or t.element.nullable) for t in fields.values()): continue
        keys=', '.join(dart(name) for name in fields);checks=', '.join(dart(name)+': '+('_objectRefField(state,fields['+dart(name)+'],<String>{'+', '.join(dart(child) for child in classes if t.nominal in class_mro[child])+'},'+str(t.nullable).lower()+')' if t.kind=='ref' else '_unsignedArrayField(state,fields['+dart(name)+'])' if t.kind=='array' else '_objectFieldValue('+dart(t.kind)+',fields['+dart(name)+'])') for name,t in fields.items())
        api.append('  if(kind=='+dart(cid)+') { if(fields.length!='+str(len(fields))+' || !fields.keys.toSet().containsAll(<String>{'+keys+'})) throw ArgumentError("invalid object fields"); return ObjectHandle._(state.heap,state.heap.allocate(kind,<String,Object?>{'+checks+'})); }')
    api.extend(['  throw ArgumentError("unsupported object class");','}', 'Map<String,Object?> objectFields(ProjectState state,ObjectHandle handle) { if(!identical(state.heap,handle._owner)) throw ArgumentError("invalid object handle"); state.heap.checkOwnedAlive(handle._value); return Map.unmodifiable(handle._value.fields.map((key,value)=>MapEntry(key,value is Obj ? ObjectHandle._(state.heap,value) : value is Arr ? ArrayHandle._(state.heap,value) : value is Dynamic && _isDynamicCollection(value) ? CollectionDynamicHandle._(value) : value))); }'])
    api.extend(['Arr _unsignedArrayField(ProjectState state,Object? value) { if(value is! ArrayHandle || !identical(value._owner,state.heap) || !state.heap._ownedArrays.contains(value._value) || value._value.kind!="bigint") throw ArgumentError("invalid array handle"); return value._value; }', 'ObjectHandle readUnsignedSliceGlobal(ProjectState state,String name) { final value=state._readInternal(name); if(value is! Obj) throw ArgumentError("invalid global"); return ObjectHandle._(state.heap,value); }', 'void writeUnsignedSliceGlobal(ProjectState state,String name,ObjectHandle value) { if(!identical(value._owner,state.heap)) throw ArgumentError("foreign handle"); state._writeInternal(name,value._value); }', 'void writeBigintArray(ProjectState state,ArrayHandle array,int index,BigInt value) { state.heap.arrayStore(_unsignedArrayField(state,array),index,_big(value)); }'])
    ref_tags=', '.join(dart(repr(Type('ref',cid,nullable)))+': <String>{'+', '.join(dart(child) for child in classes if cid in class_mro[child])+'}' for cid in classes for nullable in (False,True))
    nominal_tags=', '.join(dart(cid)+': '+dart(repr(Type('ref',cid))) for cid in classes)
    api.append('Object? _ownedProjectValue(ProjectState state,String kind,Object? value) { if(value is CollectionDynamicHandle) value=value._value; final refs=<String,Set<String>>{'+ref_tags+'}; if(refs.containsKey(kind)) { final o=value is ObjectHandle ? value._value : value; if(o is! Obj || !identical(o.owner,state.heap) || !refs[kind]!.contains(o.kind)) throw ArgumentError("invalid object reference"); return o; } if(kind=="dynamic" && value is Dynamic) { if(_isDynamicCollection(value)) return _ownedDynamicCollection(state.heap,value); if(value.tag=='+dart(repr(Type('jssymbol')))+') { state.heap.jsKind(value); return value; } final tags=<String,Set<String>>{'+ref_tags+'}; if(tags.containsKey(value.tag)) { final o=value.value; if(o is! Obj || !identical(o.owner,state.heap) || !tags[value.tag]!.contains(o.kind)) throw ArgumentError("invalid dynamic reference"); return Dynamic(value.tag,o); } } return _objectFieldValue(kind,value); }')
    for container,element_kinds,handle in (('array',('bool','i32','i64','bigint','f64','dynamic'),'ArrayHandle'),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'),'DictionaryHandle')):
        label='Array' if container=='array' else 'Dictionary'; inner='Arr' if container=='array' else 'Dict'
        cases=' '.join('if(kind=='+dart(kind)+') tag=nullable ? '+dart(repr(Type(container,nullable=True,element=Type(kind))))+' : '+dart(repr(Type(container,element=Type(kind))))+';' for kind in element_kinds)
        api.append('CollectionDynamicHandle dynamic'+label+'(ProjectState state,'+handle+'? handle,String kind,[bool nullable=false]) { if(handle==null && !nullable || handle!=null && (!identical(handle._owner,state.heap) || !identical(handle._value.owner,state.heap) || handle._value.kind!=kind)) throw ArgumentError("invalid dynamic collection"); String? tag; '+cases+' if(tag==null) throw ArgumentError("unsupported dynamic collection"); return CollectionDynamicHandle._(_ownedDynamicCollection(state.heap,Dynamic(tag,handle?._value))); }')
        api.append(handle+'? dynamic'+label+'Handle(ProjectState state,CollectionDynamicHandle handle,String kind) { final d=handle._value; final spec=_dynamicCollectionTags[d.tag]; if(spec==null || spec[0]!='+dart(container)+' || spec[1]!=kind) throw ArgumentError("invalid dynamic collection tag"); final value=_ownedDynamicCollection(state.heap,d).value; if(value==null) return null; return '+handle+'._(state.heap,value as '+inner+'); }')
    js_tags=', '.join(dart(repr(Type(k))) for k in ('jsobject','jsfunction','jssymbol'))
    nil_tags=', '.join(dart(repr(Type(k))) for k in ('jsnull','jsundefined'))
    api.extend([
      'Dynamic _jsHostValue(ProjectState p,Object value) { final d=value is CollectionDynamicHandle ? value._value : value; if(d is! Dynamic) throw ArgumentError("invalid dynamic value"); if(<String>{'+js_tags+'}.contains(d.tag)) { p.heap.jsKind(d); return d; } if(<String>{'+nil_tags+'}.contains(d.tag)) { if(d.value!=null) throw ArgumentError("invalid nullish value"); return d; } if(d.tag=='+dart(repr(Type('text')))+') { final v=d.value; if(v is! List<int> || v.length>1000000 || v.any((x)=>x<0 || x>65535)) throw ArgumentError("invalid text"); return Dynamic(d.tag,List<int>.unmodifiable(v)); } return _ownedProjectValue(p,"dynamic",d) as Dynamic; }',
      'Dynamic newJSSymbol(ProjectState p,[List<int>? description]) { final v=description==null ? Dynamic('+dart(repr(Type('jsundefined')))+',null) : _jsHostValue(p,Dynamic('+dart(repr(Type('text')))+',description)); return p.heap.jsSymbolNew(v); }',
      'Dynamic jsIteratorSymbol(ProjectState p) => p.heap.jsSymbolIterator();',
      'void configureJSGlobalThis(ProjectState p,Dynamic object) { final h=p.heap; if(h.jsRealmUsed || h.jsGlobalThis!=null) throw StateError("CONFLICT: JavaScript realm already used or configured"); if(h.jsKind(object)!="jsobject") throw ArgumentError("invalid realm object"); h.jsGlobalThis=object.value as JSObj; }',
      'Dynamic bootstrapJSGlobalThis(ProjectState p) { final h=p.heap; if(h.jsRealmUsed || h.jsGlobalThis!=null) throw StateError("CONFLICT: JavaScript realm already used or configured"); final d=newJSObject(p); h.jsObjectDefineDataDescriptor(d.value as JSObj,"globalThis".codeUnits,d,true,false,true); h.jsObjectDefineDataDescriptor(d.value as JSObj,"undefined".codeUnits,Dynamic('+dart(repr(Type('jsundefined')))+',null),false,false,false); for(final e in <String,List<int>>{"NaN":[0x7ff80000,0],"Infinity":[0x7ff00000,0]}.entries) { h.jsObjectDefineDataDescriptor(d.value as JSObj,e.key.codeUnits,Dynamic('+dart(repr(Type('f64')))+',F64(e.value[0],e.value[1])),false,false,false); } for(final name in ["Object","Symbol"]) { h.jsObjectDefineDataDescriptor(d.value as JSObj,name.codeUnits,h.jsIntrinsicCallable(name),true,false,true); } final reflect=newJSObject(p); for(final name in ["apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"]) h.jsObjectDefineDataDescriptor(reflect.value as JSObj,name.codeUnits,h.jsIntrinsicCallable("Reflect."+name),true,false,true); h.jsObjectUpdatePropertyDataDescriptor(reflect.value as JSObj,h.jsSymbolWellKnown("toStringTag"),Dynamic('+dart(repr(Type('text')))+',"Reflect".codeUnits),true,false,false,true); h.jsObjectDefineDataDescriptor(d.value as JSObj,"Reflect".codeUnits,reflect,true,false,true); configureJSGlobalThis(p,d); return d; }',
      *(['void revokeJSClock(ProjectState p) { p.heap.jsClock=null; }'] if realm_clock else []),
      *(['void revokeJSTimezone(ProjectState p) { p.heap.jsTimezone=null;p.heap.jsTimezoneToLocal=null;p.heap.jsTimezoneName=null; }','void configureJSTimezone(ProjectState p,List<int> artifact,String digest,String permission,Set<String> permissions,int Function(int) adapter) { final h=p.heap;if(h.jsRealmUsed || h.jsTimezone!=null) throw StateError("CONFLICT: JavaScript timezone already used or configured");if(permission.isEmpty || convert.utf8.encode(permission).length>4096 || !permissions.contains(permission) || !RegExp(r"^[0-9a-f]{64}$").hasMatch(digest) || artifact.any((x)=>x<0 || x>255) || crypto.sha256.convert(artifact).toString()!=digest) throw ArgumentError("invalid timezone binding");h.jsTimezone=adapter; }','void configureJSUTCToLocal(ProjectState p,List<int> artifact,String digest,String permission,Set<String> permissions,int Function(int) adapter) { final h=p.heap;if(h.jsRealmUsed || h.jsTimezoneToLocal!=null) throw StateError("CONFLICT: JavaScript timezone already used or configured");if(permission.isEmpty || convert.utf8.encode(permission).length>4096 || !permissions.contains(permission) || !RegExp(r"^[0-9a-f]{64}$").hasMatch(digest) || artifact.any((x)=>x<0 || x>255) || crypto.sha256.convert(artifact).toString()!=digest) throw ArgumentError("invalid timezone binding");h.jsTimezoneToLocal=adapter; }','void configureJSTimezoneName(ProjectState p,List<int> artifact,String digest,String permission,Set<String> permissions,List<int> Function(int) adapter) { final h=p.heap;if(h.jsRealmUsed || h.jsTimezoneName!=null) throw StateError("CONFLICT: JavaScript timezone already used or configured");if(permission.isEmpty || convert.utf8.encode(permission).length>4096 || !permissions.contains(permission) || !RegExp(r"^[0-9a-f]{64}$").hasMatch(digest) || artifact.any((x)=>x<0 || x>255) || crypto.sha256.convert(artifact).toString()!=digest) throw ArgumentError("invalid timezone binding");h.jsTimezoneName=adapter; }'] if realm_clock else []),
      *(['void configureJSClock(ProjectState p,List<int> artifact,String digest,String permission,Set<String> permissions,int Function() adapter) { final h=p.heap; if(h.jsRealmUsed || h.jsClock!=null) throw StateError("CONFLICT: JavaScript clock already used or configured"); if(permission.isEmpty || convert.utf8.encode(permission).length>4096 || !permissions.contains(permission) || !RegExp(r"^[0-9a-f]{64}$").hasMatch(digest) || artifact.any((x)=>x<0 || x>255) || crypto.sha256.convert(artifact).toString()!=digest) throw ArgumentError("invalid clock binding"); h.jsClock=adapter; }'] if realm_clock else []),
      'Dynamic bootstrapJSGlobalThisWithDate(ProjectState p) { final global=bootstrapJSGlobalThis(p); p.heap.jsObjectDefineDataDescriptor(global.value as JSObj,"Date".codeUnits,p.heap.jsDateConstructor(),true,false,true); return global; }',
      'Dynamic newJSObject(ProjectState p) { final o=p.heap.jsObjectNew(); p.heap.jsSetPrototype(o,Dynamic('+dart(repr(Type('jsobject')))+',p.heap.jsObjectDefaultPrototype())); return Dynamic('+dart(repr(Type('jsobject')))+',o); }',
      'JSObj _jsHostObject(ProjectState p,Dynamic o) { if(p.heap.jsKind(o)!="jsobject") throw ArgumentError("invalid JavaScript object"); return o.value as JSObj; }',
      'Dynamic _jsHostKey(ProjectState p,Object key) { if(key is List<int>) return _jsHostValue(p,Dynamic('+dart(repr(Type('text')))+',key)); if(key is Dynamic && p.heap.jsKind(key)=="jssymbol") return key; throw ArgumentError("invalid JavaScript property key"); }',
      'Dynamic jsGetProperty(ProjectState p,Dynamic object,Object key) => p.heap.jsObjectGetProperty(_jsHostObject(p,object),_jsHostKey(p,key));',
      'bool jsHasProperty(ProjectState p,Dynamic object,Object key,[bool own=false]) => p.heap.jsObjectHasProperty(_jsHostObject(p,object),_jsHostKey(p,key),own);',
      'void jsSetProperty(ProjectState p,Dynamic object,Object key,Dynamic value,[bool define=false]) { final o=_jsHostObject(p,object), k=_jsHostKey(p,key), v=_jsHostValue(p,value); p.heap.jsKind(v); p.heap.jsObjectSetProperty(o,k,v,define); }',
      'bool jsDeleteProperty(ProjectState p,Dynamic object,Object key) => p.heap.jsObjectDeleteProperty(_jsHostObject(p,object),_jsHostKey(p,key));'])
    api.append('String referenceKind(String nominal) { final tags=<String,String>{'+nominal_tags+'}; if(!tags.containsKey(nominal)) throw ArgumentError("unknown nominal"); return tags[nominal]!; }')
    api.append('Dynamic dynamicObject(ProjectState state,ObjectHandle handle,String nominal) { final tags=<String,String>{'+nominal_tags+'}; if(!identical(handle._owner,state.heap) || !tags.containsKey(nominal)) throw ArgumentError("invalid object handle"); return _ownedProjectValue(state,"dynamic",Dynamic(tags[nominal]!,handle._value)) as Dynamic; }')
    api.append('Dynamic dynamicValue(String kind,Object? value) { final tags=<String,String>{'+kinds+'}; if(!tags.containsKey(kind)) throw ArgumentError("invalid dynamic kind"); return Dynamic(tags[kind]!,_objectFieldValue(kind,value)); }')
    api.extend(['ArrayHandle newArray(ProjectState state,String kind,List<Object?> items) { if(!<String>{"bool","i32","i64","bigint","f64","dynamic"}.contains(kind)) throw ArgumentError("invalid array kind"); final checked=items.map((v)=>_ownedProjectValue(state,kind,v)).toList(); final h=state.heap; if(h.sequence+1>10000 || h.elements+checked.length>1000000 || h.events.length+checked.length+1>100000) throw StateError("RESOURCE_LIMIT"); final a=h.arrayNew(kind,checked.length); for(var i=0;i<checked.length;i++) { h.arrayStore(a,i,checked[i]); } return ArrayHandle._(h,a); }',
      'List<Object?> arrayItems(ProjectState state,ArrayHandle handle) { if(!identical(handle._owner,state.heap) || !identical(handle._value.owner,state.heap)) throw ArgumentError("invalid array handle"); return List.unmodifiable(handle._value.values.map((v)=>v is Dynamic && _isDynamicCollection(v) ? CollectionDynamicHandle._(v) : v)); }'])
    api.extend(['Addr _ownedAddress(ProjectState p,AddressHandle h,String kind) { if(!identical(h._owner,p.heap) || !identical(h._value.owner,p.heap) || !p.heap._addresses.contains(h._value) || h._value.kind!=kind) throw ArgumentError("invalid address handle"); return h._value; }',
      'AddressHandle arrayAddress(ProjectState p,ArrayHandle h,String kind,int offset) { if(!identical(h._owner,p.heap) || !identical(h._value.owner,p.heap) || h._value.kind!=kind || !<String>{"bool","i32","i64","f64"}.contains(kind)) throw ArgumentError("invalid address input"); return AddressHandle._(p.heap,p.heap.addressArray(h._value,offset)); }',
      'AddressHandle fieldAddress(ProjectState p,ObjectHandle h,String field) { if(!identical(h._owner,p.heap) || !identical(h._value.owner,p.heap)) throw ArgumentError("invalid object handle"); return AddressHandle._(p.heap,p.heap.addressField(h._value,field)); }',
      'Object? addressRead(ProjectState p,AddressHandle h,String kind) => _objectFieldValue(kind,p.heap.addressLoad(_ownedAddress(p,h,kind)));',
      'void addressWrite(ProjectState p,AddressHandle h,String kind,Object? value) { p.heap.addressStore(_ownedAddress(p,h,kind),_objectFieldValue(kind,value)); }',
      'AddressHandle addressAdvance(ProjectState p,AddressHandle h,String kind,int delta) => AddressHandle._(p.heap,p.heap.addressAdd(_ownedAddress(p,h,kind),delta));',
      'void invalidateAddress(ProjectState p,AddressHandle h,String kind) { final a=_ownedAddress(p,h,kind); p.heap.addressCheck(a); p.heap.addressInvalidate(a.base); }'])
    api.append('String _listKind(String kind) {')
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','bigint','f64','dynamic') or length!=Type('i32'): continue
        api.append('  if(kind=='+dart(cid)+') return '+dart(data.element.kind)+';')
    api.extend(['  throw ArgumentError("unsupported list class");','}',
      'ObjectHandle newList(ProjectState state,String kind,List<Object?> items) { final element=_listKind(kind); final checked=items.map((v)=>_ownedProjectValue(state,element,v)).toList(); final h=state.heap; if(h.sequence+2>10000 || h.elements+checked.length>1000000 || h.events.length+checked.length+2>100000) throw StateError("RESOURCE_LIMIT"); final data=h.arrayNew(element,checked.length); for(var i=0;i<checked.length;i++) { h.arrayStore(data,i,checked[i]); } return ObjectHandle._(h,h.allocate(kind,{"data":data,"length":checked.length})); }',
      'List<Object?> listItems(ProjectState state,ObjectHandle handle) { if(!identical(handle._owner,state.heap)) throw ArgumentError("invalid list handle"); _listKind(handle._value.kind); final data=handle._value.fields["data"], length=handle._value.fields["length"]; if(data is! Arr || length is! int || length!=data.values.length) throw ArgumentError("invalid list contents"); return List.unmodifiable(data.values.map((v)=>v is Dynamic && _isDynamicCollection(v) ? CollectionDynamicHandle._(v) : v)); }'])
    api.extend(['class DictionaryEntry { final List<int> key; final Object? value; DictionaryEntry(this.key,this.value); }',
      'DictionaryHandle newDictionary(ProjectState state,String kind,List<DictionaryEntry> entries) { final refKinds=<String,Set<String>>{'+ref_tags+'}; if(!<String>{"bool","i32","i64","bigint","f64","unicode","dynamic"}.contains(kind) && !refKinds.containsKey(kind)) throw ArgumentError("invalid dictionary kind"); final checked=entries.map((e)=>DictionaryEntry(_objectFieldValue("unicode",e.key) as List<int>,_ownedProjectValue(state,kind,e.value))).toList(); final keys=<String>{}; var units=0; for(final e in checked) { if(keys.add(e.key.join(","))) units+=e.key.length; } final h=state.heap; if(h.sequence>=10000 || h.elements+keys.length>1000000 || h.keyUnits+units>1000000 || h.events.length+checked.length+1>100000) throw StateError("RESOURCE_LIMIT"); final d=h.dictNew(kind); for(final e in checked) { h.dictSet(d,e.key,e.value); } return DictionaryHandle._(h,d); }',
      'List<DictionaryEntry> dictionaryItems(ProjectState state,DictionaryHandle handle) { if(!identical(state.heap,handle._owner)) throw ArgumentError("invalid dictionary handle"); final h=state.heap,d=handle._value; final out=<DictionaryEntry>[]; for(var i=0;i<d.values.length;i++) { final key=h.dictKeyAt(d,i)!; final value=_ownedProjectValue(state,d.kind,h.dictGet(d,key)); out.add(DictionaryEntry(key,value is Obj ? ObjectHandle._(h,value) : value is Dynamic && _isDynamicCollection(value) ? CollectionDynamicHandle._(value) : value)); } return List.unmodifiable(out); }'])
    startup=[]
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        bindings=',effectArtifacts,effectAdapters,effectPermissions' if effect_manifest is not None else ''
        startup.append('  { final result='+call+'(p'+bindings+'); if(result["kind"]!="return") { final value=result["value"]; if(value is PException) throw VMThrow.object(value); throw VMThrow(value as String); } }')
    if startup: prefix=prefix.replace('ProjectState(Map<String,Object?> initial)', 'ProjectState._(Map<String,Object?> initial)',1)
    constructor='ProjectState._' if startup else 'ProjectState'
    private_globals=[d['name'] for d in manifest['globals'] if internal_entries and d['name'].startswith(('script::lexical::','script::lexical-init::'))]
    init='\nProjectState newInitializedProject([void Function(ProjectState)? realmSetup]) { final p='+constructor+'({'+', '.join(values)+'}); realmSetup?.call(p);\n'+'\n'.join(startup)+'\n  return p; }\n'
    if effect_manifest is not None and startup:
        init='\nProjectState newInitializedProjectWithEffects(Map<String,List<int>> effectArtifacts,Map<String,Object? Function(List<Object?>)> effectAdapters,Set<String> effectPermissions,[void Function(ProjectState)? realmSetup]) { _bindEffects(effectArtifacts,effectAdapters,effectPermissions); final p='+constructor+'({'+', '.join(values)+'}); realmSetup?.call(p);\n'+'\n'.join(startup)+'\n  return p; }\n'
    init=init.replace(' realmSetup?.call(p);', ' p._restrictGlobals(<String>{'+', '.join(dart(name) for name in private_globals)+'}); realmSetup?.call(p);',1)
    if guard_lifecycle: init=init.replace(' realmSetup?.call(p);',' p.initializationState=1; try { realmSetup?.call(p);',1).replace('  return p; }','  p.initializationState=0; return p; } catch (_) { p.initializationState=2; rethrow; } }',1)
    result={'source':prefix+'\n'.join(parts)+'\n'.join(api)+init,'public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if effect_manifest is not None: result['effectManifest']=effect_manifest
    return result
