"""Experimental Node/TypeScript multi-entry project with shared heap state."""
import hashlib
import copy
import json
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .schema_v02 import materialize
from .emit_javascript_v02 import emit_javascript


def emit_javascript_project(collection,*,typescript=False):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if type(typescript) is not bool: fail('INVALID_FORMAT','TypeScript option')
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    merged={}
    for module in collection['modules']:
        for entry in module['exports']:
            for cls in entry['program']['classes']:
                old=merged.get(cls['id'])
                if old is not None and old!=cls: fail('INCOMPATIBLE_BUNDLE','shared class representation')
                merged[cls['id']]=copy.deepcopy(cls)
    shared_classes=[merged[key] for key in sorted(merged)]
    manifest,initial=decode_initial_state(collection['state']);names={};parts=[];first=None;layout=None
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            classes,_=materialize(program);current=(dict(classes),getattr(classes,'parents',{}))
            if layout is None: layout=current
            elif layout!=current: fail('INCOMPATIBLE_BUNDLE','JavaScript shared heap class layout')
            source=emit_javascript(program,global_manifest=manifest)
            parts.append('const _entry_'+suffix+'=(()=>{ const module={exports:{}};\n'+source+'\nreturn module.exports; })();')
            names[module['name']+'::'+entry['name']]=public
            if first is None: first=suffix
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind']
        if kind=='bool': expression='true' if value else 'false'
        elif kind in ('i32','i64','bigint'): expression=str(value)+'n'
        elif kind=='f64': expression='{bits:0x'+format(value.bits,'016x')+'n}'
        elif kind=='unicode': expression=json.dumps(list(value.points))
        elif kind=='bytes': expression=json.dumps(list(value.units))
        else: fail('UNSUPPORTED_FEATURE','JavaScript project global initializer')
        values.append('['+json.dumps(name,ensure_ascii=True)+','+expression+']')
    lines=parts+['function newInitializedProject() {', '  const p=_entry_'+first+'.createProjectState(new Map(['+', '.join(values)+']));']
    for step in collection.get('initializers',[]):
        suffix=names[step['module']+'::'+step['name']].removeprefix('run_')
        lines.append('  { const r=_entry_'+suffix+'.run(p); if(r.result.kind==="throw") throw new _entry_'+suffix+'.VMThrow(r.result.value); }')
    lines.extend(['  return p;', '}'])
    for public in names.values(): lines.append('const '+public+'=_entry_'+public.removeprefix('run_')+'.run;')
    exports=['newInitializedProject']+list(names.values())
    lines.append(('export {'+', '.join(exports)+'};') if typescript else ('module.exports = {'+', '.join(exports)+'};'))
    return {'source':('// @ts-nocheck\n' if typescript else '')+'\n'.join(lines)+'\n','public':names,'status':'unverified'}
