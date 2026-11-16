"""Experimental Lua multi-entry source using one shared project heap."""
import hashlib
import copy
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_lua_v02 import emit_lua
from .schema_v02 import materialize
from .values_v02 import Type


def emit_lua_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);unsigned_slice=any(d.get('constraint','').startswith('unsigned-slice:') for d in manifest['globals']);parts=[];names={};entry_inputs={};input_types={};input_specs={}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            _,ops=materialize(program);entry_inputs[module['name']+'::'+entry['name']]=[i for i,op in enumerate(x for x in ops if x['op']=='input') if op['type'].kind=='dynamic'];input_types[module['name']+'::'+entry['name']]=[op['type'].kind for op in ops if op['op']=='input'];input_specs[module['name']+'::'+entry['name']]=[op['type'] for op in ops if op['op']=='input'];source=emit_lua(program,global_manifest=manifest,_owned_aggregate=owned,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=unsigned_slice);
            if unsigned_slice:
                marker='local _bint=require("bint")(32768)'
                if source.count(marker)!=1: fail('INVALID_PROGRAM','Lua shared bigint runtime layout')
                source=source.replace(marker,'local _bint=_sealed_shared_bint',1)
            parts.append('local _entry_'+suffix+'=(function()\n'+source+'end)()');names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key='string.char('+', '.join(str(x) for x in name.encode('utf-8'))+')'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='{'+', '.join(str(x) for x in value.units)+'}'
        elif kind=='unicode': expression='{'+', '.join(str(x) for x in value.points)+'}'
        elif kind=='f64': expression='string.char('+', '.join(str(x) for x in value.bits.to_bytes(8,'big'))+')'
        elif kind=='bigint': expression='"'+str(value)+'"'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='{tag="'+repr(Type(value.type.kind))+'"}'
        elif kind in ('i32','i64'): expression='math.mininteger' if value==-(1<<63) else str(value)
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression='{kind="'+value['kind']+'",values={'+', '.join('"'+x+'"' for x in value.get('values',[]))+'}}'
        else: fail('UNSUPPORTED_FEATURE','Lua project global initializer')
        values.append('['+key+']='+expression)
    if unsigned_slice:
        slice_nominals={d['type']['nominal'] for d in manifest['globals'] if d.get('constraint','').startswith('unsigned-slice:')}
        if collection.get('initializers') or internal_entries or any(t.kind not in ('bool','i32','i64','bigint','ref') or t.kind=='ref' and (t.nullable or t.nominal not in slice_nominals) for types in input_specs.values() for t in types): fail('UNSUPPORTED_FEATURE','Lua sealed slice project requires scalar or unsigned-slice inputs and no initializers')
        stack=[collection['modules']]
        while stack:
            node=stack.pop()
            if isinstance(node,dict):
                op=node.get('op')
                if isinstance(op,str) and (op.startswith('js') or op=='effectCall'): fail('UNSUPPORTED_FEATURE','Lua sealed slice project does not expose effects or JavaScript')
                stack.extend(node.values())
            elif isinstance(node,list): stack.extend(node)
        first=next(iter(names.values())).removeprefix('run_');entry='_entry_'+first
        api=['local _sealed_states=setmetatable({}, {__mode="k"}); local _sealed_handles=setmetatable({}, {__mode="k"})', 'local function _sealed_state(token) local p=_sealed_states[token]; if not p then error("invalid or closed project") end; return p end',
          'local function _sealed_new() local p='+entry+'.newProject({'+', '.join(values)+'}); local token={}; _sealed_states[token]=p; return token end',
          'local function _sealed_close(token) local p=_sealed_states[token]; if not p then error("invalid or closed project") end; for h,r in pairs(_sealed_handles) do if r.state==p then _sealed_handles[h]=nil end end; _sealed_states[token]=nil end',
          'local function _sealed_slice_handle(token,name) local p=_sealed_state(token); local o=p:read_internal(name); if not p.heap.objects[o] then error("invalid slice global") end; local n=0; for _ in pairs(_sealed_handles) do n=n+1 end; if n>=1000000 then error("RESOURCE_LIMIT") end; local h={}; _sealed_handles[h]={state=p,value=o}; return h end',
          'local function _sealed_resolve_handle(p,token,nominal) local r=_sealed_handles[token]; if not r or r.state~=p or r.value.kind~=nominal or not p.heap.objects[r.value] then error("invalid or foreign slice handle") end; return {owner=p.heap,value=r.value} end',
          'local function _sealed_read(token,name,index) local p=_sealed_state(token); local o=p:read_internal(name); if not p.heap.objects[o] or math.type(index)~="integer" or index<0 or index>=o.fields.length then error("invalid slice access") end; return '+entry+'.publicValue(p.heap:array_load(o.fields.data,o.fields.offset+index)) end',
          'local function _sealed_write(token,name,index,value) local p=_sealed_state(token); local o=p:read_internal(name); if not p.heap.objects[o] or math.type(index)~="integer" or index<0 or index>=o.fields.length or type(value)~="string" then error("invalid slice access") end; p.heap:array_store(o.fields.data,o.fields.offset+index,'+entry+'.parseBig(value)) end',
          'local function _sealed_replace(token,name,values,nil_slice) local p=_sealed_state(token); if type(values)~="table" or type(nil_slice)~="boolean" or #values>1000000 or nil_slice and #values~=0 then error("invalid slice") end; local copy={}; local n=0; for k,v in pairs(values) do if math.type(k)~="integer" or k<1 or k>#values or type(v)~="string" then error("invalid slice") end; copy[k]=v; n=n+1 end; if n~=#values then error("invalid slice") end; p:write_internal(name,{kind=nil_slice and "goUnsignedSliceNil" or "goUnsignedSliceLiteral",values=copy}) end']
        exports=['newInitializedProject=_sealed_new','closeProject=_sealed_close','unsignedSliceHandle=_sealed_slice_handle','unsignedSliceRead=_sealed_read','unsignedSliceWrite=_sealed_write','unsignedSliceReplace=_sealed_replace']
        for key,public in names.items():
            suffix=public.removeprefix('run_');count=len(input_types[key]);target='_entry_'+suffix
            refs=' '.join('args['+str(i+1)+']=_sealed_resolve_handle(args[args.n],args['+str(i+1)+'],"'+t.nominal+'");' for i,t in enumerate(input_specs[key]) if t.kind=='ref')
            exports.append(public+'=function(...) local args=table.pack(...); if args.n~='+str(count+1)+' then error("invalid input count") end; args[args.n]=_sealed_state(args[args.n]); '+refs+' local ok,r=pcall('+target+'.run,table.unpack(args,1,args.n)); if not ok then error("PROJECT_EXECUTION_ERROR",0) end; return {kind=r.kind,value='+target+'.publicValue(r.value)} end')
        return {'source':'local _sealed_shared_bint=require("bint")(32768)\n'+'\n'.join(parts)+'\n'+'\n'.join(api)+'\nreturn {'+', '.join(exports)+'}\n','public':names,'status':'unverified'}
    def lua(value): return 'string.char('+', '.join(str(x) for x in value.encode('utf-8'))+')'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    kinds=('bool','i32','i64','f64','unicode');tags=', '.join('['+lua(repr(Type(k)))+']='+lua(k) for k in kinds);kindtags=', '.join('['+lua(k)+']='+lua(repr(Type(k))) for k in kinds)
    api=['local function _project_value(kind,v) if kind=="dynamic" then local tags={'+tags+'}; if type(v)~="table" or not tags[v.tag] then error("invalid dynamic") end; return {tag=v.tag,value=_project_value(tags[v.tag],v.value)} elseif kind=="bool" then if type(v)~="boolean" then error("invalid value") end elseif kind=="i32" or kind=="i64" then if math.type(v)~="integer" or (kind=="i32" and (v < -2147483648 or v > 2147483647)) then error("invalid value") end elseif kind=="f64" then if type(v)~="string" or #v~=8 then error("invalid value") end elseif kind=="unicode" then if type(v)~="table" or #v>1000000 then error("invalid value") end; local copy={}; local n=0; for k,x in pairs(v) do if math.type(k)~="integer" or k<1 or k>#v or math.type(x)~="integer" or x<0 or x>1114111 then error("invalid value") end; n=n+1; copy[k]=x end; if n~=#v then error("invalid value") end; return copy else error("unsupported value kind") end; return v end',
      'local function dynamicValue(kind,value) local tags={'+kindtags+'}; if not tags[kind] then error("invalid dynamic kind") end; return {tag=tags[kind],value=_project_value(kind,value)} end',
      'local function newObject(state,kind,fields) if type(state)~="table" or type(fields)~="table" then error("invalid object") end']
    refs=', '.join('['+lua(repr(Type('ref',cid,nullable)))+']={'+', '.join('['+lua(child)+']=true' for child in classes if cid in class_mro[child])+'}' for cid in classes for nullable in (False,True))
    nominal=', '.join('['+lua(cid)+']='+lua(repr(Type('ref',cid))) for cid in classes)
    api.insert(1,'local _js_host_resolve, _js_host_store')
    api.insert(2,'local function _owned_project_value(state,kind,value) local refs={'+refs+'}; if refs[kind] then local o=type(value)=="table" and value.owner and value.value or value; if type(o)~="table" or not state.heap.objects[o] or not refs[kind][o.kind] then error("invalid object ref") end; return o end; if kind=="dynamic" and type(value)=="table" then if value.tag==nil then value=_js_host_resolve(state,value) end; if state.heap:collection_spec(value.tag) then return state.heap:check_dynamic_collection(value) end; local refs={'+refs+'}; local allowed=refs[value.tag]; if allowed then local o=value.value; if type(o)~="table" or not state.heap.objects[o] or not allowed[o.kind] then error("invalid dynamic ref") end; return {tag=value.tag,value=o} end end; return _project_value(kind,value) end')
    api.insert(3,'local function referenceKind(nominal) local tags={'+nominal+'}; if not tags[nominal] then error("unknown nominal") end; return tags[nominal] end')
    api.insert(3,'local function dynamicObject(state,handle,nominal) local tags={'+nominal+'}; if type(handle)~="table" or handle.owner~=state.heap or not state.heap.objects[handle.value] or not tags[nominal] then error("invalid object handle") end; return _owned_project_value(state,"dynamic",{tag=tags[nominal],value=handle.value}) end')
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in (*kinds,'ref') or t.nullable for t in fields.values()): continue
        checks=' '.join('if fields['+lua(name)+']==nil then error("invalid field") end; out['+lua(name)+']='+('_owned_project_value(state,'+lua(repr(Type('ref',t.nominal)))+',fields['+lua(name)+'])' if t.kind=='ref' else '_project_value('+lua(t.kind)+',fields['+lua(name)+'])')+';' for name,t in fields.items())
        api.append('  if kind=='+lua(cid)+' then local n=0; for _ in pairs(fields) do n=n+1 end; if n~='+str(len(fields))+' then error("invalid fields") end; local out={}; '+checks+' local o=state.heap:allocate(kind,out); return {owner=state.heap,value=o} end')
    api.extend(['  error("unsupported object class")','end', 'local function objectFields(state,handle) if type(handle)~="table" or handle.owner~=state.heap or not state.heap.objects[handle.value] then error("invalid handle") end; state.heap:check_owned_alive(handle.value); local out={}; for k,v in pairs(handle.value.fields) do out[k]=state.heap.objects[v] and {owner=state.heap,value=v} or v end; return out end', 'local function _list_kind(kind)'])
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','f64','dynamic') or length!=Type('i32'): continue
        api.append('  if kind=='+lua(cid)+' then return '+lua(data.element.kind)+' end')
    api.extend(['  error("unsupported list class")','end',
      'local function newList(state,kind,items) local element=_list_kind(kind); if type(items)~="table" or #items>1000000 then error("invalid list") end; local count=0; for k in pairs(items) do if math.type(k)~="integer" or k<1 or k>#items then error("invalid list") end; count=count+1 end; if count~=#items then error("invalid list") end; local checked={}; for i=1,#items do checked[i]=_owned_project_value(state,element,items[i]) end; local h=state.heap; if h.sequence+2>10000 or h.elements+#checked>1000000 or #h.events+#checked+2>100000 then error("RESOURCE_LIMIT") end; local data=h:array_new(element,#checked); for i,v in ipairs(checked) do h:array_store(data,i-1,v) end; local obj=h:allocate(kind,{data=data,length=#checked}); return {owner=h,value=obj} end',
      'local function listItems(state,handle) if type(handle)~="table" or handle.owner~=state.heap or not state.heap.objects[handle.value] then error("invalid handle") end; local o=handle.value; _list_kind(o.kind); local a=o.fields.data; if type(a)~="table" or o.fields.length~=a.n then error("invalid list") end; local out={}; for i=1,a.n do out[i]=a.values[i] end; return out end',
      'local function newDictionary(state,kind,entries) if type(entries)~="table" or not ({bool=true,i32=true,i64=true,f64=true,unicode=true,dynamic=true,'+', '.join('['+lua(repr(Type('ref',cid)))+']=true' for cid in classes)+'})[kind] then error("invalid dictionary") end; local count=0; for k in pairs(entries) do if math.type(k)~="integer" or k<1 or k>#entries then error("invalid dictionary") end; count=count+1 end; if count~=#entries then error("invalid dictionary") end; local checked={}; local units=0; for i,p in ipairs(entries) do local key=_project_value("unicode",p[1]); units=units+#key; checked[i]={key,_owned_project_value(state,kind,p[2])} end; local h=state.heap; if h.sequence+1>10000 or h.elements+#checked>1000000 or h.key_units+units>1000000 or #h.events+#checked+1>100000 then error("RESOURCE_LIMIT") end; local d=h:dict_new(kind); for _,p in ipairs(checked) do h:dict_set(d,p[1],p[2]) end; return {owner=h,value=d} end',
      'local function dictionaryItems(state,handle) if type(handle)~="table" or handle.owner~=state.heap or not state.heap.dictionaries[handle.value] then error("invalid handle") end; local d=handle.value; local out={}; for i=0,d.n-1 do local key=state.heap:dict_key_at(d,i); local value=state.heap:dict_get(d,key); if state.heap.objects[value] then value={owner=state.heap,value=value} else value=_owned_project_value(state,d.kind,value); if d.kind=="dynamic" and state.heap:collection_spec(value.tag) then value=_js_host_store(state,value) end end; out[#out+1]={key,value} end; return out end'])
    api.extend(['local function newArray(state,kind,items) if not ({bool=true,i32=true,i64=true,f64=true,dynamic=true})[kind] or type(items)~="table" or #items>1000000 then error("invalid array") end; local count=0; for k in pairs(items) do if math.type(k)~="integer" or k<1 or k>#items then error("invalid array") end; count=count+1 end; if count~=#items then error("invalid array") end; local checked={}; for i=1,#items do checked[i]=_owned_project_value(state,kind,items[i]) end; local h=state.heap; if h.sequence+1>10000 or h.elements+#checked>1000000 or #h.events+#checked+1>100000 then error("RESOURCE_LIMIT") end; local a=h:array_new(kind,#checked); for i,v in ipairs(checked) do h:array_store(a,i-1,v) end; return {owner=h,value=a} end',
      'local function arrayItems(state,handle) if type(handle)~="table" or handle.owner~=state.heap or not state.heap.arrays[handle.value] then error("invalid array handle") end; local a=handle.value; local out={}; for i=1,a.n do local v=_owned_project_value(state,a.kind,a.values[i]); if a.kind=="dynamic" and state.heap:collection_spec(v.tag) then v=_js_host_store(state,v) end; out[i]=v end; return out end'])
    api.extend(['local function arrayAddress(state,handle,kind,offset) if type(handle)~="table" or handle.owner~=state.heap or not state.heap.arrays[handle.value] or handle.value.kind~=kind or not ({bool=true,i32=true,i64=true})[kind] or math.type(offset)~="integer" then error("invalid address input") end; return {owner=state.heap,value=state.heap:address_array(handle.value,offset)} end',
      'local function fieldAddress(state,handle,field) if type(handle)~="table" or handle.owner~=state.heap or not state.heap.objects[handle.value] then error("invalid object handle") end; return {owner=state.heap,value=state.heap:address_field(handle.value,field)} end',
      'local function addressRead(state,handle,kind) if type(handle)~="table" or handle.owner~=state.heap or not state.heap:address_is(handle.value,kind) then error("invalid address handle") end; return state.heap:address_load(handle.value) end',
      'local function addressWrite(state,handle,kind,value) if type(handle)~="table" or handle.owner~=state.heap or not state.heap:address_is(handle.value,kind) then error("invalid address handle") end; state.heap:address_store(handle.value,_project_value(kind,value)) end',
      'local function addressAdvance(state,handle,kind,delta) if type(handle)~="table" or handle.owner~=state.heap or not state.heap:address_is(handle.value,kind) or math.type(delta)~="integer" then error("invalid address handle") end; return {owner=state.heap,value=state.heap:address_add(handle.value,delta)} end',
      'local function invalidateAddress(state,handle,kind) if type(handle)~="table" or handle.owner~=state.heap or not state.heap:address_is(handle.value,kind) then error("invalid address handle") end; local a=state.heap:address_check(handle.value); state.heap:address_invalidate(a.base) end'])
    api.extend([
      'local _js_host_states=setmetatable({}, {__mode="k"})',
      'local function _js_host_state(state) local r=_js_host_states[state]; if not r or state.heap~=r.heap then error("invalid project") end; return r end',
      '_js_host_store=function(state,value) local r=_js_host_state(state); if r.count>=1000000 then error("RESOURCE_LIMIT") end; local token={}; r.handles[token]=value; r.count=r.count+1; return token end',
      '_js_host_resolve=function(state,token) local r=_js_host_state(state); local d=r.handles[token]; if not d then error("invalid JavaScript handle") end; if state.heap:collection_spec(d.tag) then return state.heap:check_dynamic_collection(d) end; state.heap:js_kind(d); return d end',
      'local function newJSSymbol(state,description) local h=state.heap; _js_host_state(state); local d; if description==nil then d={tag='+lua(repr(Type('jsundefined')))+'} else local units=_project_value("unicode",description); for _,u in ipairs(units) do if u>65535 then error("invalid UTF-16") end end; d={tag='+lua(repr(Type('text')))+',value=units} end; return _js_host_store(state,h:js_symbol_new(d)) end',
      'local function jsIteratorSymbol(state) _js_host_state(state); return _js_host_store(state,state.heap:js_symbol_iterator()) end',
      'local function configureJSGlobalThis(state,object) local d=_js_host_resolve(state,object); local h=state.heap; if h.js_realm_used or h.js_global_this then error("CONFLICT: JavaScript realm already used or configured") end; if h:js_kind(d)~="jsobject" then error("invalid realm object") end; h.js_global_this=d end',
      'local function newJSObject(state) _js_host_state(state); local h=state.heap; local o=h:js_object_new(); h:js_set_prototype(o,{tag='+lua(repr(Type('jsobject')))+',value=h:js_object_default_prototype()}); return _js_host_store(state,{tag='+lua(repr(Type('jsobject')))+',value=o}) end',
      'local function bootstrapJSGlobalThis(state) local h=state.heap; _js_host_state(state); if h.js_realm_used or h.js_global_this then error("CONFLICT: JavaScript realm already used or configured") end; local token=newJSObject(state); local d=_js_host_resolve(state,token); h:js_object_define_data_descriptor(d.value,{103,108,111,98,97,108,84,104,105,115},d,true,false,true); h:js_object_define_data_descriptor(d.value,{117,110,100,101,102,105,110,101,100},{tag='+lua(repr(Type('jsundefined')))+'},false,false,false); for _,e in ipairs({{"NaN",string.char(127,248,0,0,0,0,0,0)},{"Infinity",string.char(127,240,0,0,0,0,0,0)}}) do local key={string.byte(e[1],1,#e[1])}; h:js_object_define_data_descriptor(d.value,key,{tag='+lua(repr(Type('f64')))+',value=e[2]},false,false,false) end; for _,name in ipairs({"Object","Symbol"}) do local key={string.byte(name,1,#name)}; h:js_object_define_data_descriptor(d.value,key,h:js_intrinsic_callable(name),true,false,true) end; local rt=newJSObject(state); local reflect=_js_host_resolve(state,rt); for _,name in ipairs({"apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"}) do local key={string.byte(name,1,#name)}; h:js_object_define_data_descriptor(reflect.value,key,h:js_intrinsic_callable("Reflect."..name),true,false,true) end; h:js_object_update_property_data_descriptor(reflect.value,h:js_symbol_well_known("toStringTag"),{tag='+lua(repr(Type('text')))+',value={82,101,102,108,101,99,116}},true,false,false,true); h:js_object_define_data_descriptor(d.value,{82,101,102,108,101,99,116},reflect,true,false,true); configureJSGlobalThis(state,token); return token end',
      'local function jsBool(state,v) if type(v)~="boolean" then error("invalid value") end; return _js_host_store(state,{tag='+lua(repr(Type('bool')))+',value=v}) end',
      'local function jsText(state,v) local units=_project_value("unicode",v); for _,u in ipairs(units) do if u>65535 then error("invalid UTF-16") end end; return _js_host_store(state,{tag='+lua(repr(Type('text')))+',value=units}) end',
      'local function jsHostObject(state,token) local d=_js_host_resolve(state,token); if state.heap:js_kind(d)~="jsobject" then error("invalid object") end; return d.value end',
      'local function jsGetProperty(state,object,key) local o=jsHostObject(state,object); local k=_js_host_resolve(state,key); return _js_host_store(state,state.heap:js_object_get_property(o,k)) end',
      'local function jsHasProperty(state,object,key,own) if type(own)~="boolean" then error("invalid own flag") end; local o=jsHostObject(state,object); local k=_js_host_resolve(state,key); return state.heap:js_object_has_property(o,k,own) end',
      'local function jsSetProperty(state,object,key,value,define) if type(define)~="boolean" then error("invalid define flag") end; local o=jsHostObject(state,object); local k=_js_host_resolve(state,key); local v=_js_host_resolve(state,value); state.heap:js_object_set_property(o,k,v,define) end',
      'local function jsDeleteProperty(state,object,key) local o=jsHostObject(state,object); local k=_js_host_resolve(state,key); return state.heap:js_object_delete_property(o,k) end',
      'local function jsReadBool(state,value) local d=_js_host_resolve(state,value); if state.heap:js_kind(d)~="bool" or type(d.value)~="boolean" then error("invalid boolean") end; return d.value end',
      'local function jsWriteGlobal(state,name,value) local d=_js_host_resolve(state,value); state.heap:js_kind(d); state:write(name,d) end',
      'local function jsReadGlobal(state,name) _js_host_state(state); local d=state:read(name); state.heap:js_kind(d); return _js_host_store(state,d) end'])
    for container,element_kinds in (('array',('bool','i32','i64','f64','dynamic')),('dict',('bool','i32','i64','f64','unicode','dynamic'))):
        label='Array' if container=='array' else 'Dictionary'; registry='arrays' if container=='array' else 'dictionaries'
        tags=', '.join('['+lua(kind)+']={'+lua(repr(Type(container,element=Type(kind))))+','+lua(repr(Type(container,nullable=True,element=Type(kind))))+'}' for kind in element_kinds)
        api.append('local function dynamic'+label+'(state,handle,kind,nullable) if nullable==nil then nullable=false end; local tags={'+tags+'}; if type(nullable)~="boolean" or not tags[kind] or handle==nil and not nullable or handle~=nil and (type(handle)~="table" or handle.owner~=state.heap or not state.heap.'+registry+'[handle.value] or handle.value.kind~=kind) then error("invalid dynamic collection") end; local d={tag=tags[kind][nullable and 2 or 1],value=handle and handle.value}; return _js_host_store(state,state.heap:check_dynamic_collection(d)) end')
        api.append('local function dynamic'+label+'Handle(state,token,kind) local d=_js_host_resolve(state,token); local spec=state.heap:collection_spec(d.tag); if not spec or spec[1]~='+lua(container)+' or spec[2]~=kind then error("invalid dynamic collection tag") end; if not d.value then return nil end; return {owner=state.heap,value=d.value} end')
    api.append('local function dynamicWriteGlobal(state,name,value) local d=_js_host_resolve(state,value); state:write(name,d) end')
    api.append('local function dynamicReadGlobal(state,name) _js_host_state(state); local d=state:read(name); if state.heap:collection_spec(d.tag) then d=state.heap:check_dynamic_collection(d) else state.heap:js_kind(d) end; return _js_host_store(state,d) end')
    startup=[]
    for step in collection.get('initializers',[]):
        entry=names[step['module']+'::'+step['name']].removeprefix('run_')
        startup.append('local r=_entry_'+entry+'.run(p); if r.kind~="return" then if type(r.value)=="table" then error({kind=r.value.type,payload=r.value},0) else error({kind=r.value},0) end end;')
    first=next(iter(names.values())).removeprefix('run_');fields=['newInitializedProject=function(realmSetup) local p=_entry_'+first+'.newProject({'+', '.join(values)+'}); _js_host_states[p]={heap=p.heap,handles=setmetatable({}, {__mode="k"}),count=0}; if realmSetup~=nil then if type(realmSetup)~="function" then error("invalid realm setup") end; realmSetup(p) end; '+ ' '.join(startup)+' return p end','newJSSymbol=newJSSymbol','jsIteratorSymbol=jsIteratorSymbol','newJSObject=newJSObject','configureJSGlobalThis=configureJSGlobalThis','bootstrapJSGlobalThis=bootstrapJSGlobalThis','jsBool=jsBool','jsText=jsText','jsGetProperty=jsGetProperty','jsHasProperty=jsHasProperty','jsSetProperty=jsSetProperty','jsDeleteProperty=jsDeleteProperty','jsReadBool=jsReadBool','jsWriteGlobal=jsWriteGlobal','jsReadGlobal=jsReadGlobal','newArray=newArray','arrayItems=arrayItems','arrayAddress=arrayAddress','fieldAddress=fieldAddress','addressRead=addressRead','addressWrite=addressWrite','addressAdvance=addressAdvance','invalidateAddress=invalidateAddress','newObject=newObject','objectFields=objectFields','newList=newList','listItems=listItems','dynamicValue=dynamicValue','dynamicObject=dynamicObject','referenceKind=referenceKind','newDictionary=newDictionary','dictionaryItems=dictionaryItems']
    fields.extend(['dynamicWriteGlobal=dynamicWriteGlobal','dynamicReadGlobal=dynamicReadGlobal'])
    fields.extend(['dynamicArray=dynamicArray','dynamicArrayHandle=dynamicArrayHandle','dynamicDictionary=dynamicDictionary','dynamicDictionaryHandle=dynamicDictionaryHandle'])
    private_globals=[d['name'] for d in manifest['globals'] if internal_entries and d['name'].startswith(('script::lexical::','script::lexical-init::'))]
    fields[0]=fields[0].replace('_js_host_states[p]=', 'p:restrict_globals({'+', '.join(lua(name) for name in private_globals)+'}); _js_host_states[p]=',1)
    if guard_lifecycle:
        fields[0]=fields[0].replace('count=0}; if realmSetup~=nil', 'count=0,lifecycle=1}; local ok,failure=pcall(function() if realmSetup~=nil',1).replace(' return p end',' end); local record=_js_host_state(p); if not ok then record.lifecycle=2; error(failure,0) end; record.lifecycle=0; return p end',1)
    for key,public in names.items():
        if key not in internal_entries:
            target='_entry_'+public.removeprefix('run_')+'.run'
            checks=''.join(' a['+str(i+1)+']=_js_host_resolve(p,a['+str(i+1)+']);' for i in entry_inputs[key])
            lifecycle=' if _js_host_state(p).lifecycle~=0 then error("CONFLICT: project initialization unavailable") end;' if guard_lifecycle else ''
            fields.append(public+'=function(...) local a=table.pack(...); local p=a[a.n];'+lifecycle+checks+' local r='+target+'(table.unpack(a,1,a.n)); if r.kind=="return" and type(r.value)=="table" and r.value.tag~=nil then if p.heap:collection_spec(r.value.tag) then p.heap:check_dynamic_collection(r.value) else p.heap:js_kind(r.value) end; r.value=_js_host_store(p,r.value) end; return r end')
    return {'source':'\n'.join(parts)+'\n'+'\n'.join(api)+'\nreturn {'+', '.join(fields)+'}\n','public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
