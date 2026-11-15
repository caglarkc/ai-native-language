"""Experimental single-file Go multi-entry emitter with one project heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_go_v02 import emit_go


def emit_go_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state'])
    prefix=None;parts=[];names={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]
            public='Run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_go(entry['program'],global_manifest=manifest)
            match=re.search(r'\nfunc (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','Go emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','Go runtime mismatch')
            ids=set(re.findall(r'func (_f[0-9a-f]{32})\(',tail))
            if function_ids & ids: fail('CONFLICT','function identity collision')
            function_ids.update(ids)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('func Run(', 'func '+public+'(')
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind']
        key='string([]byte{'+', '.join(str(x) for x in name.encode('utf-8'))+'})'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='string([]byte{'+', '.join(str(x) for x in value.units)+'})'
        elif kind=='f64': expression='F64(0x'+format(value.bits,'016x')+')'
        elif kind=='bigint': expression='_bigParse(string([]byte{'+', '.join(str(x) for x in str(value).encode('utf-8'))+'}))'
        elif kind=='i32': expression='int32('+str(value)+')'
        elif kind=='i64': expression='int64(-9223372036854775807-1)' if value==-(1<<63) else 'int64('+str(value)+')'
        else: fail('UNSUPPORTED_FEATURE','Go project global initializer')
        values.append(key+': '+expression)
    init='\nfunc NewInitializedProject() *Project { return NewProject(map[string]any{'+', '.join(values)+'}) }\n'
    return {'source':prefix+'\n'.join(parts)+init,'public':names,'status':'unverified'}
