"""Experimental Lua multi-entry source using one shared project heap."""
import hashlib
from .codec import fail
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_lua_v02 import emit_lua


def emit_lua_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);parts=[];names={}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_lua(entry['program'],global_manifest=manifest);parts.append('local _entry_'+suffix+'=(function()\n'+source+'end)()');names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key='string.char('+', '.join(str(x) for x in name.encode('utf-8'))+')'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='{'+', '.join(str(x) for x in value.units)+'}'
        elif kind=='unicode': expression='{'+', '.join(str(x) for x in value.points)+'}'
        elif kind=='f64': expression='string.char('+', '.join(str(x) for x in value.bits.to_bytes(8,'big'))+')'
        elif kind=='bigint': expression='"'+str(value)+'"'
        elif kind in ('i32','i64'): expression='math.mininteger' if value==-(1<<63) else str(value)
        else: fail('UNSUPPORTED_FEATURE','Lua project global initializer')
        values.append('['+key+']='+expression)
    first=next(iter(names.values())).removeprefix('run_');fields=['newInitializedProject=function() return _entry_'+first+'.newProject({'+', '.join(values)+'}) end']
    for public in names.values(): fields.append(public+'=_entry_'+public.removeprefix('run_')+'.run')
    return {'source':'\n'.join(parts)+'\nreturn {'+', '.join(fields)+'}\n','public':names,'status':'unverified'}
