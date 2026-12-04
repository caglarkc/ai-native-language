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
    manifest,_=decode_initial_state(collection['state']);names={};parts=[];contracts={}
    from .effects_v02 import project_effect_manifests
    effect_entries,effect_union=project_effect_manifests(collection)
    contracts={item['symbol']:item for item in effect_union['effects']}
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    effect_steps=any(step['module']+'::'+step['name'] in effect_entries for step in collection.get('initializers',[]))
    if effect_steps and any(step['module']+'::'+step['name'] not in internal_entries for step in collection.get('initializers',[])): fail('UNSUPPORTED_FEATURE','Python effect initializer requires private lifecycle entries')
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];public='run_'+hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            effect=effect_entries.get(module['name']+'::'+entry['name'])
            source=emit_python(entry['program'],global_manifest=manifest,effect_manifest=effect,_owned_aggregate=owned)
            parts.extend(['_namespace={"__name__":"generated_p_entry"}', 'exec('+repr(source)+', _namespace)', '_entry_'+public+'=_namespace["run"]'])
            names[module['name']+'::'+entry['name']]=public
    stored=copy.deepcopy(collection);stored.pop('initializers',None)
    lines=['from language_core.shared_project_v02 import SharedProject', 'from language_core.values_v02 import VMThrow', 'from language_core.codec import fail', '_collection='+repr(stored)]+parts
    for key,public in names.items():
        if key in internal_entries: continue
        lines.extend(['', 'def '+public+'(*args, **kwargs):', '    state=kwargs.get("project_state")', '    if not isinstance(state,SharedProject) or state._initialization!="ready": fail("CONFLICT","project initialization unavailable")', '    return _entry_'+public+'(*args, **kwargs)'])
    signature='def new_initialized_project(realm_setup=None, *, symbol_agent=None, effect_artifacts, effect_adapters, effect_permissions):' if effect_steps else 'def new_initialized_project(realm_setup=None, *, symbol_agent=None):'
    lines.extend(['',signature])
    if effect_steps: lines.extend(['    from language_core.effects_v02 import bind_effects', '    bind_effects('+repr(effect_union)+', effect_artifacts, effect_adapters, effect_permissions)'])
    lines.extend(['    state=SharedProject.from_collection(_collection,javascript_realm_setup=realm_setup,symbol_agent=symbol_agent)', '    state._initialization="running"', '    try:'])
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        effect=effect_entries.get(step['module']+'::'+step['name'])
        kwargs=''
        if effect is not None:
            symbols=[item['symbol'] for item in effect['effects']]
            kwargs=', effect_artifacts={k:effect_artifacts[k] for k in '+repr(symbols)+'}, effect_adapters={k:effect_adapters[k] for k in '+repr(symbols)+'}, effect_permissions=effect_permissions'
        lines.extend(['        result, _, _ = _entry_'+call+'(project_state=state'+kwargs+')', '        if result.kind == "throw": raise VMThrow(result.value)'])
    lines.extend(['        state._initialization="ready"', '        return state', '    except BaseException:', '        state._initialization="failed"', '        raise'])
    result={'source':'\n'.join(lines)+'\n','public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if contracts: result['effectManifest']={'format':'0.1','effects':[contracts[name] for name in sorted(contracts)]}
    return result
