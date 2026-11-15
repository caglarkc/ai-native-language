"""Experimental Rust multi-entry source with one shared project heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_rust_v02 import emit_rust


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
    init='\npub fn new_initialized_project()->Result<Project,String> { let mut initial=std::collections::HashMap::new();\n'+'\n'.join(values)+'\n  new_project(initial)\n}\n'
    return {'source':prefix+'\n'.join(parts)+init,'public':names,'status':'unverified'}
