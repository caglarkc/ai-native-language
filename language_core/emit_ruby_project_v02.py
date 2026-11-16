"""Experimental Ruby multi-entry source using one shared project heap."""
import hashlib
import copy
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_ruby_v02 import emit_ruby
from .schema_v02 import materialize
from .values_v02 import Type


def emit_ruby_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);parts=[];names={};shared_header=None
    from .effects_v02 import project_effect_manifests
    _,effect_union=project_effect_manifests(collection)
    effect_manifest=effect_union if effect_union['effects'] else None
    if effect_manifest is not None and collection.get('initializers') and not guard_lifecycle: fail('UNSUPPORTED_FEATURE','Ruby effect initializer requires private lifecycle entries')
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];public='Program_'+hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            source=emit_ruby(program,global_manifest=manifest,effect_manifest=effect_manifest,_allow_extra_effects=effect_manifest is not None,_owned_aggregate=owned,_callback_graph=graph,_unsigned_slice_project=True)
            if source.count('class Program\n')!=1: fail('INVALID_PROGRAM','Ruby emitter layout')
            header,body=source.split('class Program\n',1)
            if shared_header is None: shared_header=header
            elif shared_header!=header: fail('INCOMPATIBLE_BUNDLE','Ruby runtime mismatch')
            if module['name']+'::'+entry['name'] in internal_entries:
                marker='@heap.js_mark_realm_used'
                if body.count(marker)!=1: fail('INVALID_PROGRAM','Ruby script initializer layout')
                body=body.replace(marker,'@heap.js_mark_realm_used; @heap.js_claim_script_initializer',1)
            elif guard_lifecycle:
                marker='@project_state=project_state; @heap=project_state.heap;'
                if body.count(marker)!=1: fail('INVALID_PROGRAM','Ruby project lifecycle layout')
                body=body.replace(marker,'raise "CONFLICT: project initialization unavailable" unless project_state.initialization_state==0; '+marker,1)
            parts.append('class '+public+'\n'+body);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key='['+', '.join(str(x) for x in name.encode('utf-8'))+'].pack("C*").force_encoding("UTF-8")'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='f64': expression='FloatValue.new('+str(value.bits)+')'
        elif kind=='bytes': expression='['+', '.join(str(x) for x in value.units)+']'
        elif kind=='unicode': expression='['+', '.join(str(x) for x in value.points)+']'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='Dynamic.new('+repr(repr(Type(value.type.kind)))+',nil).freeze'
        elif kind in ('i32','i64','bigint'): expression=str(value)
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression='{"kind"=>'+repr(value['kind'])+',"values"=>['+', '.join(value.get('values',[]))+']}'
        else: fail('UNSUPPORTED_FEATURE','Ruby project global initializer')
        values.append(key+' => '+expression)
    def rb(value): return '['+', '.join(str(x) for x in value.encode('utf-8'))+'].pack("C*").force_encoding("UTF-8")'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    api=['  def self.new_object(state,kind,fields)', '    raise ArgumentError unless fields.instance_of?(Hash)']
    allowed=[]
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode','ref','array') or t.nullable and t.kind!='ref' or t.kind=='array' and (t.element.kind!='bigint' or t.element.nullable) for t in fields.values()): continue
        allowed.append(cid);keys=', '.join(rb(name) for name in fields)
        api.append('    if kind=='+rb(cid)+'; raise ArgumentError unless fields.keys.sort==['+keys+'].sort; values={};')
        for name,t in fields.items():
            if t.kind=='ref':
                allowed_types=[child for child in classes if t.nominal in class_mro[child]];value='fields.fetch('+rb(name)+')'
                expression='('+value+'.nil? ? nil : state.resolve_object('+value+',['+', '.join(rb(child) for child in allowed_types)+']))' if t.nullable else 'state.resolve_object('+value+',['+', '.join(rb(child) for child in allowed_types)+'])'
            elif t.kind=='array': expression='state.resolve_array(fields.fetch('+rb(name)+'),'+rb(t.element.kind)+')'
            else: expression='state.check(fields.fetch('+rb(name)+'),['+rb(t.kind)+',false])'
            api.append('      values['+rb(name)+']='+expression)
        api.append('      return state.wrap_object(state.heap.allocate(kind,values)); end')
    api.extend(['    raise ArgumentError, "unsupported object class"','  end', '  def self.object_fields(state,token)', '    obj=state.resolve_object(token,['+', '.join(rb(cid) for cid in allowed)+']); state.heap.check_owned_alive(obj); obj.fields.transform_values { |value| state.heap.owns_object?(value) ? state.wrap_object(value) : state.heap.owns_array?(value) ? state.wrap_array(value) : state.dynamic_collection?(value) ? state.wrap_dynamic_collection(value) : value.instance_of?(Array) ? value.dup : value }', '  end'])
    reference_cases=', '.join(rb(cid)+'=>['+', '.join(rb(child) for child in classes if cid in class_mro[child])+']' for cid in classes)
    nominal_tags=', '.join(rb(cid)+'=>'+rb(repr(Type('ref',cid))) for cid in classes)
    api.extend(['  def self.dynamic_object(state,handle,nominal)', '    refs={'+reference_cases+'}; tags={'+nominal_tags+'}; raise ArgumentError unless refs.key?(nominal); object=state.resolve_object(handle,refs[nominal]); state.check(Dynamic.new(tags[nominal],object),["dynamic",false])', '  end'])
    for container,kinds in (('array',('bool','i32','i64','bigint','f64','dynamic')),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'))):
        label='array' if container=='array' else 'dictionary'; resolve='resolve_array' if container=='array' else 'resolve_dict'; wrap='wrap_array' if container=='array' else 'wrap_dict'
        pairs=', '.join(rb(kind)+'=>['+rb(repr(Type(container,element=Type(kind))))+','+rb(repr(Type(container,nullable=True,element=Type(kind))))+']' for kind in kinds)
        api.extend(['  def self.dynamic_'+label+'(state,token,kind,nullable=false)', '    tags={'+pairs+'}; raise ArgumentError unless tags.key?(kind) && (nullable.equal?(true) || nullable.equal?(false)) && (nullable || !token.nil?); value=token.nil? ? nil : state.'+resolve+'(token,kind); state.wrap_dynamic_collection(Dynamic.new(tags[kind][nullable ? 1 : 0],value).freeze)', '  end', '  def self.dynamic_'+label+'_handle(state,value,kind)', '    tags={'+pairs+'}; raise ArgumentError unless tags.key?(kind); d=state.resolve_dynamic_collection(value); raise ArgumentError unless tags[kind].include?(d.tag); d.value.nil? ? nil : state.'+wrap+'(d.value'+(',kind' if container=='dict' else '')+')', '  end'])
    api.extend(['  def self.array_address(state,token,kind,offset=0)', '    raise ArgumentError unless ["bool","i32","i64","f64"].include?(kind) && offset.instance_of?(Integer); a=state.resolve_array(token,kind); state.wrap_address(state.heap.address_array(a,offset))', '  end', '  def self.field_address(state,token,kind,field)', '    o=state.resolve_object(token,['+', '.join(rb(cid) for cid in sorted(classes))+']);'])
    for cid,fields in sorted(classes.items()):
        for name,t in fields.items():
            if t.kind in ('bool','i32','i64','f64'): api.append('    return state.wrap_address(state.heap.address_field(o,field,kind)) if o.kind=='+rb(cid)+' && field=='+rb(name)+' && kind=='+rb(t.kind))
    api.extend(['    raise ArgumentError, "unsupported address field"','  end', '  def self.address_read(state,token,kind)', '    state.check(state.heap.address_load(state.resolve_address(token,kind)),[kind,false])', '  end', '  def self.address_write(state,token,kind,value)', '    state.heap.address_store(state.resolve_address(token,kind),state.check(value,[kind,false]))', '  end', '  def self.address_advance(state,token,kind,delta)', '    state.wrap_address(state.heap.address_add(state.resolve_address(token,kind),state.check(delta,["i64",false])))', '  end', '  def self.invalidate_address(state,token,kind)', '    pointer=state.resolve_address(token,kind); state.heap.address_check(pointer); state.heap.address_invalidate(pointer.base)', '  end', '  def self.invalidate_array_address_base(state,token,kind)', '    state.heap.address_invalidate(state.resolve_array(token,kind))', '  end', '  def self.invalidate_object_address_base(state,token)', '    state.heap.address_invalidate(state.resolve_object(token,['+', '.join(rb(cid) for cid in sorted(classes))+']))', '  end'])
    api.extend([
      '  def self.new_symbol_agent(max_entries=10000,max_units=1000000,max_unique=10000); SymbolAgent.new(max_entries,max_units,max_unique); end',
      '  def self.attach_symbol_agent(state,agent); raise ArgumentError unless state.respond_to?(:heap); state.heap.js_attach_symbol_agent(agent); end',
      '  def self.registered_javascript_symbol(state,key); raise ArgumentError unless state.respond_to?(:heap) && state.heap.js_symbol_agent && state.initialization_state==0; state.heap.js_registered_symbol(key); end',
      '  def self.import_registered_javascript_symbol(destination,source,symbol); raise ArgumentError unless destination.respond_to?(:heap) && source.respond_to?(:heap) && destination.initialization_state==0 && source.initialization_state==0 && destination.heap.js_symbol_agent && destination.heap.js_symbol_agent.equal?(source.heap.js_symbol_agent); destination.heap.js_registered_symbol(source.heap.js_registered_symbol_key(symbol)); end',
      '  def self.well_known_javascript_symbol(state,name); raise ArgumentError unless state.respond_to?(:heap) && state.heap.js_symbol_agent && state.initialization_state==0; name=="iterator" ? state.heap.js_symbol_iterator : state.heap.js_symbol_well_known(name); end',
      '  def self.import_javascript_symbol(destination,source,symbol); raise ArgumentError unless destination.respond_to?(:heap) && source.respond_to?(:heap) && destination.initialization_state==0 && source.initialization_state==0 && destination.heap.js_symbol_agent && destination.heap.js_symbol_agent.equal?(source.heap.js_symbol_agent); kind,data=source.heap.js_symbol_transfer_info(symbol); return symbol if destination.equal?(source); return destination.heap.js_registered_symbol(data) if kind==:registered; return well_known_javascript_symbol(destination,data) if kind==:well_known; origin=source.heap.js_symbol_origin(symbol); fresh=origin.nil?; origin ||= Object.new; old=destination.heap.js_origin_symbol(origin); return old if old; destination.heap.js_symbol_agent.intern_unique(fresh) { description=data.nil? ? Dynamic.new('+rb(repr(Type('jsundefined')))+',nil).freeze : Dynamic.new('+rb(repr(Type('text')))+',data.dup.freeze).freeze; local=destination.heap.js_symbol_new(description); source.heap.js_remember_symbol(origin,symbol) if fresh; destination.heap.js_remember_symbol(origin,local); local }; end',
      '  def self.new_js_symbol(state,description=nil); d=description.nil? ? Dynamic.new('+rb(repr(Type('jsundefined')))+',nil).freeze : Dynamic.new('+rb(repr(Type('text')))+',state.check(description,["text",false])).freeze; state.heap.js_symbol_new(d); end',
      '  def self.js_iterator_symbol(state); state.heap.js_symbol_iterator; end',
      '  def self.configure_js_global_this(state,value); state.heap.js_configure_global_this(value); end',
      '  def self.bootstrap_js_global_this(state); h=state.heap; raise "CONFLICT: JavaScript realm already used or configured" if h.js_realm_used_or_configured; d=new_js_object(state); h.js_object_define_data_descriptor(d.value,"globalThis".bytes,d,true,false,true); h.js_object_define_data_descriptor(d.value,"undefined".bytes,Dynamic.new('+rb(repr(Type('jsundefined')))+',nil).freeze,false,false,false); [["NaN",0x7ff8000000000000],["Infinity",0x7ff0000000000000]].each { |name,bits| h.js_object_define_data_descriptor(d.value,name.bytes,Dynamic.new('+rb(repr(Type('f64')))+',FloatValue.new(bits)).freeze,false,false,false) }; ["Object","Symbol"].each { |name| h.js_object_define_data_descriptor(d.value,name.bytes,h.js_intrinsic_callable(name),true,false,true) }; reflect=new_js_object(state); ["apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"].each { |name| h.js_object_define_data_descriptor(reflect.value,name.bytes,h.js_intrinsic_callable("Reflect."+name),true,false,true) }; h.js_object_update_property_data_descriptor(reflect.value,h.js_symbol_well_known("toStringTag"),Dynamic.new('+rb(repr(Type('text')))+',"Reflect".bytes.freeze).freeze,true,false,false,true); h.js_object_define_data_descriptor(d.value,"Reflect".bytes,reflect,true,false,true); configure_js_global_this(state,d); d; end',
      '  def self.revoke_js_clock(state); raise ArgumentError unless state.respond_to?(:heap); state.heap.js_revoke_clock; end',
      '  def self.configure_js_timezone(state,artifact,digest,permission,permissions,adapter); raise ArgumentError unless state.respond_to?(:heap); state.heap.js_configure_timezone(artifact,digest,permission,permissions,adapter); end; def self.configure_js_utc_to_local(state,artifact,digest,permission,permissions,adapter); raise ArgumentError unless state.respond_to?(:heap); state.heap.js_configure_utc_to_local(artifact,digest,permission,permissions,adapter); end; def self.configure_js_timezone_name(state,artifact,digest,permission,permissions,adapter); raise ArgumentError unless state.respond_to?(:heap); state.heap.js_configure_timezone_name(artifact,digest,permission,permissions,adapter); end; def self.revoke_js_timezone(state); raise ArgumentError unless state.respond_to?(:heap); state.heap.js_revoke_timezone; end',
      '  def self.configure_js_clock(state,artifact,digest,permission,permissions,adapter); raise ArgumentError unless state.respond_to?(:heap); state.heap.js_configure_clock(artifact,digest,permission,permissions,adapter); end',
      '  def self.bootstrap_js_global_this_with_date(state); global=bootstrap_js_global_this(state); state.heap.js_object_define_data_descriptor(global.value,"Date".bytes,state.heap.js_date_constructor,true,false,true); global; end',
      '  def self.new_js_object(state); heap=state.heap; o=heap.js_object_new; heap.js_set_prototype(o,Dynamic.new('+rb(repr(Type('jsobject')))+',heap.js_object_default_prototype).freeze); Dynamic.new('+rb(repr(Type('jsobject')))+',o).freeze; end',
      '  def self.js_host_object(state,object); raise ArgumentError unless state.heap.js_kind(object)=="jsobject"; object.value; end',
      '  def self.js_host_key(state,key); return Dynamic.new('+rb(repr(Type('text')))+',state.check(key,["text",false])).freeze if key.instance_of?(Array); raise ArgumentError unless state.heap.js_kind(key)=="jssymbol"; key; end',
      '  def self.js_get_property(state,object,key); o=js_host_object(state,object); state.heap.js_object_get_property(o,js_host_key(state,key)); end',
      '  def self.js_has_property(state,object,key,own=false); raise ArgumentError unless own.equal?(true) || own.equal?(false); o=js_host_object(state,object); state.heap.js_object_has_property(o,js_host_key(state,key),own); end',
      '  def self.js_set_property(state,object,key,value,define=false); raise ArgumentError unless define.equal?(true) || define.equal?(false); o=js_host_object(state,object); k=js_host_key(state,key); v=state.check(value,["dynamic",false]); state.heap.js_kind(v); state.heap.js_object_set_property(o,k,v,define); end',
      '  def self.js_delete_property(state,object,key); o=js_host_object(state,object); state.heap.js_object_delete_property(o,js_host_key(state,key)); end'])
    api.extend(['  def self.dynamic(state,kind,value)', '    tags={'+', '.join(rb(k)+'=>'+rb(repr(Type(k))) for k in ('bool','i32','i64','bigint','f64','unicode'))+'}; raise ArgumentError unless tags.key?(kind); Dynamic.new(tags.fetch(kind),state.check(value,[kind,false])).freeze', '  end', '  def self.list_kind(kind)'])
    list_types=[]
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','bigint','f64','dynamic') or length!=Type('i32'): continue
        list_types.append(cid);api.append('    return '+rb(data.element.kind)+' if kind=='+rb(cid))
    api.extend(['    raise ArgumentError, "unsupported list class"','  end', '  def self.new_list(state,kind,items)', '    raise ArgumentError unless items.instance_of?(Array) && items.length<=1000000; element=list_kind(kind); values=items.map { |x| state.check(x,[element,false]) }; heap=state.heap; data=heap.array_new(element,values.length); values.each_with_index { |x,i| heap.array_store(data,i,x) }; state.wrap_object(heap.allocate(kind,{"data"=>data,"length"=>values.length}))','  end', '  def self.list_items(state,token)', '    obj=state.resolve_object(token,['+', '.join(rb(cid) for cid in list_types)+']); data=obj.fields.fetch("data"); n=obj.fields.fetch("length"); raise ArgumentError unless data.respond_to?(:values) && n.instance_of?(Integer) && n==data.values.length; data.values.map { |v| state.dynamic_collection?(v) ? state.wrap_dynamic_collection(v) : v }','  end'])
    ref_nominal=', '.join(rb(cid)+'=>'+rb(repr(Type('ref',cid))) for cid in classes)
    ref_kinds=', '.join(rb(repr(Type('ref',cid)))+'=>['+', '.join(rb(child) for child in classes if cid in class_mro[child])+']' for cid in classes)
    api.extend(['  def self.reference_kind(nominal)', '    kinds={'+ref_nominal+'}; kinds.fetch(nominal)', '  end', '  def self.dictionary_value(state,kind,value)', '    refs={'+ref_kinds+'}; if refs.key?(kind); return state.resolve_object(value,refs[kind]); end; state.check(value,[kind,false])', '  end'])
    api.extend(['  def self.new_dictionary(state,kind,entries)', '    raise ArgumentError unless entries.instance_of?(Hash); refs={'+ref_kinds+'}; raise ArgumentError unless ["bool","i32","i64","bigint","f64","unicode","dynamic"].include?(kind) || refs.key?(kind); checked=entries.map { |k,v| [state.check(k,["unicode",false]),dictionary_value(state,kind,v)] }; heap=state.heap; dict=heap.dict_new(kind); checked.each { |k,v| heap.dict_set(dict,k,v) }; state.wrap_dict(dict,kind)', '  end', '  def self.dictionary_items(state,token,kind)', '    dict=state.resolve_dict(token,kind); refs={'+ref_kinds+'}; dict.values.map { |k,v| [k.dup,refs.key?(kind) ? state.wrap_object(v) : (x=state.check(v,[kind,false]); state.dynamic_collection?(x) ? state.wrap_dynamic_collection(x) : x)] }', '  end'])
    api.extend(['  def self.new_array(state,kind,items)', '    raise ArgumentError unless ["bool","i32","i64","bigint","f64","dynamic"].include?(kind) && items.instance_of?(Array) && items.length<=1000000; values=items.map { |x| state.check(x,[kind,false]) }; heap=state.heap; a=heap.array_new(kind,values.length); values.each_with_index { |v,i| heap.array_store(a,i,v) }; state.wrap_array(a)', '  end', '  def self.array_items(state,token,kind)', '    a=state.resolve_array(token,kind); a.values.map { |value| v=state.check(value,[kind,false]); state.dynamic_collection?(v) ? state.wrap_dynamic_collection(v) : v }', '  end'])
    api.extend(['  def self.read_unsigned_slice_global(state,name)', '    state.wrap_object(state.read_internal(name))', '  end', '  def self.write_unsigned_slice_global(state,name,token,nominal)', '    state.write_internal(name,state.resolve_object(token,[nominal]))', '  end', '  def self.write_bigint_array(state,token,index,value)', '    state.heap.array_store(state.resolve_array(token,"bigint"),state.check(index,["i32",false]),state.check(value,["bigint",false]))', '  end'])
    first=next(iter(names.values()));startup=[]
    for step in collection.get('initializers',[]):
        klass=names[step['module']+'::'+step['name']]
        bindings='effect_artifacts:effect_artifacts, effect_adapters:effect_adapters, effect_permissions:effect_permissions, ' if effect_manifest is not None else ''
        startup.append('    result='+klass+'.new.run('+bindings+'project_state:state); raise VMThrow.new(result[:value]) unless result[:kind]=="return"')
    private='\n'.join(name+'.send(:private,:create_project_state)' for name in names.values()) if startup else ''
    create=first+'.new.send(:create_project_state, {'+', '.join(values)+'})' if startup else first+'.new.create_project_state({'+', '.join(values)+'})'
    private_globals=[d['name'] for d in manifest['globals'] if internal_entries and d['name'].startswith(('script::lexical::','script::lexical-init::'))]
    factory='\n'+private+'\nmodule ProjectFactory\n'+'\n'.join(api)+'\n  def self.new_initialized_project(&realm_setup)\n    state='+create+'\n    realm_setup.call(state) if realm_setup\n'+'\n'.join(startup)+'\n    state\n  end\nend\n'
    if effect_manifest is not None and startup:
        factory=factory.replace('def self.new_initialized_project(&realm_setup)', 'def self.new_initialized_project(effect_artifacts:, effect_adapters:, effect_permissions:, &realm_setup)',1)
        factory=factory.replace('    state='+create, '    '+first+'.new.send(:_bind_effects,effect_artifacts,effect_adapters,effect_permissions)\n    state='+create,1)
    factory=factory.replace('    realm_setup.call(state) if realm_setup\n','    state.restrict_globals(['+', '.join(rb(name) for name in private_globals)+'])\n    realm_setup.call(state) if realm_setup\n',1)
    if guard_lifecycle: factory=factory.replace('    realm_setup.call(state) if realm_setup\n','    state.initialization_state=1\n    begin\n    realm_setup.call(state) if realm_setup\n',1).replace('    state\n  end\nend\n','    state.initialization_state=0; state\n    rescue Exception\n      state.initialization_state=2; raise\n    end\n  end\nend\n',1)
    result={'source':shared_header+'\n'.join(parts)+factory,'public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
    if effect_manifest is not None: result['effectManifest']=effect_manifest
    return result
