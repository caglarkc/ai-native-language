"""Experimental C# multi-entry source with one shared project heap."""
import hashlib
import copy
import re
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_csharp_v02 import emit_csharp
from .schema_v02 import materialize
from .values_v02 import Type


def emit_csharp_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    from .effects_v02 import project_effect_manifests
    _,effect_union=project_effect_manifests(collection)
    effect_manifest=effect_union if effect_union['effects'] else None
    if effect_manifest is not None and collection.get('initializers') and not guard_lifecycle: fail('UNSUPPORTED_FEATURE','C# effect initializer requires private lifecycle entries')
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='Run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            source=emit_csharp(program,global_manifest=manifest,effect_manifest=effect_manifest,_allow_extra_effects=effect_manifest is not None,_owned_aggregate=owned,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=True);match=re.search(r'\n  private static [^\n]* (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match or not source.endswith('}\n'): fail('INVALID_PROGRAM','C# emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:-2]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','C# runtime mismatch')
            tail=re.sub(r'\b_f([0-9a-f]{32})\b',lambda m:'_f'+m.group(1)+'_'+suffix,tail)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('public static Result Run(', 'public static Result '+public+'(')
            if module['name']+'::'+entry['name'] in internal_entries: tail=tail.replace('public static Result '+public+'(', 'private static Result '+public+'(',1)
            elif guard_lifecycle:
                marker='var _heap=project.heap;'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','C sharp project lifecycle layout')
                tail=tail.replace(marker,'if(project.initializationState!=0) throw new System.InvalidOperationException("CONFLICT: project initialization unavailable"); '+marker,1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];raw=name.encode('utf-16-le');key='new string(new char[]{'+', '.join('(char)'+str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'})'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='new int[]{'+', '.join(str(x) for x in value.units)+'}'
        elif kind=='unicode': expression='new int[]{'+', '.join(str(x) for x in value.points)+'}'
        elif kind=='f64': expression='new F64(0x'+format(value.bits,'016x')+'UL)'
        elif kind=='bigint': expression='System.Numerics.BigInteger.Parse("'+str(value)+'")'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='new Dynamic("'+repr(Type(value.type.kind))+'",null)'
        elif kind=='i32': expression='int.MinValue' if value==-(1<<31) else str(value)
        elif kind=='i64': expression='long.MinValue' if value==-(1<<63) else str(value)+'L'
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression='new UnsignedSliceInitial { Nil='+str(value['kind']=='goUnsignedSliceNil').lower()+', Values=new System.Numerics.BigInteger[]{'+', '.join('System.Numerics.BigInteger.Parse("'+x+'")' for x in value.get('values',[]))+'} }'
        else: fail('UNSUPPORTED_FEATURE','C# project global initializer')
        values.append('    initial.Add('+key+', '+expression+');')
    def cs(value):
        raw=value.encode('utf-16-le','surrogatepass');return 'new string(new char[]{'+', '.join('(char)'+str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'})'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    api=['  private static object _objectValue(string kind,object value) { if(kind=="bool" && value is bool || kind=="i32" && value is int || kind=="i64" && value is long || kind=="f64" && value is F64) return value; if(kind=="bigint" && value is System.Numerics.BigInteger) return _big((System.Numerics.BigInteger)value); if(kind=="unicode" && value is int[]) { var a=(int[])value; if(a.Length>1000000) throw new System.ArgumentException(); foreach(var x in a) if(x<0 || x>1114111) throw new System.ArgumentException(); return a.Clone(); } throw new System.ArgumentException("invalid field"); }',
      '  private static object _objectField(Project p,object value,string[] allowed,bool nullable) { if(value==null && nullable) return null; var h=value as ObjectHandle; if(h==null || h.owner!=p.heap || h.value==null || h.value.Owner!=p.heap || System.Array.IndexOf(allowed,h.value.Kind)<0) throw new System.ArgumentException("invalid object field"); p.heap.CheckOwnedAlive(h.value); return h.value; }',
      '  public static ObjectHandle NewObject(Project project,string kind,System.Collections.Generic.Dictionary<string,object> fields) { if(project==null || fields==null) throw new System.ArgumentException();']
    kinds=('bool','i32','i64','bigint','f64','unicode')
    tag_checks=' '.join('if(d.Tag=='+cs(repr(Type(k)))+') return new Dynamic(d.Tag,_objectValue('+cs(k)+',d.Value));' for k in kinds)
    tag_checks+=' '+ ' '.join('if(d.Tag=='+cs(repr(Type('ref',cid,nullable)))+') { var o=d.Value as Obj; if(o==null || !('+ ' || '.join('o.Kind=='+cs(child) for child in classes if cid in class_mro[child])+')) throw new System.ArgumentException(); return new Dynamic(d.Tag,o); }' for cid in classes for nullable in (False,True))
    branch='if(kind=="dynamic") { Dynamic d=value is DynamicHandle ? ((DynamicHandle)value).value : value as Dynamic; if(d==null) throw new System.ArgumentException(); '+'if(_collectionSpec(d.Tag)!=null) return d; '+tag_checks+' throw new System.ArgumentException("invalid dynamic tag"); } '
    ref_cases=' '.join('if(kind=='+cs(repr(Type('ref',cid)))+') { var o=value is ObjectHandle ? ((ObjectHandle)value).value : value as Obj; if(o==null || !('+ ' || '.join('o.Kind=='+cs(child) for child in classes if cid in class_mro[child])+')) throw new System.ArgumentException(); return o; }' for cid in classes)
    api[0]=api[0].replace('{ if(kind=="bool"', '{ '+branch+ref_cases+' if(kind=="bool"')
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode','ref','array') or t.nullable and t.kind!='ref' or t.kind=='array' and (t.element.kind!='bigint' or t.element.nullable) for t in fields.values()): continue
        keys=', '.join(cs(name) for name in fields);checks=', '.join(('_objectField(project,fields['+cs(name)+'],new string[]{'+', '.join(cs(child) for child in classes if t.nominal in class_mro[child])+'},'+str(t.nullable).lower()+')') if t.kind=='ref' else '_unsignedArrayField(project,fields['+cs(name)+'])' if t.kind=='array' else '_objectValue('+cs(t.kind)+',fields['+cs(name)+'])' for name,t in fields.items());exists=' || '.join('!fields.ContainsKey('+cs(name)+')' for name in fields) or 'false'
        api.append('    if(kind=='+cs(cid)+') { if(fields.Count!='+str(len(fields))+' || '+exists+') throw new System.ArgumentException(); return new ObjectHandle { owner=project.heap,value=project.heap.Allocate(kind,new string[]{'+keys+'},new object[]{'+checks+'}) }; }')
    api.extend(['    throw new System.ArgumentException("unsupported object class");','  }', '  public static System.Collections.Generic.Dictionary<string,object> ObjectFields(Project project,ObjectHandle handle) { if(project==null || handle==null || handle.owner!=project.heap) throw new System.ArgumentException(); project.heap.CheckOwnedAlive(handle.value); var result=new System.Collections.Generic.Dictionary<string,object>(); foreach(var item in handle.value.Fields) result.Add(item.Key,item.Value is int[] ? ((int[])item.Value).Clone() : item.Value is Obj ? new ObjectHandle { owner=project.heap,value=(Obj)item.Value } : item.Value is Arr ? new ArrayHandle { owner=project.heap,value=(Arr)item.Value } : item.Value); return result; }', '  private static string _listKind(string kind) {'])
    api.extend(['  private static Arr _unsignedArrayField(Project project,object value) { var h=value as ArrayHandle; if(h==null || h.owner!=project.heap || !project.heap.ownedArrays.Contains(h.value) || h.value.Kind!="bigint") throw new System.ArgumentException(); return h.value; }', '  public static ObjectHandle ReadUnsignedSliceGlobal(Project project,string name) { var o=_globalRead(project.heap,name) as Obj; if(o==null) throw new System.ArgumentException(); return new ObjectHandle { owner=project.heap,value=o }; }', '  public static void WriteUnsignedSliceGlobal(Project project,string name,ObjectHandle value) { if(value==null || value.owner!=project.heap) throw new System.ArgumentException(); _globalWrite(project.heap,name,value.value); }', '  public static void WriteBigintArray(Project project,ArrayHandle array,int index,System.Numerics.BigInteger value) { project.heap.ArrayStore(_unsignedArrayField(project,array),index,_big(value)); }'])
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','bigint','f64','dynamic') or length!=Type('i32'): continue
        api.append('    if(kind=='+cs(cid)+') return '+cs(data.element.kind)+';')
    api.extend(['    throw new System.ArgumentException("unsupported list class");','  }',
      '  public static ObjectHandle NewList(Project project,string kind,System.Collections.Generic.IList<object> items) { if(project==null || items==null) throw new System.ArgumentException(); string element=_listKind(kind); var checkedValues=new object[items.Count]; for(int i=0;i<items.Count;i++) checkedValues[i]=_ownedValue(project,element,items[i]); var h=project.heap; if(!h.CanAllocateList(items.Count)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var data=h.ArrayNew(element,items.Count); for(int i=0;i<checkedValues.Length;i++) h.ArrayStore(data,i,checkedValues[i]); return new ObjectHandle { owner=h,value=h.Allocate(kind,new string[]{"data","length"},new object[]{data,checkedValues.Length}) }; }',
      '  public static object[] ListItems(Project project,ObjectHandle handle) { if(project==null || handle==null || handle.owner!=project.heap) throw new System.ArgumentException(); _listKind(handle.value.Kind); var data=handle.value.Fields["data"] as Arr; if(data==null || !(handle.value.Fields["length"] is int) || (int)handle.value.Fields["length"]!=data.Values.Count) throw new System.ArgumentException(); return data.Values.ConvertAll(x => x is Dynamic ? (object)new DynamicHandle { value=(Dynamic)x } : x).ToArray(); }'])
    api.append('  private static object _ownedValue(Project project,string kind,object value) { var v=_objectValue(kind,value); if(v is Obj && ((Obj)v).Owner!=project.heap) throw new System.ArgumentException("foreign object"); if(v is Dynamic && ((Dynamic)v).Value is Obj && ((Obj)((Dynamic)v).Value).Owner!=project.heap) throw new System.ArgumentException("foreign dynamic object"); if(v is Dynamic && _collectionSpec(((Dynamic)v).Tag)!=null) _ownedCollection(project.heap,(Dynamic)v); return v; }')
    api.append('  public static string ReferenceKind(string nominal) {')
    for cid in sorted(classes): api.append('    if(nominal=='+cs(cid)+') return '+cs(repr(Type('ref',cid)))+';')
    api.extend(['    throw new System.ArgumentException("unknown nominal");','  }'])
    api.extend([
      '  public static DynamicHandle NewJSSymbol(Project p,string description=null) { if(p==null || description!=null && description.Length>1000000) throw new System.ArgumentException(); var d=description==null ? new Dynamic('+cs(repr(Type('jsundefined')))+',null) : new Dynamic('+cs(repr(Type('text')))+',description); return new DynamicHandle { value=p.heap.JSSymbolNew(d) }; }',
      '  public static DynamicHandle JSIteratorSymbol(Project p) { if(p==null) throw new System.ArgumentException(); return new DynamicHandle { value=p.heap.JSSymbolIterator() }; }',
      '  public static void ConfigureJSGlobalThis(Project p,DynamicHandle value) { var o=JSHostObject(p,value); if(p.heap.JSRealmUsed || p.heap.JSGlobalThis!=null) throw new System.InvalidOperationException("CONFLICT: JavaScript realm already used or configured"); p.heap.JSGlobalThis=o; }',
      '  public static DynamicHandle BootstrapJSGlobalThis(Project p) { if(p==null || p.heap.JSRealmUsed || p.heap.JSGlobalThis!=null) throw new System.InvalidOperationException("CONFLICT: JavaScript realm already used or configured"); var d=NewJSObject(p); p.heap.JSObjectDefineDataDescriptor((JSObj)d.value.Value,"globalThis",d.value,true,false,true); p.heap.JSObjectDefineDataDescriptor((JSObj)d.value.Value,"undefined",new Dynamic('+cs(repr(Type('jsundefined')))+',null),false,false,false); foreach(var entry in new[]{(name:"NaN",bits:0x7ff8000000000000UL),(name:"Infinity",bits:0x7ff0000000000000UL)}) p.heap.JSObjectDefineDataDescriptor((JSObj)d.value.Value,entry.name,new Dynamic('+cs(repr(Type('f64')))+',new F64(entry.bits)),false,false,false); foreach(string name in new[]{"Object","Symbol"}) p.heap.JSObjectDefineDataDescriptor((JSObj)d.value.Value,name,p.heap.JSIntrinsicCallable(name),true,false,true); var reflect=NewJSObject(p); foreach(string name in new[]{"apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"}) p.heap.JSObjectDefineDataDescriptor((JSObj)reflect.value.Value,name,p.heap.JSIntrinsicCallable("Reflect."+name),true,false,true); p.heap.JSObjectUpdatePropertyDataDescriptor((JSObj)reflect.value.Value,p.heap.JSSymbolWellKnown("toStringTag"),new Dynamic('+cs(repr(Type('text')))+',"Reflect"),true,false,false,true); p.heap.JSObjectDefineDataDescriptor((JSObj)d.value.Value,"Reflect",reflect.value,true,false,true); ConfigureJSGlobalThis(p,d); return d; }',
      '  public static void RevokeJSClock(Project p) { if(p==null || p.heap==null) throw new System.ArgumentException("invalid project");p.heap.JSClock=null; }',
      '  public static void ConfigureJSClock(Project p,byte[] artifact,string digest,string permission,System.Collections.Generic.ISet<string> permissions,System.Func<long> adapter) { if(p==null || p.heap==null || p.heap.JSRealmUsed || p.heap.JSClock!=null) throw new System.InvalidOperationException("CONFLICT: JavaScript clock already used or configured"); if(artifact==null || digest==null || digest.Length!=64 || permission==null || permission.Length==0 || System.Text.Encoding.UTF8.GetByteCount(permission)>4096 || permissions==null || !permissions.Contains(permission) || adapter==null) throw new System.ArgumentException("INVALID_CLOCK_BINDING"); using(var sha=System.Security.Cryptography.SHA256.Create()) { string actual=System.BitConverter.ToString(sha.ComputeHash(artifact)).Replace("-", "").ToLowerInvariant(); if(actual!=digest) throw new System.ArgumentException("INVALID_CLOCK_BINDING"); } p.heap.JSClock=adapter; }',
      '  public static DynamicHandle BootstrapJSGlobalThisWithDate(Project p) { var global=BootstrapJSGlobalThis(p);p.heap.JSObjectDefineDataDescriptor((JSObj)global.value.Value,"Date",p.heap.JSDateConstructor(),true,false,true);return global; }',
      '  public static DynamicHandle NewJSObject(Project p) { if(p==null) throw new System.ArgumentException(); var o=p.heap.JSObjectNew(); p.heap.JSSetPrototype(o,new Dynamic('+cs(repr(Type('jsobject')))+',p.heap.JSObjectDefaultPrototype())); return new DynamicHandle { value=new Dynamic('+cs(repr(Type('jsobject')))+',o) }; }',
      '  private static JSObj JSHostObject(Project p,DynamicHandle value) { if(p==null || value==null || p.heap.JSKind(value.value)!="jsobject") throw new System.ArgumentException(); return (JSObj)value.value.Value; }',
      '  private static Dynamic JSHostKey(Project p,object key) { if(key is string) { var s=(string)key; if(s.Length>1000000) throw new System.ArgumentException(); return new Dynamic('+cs(repr(Type('text')))+',s); } var d=key as DynamicHandle; if(d==null || p.heap.JSKind(d.value)!="jssymbol") throw new System.ArgumentException(); return d.value; }',
      '  private static Dynamic JSHostValue(Project p,DynamicHandle value) { if(value==null) throw new System.ArgumentException(); var d=value.value; if(_collectionSpec(d.Tag)!=null) return _ownedCollection(p.heap,d); var kind=p.heap.JSKind(d); if(kind=="jsobject" || kind=="jsfunction" || kind=="jssymbol") return d; if(kind=="jsnull" || kind=="jsundefined") { if(d.Value!=null) throw new System.ArgumentException(); return d; } if(kind=="text") { if(!(d.Value is string) || ((string)d.Value).Length>1000000) throw new System.ArgumentException(); return d; } return (Dynamic)_ownedValue(p,"dynamic",value); }',
      '  public static DynamicHandle JSGetProperty(Project p,DynamicHandle o,object key) { var obj=JSHostObject(p,o); return new DynamicHandle { value=p.heap.JSObjectGetProperty(obj,JSHostKey(p,key)) }; }',
      '  public static bool JSHasProperty(Project p,DynamicHandle o,object key,bool own=false) { var obj=JSHostObject(p,o); return p.heap.JSObjectHasProperty(obj,JSHostKey(p,key),own); }',
      '  public static void JSSetProperty(Project p,DynamicHandle o,object key,DynamicHandle value,bool define=false) { var obj=JSHostObject(p,o); var k=JSHostKey(p,key); var v=JSHostValue(p,value); p.heap.JSObjectSetProperty(obj,k,v,define); }',
      '  public static bool JSDeleteProperty(Project p,DynamicHandle o,object key) { var obj=JSHostObject(p,o); return p.heap.JSObjectDeleteProperty(obj,JSHostKey(p,key)); }'])
    api.append('  public static DynamicHandle DynamicObject(Project project,ObjectHandle handle,string nominal) { if(project==null || handle==null || handle.owner!=project.heap || handle.value.Owner!=project.heap) throw new System.ArgumentException();')
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]];condition=' || '.join('handle.value.Kind=='+cs(child) for child in allowed)
        api.append('    if(nominal=='+cs(cid)+' && ('+condition+')) return new DynamicHandle { value=new Dynamic('+cs(repr(Type('ref',cid)))+',handle.value) };')
    api.extend(['    throw new System.ArgumentException("invalid dynamic nominal");','  }'])
    api.append('  public static DynamicHandle DynamicValue(string kind,object value) {')
    for kind in kinds: api.append('    if(kind=='+cs(kind)+') return new DynamicHandle { value=new Dynamic('+cs(repr(Type(kind)))+',_objectValue(kind,value)) };')
    api.extend(['    throw new System.ArgumentException("invalid dynamic kind");','  }',
      '  public sealed class DictionaryEntry { public int[] Key; public object Value; public DictionaryEntry(int[] key,object value) { Key=key; Value=value; } }',
      '  public static DictionaryHandle NewDictionary(Project project,string kind,System.Collections.Generic.IList<DictionaryEntry> entries) { if(project==null || entries==null || !(kind=="bool" || kind=="i32" || kind=="i64" || kind=="bigint" || kind=="f64" || kind=="unicode" || kind=="dynamic"'+''.join(' || kind=='+cs(repr(Type('ref',cid))) for cid in classes)+')) throw new System.ArgumentException(); var checkedValues=new System.Collections.Generic.List<DictionaryEntry>(); long units=0; foreach(var e in entries) { if(e==null || e.Key==null || e.Key.Length>1000000) throw new System.ArgumentException(); foreach(var x in e.Key) if(x<0 || x>1114111) throw new System.ArgumentException(); units+=e.Key.Length; if(units>1000000) throw new System.InvalidOperationException("RESOURCE_LIMIT"); checkedValues.Add(new DictionaryEntry((int[])e.Key.Clone(),_ownedValue(project,kind,e.Value))); } var h=project.heap; if(!h.CanAllocateDict(entries.Count,(int)units)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var d=h.DictNew(kind); foreach(var e in checkedValues) h.DictSet(d,e.Key,e.Value); return new DictionaryHandle { owner=h,value=d }; }',
      '  public static System.Collections.Generic.List<DictionaryEntry> DictionaryItems(Project project,DictionaryHandle handle) { if(project==null || handle==null || handle.owner!=project.heap) throw new System.ArgumentException(); var outValues=new System.Collections.Generic.List<DictionaryEntry>(); for(int i=0;i<handle.value.Order.Count;i++) { var key=project.heap.DictKeyAt(handle.value,i); var value=project.heap.DictGet(handle.value,key); outValues.Add(new DictionaryEntry(key,value is Dynamic ? (object)new DynamicHandle { value=(Dynamic)value } : value is Obj ? (object)new ObjectHandle { owner=project.heap, value=(Obj)value } : _objectValue(handle.value.Kind,value))); } return outValues; }'])
    for container,element_kinds,handle in (('array',('bool','i32','i64','bigint','f64','dynamic'),'ArrayHandle'),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'),'DictionaryHandle')):
        label='Array' if container=='array' else 'Dictionary';inner='Arr' if container=='array' else 'Dict'
        cases=' '.join('if(kind=='+cs(kind)+') tag=nullable ? '+cs(repr(Type(container,nullable=True,element=Type(kind))))+' : '+cs(repr(Type(container,element=Type(kind))))+';' for kind in element_kinds)
        api.append('  public static DynamicHandle Dynamic'+label+'(Project p,'+handle+' handle,string kind,bool nullable=false) { if(p==null || handle==null && !nullable || handle!=null && (handle.owner!=p.heap || handle.value.Kind!=kind)) throw new System.ArgumentException(); string tag=null; '+cases+' if(tag==null) throw new System.ArgumentException(); return new DynamicHandle { value=_ownedCollection(p.heap,new Dynamic(tag,handle==null ? null : handle.value)) }; }')
        api.append('  public static '+handle+' Dynamic'+label+'Handle(Project p,DynamicHandle handle,string kind) { if(p==null || handle==null) throw new System.ArgumentException(); var d=_ownedCollection(p.heap,handle.value); var spec=_collectionSpec(d.Tag); if(spec[0]!='+cs(container)+' || spec[1]!=kind) throw new System.ArgumentException(); if(d.Value==null) return null; return new '+handle+' { owner=p.heap,value=('+inner+')d.Value }; }')
    api.extend(['  public static ArrayHandle NewArray(Project project,string kind,System.Collections.Generic.IList<object> items) { if(project==null || items==null || !(kind=="bool" || kind=="i32" || kind=="i64" || kind=="bigint" || kind=="f64" || kind=="dynamic")) throw new System.ArgumentException(); var checkedValues=new object[items.Count]; for(int i=0;i<items.Count;i++) checkedValues[i]=_ownedValue(project,kind,items[i]); var h=project.heap; if(!h.CanAllocateArray(items.Count)) throw new System.InvalidOperationException("RESOURCE_LIMIT"); var a=h.ArrayNew(kind,items.Count); for(int i=0;i<checkedValues.Length;i++) h.ArrayStore(a,i,checkedValues[i]); return new ArrayHandle { owner=h,value=a }; }',
      '  public static object[] ArrayItems(Project project,ArrayHandle handle) { if(project==null || handle==null || handle.owner!=project.heap || handle.value.Owner!=project.heap) throw new System.ArgumentException(); return handle.value.Values.ConvertAll(x => x is Dynamic ? (object)new DynamicHandle { value=(Dynamic)x } : x).ToArray(); }'])
    api.extend(['  private static Addr OwnedAddress(Project p,AddressHandle h,string kind) { if(p==null || h==null || h.owner!=p.heap || !p.heap.AddressIs(h.value,kind)) throw new System.ArgumentException("invalid address handle"); return h.value; }',
      '  public static AddressHandle ArrayAddress(Project p,ArrayHandle h,string kind,long offset) { if(p==null || h==null || h.owner!=p.heap || h.value==null || h.value.Owner!=p.heap || h.value.Kind!=kind || (kind!="bool" && kind!="i32" && kind!="i64" && kind!="f64")) throw new System.ArgumentException("invalid address input"); return new AddressHandle { owner=p.heap,value=p.heap.AddressArray(h.value,offset) }; }',
      '  public static AddressHandle FieldAddress(Project p,ObjectHandle h,string field) { if(p==null || h==null || h.owner!=p.heap || h.value==null || h.value.Owner!=p.heap) throw new System.ArgumentException("invalid object handle"); return new AddressHandle { owner=p.heap,value=p.heap.AddressField(h.value,field) }; }',
      '  public static object AddressRead(Project p,AddressHandle h,string kind) { return _objectValue(kind,p.heap.AddressLoad(OwnedAddress(p,h,kind))); }',
      '  public static void AddressWrite(Project p,AddressHandle h,string kind,object value) { p.heap.AddressStore(OwnedAddress(p,h,kind),_objectValue(kind,value)); }',
      '  public static AddressHandle AddressAdvance(Project p,AddressHandle h,string kind,long delta) { var a=OwnedAddress(p,h,kind); return new AddressHandle { owner=p.heap,value=p.heap.AddressAdd(a,delta) }; }',
      '  public static void InvalidateAddress(Project p,AddressHandle h,string kind) { var a=OwnedAddress(p,h,kind); p.heap.AddressInvalidate(a.Base); }'])
    startup=[]
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        bindings=',effectArtifacts,effectAdapters,effectPermissions' if effect_manifest is not None else ''
        startup.append('    { var r='+call+'(p'+bindings+'); if(r.Kind!="return") { if(r.Value is PException e) throw new PThrow(e); throw new PThrow((string)r.Value); } }')
    if startup: prefix=prefix.replace('public static Project NewProject(', 'private static Project NewProject(',1)
    init='  public static Project NewInitializedProject(System.Action<Project> realmSetup=null) { var initial=new System.Collections.Generic.Dictionary<string,object>();\n'+'\n'.join(values)+'\n    var p=NewProject(initial); if(realmSetup!=null) realmSetup(p);\n'+'\n'.join(startup)+'\n    return p;\n  }\n'
    if effect_manifest is not None and startup:
        signature='System.Collections.Generic.Dictionary<string,byte[]> effectArtifacts,System.Collections.Generic.Dictionary<string,System.Func<object[],object>> effectAdapters,System.Collections.Generic.HashSet<string> effectPermissions,System.Action<Project> realmSetup=null'
        init='  public static Project NewInitializedProjectWithEffects('+signature+') { _bindEffects(effectArtifacts,effectAdapters,effectPermissions); var initial=new System.Collections.Generic.Dictionary<string,object>();\n'+'\n'.join(values)+'\n    var p=NewProject(initial); if(realmSetup!=null) realmSetup(p);\n'+'\n'.join(startup)+'\n    return p;\n  }\n'
    if guard_lifecycle: init=init.replace('var p=NewProject(initial); if(realmSetup!=null) realmSetup(p);','var p=NewProject(initial); p.initializationState=1; try { if(realmSetup!=null) realmSetup(p);',1).replace('    return p;\n  }','    p.initializationState=0; return p; } catch(System.Exception) { p.initializationState=2; throw; }\n  }',1)
    result={'source':prefix+'\n'.join(parts)+'\n'.join(api)+'\n'+init+'}\n','public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if effect_manifest is not None: result['effectManifest']=effect_manifest
    return result
