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
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];public='run_'+hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            source=emit_python(entry['program'],global_manifest=manifest,_owned_aggregate=owned)
            parts.extend(['_namespace={"__name__":"generated_p_entry"}', 'exec('+repr(source)+', _namespace)', public+'=_namespace["run"]'])
            names[module['name']+'::'+entry['name']]=public
    stored=copy.deepcopy(collection);stored.pop('initializers',None)
    lines=['from language_core.shared_project_v02 import SharedProject', 'from language_core.values_v02 import VMThrow', '_collection='+repr(stored)]+parts
    lines.extend(['', 'def new_initialized_project():', '    state=SharedProject.from_collection(_collection)'])
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        lines.extend(['    result, _, _ = '+call+'(project_state=state)', '    if result.kind == "throw": raise VMThrow(result.value)'])
    lines.append('    return state')
    return {'source':'\n'.join(lines)+'\n','public':names,'status':'unverified'}
