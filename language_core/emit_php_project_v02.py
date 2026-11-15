"""Experimental PHP/GMP multi-entry source with a shared project heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_php_v02 import emit_php


def emit_php_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_php(entry['program'],global_manifest=manifest);match=re.search(r'\nfunction (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','PHP emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','PHP runtime mismatch')
            ids=set(re.findall(r'function (_f[0-9a-f]{32})\(',tail))
            if ids & function_ids: fail('CONFLICT','function identity collision')
            function_ids.update(ids);tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('function run(', 'function '+public+'(')
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key="hex2bin('"+name.encode('utf-8').hex()+"')"
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='['+', '.join(str(x) for x in value.units)+']'
        elif kind=='unicode': expression='['+', '.join(str(x) for x in value.points)+']'
        elif kind=='f64': expression="new F64(hex2bin('"+format(value.bits,'016x')+"'))"
        elif kind in ('i32','i64','bigint'): expression="gmp_init('"+str(value)+"',10)"
        else: fail('UNSUPPORTED_FEATURE','PHP project global initializer')
        values.append(key+' => '+expression)
    init='\nfunction newInitializedProject() { return newProject(['+', '.join(values)+']); }\n'
    return {'source':prefix+'\n'.join(parts)+init,'public':names,'status':'unverified'}
