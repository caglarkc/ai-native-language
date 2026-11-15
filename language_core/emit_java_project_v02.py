"""Experimental single-class Java multi-entry emitter with one project heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_java_v02 import emit_java
from .schema_v02 import materialize


def emit_java_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_java(entry['program'],global_manifest=manifest)
            match=re.search(r'\n  private static [^\n]* (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match or not source.endswith('}\n'): fail('INVALID_PROGRAM','Java emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:-2]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Java runtime mismatch')
            ids=set(re.findall(r' (_f[0-9a-f]{32})\(',tail))
            if function_ids & ids: fail('CONFLICT','function identity collision')
            function_ids.update(ids)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('public static Result run(', 'public static Result '+public+'(')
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
        elif kind=='i32': expression='Integer.MIN_VALUE' if value==-(1<<31) else str(value)
        elif kind=='i64': expression='Long.MIN_VALUE' if value==-(1<<63) else str(value)+'L'
        else: fail('UNSUPPORTED_FEATURE','Java project global initializer')
        values.append('    initial.put('+key+', '+expression+');')
    def java_string(value):
        raw=value.encode('utf-16-le','surrogatepass')
        return 'new String(new char[]{'+', '.join('(char)'+str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'})'
    classes={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own)
    api=['  public static ObjectHandle newObject(Project p,String type,java.util.Map<String,Object> fields) {', '    if(p==null || fields==null) throw new IllegalArgumentException("invalid object contract");']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode') or t.nullable for t in fields.values()): continue
        keys=', '.join(java_string(name) for name in fields)
        checks=', '.join('_dictionaryValue('+java_string(t.kind)+',fields.get('+java_string(name)+'))' for name,t in fields.items())
        api.append('    if(type.equals('+java_string(cid)+')) { if(fields.size()!='+str(len(fields))+' || !fields.keySet().equals(java.util.Set.of('+keys+'))) throw new IllegalArgumentException("invalid object fields"); return new ObjectHandle(p.heap,p.heap.allocate(type,new String[]{'+keys+'},new Object[]{'+checks+'})); }')
    api.extend(['    throw new IllegalArgumentException("unsupported object class");','  }', '  public static java.util.Map<String,Object> objectFields(Project p,ObjectHandle h) { if(p==null || h==null || h.heap!=p.heap) throw new IllegalArgumentException("invalid object handle"); java.util.Map<String,Object> out=new java.util.HashMap<>(); for(var e:h.value.fields.entrySet()) { Object v=e.getValue(); if(v instanceof int[] a) v=a.clone(); out.put(e.getKey(),v); } return java.util.Collections.unmodifiableMap(out); }'])
    init='  public static Project newInitializedProject() { java.util.Map<String,Object> initial=new java.util.HashMap<>();\n'+'\n'.join(values)+'\n    return newProject(initial);\n  }\n'
    return {'source':prefix+'\n'.join(parts)+'\n'.join(api)+'\n'+init+'}\n','public':names,'status':'unverified'}
