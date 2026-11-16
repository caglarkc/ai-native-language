"""Experimental Python multi-entry source with a shared initialized heap.

Generated entries use the local language_core runtime. This is a project bundle,
not a standalone Python runtime or a guarantee of full source semantics.
"""
import copy
import hashlib
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_python_v02 import emit_python


def emit_python_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,_=decode_initial_state(collection['state']);names={};parts=[]
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];public='run_'+hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            source=emit_python(entry['program'],global_manifest=manifest,_owned_aggregate=owned)
            parts.extend(['_namespace={"__name__":"generated_p_entry"}', 'exec('+repr(source)+', _namespace)', '_entry_'+public+'=_namespace["run"]'])
            names[module['name']+'::'+entry['name']]=public
    stored=copy.deepcopy(collection);stored.pop('initializers',None)
    lines=['from language_core.shared_project_v02 import SharedProject', 'from language_core.values_v02 import VMThrow', 'from language_core.codec import fail', '_collection='+repr(stored)]+parts
    for key,public in names.items():
        if key in internal_entries: continue
        lines.extend(['', 'def '+public+'(*args, **kwargs):', '    state=kwargs.get("project_state")', '    if not isinstance(state,SharedProject) or state._initialization!="ready": fail("CONFLICT","project initialization unavailable")', '    state._used=True', '    return _entry_'+public+'(*args, **kwargs)'])
    lines.extend(['', 'def new_initialized_project(realm_setup=None):', '    state=SharedProject.from_collection(_collection,javascript_realm_setup=realm_setup)', '    state._initialization="running"', '    try:'])
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        lines.extend(['        result, _, _ = _entry_'+call+'(project_state=state)', '        if result.kind == "throw": raise VMThrow(result.value)'])
    lines.extend(['        state._initialization="ready"', '        return state', '    except BaseException:', '        state._initialization="failed"', '        raise'])
    return {'source':'\n'.join(lines)+'\n','public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
