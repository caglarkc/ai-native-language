"""Experimental Swift multi-entry source with a shared project state."""
import hashlib
import copy
import re
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_swift_v02 import emit_swift
from .schema_v02 import materialize
from .values_v02 import Type


def emit_swift_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    from .effects_v02 import project_effect_manifests
    _,effect_union=project_effect_manifests(collection)
    effect_manifest=effect_union if effect_union['effects'] else None
    if effect_manifest is not None and collection.get('initializers') and not guard_lifecycle: fail('UNSUPPORTED_FEATURE','Swift effect initializer requires private lifecycle entries')
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            source=emit_swift(program,global_manifest=manifest,effect_manifest=effect_manifest,_allow_extra_effects=effect_manifest is not None,_owned_aggregate=owned,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=True);match=re.search(r'\nprivate func (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','Swift emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Swift runtime mismatch')
            tail=re.sub(r'\b_f([0-9a-f]{32})\b',lambda m:'_f'+m.group(1)+'_'+suffix,tail)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('public func run(', 'public func '+public+'(')
            if module['name']+'::'+entry['name'] in internal_entries: tail=tail.replace('public func '+public+'(', 'fileprivate func '+public+'(',1)
            elif guard_lifecycle:
                marker='let _state=projectState; let heap=projectState.heap;'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','Swift project lifecycle layout')
                tail=tail.replace(marker,'if projectState.initializationState != 0 { return Outcome(result:.failure(.thrown("CONFLICT: project initialization unavailable")),events:[]) }; '+marker,1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key='String(decoding: ['+', '.join(str(x) for x in name.encode('utf-8'))+'], as: UTF8.self)'
        if kind=='bool': expression='.bool('+('true' if value else 'false')+')'
        elif kind=='bytes': expression='.bytes(['+', '.join(str(x) for x in value.units)+'])'
        elif kind=='unicode': expression='.unicode(['+', '.join(str(x) for x in value.points)+'])'
        elif kind=='f64': expression='.f64(0x'+format(value.bits,'016x')+')'
        elif kind=='bigint': expression='.bigint(BigInt("'+str(value)+'")!)'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='.dynamic(Dynamic("'+repr(Type(value.type.kind))+'",.'+value.type.kind+'))'
        elif kind=='i32': expression='.i32('+('Int32.min' if value==-(1<<31) else str(value))+')'
        elif kind=='i64': expression='.i64('+('Int64.min' if value==-(1<<63) else str(value))+')'
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'):
            marker='nil' if value['kind']=='goUnsignedSliceNil' else 'slice'+''.join(';'+x for x in value.get('values',[]));expression='.text(Array("'+marker+'".utf16))'
        else: fail('UNSUPPORTED_FEATURE','Swift project global initializer')
        values.append(key+': '+expression)
    def swift(value): return 'String(decoding: ['+', '.join(str(x) for x in value.encode('utf-8'))+'], as: UTF8.self)'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    api=['public func objectHandle(_ state:ProjectState,_ object:Obj) throws -> ObjectHandle { guard state.heap.objects[ObjectIdentifier(object)] === object else { throw VMError.thrown("INVALID_INPUT") }; try state.heap.checkOwnedAlive(object); return ObjectHandle(state.heap,object) }', 'public func objectValue(_ state:ProjectState,_ handle:ObjectHandle) throws -> Value { guard handle.owner === state.heap else { throw VMError.thrown("INVALID_INPUT") }; try state.heap.checkOwnedAlive(handle.value); return .ref(handle.value) }', 'public func newObject(_ state:ProjectState,_ kind:String,_ fields:[String:Value]) throws -> ObjectHandle {']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','f64','unicode','ref','array') or t.nullable and t.kind!='ref' or t.kind=='array' and (t.element.kind!='bigint' or t.element.nullable) for t in fields.values()): continue
        keys=', '.join(swift(name) for name in fields)
        api.append('  if kind == '+swift(cid)+' { guard Set(fields.keys)==Set<String>(['+keys+']) else { throw VMError.thrown("INVALID_INPUT") }')
        for name,t in fields.items():
            if t.kind=='ref':
                allowed=', '.join(swift(child) for child in classes if t.nominal in class_mro[child])
                api.append('    guard case let .ref(value)? = fields['+swift(name)+'] else { throw VMError.thrown("INVALID_INPUT") }; '+('if let value=value { ' if t.nullable else 'guard let value=value else { throw VMError.thrown("INVALID_INPUT") }; ')+'guard state.heap.objects[ObjectIdentifier(value)] === value, ['+allowed+'].contains(value.kind) else { throw VMError.thrown("INVALID_INPUT") }; try state.heap.checkOwnedAlive(value)'+(' }' if t.nullable else ''))
            elif t.kind=='array': api.append('    guard case let .array(value?)? = fields['+swift(name)+'], state.heap.arrays[ObjectIdentifier(value)] === value, value.kind=="bigint" else { throw VMError.thrown("INVALID_INPUT") }')
            elif t.kind=='unicode': api.append('    guard case let .unicode(value)? = fields['+swift(name)+'], let value=value, value.count<=1000000, value.allSatisfy({ $0>=0 && $0<=1114111 }) else { throw VMError.thrown("INVALID_INPUT") }')
            else: api.append('    guard case .'+t.kind+'? = fields['+swift(name)+'] else { throw VMError.thrown("INVALID_INPUT") }')
        api.append('    guard let object=try state.heap.allocate(kind,fields) else { throw VMError.thrown("INVALID_INPUT") }; return ObjectHandle(state.heap,object) }')
    api.extend(['  throw VMError.thrown("UNSUPPORTED_OBJECT_CLASS")','}', 'public func objectFields(_ state:ProjectState,_ handle:ObjectHandle) throws -> [String:Value] { guard handle.owner === state.heap else { throw VMError.thrown("INVALID_INPUT") }; try state.heap.checkOwnedAlive(handle.value); return handle.value.fields }'])
    if any(d.get('constraint','').startswith('unsigned-slice:') for d in manifest['globals']):
        api.extend(['public func readUnsignedSliceGlobal(_ state:ProjectState,_ name:String) throws -> ObjectHandle { guard case let .ref(o?)=try state.read(name) else { throw VMError.thrown("INVALID_INPUT") }; return try objectHandle(state,o) }', 'public func writeUnsignedSliceGlobal(_ state:ProjectState,_ name:String,_ value:ObjectHandle) throws { guard value.owner === state.heap else { throw VMError.thrown("INVALID_INPUT") }; try state.write(name,.ref(value.value)) }', 'public func newBigintArray(_ state:ProjectState,_ items:[BigInt]) throws -> ArrayHandle { guard items.count<=1000000, let a=try state.heap.arrayNew("bigint",Int32(items.count)) else { throw VMError.thrown("INVALID_INPUT") }; for (i,value) in items.enumerated() { try state.heap.arrayStore(a,Int32(i),.bigint(_big(value))) }; return ArrayHandle(state.heap,a) }', 'public func bigintArrayValue(_ state:ProjectState,_ handle:ArrayHandle) throws -> Value { guard handle.owner === state.heap, handle.value.kind=="bigint" else { throw VMError.thrown("INVALID_INPUT") }; return .array(handle.value) }', 'public func writeBigintArray(_ state:ProjectState,_ array:ArrayHandle,_ index:Int32,_ value:BigInt) throws { guard array.owner === state.heap, array.value.kind=="bigint" else { throw VMError.thrown("INVALID_INPUT") }; try state.heap.arrayStore(array.value,index,.bigint(_big(value))) }'])
    tag_map=', '.join(swift(repr(Type(k)))+': '+swift(k) for k in ('bool','i32','i64','f64','unicode'))
    kind_map=', '.join(swift(k)+': '+swift(repr(Type(k))) for k in ('bool','i32','i64','f64','unicode'))
    api.extend(['private func _projectValue(_ kind:String,_ value:Value) throws -> Value { switch (kind,value) { case ("bool",.bool), ("i32",.i32), ("i64",.i64), ("f64",.f64): return value; case let ("unicode",.unicode(v?)) where v.count<=1000000 && v.allSatisfy({ $0>=0 && $0<=1114111 }): return value; case let ("dynamic",.dynamic(d)): let tags:[String:String]=['+tag_map+']; guard let kind=tags[d.tag] else { throw VMError.thrown("INVALID_INPUT") }; return .dynamic(Dynamic(d.tag,try _projectValue(kind,d.value))); default: throw VMError.thrown("INVALID_INPUT") } }',
      'public func dynamicValue(_ kind:String,_ value:Value) throws -> Value { let tags:[String:String]=['+kind_map+']; guard let tag=tags[kind] else { throw VMError.thrown("INVALID_INPUT") }; return .dynamic(Dynamic(tag,try _projectValue(kind,value))) }',
      'private func _listKind(_ kind:String) throws -> String {'])
    ref_tags=', '.join(swift(repr(Type('ref',cid,nullable)))+': ['+', '.join(swift(child) for child in classes if cid in class_mro[child])+']' for cid in classes for nullable in (False,True))
    nominal_tags=', '.join(swift(cid)+': '+swift(repr(Type('ref',cid))) for cid in classes)
    api.insert(-1,'private func _ownedProjectValue(_ state:ProjectState,_ kind:String,_ value:Value) throws -> Value { let refs:[String:[String]]=['+(ref_tags if ref_tags else ':')+']; if let allowed=refs[kind] { guard case let .ref(o?)=value, state.heap.objects[ObjectIdentifier(o)] === o, allowed.contains(o.kind) else { throw VMError.thrown("INVALID_INPUT") }; return value }; if kind=="dynamic", case let .dynamic(d)=value { if _dynamicCollectionSpec(d.tag) != nil { try _checkDynamicCollection(state.heap,d); return value }; if d.tag=='+swift(repr(Type('jssymbol')))+' { _=try state.heap.jsKind(d); return value }; let tags:[String:[String]]=['+(ref_tags if ref_tags else ':')+']; if let allowed=tags[d.tag] { guard case let .ref(o?)=d.value, state.heap.objects[ObjectIdentifier(o)] === o, allowed.contains(o.kind) else { throw VMError.thrown("INVALID_INPUT") }; return value } }; return try _projectValue(kind,value) }')
    for container,kinds,handle in (('array',('bool','i32','i64','f64','dynamic'),'ArrayHandle'),('dict',('bool','i32','i64','f64','unicode','dynamic'),'DictionaryHandle')):
        label='Array' if container=='array' else 'Dictionary';variant='array' if container=='array' else 'dict'
        cases=' '.join('if kind=='+swift(kind)+' { tag=nullable ? '+swift(repr(Type(container,nullable=True,element=Type(kind))))+' : '+swift(repr(Type(container,element=Type(kind))))+' };' for kind in kinds)
        api.insert(-1,'public func dynamic'+label+'(_ state:ProjectState,_ handle:'+handle+'?,_ kind:String,_ nullable:Bool=false) throws -> Value { if handle==nil && !nullable { throw VMError.thrown("INVALID_INPUT") }; if let h=handle { guard h.owner === state.heap && h.value.kind==kind else { throw VMError.thrown("INVALID_INPUT") } }; var tag:String?; '+cases+' guard let tag=tag else { throw VMError.thrown("INVALID_INPUT") }; let d=Dynamic(tag,.'+variant+'(handle?.value)); try _checkDynamicCollection(state.heap,d); return .dynamic(d) }')
        api.insert(-1,'public func dynamic'+label+'Handle(_ state:ProjectState,_ value:Value,_ kind:String) throws -> '+handle+'? { guard case let .dynamic(d)=value, let spec=_dynamicCollectionSpec(d.tag), spec.0=='+swift(container)+', spec.1==kind else { throw VMError.thrown("INVALID_INPUT") }; try _checkDynamicCollection(state.heap,d); guard case let .'+variant+'(v)=d.value else { throw VMError.thrown("INVALID_INPUT") }; return v.map { '+handle+'(state.heap,$0) } }')
    api.insert(-1,'private func _jsHostValue(_ p:ProjectState,_ value:Value) throws -> Dynamic { guard case let .dynamic(d)=value else { throw VMError.thrown("INVALID_INPUT") }; if _dynamicCollectionSpec(d.tag) != nil { try _checkDynamicCollection(p.heap,d); return d }; let kind=try p.heap.jsKind(d); if ["jsobject","jsfunction","jssymbol"].contains(kind) { return d }; if kind=="jsnull", case .jsnull=d.value { return d }; if kind=="jsundefined", case .jsundefined=d.value { return d }; if kind=="text", case let .text(v?)=d.value, v.count<=1000000 { return d }; guard case let .dynamic(checked)=try _projectValue("dynamic",value) else { throw VMError.thrown("INVALID_INPUT") }; return checked }')
    api.insert(-1,'public func newJSSymbol(_ p:ProjectState,_ description:[UInt16]?=nil) throws -> Value { if let d=description, d.count>1000000 { throw VMError.thrown("INVALID_INPUT") }; let v=description == nil ? Dynamic('+swift(repr(Type('jsundefined')))+',.jsundefined) : Dynamic('+swift(repr(Type('text')))+',.text(description)); return .dynamic(try p.heap.jsSymbolNew(v)) }')
    api.insert(-1,'public func jsIteratorSymbol(_ p:ProjectState) throws -> Value { return .dynamic(try p.heap.jsSymbolIterator()) }')
    api.insert(-1,'public func configureJSGlobalThis(_ p:ProjectState,_ value:Value) throws { guard !p.heap.jsRealmUsed && p.heap.jsGlobalThis == nil else { throw VMError.unsupported("JavaScript realm already used or configured") }; guard case let .dynamic(d)=value, try p.heap.jsKind(d)=="jsobject", case let .jsobject(o)=d.value else { throw VMError.unsupported("invalid realm object") }; p.heap.jsGlobalThis=o }')
    api.insert(-1,'public func bootstrapJSGlobalThis(_ p:ProjectState) throws -> Value { guard !p.heap.jsRealmUsed && p.heap.jsGlobalThis == nil else { throw VMError.unsupported("JavaScript realm already used or configured") }; let value=try newJSObject(p); guard case let .dynamic(d)=value, case let .jsobject(o)=d.value else { throw VMError.unsupported("invalid realm object") }; try p.heap.jsObjectDefineDataDescriptor(o,Array("globalThis".utf16),d,true,false,true); try p.heap.jsObjectDefineDataDescriptor(o,Array("undefined".utf16),Dynamic('+swift(repr(Type('jsundefined')))+',.jsundefined),false,false,false); for (name,bits):(String,UInt64) in [("NaN",0x7ff8000000000000),("Infinity",0x7ff0000000000000)] { try p.heap.jsObjectDefineDataDescriptor(o,Array(name.utf16),Dynamic('+swift(repr(Type('f64')))+',.f64(bits)),false,false,false) }; for name in ["Object","Symbol"] { try p.heap.jsObjectDefineDataDescriptor(o,Array(name.utf16),p.heap.jsIntrinsicCallable(name),true,false,true) }; let rv=try newJSObject(p); guard case let .dynamic(reflect)=rv, case let .jsobject(ro)=reflect.value else { throw VMError.unsupported("invalid Reflect") }; for name in ["apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"] { try p.heap.jsObjectDefineDataDescriptor(ro,Array(name.utf16),p.heap.jsIntrinsicCallable("Reflect."+name),true,false,true) }; try p.heap.jsObjectUpdatePropertyDataDescriptor(ro,p.heap.jsSymbolWellKnown("toStringTag"),Dynamic('+swift(repr(Type('text')))+',.text(Array("Reflect".utf16))),true,false,false,true); try p.heap.jsObjectDefineDataDescriptor(o,Array("Reflect".utf16),reflect,true,false,true); try configureJSGlobalThis(p,value); return value }')
    api.insert(-1,'public func bootstrapJSGlobalThisWithDate(_ p:ProjectState) throws -> Value { let global=try bootstrapJSGlobalThis(p); guard case let .dynamic(d)=global, case let .jsobject(o)=d.value else { throw VMError.unsupported("invalid realm object") }; try p.heap.jsObjectDefineDataDescriptor(o,Array("Date".utf16),p.heap.jsDateConstructor(),true,false,true); return global }')
    api.insert(-1,'public func newJSObject(_ p:ProjectState) throws -> Value { let o=try p.heap.jsObjectNew(); try p.heap.jsSetPrototype(o,Dynamic('+swift(repr(Type('jsobject')))+',.jsobject(try p.heap.jsObjectDefaultPrototype()))); return .dynamic(Dynamic('+swift(repr(Type('jsobject')))+',.jsobject(o))) }')
    api.insert(-1,'private func _jsHostObject(_ p:ProjectState,_ value:Value) throws -> JSObj { let d=try _jsHostValue(p,value); guard try p.heap.jsKind(d)=="jsobject", case let .jsobject(o)=d.value else { throw VMError.thrown("INVALID_INPUT") }; return o }')
    api.insert(-1,'private func _jsHostKey(_ p:ProjectState,_ key:Value) throws -> Dynamic { if case let .text(v?)=key, v.count<=1000000 { return Dynamic('+swift(repr(Type('text')))+',.text(v)) }; let d=try _jsHostValue(p,key); guard try p.heap.jsKind(d)=="jssymbol" else { throw VMError.thrown("INVALID_INPUT") }; return d }')
    api.insert(-1,'public func jsGetProperty(_ p:ProjectState,_ object:Value,_ key:Value) throws -> Value { return .dynamic(try p.heap.jsObjectGetProperty(_jsHostObject(p,object),_jsHostKey(p,key))) }')
    api.insert(-1,'public func jsHasProperty(_ p:ProjectState,_ object:Value,_ key:Value,_ own:Bool=false) throws -> Bool { return try p.heap.jsObjectHasProperty(_jsHostObject(p,object),_jsHostKey(p,key),own) }')
    api.insert(-1,'public func jsSetProperty(_ p:ProjectState,_ object:Value,_ key:Value,_ value:Value,_ define:Bool=false) throws { let o=try _jsHostObject(p,object), k=try _jsHostKey(p,key), v=try _jsHostValue(p,value); try p.heap.jsObjectSetProperty(o,k,v,define) }')
    api.insert(-1,'public func jsDeleteProperty(_ p:ProjectState,_ object:Value,_ key:Value) throws -> Bool { return try p.heap.jsObjectDeleteProperty(_jsHostObject(p,object),_jsHostKey(p,key)) }')
    api.insert(-1,'public func referenceKind(_ nominal:String) throws -> String { let tags:[String:String]=['+(nominal_tags if nominal_tags else ':')+']; guard let tag=tags[nominal] else { throw VMError.thrown("INVALID_INPUT") }; return tag }')
    api.insert(-1,'public func referenceValue(_ state:ProjectState,_ handle:ObjectHandle,_ nominal:String) throws -> Value { guard handle.owner === state.heap else { throw VMError.thrown("INVALID_INPUT") }; return try _ownedProjectValue(state,referenceKind(nominal),.ref(handle.value)) }')
    api.insert(-1,'public func dynamicObject(_ state:ProjectState,_ handle:ObjectHandle,_ nominal:String) throws -> Value { let tags:[String:String]=['+(nominal_tags if nominal_tags else ':')+']; guard handle.owner === state.heap, let tag=tags[nominal] else { throw VMError.thrown("INVALID_INPUT") }; return try _ownedProjectValue(state,"dynamic",.dynamic(Dynamic(tag,.ref(handle.value)))) }')
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','f64','dynamic') or length!=Type('i32'): continue
        api.append('  if kind == '+swift(cid)+' { return '+swift(data.element.kind)+' }')
    api.extend(['  throw VMError.thrown("UNSUPPORTED_LIST_CLASS")','}',
      'public func newList(_ state:ProjectState,_ kind:String,_ items:[Value]) throws -> ObjectHandle { let element=try _listKind(kind); let checked=try items.map { try _ownedProjectValue(state,element,$0) }; let h=state.heap; guard h.sequence+2<=10000 && h.elements+checked.count<=1000000 && h.events.count+checked.count+2<=100000 else { throw VMError.thrown("RESOURCE_LIMIT") }; guard let a=try h.arrayNew(element,Int32(checked.count)) else { throw VMError.thrown("INVALID_INPUT") }; for (i,v) in checked.enumerated() { try h.arrayStore(a,Int32(i),v) }; guard let o=try h.allocate(kind,["data":.array(a),"length":.i32(Int32(checked.count))]) else { throw VMError.thrown("INVALID_INPUT") }; return ObjectHandle(h,o) }',
      'public func listItems(_ state:ProjectState,_ handle:ObjectHandle) throws -> [Value] { guard handle.owner === state.heap else { throw VMError.thrown("INVALID_INPUT") }; _ = try _listKind(handle.value.kind); guard case let .array(a?)?=handle.value.fields["data"], case let .i32(n)?=handle.value.fields["length"], Int(n)==a.values.count else { throw VMError.thrown("INVALID_INPUT") }; return a.values }'])
    api.extend(['public func dictionaryHandle(_ state:ProjectState,_ dictionary:Dict) throws -> DictionaryHandle { guard state.heap.dictionaries[ObjectIdentifier(dictionary)] === dictionary else { throw VMError.thrown("INVALID_INPUT") }; return DictionaryHandle(state.heap,dictionary) }',
      'public func newDictionary(_ state:ProjectState,_ kind:String,_ entries:[([Int32],Value)]) throws -> DictionaryHandle { let refs:[String:[String]]=['+(ref_tags if ref_tags else ':')+']; guard ["bool","i32","i64","f64","unicode","dynamic"].contains(kind) || refs[kind] != nil else { throw VMError.thrown("UNSUPPORTED_DICTIONARY_KIND") }; let checked=try entries.map { key,value -> ([Int32],Value) in guard key.count<=1000000 && key.allSatisfy({ $0>=0 && $0<=1114111 }) else { throw VMError.thrown("INVALID_INPUT") }; return (key,try _ownedProjectValue(state,kind,value)) }; let keys=Set(checked.map { $0.0 }); let h=state.heap; guard h.sequence+1<=10000 && h.elements+keys.count<=1000000 && h.keyUnits+keys.reduce(0, { $0+$1.count })<=1000000 && h.events.count+checked.count+1<=100000 else { throw VMError.thrown("RESOURCE_LIMIT") }; guard let d=try h.dictNew(kind) else { throw VMError.thrown("INVALID_INPUT") }; for (key,value) in checked { try h.dictSet(d,key,value) }; return DictionaryHandle(h,d) }',
      'public func dictionaryItems(_ state:ProjectState,_ handle:DictionaryHandle) throws -> [([Int32],Value)] { guard handle.owner === state.heap else { throw VMError.thrown("INVALID_INPUT") }; return try handle.value.order.map { key in guard let value=handle.value.values[key] else { throw VMError.thrown("INVALID_INPUT") }; return (key,try _ownedProjectValue(state,handle.value.kind,value)) } }'])
    api.extend(['public func arrayHandle(_ state:ProjectState,_ array:Arr) throws -> ArrayHandle { guard state.heap.arrays[ObjectIdentifier(array)] === array else { throw VMError.thrown("INVALID_INPUT") }; return ArrayHandle(state.heap,array) }',
      'public func newArray(_ state:ProjectState,_ kind:String,_ items:[Value]) throws -> ArrayHandle { guard ["bool","i32","i64","f64","dynamic"].contains(kind) else { throw VMError.thrown("INVALID_INPUT") }; let checked=try items.map { try _ownedProjectValue(state,kind,$0) }; let h=state.heap; guard h.sequence+1<=10000 && h.elements+checked.count<=1000000 && h.events.count+checked.count+1<=100000 else { throw VMError.thrown("RESOURCE_LIMIT") }; guard let a=try h.arrayNew(kind,Int32(checked.count)) else { throw VMError.thrown("INVALID_INPUT") }; for (i,v) in checked.enumerated() { try h.arrayStore(a,Int32(i),v) }; return ArrayHandle(h,a) }',
      'public func arrayItems(_ state:ProjectState,_ handle:ArrayHandle) throws -> [Value] { guard handle.owner === state.heap else { throw VMError.thrown("INVALID_INPUT") }; return handle.value.values }'])
    api.extend(['private func _ownedAddress(_ p:ProjectState,_ h:AddressHandle,_ kind:String) throws -> Addr { guard h.owner === p.heap && h.value.owner === p.heap && h.value.kind==kind else { throw VMError.thrown("INVALID_INPUT") }; return h.value }',
      'public func arrayAddress(_ p:ProjectState,_ h:ArrayHandle,_ kind:String,_ offset:Int64) throws -> AddressHandle { guard h.owner === p.heap && h.value.kind==kind && ["bool","i32","i64","f64"].contains(kind), let a=try p.heap.addressArray(h.value,offset) else { throw VMError.thrown("INVALID_INPUT") }; return AddressHandle(p.heap,a) }',
      'public func fieldAddress(_ p:ProjectState,_ h:ObjectHandle,_ field:String) throws -> AddressHandle { guard h.owner === p.heap, let a=try p.heap.addressField(h.value,field) else { throw VMError.thrown("INVALID_INPUT") }; return AddressHandle(p.heap,a) }',
      'public func addressHandle(_ p:ProjectState,_ value:Value) throws -> AddressHandle { guard case let .address(a?)=value, a.owner === p.heap else { throw VMError.thrown("INVALID_INPUT") }; return AddressHandle(p.heap,a) }',
      'public func addressRead(_ p:ProjectState,_ h:AddressHandle,_ kind:String) throws -> Value { return try _ownedProjectValue(p,kind,p.heap.addressLoad(_ownedAddress(p,h,kind))) }',
      'public func addressWrite(_ p:ProjectState,_ h:AddressHandle,_ kind:String,_ value:Value) throws { try p.heap.addressStore(_ownedAddress(p,h,kind),_ownedProjectValue(p,kind,value)) }',
      'public func addressAdvance(_ p:ProjectState,_ h:AddressHandle,_ kind:String,_ delta:Int64) throws -> AddressHandle { guard let a=try p.heap.addressAdd(_ownedAddress(p,h,kind),delta) else { throw VMError.thrown("INVALID_INPUT") }; return AddressHandle(p.heap,a) }',
      'public func invalidateAddress(_ p:ProjectState,_ h:AddressHandle,_ kind:String) throws { let a=try _ownedAddress(p,h,kind); _ = try p.heap.addressCheck(a); if let b=a.base as? Arr { try p.heap.addressInvalidate(b) } else if let b=a.base as? Obj { try p.heap.addressInvalidate(b) } else { throw VMError.thrown("INVALID_INPUT") } }'])
    startup=[]
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        bindings=',effectArtifacts,effectAdapters,effectPermissions' if effect_manifest is not None else ''
        startup.append('  _ = try '+call+'(p'+bindings+').result.get()')
    if startup: prefix=prefix.replace('public init(_ initial:[String:Value])', 'fileprivate init(_ initial:[String:Value])',1)
    init='\npublic func newInitializedProject(realmSetup:((ProjectState) throws -> Void)?=nil) throws -> ProjectState {\n  let p=try ProjectState(['+(', '.join(values) if values else ':')+'])\n  try realmSetup?(p)\n'+'\n'.join(startup)+'\n  return p\n}\n'
    if effect_manifest is not None and startup:
        init='\npublic func newInitializedProjectWithEffects(_ effectArtifacts:[String:Data],_ effectAdapters:[String:([Value]) throws -> Value],_ effectPermissions:Set<String>,realmSetup:((ProjectState) throws -> Void)?=nil) throws -> ProjectState {\n  guard _bindEffects(effectArtifacts,effectAdapters,effectPermissions) != nil else { throw VMError.thrown("INVALID_EFFECT_BINDING") }\n  let p=try ProjectState(['+(', '.join(values) if values else ':')+'])\n  try realmSetup?(p)\n'+'\n'.join(startup)+'\n  return p\n}\n'
    if guard_lifecycle: init=init.replace('  try realmSetup?(p)\n','  p.initializationState=1; do { try realmSetup?(p)\n',1).replace('  return p\n}\n','  p.initializationState=0; return p } catch { p.initializationState=2; throw error }\n}\n',1)
    result={'source':prefix+'\n'.join(parts)+'\n'.join(api)+init,'public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if effect_manifest is not None: result['effectManifest']=effect_manifest
    return result
