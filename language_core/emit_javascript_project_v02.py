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
    from .effects_v02 import project_effect_manifests
    effect_entries,effect_union=project_effect_manifests(collection)
    contracts={item['symbol']:item for item in effect_union['effects']}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            classes,instructions=materialize(program);current=(dict(classes),getattr(classes,'parents',{}))
            if layout is None: layout=current
            elif layout!=current: fail('INCOMPATIBLE_BUNDLE','JavaScript shared heap class layout')
            source_manifest=entry.get('sourceManifest',{})
            effect=effect_entries.get(module['name']+'::'+entry['name'])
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
    effect_steps=any(step['module']+'::'+step['name'] in effect_entries for step in collection.get('initializers',[]))
    if effect_steps and any(step['module']+'::'+step['name'] not in internal_entries for step in collection.get('initializers',[])): fail('UNSUPPORTED_FEATURE','JavaScript effect initializer requires private lifecycle entries')
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind']
        if kind=='bool': expression='true' if value else 'false'
        elif kind in ('i32','i64','bigint'): expression=str(value)+'n'
        elif kind=='f64': expression='{bits:0x'+format(value.bits,'016x')+'n}'
        elif kind=='unicode': expression=json.dumps(list(value.points))
        elif kind=='text': expression=json.dumps(list(value.units))
        elif kind=='bytes': expression=json.dumps(list(value.units))
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression=json.dumps({'tag':repr(value.type),'value':None},separators=(',',':'))
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression=json.dumps(value,separators=(',',':'))
        else: fail('UNSUPPORTED_FEATURE','JavaScript project global initializer')
        values.append('['+json.dumps(name,ensure_ascii=True)+','+expression+']')
    restricted_globals=[d['name'] for d in manifest['globals'] if internal_entries and d['name'].startswith(('script::lexical::','script::lexical-init::'))]
    setup_signature='function newInitializedProject(realmSetup=null, effectBindings, symbolAgent=null) {' if effect_steps else 'function newInitializedProject(realmSetup=null, symbolAgent=null) {'
    symbol_api='''const _symbolAgents=new WeakMap(), _projectAgents=new WeakMap();
function newSymbolAgent(maxEntries=10000,maxUnits=1000000,maxUnique=10000) { if(!Number.isSafeInteger(maxEntries) || maxEntries<0 || !Number.isSafeInteger(maxUnits) || maxUnits<0 || !Number.isSafeInteger(maxUnique) || maxUnique<0) throw new TypeError("invalid symbol agent policy"); const agent=Object.freeze({}); _symbolAgents.set(agent,{keys:new Set(),units:0,maxEntries,maxUnits,origins:new WeakMap(),uniqueCount:0,maxUnique}); return agent; }
function _attachSymbolAgent(project,agent) { const state=_symbolAgents.get(agent); if(!state) throw new TypeError("invalid symbol agent"); const intern=(units,create)=>{ const key=units.join(","), exists=state.keys.has(key); if(!exists && (state.keys.size>=state.maxEntries || state.units+units.length>state.maxUnits)) throw new Error("RESOURCE_LIMIT: symbol agent registry"); const result=create(); if(!exists) { state.keys.add(key); state.units+=units.length; } return result; }; project._storage.heap.jsSetSymbolAgent(intern); _projectAgents.set(project,agent); }
function registeredJavaScriptSymbol(project,key) { if(_projectAgents.get(project)===undefined || project._projectInitialization!=="ready" || typeof key!=="string") throw new TypeError("invalid project or symbol key"); return project._storage.heap.jsRegisteredSymbol(Array.from({length:key.length},(_,i)=>key.charCodeAt(i))); }
function importRegisteredJavaScriptSymbol(destination,source,symbol) { const agent=_projectAgents.get(destination); if(!agent || agent!==_projectAgents.get(source) || destination._projectInitialization!=="ready" || source._projectInitialization!=="ready") throw new TypeError("symbol agent mismatch or project unavailable"); return destination._storage.heap.jsRegisteredSymbol(source._storage.heap.jsRegisteredSymbolKey(symbol)); }
function newJavaScriptSymbol(project,description=null) { if(!_projectAgents.has(project) || project._projectInitialization!=="ready" || (description!==null && typeof description!=="string")) throw new TypeError("invalid project or symbol description"); const units=description===null ? null : Array.from({length:description.length},(_,i)=>description.charCodeAt(i)); return project._storage.heap.jsHostSymbol(units); }
function wellKnownJavaScriptSymbol(project,name) { if(!_projectAgents.has(project) || project._projectInitialization!=="ready" || typeof name!=="string") throw new TypeError("invalid project or symbol name"); return name==="iterator" ? project._storage.heap.jsSymbolIterator() : project._storage.heap.jsSymbolWellKnown(name); }
function importJavaScriptSymbol(destination,source,symbol) { const agent=_projectAgents.get(destination); if(!agent || agent!==_projectAgents.get(source) || destination._projectInitialization!=="ready" || source._projectInitialization!=="ready") throw new TypeError("symbol agent mismatch or project unavailable"); const from=source._storage.heap, to=destination._storage.heap, info=from.jsSymbolTransferInfo(symbol); if(destination===source) return symbol; if(info.kind==="registered") return to.jsRegisteredSymbol(info.key); if(info.kind==="wellKnown") return info.name==="iterator" ? to.jsSymbolIterator() : to.jsSymbolWellKnown(info.name); const state=_symbolAgents.get(agent); let origin=state.origins.get(info.raw), fresh=origin===undefined; if(fresh) { if(state.uniqueCount>=state.maxUnique) throw new Error("RESOURCE_LIMIT: symbol agent unique symbols"); origin=Object.freeze({}); } let local=to.jsSharedSymbol(origin); if(local===undefined) local=to.jsHostSymbol(info.description); if(fresh) { from.jsRememberSharedSymbol(origin,symbol); state.origins.set(info.raw,origin); state.uniqueCount++; } to.jsRememberSharedSymbol(origin,local); state.origins.set(local.value,origin); return local; }
'''
    lines=parts+[symbol_api, setup_signature, '  const p=_entry_'+first+'.createProjectState(new Map(['+', '.join(values)+'])); p._projectInitialization="running"; _attachSymbolAgent(p,symbolAgent===null ? newSymbolAgent() : symbolAgent);', '  try { if(realmSetup!==null) { if(typeof realmSetup!=="function") throw new TypeError("invalid JavaScript realm setup"); realmSetup(p); }']
    lines.insert(len(parts)+3, '  p._restrictGlobals('+json.dumps(restricted_globals,ensure_ascii=True)+');')
    if effect_steps:
        spec=json.dumps(effect_union['effects'],ensure_ascii=True,separators=(',',':'))
        lines.insert(len(parts)+2, '  { const spec='+spec+'; if(!effectBindings || !(effectBindings.artifacts instanceof Map) || !(effectBindings.adapters instanceof Map) || !(effectBindings.permissions instanceof Set) || effectBindings.artifacts.size!==spec.length || effectBindings.adapters.size!==spec.length) throw new TypeError("invalid effect bindings"); const crypto=require("node:crypto"); for(const e of spec) { const raw=effectBindings.artifacts.get(e.symbol); if(!effectBindings.permissions.has(e.permission) || !Buffer.isBuffer(raw) || crypto.createHash("sha256").update(raw).digest("hex")!==e.artifactSha256 || typeof effectBindings.adapters.get(e.symbol)!=="function") throw new Error("invalid effect binding"); } }')

    for step in collection.get('initializers',[]):
        suffix=names[step['module']+'::'+step['name']].removeprefix('run_')
        effect=effect_entries.get(step['module']+'::'+step['name'])
        effect_arg=''
        if effect is not None:
            symbols=json.dumps([item['symbol'] for item in effect['effects']],ensure_ascii=True)
            effect_arg='{artifacts:new Map('+symbols+'.map(k=>[k,effectBindings.artifacts.get(k)])), adapters:new Map('+symbols+'.map(k=>[k,effectBindings.adapters.get(k)])), permissions:effectBindings.permissions}, '
        lines.append('  { const r=_entry_'+suffix+'.run('+effect_arg+'p); if(r.result.kind=="throw") throw new _entry_'+suffix+'.VMThrow(r.result.value); }')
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
            elif t.kind=='f64': invalid='!'+v+' || typeof '+v+'.bits!=="bigint" || '+v+'.bits<0n || '+v+'.bits>0xffffffffffffffffn'
            elif t.kind in ('i32','i64'):
                bits=str(int(t.kind[1:])-1)+'n';invalid='typeof '+v+'!=="bigint" || '+v+'<-(1n<<'+bits+') || '+v+'>=(1n<<'+bits+')'
            else: fail('UNSUPPORTED_FEATURE','owned C project input type')
            checks.append('if('+invalid+') throw new TypeError("invalid project input");')
            if t.kind=='ref': checks.append(('if('+v+'!==null) ' if t.nullable else '')+'heap.objectValidate('+v+','+specs+');')
        claims='heap.claimOwnedRoots(['+','.join(roots)+'].filter(x=>x!==null),'+specs+');'
        contract=json.dumps(json.dumps(manifest,ensure_ascii=True,sort_keys=True,separators=(',',':')))
        lines.append('function '+public+'(...args) { if(args['+str(count)+']?._projectInitialization!=="ready") throw new Error("CONFLICT: project initialization unavailable"); if(args.length!=='+str(count+1)+' || !args['+str(count)+']?._storage?.heap || args['+str(count)+'].contract!=='+contract+') throw new TypeError("invalid project input"); const heap=args['+str(count)+']._storage.heap; '+''.join(checks)+claims+' return '+original+'(...args); }')
    visible_names={key:value for key,value in names.items() if key not in internal_entries}
    public_entry_names=json.dumps(sorted(visible_names),ensure_ascii=True,separators=(',',':'))
    effect_entry_names=json.dumps(sorted(effect_entries),ensure_ascii=True,separators=(',',':'))
    drain_entries="{"+",".join(json.dumps(k,ensure_ascii=True)+":_entry_"+v.removeprefix("run_") for k,v in visible_names.items())+"}"
    lines.append('function drainJavaScriptJobs(project,module,name,limit,options=undefined) { if(!_projectAgents.has(project) || project._projectInitialization!=="ready") throw new Error("CONFLICT: project initialization unavailable"); const key=module+"::"+name, entries='+drain_entries+'; if(!Object.hasOwn(entries,key)) throw new Error("UNRESOLVED_BINDING: public entry"); if(!Number.isInteger(limit) || limit<0 || limit>1000000) throw new Error("INVALID_PROGRAM: JavaScript Promise drain limit"); if('+effect_entry_names+'.includes(key)) throw new Error("UNSUPPORTED_FEATURE: effectful Promise host drain"); if(options!==undefined && (!options || typeof options!=="object" || Object.keys(options).some(k=>k!=="maxSteps"))) throw new Error("UNSUPPORTED_FEATURE: Promise host drain options"); const maxSteps=options?.maxSteps ?? 100000; return entries[key].drainPromiseJobs(limit,maxSteps,project); }')
    exports=['newInitializedProject','drainJavaScriptJobs','newSymbolAgent','registeredJavaScriptSymbol','importRegisteredJavaScriptSymbol','newJavaScriptSymbol','wellKnownJavaScriptSymbol','importJavaScriptSymbol']+list(visible_names.values())
    lines.append(('export {'+', '.join(exports)+'};') if typescript else ('module.exports = {'+', '.join(exports)+'};'))
    result={'source':('// @ts-nocheck\n' if typescript else '')+'\n'.join(lines)+'\n','public':visible_names,'status':'unverified'}
    if contracts: result['effectManifest']={'format':'0.1','effects':[contracts[name] for name in sorted(contracts)]}
    return result
