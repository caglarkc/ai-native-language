"""Experimental Kotlin multi-entry source with one shared project heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_kotlin_v02 import emit_kotlin
from .schema_v02 import materialize
from .values_v02 import Type


def emit_kotlin_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_kotlin(entry['program'],global_manifest=manifest);match=re.search(r'\n  private fun (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match or not source.endswith('}\n'): fail('INVALID_PROGRAM','Kotlin emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:-2]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Kotlin runtime mismatch')
            ids=set(re.findall(r'fun (_f[0-9a-f]{32})\(',tail))
            if ids & function_ids: fail('CONFLICT','function identity collision')
            function_ids.update(ids);tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('  fun run(', '  fun '+public+'(')
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];raw=name.encode('utf-16-le');key='String(charArrayOf('+', '.join(str(raw[i] | raw[i+1]<<8)+'.toChar()' for i in range(0,len(raw),2))+'))'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='intArrayOf('+', '.join(str(x) for x in value.units)+')'
        elif kind=='unicode': expression='intArrayOf('+', '.join(str(x) for x in value.points)+')'
        elif kind=='f64': expression='F64(java.lang.Long.parseUnsignedLong("'+format(value.bits,'016x')+'",16))'
        elif kind=='bigint': expression='java.math.BigInteger("'+str(value)+'")'
        elif kind=='i32': expression='Int.MIN_VALUE' if value==-(1<<31) else str(value)
        elif kind=='i64': expression='Long.MIN_VALUE' if value==-(1<<63) else str(value)+'L'
        else: fail('UNSUPPORTED_FEATURE','Kotlin project global initializer')
        values.append(key+' to '+expression)
    def kt(value):
        raw=value.encode('utf-16-le','surrogatepass');return 'String(charArrayOf('+', '.join(str(raw[i] | raw[i+1]<<8)+'.toChar()' for i in range(0,len(raw),2))+'))'
    classes={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own)
    api=['  private fun _objectValue(kind:String,value:Any?):Any? { when(kind) { "bool" -> require(value is Boolean); "i32" -> require(value is Int); "i64" -> require(value is Long); "bigint" -> { require(value is java.math.BigInteger); _big(value) }; "f64" -> require(value is F64); "unicode" -> { require(value is IntArray && value.size<=1000000 && value.all { it>=0 && it<=1114111 }); return value.clone() }; else -> error("invalid object field") }; return value }', '  fun newObject(project:Project,kind:String,fields:Map<String,Any?>):ObjectHandle {']
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode') or t.nullable for t in fields.values()): continue
        keys=', '.join(kt(name) for name in fields);checks=', '.join('_objectValue('+kt(t.kind)+',fields['+kt(name)+'])' for name,t in fields.items())
        api.append('    if(kind=='+kt(cid)+') { require(fields.keys==setOf('+keys+')); return ObjectHandle(project.heap,project.heap.allocate(kind,listOf('+keys+'),listOf('+checks+'))) }')
    api.extend(['    error("unsupported object class")','  }','  fun objectFields(project:Project,handle:ObjectHandle):Map<String,Any?> { require(handle.owner === project.heap); return handle.value.fields.mapValues { (_,v) -> if(v is IntArray) v.clone() else v } }'])
    api.append('  private fun _listKind(kind:String):String {')
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','bigint','f64') or length!=Type('i32'): continue
        api.append('    if(kind=='+kt(cid)+') return '+kt(data.element.kind))
    api.extend(['    error("unsupported list class")','  }',
      '  fun newList(project:Project,kind:String,items:List<Any?>):ObjectHandle { val element=_listKind(kind); val checked=items.map { _objectValue(element,it) }; val h=project.heap; require(h.sequence+2<=10000 && h.elements+checked.size<=1000000 && h.events.size+checked.size+2<=100000); val data=h.arrayNew(element,checked.size); checked.forEachIndexed { i,v -> h.arrayStore(data,i,v) }; return ObjectHandle(h,h.allocate(kind,listOf("data","length"),listOf(data,checked.size))) }',
      '  fun listItems(project:Project,handle:ObjectHandle):List<Any?> { require(handle.owner === project.heap); _listKind(handle.value.kind); val data=handle.value.fields["data"] as? Arr ?: error("invalid list data"); val length=handle.value.fields["length"] as? Int ?: error("invalid list length"); require(length==data.values.size); return data.values.toList() }'])
    init='  fun newInitializedProject():Project = newProject(mapOf('+', '.join(values)+'))\n'
    return {'source':prefix+'\n'.join(parts)+'\n'.join(api)+'\n'+init+'}\n','public':names,'status':'unverified'}
