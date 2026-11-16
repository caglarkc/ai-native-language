"""Experimental C/C++ multi-entry source with a project-owned shared heap."""
import hashlib
import copy
import re
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_c_v02 import emit_c
from .schema_v02 import materialize
from .values_v02 import Type


def emit_c_project(collection,*,cpp=False):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if type(cpp) is not bool: fail('INVALID_FORMAT','C++ option')
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);unsigned_slice=any(d.get('constraint','').startswith('unsigned-slice:') for d in manifest['globals']);prefix=None;parts=[];names={};function_ids=set();entry_inputs={};shared_js=False
    pending=[collection['modules']]
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if isinstance(node.get('op'),str) and (node['op'].startswith('js') or node['op']=='input' and node.get('type',{}).get('kind')=='dynamic'): shared_js=True
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            _,input_ops=materialize(program);entry_inputs[module['name']+'::'+entry['name']]=[op['type'] for op in input_ops if op['op']=='input'];source=emit_c(program,cpp=cpp,global_manifest=manifest,_owned_aggregate=owned,_shared_js=shared_js,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=unsigned_slice);match=re.search(r'\nstatic [^\n]* (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','C emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','C runtime mismatch')
            tail=re.sub(r'\b(_(?:f|jsg|jss|jsf|jsrg|jsrs))([0-9a-f]{32})\b',lambda m:m.group(1)+m.group(2)+'_'+suffix,tail)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('Result run(', 'Result '+public+'(')
            if module['name']+'::'+entry['name'] in internal_entries: tail=tail.replace('extern "C" Result '+public+'(', 'static Result '+public+'(',1) if cpp else tail.replace('Result '+public+'(', 'static Result '+public+'(',1)
            elif guard_lifecycle:
                marker='if(!project || project->ctx.project!=project)'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','C project lifecycle layout')
                registry_check='!_jsHostRegistered(project) || ' if shared_js else ''
                tail=tail.replace(marker,'if(!project || '+registry_check+'project->ctx.project!=project || project->ctx.initialization_state!=0)',1)
            elif shared_js:
                marker='if(!project || project->ctx.project!=project)'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','C project registry layout')
                tail=tail.replace(marker,'if(!project || !_jsHostRegistered(project) || project->ctx.project!=project)',1)
            if unsigned_slice:
                tail=tail.replace('if(ctxp->exception) value=_value_e(ctxp->exception); Result result', 'if(ctxp->exception) value=_value_e(ctxp->exception); uint64_t opaque=0; if(value.tag==6 || value.tag==7) { if(!ctxp->error) { opaque=_sliceStoreValue(project,value); if(!opaque) ctxp->error="INVALID_INPUT"; } value=_zero(); } else if(value.tag==10 || value.tag==11 || value.tag==13) { ctxp->error="UNSUPPORTED_FEATURE"; value=_zero(); } Result result',1).replace('return result;', 'result.slice_value=opaque; return result;',1)
            if shared_js:
                tail=tail.replace('return result;', 'for(JSHostProject *host=_jsHostProjects;host;host=host->next) if(host->project==project) { result.project_id=host->id; break; } return result;',1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    declarations=[];values=[];cleanup=[]
    for index,declaration in enumerate(manifest['globals']):
        value=initial[declaration['name']];kind=declaration['type']['kind']
        if kind=='bool': expression='_value_b('+('true' if value else 'false')+')'
        elif kind=='i32': expression='_value_i('+('INT32_MIN' if value==-(1<<31) else str(value))+')'
        elif kind=='i64': expression='_value_l('+('INT64_MIN' if value==-(1<<63) else str(value)+'LL')+')'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='_initial_dynamic_marker('+('20' if value.type.kind=='jsnull' else '21')+')'
        elif kind=='f64': expression='_value_d(UINT64_C(0x'+format(value.bits,'016x')+'))'
        elif kind=='bigint':
            name='_initial'+str(index);declarations.append('  BigInt '+name+'; mpz_init('+name+'.value); if(mpz_set_str('+name+'.value, "'+str(value)+'",10)!=0) abort();');cleanup.append('  mpz_clear('+name+'.value);');expression='_value_z(&'+name+')'
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'):
            name='_initial'+str(index);items=value.get('values',[]);declarations.append('  const char *'+name+'_items[]={'+(', '.join('"'+x+'"' for x in items) if items else 'NULL')+'};');declarations.append('  SliceInitial '+name+'={'+str(len(items))+', '+str(value['kind']=='goUnsignedSliceNil').lower()+', '+name+'_items};');declarations.append('  Value '+name+'_value=_zero(); '+name+'_value.tag=23; '+name+'_value.data.t=(const Text*)&'+name+';');expression=name+'_value'
        elif kind in ('bytes','unicode'):
            units=value.units if kind=='bytes' else value.points;name='_initial'+str(index)
            declarations.append('  static uint32_t '+name+'[] = {'+(', '.join(str(x)+'u' for x in units) if units else '0u')+'};')
            declarations.append('  Text '+name+'_text={'+str(len(units))+', '+name+'};');expression='_value_u(&'+name+'_text)'
        else: fail('UNSUPPORTED_FEATURE','C project global initializer')
        values.append(expression)
    if any(d['type']['kind']=='dynamic' for d in manifest['globals']): declarations.insert(0,'  /* nullish dynamic markers are converted into project-owned values */')
    link='extern "C" ' if cpp else ''
    if any(d['type']['kind']=='dynamic' for d in manifest['globals']): parts.append('static Value _initial_dynamic_marker(int tag) { Value value=_zero(); value.tag=tag; return value; }\n')
    startup=[]
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        startup.append('  { Result result='+call+'(p); if(result.error) { *failure=result; p->ctx.project=NULL; return p; } }')
    if startup or unsigned_slice or any(d.get('constraint','').startswith('unsigned:') for d in manifest['globals']):
        prefix=prefix.replace('extern "C" Project *newProject(', 'static Project *newProject(',1).replace('Project *newProject(', 'static Project *newProject(',1) if not cpp else prefix.replace('extern "C" Project *newProject(', 'static Project *newProject(',1)
    body=('  if(!failure) return NULL; memset(failure,0,sizeof *failure);\n' if startup else '')+('\n'.join(declarations)+'\n' if declarations else '')+('  Value values[]={'+', '.join(values)+'}; Project *p=newProject(values,'+str(len(values))+');' if values else '  Project *p=newProject(NULL,0);')+'\n'+'\n'.join(cleanup)+'\n'+('  if(!p) return NULL;\n' if startup else '')+'\n'.join(startup)+'\n  return p;'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    api=[link+'Obj *newObject(Project *project,const char *kind,const Value *fields,size_t count) { if(!project || project->ctx.project!=project || !kind || (count && !fields)) return NULL;']
    for cid,fields in sorted(classes.items()):
        tags={'bool':1,'i32':2,'i64':3,'f64':9,'ref':6}
        if any(t.kind not in tags or t.nullable and t.kind!='ref' for t in fields.values()): continue
        condition=' || '.join('fields['+str(i)+'].tag!='+str(tags[t.kind]) for i,t in enumerate(fields.values())) or 'false'
        refs=[]
        for i,t in enumerate(fields.values()):
            if t.kind!='ref': continue
            allowed=[child for child in classes if t.nominal in class_mro[child]]; mismatch=' && '.join('strcmp(child->kind,"'+child+'")!=0' for child in allowed) or 'true'
            refs.append('{ Obj *child=project->ctx.objects; while(child && child!=fields['+str(i)+'].data.o) child=child->next; if('+('fields['+str(i)+'].data.o && ' if t.nullable else '')+'(!child || child->address_dead || ('+mismatch+'))) return NULL; }')
        api.append('  if(strcmp(kind,"'+cid+'") == 0) { if(count!='+str(len(fields))+' || '+condition+' || project->ctx.sequence>=10000 || project->ctx.event_count>=100000) return NULL; '+''.join(refs)+' return _allocate(&project->ctx,"'+cid+'",fields,count); }')
    api.extend(['  return NULL;','}',link+'bool objectFields(Project *project,Obj *object,Value *output,size_t count) { if(!project || project->ctx.project!=project || (count && !output)) return false; Obj *owned=project->ctx.objects; while(owned && owned!=object) owned=owned->next; if(!owned || (owned->owned_root && owned->address_dead) || count!=owned->size) return false; if(count) memcpy(output,owned->fields,count*sizeof(Value)); return true; }'])
    dynamic_kinds={'bool':1,'i32':2,'i64':3,'unicode':5,'f64':9}
    api.append(link+'Value newDynamic(Project *p,const char *kind,Value value) { if(!p || p->ctx.project!=p || !kind) return _zero(); Context *c=&p->ctx;')
    for kind,tag in dynamic_kinds.items():
        check=' if(!value.data.u || value.data.u->size>1000000 || (value.data.u->size && !value.data.u->units)) return _zero(); for(size_t i=0;i<value.data.u->size;i++) if(value.data.u->units[i]>1114111u) return _zero(); value=_value_u(_new_text(c,value.data.u->units,value.data.u->size));' if kind=='unicode' else ''
        api.append('  if(strcmp(kind,"'+kind+'") == 0) { if(value.tag!='+str(tag)+') return _zero();'+check+' return _value_y(_dynamic_box(c,"'+repr(Type(kind))+'",value)); }')
    api.extend(['  return _zero();','}'])
    api.append(link+'Value newDynamicObject(Project *p,Obj *object,const char *nominal) { if(!p || p->ctx.project!=p || !nominal) return _zero(); Obj *owned=p->ctx.objects; while(owned && owned!=object) owned=owned->next; if(!owned) return _zero();')
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]];condition=' || '.join('strcmp(owned->kind,"'+child+'")==0' for child in allowed)
        api.append('  if(strcmp(nominal,"'+cid+'")==0 && ('+condition+')) return _value_y(_dynamic_box(&p->ctx,"'+repr(Type('ref',cid))+'",_value_o(owned)));')
    api.extend(['  return _zero();','}'])
    api.append('static int _projectListTag(const char *kind) {')
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length');tags={'bool':1,'i32':2,'i64':3,'f64':9,'dynamic':11}
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in tags or length!=Type('i32'): continue
        api.append('  if(strcmp(kind,"'+cid+'") == 0) return '+str(tags[data.element.kind])+';')
    api.extend(['  return 0;','}',
      link+'Obj *newList(Project *p,const char *kind,const Value *items,size_t count) { if(!p || p->ctx.project!=p || !kind || (count && !items) || count>1000000) return NULL; int tag=_projectListTag(kind); if(!tag) return NULL; for(size_t i=0;i<count;i++) { if(items[i].tag!=tag) return NULL; if(tag==11) { Dynamic *d=p->ctx.dynamics; while(d && d!=items[i].data.y) d=d->next; if(!d) return NULL; } } Context *c=&p->ctx; if(c->sequence+2>10000 || c->elements+count>1000000 || c->event_count+count+2>100000) return NULL; Arr *a=_array_new(c,tag,(int32_t)count); if(c->error || !a) return NULL; for(size_t i=0;i<count;i++) _array_store(c,a,(int32_t)i,items[i]); Value fields[]={_value_a(a),_value_i((int32_t)count)}; char *stable=(char*)_alloc(c,strlen(kind)+1); strcpy(stable,kind); return _allocate(c,stable,fields,2); }',
      link+'bool listItems(Project *p,Obj *object,Value *output,size_t capacity,size_t *count) { if(!p || p->ctx.project!=p || !count) return false; Obj *owned=p->ctx.objects; while(owned && owned!=object) owned=owned->next; if(!owned || !_projectListTag(owned->kind) || owned->size!=2 || owned->fields[0].tag!=7 || owned->fields[1].tag!=2) return false; Arr *a=owned->fields[0].data.a; if(!a || owned->fields[1].data.i<0 || (size_t)owned->fields[1].data.i!=a->size) return false; *count=a->size; if(capacity<a->size || (a->size && !output)) return false; if(a->size) memcpy(output,a->values,a->size*sizeof(Value)); return true; }'])
    api.extend([link+'Dict *newDictionary(Project *p,int tag,const Text *keys,const Value *values,size_t count) { if(!p || p->ctx.project!=p || (count && (!keys || !values)) || count>1000000 || !(tag==1 || tag==2 || tag==3 || tag==5 || tag==9 || tag==11)) return NULL; Context *c=&p->ctx; size_t units=0; for(size_t i=0;i<count;i++) { const Text *k=&keys[i]; if(k->size>1000000 || (k->size && !k->units) || units>1000000-k->size || values[i].tag!=tag) return NULL; units+=k->size; for(size_t j=0;j<k->size;j++) if(k->units[j]>1114111u) return NULL; if(tag==5) { const Text *u=values[i].data.u; if(!u || u->size>1000000 || (u->size && !u->units)) return NULL; for(size_t j=0;j<u->size;j++) if(u->units[j]>1114111u) return NULL; } if(tag==11) { Dynamic *d=c->dynamics; while(d && d!=values[i].data.y) d=d->next; if(!d) return NULL; } } if(c->sequence>=10000 || c->elements+count>1000000 || c->key_units+units>1000000 || c->event_count+count+1>100000) return NULL; c->error=NULL; c->exception=NULL; Dict *d=_dict_new(c,tag,NULL); for(size_t i=0;i<count;i++) { Value value=values[i]; if(tag==5) value=_value_u(_new_text(c,value.data.u->units,value.data.u->size)); _dict_set(c,d,&keys[i],value); } return d; }',
      link+'bool dictionaryItems(Project *p,Dict *dictionary,DictEntry *output,size_t capacity,size_t *count) { if(!p || p->ctx.project!=p || !count) return false; Dict *owned=p->ctx.dictionaries; while(owned && owned!=dictionary) owned=owned->next; if(!owned) return false; *count=owned->size; if(capacity<owned->size || (owned->size && !output)) return false; if(owned->size) memcpy(output,owned->entries,owned->size*sizeof(DictEntry)); return true; }'])
    api.append('static const char *_projectRefKind(const char *nominal) {')
    for cid in sorted(classes): api.append('  if(strcmp(nominal,"'+cid+'")==0) return "'+cid+'";')
    api.extend(['  return NULL;','}', 'static bool _projectRefAllowed(const char *nominal,const char *actual) {'])
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]];condition=' || '.join('strcmp(actual,"'+child+'")==0' for child in allowed)
        api.append('  if(strcmp(nominal,"'+cid+'")==0) return '+condition+';')
    api.extend(['  return false;','}', link+'Dict *newDictionaryRef(Project *p,const char *nominal,const Text *keys,Obj *const *values,size_t count) { if(!p || p->ctx.project!=p || !nominal || (count && (!keys || !values)) || count>1000000) return NULL; const char *kind=_projectRefKind(nominal); if(!kind) return NULL; Context *c=&p->ctx; size_t units=0; for(size_t i=0;i<count;i++) { Obj *owned=c->objects; while(owned && owned!=values[i]) owned=owned->next; if(!owned || !_projectRefAllowed(kind,owned->kind) || keys[i].size>1000000 || (keys[i].size && !keys[i].units) || units>1000000-keys[i].size) return NULL; units+=keys[i].size; for(size_t j=0;j<keys[i].size;j++) if(keys[i].units[j]>1114111u) return NULL; } if(c->sequence>=10000 || c->elements+count>1000000 || c->key_units+units>1000000 || c->event_count+count+1>100000) return NULL; Dict *d=_dict_new(c,6,kind); for(size_t i=0;i<count;i++) _dict_set(c,d,&keys[i],_value_o(values[i])); return d; }'])
    api.extend([link+'Arr *newArray(Project *p,int tag,const Value *items,size_t count) { if(!p || p->ctx.project!=p || (count && !items) || count>1000000 || !(tag==1 || tag==2 || tag==3 || tag==9 || tag==11)) return NULL; Context *c=&p->ctx; for(size_t i=0;i<count;i++) { if(items[i].tag!=tag) return NULL; if(tag==11) { Dynamic *d=c->dynamics; while(d && d!=items[i].data.y) d=d->next; if(!d) return NULL; } } if(c->sequence+1>10000 || c->elements+count>1000000 || c->event_count+count+1>100000) return NULL; c->error=NULL; c->exception=NULL; Arr *a=_array_new(c,tag,(int32_t)count); if(c->error || !a) return NULL; for(size_t i=0;i<count;i++) _array_store(c,a,(int32_t)i,items[i]); return a; }',
      link+'bool arrayItems(Project *p,Arr *array,Value *output,size_t capacity,size_t *count) { if(!p || p->ctx.project!=p || !count) return false; Arr *owned=p->ctx.arrays; while(owned && owned!=array) owned=owned->next; if(!owned) return false; *count=owned->size; if(capacity<owned->size || (owned->size && !output)) return false; if(owned->size) memcpy(output,owned->values,owned->size*sizeof(Value)); return true; }'])
    def cs(value): return '"'+''.join('\\%03o'%x for x in value.encode('utf-8'))+'"'
    api.append('static bool _projectAddressField(const char *nominal,const char *field,size_t *index,const char **stable) {')
    for cid,fields in sorted(classes.items()):
        for index,(name,t) in enumerate(fields.items()):
            if t.kind in ('bool','i32','i64'):
                api.append('  if(strcmp(nominal,'+cs(cid)+')==0 && strcmp(field,'+cs(name)+')==0) { *index='+str(index)+'; *stable='+cs(name)+'; return true; }')
    api.extend(['  return false;','}',
      link+'Addr *newArrayAddress(Project *p,Arr *array,int64_t offset) { if(!p || p->ctx.project!=p) return NULL; Context *c=&p->ctx; c->error=NULL; c->exception=NULL; return _address_array(c,array,offset); }',
      link+'Addr *newFieldAddress(Project *p,Obj *object,const char *field) { if(!p || p->ctx.project!=p || !field) return NULL; Context *c=&p->ctx; c->error=NULL; c->exception=NULL; Obj *o=c->objects; while(o && o!=object) o=o->next; size_t index; const char *stable; if(!o || !_projectAddressField(o->kind,field,&index,&stable)) { c->error="INVALID_INPUT"; return NULL; } return _address_field(c,o,index,stable); }',
      link+'bool addressRead(Project *p,Addr *address,Value *out) { if(!p || p->ctx.project!=p || !out) return false; Context *c=&p->ctx; c->error=NULL; c->exception=NULL; Value v=_address_load(c,address); if(c->error) return false; *out=v; return true; }',
      link+'bool addressWrite(Project *p,Addr *address,Value value) { if(!p || p->ctx.project!=p) return false; Context *c=&p->ctx; c->error=NULL; c->exception=NULL; _address_store(c,address,value); return !c->error; }',
      link+'Addr *addressAdvance(Project *p,Addr *address,int64_t delta) { if(!p || p->ctx.project!=p) return NULL; Context *c=&p->ctx; c->error=NULL; c->exception=NULL; return _address_add(c,address,delta); }',
      link+'bool invalidateAddress(Project *p,Addr *address) { if(!p || p->ctx.project!=p) return false; Context *c=&p->ctx; c->error=NULL; c->exception=NULL; (void)_address_check(c,address); if(c->error) return false; _address_invalidate(c,address->base,address->array); return !c->error; }',
      link+'const char *addressError(Project *p) { return p && p->ctx.project==p ? p->ctx.error : "INVALID_GLOBAL"; }'])
    if shared_js:
        # Handles contain only monotonically assigned IDs; lookup precedes any
        # project or value dereference, and release removes the registry entry.
        registry=r"""typedef struct JSHostValue { uint64_t id; Dynamic *value; struct JSHostValue *next; } JSHostValue;
typedef struct JSHostProject { uint64_t id; Project *project; size_t count; JSHostValue *values; struct JSHostProject *next; } JSHostProject;
typedef struct { uint64_t project, value; } JSHostHandle;
static JSHostProject *_jsHostProjects=NULL; static uint64_t _jsHostSerial=0;
static bool _jsHostRegistered(Project *project) { for(JSHostProject *p=_jsHostProjects;p;p=p->next) if(p->project==project) return true; return false; }
static void _jsHostRegister(Project *p) { if(_jsHostSerial==UINT64_MAX) return; JSHostProject *r=(JSHostProject*)calloc(1,sizeof *r); if(!r) return; r->id=++_jsHostSerial; r->project=p; r->next=_jsHostProjects; _jsHostProjects=r; }
static void _jsHostRelease(Project *p) { JSHostProject **r=&_jsHostProjects; while(*r && (*r)->project!=p) r=&(*r)->next; if(!*r) return; JSHostProject *old=*r; *r=old->next; JSHostValue *v=old->values; while(v) { JSHostValue *next=v->next; free(v); v=next; } free(old); }
static JSHostProject *_jsHostProject(uint64_t id) { for(JSHostProject *p=_jsHostProjects;p;p=p->next) if(p->id==id && p->project->ctx.project==p->project) return p; return NULL; }
static Dynamic *_jsHostResolve(JSHostProject *p,JSHostHandle h) { if(!p || h.project!=p->id || !h.value) return NULL; for(JSHostValue *v=p->values;v;v=v->next) if(v->id==h.value) return v->value; return NULL; }
static bool _jsHostStore(JSHostProject *p,Dynamic *value,JSHostHandle *out) { if(!p || !value || !out || p->count>=1000000 || _jsHostSerial==UINT64_MAX) return false; JSHostValue *v=(JSHostValue*)malloc(sizeof *v); if(!v) return false; v->id=++_jsHostSerial; v->value=value; v->next=p->values; p->values=v; p->count++; out->project=p->id; out->value=v->id; return true; }"""
        prefix=prefix.replace('const Event *events; bool borrowed; } Result;', 'const Event *events; bool borrowed; uint64_t project_id; } Result;')
        prefix,n=re.subn(r'(typedef struct \{ Context ctx; Value slots\[\d+\]; \} Project;)',lambda m:m.group(1)+'\n'+registry,prefix,count=1)
        if n!=1: fail('INVALID_PROGRAM','C project registry layout')
        prefix=prefix.replace('void project_release(Project *p) { if(!p) return;', 'void project_release(Project *p) { if(!p) return; _jsHostRelease(p);',1)
        lines=prefix.splitlines()
        for i,line in enumerate(lines):
            if 'Project *newProject(' in line and 'return p; }' in line:
                lines[i]=line.replace('return p; }','_jsHostRegister(p); return p; }',1);break
        else: fail('INVALID_PROGRAM','C project registration layout')
        prefix='\n'.join(lines)+'\n'
        tag=lambda k:cs(repr(Type(k)))
        api.extend([
          link+'uint64_t projectJSContext(Project *p) { for(JSHostProject *r=_jsHostProjects;r;r=r->next) if(r->project==p && r->project->ctx.project==r->project) return r->id; return 0; }',
          link+'bool projectJSNewSymbol(uint64_t id,const Text *description,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; Dynamic *d; if(!description) d=_dynamic_box(c,'+tag('jsundefined')+',_zero()); else { if(description->size>1000000 || (description->size && !description->units)) return false; for(size_t i=0;i<description->size;i++) if(description->units[i]>65535u) return false; d=_dynamic_box(c,'+tag('text')+',_value_t(_new_text(c,description->units,description->size))); } Dynamic *s=_js_symbol_new(c,d); return !c->error && _jsHostStore(p,s,out); }',
          link+'bool projectJSIteratorSymbol(uint64_t id,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; Dynamic *s=_js_symbol_iterator(c); return !c->error && _jsHostStore(p,s,out); }',
          link+'bool projectJSConfigureGlobalThis(uint64_t id,JSHostHandle object) { JSHostProject *p=_jsHostProject(id); Dynamic *v=_jsHostResolve(p,object); if(!p || !v) return false; Context *c=&p->project->ctx; if(c->js_realm_used || c->js_global_this) return false; c->error=NULL; c->exception=NULL; if(_js_kind(c,v)!=3 || c->error) return false; c->js_global_this=v; return true; }',
          link+'bool projectJSNewObject(uint64_t id,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; JSObj *o=_js_object_new(c), *proto=_js_object_default_prototype(c); if(c->error || !o || !proto) return false; Dynamic *parent=_dynamic_box(c,'+tag('jsobject')+',_value_j(proto)); _js_set_prototype(c,o,parent); Dynamic *value=_dynamic_box(c,'+tag('jsobject')+',_value_j(o)); return !c->error && _jsHostStore(p,value,out); }',
          link+'bool projectJSBootstrapGlobalThis(uint64_t id,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out || p->project->ctx.js_realm_used || p->project->ctx.js_global_this) return false; if(!projectJSNewObject(id,out)) return false; Dynamic *d=_jsHostResolve(p,*out); Context *c=&p->project->ctx; uint32_t units[]={103,108,111,98,97,108,84,104,105,115}; Text key={10,units}; _js_object_define_data_descriptor(c,d->value.data.j,&key,d,true,false,true); if(c->error) return false; uint32_t u[]={117,110,100,101,102,105,110,101,100}; Text undefined_key={9,u}; Dynamic *undefined_value=_dynamic_box(c,'+tag('jsundefined')+',_zero()); if(c->error) return false; _js_object_define_data_descriptor(c,d->value.data.j,&undefined_key,undefined_value,false,false,false); if(c->error) return false; uint32_t nan_units[]={78,97,78}, inf_units[]={73,110,102,105,110,105,116,121}; Text nan_key={3,nan_units}, inf_key={8,inf_units}; Dynamic *nan_value=_dynamic_box(c,'+tag('f64')+',_value_d(UINT64_C(0x7ff8000000000000))); Dynamic *inf_value=_dynamic_box(c,'+tag('f64')+',_value_d(UINT64_C(0x7ff0000000000000))); if(c->error) return false; _js_object_define_data_descriptor(c,d->value.data.j,&nan_key,nan_value,false,false,false); if(c->error) return false; _js_object_define_data_descriptor(c,d->value.data.j,&inf_key,inf_value,false,false,false); if(c->error) return false; uint32_t object_units[]={79,98,106,101,99,116}, symbol_units[]={83,121,109,98,111,108}; Text object_key={6,object_units}, symbol_key={6,symbol_units}; Dynamic *object_fn=_js_intrinsic_callable(c,"Object"), *symbol_fn=_js_intrinsic_callable(c,"Symbol"); if(c->error) return false; _js_object_define_data_descriptor(c,d->value.data.j,&object_key,object_fn,true,false,true); if(c->error) return false; _js_object_define_data_descriptor(c,d->value.data.j,&symbol_key,symbol_fn,true,false,true); if(c->error) return false; JSObj *ro=_js_object_new(c); JSObj *proto=_js_object_default_prototype(c); if(c->error) return false; _js_set_prototype(c,ro,_dynamic_box(c,'+tag('jsobject')+',_value_j(proto))); uint32_t reflect_units[]={82,101,102,108,101,99,116}; Text reflect_key={7,reflect_units}; const char *reflect_names[]={"apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"}; for(size_t i=0;i<13;i++) { const char *name=reflect_names[i]; size_t n=strlen(name); uint32_t chars[32]; char builtin[40]="Reflect."; for(size_t j=0;j<n;j++) chars[j]=(unsigned char)name[j]; memcpy(builtin+8,name,n+1); const Text *key=_new_text(c,chars,n); Dynamic *fn=_js_intrinsic_callable(c,builtin); if(c->error) return false; _js_object_define_data_descriptor(c,ro,key,fn,true,false,true); if(c->error) return false; } Dynamic *reflect_text=_dynamic_box(c,'+tag('text')+',_value_t(_new_text(c,reflect_units,7))); _js_object_update_property_data_descriptor(c,ro,_js_symbol_well_known(c,"toStringTag"),reflect_text,true,0,0,1); Dynamic *reflect=_dynamic_box(c,'+tag('jsobject')+',_value_j(ro)); if(c->error) return false; _js_object_define_data_descriptor(c,d->value.data.j,&reflect_key,reflect,true,false,true); if(c->error) return false; return projectJSConfigureGlobalThis(id,*out); }',
          link+'bool projectJSBool(uint64_t id,bool value,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; Dynamic *v=_dynamic_box(c,'+tag('bool')+',_value_b(value)); return !c->error && _jsHostStore(p,v,out); }',
          link+'bool projectJSText(uint64_t id,const Text *value,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out || !value || value->size>1000000 || (value->size && !value->units)) return false; for(size_t i=0;i<value->size;i++) if(value->units[i]>65535u) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; Dynamic *v=_dynamic_box(c,'+tag('text')+',_value_t(_new_text(c,value->units,value->size))); return !c->error && _jsHostStore(p,v,out); }',
          link+'bool projectJSGet(uint64_t id,JSHostHandle object,JSHostHandle key,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); Dynamic *o=_jsHostResolve(p,object), *k=_jsHostResolve(p,key); if(!p || !o || !k || !out) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; if(_js_kind(c,o)!=3) return false; Dynamic *v=_js_object_get_property(c,o->value.data.j,k); return !c->error && _jsHostStore(p,v,out); }',
          link+'bool projectJSHas(uint64_t id,JSHostHandle object,JSHostHandle key,bool own,bool *out) { JSHostProject *p=_jsHostProject(id); Dynamic *o=_jsHostResolve(p,object), *k=_jsHostResolve(p,key); if(!p || !o || !k || !out) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; if(_js_kind(c,o)!=3) return false; bool value=_js_object_has_property(c,o->value.data.j,k,own); if(c->error) return false; *out=value; return true; }',
          link+'bool projectJSSet(uint64_t id,JSHostHandle object,JSHostHandle key,JSHostHandle value,bool define) { JSHostProject *p=_jsHostProject(id); Dynamic *o=_jsHostResolve(p,object), *k=_jsHostResolve(p,key), *v=_jsHostResolve(p,value); if(!p || !o || !k || !v) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; if(_js_kind(c,o)!=3) return false; _js_object_set_property(c,o->value.data.j,k,v,define); return !c->error; }',
          link+'bool projectJSDelete(uint64_t id,JSHostHandle object,JSHostHandle key,bool *out) { JSHostProject *p=_jsHostProject(id); Dynamic *o=_jsHostResolve(p,object), *k=_jsHostResolve(p,key); if(!p || !o || !k || !out) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; if(_js_kind(c,o)!=3) return false; bool value=_js_object_delete_property(c,o->value.data.j,k); if(c->error) return false; *out=value; return true; }',
          link+'bool projectJSResult(uint64_t id,Result result,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out || result.project_id!=id || result.error || result.value.tag!=11 || !result.value.data.y) return false; Dynamic *d=p->project->ctx.dynamics; while(d && d!=result.value.data.y) d=d->next; return d && _jsHostStore(p,d,out); }',
          link+'bool projectJSReadBool(uint64_t id,JSHostHandle value,bool *out) { JSHostProject *p=_jsHostProject(id); Dynamic *v=_jsHostResolve(p,value); if(!p || !v || !out) return false; Context *c=&p->project->ctx; c->error=NULL; c->exception=NULL; if(_js_kind(c,v)!=4) return false; *out=v->value.data.b; return true; }'])
    if shared_js:
        collection_cases=' '.join('if(container=='+str(container_id)+' && element=='+str(element_id)+') return nullable ? '+cs(repr(Type(container,nullable=True,element=Type(kind))))+' : '+cs(repr(Type(container,element=Type(kind))))+';' for container,container_id,kinds in (('array',1,(('bool',1),('i32',2),('i64',3),('f64',9),('dynamic',11))),('dict',2,(('bool',1),('i32',2),('i64',3),('unicode',5),('f64',9),('dynamic',11)))) for kind,element_id in kinds)
        api.append('static const char *_projectDynamicCollectionTag(int container,int element,bool nullable) { '+collection_cases+' return NULL; }')
        api.append('static bool _projectDynamicCollection(JSHostProject *p,Dynamic *d,int container,void **out) { if(!p || !d || !out) return false; Context *c=&p->project->ctx; int element; void *value; if(container==1) { if(d->value.tag!=7) return false; Arr *a=c->arrays; while(a && a!=d->value.data.a) a=a->next; if(!a) return false; element=a->tag; value=a; } else if(container==2) { if(d->value.tag!=10) return false; Dict *x=c->dictionaries; while(x && x!=d->value.data.m) x=x->next; if(!x) return false; element=x->tag; value=x; } else return false; const char *a=_projectDynamicCollectionTag(container,element,false), *b=_projectDynamicCollectionTag(container,element,true); if(!a || !b || (strcmp(d->tag,a)!=0 && strcmp(d->tag,b)!=0)) return false; *out=value; return true; }')
        api.append('static bool _projectDynamicItem(JSHostProject *p,Value item,Value *scalar,JSHostHandle *nested) { if(!p || !scalar || item.tag==5) return false; if(item.tag==11) { if(!nested || !item.data.y) return false; Dynamic *d=p->project->ctx.dynamics; while(d && d!=item.data.y) d=d->next; if(!d || !_jsHostStore(p,d,nested)) return false; *scalar=_zero(); return true; } *scalar=item; if(nested) { nested->project=0; nested->value=0; } return true; }')
        api.extend([
          link+'bool projectDynamicArrayNew(uint64_t id,int tag,const Value *items,size_t count,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out || tag==11) return false; const char *t=_projectDynamicCollectionTag(1,tag,false); if(!t) return false; Arr *a=newArray(p->project,tag,items,count); if(!a) return false; Dynamic *d=_dynamic_box(&p->project->ctx,t,_value_a(a)); return _jsHostStore(p,d,out); }',
          link+'bool projectDynamicDictionaryNew(uint64_t id,int tag,const Text *keys,const Value *items,size_t count,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out || tag==11) return false; const char *t=_projectDynamicCollectionTag(2,tag,false); if(!t) return false; Dict *x=newDictionary(p->project,tag,keys,items,count); if(!x) return false; Dynamic *d=_dynamic_box(&p->project->ctx,t,_value_m(x)); return _jsHostStore(p,d,out); }',
          link+'bool projectDynamicArrayNewHandles(uint64_t id,const JSHostHandle *items,size_t count,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out || count>1000000 || (count && !items)) return false; Value *values=count ? (Value*)malloc(count*sizeof(Value)) : NULL; if(count && !values) return false; for(size_t i=0;i<count;i++) { Dynamic *d=_jsHostResolve(p,items[i]); if(!d) { free(values); return false; } values[i]=_value_y(d); } Arr *a=newArray(p->project,11,values,count); free(values); if(!a) return false; Dynamic *d=_dynamic_box(&p->project->ctx,_projectDynamicCollectionTag(1,11,false),_value_a(a)); return _jsHostStore(p,d,out); }',
          link+'bool projectDynamicDictionaryNewHandles(uint64_t id,const Text *keys,const JSHostHandle *items,size_t count,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out || count>1000000 || (count && (!keys || !items))) return false; Value *values=count ? (Value*)malloc(count*sizeof(Value)) : NULL; if(count && !values) return false; for(size_t i=0;i<count;i++) { Dynamic *d=_jsHostResolve(p,items[i]); if(!d) { free(values); return false; } values[i]=_value_y(d); } Dict *x=newDictionary(p->project,11,keys,values,count); free(values); if(!x) return false; Dynamic *d=_dynamic_box(&p->project->ctx,_projectDynamicCollectionTag(2,11,false),_value_m(x)); return _jsHostStore(p,d,out); }',
          link+'bool projectDynamicCollectionNull(uint64_t id,int container,int tag,JSHostHandle *out) { JSHostProject *p=_jsHostProject(id); if(!p || !out) return false; const char *t=_projectDynamicCollectionTag(container,tag,true); if(!t) return false; Dynamic *d=_dynamic_box(&p->project->ctx,t,container==1 ? _value_a(NULL) : _value_m(NULL)); return _jsHostStore(p,d,out); }',
          link+'bool projectDynamicArrayItem(uint64_t id,JSHostHandle handle,size_t index,Value *scalar,JSHostHandle *nested) { JSHostProject *p=_jsHostProject(id); Dynamic *d=_jsHostResolve(p,handle); void *raw=NULL; if(!_projectDynamicCollection(p,d,1,&raw)) return false; Arr *a=(Arr*)raw; if(index>=a->size) return false; return _projectDynamicItem(p,a->values[index],scalar,nested); }',
          link+'bool projectDynamicCollectionInfo(uint64_t id,JSHostHandle handle,int container,int *tag,size_t *count) { JSHostProject *p=_jsHostProject(id); Dynamic *d=_jsHostResolve(p,handle); void *raw=NULL; if(!tag || !count || !_projectDynamicCollection(p,d,container,&raw)) return false; if(container==1) { Arr *a=(Arr*)raw; *tag=a->tag; *count=a->size; } else { Dict *x=(Dict*)raw; *tag=x->tag; *count=x->size; } return true; }',
          link+'bool projectDynamicDictionaryItem(uint64_t id,JSHostHandle handle,size_t index,uint32_t *key,size_t capacity,size_t *key_count,Value *scalar,JSHostHandle *nested) { JSHostProject *p=_jsHostProject(id); Dynamic *d=_jsHostResolve(p,handle); void *raw=NULL; if(!key_count || !_projectDynamicCollection(p,d,2,&raw)) return false; Dict *x=(Dict*)raw; if(index>=x->size) return false; const Text *k=x->entries[index].key; *key_count=k->size; if(capacity<k->size || (k->size && !key) || !_projectDynamicItem(p,x->entries[index].value,scalar,nested)) return false; if(k->size) memcpy(key,k->units,k->size*sizeof(uint32_t)); return true; }',
          link+'bool projectDynamicDictionaryKey(uint64_t id,JSHostHandle handle,size_t index,uint32_t *units,size_t capacity,size_t *count) { JSHostProject *p=_jsHostProject(id); Dynamic *d=_jsHostResolve(p,handle); void *raw=NULL; if(!count || !_projectDynamicCollection(p,d,2,&raw)) return false; Dict *x=(Dict*)raw; if(index>=x->size) return false; const Text *v=x->entries[index].key; *count=v->size; if(capacity<v->size || (v->size && !units)) return false; if(v->size) memcpy(units,v->units,v->size*sizeof(uint32_t)); return true; }',
          link+'bool projectDynamicDictionaryUnicode(uint64_t id,JSHostHandle handle,size_t index,uint32_t *units,size_t capacity,size_t *count) { JSHostProject *p=_jsHostProject(id); Dynamic *d=_jsHostResolve(p,handle); void *raw=NULL; if(!count || !_projectDynamicCollection(p,d,2,&raw)) return false; Dict *x=(Dict*)raw; if(index>=x->size || x->entries[index].value.tag!=5 || !x->entries[index].value.data.u) return false; const Text *v=x->entries[index].value.data.u; *count=v->size; if(capacity<v->size || (v->size && !units)) return false; if(v->size) memcpy(units,v->units,v->size*sizeof(uint32_t)); return true; }'])
    if unsigned_slice:
        registry=r"""typedef struct SliceValueRecord { uint64_t id; Value value; struct SliceValueRecord *next; } SliceValueRecord; typedef struct SliceProjectRecord { uint64_t id; Project *project; size_t count; SliceValueRecord *values; struct SliceProjectRecord *next; } SliceProjectRecord;
static SliceProjectRecord *_sliceProjects=NULL; static uint64_t _sliceSerial=0;
static bool _sliceRegister(Project *p) { if(!p || _sliceSerial==UINT64_MAX) return false; SliceProjectRecord *r=(SliceProjectRecord*)malloc(sizeof *r); if(!r) return false; r->id=++_sliceSerial; r->project=p; r->count=0; r->values=NULL; r->next=_sliceProjects; _sliceProjects=r; return true; }
static void _sliceRelease(Project *p) { SliceProjectRecord **r=&_sliceProjects; while(*r && (*r)->project!=p) r=&(*r)->next; if(*r) { SliceProjectRecord *old=*r; *r=old->next; SliceValueRecord *v=old->values; while(v) { SliceValueRecord *next=v->next; free(v); v=next; } free(old); } }
static Project *_sliceProject(uint64_t id) { for(SliceProjectRecord *r=_sliceProjects;r;r=r->next) if(r->id==id) return r->project; return NULL; }
static uint64_t _sliceStoreValue(Project *p,Value value) { SliceProjectRecord *record=_sliceProjects; while(record && record->project!=p) record=record->next; if(!record || record->count>=1000000 || _sliceSerial==UINT64_MAX || !(value.tag==6 || value.tag==7)) return 0; if(value.tag==6 && value.data.o) { Obj *o=p->ctx.objects; while(o && o!=value.data.o) o=o->next; if(!o || (o->owned_root && o->address_dead)) return 0; } if(value.tag==7 && value.data.a) { Arr *a=p->ctx.arrays; while(a && a!=value.data.a) a=a->next; if(!a) return 0; } SliceValueRecord *v=(SliceValueRecord*)malloc(sizeof *v); if(!v) return 0; v->id=++_sliceSerial; v->value=value; v->next=record->values; record->values=v; record->count++; return v->id; }
static bool _sliceResolveValue(uint64_t project,uint64_t handle,Value *out) { if(!out || !handle) return false; for(SliceProjectRecord *r=_sliceProjects;r;r=r->next) if(r->id==project) { for(SliceValueRecord *v=r->values;v;v=v->next) if(v->id==handle) { *out=v->value; return true; } return false; } return false; }"""
        prefix=prefix.replace('bool borrowed; uint64_t project_id; } Result;', 'bool borrowed; uint64_t project_id; uint64_t slice_value; } Result;').replace('bool borrowed; } Result;', 'bool borrowed; uint64_t slice_value; } Result;')
        prefix,n=re.subn(r'(typedef struct \{ Context ctx; Value slots\[\d+\]; \} Project;)',lambda m:m.group(1)+'\n'+registry,prefix,count=1)
        if n!=1: fail('INVALID_PROGRAM','C slice registry layout')
        prefix=prefix.replace('void project_release(Project *p) { if(!p) return;', 'void project_release(Project *p) { if(!p) return; _sliceRelease(p);',1)
        api.append('static bool _sliceResultFieldIndex(const char *kind,const char *field,size_t *index) {')
        for cid,fields in sorted(classes.items()):
            for index,(name,t) in enumerate(fields.items()):
                if t.kind in ('ref','array'):
                    api.append('  if(strcmp(kind,'+cs(cid)+')==0 && strcmp(field,'+cs(name)+')==0) { *index='+str(index)+'; return true; }')
        api.append('  return false; }')
        api.append('static bool _sliceResultScalarFieldIndex(const char *kind,const char *field,size_t *index) {')
        for cid,fields in sorted(classes.items()):
            for index,(name,t) in enumerate(fields.items()):
                if t.kind in ('bool','i32','i64','f64'):
                    api.append('  if(strcmp(kind,'+cs(cid)+')==0 && strcmp(field,'+cs(name)+')==0) { *index='+str(index)+'; return true; }')
        api.append('  return false; }')
        api.append('static bool _sliceResultRefFieldValid(const char *kind,const char *field,Value value) {')
        for cid,fields in sorted(classes.items()):
            for name,t in fields.items():
                condition=None
                if t.kind=='ref':
                    allowed=[child for child in classes if t.nominal in class_mro[child]]
                    kinds=' || '.join('strcmp(value.data.o->kind,'+cs(child)+')==0' for child in allowed) or 'false'
                    condition='value.tag==6 && ('+('!value.data.o || ' if t.nullable else '')+'(value.data.o && !(value.data.o->owned_root && value.data.o->address_dead) && ('+kinds+')))'
                elif t.kind=='array' and not t.element.nullable and t.element.kind in ('bool','i32','i64','bigint','f64'):
                    tag={'bool':1,'i32':2,'i64':3,'bigint':8,'f64':9}[t.element.kind]
                    condition='value.tag==7 && ('+('!value.data.a || ' if t.nullable else '')+'(value.data.a && value.data.a->tag=='+str(tag)+'))'
                if condition:
                    api.append('  if(strcmp(kind,'+cs(cid)+')==0 && strcmp(field,'+cs(name)+')==0) return '+condition+';')
        api.extend(['  return false; }',
          link+'bool projectResultRelease(uint64_t project,uint64_t handle) { if(!handle) return false; for(SliceProjectRecord *r=_sliceProjects;r;r=r->next) if(r->id==project) { SliceValueRecord **slot=&r->values; while(*slot && (*slot)->id!=handle) slot=&(*slot)->next; if(!*slot) return false; SliceValueRecord *old=*slot; *slot=old->next; free(old); r->count--; return true; } return false; }',
          link+'bool projectResultKind(uint64_t project,uint64_t handle,int *tag,bool *is_null) { Value v; if(!tag || !is_null || !_sliceResolveValue(project,handle,&v)) return false; *tag=v.tag; *is_null=v.tag==6 ? v.data.o==NULL : v.data.a==NULL; return true; }',
          link+'bool projectResultObjectField(uint64_t project,uint64_t handle,const char *field,uint64_t *output) { Value v; Project *p=_sliceProject(project); size_t index; if(!p || !field || !output || !_sliceResolveValue(project,handle,&v) || v.tag!=6 || !v.data.o || !_sliceResultFieldIndex(v.data.o->kind,field,&index) || index>=v.data.o->size || (v.data.o->owned_root && v.data.o->address_dead)) return false; Value child=v.data.o->fields[index]; uint64_t result=_sliceStoreValue(p,child); if(!result) return false; *output=result; return true; }',
          link+'bool projectResultObjectScalar(uint64_t project,uint64_t handle,const char *field,Value *output) { Value v; Project *p=_sliceProject(project); size_t index; if(!p || !field || !output || !_sliceResolveValue(project,handle,&v) || v.tag!=6 || !v.data.o || !_sliceResultScalarFieldIndex(v.data.o->kind,field,&index) || index>=v.data.o->size || (v.data.o->owned_root && v.data.o->address_dead)) return false; Value x=v.data.o->fields[index]; if(!(x.tag==1 || x.tag==2 || x.tag==3 || x.tag==9)) return false; *output=x; return true; }',
          link+'bool projectResultArrayRefItem(uint64_t project,uint64_t handle,size_t index,uint64_t *output) { Value v; Project *p=_sliceProject(project); if(!p || !output || !_sliceResolveValue(project,handle,&v) || v.tag!=7 || !v.data.a || index>=v.data.a->size) return false; uint64_t result=_sliceStoreValue(p,v.data.a->values[index]); if(!result) return false; *output=result; return true; }',
          link+'bool projectResultArrayScalar(uint64_t project,uint64_t handle,size_t index,Value *output) { Value v; if(!output || !_sliceResolveValue(project,handle,&v) || v.tag!=7 || !v.data.a || index>=v.data.a->size) return false; Value x=v.data.a->values[index]; if(!(x.tag==1 || x.tag==2 || x.tag==3 || x.tag==9)) return false; *output=x; return true; }',
          link+'bool projectResultObjectRefWrite(uint64_t project,uint64_t handle,const char *field,uint64_t child_handle) { Value v,child; Project *p=_sliceProject(project); size_t index; if(!p || !field || !_sliceResolveValue(project,handle,&v) || v.tag!=6 || !v.data.o || !_sliceResolveValue(project,child_handle,&child) || !_sliceResultFieldIndex(v.data.o->kind,field,&index) || index>=v.data.o->size || !_sliceResultRefFieldValid(v.data.o->kind,field,child)) return false; p->ctx.error=NULL; _store(&p->ctx,v.data.o,index,field,child); return !p->ctx.error; }',
          link+'bool projectResultObjectScalarWrite(uint64_t project,uint64_t handle,const char *field,Value value) { Value v; Project *p=_sliceProject(project); size_t index; if(!p || !field || !_sliceResolveValue(project,handle,&v) || v.tag!=6 || !v.data.o || !_sliceResultScalarFieldIndex(v.data.o->kind,field,&index) || index>=v.data.o->size || value.tag!=v.data.o->fields[index].tag || !(value.tag==1 || value.tag==2 || value.tag==3 || value.tag==9)) return false; p->ctx.error=NULL; _store(&p->ctx,v.data.o,index,field,value); return !p->ctx.error; }',
          link+'bool projectResultArrayScalarWrite(uint64_t project,uint64_t handle,size_t index,Value value) { Value v; Project *p=_sliceProject(project); if(!p || !_sliceResolveValue(project,handle,&v) || v.tag!=7 || !v.data.a || index>=v.data.a->size || value.tag!=v.data.a->tag || !(value.tag==1 || value.tag==2 || value.tag==3 || value.tag==9)) return false; p->ctx.error=NULL; _array_store(&p->ctx,v.data.a,(int32_t)index,value); return !p->ctx.error; }',
          link+'bool projectResultArrayBigintWrite(uint64_t project,uint64_t handle,size_t index,const char *text) { Value v; Project *p=_sliceProject(project); if(!p || !text || !_sliceResolveValue(project,handle,&v) || v.tag!=7 || !v.data.a || v.data.a->tag!=8 || index>=v.data.a->size) return false; size_t n=0; while(n<=20 && text[n]) { if(text[n]<48 || text[n]>57) return false; n++; } if(n==0 || n>20) return false; mpz_t z; mpz_init(z); bool valid=mpz_set_str(z,text,10)==0; if(valid) { BigInt value; mpz_init(value.value); mpz_set(value.value,z); Value x=_value_z(&value); valid=_unsignedRangeAllows(&p->ctx,v.data.a,index,x); if(valid) { p->ctx.error=NULL; _array_store(&p->ctx,v.data.a,(int32_t)index,x); valid=!p->ctx.error; } mpz_clear(value.value); } mpz_clear(z); return valid; }',
          link+'bool projectResultArrayLength(uint64_t project,uint64_t handle,size_t *length) { Value v; if(!length || !_sliceResolveValue(project,handle,&v) || v.tag!=7 || !v.data.a) return false; *length=v.data.a->size; return true; }',
          link+'bool projectResultBigintItem(uint64_t project,uint64_t handle,size_t index,char *out,size_t capacity,size_t *needed) { Value v; if(!needed || !_sliceResolveValue(project,handle,&v) || v.tag!=7 || !v.data.a || v.data.a->tag!=8 || index>=v.data.a->size) return false; Value item=v.data.a->values[index]; if(item.tag!=8 || !item.data.z) return false; char text[4100]; mpz_get_str(text,10,item.data.z->value); size_t n=strlen(text)+1; *needed=n; if(!out || capacity<n) return false; memcpy(out,text,n); return true; }'])
        api.append('static bool _sliceAccess(Project *p,int index,size_t item,Arr **array,size_t *offset) { if(!p || index<0 || p->slots[index].tag!=6 || !_sliceBind(&p->ctx,index,p->slots[index].data.o)) return false; Obj *o=p->slots[index].data.o; switch(index) {')
        for index,d in enumerate(manifest['globals']):
            if not d.get('constraint','').startswith('unsigned-slice:'): continue
            fields=list(classes[d['type']['nominal']]);data=fields.index('data');length=fields.index('length');off=fields.index('offset')
            api.append('  case '+str(index)+': if(item >= (size_t)o->fields['+str(length)+'].data.i) return false; *array=o->fields['+str(data)+'].data.a; *offset=(size_t)o->fields['+str(off)+'].data.i+item; return true;')
        api.extend(['  default:return false; } }',
          link+'uint64_t projectUnsignedContext(Project *p) { for(SliceProjectRecord *r=_sliceProjects;r;r=r->next) if(r->project==p) return r->id; return 0; }',
          link+'bool projectUnsignedRead(uint64_t id,const char *name,size_t item,char *out,size_t capacity,size_t *needed) { Project *p=_sliceProject(id); if(!p || !name || !needed) return false; int index=_globalIndex(name); Arr *a=NULL; size_t offset=0; if(!_sliceAccess(p,index,item,&a,&offset)) return false; Value v=a->values[offset]; if(v.tag!=8 || !v.data.z) return false; char text[64]; mpz_get_str(text,10,v.data.z->value); size_t n=strlen(text)+1; *needed=n; if(!out || capacity<n) return false; memcpy(out,text,n); return true; }',
          link+'bool projectUnsignedWrite(uint64_t id,const char *name,size_t item,const char *text) { Project *p=_sliceProject(id); if(!p || !name || !text) return false; int index=_globalIndex(name); Arr *a=NULL; size_t offset=0; if(!_sliceAccess(p,index,item,&a,&offset)) return false; size_t n=0; while(n<=20 && text[n]) { if(text[n]<48 || text[n]>57) return false; n++; } if(n==0 || n>20) return false; mpz_t z; mpz_init(z); bool valid=mpz_set_str(z,text,10)==0; if(valid) { BigInt value; mpz_init(value.value); mpz_set(value.value,z); Value v=_value_z(&value); valid=_unsignedRangeAllows(&p->ctx,a,offset,v); if(valid) { p->ctx.error=NULL; _array_store(&p->ctx,a,(int32_t)offset,v); valid=!p->ctx.error; } mpz_clear(value.value); } mpz_clear(z); return valid; }',
          link+'bool projectUnsignedReplace(uint64_t id,const char *name,const char *const *values,size_t count,bool is_nil) { Project *p=_sliceProject(id); if(!p || !name) return false; int index=_globalIndex(name); if(index<0 || p->slots[index].tag!=6) return false; SliceInitial initial={count,is_nil,values}; p->ctx.error=NULL; Obj *o=_sliceConstruct(&p->ctx,index,&initial); if(!o || p->ctx.error) return false; _globalWrite(&p->ctx,name,_value_o(o)); return !p->ctx.error; }'])
    if unsigned_slice:
        for key,public in names.items():
            types=entry_inputs[key]
            if key in internal_entries or not any(t.kind in ('ref','array') for t in types) or any(t.kind not in ('bool','i32','i64','f64','bigint','ref','array') for t in types): continue
            checks=[];args=[];init=[];big_cleanup=[];has_big=any(t.kind=='bigint' for t in types);tag_map={'bool':(1,'b'),'i32':(2,'i'),'i64':(3,'l'),'f64':(9,'d'),'ref':(6,'o'),'array':(7,'a')}
            for i,t in enumerate(types):
                if t.kind=='bigint':
                    checks.append('  if(!bigints || !bigints['+str(i)+']) return bad; { const char *s=bigints['+str(i)+']; if(*s==45) s++; size_t n=0; while(n<=4096 && s[n]) { if(s[n]<48 || s[n]>57) return bad; n++; } if(!n || n>4096) return bad; }')
                    init.append('  BigInt big'+str(i)+'; mpz_init(big'+str(i)+'.value); if(mpz_set_str(big'+str(i)+'.value,bigints['+str(i)+'],10)!=0) abort();')
                    big_cleanup.append('  mpz_clear(big'+str(i)+'.value);');args.append('&big'+str(i));continue
                tag,field=tag_map[t.kind]
                if t.kind in ('ref','array'):
                    checks.append('  Value arg'+str(i)+'; if(!_sliceResolveValue(id,handles['+str(i)+'],&arg'+str(i)+') || arg'+str(i)+'.tag!='+str(tag)+') return bad;')
                    args.append('arg'+str(i)+'.data.'+field)
                else:
                    checks.append('  if(values['+str(i)+'].tag!='+str(tag)+') return bad;');args.append('values['+str(i)+'].data.'+field)
            suffix='_handles_big' if has_big else '_handles';extra=',const char *const *bigints' if has_big else ''
            call=public+'('+', '.join(args+['p'])+')'
            result=('  Result result='+call+';\n'+'\n'.join(big_cleanup)+'\n  return result;' if has_big else '  return '+call+';')
            api.append(link+'Result '+public+suffix+'(uint64_t id,const Value *values,const uint64_t *handles'+extra+',size_t count) { Result bad={"INVALID_INPUT",_zero(),NULL,0,NULL,false}; Project *p=_sliceProject(id); if(!p || count!='+str(len(types))+' || (count && (!values || !handles))) return bad;\n'+'\n'.join(checks+init)+'\n'+result+' }')
    realm_body=('  if(!failure) return NULL; memset(failure,0,sizeof *failure);\n')+('\n'.join(declarations)+'\n' if declarations else '')+('  Value values[]={'+', '.join(values)+'}; Project *p=newProject(values,'+str(len(values))+');' if values else '  Project *p=newProject(NULL,0);')+'\n'+'\n'.join(cleanup)+'\n  if(!p) return NULL;\n  if(setup && !setup(p,user)) { Result bad={"INVALID_GLOBAL", _zero(), NULL, 0, NULL, false}; *failure=bad; project_release(p); return NULL; }\n'+'\n'.join(startup)+'\n  return p;'
    if guard_lifecycle: realm_body=realm_body.replace('  if(!p) return NULL;\n','  if(!p) return NULL; p->ctx.initialization_state=1;\n',1).replace('  return p;','  p->ctx.initialization_state=0; return p;',1)
    if unsigned_slice: realm_body=realm_body.replace('  if(!p) return NULL;', '  if(!p) return NULL; if(!_sliceRegister(p)) { project_release(p); return NULL; }',1)
    init='\n'+link+'Project *newInitializedProjectWithRealm(Result *failure,bool (*setup)(Project*,void*),void *user) {\n'+realm_body+'\n}\n'+link+'Project *newInitializedProject('+('Result *failure' if startup else 'void')+') { '+('return newInitializedProjectWithRealm(failure,NULL,NULL);' if startup else 'Result ignored={0}; return newInitializedProjectWithRealm(&ignored,NULL,NULL);')+' }\n' 
    return {'source':prefix+'\n'.join(parts)+'\n'.join(api)+init,'public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
