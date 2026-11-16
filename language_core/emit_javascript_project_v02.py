"""Experimental Node/TypeScript multi-entry project with shared heap state."""
import hashlib
import copy
import json
from .codec import fail
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .schema_v02 import materialize
from .emit_javascript_v02 import emit_javascript


def emit_javascript_project(collection,*,typescript=False):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if type(typescript) is not bool: fail('INVALID_FORMAT','TypeScript option')
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    manifest,initial=decode_initial_state(collection['state']);names={};parts=[];first=None;layout=None;owned_inputs={};internal_entries=set()
    from .java_build_v02 import effect_manifest_from_build
    contracts={}
    for module in collection['modules']:
        for entry in module['exports']:
            source=entry.get('sourceManifest',{});build=source.get('build') if isinstance(source,dict) else None
            if build is not None:
                for item in effect_manifest_from_build(build,entry['program'])['effects']:
                    if item['symbol'] in contracts and contracts[item['symbol']]!=item: fail('INCOMPATIBLE_BUNDLE','JavaScript project effect conflict')
                    contracts[item['symbol']]=item
            else:
                pending=[entry['program']['instructions']]
                while pending:
                    node=pending.pop()
                    if isinstance(node,dict):
                        if node.get('op')=='effectCall': fail('UNSUPPORTED_FEATURE','JavaScript project effect provenance required')
                        pending.extend(node.values())
                    elif isinstance(node,list): pending.extend(node)
    if contracts and collection.get('initializers'): fail('UNSUPPORTED_FEATURE','JavaScript project effect initializers')
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            classes,instructions=materialize(program);current=(dict(classes),getattr(classes,'parents',{}))
            if layout is None: layout=current
            elif layout!=current: fail('INCOMPATIBLE_BUNDLE','JavaScript shared heap class layout')
            source_manifest=entry.get('sourceManifest',{});build=source_manifest.get('build') if isinstance(source_manifest,dict) else None
            effect=effect_manifest_from_build(build,program) if build is not None else None
            if effect is not None and not effect['effects']: effect=None
            if effect is not None and source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True: fail('UNSUPPORTED_FEATURE','JavaScript owned project effects')
            source=emit_javascript(program,global_manifest=manifest,effect_manifest=effect)
            parts.append('const _entry_'+suffix+'=(()=>{ const module={exports:{}};\n'+source+'\nreturn module.exports; })();')
            names[module['name']+'::'+entry['name']]=public
            source_manifest=entry.get('sourceManifest',{})
            if source_manifest.get('profile')=='javascript-script-var-initializer': internal_entries.add(module['name']+'::'+entry['name'])
            if source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True:
                inputs=[op['type'] for op in instructions if op['op']=='input']
                owned_inputs[public]=(inputs,classes)
            if first is None: first=suffix
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind']
        if kind=='bool': expression='true' if value else 'false'
        elif kind in ('i32','i64','bigint'): expression=str(value)+'n'
        elif kind=='f64': expression='{bits:0x'+format(value.bits,'016x')+'n}'
        elif kind=='unicode': expression=json.dumps(list(value.points))
        elif kind=='bytes': expression=json.dumps(list(value.units))
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression=json.dumps({'tag':repr(value.type),'value':None},separators=(',',':'))
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression=json.dumps(value,separators=(',',':'))
        else: fail('UNSUPPORTED_FEATURE','JavaScript project global initializer')
        values.append('['+json.dumps(name,ensure_ascii=True)+','+expression+']')
    restricted_globals=[d['name'] for d in manifest['globals'] if internal_entries and d['name'].startswith(('script::lexical::','script::lexical-init::'))]
    lines=parts+['function newInitializedProject(realmSetup=null) {', '  const p=_entry_'+first+'.createProjectState(new Map(['+', '.join(values)+'])); p._projectInitialization="running";', '  try { if(realmSetup!==null) { if(typeof realmSetup!=="function") throw new TypeError("invalid JavaScript realm setup"); realmSetup(p); }']
    lines.insert(len(parts)+2, '  p._restrictGlobals('+json.dumps(restricted_globals,ensure_ascii=True)+');')
    for step in collection.get('initializers',[]):
        suffix=names[step['module']+'::'+step['name']].removeprefix('run_')
        lines.append('  { const r=_entry_'+suffix+'.run(p); if(r.result.kind==="throw") throw new _entry_'+suffix+'.VMThrow(r.result.value); }')
    lines.extend(['  p._projectInitialization="ready"; return p;', '  } catch(error) { p._projectInitialization="failed"; throw error; }', '}'])
    specs=json.dumps({c['id']:c['fields'] for c in shared_classes},ensure_ascii=True,separators=(',',':'))
    for public in names.values():
        original='_entry_'+public.removeprefix('run_')+'.run'
        if public not in owned_inputs:
            lines.append('function '+public+'(...args) { const p=args[args.length-1]; if(!p || p._projectInitialization!=="ready") throw new Error("CONFLICT: project initialization unavailable"); return '+original+'(...args); }');continue
        inputs,classes=owned_inputs[public];count=len(inputs);checks=[];roots=[]
        for i,t in enumerate(inputs):
            v='args['+str(i)+']'
            if t.kind=='ref':
                allowed=[cid for cid in classes if t.nominal in classes.mro[cid]]
                invalid='!heap.objectIs('+v+','+json.dumps(allowed)+')'
                if t.nullable: invalid=v+'!==null && '+invalid;roots.append(v)
            elif t.kind=='address': invalid=('('+v+'!==null && ' if t.nullable else '(')+'!heap.addressIs('+v+','+json.dumps(t.element.kind)+'))'
            elif t.kind=='bool': invalid='typeof '+v+'!=="boolean"'
            elif t.kind in ('i32','i64'):
                bits=str(int(t.kind[1:])-1)+'n';invalid='typeof '+v+'!=="bigint" || '+v+'<-(1n<<'+bits+') || '+v+'>=(1n<<'+bits+')'
            else: fail('UNSUPPORTED_FEATURE','owned C project input type')
            checks.append('if('+invalid+') throw new TypeError("invalid project input");')
            if t.kind=='ref': checks.append(('if('+v+'!==null) ' if t.nullable else '')+'heap.objectValidate('+v+','+specs+');')
        claims='heap.claimOwnedRoots(['+','.join(roots)+'].filter(x=>x!==null),'+specs+');'
        contract=json.dumps(json.dumps(manifest,ensure_ascii=True,sort_keys=True,separators=(',',':')))
        lines.append('function '+public+'(...args) { if(args['+str(count)+']?._projectInitialization!=="ready") throw new Error("CONFLICT: project initialization unavailable"); if(args.length!=='+str(count+1)+' || !args['+str(count)+']?._storage?.heap || args['+str(count)+'].contract!=='+contract+') throw new TypeError("invalid project input"); const heap=args['+str(count)+']._storage.heap; '+''.join(checks)+claims+' return '+original+'(...args); }')
    visible_names={key:value for key,value in names.items() if key not in internal_entries}
    exports=['newInitializedProject']+list(visible_names.values())
    lines.append(('export {'+', '.join(exports)+'};') if typescript else ('module.exports = {'+', '.join(exports)+'};'))
    result={'source':('// @ts-nocheck\n' if typescript else '')+'\n'.join(lines)+'\n','public':visible_names,'status':'unverified'}
    if contracts: result['effectManifest']={'format':'0.1','effects':[contracts[name] for name in sorted(contracts)]}
    return result
