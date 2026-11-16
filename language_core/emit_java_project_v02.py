"""Experimental single-class Java multi-entry emitter with one project heap."""
import hashlib
import copy
import re
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_java_v02 import emit_java
from .schema_v02 import materialize
from .values_v02 import Type


def emit_java_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    # All entries share one nominal universe.  Materialize the union in each
    # emitted program so runtime helpers and address-field contracts agree.
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set();contracts={}
    from .effects_v02 import project_effect_manifests
    _,effect_union=project_effect_manifests(collection)
    contracts={item['symbol']:item for item in effect_union['effects']}
    if contracts and collection.get('initializers') and not guard_lifecycle: fail('UNSUPPORTED_FEATURE','Java project effect initializers require private lifecycle entries')
    effect_manifest={'format':'0.1','effects':[contracts[name] for name in sorted(contracts)]} if contracts else None
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            source=emit_java(program,global_manifest=manifest,effect_manifest=effect_manifest,_allow_extra_effects=effect_manifest is not None,_callback_graph=graph)
            match=re.search(r'\n  private static [^\n]* (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match or not source.endswith('}\n'): fail('INVALID_PROGRAM','Java emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:-2]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Java runtime mismatch')
            # Keep each entry's static functions distinct; graph equality is checked at callback invocation.
            tail=re.sub(r'\b_f([0-9a-f]{32})\b',lambda m:'_f'+m.group(1)+'_'+suffix,tail)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('public static Result run(', 'public static Result '+public+'(')
            if module['name']+'::'+entry['name'] in internal_entries: tail=tail.replace('public static Result '+public+'(', 'private static Result '+public+'(',1)
            elif guard_lifecycle:
                marker='Heap _heap=project.heap;'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','Java project lifecycle layout')
                tail=tail.replace(marker,'if(project.initializationState!=0) throw new IllegalStateException("CONFLICT: project initialization unavailable"); '+marker,1)
            source_manifest=entry.get('sourceManifest',{})
            if source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True:
                _,instructions=materialize(program)
                refs=['_v'+op['id'] for op in instructions if op['op']=='input' and op['type'].kind=='ref' and op['type'].nullable]
                invocation='    _heap.claimOwned(new Obj[]{'+', '.join('('+v+'==null ? null : '+v+'.value)' for v in refs)+'});\n'
                marker='    try { Object value=_execute_'+suffix+'('
                if marker not in tail: fail('INVALID_PROGRAM','Java owned project entry layout')
                tail=tail.replace(marker,invocation+marker,1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind']
        raw=name.encode('utf-16-le');key='new String(new char[]{'+', '.join('(char)'+str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'})'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='new byte[]{'+', '.join('(byte)'+str(x) for x in value.units)+'}'
        elif kind=='unicode': expression='new int[]{'+', '.join(str(x) for x in value.points)+'}'
        elif kind=='f64': expression='new F64(0x'+format(value.bits,'016x')+'L)'
        elif kind=='bigint': expression='new java.math.BigInteger("'+str(value)+'")'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='dynamicJSNull()' if value.type.kind=='jsnull' else 'dynamicJSUndefined()'
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'):
            expression='new GoUnsignedSliceNil()' if value['kind']=='goUnsignedSliceNil' else 'new GoUnsignedSliceLiteral(new java.math.BigInteger[]{'+', '.join('new java.math.BigInteger("'+x+'")' for x in value['values'])+'})'
        elif kind=='i32': expression='Integer.MIN_VALUE' if value==-(1<<31) else str(value)
        elif kind=='i64': expression='Long.MIN_VALUE' if value==-(1<<63) else str(value)+'L'
        else: fail('UNSUPPORTED_FEATURE','Java project global initializer')
        values.append('    initial.put('+key+', '+expression+');')
    def java_string(value):
        raw=value.encode('utf-16-le','surrogatepass')
        return 'new String(new char[]{'+', '.join('(char)'+str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'})'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    api=['  private static Object _objectField(Project p,Object value,String[] allowed,boolean nullable) { if(value==null && nullable) return null; if(!(value instanceof ObjectHandle h) || h.heap!=p.heap || h.value.owner!=p.heap || !java.util.Arrays.asList(allowed).contains(h.value.type)) throw new IllegalArgumentException("invalid object field"); return h.value; }', '  private static Object _arrayField(Project p,Object value,String kind) { if(!(value instanceof ArrayHandle h) || h.heap!=p.heap || h.value.owner!=p.heap || !h.value.kind.equals(kind)) throw new IllegalArgumentException("invalid array field"); return h.value; }', '  public static ObjectHandle newObject(Project p,String type,java.util.Map<String,Object> fields) {', '    if(p==null || fields==null) throw new IllegalArgumentException("invalid object contract");']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode','ref','array') or t.nullable and t.kind!='ref' or t.kind=='array' and (t.element.nullable or t.element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for t in fields.values()): continue
        keys=', '.join(java_string(name) for name in fields)
        checks=', '.join(('_objectField(p,fields.get('+java_string(name)+'),new String[]{'+', '.join(java_string(child) for child in classes if t.nominal in class_mro[child])+'},'+str(t.nullable).lower()+')') if t.kind=='ref' else ('_arrayField(p,fields.get('+java_string(name)+'),'+java_string(t.element.kind)+')') if t.kind=='array' else '_dictionaryValue('+java_string(t.kind)+',fields.get('+java_string(name)+'))' for name,t in fields.items())
        api.append('    if(type.equals('+java_string(cid)+')) { if(fields.size()!='+str(len(fields))+' || !fields.keySet().equals(java.util.Set.of('+keys+'))) throw new IllegalArgumentException("invalid object fields"); return new ObjectHandle(p.heap,p.heap.allocate(type,new String[]{'+keys+'},new Object[]{'+checks+'})); }')
    api.extend(['    throw new IllegalArgumentException("unsupported object class");','  }', '  public static java.util.Map<String,Object> objectFields(Project p,ObjectHandle h) { if(p==null || h==null || h.heap!=p.heap) throw new IllegalArgumentException("invalid object handle"); p.heap.checkOwnedAlive(h.value); java.util.Map<String,Object> out=new java.util.HashMap<>(); for(var e:h.value.fields.entrySet()) { Object v=e.getValue(); if(v instanceof int[] a) v=a.clone(); else if(v instanceof Obj o) v=new ObjectHandle(p.heap,o); else if(v instanceof Arr a) v=new ArrayHandle(p.heap,a); out.put(e.getKey(),v); } return java.util.Collections.unmodifiableMap(out); }'])
    if 'private static java.math.BigInteger _big(' in prefix: api.append('  public static void writeBigintArray(Project p,ArrayHandle a,int index,java.math.BigInteger value) { if(p==null || a==null || a.heap!=p.heap || a.value.owner!=p.heap || !a.value.kind.equals("bigint") || value==null) throw new IllegalArgumentException("invalid bigint array"); p.heap.arrayStore(a.value,index,_big(value)); }')
    unsigned_slice_names=[d['name'] for d in manifest['globals'] if d.get('constraint','').startswith('unsigned-slice:')]
    if unsigned_slice_names:
        allowed=' && '.join('!name.equals('+java_string(name)+')' for name in unsigned_slice_names)
        api.extend(['  public static ObjectHandle readUnsignedSliceGlobal(Project p,String name) { if(p==null || name==null || ('+allowed+')) throw new IllegalArgumentException("invalid unsigned slice global"); return new ObjectHandle(p.heap,(Obj)_globalRead(p.heap,name)); }', '  public static void writeUnsignedSliceGlobal(Project p,String name,ObjectHandle value) { if(p==null || name==null || ('+allowed+') || value==null || value.heap!=p.heap) throw new IllegalArgumentException("invalid unsigned slice global"); _globalWrite(p.heap,name,value); }'])
    api.extend([
      '  public static DynamicHandle newJSSymbol(Project p,String description) { if(p==null) throw new IllegalArgumentException("invalid project"); return new DynamicHandle(p.heap.jsSymbolNew(description==null ? new Dynamic('+java_string(repr(Type('jsundefined')))+',null) : new Dynamic('+java_string(repr(Type('text')))+',description))); }',
      '  public static DynamicHandle jsIteratorSymbol(Project p) { if(p==null) throw new IllegalArgumentException("invalid project"); return new DynamicHandle(p.heap.jsSymbolIterator()); }',
      '  public static void attachSymbolAgent(Project p,SymbolAgent agent) { if(p==null || p.heap==null || agent==null || p.heap.jsAgent!=null || !p.heap.jsSymbolRegistry.isEmpty()) throw new IllegalArgumentException("invalid symbol agent attachment"); p.heap.jsAgent=agent; }',
      '  public static DynamicHandle registeredJavaScriptSymbol(Project p,String key) { if(p==null || p.heap==null || p.heap.jsAgent==null || p.initializationState!=0) throw new IllegalArgumentException("invalid project or symbol agent"); return new DynamicHandle(p.heap.jsRegisteredSymbol(key)); }',
      '  public static DynamicHandle importRegisteredJavaScriptSymbol(Project destination,Project source,DynamicHandle symbol) { if(destination==null || source==null || destination.heap==null || source.heap==null || destination.heap.jsAgent==null || destination.heap.jsAgent!=source.heap.jsAgent || destination.initializationState!=0 || source.initializationState!=0 || symbol==null || !source.heap.jsKind(symbol.value).equals("jssymbol")) throw new IllegalArgumentException("invalid registered symbol transfer"); String key=source.heap.jsSymbolRegistryReverse.get((JSSymbol)symbol.value.value); if(key==null) throw new IllegalArgumentException("unregistered symbol"); return new DynamicHandle(destination.heap.jsRegisteredSymbol(key)); }',
      '  public static void configureJSGlobalThis(Project p,DynamicHandle object) { JSObj o=jsHostObject(p,object); if(p.heap.jsRealmUsed || p.heap.jsGlobalThis!=null) throw new IllegalStateException("CONFLICT: JavaScript realm already used or configured"); p.heap.jsGlobalThis=o; }',
      '  public static DynamicHandle bootstrapJSGlobalThis(Project p) { if(p==null || p.heap.jsRealmUsed || p.heap.jsGlobalThis!=null) throw new IllegalStateException("CONFLICT: JavaScript realm already used or configured"); DynamicHandle d=newJSObject(p); p.heap.jsObjectDefineDataDescriptor((JSObj)d.value.value,"globalThis",d.value,true,false,true); p.heap.jsObjectDefineDataDescriptor((JSObj)d.value.value,"undefined",new Dynamic('+java_string(repr(Type('jsundefined')))+',null),false,false,false); for(String name:new String[]{"NaN","Infinity"}) p.heap.jsObjectDefineDataDescriptor((JSObj)d.value.value,name,new Dynamic('+java_string(repr(Type('f64')))+',new F64(name.equals("NaN") ? 0x7ff8000000000000L : 0x7ff0000000000000L)),false,false,false); for(String name:new String[]{"Object","Symbol"}) p.heap.jsObjectDefineDataDescriptor((JSObj)d.value.value,name,p.heap.jsIntrinsicCallable(name),true,false,true); DynamicHandle reflect=newJSObject(p); for(String name:new String[]{"apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"}) p.heap.jsObjectDefineDataDescriptor((JSObj)reflect.value.value,name,p.heap.jsIntrinsicCallable("Reflect."+name),true,false,true); p.heap.jsObjectUpdatePropertyDataDescriptor((JSObj)reflect.value.value,p.heap.jsSymbolWellKnown("toStringTag"),new Dynamic('+java_string(repr(Type('text')))+',"Reflect"),true,false,false,true); p.heap.jsObjectDefineDataDescriptor((JSObj)d.value.value,"Reflect",reflect.value,true,false,true); configureJSGlobalThis(p,d); return d; }',
      '  public static void revokeJSClock(Project p) { if(p==null || p.heap==null) throw new IllegalArgumentException("invalid project"); p.heap.jsClock=null; }',
      '  public static void revokeJSTimezone(Project p) { if(p==null || p.heap==null) throw new IllegalArgumentException("invalid project");p.heap.jsTimezone=null;p.heap.jsTimezoneToLocal=null;p.heap.jsTimezoneName=null; }',
      '  public static void configureJSTimezone(Project p,byte[] artifact,String digest,String permission,java.util.Set<String> permissions,java.util.function.LongUnaryOperator adapter) { if(p==null || p.heap==null || p.heap.jsRealmUsed || p.heap.jsTimezone!=null) throw new IllegalStateException("CONFLICT: JavaScript timezone already used or configured"); if(artifact==null || digest==null || !digest.matches("[0-9a-f]{64}") || permission==null || permission.isEmpty() || permission.getBytes(java.nio.charset.StandardCharsets.UTF_8).length>4096 || permissions==null || !permissions.contains(permission) || adapter==null) throw new IllegalArgumentException("INVALID_TIMEZONE_BINDING"); try { String actual=java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(artifact));if(!actual.equals(digest)) throw new IllegalArgumentException("INVALID_TIMEZONE_BINDING"); } catch(java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); } p.heap.jsTimezone=adapter; }',
      '  public static void configureJSUTCToLocal(Project p,byte[] artifact,String digest,String permission,java.util.Set<String> permissions,java.util.function.LongUnaryOperator adapter) { if(p==null || p.heap==null || p.heap.jsRealmUsed || p.heap.jsTimezoneToLocal!=null) throw new IllegalStateException("CONFLICT: JavaScript timezone already used or configured"); if(artifact==null || digest==null || !digest.matches("[0-9a-f]{64}") || permission==null || permission.isEmpty() || permission.getBytes(java.nio.charset.StandardCharsets.UTF_8).length>4096 || permissions==null || !permissions.contains(permission) || adapter==null) throw new IllegalArgumentException("INVALID_TIMEZONE_BINDING"); try { String actual=java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(artifact));if(!actual.equals(digest)) throw new IllegalArgumentException("INVALID_TIMEZONE_BINDING"); } catch(java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); } p.heap.jsTimezoneToLocal=adapter; }',
      '  public static void configureJSTimezoneName(Project p,byte[] artifact,String digest,String permission,java.util.Set<String> permissions,java.util.function.LongFunction<String> adapter) { if(p==null || p.heap==null || p.heap.jsRealmUsed || p.heap.jsTimezoneName!=null) throw new IllegalStateException("CONFLICT: JavaScript timezone already used or configured"); if(artifact==null || digest==null || !digest.matches("[0-9a-f]{64}") || permission==null || permission.isEmpty() || permission.getBytes(java.nio.charset.StandardCharsets.UTF_8).length>4096 || permissions==null || !permissions.contains(permission) || adapter==null) throw new IllegalArgumentException("INVALID_TIMEZONE_BINDING"); try { String actual=java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(artifact));if(!actual.equals(digest)) throw new IllegalArgumentException("INVALID_TIMEZONE_BINDING"); } catch(java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); } p.heap.jsTimezoneName=adapter; }',
      '  public static void configureJSClock(Project p,byte[] artifact,String artifactSHA256,String permission,java.util.Set<String> permissions,java.util.function.LongSupplier adapter) { if(p==null || p.heap==null || p.heap.jsRealmUsed || p.heap.jsClock!=null) throw new IllegalStateException("CONFLICT: JavaScript clock already used or configured"); if(artifact==null || artifactSHA256==null || !artifactSHA256.matches("[0-9a-f]{64}") || permission==null || permission.isEmpty() || permission.length()>4096 || permissions==null || !permissions.contains(permission) || adapter==null) throw new IllegalArgumentException("INVALID_CLOCK_BINDING"); try { String actual=java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(artifact)); if(!actual.equals(artifactSHA256)) throw new IllegalArgumentException("INVALID_CLOCK_BINDING"); } catch(java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); } p.heap.jsClock=adapter; }',
      '  public static DynamicHandle bootstrapJSGlobalThisWithDate(Project p) { DynamicHandle global=bootstrapJSGlobalThis(p); p.heap.jsObjectDefineDataDescriptor((JSObj)global.value.value,"Date",p.heap.jsDateConstructor(),true,false,true); return global; }',
      '  public static DynamicHandle newJSObject(Project p) { if(p==null) throw new IllegalArgumentException("invalid project"); JSObj o=p.heap.jsObjectNew(); p.heap.jsSetPrototype(o,new Dynamic('+java_string(repr(Type('jsobject')))+',p.heap.jsObjectDefaultPrototype())); return new DynamicHandle(new Dynamic('+java_string(repr(Type('jsobject')))+',o)); }',
      '  private static Dynamic jsHostKey(Project p,Object key) { if(key instanceof String s) return new Dynamic('+java_string(repr(Type('text')))+',s); if(key instanceof DynamicHandle h && p.heap.jsKind(h.value).equals("jssymbol")) return h.value; throw new IllegalArgumentException("invalid JavaScript property key"); }',
      '  private static JSObj jsHostObject(Project p,DynamicHandle object) { if(p==null || object==null || !p.heap.jsKind(object.value).equals("jsobject")) throw new IllegalArgumentException("invalid JavaScript object"); return (JSObj)object.value.value; }',
      '  public static DynamicHandle jsGetProperty(Project p,DynamicHandle object,Object key) { JSObj o=jsHostObject(p,object); return new DynamicHandle(p.heap.jsObjectGetProperty(o,jsHostKey(p,key))); }',
      '  public static boolean jsHasProperty(Project p,DynamicHandle object,Object key,boolean own) { JSObj o=jsHostObject(p,object); return p.heap.jsObjectHasProperty(o,jsHostKey(p,key),own); }',
      '  public static void jsSetProperty(Project p,DynamicHandle object,Object key,DynamicHandle value,boolean define) { JSObj o=jsHostObject(p,object); Dynamic k=jsHostKey(p,key); if(value==null) throw new IllegalArgumentException("invalid JavaScript value"); p.heap.jsKind(value.value); p.heap.jsObjectSetProperty(o,k,value.value,define); }',
      '  public static boolean jsDeleteProperty(Project p,DynamicHandle object,Object key) { JSObj o=jsHostObject(p,object); return p.heap.jsObjectDeleteProperty(o,jsHostKey(p,key)); }'])
    api.append('  public static DynamicHandle dynamicObject(Project p,ObjectHandle handle,String nominal) { if(p==null || handle==null || handle.heap!=p.heap || handle.value.owner!=p.heap) throw new IllegalArgumentException("invalid object handle");')
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]]
        api.append('    if(nominal.equals('+java_string(cid)+') && java.util.Set.of('+', '.join(java_string(x) for x in allowed)+').contains(handle.value.type)) return new DynamicHandle(new Dynamic('+java_string(repr(Type('ref',cid)))+',handle.value));')
    api.extend(['    throw new IllegalArgumentException("invalid dynamic nominal");','  }'])
    for container,kinds,handle in (('array',('bool','i32','i64','bigint','f64','dynamic'),'ArrayHandle'),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'),'DictionaryHandle')):
        method='dynamicArray' if container=='array' else 'dynamicDictionary'
        api.append('  public static DynamicHandle '+method+'(Project p,'+handle+' h,String kind,boolean nullable) { if(p==null || kind==null || h==null && !nullable || h!=null && (h.heap!=p.heap || h.value.owner!=p.heap || !h.value.kind.equals(kind))) throw new IllegalArgumentException("invalid dynamic collection");')
        for kind in kinds:
            api.append('    if(kind.equals('+java_string(kind)+')) return new DynamicHandle(new Dynamic(nullable ? '+java_string(repr(Type(container,nullable=True,element=Type(kind))))+' : '+java_string(repr(Type(container,element=Type(kind))))+',h==null ? null : h.value));')
        api.extend(['    throw new IllegalArgumentException("unsupported dynamic collection kind");','  }'])
        reverse='dynamicArrayHandle' if container=='array' else 'dynamicDictionaryHandle'
        tags=', '.join(java_string(repr(Type(container,nullable=nullable,element=Type(kind)))) for kind in kinds for nullable in (False,True))
        api.append('  public static '+handle+' '+reverse+'(Project p,DynamicHandle h) { if(p==null || h==null) throw new IllegalArgumentException("invalid dynamic collection"); Dynamic d=_dynamicInput(p.heap,h); if(!java.util.Set.of('+tags+').contains(d.tag)) throw new IllegalArgumentException("invalid dynamic collection tag"); if(d.value==null) return null; if(!(d.value instanceof '+('Arr' if container=='array' else 'Dict')+' a)) throw new IllegalArgumentException("invalid dynamic collection"); return new '+handle+'(p.heap,a); }')
    api.extend(['  public static ArrayHandle newArray(Project p,String kind,java.util.List<Object> items) { if(p==null || items==null || !java.util.Set.of("bool","i32","i64","bigint","f64","dynamic").contains(kind)) throw new IllegalArgumentException("invalid array"); Heap h=p.heap; java.util.List<Object> checked=new java.util.ArrayList<>(); for(Object item:items) { Object v=_dictionaryValue(kind,item); if(v instanceof Dynamic dy && dy.value instanceof Obj o && o.owner!=h) throw new IllegalArgumentException("foreign dynamic object"); if(v instanceof Dynamic dy && dy.value instanceof Arr a && a.owner!=h) throw new IllegalArgumentException("foreign dynamic array"); if(v instanceof Dynamic dy && dy.value instanceof Dict dct && dct.owner!=h) throw new IllegalArgumentException("foreign dynamic dictionary"); if(v instanceof Dynamic dy && dy.value instanceof JSSymbol symbol && symbol.owner!=h) throw new IllegalArgumentException("foreign symbol"); checked.add(v); } if((long)h.sequence+1>10000 || (long)h.elements+checked.size()>1000000 || (long)h.events.size()+1+checked.size()>100000) throw new IllegalStateException("RESOURCE_LIMIT"); Arr a=h.arrayNew(kind,checked.size()); for(int i=0;i<checked.size();i++) h.arrayStore(a,i,checked.get(i)); return new ArrayHandle(h,a); }',
      '  public static java.util.List<Object> arrayItems(Project p,ArrayHandle handle) { if(p==null || handle==null || handle.heap!=p.heap || handle.value.owner!=p.heap) throw new IllegalArgumentException("invalid array handle"); java.util.List<Object> out=new java.util.ArrayList<>(); for(int i=0;i<handle.value.size;i++) { Object v=p.heap.arrayLoad(handle.value,i); if(v instanceof Dynamic d) v=new DynamicHandle(d); out.add(v); } return java.util.List.copyOf(out); }'])
    api.append('  private static String _listKind(String type) {')
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','bigint','f64','dynamic') or length!=Type('i32'): continue
        api.append('    if(type.equals('+java_string(cid)+')) return '+java_string(data.element.kind)+';')
    api.extend(['    throw new IllegalArgumentException("unsupported list class");','  }',
      '  public static ObjectHandle newList(Project p,String type,java.util.List<Object> items) { if(p==null || items==null) throw new IllegalArgumentException("invalid list"); String kind=_listKind(type); Heap h=p.heap; java.util.List<Object> checked=new java.util.ArrayList<>(); for(Object item:items) { Object v=_dictionaryValue(kind,item); if(v instanceof Dynamic dy && dy.value instanceof Obj o && o.owner!=h) throw new IllegalArgumentException("foreign dynamic object"); if(v instanceof Dynamic dy && dy.value instanceof Arr a && a.owner!=h) throw new IllegalArgumentException("foreign dynamic array"); if(v instanceof Dynamic dy && dy.value instanceof Dict dct && dct.owner!=h) throw new IllegalArgumentException("foreign dynamic dictionary"); if(v instanceof Dynamic dy && dy.value instanceof JSSymbol symbol && symbol.owner!=h) throw new IllegalArgumentException("foreign symbol"); checked.add(v); } if((long)h.sequence+2>10000 || (long)h.elements+checked.size()>1000000 || (long)h.events.size()+2+checked.size()>100000) throw new IllegalStateException("RESOURCE_LIMIT"); Arr a=h.arrayNew(kind,checked.size()); for(int i=0;i<checked.size();i++) h.arrayStore(a,i,checked.get(i)); return new ObjectHandle(h,h.allocate(type,new String[]{"data","length"},new Object[]{a,checked.size()})); }',
      '  public static java.util.List<Object> listItems(Project p,ObjectHandle handle) { if(p==null || handle==null || handle.heap!=p.heap) throw new IllegalArgumentException("invalid list handle"); _listKind(handle.value.type); Object data=handle.value.fields.get("data"), length=handle.value.fields.get("length"); if(!(data instanceof Arr a) || !(length instanceof Integer n) || n!=a.size) throw new IllegalArgumentException("invalid list contents"); java.util.List<Object> out=new java.util.ArrayList<>(); for(int i=0;i<n;i++) { Object value=p.heap.arrayLoad(a,i); if(value instanceof Dynamic x) value=new DynamicHandle(x); out.add(value); } return java.util.List.copyOf(out); }'])
    startup=[]
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        effect_args=',effectArtifacts,effectAdapters,effectPermissions' if effect_manifest is not None else ''
        startup.append('    { Result r='+call+'(p'+effect_args+'); if(!r.kind().equals("return")) { if(r.value() instanceof PException e) throw new PThrow(e); throw new PThrow((String)r.value()); } }')
    if startup: prefix=prefix.replace('public static Project newProject(', 'private static Project newProject(',1)
    init='  public static Project newInitializedProject() { return newInitializedProject(null); }\n  public static Project newInitializedProject(java.util.function.Consumer<Project> realmSetup) { java.util.Map<String,Object> initial=new java.util.HashMap<>();\n'+'\n'.join(values)+'\n    Project p=newProject(initial); if(realmSetup!=null) realmSetup.accept(p);\n'+'\n'.join(startup)+'\n    return p;\n  }\n'
    if effect_manifest is not None and startup:
        signature='java.util.Map<String,byte[]> effectArtifacts,java.util.Map<String,java.util.function.Function<java.util.List<Object>,Object>> effectAdapters,java.util.Set<String> effectPermissions'
        init='  public static Project newInitializedProjectWithEffects('+signature+') { return newInitializedProjectWithRealmAndEffects(null,effectArtifacts,effectAdapters,effectPermissions); }\n  public static Project newInitializedProjectWithRealmAndEffects(java.util.function.Consumer<Project> realmSetup,'+signature+') { _bindEffects(effectArtifacts,effectAdapters,effectPermissions); java.util.Map<String,Object> initial=new java.util.HashMap<>();\n'+'\n'.join(values)+'\n    Project p=newProject(initial); if(realmSetup!=null) realmSetup.accept(p);\n'+'\n'.join(startup)+'\n    return p;\n  }\n'
    if guard_lifecycle: init=init.replace('Project p=newProject(initial); if(realmSetup!=null) realmSetup.accept(p);','Project p=newProject(initial); p.initializationState=1; try { if(realmSetup!=null) realmSetup.accept(p);',1).replace('    return p;\n  }','    p.initializationState=0; return p; } catch(RuntimeException | Error failure) { p.initializationState=2; throw failure; }\n  }',1)
    result={'source':prefix+'\n'.join(parts)+'\n'.join(api)+'\n'+init+'}\n','public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if effect_manifest is not None: result['effectManifest']=effect_manifest
    return result
