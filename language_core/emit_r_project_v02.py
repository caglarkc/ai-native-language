"""Experimental R/GMP multi-entry source with a shared project heap."""
import hashlib
from .codec import fail
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_r_v02 import emit_r


def emit_r_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);parts=[];names={}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            parts.append('  .entry_'+suffix+' <- '+emit_r(entry['program'],global_manifest=manifest));names[module['name']+'::'+entry['name']]=public
    values=[];keys=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];keys.append('rawToChar(as.raw(c('+', '.join(str(x) for x in name.encode('utf-8'))+')))')
        if kind=='bool': expression='TRUE' if value else 'FALSE'
        elif kind=='bytes': expression='c('+', '.join(str(x)+'L' for x in value.units)+')' if value.units else 'integer(0)'
        elif kind=='unicode': expression='c('+', '.join(str(x)+'L' for x in value.points)+')' if value.points else 'integer(0)'
        elif kind=='f64': expression='as.raw(c('+', '.join(str(x)+'L' for x in value.bits.to_bytes(8,'big'))+'))'
        elif kind in ('i32','i64','bigint'): expression='gmp::as.bigz("'+str(value)+'")'
        else: fail('UNSUPPORTED_FEATURE','R project global initializer')
        values.append(expression)
    first=next(iter(names.values())).removeprefix('run_');fields=['newInitializedProject=function() .entry_'+first+'$newProject(setNames(list('+', '.join(values)+'),c('+', '.join(keys)+')))']
    for public in names.values(): fields.append(public+'=.entry_'+public.removeprefix('run_')+'$run')
    return {'source':'local({\n'+'\n'.join(parts)+'\n  list('+', '.join(fields)+')\n})\n','public':names,'status':'unverified'}
