"""Experimental Kotlin multi-entry source with one shared project heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_kotlin_v02 import emit_kotlin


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
    init='  fun newInitializedProject():Project = newProject(mapOf('+', '.join(values)+'))\n'
    return {'source':prefix+'\n'.join(parts)+init+'}\n','public':names,'status':'unverified'}
