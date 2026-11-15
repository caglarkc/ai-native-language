"""Experimental Rust multi-entry source with one shared project heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_rust_v02 import emit_rust
from .schema_v02 import materialize


def emit_rust_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_rust(entry['program'],global_manifest=manifest);match=re.search(r'\nfn (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','Rust emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Rust runtime mismatch')
            ids=set(re.findall(r'fn (_f[0-9a-f]{32})\(',tail))
            if ids & function_ids: fail('CONFLICT','function identity collision')
            function_ids.update(ids);tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('pub fn run(', 'pub fn '+public+'(')
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key='String::from_utf8(vec!['+', '.join(str(x) for x in name.encode('utf-8'))+']).unwrap()'
        if kind=='bool': expression='Value::Bool('+('true' if value else 'false')+')'
        elif kind=='bytes': expression='Value::Bytes(Some(Rc::new(vec!['+', '.join(str(x)+'i32' for x in value.units)+'])))'
        elif kind=='unicode': expression='Value::Unicode(Some(Rc::new(vec!['+', '.join(str(x)+'i32' for x in value.points)+'])))'
        elif kind=='f64': expression='Value::F64(0x'+format(value.bits,'016x')+'_u64)'
        elif kind=='bigint': expression='Value::Bigint(num_bigint::BigInt::parse_bytes(b"'+str(value)+'",10).unwrap())'
        elif kind=='i32': expression='Value::I32('+('i32::MIN' if value==-(1<<31) else str(value)+'i32')+')'
        elif kind=='i64': expression='Value::I64('+('i64::MIN' if value==-(1<<63) else str(value)+'i64')+')'
        else: fail('UNSUPPORTED_FEATURE','Rust project global initializer')
        values.append('  initial.insert('+key+', '+expression+');')
    def rs(value): return 'String::from_utf8(vec!['+', '.join(str(x) for x in value.encode('utf-8'))+']).unwrap()'
    classes={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own)
    api=['pub fn object_handle(project:&Project,object:Rc<RefCell<Obj>>)->Result<ObjectHandle,String> { if !project.heap.borrow().objects.iter().any(|x| Rc::ptr_eq(x,&object)) { return Err("INVALID_INPUT".into()) } Ok(ObjectHandle{owner:project.heap.clone(),value:object}) }',
      'pub fn new_object(project:&Project,kind:&str,fields:std::collections::HashMap<String,Value>)->Result<ObjectHandle,String> {']
    for cid,fields in sorted(classes.items()):
        variants={'bool':'Bool','i32':'I32','i64':'I64','f64':'F64','unicode':'Unicode'}
        if any(t.kind not in variants or t.nullable for t in fields.values()): continue
        api.append('  if kind=='+rs(cid)+' { if fields.len()!='+str(len(fields))+' { return Err("INVALID_INPUT".into()) }')
        for name,t in fields.items():
            if t.kind=='unicode': api.append('    match fields.get(&'+rs(name)+') { Some(Value::Unicode(Some(x))) if x.len()<=1000000 && x.iter().all(|n| *n>=0 && *n<=1114111) => (), _ => return Err("INVALID_INPUT".into()) }')
            else: api.append('    if !matches!(fields.get(&'+rs(name)+'),Some(Value::'+variants[t.kind]+'(_))) { return Err("INVALID_INPUT".into()) }')
        api.append('    let object=project.heap.borrow_mut().allocate(kind.to_string(),fields.into_iter().collect()).map_err(|_| "INVALID_INPUT".to_string())?.ok_or("INVALID_INPUT")?; return Ok(ObjectHandle{owner:project.heap.clone(),value:object}) }')
    api.extend(['  Err("UNSUPPORTED_OBJECT_CLASS".into())','}', 'pub fn object_fields(project:&Project,handle:&ObjectHandle)->Result<std::collections::HashMap<String,Value>,String> { if !Rc::ptr_eq(&project.heap,&handle.owner) { return Err("INVALID_INPUT".into()) } let fields=handle.value.borrow().fields.clone(); Ok(fields) }'])
    init='\npub fn new_initialized_project()->Result<Project,String> { let mut initial=std::collections::HashMap::new();\n'+'\n'.join(values)+'\n  new_project(initial)\n}\n'
    return {'source':prefix+'\n'.join(parts)+'\n'.join(api)+init,'public':names,'status':'unverified'}
