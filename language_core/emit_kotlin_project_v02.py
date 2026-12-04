"""Experimental Kotlin multi-entry source with one shared project heap."""
import hashlib
import copy
import re
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_kotlin_v02 import emit_kotlin
from .schema_v02 import materialize
from .values_v02 import Type


def emit_kotlin_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    from .effects_v02 import project_effect_manifests
    _,effect_union=project_effect_manifests(collection)
    effect_manifest=effect_union if effect_union['effects'] else None
    if effect_manifest is not None and collection.get('initializers') and not guard_lifecycle: fail('UNSUPPORTED_FEATURE','Kotlin effect initializer requires private lifecycle entries')
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            source=emit_kotlin(program,global_manifest=manifest,effect_manifest=effect_manifest,_allow_extra_effects=effect_manifest is not None,_owned_aggregate=owned,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=True);match=re.search(r'\n  private fun (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match or not source.endswith('}\n'): fail('INVALID_PROGRAM','Kotlin emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:-2]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Kotlin runtime mismatch')
            tail=re.sub(r'\b_f([0-9a-f]{32})\b',lambda m:'_f'+m.group(1)+'_'+suffix,tail)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('  fun run(', '  fun '+public+'(')
            if module['name']+'::'+entry['name'] in internal_entries: tail=tail.replace('  fun '+public+'(', '  private fun '+public+'(',1)
            elif guard_lifecycle:
                marker='val heap=project.heap;'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','Kotlin project lifecycle layout')
                tail=tail.replace(marker,'check(project.initializationState==0) { "CONFLICT: project initialization unavailable" }; '+marker,1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];raw=name.encode('utf-16-le');key='String(charArrayOf('+', '.join(str(raw[i] | raw[i+1]<<8)+'.toChar()' for i in range(0,len(raw),2))+'))'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='intArrayOf('+', '.join(str(x) for x in value.units)+')'
        elif kind=='unicode': expression='intArrayOf('+', '.join(str(x) for x in value.points)+')'
        elif kind=='f64': expression='F64(java.lang.Long.parseUnsignedLong("'+format(value.bits,'016x')+'",16))'
        elif kind=='bigint': expression='java.math.BigInteger("'+str(value)+'")'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='Dynamic("'+repr(Type(value.type.kind))+'",null)'
        elif kind=='i32': expression='Int.MIN_VALUE' if value==-(1<<31) else str(value)
        elif kind=='i64': expression='Long.MIN_VALUE' if value==-(1<<63) else str(value)+'L'
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression='UnsignedSliceInitial('+str(value['kind']=='goUnsignedSliceNil').lower()+',listOf('+', '.join('java.math.BigInteger("'+x+'")' for x in value.get('values',[]))+'))'
        else: fail('UNSUPPORTED_FEATURE','Kotlin project global initializer')
        values.append(key+' to '+expression)
    def kt(value):
        raw=value.encode('utf-16-le','surrogatepass');return 'String(charArrayOf('+', '.join(str(raw[i] | raw[i+1]<<8)+'.toChar()' for i in range(0,len(raw),2))+'))'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    api=['  private fun _objectValue(kind:String,value:Any?):Any? { when(kind) { "bool" -> require(value is Boolean); "i32" -> require(value is Int); "i64" -> require(value is Long); "bigint" -> { require(value is java.math.BigInteger); _big(value) }; "f64" -> require(value is F64); "unicode" -> { require(value is IntArray && value.size<=1000000 && value.all { it>=0 && it<=1114111 }); return value.clone() }; else -> error("invalid object field") }; return value }', '  private fun _objectField(project:Project,value:Any?,allowed:Set<String>,nullable:Boolean):Obj? { if(value==null && nullable) return null; require(value is ObjectHandle && value.owner===project.heap && value.value.owner===project.heap && value.value.kind in allowed); project.heap.checkOwnedAlive(value.value); return value.value }', '  fun newObject(project:Project,kind:String,fields:Map<String,Any?>):ObjectHandle {']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode','ref','array') or t.nullable and t.kind!='ref' or t.kind=='array' and (t.element.kind!='bigint' or t.element.nullable) for t in fields.values()): continue
        keys=', '.join(kt(name) for name in fields);checks=', '.join(('_objectField(project,fields['+kt(name)+'],setOf('+', '.join(kt(child) for child in classes if t.nominal in class_mro[child])+'),'+str(t.nullable).lower()+')') if t.kind=='ref' else '_unsignedArrayField(project,fields['+kt(name)+'])' if t.kind=='array' else '_objectValue('+kt(t.kind)+',fields['+kt(name)+'])' for name,t in fields.items())
        api.append('    if(kind=='+kt(cid)+') { require(fields.keys==setOf('+keys+')); return ObjectHandle(project.heap,project.heap.allocate(kind,listOf('+keys+'),listOf('+checks+'))) }')
    api.extend(['    error("unsupported object class")','  }','  fun objectFields(project:Project,handle:ObjectHandle):Map<String,Any?> { require(handle.owner === project.heap); project.heap.checkOwnedAlive(handle.value); return handle.value.fields.mapValues { (_,v) -> if(v is IntArray) v.clone() else if(v is Obj) ObjectHandle(project.heap,v) else if(v is Arr) ArrayHandle(project.heap,v) else v } }'])
    api.extend(['  private fun _unsignedArrayField(project:Project,value:Any?):Arr { require(value is ArrayHandle && value.owner===project.heap && project.heap.ownedArrays.contains(value.value) && value.value.kind=="bigint"); return value.value }', '  fun readUnsignedSliceGlobal(project:Project,name:String):ObjectHandle { val value=_globalRead(project.heap,name); require(value is Obj); return ObjectHandle(project.heap,value) }', '  fun writeUnsignedSliceGlobal(project:Project,name:String,value:ObjectHandle) { require(value.owner===project.heap); _globalWrite(project.heap,name,value.value) }', '  fun writeBigintArray(project:Project,array:ArrayHandle,index:Int,value:java.math.BigInteger) { project.heap.arrayStore(_unsignedArrayField(project,array),index,_big(value)) }'])
    kinds=('bool','i32','i64','bigint','f64','unicode')
    tags='; '.join(kt(repr(Type(k)))+' -> '+kt(k) for k in kinds)
    ref_cases='; '.join(kt(repr(Type('ref',cid,nullable)))+' -> { val o=d.value as? Obj ?: error("invalid dynamic ref"); require(o.kind in setOf('+', '.join(kt(child) for child in classes if cid in class_mro[child])+')); return Dynamic(d.tag,o) }' for cid in classes for nullable in (False,True))
    branch='"dynamic" -> { val d=when(value) { is DynamicHandle -> value.value; is Dynamic -> value; else -> error("invalid dynamic") }; '+'_collectionSpec(d.tag)?.let { return d }; '+('when(d.tag) { '+ref_cases+'; else -> {} }; ' if ref_cases else '')+'val tagKind=when(d.tag) { '+tags+'; else -> error("invalid dynamic tag") }; return Dynamic(d.tag,_objectValue(tagKind,d.value)) }; '
    ref_kind_cases='; '.join(kt(repr(Type('ref',cid)))+' -> { val o=when(value) { is ObjectHandle -> value.value; is Obj -> value; else -> error("invalid object reference") }; require(o.kind in setOf('+', '.join(kt(child) for child in classes if cid in class_mro[child])+')); return o }' for cid in classes)
    api[0]=api[0].replace('when(kind) { ', 'when(kind) { '+branch+(ref_kind_cases+'; ' if ref_kind_cases else ''))
    kind_cases='; '.join(kt(k)+' -> '+kt(repr(Type(k))) for k in kinds)
    api.append('  fun dynamicValue(kind:String,value:Any?):DynamicHandle { val tag=when(kind) { '+kind_cases+'; else -> error("invalid dynamic kind") }; return DynamicHandle(Dynamic(tag,_objectValue(kind,value))) }')
    api.append('  fun dynamicContents(handle:DynamicHandle):Any? { val value=handle.value.value; return if(value is IntArray) value.clone() else value }')
    api.append('  private fun _ownedValue(project:Project,kind:String,value:Any?):Any? { val v=_objectValue(kind,value); if(v is Obj) require(v.owner === project.heap); if(v is Dynamic && v.value is Obj) require(v.value.owner === project.heap); if(v is Dynamic && _collectionSpec(v.tag)!=null) _ownedCollection(project.heap,v); return v }')
    api.extend([
      '  fun attachSymbolAgent(project:Project,agent:SymbolAgent) { require(project.heap.jsAgent==null && project.heap.jsSymbolRegistry.isEmpty()); project.heap.jsAgent=agent }',
      '  fun registeredJavaScriptSymbol(project:Project,key:String):DynamicHandle { require(project.heap.jsAgent!=null && project.initializationState==0); return DynamicHandle(project.heap.jsRegisteredSymbol(key)) }',
      '  fun importRegisteredJavaScriptSymbol(destination:Project,source:Project,symbol:DynamicHandle):DynamicHandle { require(destination.initializationState==0 && source.initializationState==0 && destination.heap.jsAgent!=null && destination.heap.jsAgent===source.heap.jsAgent); return DynamicHandle(destination.heap.jsRegisteredSymbol(source.heap.jsRegisteredSymbolKey(symbol.value))) }',
      '  fun wellKnownJavaScriptSymbol(project:Project,name:String):DynamicHandle { require(project.initializationState==0 && project.heap.jsAgent!=null); return DynamicHandle(if(name=="iterator") project.heap.jsSymbolIterator() else project.heap.jsSymbolWellKnown(name)) }',
      '  fun importJavaScriptSymbol(destination:Project,source:Project,symbol:DynamicHandle):DynamicHandle { val src=source.heap; val dst=destination.heap; val agent=src.jsAgent; require(source.initializationState==0 && destination.initializationState==0 && agent!=null && agent===dst.jsAgent && src.jsKind(symbol.value)=="jssymbol"); if(destination===source) return symbol; val raw=symbol.value.value as JSSymbol; src.jsSymbolRegistryReverse[raw]?.let { return DynamicHandle(dst.jsRegisteredSymbol(it)) }; if(raw===src.jsIteratorSymbol) return DynamicHandle(dst.jsSymbolIterator()); for((name,value) in src.jsWellKnownSymbols) if(value.value===raw) return DynamicHandle(dst.jsSymbolWellKnown(name)); val prior=src.jsSymbolOrigins[raw]; val fresh=prior==null; val origin=prior ?: Any(); dst.jsOriginValues[origin]?.let { return DynamicHandle(it) }; val result=agent.internUnique(fresh) { val description=if(raw.description==null) Dynamic('+kt(repr(Type('jsundefined')))+',null) else Dynamic('+kt(repr(Type('text')))+',raw.description); val local=dst.jsSymbolNew(description); if(fresh) { src.jsSymbolOrigins[raw]=origin; src.jsOriginValues[origin]=symbol.value }; dst.jsSymbolOrigins[local.value as JSSymbol]=origin; dst.jsOriginValues[origin]=local; local }; return DynamicHandle(result) }',
      '  fun newJSSymbol(project:Project,description:String?=null):DynamicHandle { val d=if(description==null) Dynamic('+kt(repr(Type('jsundefined')))+',null) else { require(description.length<=1000000); Dynamic('+kt(repr(Type('text')))+',description) }; return DynamicHandle(project.heap.jsSymbolNew(d)) }',
      '  fun jsIteratorSymbol(project:Project):DynamicHandle = DynamicHandle(project.heap.jsSymbolIterator())',
      '  fun configureJSGlobalThis(project:Project,value:DynamicHandle) { val h=project.heap; require(!h.jsRealmUsed && h.jsGlobalThis==null); require(h.jsKind(value.value)=="jsobject"); h.jsGlobalThis=value.value.value as JSObj }',
      '  fun bootstrapJSGlobalThis(project:Project):DynamicHandle { val h=project.heap; require(!h.jsRealmUsed && h.jsGlobalThis==null); val d=newJSObject(project); h.jsObjectDefineDataDescriptor(d.value.value as JSObj,"globalThis",d.value,true,false,true); h.jsObjectDefineDataDescriptor(d.value.value as JSObj,"undefined",Dynamic('+kt(repr(Type('jsundefined')))+',null),false,false,false); for((name,bits) in listOf("NaN" to "7ff8000000000000","Infinity" to "7ff0000000000000")) h.jsObjectDefineDataDescriptor(d.value.value as JSObj,name,Dynamic('+kt(repr(Type('f64')))+',F64(java.lang.Long.parseUnsignedLong(bits,16))),false,false,false); for(name in listOf("Object","Symbol")) h.jsObjectDefineDataDescriptor(d.value.value as JSObj,name,h.jsIntrinsicCallable(name),true,false,true); val reflect=newJSObject(project); for(name in listOf("apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf")) h.jsObjectDefineDataDescriptor(reflect.value.value as JSObj,name,h.jsIntrinsicCallable("Reflect."+name),true,false,true); h.jsObjectUpdatePropertyDataDescriptor(reflect.value.value as JSObj,h.jsSymbolWellKnown("toStringTag"),Dynamic('+kt(repr(Type('text')))+',"Reflect"),true,false,false,true); h.jsObjectDefineDataDescriptor(d.value.value as JSObj,"Reflect",reflect.value,true,false,true); configureJSGlobalThis(project,d); return d }',
      '  fun revokeJSClock(project:Project) { project.heap.jsClock=null }',
      '  fun revokeJSTimezone(project:Project) { project.heap.jsTimezone=null; project.heap.jsTimezoneToLocal=null; project.heap.jsTimezoneName=null }',
      '  fun configureJSTimezone(project:Project,artifact:ByteArray,digest:String,permission:String,permissions:Set<String>,adapter:(Long)->Long) { val h=project.heap;check(!h.jsRealmUsed && h.jsTimezone==null);require(permission.isNotEmpty() && permission.toByteArray(Charsets.UTF_8).size<=4096 && permissions.contains(permission) && digest.matches(Regex("[0-9a-f]{64}")));val actual=java.security.MessageDigest.getInstance("SHA-256").digest(artifact).joinToString("") { "%02x".format(it.toInt() and 255) };require(actual==digest);h.jsTimezone=adapter }',
      '  fun configureJSUTCToLocal(project:Project,artifact:ByteArray,digest:String,permission:String,permissions:Set<String>,adapter:(Long)->Long) { val h=project.heap;check(!h.jsRealmUsed && h.jsTimezoneToLocal==null);require(permission.isNotEmpty() && permission.toByteArray(Charsets.UTF_8).size<=4096 && permissions.contains(permission) && digest.matches(Regex("[0-9a-f]{64}")));val actual=java.security.MessageDigest.getInstance("SHA-256").digest(artifact).joinToString("") { "%02x".format(it.toInt() and 255) };require(actual==digest);h.jsTimezoneToLocal=adapter }',
      '  fun configureJSTimezoneName(project:Project,artifact:ByteArray,digest:String,permission:String,permissions:Set<String>,adapter:(Long)->String) { val h=project.heap;check(!h.jsRealmUsed && h.jsTimezoneName==null);require(permission.isNotEmpty() && permission.toByteArray(Charsets.UTF_8).size<=4096 && permissions.contains(permission) && digest.matches(Regex("[0-9a-f]{64}")));val actual=java.security.MessageDigest.getInstance("SHA-256").digest(artifact).joinToString("") { "%02x".format(it.toInt() and 255) };require(actual==digest);h.jsTimezoneName=adapter }',
      '  fun configureJSClock(project:Project,artifact:ByteArray,digest:String,permission:String,permissions:Set<String>,adapter:()->Long) { val h=project.heap;check(!h.jsRealmUsed && h.jsClock==null); require(permission.isNotEmpty() && permission.toByteArray(Charsets.UTF_8).size<=4096 && permissions.contains(permission) && digest.matches(Regex("[0-9a-f]{64}"))); val actual=java.security.MessageDigest.getInstance("SHA-256").digest(artifact).joinToString("") { "%02x".format(it.toInt() and 255) };require(actual==digest);h.jsClock=adapter }',
      '  fun bootstrapJSGlobalThisWithDate(project:Project):DynamicHandle { val global=bootstrapJSGlobalThis(project);project.heap.jsObjectDefineDataDescriptor(global.value.value as JSObj,"Date",project.heap.jsDateConstructor(),true,false,true);return global }',
      '  fun newJSObject(project:Project):DynamicHandle { val h=project.heap; val o=h.jsObjectNew(); h.jsSetPrototype(o,Dynamic('+kt(repr(Type('jsobject')))+',h.jsObjectDefaultPrototype())); return DynamicHandle(Dynamic('+kt(repr(Type('jsobject')))+',o)) }',
      '  private fun jsHostObject(project:Project,objectValue:DynamicHandle):JSObj { val d=objectValue.value; require(project.heap.jsKind(d)=="jsobject"); return d.value as JSObj }',
      '  private fun jsHostKey(project:Project,key:Any):Dynamic { if(key is String) { require(key.length<=1000000); return Dynamic('+kt(repr(Type('text')))+',key) }; require(key is DynamicHandle && project.heap.jsKind(key.value)=="jssymbol"); return key.value }',
      '  private fun jsHostValue(project:Project,value:DynamicHandle):Dynamic { val d=value.value; if(_collectionSpec(d.tag)!=null) return _ownedCollection(project.heap,d); val kind=project.heap.jsKind(d); if(kind in setOf("jsobject","jsfunction","jssymbol")) return d; if(kind in setOf("jsnull","jsundefined")) { require(d.value==null); return d }; if(kind=="text") { require(d.value is String && d.value.length<=1000000); return d }; return _ownedValue(project,"dynamic",value) as Dynamic }',
      '  fun jsGetProperty(project:Project,objectValue:DynamicHandle,key:Any):DynamicHandle = DynamicHandle(project.heap.jsObjectGetProperty(jsHostObject(project,objectValue),jsHostKey(project,key)))',
      '  fun jsHasProperty(project:Project,objectValue:DynamicHandle,key:Any,own:Boolean=false):Boolean = project.heap.jsObjectHasProperty(jsHostObject(project,objectValue),jsHostKey(project,key),own)',
      '  fun jsSetProperty(project:Project,objectValue:DynamicHandle,key:Any,value:DynamicHandle,define:Boolean=false) { val o=jsHostObject(project,objectValue); val k=jsHostKey(project,key); val v=jsHostValue(project,value); project.heap.jsObjectSetProperty(o,k,v,define) }',
      '  fun jsDeleteProperty(project:Project,objectValue:DynamicHandle,key:Any):Boolean = project.heap.jsObjectDeleteProperty(jsHostObject(project,objectValue),jsHostKey(project,key))'])
    api.append('  fun referenceKind(nominal:String):String {')
    for cid in sorted(classes): api.append('    if(nominal=='+kt(cid)+') return '+kt(repr(Type('ref',cid))))
    api.extend(['    error("unknown nominal")','  }'])
    api.append('  fun dynamicObject(project:Project,handle:ObjectHandle,nominal:String):DynamicHandle { require(handle.owner === project.heap && handle.value.owner === project.heap)')
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]]
        api.append('    if(nominal=='+kt(cid)+' && handle.value.kind in setOf('+', '.join(kt(child) for child in allowed)+')) return DynamicHandle(Dynamic('+kt(repr(Type('ref',cid)))+',handle.value))')
    api.extend(['    error("invalid dynamic nominal")','  }'])
    for container,element_kinds,handle in (('array',('bool','i32','i64','bigint','f64','dynamic'),'ArrayHandle'),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'),'DictionaryHandle')):
        label='Array' if container=='array' else 'Dictionary';inner='Arr' if container=='array' else 'Dict'
        cases='; '.join(kt(kind)+' -> if(nullable) '+kt(repr(Type(container,nullable=True,element=Type(kind))))+' else '+kt(repr(Type(container,element=Type(kind)))) for kind in element_kinds)
        api.append('  fun dynamic'+label+'(project:Project,handle:'+handle+'?,kind:String,nullable:Boolean=false):DynamicHandle { require(handle!=null || nullable); if(handle!=null) require(handle.owner===project.heap && handle.value.kind==kind); val tag=when(kind) { '+cases+'; else -> error("unsupported collection kind") }; return DynamicHandle(_ownedCollection(project.heap,Dynamic(tag,handle?.value))) }')
        api.append('  fun dynamic'+label+'Handle(project:Project,handle:DynamicHandle,kind:String):'+handle+'? { val d=_ownedCollection(project.heap,handle.value); val spec=_collectionSpec(d.tag)!!; require(spec.first=='+kt(container)+' && spec.second==kind); val v=d.value ?: return null; return '+handle+'(project.heap,v as '+inner+') }')
    api.extend(['  fun newArray(project:Project,kind:String,items:List<Any?>):ArrayHandle { require(kind in setOf("bool","i32","i64","bigint","f64","dynamic")); val checked=items.map { _ownedValue(project,kind,it) }; val h=project.heap; require(h.sequence+1<=10000 && h.elements+checked.size<=1000000 && h.events.size+checked.size+1<=100000); val a=h.arrayNew(kind,checked.size); checked.forEachIndexed { i,v -> h.arrayStore(a,i,v) }; return ArrayHandle(h,a) }',
      '  fun arrayItems(project:Project,handle:ArrayHandle):List<Any?> { require(handle.owner === project.heap && handle.value.owner === project.heap); return handle.value.values.map { if(it is Dynamic) DynamicHandle(it) else it } }'])
    api.append('  private fun _listKind(kind:String):String {')
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','bigint','f64','dynamic') or length!=Type('i32'): continue
        api.append('    if(kind=='+kt(cid)+') return '+kt(data.element.kind))
    api.extend(['    error("unsupported list class")','  }',
      '  fun newList(project:Project,kind:String,items:List<Any?>):ObjectHandle { val element=_listKind(kind); val checked=items.map { _ownedValue(project,element,it) }; val h=project.heap; require(h.sequence+2<=10000 && h.elements+checked.size<=1000000 && h.events.size+checked.size+2<=100000); val data=h.arrayNew(element,checked.size); checked.forEachIndexed { i,v -> h.arrayStore(data,i,v) }; return ObjectHandle(h,h.allocate(kind,listOf("data","length"),listOf(data,checked.size))) }',
      '  fun listItems(project:Project,handle:ObjectHandle):List<Any?> { require(handle.owner === project.heap); _listKind(handle.value.kind); val data=handle.value.fields["data"] as? Arr ?: error("invalid list data"); val length=handle.value.fields["length"] as? Int ?: error("invalid list length"); require(length==data.values.size); return data.values.map { if(it is Dynamic) DynamicHandle(it) else it } }'])
    api.extend(['  data class DictionaryEntry(val key:IntArray,val value:Any?)',
      '  fun newDictionary(project:Project,kind:String,entries:List<DictionaryEntry>):DictionaryHandle { require(kind in setOf("bool","i32","i64","bigint","f64","unicode","dynamic"'+''.join(', '+kt(repr(Type('ref',cid))) for cid in classes)+')); val checked=entries.map { require(it.key.size<=1000000 && it.key.all { x -> x>=0 && x<=1114111 }); DictionaryEntry(it.key.clone(),_ownedValue(project,kind,it.value)) }; val keys=checked.map { it.key.toList() }.toSet(); val h=project.heap; require(h.sequence+1<=10000 && h.elements+keys.size<=1000000 && h.keyUnits+keys.sumOf { it.size }<=1000000 && h.events.size+checked.size+1<=100000); val d=h.dictNew(kind); checked.forEach { h.dictSet(d,it.key,it.value) }; return DictionaryHandle(h,d) }',
      '  fun dictionaryItems(project:Project,handle:DictionaryHandle):List<DictionaryEntry> { require(handle.owner === project.heap); return handle.value.values.map { (key,value) -> DictionaryEntry(key.toIntArray(),if(value is Dynamic) DynamicHandle(value) else if(value is Obj) ObjectHandle(project.heap,value) else _objectValue(handle.value.kind,value)) } }'])
    api.extend(['  private fun ownedAddress(p:Project,h:AddressHandle,kind:String):Addr { require(h.owner===p.heap && p.heap.addressIs(h.value,kind)); return h.value }',
      '  fun arrayAddress(p:Project,h:ArrayHandle,kind:String,offset:Long):AddressHandle { require(h.owner===p.heap && h.value.owner===p.heap && h.value.kind==kind && kind in setOf("bool","i32","i64","f64")); return AddressHandle(p.heap,p.heap.addressArray(h.value,offset)) }',
      '  fun fieldAddress(p:Project,h:ObjectHandle,field:String):AddressHandle { require(h.owner===p.heap && h.value.owner===p.heap); return AddressHandle(p.heap,p.heap.addressField(h.value,field)) }',
      '  fun addressRead(p:Project,h:AddressHandle,kind:String):Any? = _objectValue(kind,p.heap.addressLoad(ownedAddress(p,h,kind)))',
      '  fun addressWrite(p:Project,h:AddressHandle,kind:String,value:Any?) { p.heap.addressStore(ownedAddress(p,h,kind),_objectValue(kind,value)) }',
      '  fun addressAdvance(p:Project,h:AddressHandle,kind:String,delta:Long):AddressHandle = AddressHandle(p.heap,p.heap.addressAdd(ownedAddress(p,h,kind),delta))',
      '  fun invalidateAddress(p:Project,h:AddressHandle,kind:String) { p.heap.addressInvalidate(ownedAddress(p,h,kind).base) }'])
    startup=[]
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        bindings=',effectArtifacts,effectAdapters,effectPermissions' if effect_manifest is not None else ''
        startup.append('    run { val r='+call+'(p'+bindings+'); if(r.kind!="return") { val value=r.value; if(value is PException) throw VMThrow(value.type,value); throw VMThrow(value as String) } }')
    if startup: prefix=prefix.replace('  fun newProject(', '  private fun newProject(',1)
    init='  fun newInitializedProject(realmSetup:((Project)->Unit)?=null):Project {\n    val p=newProject(mapOf('+', '.join(values)+'))\n    realmSetup?.invoke(p)\n'+'\n'.join(startup)+'\n    return p\n  }\n'
    if effect_manifest is not None and startup:
        init='  fun newInitializedProjectWithEffects(effectArtifacts:Map<String,ByteArray>,effectAdapters:Map<String,(List<Any>)->Any>,effectPermissions:Set<String>,realmSetup:((Project)->Unit)?=null):Project {\n    _bindEffects(effectArtifacts,effectAdapters,effectPermissions)\n    val p=newProject(mapOf('+', '.join(values)+'))\n    realmSetup?.invoke(p)\n'+'\n'.join(startup)+'\n    return p\n  }\n'
    if guard_lifecycle: init=init.replace('    realmSetup?.invoke(p)\n','    p.initializationState=1; try { realmSetup?.invoke(p)\n',1).replace('    return p\n  }','    p.initializationState=0; return p } catch(failure:Throwable) { p.initializationState=2; throw failure }\n  }',1)
    result={'source':prefix+'\n'.join(parts)+'\n'.join(api)+'\n'+init+'}\n','public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if effect_manifest is not None: result['effectManifest']=effect_manifest
    return result
