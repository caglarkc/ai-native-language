"""Experimental Rust multi-entry source with one shared project heap."""
import hashlib
import copy
import re
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_rust_v02 import emit_rust, _structured_rust_errors
from .schema_v02 import materialize
from .values_v02 import Type


def emit_rust_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    encoded_collection=canonical(collection)
    realm_clock=any(marker in encoded_collection for marker in (b'"dynamic-realm"',b'"jsDateConstructor"',b'"jsConstruct"')) or b'"op":"jsDateParseExtended"' in encoded_collection or b'"op":"jsDateNew"' in encoded_collection and b'"op":"jsCall"' in encoded_collection
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set();host_wrappers=[]
    from .effects_v02 import project_effect_manifests
    _,effect_union=project_effect_manifests(collection)
    effect_manifest=effect_union if effect_union['effects'] else None
    if effect_manifest is not None and collection.get('initializers') and not guard_lifecycle: fail('UNSUPPORTED_FEATURE','Rust effect initializer requires private lifecycle entries')
    pending=[collection['modules']]; operations=set()
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if isinstance(node.get('op'),str): operations.add(node['op'])
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
    # Select one error representation before emitting any entry; otherwise a
    # callback created by one entry and invoked by another can disagree on ABI.
    encoded_entries=canonical(collection['modules'])
    shared_bigint=b'"bigint"' in encoded_entries
    # All entries run against this heap and retain their own renamed functions.
    # A callback created by one entry must be callable by another entry in the
    # same project, while its weak heap reference still prevents foreign use.
    shared_graph=hashlib.sha256(canonical({'modules':collection['modules'],'classes':shared_classes})).hexdigest()
    shared_error_profile=('control' if operations.intersection({'try','cfgJump','jsIteratorGuard','jsIteratorGuardThrow'}) else 'exception' if effect_manifest is not None or operations.intersection({'exceptionNew','exceptionMessage','exceptionIs','throwValue','throw'}) or b'"bind":' in encoded_entries else None)
    callback_creators={'jsFunctionNew','jsFunctionNewReceiver','jsFunctionNewObject','jsFunctionNewVariadic','jsFunctionOwnUpdateAccessor','jsIteratorNewUser','jsIteratorFromObject','jsObjectDefineCallableAccessor','jsObjectDefineCallableIteratorAccessor','jsObjectDefineReceiverAccessor','jsObjectDefineCallablePropertyAccessor','jsObjectDefineReceiverPropertyAccessor','jsObjectDefineCallableSymbolAccessor','jsObjectDefineReceiverSymbolAccessor'}
    # Callback errors and ordinary try/finally share the typed error ABI.
    # Nonlocal control and iterator guards remain separately gated.
    guarded_flow={'jsIteratorGuard','jsIteratorGuardThrow','cfgJump'}
    if (operations.intersection(callback_creators) or 'jsCall' in operations) and operations.intersection(guarded_flow): fail('UNSUPPORTED_FEATURE','Rust shared callbacks require distinguishable runtime errors')
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            graph=shared_graph
            source=emit_rust(program,global_manifest=manifest,effect_manifest=effect_manifest,_allow_extra_effects=effect_manifest is not None,_owned_aggregate=owned,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=True,_realm_clock=realm_clock,_shared_error_profile=shared_error_profile,_shared_bigint=shared_bigint);match=re.search(r'\nfn (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','Rust emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Rust runtime mismatch')
            tail=re.sub(r'\b_f([0-9a-f]{32})\b',lambda m:'_f'+m.group(1)+'_'+suffix,tail)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('pub fn run(', 'pub fn '+public+'(')
            if module['name']+'::'+entry['name'] in internal_entries: tail=tail.replace('pub fn '+public+'(', 'fn '+public+'(',1)
            elif guard_lifecycle:
                marker='let heap=project.heap.clone();'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','Rust project lifecycle layout')
                tail=tail.replace(marker,'if project.initialization_state.get()!=0 { return Outcome {result:Err("CONFLICT: project initialization unavailable".into()),events:vec![]} } '+marker,1)
            if module['name']+'::'+entry['name'] not in internal_entries:
                signature=re.search(r'pub fn '+re.escape(public)+r'\((.*?)\) -> Outcome',tail)
                if not signature: fail('INVALID_PROGRAM','Rust public entry signature')
                _,ops=materialize(program);call_args=['_v'+op['id'] for op in ops if op['op']=='input']+['project']+(['effect_artifacts','effect_adapters','effect_permissions'] if effect_manifest is not None else [])
                host_wrappers.append('pub fn '+public+'_host('+signature.group(1)+')->(Outcome,Option<JSHostHandle>) { let outcome='+public+'('+', '.join(call_args)+'); let handle=match &outcome.result { Ok(Value::Dynamic(d)) if _owned_dynamic_collection(&project.heap.borrow(),d) || project.heap.borrow().js_kind(d).is_ok() => Some(js_host_wrap(project,d.clone())), _=>None }; (outcome,handle) }')
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key='String::from_utf8(vec!['+', '.join(str(x) for x in name.encode('utf-8'))+']).unwrap()'
        if kind=='bool': expression='Value::Bool('+('true' if value else 'false')+')'
        elif kind=='bytes': expression='Value::Bytes(Some(Rc::new(vec!['+', '.join(str(x)+'i32' for x in value.units)+'])))'
        elif kind=='unicode': expression='Value::Unicode(Some(Rc::new(vec!['+', '.join(str(x)+'i32' for x in value.points)+'])))'
        elif kind=='f64': expression='Value::F64(0x'+format(value.bits,'016x')+'_u64)'
        elif kind=='bigint': expression='Value::Bigint(num_bigint::BigInt::parse_bytes(b"'+str(value)+'",10).unwrap())'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='Value::Dynamic(Rc::new(Dynamic{tag:String::from_utf8(vec!['+', '.join(str(x) for x in repr(Type(value.type.kind)).encode('utf-8'))+']).unwrap(),value:Value::'+('JSNull' if value.type.kind=='jsnull' else 'JSUndefined')+'}))'
        elif kind=='i32': expression='Value::I32('+('i32::MIN' if value==-(1<<31) else str(value)+'i32')+')'
        elif kind=='i64': expression='Value::I64('+('i64::MIN' if value==-(1<<63) else str(value)+'i64')+')'
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'):
            marker='nil' if value['kind']=='goUnsignedSliceNil' else 'slice'+''.join(';'+x for x in value.get('values',[]));expression='Value::Text(Some(Rc::new("'+marker+'".encode_utf16().collect())))'
        else: fail('UNSUPPORTED_FEATURE','Rust project global initializer')
        values.append('  initial.insert('+key+', '+expression+');')
    def rs(value): return 'String::from_utf8(vec!['+', '.join(str(x) for x in value.encode('utf-8'))+']).unwrap()'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    api=['pub fn object_handle(project:&Project,object:Rc<RefCell<Obj>>)->Result<ObjectHandle,String> { let heap=project.heap.borrow(); if !heap.objects.iter().any(|x| Rc::ptr_eq(x,&object)) { return Err("INVALID_INPUT".into()) } let o=object.borrow(); if heap.owned_roots.contains_key(&o.id) && o.address_dead { return Err("c.UndefinedBehavior".into()) } drop(o); drop(heap); Ok(ObjectHandle{owner:project.heap.clone(),value:object}) }',
      'pub fn object_value(project:&Project,handle:&ObjectHandle)->Result<Value,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) } let heap=project.heap.borrow(); let o=handle.value.borrow(); if heap.owned_roots.contains_key(&o.id) && o.address_dead { return Err("c.UndefinedBehavior".into()) } Ok(Value::Ref(Some(handle.value.clone()))) }',
      'pub fn new_object(project:&Project,kind:&str,fields:std::collections::HashMap<String,Value>)->Result<ObjectHandle,String> {']
    for cid,fields in sorted(classes.items()):
        variants={'bool':'Bool','i32':'I32','i64':'I64','f64':'F64','unicode':'Unicode','ref':'Ref'}
        if any(t.kind not in variants or t.nullable and t.kind!='ref' for t in fields.values()): continue
        api.append('  if kind=='+rs(cid)+' { if fields.len()!='+str(len(fields))+' { return Err("INVALID_INPUT".into()) }')
        for name,t in fields.items():
            if t.kind=='ref':
                allowed=', '.join(rs(child) for child in classes if t.nominal in class_mro[child])
                nullable='Some(Value::Ref(None)) => (), ' if t.nullable else ''
                api.append('    match fields.get(&'+rs(name)+') { '+nullable+'Some(Value::Ref(Some(x))) if project.heap.borrow().objects.iter().any(|o| Rc::ptr_eq(o,x)) && ['+allowed+'].contains(&x.borrow().kind) && !x.borrow().address_dead => (), _ => return Err("INVALID_INPUT".into()) }')
            elif t.kind=='unicode': api.append('    match fields.get(&'+rs(name)+') { Some(Value::Unicode(Some(x))) if x.len()<=1000000 && x.iter().all(|n| *n>=0 && *n<=1114111) => (), _ => return Err("INVALID_INPUT".into()) }')
            else: api.append('    if !matches!(fields.get(&'+rs(name)+'),Some(Value::'+variants[t.kind]+'(_))) { return Err("INVALID_INPUT".into()) }')
        api.append('    let object=project.heap.borrow_mut().allocate(kind.to_string(),fields.into_iter().collect()).map_err(|_| "INVALID_INPUT".to_string())?.ok_or("INVALID_INPUT")?; return Ok(ObjectHandle{owner:project.heap.clone(),value:object}) }')
    api.extend(['  Err("UNSUPPORTED_OBJECT_CLASS".into())','}', 'pub fn object_fields(project:&Project,handle:&ObjectHandle)->Result<std::collections::HashMap<String,Value>,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) } let heap=project.heap.borrow(); let value=handle.value.borrow(); if heap.owned_roots.contains_key(&value.id) && value.address_dead { return Err("c.UndefinedBehavior".into()) } Ok(value.fields.clone()) }'])
    if any(d.get('constraint','').startswith('unsigned-slice:') for d in manifest['globals']):
        api.extend(['pub fn unsigned_slice_read(project:&Project,name:&str,index:usize)->Result<num_bigint::BigInt,String> { let h=project.heap.borrow(); let v=h.globals.get(name).ok_or("INVALID_INPUT")?; let (_,aid,start,end,_)=_slice_spec(&h,name,v).ok_or("INVALID_INPUT")?; let a=h.arrays.iter().find(|a| a.borrow().id==aid).ok_or("INVALID_INPUT")?.borrow(); let length=match v { Value::Ref(Some(o))=>match o.borrow().fields.get("length") { Some(Value::I32(n))=>*n as usize, _=>return Err("INVALID_INPUT".into()) }, _=>return Err("INVALID_INPUT".into()) }; if index>=length || start+index>=end { return Err("INVALID_INPUT".into()) } match &a.values[start+index] { Value::Bigint(x)=>Ok(x.clone()), _=>Err("INVALID_INPUT".into()) } }',
          'pub fn unsigned_slice_write(project:&Project,name:&str,index:usize,value:num_bigint::BigInt)->Result<(),String> { let (array,offset)={ let h=project.heap.borrow(); let v=h.globals.get(name).ok_or("INVALID_INPUT")?; let (_,aid,start,end,_)=_slice_spec(&h,name,v).ok_or("INVALID_INPUT")?; let length=match v { Value::Ref(Some(o))=>match o.borrow().fields.get("length") { Some(Value::I32(n))=>*n as usize, _=>return Err("INVALID_INPUT".into()) }, _=>return Err("INVALID_INPUT".into()) }; if index>=length || start+index>=end { return Err("INVALID_INPUT".into()) } (h.arrays.iter().find(|a| a.borrow().id==aid).ok_or("INVALID_INPUT")?.clone(),start+index) }; project.heap.borrow_mut().array_store(&Some(array),offset as i32,Value::Bigint(value)) }',
          'pub fn unsigned_slice_replace(project:&Project,name:&str,items:&[num_bigint::BigInt],nil:bool)->Result<(),String> { if nil && !items.is_empty() || items.len()>1000000 { return Err("INVALID_INPUT".into()) } let (_,width)=_slice_contract(name).ok_or("INVALID_INPUT")?; if items.iter().any(|x| x<&num_bigint::BigInt::from(0) || x>=&(num_bigint::BigInt::from(1u8)<<width as usize)) { return Err("INVALID_INPUT".into()) } let mut text=if nil { "nil".to_string() } else { "slice".to_string() }; for item in items { text.push_str(";"); text.push_str(&item.to_string()); } let value=Value::Text(Some(Rc::new(text.encode_utf16().collect()))); let result={ let mut h=project.heap.borrow_mut(); _slice_initial(&mut h,name,&value)? }; _global_write(&project.heap,name.to_string(),result) }'])
    kinds=('bool','i32','i64','f64','unicode')
    dynamic_cases=', '.join('x if x=='+rs(repr(Type(k)))+' => _project_value('+rs(k)+'.as_str(),&d.value)' for k in kinds)
    api.append('fn _project_value(kind:&str,value:&Value)->bool { match (kind,value) { ("bool",Value::Bool(_)) | ("i32",Value::I32(_)) | ("i64",Value::I64(_)) | ("f64",Value::F64(_)) => true, ("unicode",Value::Unicode(Some(x))) => x.len()<=1000000 && x.iter().all(|n| *n>=0 && *n<=1114111), ("dynamic",Value::Dynamic(d)) => match d.tag.as_str() { '+dynamic_cases+', _=>false }, _=>false } }')
    dynamic_kind_cases=', '.join('x if x=='+rs(k)+' => '+rs(repr(Type(k))) for k in kinds)
    api.append('pub fn dynamic_value(kind:&str,value:Value)->Result<Value,String> { if !_project_value(kind,&value) { return Err("INVALID_INPUT".into()) } let tag=match kind { '+dynamic_kind_cases+', _=>return Err("INVALID_INPUT".into()) }; Ok(Value::Dynamic(Rc::new(Dynamic{tag,value}))) }')
    api.extend([
      'pub struct JSHostHandle { owner:std::rc::Weak<RefCell<Heap>>, value:Rc<Dynamic> }',
      'fn js_host_wrap(project:&Project,value:Rc<Dynamic>)->JSHostHandle { JSHostHandle { owner:Rc::downgrade(&project.heap),value } }',
      'fn js_host_resolve(project:&Project,handle:&JSHostHandle)->Result<Rc<Dynamic>,String> { let owner=handle.owner.upgrade().ok_or("INVALID_INPUT")?; if !Rc::ptr_eq(&owner,&project.heap) { return Err("INVALID_INPUT".into()) } if _dynamic_collection_spec(&handle.value.tag).is_some() { if !_owned_dynamic_collection(&owner.borrow(),&handle.value) { return Err("INVALID_INPUT".into()) } } else { owner.borrow().js_kind(&handle.value)?; } Ok(handle.value.clone()) }',
      'fn js_host_object(project:&Project,handle:&JSHostHandle)->Result<usize,String> { let value=js_host_resolve(project,handle)?; match &value.value { Value::JSObject(id)=>Ok(*id), _=>Err("INVALID_INPUT".into()) } }',
      'pub fn new_js_symbol(project:&Project,description:Option<Vec<u16>>)->Result<JSHostHandle,String> { let value=match description { Some(v) if v.len()<=1000000=>Rc::new(Dynamic{tag:'+rs(repr(Type('text')))+',value:Value::Text(Some(Rc::new(v)))}), None=>Rc::new(Dynamic{tag:'+rs(repr(Type('jsundefined')))+',value:Value::JSUndefined}), _=>return Err("INVALID_INPUT".into()) }; let result=project.heap.borrow_mut().js_symbol_new(&value)?; Ok(js_host_wrap(project,result)) }',
      'pub fn js_iterator_symbol(project:&Project)->Result<JSHostHandle,String> { let result=project.heap.borrow_mut().js_symbol_iterator()?; Ok(js_host_wrap(project,result)) }',
      'pub fn configure_js_global_this(project:&Project,handle:&JSHostHandle)->Result<(),String> { let value=js_host_resolve(project,handle)?; let mut h=project.heap.borrow_mut(); if h.js_realm_used || h.js_global_this.is_some() { return Err("CONFLICT: JavaScript realm already used or configured".into()) } if h.js_kind(&value)?!="jsobject" { return Err("INVALID_INPUT".into()) } h.js_global_this=Some(value); Ok(()) }',
      'pub fn bootstrap_js_global_this(project:&Project)->Result<JSHostHandle,String> { { let h=project.heap.borrow(); if h.js_realm_used || h.js_global_this.is_some() { return Err("CONFLICT: JavaScript realm already used or configured".into()) } } let d=new_js_object(project)?; let id=js_host_object(project,&d)?; let key=Some(Rc::new("globalThis".encode_utf16().collect::<Vec<u16>>())); project.heap.borrow_mut().js_object_define_data_descriptor(id,&key,d.value.clone(),true,false,true)?; let key=Some(Rc::new("undefined".encode_utf16().collect::<Vec<u16>>())); project.heap.borrow_mut().js_object_define_data_descriptor(id,&key,Rc::new(Dynamic{tag:'+rs(repr(Type('jsundefined')))+',value:Value::JSUndefined}),false,false,false)?; for (name,bits) in [("NaN",0x7ff8000000000000u64),("Infinity",0x7ff0000000000000u64)] { let k=Some(Rc::new(name.encode_utf16().collect::<Vec<u16>>())); project.heap.borrow_mut().js_object_define_data_descriptor(id,&k,Rc::new(Dynamic{tag:'+rs(repr(Type('f64')))+',value:Value::F64(bits)}),false,false,false)?; } for name in ["Object","Symbol"] { let k=Some(Rc::new(name.encode_utf16().collect::<Vec<u16>>())); let value=project.heap.borrow_mut().js_intrinsic_callable(name)?; project.heap.borrow_mut().js_object_define_data_descriptor(id,&k,value,true,false,true)?; } let reflect=new_js_object(project)?; let ro=js_host_object(project,&reflect)?; for name in ["apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"] { let k=Some(Rc::new(name.encode_utf16().collect::<Vec<u16>>())); let v=project.heap.borrow_mut().js_intrinsic_callable(&format!("Reflect.{}",name))?; project.heap.borrow_mut().js_object_define_data_descriptor(ro,&k,v,true,false,true)?; } let sym=project.heap.borrow_mut().js_symbol_well_known("toStringTag")?; project.heap.borrow_mut().js_object_update_property_data_descriptor(ro,&sym,Rc::new(Dynamic{tag:'+rs(repr(Type('text')))+',value:Value::Text(Some(Rc::new("Reflect".encode_utf16().collect())))}),true,Some(false),Some(false),Some(true))?; let rk=Some(Rc::new("Reflect".encode_utf16().collect::<Vec<u16>>())); project.heap.borrow_mut().js_object_define_data_descriptor(id,&rk,reflect.value.clone(),true,false,true)?; configure_js_global_this(project,&d)?; Ok(d) }',
      *(['pub fn revoke_js_clock(project:&Project) { project.heap.borrow_mut().js_clock=None; }'] if realm_clock else []),
      *(['pub fn revoke_js_timezone(project:&Project) { { let mut h=project.heap.borrow_mut();h.js_timezone=None;h.js_timezone_to_local=None;h.js_timezone_name=None; } }','pub fn configure_js_timezone(project:&Project,artifact:&[u8],digest:&str,permission:&str,permissions:&std::collections::HashSet<String>,adapter:Rc<dyn Fn(i64)->Result<i64,String>>)->Result<(),String> { { let h=project.heap.borrow();if h.js_realm_used || h.js_timezone.is_some() { return Err("CONFLICT: JavaScript timezone already used or configured".into()) } } if permission.is_empty() || permission.len()>4096 || !permissions.contains(permission) || digest.len()!=64 || !digest.bytes().all(|c| c.is_ascii_digit() || (97..=102).contains(&c)) || format!("{:x}",sha2::Sha256::digest(artifact))!=digest { return Err("INVALID_TIMEZONE_BINDING".into()) } project.heap.borrow_mut().js_timezone=Some(adapter);Ok(()) }','pub fn configure_js_utc_to_local(project:&Project,artifact:&[u8],digest:&str,permission:&str,permissions:&std::collections::HashSet<String>,adapter:Rc<dyn Fn(i64)->Result<i64,String>>)->Result<(),String> { { let h=project.heap.borrow();if h.js_realm_used || h.js_timezone_to_local.is_some() { return Err("CONFLICT: JavaScript timezone already used or configured".into()) } } if permission.is_empty() || permission.len()>4096 || !permissions.contains(permission) || digest.len()!=64 || !digest.bytes().all(|c| c.is_ascii_digit() || (97..=102).contains(&c)) || format!("{:x}",sha2::Sha256::digest(artifact))!=digest { return Err("INVALID_TIMEZONE_BINDING".into()) } project.heap.borrow_mut().js_timezone_to_local=Some(adapter);Ok(()) }','pub fn configure_js_timezone_name(project:&Project,artifact:&[u8],digest:&str,permission:&str,permissions:&std::collections::HashSet<String>,adapter:Rc<dyn Fn(i64)->Result<Vec<u16>,String>>)->Result<(),String> { { let h=project.heap.borrow();if h.js_realm_used || h.js_timezone_name.is_some() { return Err("CONFLICT: JavaScript timezone already used or configured".into()) } } if permission.is_empty() || permission.len()>4096 || !permissions.contains(permission) || digest.len()!=64 || !digest.bytes().all(|c| c.is_ascii_digit() || (97..=102).contains(&c)) || format!("{:x}",sha2::Sha256::digest(artifact))!=digest { return Err("INVALID_TIMEZONE_BINDING".into()) } project.heap.borrow_mut().js_timezone_name=Some(adapter);Ok(()) }'] if realm_clock else []),
      *(['pub fn configure_js_clock(project:&Project,artifact:&[u8],digest:&str,permission:&str,permissions:&std::collections::HashSet<String>,adapter:Rc<dyn Fn()->Result<i64,String>>)->Result<(),String> { { let h=project.heap.borrow();if h.js_realm_used || h.js_clock.is_some() { return Err("CONFLICT: JavaScript clock already used or configured".into()) } } if permission.is_empty() || permission.len()>4096 || !permissions.contains(permission) || digest.len()!=64 || !digest.bytes().all(|c| c.is_ascii_digit() || (97..=102).contains(&c)) || format!("{:x}",sha2::Sha256::digest(artifact))!=digest { return Err("INVALID_CLOCK_BINDING".into()) } project.heap.borrow_mut().js_clock=Some(adapter); Ok(()) }'] if realm_clock else []),
      'pub fn bootstrap_js_global_this_with_date(project:&Project)->Result<JSHostHandle,String> { let global=bootstrap_js_global_this(project)?;let id=js_host_object(project,&global)?;let value=_js_date_constructor(&project.heap)?;let key=Some(Rc::new("Date".encode_utf16().collect::<Vec<u16>>()));project.heap.borrow_mut().js_object_define_data_descriptor(id,&key,value,true,false,true)?;Ok(global) }',
      'pub fn new_js_object(project:&Project)->Result<JSHostHandle,String> { let mut h=project.heap.borrow_mut(); let obj=h.js_object_new()?; let proto=h.js_object_default_prototype()?; let parent=Rc::new(Dynamic{tag:'+rs(repr(Type('jsobject')))+',value:Value::JSObject(proto)}); h.js_set_prototype(obj,&parent)?; drop(h); Ok(js_host_wrap(project,Rc::new(Dynamic{tag:'+rs(repr(Type('jsobject')))+',value:Value::JSObject(obj)}))) }',
      'pub fn js_bool(project:&Project,value:bool)->JSHostHandle { js_host_wrap(project,Rc::new(Dynamic{tag:'+rs(repr(Type('bool')))+',value:Value::Bool(value)})) }',
      'pub fn js_text(project:&Project,value:Vec<u16>)->Result<JSHostHandle,String> { if value.len()>1000000 { return Err("INVALID_INPUT".into()) } Ok(js_host_wrap(project,Rc::new(Dynamic{tag:'+rs(repr(Type('text')))+',value:Value::Text(Some(Rc::new(value)))}))) }',
      'pub fn js_get_property(project:&Project,object:&JSHostHandle,key:&JSHostHandle)->Result<JSHostHandle,String> { let obj=js_host_object(project,object)?; let key=js_host_resolve(project,key)?; let value=_js_object_get_property(&project.heap,obj,&key)?; Ok(js_host_wrap(project,value)) }',
      'pub fn js_has_property(project:&Project,object:&JSHostHandle,key:&JSHostHandle,own:bool)->Result<bool,String> { let obj=js_host_object(project,object)?; let key=js_host_resolve(project,key)?; let value=project.heap.borrow_mut().js_object_has_property(obj,&key,own)?; Ok(value) }',
      'pub fn js_set_property(project:&Project,object:&JSHostHandle,key:&JSHostHandle,value:&JSHostHandle,define:bool)->Result<(),String> { let obj=js_host_object(project,object)?; let key=js_host_resolve(project,key)?; let value=js_host_resolve(project,value)?; _js_object_set_property(&project.heap,obj,&key,value,define) }',
      'pub fn js_delete_property(project:&Project,object:&JSHostHandle,key:&JSHostHandle)->Result<bool,String> { let obj=js_host_object(project,object)?; let key=js_host_resolve(project,key)?; let result=project.heap.borrow_mut().js_object_delete_property(obj,&key)?; Ok(result) }',
      'pub fn js_read_bool(project:&Project,value:&JSHostHandle)->Result<bool,String> { let d=js_host_resolve(project,value)?; match &d.value { Value::Bool(x)=>Ok(*x), _=>Err("INVALID_INPUT".into()) } }',
      'pub fn js_write_global(project:&Project,name:&str,value:&JSHostHandle)->Result<(),String> { let d=js_host_resolve(project,value)?; project.heap.borrow().js_kind(&d)?; _global_write(&project.heap,name.to_string(),Value::Dynamic(d)) }',
      'pub fn js_read_global(project:&Project,name:&str)->Result<JSHostHandle,String> { let value=_global_read(&project.heap,name.to_string())?; if let Value::Dynamic(d)=value { project.heap.borrow().js_kind(&d)?; Ok(js_host_wrap(project,d)) } else { Err("INVALID_INPUT".into()) } }'])
    api.append('pub fn dynamic_write_global(project:&Project,name:&str,value:&JSHostHandle)->Result<(),String> { let d=js_host_resolve(project,value)?; _global_write(&project.heap,name.to_string(),Value::Dynamic(d)) }')
    api.append('pub fn dynamic_read_global(project:&Project,name:&str)->Result<JSHostHandle,String> { let value=_global_read(&project.heap,name.to_string())?; if let Value::Dynamic(d)=value { if !_owned_dynamic_collection(&project.heap.borrow(),&d) && project.heap.borrow().js_kind(&d).is_err() { return Err("INVALID_INPUT".into()) } Ok(js_host_wrap(project,d)) } else { Err("INVALID_INPUT".into()) } }')
    api.append('fn _owned_value(project:&Project,kind:&str,value:&Value)->bool {')
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]]
        api.append('  if kind=='+rs(repr(Type('ref',cid)))+' { if let Value::Ref(Some(o))=value { return project.heap.borrow().objects.iter().any(|x| Rc::ptr_eq(x,o)) && ['+', '.join(rs(child) for child in allowed)+'].contains(&o.borrow().kind) } return false }')
    api.append('  if kind=="dynamic" { if let Value::Dynamic(d)=value {')
    api.append('    if _dynamic_collection_spec(&d.tag).is_some() { return _owned_dynamic_collection(&project.heap.borrow(),d) }')
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]]
        for nullable in (False,True):
            api.append('  if d.tag=='+rs(repr(Type('ref',cid,nullable)))+' { if let Value::Ref(Some(o))=&d.value { return project.heap.borrow().objects.iter().any(|x| Rc::ptr_eq(x,o)) && ['+', '.join(rs(child) for child in allowed)+'].contains(&o.borrow().kind) } return false }')
    api.extend(['  } } _project_value(kind,value) }','pub fn dynamic_object(project:&Project,handle:&ObjectHandle,nominal:&str)->Result<Value,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) }'])
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]]
        api.append('  if nominal=='+rs(cid)+' && ['+', '.join(rs(child) for child in allowed)+'].contains(&handle.value.borrow().kind) { return Ok(Value::Dynamic(Rc::new(Dynamic{tag:'+rs(repr(Type('ref',cid)))+',value:Value::Ref(Some(handle.value.clone()))}))) }')
    api.extend(['  Err("INVALID_INPUT".into())','}'])
    api.append('pub fn reference_kind(nominal:&str)->Result<String,String> {')
    for cid in sorted(classes): api.append('  if nominal=='+rs(cid)+' { return Ok('+rs(repr(Type('ref',cid)))+') }')
    api.extend(['  Err("INVALID_INPUT".into())','}', 'pub fn reference_value(project:&Project,handle:&ObjectHandle,nominal:&str)->Result<Value,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) } let kind=reference_kind(nominal)?; let value=Value::Ref(Some(handle.value.clone())); if !_owned_value(project,&kind,&value) { return Err("INVALID_INPUT".into()) } Ok(value) }'])
    api.append('fn _list_kind(kind:&str)->Result<String,String> {')
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','f64','dynamic') or length!=Type('i32'): continue
        api.append('  if kind=='+rs(cid)+' { return Ok('+rs(data.element.kind)+') }')
    api.extend(['  Err("UNSUPPORTED_LIST_CLASS".into())','}',
      'pub fn new_list(project:&Project,kind:&str,items:Vec<Value>)->Result<ObjectHandle,String> { let element=_list_kind(kind)?; if items.iter().any(|v| !_owned_value(project,&element,v)) { return Err("INVALID_INPUT".into()) } { let h=project.heap.borrow(); if h.sequence+2>10000 || h.elements+items.len()>1000000 || h.events.len()+items.len()+2>100000 { return Err("RESOURCE_LIMIT".into()) } } let data=project.heap.borrow_mut().array_new(element,items.len() as i32).map_err(|_| "INVALID_INPUT".to_string())?; for (i,v) in items.into_iter().enumerate() { project.heap.borrow_mut().array_store(&data,i as i32,v).map_err(|_| "INVALID_INPUT".to_string())?; } let length=data.as_ref().ok_or("INVALID_INPUT")?.borrow().values.len() as i32; let object=project.heap.borrow_mut().allocate(kind.to_string(),vec![("data".into(),Value::Array(data)),("length".into(),Value::I32(length))]).map_err(|_| "INVALID_INPUT".to_string())?.ok_or("INVALID_INPUT")?; Ok(ObjectHandle{owner:project.heap.clone(),value:object}) }',
      'pub fn list_items(project:&Project,handle:&ObjectHandle)->Result<Vec<Value>,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) } let object=handle.value.borrow(); let _=_list_kind(&object.kind)?; match (object.fields.get("data"),object.fields.get("length")) { (Some(Value::Array(Some(a))),Some(Value::I32(n))) if *n>=0 && *n as usize==a.borrow().values.len() => Ok(a.borrow().values.clone()), _=>Err("INVALID_INPUT".into()) } }'])
    api.extend(['pub fn dictionary_handle(project:&Project,dictionary:Rc<RefCell<Dict>>)->Result<DictionaryHandle,String> { if !project.heap.borrow().dictionaries.iter().any(|x| Rc::ptr_eq(x,&dictionary)) { return Err("INVALID_INPUT".into()) } Ok(DictionaryHandle{owner:project.heap.clone(),value:dictionary}) }',
      'pub fn new_dictionary(project:&Project,kind:&str,entries:Vec<(Vec<i32>,Value)>)->Result<DictionaryHandle,String> { if !["bool","i32","i64","f64","unicode","dynamic"].contains(&kind) && !['+', '.join(rs(repr(Type('ref',cid))) for cid in classes)+'].contains(&kind.to_string()) { return Err("UNSUPPORTED_DICTIONARY_KIND".into()) } let mut units=0usize; for (key,value) in &entries { if key.len()>1000000 || key.iter().any(|n| *n<0 || *n>1114111) || !_owned_value(project,kind,value) { return Err("INVALID_INPUT".into()) } units=units.checked_add(key.len()).ok_or("RESOURCE_LIMIT")?; } { let h=project.heap.borrow(); if h.sequence+1>10000 || h.elements+entries.len()>1000000 || h.key_units+units>1000000 || h.events.len()+entries.len()+1>100000 { return Err("RESOURCE_LIMIT".into()) } } let dictionary=project.heap.borrow_mut().dict_new(kind.to_string()).map_err(|_| "INVALID_INPUT".to_string())?; for (key,value) in entries { project.heap.borrow_mut().dict_set(&dictionary,&Some(Rc::new(key)),value).map_err(|_| "INVALID_INPUT".to_string())?; } Ok(DictionaryHandle{owner:project.heap.clone(),value:dictionary.ok_or("INVALID_INPUT")?}) }',
      'pub fn dictionary_items(project:&Project,handle:&DictionaryHandle)->Result<Vec<(Vec<i32>,Value)>,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) } let d=handle.value.borrow(); Ok(d.order.iter().map(|key| (key.clone(),d.values[key].clone())).collect()) }'])
    for container,element_kinds,handle in (('array',('bool','i32','i64','f64','dynamic'),'ArrayHandle'),('dict',('bool','i32','i64','f64','unicode','dynamic'),'DictionaryHandle')):
        label='array' if container=='array' else 'dictionary';variant='Array' if container=='array' else 'Dict'
        cases=' '.join('if kind=='+rs(kind)+'.as_str() { tag=Some(if nullable { '+rs(repr(Type(container,nullable=True,element=Type(kind))))+' } else { '+rs(repr(Type(container,element=Type(kind))))+' }); }' for kind in element_kinds)
        api.append('pub fn dynamic_'+label+'(project:&Project,handle:Option<&'+handle+'>,kind:&str,nullable:bool)->Result<JSHostHandle,String> { if handle.is_none() && !nullable { return Err("INVALID_INPUT".into()) } if let Some(h)=handle { if !Rc::ptr_eq(&h.owner,&project.heap) || h.value.borrow().kind!=kind { return Err("INVALID_INPUT".into()) } } let mut tag=None; '+cases+' let d=Rc::new(Dynamic{tag:tag.ok_or("INVALID_INPUT")?,value:Value::'+variant+'(handle.map(|h|h.value.clone()))}); if !_owned_dynamic_collection(&project.heap.borrow(),&d) { return Err("INVALID_INPUT".into()) } Ok(js_host_wrap(project,d)) }')
        api.append('pub fn dynamic_'+label+'_handle(project:&Project,handle:&JSHostHandle,kind:&str)->Result<Option<'+handle+'>,String> { let d=js_host_resolve(project,handle)?; let spec=_dynamic_collection_spec(&d.tag).ok_or("INVALID_INPUT")?; if spec.0!="'+container+'" || spec.1!=kind { return Err("INVALID_INPUT".into()) } if let Value::'+variant+'(v)=&d.value { return Ok(v.as_ref().map(|x|'+handle+'{owner:project.heap.clone(),value:x.clone()})) } Err("INVALID_INPUT".into()) }')
    api.append('pub fn dynamic_collection_value(project:&Project,handle:&JSHostHandle)->Result<Value,String> { let d=js_host_resolve(project,handle)?; if !_owned_dynamic_collection(&project.heap.borrow(),&d) { return Err("INVALID_INPUT".into()) } Ok(Value::Dynamic(d)) }')
    api.extend(['pub fn array_handle(project:&Project,array:Rc<RefCell<Arr>>)->Result<ArrayHandle,String> { if !project.heap.borrow().arrays.iter().any(|x| Rc::ptr_eq(x,&array)) { return Err("INVALID_INPUT".into()) } Ok(ArrayHandle{owner:project.heap.clone(),value:array}) }',
      'pub fn new_array(project:&Project,kind:&str,items:Vec<Value>)->Result<ArrayHandle,String> { if !["bool","i32","i64","f64","dynamic"].contains(&kind) || items.iter().any(|v| !_owned_value(project,kind,v)) { return Err("INVALID_INPUT".into()) } { let h=project.heap.borrow(); if h.sequence+1>10000 || h.elements+items.len()>1000000 || h.events.len()+items.len()+1>100000 { return Err("RESOURCE_LIMIT".into()) } } let array=project.heap.borrow_mut().array_new(kind.to_string(),items.len() as i32).map_err(|_| "INVALID_INPUT".to_string())?; for (i,v) in items.into_iter().enumerate() { project.heap.borrow_mut().array_store(&array,i as i32,v).map_err(|_| "INVALID_INPUT".to_string())?; } Ok(ArrayHandle{owner:project.heap.clone(),value:array.ok_or("INVALID_INPUT")?}) }',
      'pub fn array_items(project:&Project,handle:&ArrayHandle)->Result<Vec<Value>,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) } let values=handle.value.borrow().values.clone(); Ok(values) }'])
    api.extend(['fn owned_address(project:&Project,handle:&AddressHandle,kind:&str)->Result<Rc<Addr>,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) || !project.heap.borrow().address_is(&handle.value,kind) { return Err("INVALID_INPUT".into()) }; Ok(handle.value.clone()) }',
      'pub fn address_handle(project:&Project,address:Rc<Addr>,kind:&str)->Result<AddressHandle,String> { if !project.heap.borrow().address_is(&address,kind) { return Err("INVALID_INPUT".into()) }; Ok(AddressHandle{owner:project.heap.clone(),value:address}) }',
      'pub fn array_address(project:&Project,handle:&ArrayHandle,kind:&str,offset:i64)->Result<AddressHandle,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) || !["bool","i32","i64","f64"].contains(&kind) || handle.value.borrow().kind!=kind { return Err("INVALID_INPUT".into()) }; let a=project.heap.borrow_mut().address_array(&Some(handle.value.clone()),offset)?.ok_or("INVALID_INPUT")?; Ok(AddressHandle{owner:project.heap.clone(),value:a}) }',
      'pub fn field_address(project:&Project,handle:&ObjectHandle,field:&str)->Result<AddressHandle,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) }; let a=project.heap.borrow_mut().address_field(&Some(handle.value.clone()),field.to_string())?.ok_or("INVALID_INPUT")?; Ok(AddressHandle{owner:project.heap.clone(),value:a}) }',
      'pub fn address_read(project:&Project,handle:&AddressHandle,kind:&str)->Result<Value,String> { let a=owned_address(project,handle,kind)?; let value=project.heap.borrow_mut().address_load(&Some(a))?; if !_owned_value(project,kind,&value) { return Err("INVALID_INPUT".into()) }; Ok(value) }',
      'pub fn address_write(project:&Project,handle:&AddressHandle,kind:&str,value:Value)->Result<(),String> { let a=owned_address(project,handle,kind)?; if !_owned_value(project,kind,&value) { return Err("INVALID_INPUT".into()) }; project.heap.borrow_mut().address_store(&Some(a),value) }',
      'pub fn address_advance(project:&Project,handle:&AddressHandle,kind:&str,delta:i64)->Result<AddressHandle,String> { let a=owned_address(project,handle,kind)?; let next=project.heap.borrow_mut().address_add(&Some(a),delta)?.ok_or("INVALID_INPUT")?; Ok(AddressHandle{owner:project.heap.clone(),value:next}) }',
      'pub fn invalidate_address(project:&Project,handle:&AddressHandle,kind:&str)->Result<(),String> { let a=owned_address(project,handle,kind)?; let mut heap=project.heap.borrow_mut(); heap.address_check(&Some(a.clone()))?; match &a.base { AddrBase::Array(x)=>heap.address_invalidate_array(&Some(x.clone())), AddrBase::Field(x,_)=>heap.address_invalidate_object(&Some(x.clone())) } }'])
    startup=[]
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        bindings=',effect_artifacts.clone(),effect_adapters.clone(),effect_permissions.clone()' if effect_manifest is not None else ''
        startup.append('  '+call+'(&p'+bindings+').result?;')
    if startup: prefix=prefix.replace('pub fn new_project(', 'fn new_project(',1)
    # A project has one error ABI, including its host helpers and initializer.
    # Keep structured exception objects intact rather than flattening them to text.
    error_type='PError' if 'pub enum PError' in prefix else 'String'
    if error_type=='PError':
        api=_structured_rust_errors(api)
    init='\npub fn new_initialized_project()->Result<Project,'+error_type+'> { new_initialized_project_with_realm(None) }\npub fn new_initialized_project_with_realm(setup:Option<&dyn Fn(&Project)->Result<(),String>>)->Result<Project,'+error_type+'> { let mut initial=std::collections::HashMap::new();\n'+'\n'.join(values)+'\n  let p=new_project(initial)?; if let Some(f)=setup { f(&p)?; }\n'+'\n'.join(startup)+'\n  Ok(p)\n}\n'
    if effect_manifest is not None and startup:
        result_type='PError' if error_type=='PError' else 'String'
        bindings='effect_artifacts:std::collections::HashMap<String,Vec<u8>>,effect_adapters:std::collections::HashMap<String,Rc<dyn Fn(Vec<Value>)->Result<Value,'+result_type+'>>>,effect_permissions:std::collections::HashSet<String>'
        init='\npub fn new_initialized_project_with_effects('+bindings+',setup:Option<&dyn Fn(&Project)->Result<(),String>>)->Result<Project,'+result_type+'> { _bind_effects(effect_artifacts.clone(),effect_adapters.clone(),effect_permissions.clone())?; let mut initial=std::collections::HashMap::new();\n'+'\n'.join(values)+'\n  let p=new_project(initial)?; if let Some(f)=setup { f(&p)?; }\n'+'\n'.join(startup)+'\n  Ok(p)\n}\n'
    if guard_lifecycle:
        init='\nstruct _ProjectInitGuard<\'a>(&\'a std::cell::Cell<u8>); impl Drop for _ProjectInitGuard<\'_> { fn drop(&mut self) { if self.0.get()==1 { self.0.set(2) } } }\n'+init
        init=init.replace('let p=new_project(initial)?; if let Some(f)=setup { f(&p)?; }','let p=new_project(initial)?; p.initialization_state.set(1); let guard=_ProjectInitGuard(&p.initialization_state); if let Some(f)=setup { f(&p)?; }',1).replace('  Ok(p)\n}','  p.initialization_state.set(0); drop(guard); Ok(p)\n}',1)
    result={'source':prefix+'\n'.join(parts)+'\n'.join(api)+'\n'+'\n'.join(host_wrappers)+init,'public':{k:v for k,v in names.items() if k not in internal_entries},'publicDynamic':{k:v+'_host' for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if effect_manifest is not None: result['effectManifest']=effect_manifest
    return result
