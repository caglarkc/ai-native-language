"""Experimental single-file Go multi-entry emitter with one project heap."""
import hashlib
import copy
import re
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_go_v02 import emit_go
from .schema_v02 import materialize
from .values_v02 import Type


def emit_go_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    # All entries share one nominal universe.  Materialize the union in each
    # emitted program so runtime helpers and address-field contracts agree.
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state'])
    from .effects_v02 import project_effect_manifests
    _,effect_union=project_effect_manifests(collection)
    effect_manifest=effect_union if effect_union['effects'] else None
    if effect_manifest is not None and collection.get('initializers') and not guard_lifecycle: fail('UNSUPPORTED_FEATURE','Go project effect initializers require private lifecycle entries')
    prefix=None;parts=[];names={};function_ids=set();shared_js=True
    pending=[collection['modules']]
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if isinstance(node.get('op'),str) and node['op'].startswith('js'): shared_js=True
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]
            public='Run_'+suffix
            if module['name']+'::'+entry['name'] in internal_entries: public='_'+public
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            source=emit_go(program,global_manifest=manifest,effect_manifest=effect_manifest,_allow_extra_effects=effect_manifest is not None,_shared_js=shared_js,_callback_graph=graph)
            match=re.search(r'\nfunc (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','Go emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Go runtime mismatch')
            tail=re.sub(r'\b_f([0-9a-f]{32})\b',lambda m:'_f'+m.group(1)+'_'+suffix,tail)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('func Run(', 'func '+public+'(')
            if guard_lifecycle and module['name']+'::'+entry['name'] not in internal_entries:
                marker='_heap:=project.heap;'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','Go project lifecycle layout')
                tail=tail.replace(marker,'if project.initializationState!=0 { panic("CONFLICT: project initialization unavailable") }; '+marker,1)
            source_manifest=entry.get('sourceManifest',{})
            if source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True:
                _,instructions=materialize(program)
                refs=['_v'+op['id']+'_value' for op in instructions if op['op']=='input' and op['type'].kind=='ref' and op['type'].nullable]
                marker='\tdefer func() { if value := recover();'
                if marker not in tail: fail('INVALID_PROGRAM','Go owned project entry layout')
                tail=tail.replace(marker,'\t_heap.claimOwned([]*Obj{'+', '.join(refs)+'})\n'+marker,1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    def go_string_placeholder(value): return 'string([]byte{'+', '.join(str(x) for x in repr(Type(value)).encode('utf-8'))+'})'
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind']
        key='string([]byte{'+', '.join(str(x) for x in name.encode('utf-8'))+'})'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='string([]byte{'+', '.join(str(x) for x in value.units)+'})'
        elif kind=='f64': expression='F64(0x'+format(value.bits,'016x')+')'
        elif kind=='bigint': expression='_bigParse(string([]byte{'+', '.join(str(x) for x in str(value).encode('utf-8'))+'}))'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='Dynamic{tag:'+go_string_placeholder(value.type.kind)+',value:nil}'
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'):
            expression='goUnsignedSliceNil{}' if value['kind']=='goUnsignedSliceNil' else 'goUnsignedSliceLiteral{values:[]*big.Int{'+', '.join('_bigParse('+repr(x).replace("'",'"')+')' for x in value['values'])+'}}'
        elif kind=='i32': expression='int32('+str(value)+')'
        elif kind=='i64': expression='int64(-9223372036854775807-1)' if value==-(1<<63) else 'int64('+str(value)+')'
        else: fail('UNSUPPORTED_FEATURE','Go project global initializer')
        values.append(key+': '+expression)
    def go_string(value): return 'string([]byte{'+', '.join(str(x) for x in value.encode('utf-8'))+'})'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    api=['func _objectField(p *Project,value any,allowed []string,nullable bool) any { if value==nil && nullable { return (*Obj)(nil) }; h,ok:=value.(*ObjectHandle); if !ok || h==nil || h.owner!=p.heap || h.value==nil || h.value.owner!=p.heap || !_classAllowed(h.value.kind,allowed) { panic("invalid object field") }; return h.value }', 'func _arrayField(p *Project,value any,kind string) any { h,ok:=value.(*ArrayHandle); if !ok || h==nil || h.owner!=p.heap || h.value==nil || h.value.owner!=p.heap || h.value.kind!=kind { panic("invalid array field") }; return h.value }', 'func NewObject(project *Project,kind string,fields map[string]any) *ObjectHandle {', '  if project==nil || project.heap==nil || fields==nil { panic("invalid object contract") }']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','unicode','ref','array') or t.nullable and t.kind!='ref' or t.kind=='array' and (t.element.nullable or t.element.kind not in ('bool','i32','i64','bigint','f64','dynamic')) for t in fields.values()): continue
        keys=', '.join(go_string(name) for name in fields);checks=', '.join(('_objectField(project,fields['+go_string(name)+'],[]string{'+', '.join(go_string(child) for child in classes if t.nominal in class_mro[child])+'},'+str(t.nullable).lower()+')') if t.kind=='ref' else ('_arrayField(project,fields['+go_string(name)+'],'+go_string(t.element.kind)+')') if t.kind=='array' else '_dictionaryValue('+go_string(t.kind)+',fields['+go_string(name)+'])' for name,t in fields.items())
        required=''.join('if _,ok:=fields['+go_string(name)+']; !ok { panic("invalid object fields") }; ' for name in fields)
        api.append('  if kind=='+go_string(cid)+' { if len(fields)!='+str(len(fields))+' { panic("invalid object fields") }; '+required+'return &ObjectHandle{owner:project.heap,value:project.heap.allocate(kind,[]string{'+keys+'},[]any{'+checks+'})} }')
    api.extend(['  panic("unsupported object class")','}', 'func ObjectFields(project *Project,h *ObjectHandle) map[string]any { if project==nil || h==nil || h.owner!=project.heap { panic("invalid object handle") }; if project.heap.ownedRoots[h.value]!=nil && project.heap.addressDead[h.value] { panic(vmThrow{kind:"c.UndefinedBehavior"}) }; out:=map[string]any{}; for key,value:=range h.value.fields { if u,ok:=value.(*Unicode); ok { value=&Unicode{Points:append([]int32{},u.Points...)} }; if o,ok:=value.(*Obj); ok { if o==nil { value=nil } else { value=&ObjectHandle{owner:project.heap,value:o} } }; if a,ok:=value.(*Arr); ok { value=&ArrayHandle{owner:project.heap,value:a} }; if b,ok:=value.(*big.Int); ok { value=new(big.Int).Set(b) }; out[key]=value }; return out }'])
    api.extend([
      'func NewJSSymbol(p *Project,description *Text) *DynamicHandle { if p==nil || p.heap==nil { panic("invalid project") }; d:=Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil}; if description!=nil { if len(description.Units)>1000000 { panic("invalid description") }; d=Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:append([]uint16{},description.Units...)}} }; return &DynamicHandle{value:p.heap.jsSymbolNew(d)} }',
      'func JSIteratorSymbol(p *Project) *DynamicHandle { if p==nil || p.heap==nil { panic("invalid project") }; return &DynamicHandle{value:p.heap.jsSymbolIterator()} }',
      'func ConfigureJSGlobalThis(p *Project,object *DynamicHandle) { if p==nil || p.heap==nil || object==nil { panic("invalid realm") }; h:=p.heap; if h.jsRealmUsed || h.jsGlobalThis!=nil { panic("CONFLICT: JavaScript realm already used or configured") }; if h.jsKind(object.value)!="jsobject" { panic("invalid realm object") }; h.jsGlobalThis=object.value.value.(*JSObj) }',
      'func BootstrapJSGlobalThis(p *Project) *DynamicHandle { if p==nil || p.heap==nil || p.heap.jsRealmUsed || p.heap.jsGlobalThis!=nil { panic("CONFLICT: JavaScript realm already used or configured") }; d:=NewJSObject(p); p.heap.jsObjectDefineDataDescriptor(d.value.value.(*JSObj),&Text{Units:[]uint16{103,108,111,98,97,108,84,104,105,115}},d.value,true,false,true); p.heap.jsObjectDefineDataDescriptor(d.value.value.(*JSObj),&Text{Units:[]uint16{117,110,100,101,102,105,110,101,100}},Dynamic{tag:'+go_string_placeholder('jsundefined')+',value:nil},false,false,false); for _,entry:=range []struct{name string;bits uint64}{{"NaN",0x7ff8000000000000},{"Infinity",0x7ff0000000000000}} { units:=make([]uint16,len(entry.name)); for i:=range entry.name { units[i]=uint16(entry.name[i]) }; p.heap.jsObjectDefineDataDescriptor(d.value.value.(*JSObj),&Text{Units:units},Dynamic{tag:'+go_string_placeholder('f64')+',value:F64(entry.bits)},false,false,false) }; for _,name:=range []string{"Object","Symbol"} { units:=make([]uint16,len(name)); for i:=range name { units[i]=uint16(name[i]) }; p.heap.jsObjectDefineDataDescriptor(d.value.value.(*JSObj),&Text{Units:units},p.heap.jsIntrinsicCallable(name),true,false,true) }; reflect:=NewJSObject(p); for _,name:=range []string{"apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"} { units:=make([]uint16,len(name)); for i:=range name { units[i]=uint16(name[i]) }; p.heap.jsObjectDefineDataDescriptor(reflect.value.value.(*JSObj),&Text{Units:units},p.heap.jsIntrinsicCallable("Reflect."+name),true,false,true) }; p.heap.jsObjectUpdatePropertyDataDescriptor(reflect.value.value.(*JSObj),p.heap.jsSymbolWellKnown("toStringTag"),Dynamic{tag:'+go_string_placeholder('text')+',value:&Text{Units:[]uint16{82,101,102,108,101,99,116}}},true,0,0,1); p.heap.jsObjectDefineDataDescriptor(d.value.value.(*JSObj),&Text{Units:[]uint16{82,101,102,108,101,99,116}},reflect.value,true,false,true); ConfigureJSGlobalThis(p,d); return d }',
      'func RevokeJSClock(p *Project) { if p==nil || p.heap==nil { panic("invalid project") }; p.heap.jsClock=nil }',
      'func RevokeJSTimezone(p *Project) { if p==nil || p.heap==nil { panic("invalid project") }; p.heap.jsTimezone=nil; p.heap.jsTimezoneToLocal=nil; p.heap.jsTimezoneName=nil }',
      'func ConfigureJSTimezone(p *Project,artifact []byte,artifactSHA256 string,permission string,permissions map[string]bool,adapter func(int64) int64) { if p==nil || p.heap==nil || p.heap.jsRealmUsed || p.heap.jsTimezone!=nil { panic("CONFLICT: JavaScript timezone already used or configured") }; if permission=="" || len(permission)>4096 || len(artifactSHA256)!=64 || !permissions[permission] || adapter==nil || artifact==nil { panic("INVALID_TIMEZONE_BINDING") }; digest:=sha256.Sum256(artifact); if hex.EncodeToString(digest[:])!=artifactSHA256 { panic("INVALID_TIMEZONE_BINDING") }; p.heap.jsTimezone=adapter }',
      'func ConfigureJSUTCToLocal(p *Project,artifact []byte,artifactSHA256 string,permission string,permissions map[string]bool,adapter func(int64) int64) { if p==nil || p.heap==nil || p.heap.jsRealmUsed || p.heap.jsTimezoneToLocal!=nil { panic("CONFLICT: JavaScript timezone already used or configured") }; if permission=="" || len(permission)>4096 || len(artifactSHA256)!=64 || !permissions[permission] || adapter==nil || artifact==nil { panic("INVALID_TIMEZONE_BINDING") }; digest:=sha256.Sum256(artifact); if hex.EncodeToString(digest[:])!=artifactSHA256 { panic("INVALID_TIMEZONE_BINDING") }; p.heap.jsTimezoneToLocal=adapter }',
      'func ConfigureJSTimezoneName(p *Project,artifact []byte,artifactSHA256 string,permission string,permissions map[string]bool,adapter func(int64) []uint16) { if p==nil || p.heap==nil || p.heap.jsRealmUsed || p.heap.jsTimezoneName!=nil { panic("CONFLICT: JavaScript timezone already used or configured") }; if permission=="" || len(permission)>4096 || len(artifactSHA256)!=64 || !permissions[permission] || adapter==nil || artifact==nil { panic("INVALID_TIMEZONE_BINDING") }; digest:=sha256.Sum256(artifact); if hex.EncodeToString(digest[:])!=artifactSHA256 { panic("INVALID_TIMEZONE_BINDING") }; p.heap.jsTimezoneName=adapter }',
      'func ConfigureJSClock(p *Project,artifact []byte,artifactSHA256 string,permission string,permissions map[string]bool,adapter func() int64) { if p==nil || p.heap==nil || p.heap.jsRealmUsed || p.heap.jsClock!=nil { panic("CONFLICT: JavaScript clock already used or configured") }; if permission=="" || len(permission)>4096 || len(artifactSHA256)!=64 || !permissions[permission] || adapter==nil || artifact==nil { panic("INVALID_CLOCK_BINDING") }; digest:=sha256.Sum256(artifact); if hex.EncodeToString(digest[:])!=artifactSHA256 { panic("INVALID_CLOCK_BINDING") }; p.heap.jsClock=adapter }',
      'func BootstrapJSGlobalThisWithDate(p *Project) *DynamicHandle { global:=BootstrapJSGlobalThis(p); p.heap.jsObjectDefineDataDescriptor(global.value.value.(*JSObj),&Text{Units:[]uint16{68,97,116,101}},p.heap.jsDateConstructor(),true,false,true); return global }',
      'func NewJSObject(p *Project) *DynamicHandle { if p==nil || p.heap==nil { panic("invalid project") }; o:=p.heap.jsObjectNew(); p.heap.jsSetPrototype(o,Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:p.heap.jsObjectDefaultPrototype()}); return &DynamicHandle{value:Dynamic{tag:'+go_string(repr(Type('jsobject')))+',value:o}} }',
      'func jsHostObject(p *Project,object *DynamicHandle) *JSObj { if p==nil || p.heap==nil || object==nil || p.heap.jsKind(object.value)!="jsobject" { panic("invalid JavaScript object") }; return object.value.value.(*JSObj) }',
      'func jsHostKey(p *Project,key any) Dynamic { switch k:=key.(type) { case *Text: if k==nil || len(k.Units)>1000000 { panic("invalid property key") }; return Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:append([]uint16{},k.Units...)}}; case *DynamicHandle: if k!=nil && p.heap.jsKind(k.value)=="jssymbol" { return k.value } }; panic("invalid property key") }',
      'func JSGetProperty(p *Project,object *DynamicHandle,key any) *DynamicHandle { o:=jsHostObject(p,object); return &DynamicHandle{value:p.heap.jsObjectGetProperty(o,jsHostKey(p,key))} }',
      'func JSHasProperty(p *Project,object *DynamicHandle,key any,own bool) bool { o:=jsHostObject(p,object); return p.heap.jsObjectHasProperty(o,jsHostKey(p,key),own) }',
      'func JSSetProperty(p *Project,object *DynamicHandle,key any,value *DynamicHandle,define bool) { o:=jsHostObject(p,object); k:=jsHostKey(p,key); if value==nil { panic("invalid JavaScript value") }; p.heap.jsKind(value.value); p.heap.jsObjectSetProperty(o,k,value.value,define) }',
      'func JSDeleteProperty(p *Project,object *DynamicHandle,key any) bool { o:=jsHostObject(p,object); return p.heap.jsObjectDeleteProperty(o,jsHostKey(p,key)) }'])
    api.append('func NewDynamicObject(project *Project,handle *ObjectHandle,nominal string) *DynamicHandle { if project==nil || handle==nil || handle.owner!=project.heap || handle.value==nil || handle.value.owner!=project.heap { panic("invalid object handle") }')
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]]
        api.append('  if nominal=='+go_string(cid)+' && _classAllowed(handle.value.kind,[]string{'+', '.join(go_string(child) for child in allowed)+'}) { return &DynamicHandle{value:Dynamic{tag:'+go_string(repr(Type('ref',cid)))+',value:handle.value}} }')
    api.extend(['  panic("invalid dynamic nominal")','}'])
    for container,kinds,handle in (('array',('bool','i32','i64','bigint','f64','dynamic'),'ArrayHandle'),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'),'DictionaryHandle')):
        label='Array' if container=='array' else 'Dictionary'
        api.append('func NewDynamic'+label+'(p *Project,h *'+handle+',kind string,nullable bool) *DynamicHandle { if p==nil || p.heap==nil || h==nil && !nullable || h!=nil && (h.owner!=p.heap || h.value==nil || h.value.owner!=p.heap || h.value.kind!=kind) { panic("invalid dynamic collection") }; var tag string; switch kind {')
        for kind in kinds: api.append('  case '+go_string(kind)+': if nullable { tag='+go_string(repr(Type(container,nullable=True,element=Type(kind))))+' } else { tag='+go_string(repr(Type(container,element=Type(kind))))+' }')
        api.extend(['  default: panic("unsupported dynamic collection kind") }; var value any; if h!=nil { value=h.value }; return &DynamicHandle{value:Dynamic{tag:tag,value:value}}','}'])
        allowed=', '.join(go_string(repr(Type(container,nullable=nullable,element=Type(kind)))) for kind in kinds for nullable in (False,True))
        api.append('func Dynamic'+label+'Handle(p *Project,h *DynamicHandle) *'+handle+' { if p==nil || p.heap==nil { panic("invalid project") }; d:=_dynamicInput(p.heap,h); if !_classAllowed(d.tag,[]string{'+allowed+'}) { panic("invalid dynamic collection tag") }; if d.value==nil { return nil }; v,ok:=d.value.(*'+('Arr' if container=='array' else 'Dict')+'); if !ok || v==nil || v.owner!=p.heap { panic("invalid dynamic collection") }; return &'+handle+'{owner:p.heap,value:v} }')
    array_kinds=['bool','i32','i64','dynamic']+(['bigint'] if 'case "bigint": x,ok:=v.(*big.Int)' in prefix else [])+(['f64'] if 'case "f64": if _,ok:=v.(F64)' in prefix else [])
    api.extend(['func NewArray(project *Project,kind string,items []any) *ArrayHandle { if project==nil || project.heap==nil || !('+ ' || '.join('kind=='+go_string(k) for k in array_kinds)+') { panic("invalid array") }; h:=project.heap; checked:=make([]any,len(items)); for i,item:=range items { checked[i]=_dictionaryValue(kind,item); _checkDynamicOwner(h,checked[i]); if d,ok:=checked[i].(Dynamic); ok { if o,ok:=d.value.(*Obj); ok && o.owner!=h { panic("foreign dynamic object") }; if symbol,ok:=d.value.(*JSSymbol); ok && symbol.owner!=h { panic("foreign symbol") } } }; if h.sequence+1>10000 || h.elements+len(items)>1000000 || len(h.events)+len(items)+1>100000 { panic("RESOURCE_LIMIT") }; a:=h.arrayNew(kind,int32(len(items))); for i,v:=range checked { h.arrayStore(a,int32(i),v) }; return &ArrayHandle{owner:h,value:a} }',
      'func ArrayItems(project *Project,handle *ArrayHandle) []any { if project==nil || handle==nil || handle.owner!=project.heap || handle.value==nil || handle.value.owner!=project.heap { panic("invalid array handle") }; out:=make([]any,len(handle.value.values)); for i:=range out { v:=project.heap.arrayLoad(handle.value,int32(i)); if d,ok:=v.(Dynamic); ok { v=&DynamicHandle{value:d} }; if b,ok:=v.(*big.Int); ok { v=new(big.Int).Set(b) }; out[i]=v }; return out }'])
    api.append('func _listKind(kind string) string {')
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','dynamic') or length!=Type('i32'): continue
        api.append('  if kind=='+go_string(cid)+' { return '+go_string(data.element.kind)+' }')
    api.extend(['  panic("unsupported list class")','}',
      'func NewList(project *Project,kind string,items []any) *ObjectHandle { if project==nil || project.heap==nil { panic("invalid project") }; element:=_listKind(kind); h:=project.heap; checked:=make([]any,len(items)); for i,item:=range items { checked[i]=_dictionaryValue(element,item); if d,ok:=checked[i].(Dynamic); ok { if o,ok:=d.value.(*Obj); ok && o.owner!=h { panic("foreign dynamic object") }; if symbol,ok:=d.value.(*JSSymbol); ok && symbol.owner!=h { panic("foreign symbol") } } }; if h.sequence+2>10000 || h.elements+len(items)>1000000 || len(h.events)+2+len(items)>100000 { panic("RESOURCE_LIMIT") }; data:=h.arrayNew(element,int32(len(items))); for i,item:=range checked { h.arrayStore(data,int32(i),item) }; return &ObjectHandle{owner:h,value:h.allocate(kind,[]string{"data","length"},[]any{data,int32(len(items))})} }',
      'func ListItems(project *Project,handle *ObjectHandle) []any { if project==nil || handle==nil || handle.owner!=project.heap || handle.value==nil { panic("invalid list handle") }; _listKind(handle.value.kind); data,ok:=handle.value.fields["data"].(*Arr); n,valid:=handle.value.fields["length"].(int32); if !ok || !valid || data==nil || int(n)!=len(data.values) { panic("invalid list contents") }; out:=make([]any,len(data.values)); for i:=range out { value:=project.heap.arrayLoad(data,int32(i)); if d,ok:=value.(Dynamic); ok { value=&DynamicHandle{value:d} }; out[i]=value }; return out }'])
    if 'case "bigint": x,ok:=v.(*big.Int)' in prefix:
        api.append('func WriteBigintArray(p *Project,a *ArrayHandle,index int32,value *big.Int) { if p==nil || a==nil || a.owner!=p.heap || a.value==nil || a.value.owner!=p.heap || a.value.kind!="bigint" { panic("invalid bigint array") }; p.heap.arrayStore(a.value,index,_dictionaryValue("bigint",value)) }')
    if 'case "bigint": x,ok:=v.(*big.Int)' not in prefix:
        api=[line.replace('if b,ok:=value.(*big.Int); ok { value=new(big.Int).Set(b) }; ', '').replace('if b,ok:=v.(*big.Int); ok { v=new(big.Int).Set(b) }; ', '') for line in api]
    unsigned_slice_names=[d['name'] for d in manifest['globals'] if d.get('constraint','').startswith('unsigned-slice:')]
    if unsigned_slice_names:
        allowed=' && '.join('name!='+go_string(name) for name in unsigned_slice_names)
        api.extend(['func ReadUnsignedSliceGlobal(p *Project,name string) *ObjectHandle { if p==nil || p.heap==nil || ('+allowed+') { panic("invalid unsigned slice global") }; o,ok:=_globalRead(p.heap,name).(*Obj); if !ok { panic("invalid unsigned slice global") }; return &ObjectHandle{owner:p.heap,value:o} }', 'func WriteUnsignedSliceGlobal(p *Project,name string,value *ObjectHandle) { if p==nil || p.heap==nil || ('+allowed+') || value==nil || value.owner!=p.heap { panic("invalid unsigned slice global") }; _globalWrite(p.heap,name,value) }'])
    api.extend([
      'func NewSymbolAgent(maxEntries,maxUnits int) *SymbolAgent { return NewSymbolAgentWithUniqueLimit(maxEntries,maxUnits,10000) }; func NewSymbolAgentWithUniqueLimit(maxEntries,maxUnits,maxUnique int) *SymbolAgent { if maxEntries<0 || maxUnits<0 || maxUnique<0 { panic("invalid symbol agent policy") }; return &SymbolAgent{keys:map[string]bool{},maxEntries:maxEntries,maxUnits:maxUnits,maxUnique:maxUnique} }',
      'func AttachSymbolAgent(p *Project,agent *SymbolAgent) { if p==nil || p.heap==nil || agent==nil || agent.keys==nil || p.heap.jsAgent!=nil || len(p.heap.jsSymbolRegistry)!=0 { panic("invalid symbol agent attachment") }; p.heap.jsAgent=agent }',
      'func RegisteredJavaScriptSymbol(p *Project,key *Text) *DynamicHandle { if p==nil || p.heap==nil || p.heap.jsAgent==nil || p.initializationState!=0 { panic("invalid project or symbol agent") }; return &DynamicHandle{value:p.heap.jsRegisteredSymbol(key)} }',
      'func ImportRegisteredJavaScriptSymbol(destination,source *Project,symbol *DynamicHandle) *DynamicHandle { if destination==nil || source==nil || destination.heap==nil || source.heap==nil || destination.heap.jsAgent==nil || destination.heap.jsAgent!=source.heap.jsAgent || destination.initializationState!=0 || source.initializationState!=0 || symbol==nil || source.heap.jsKind(symbol.value)!="jssymbol" { panic("invalid registered symbol transfer") }; key,ok:=source.heap.jsSymbolRegistryReverse[symbol.value.value.(*JSSymbol)]; if !ok { panic("unregistered symbol") }; return &DynamicHandle{value:destination.heap.jsRegisteredSymbol(key)} }',
      'func WellKnownJavaScriptSymbol(p *Project,name string) *DynamicHandle { if p==nil || p.heap==nil || p.heap.jsAgent==nil || p.initializationState!=0 { panic("invalid project or symbol agent") }; if name=="iterator" { return &DynamicHandle{value:p.heap.jsSymbolIterator()} }; return &DynamicHandle{value:p.heap.jsSymbolWellKnown(name)} }',
      'func ImportJavaScriptSymbol(destination,source *Project,symbol *DynamicHandle) *DynamicHandle { if destination==nil || source==nil || destination.heap==nil || source.heap==nil || destination.heap.jsAgent==nil || destination.heap.jsAgent!=source.heap.jsAgent || destination.initializationState!=0 || source.initializationState!=0 || symbol==nil || source.heap.jsKind(symbol.value)!="jssymbol" { panic("invalid symbol transfer") }; if destination==source { return symbol }; src,dst:=source.heap,destination.heap; raw:=symbol.value.value.(*JSSymbol); if key,ok:=src.jsSymbolRegistryReverse[raw]; ok { return &DynamicHandle{value:dst.jsRegisteredSymbol(key)} }; if raw==src.jsIteratorSymbol { return &DynamicHandle{value:dst.jsSymbolIterator()} }; for name,value:=range src.jsWellKnownSymbols { if value.value==raw { return &DynamicHandle{value:dst.jsSymbolWellKnown(name)} } }; origin:=src.jsSymbolOrigins[raw]; fresh:=origin==nil; if fresh { if src.jsAgent.uniqueCount>=src.jsAgent.maxUnique { panic("RESOURCE_LIMIT: unique symbols") }; origin=&SymbolOrigin{marker:1} }; if old,ok:=dst.jsOriginValues[origin]; ok { return &DynamicHandle{value:old} }; desc:=Dynamic{tag:'+go_string(repr(Type('jsundefined')))+',value:nil}; if raw.description!=nil { desc=Dynamic{tag:'+go_string(repr(Type('text')))+',value:&Text{Units:append([]uint16(nil),raw.description.Units...)}} }; local:=dst.jsSymbolNew(desc); if src.jsSymbolOrigins==nil { src.jsSymbolOrigins=map[*JSSymbol]*SymbolOrigin{}; src.jsOriginValues=map[*SymbolOrigin]Dynamic{} }; if dst.jsSymbolOrigins==nil { dst.jsSymbolOrigins=map[*JSSymbol]*SymbolOrigin{}; dst.jsOriginValues=map[*SymbolOrigin]Dynamic{} }; if fresh { src.jsAgent.uniqueCount++; src.jsSymbolOrigins[raw]=origin; src.jsOriginValues[origin]=symbol.value }; dst.jsSymbolOrigins[local.value.(*JSSymbol)]=origin; dst.jsOriginValues[origin]=local; return &DynamicHandle{value:local} }'])
    effect_args=', effectArtifacts, effectAdapters, effectPermissions' if effect_manifest is not None else ''
    startup=''.join(' { result:='+names[step['module']+'::'+step['name']]+'(p'+effect_args+'); if result.Kind!="return" { panic(result.Value) } };' for step in collection.get('initializers',[]))
    constructor='NewProject'
    if startup or unsigned_slice_names:
        prefix=prefix.replace('func NewProject(', 'func _newProject(',1);constructor='_newProject'
    init='\nfunc NewInitializedProject() *Project { return NewInitializedProjectWithRealm(nil) }\nfunc NewInitializedProjectWithRealm(setup func(*Project)) *Project { p:='+constructor+'(map[string]any{'+', '.join(values)+'}); if setup!=nil { setup(p) };'+startup+' return p }\n'
    if effect_manifest is not None and startup:
        init='\nfunc NewInitializedProjectWithEffects(effectArtifacts map[string][]byte, effectAdapters map[string]func([]any)any, effectPermissions map[string]bool) *Project { return NewInitializedProjectWithRealmAndEffects(nil,effectArtifacts,effectAdapters,effectPermissions) }\nfunc NewInitializedProjectWithRealmAndEffects(setup func(*Project), effectArtifacts map[string][]byte, effectAdapters map[string]func([]any)any, effectPermissions map[string]bool) *Project { _bindEffects(effectArtifacts,effectAdapters,effectPermissions); p:='+constructor+'(map[string]any{'+', '.join(values)+'}); if setup!=nil { setup(p) };'+startup+' return p }\n'
    if guard_lifecycle: init=init.replace('if setup!=nil { setup(p) };','p.initializationState=1; defer func() { if failure:=recover(); failure!=nil { p.initializationState=2; panic(failure) } }(); if setup!=nil { setup(p) };',1).replace(' return p }\n',' p.initializationState=0; return p }\n',1)
    result={'source':prefix+'\n'.join(parts)+'\n'.join(api)+init,'public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if effect_manifest is not None: result['effectManifest']=effect_manifest
    return result
