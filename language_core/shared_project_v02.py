"""Experimental shared heap and declared globals across named P/0.2 entries.

Process-local, sequential use only. Host-supplied initial values are checked;
there is no rollback, implicit source initialization or concurrency guarantee.
"""
import copy
from .codec import fail
from .multi_project_v02 import validate_collection
from .schema_v02 import materialize, _type
from .runtime_v02 import evaluate
from .values_v02 import Heap, Type

def _valid_constraint(constraint, descriptor):
    return constraint=='binary32' and descriptor=={'kind':'f64'} or constraint=='js-object-or-nullish' and descriptor=={'kind':'dynamic'} or constraint in ('unsigned:u8','unsigned:u16','unsigned:u32','unsigned:u64') and descriptor=={'kind':'bigint'} or constraint in ('unsigned-slice:u8','unsigned-slice:u16','unsigned-slice:u32','unsigned-slice:u64') and isinstance(descriptor,dict) and descriptor.get('kind')=='ref' and descriptor.get('nullable') is False


def decode_initial_state(state):
    from .values_v02 import Text, UnicodeText, ByteString, Float64
    if not isinstance(state,dict) or set(state)!={'format','globals'} or state['format']!='0.1' or not isinstance(state['globals'],list): fail('INVALID_FORMAT','stored global state')
    declarations=[];initial={};names=[]
    for item in state['globals']:
        if not isinstance(item,dict) or set(item) not in ({'name','type','initial'},{'name','type','initial','constraint'}): fail('INVALID_FORMAT','stored global declaration')
        if 'constraint' in item and not _valid_constraint(item['constraint'],item['type']): fail('INVALID_FORMAT','global constraint')
        name=item['name'];t=_type(item['type']);v=item['initial']
        if not isinstance(name,str) or not name or name in initial: fail('INVALID_FORMAT','stored global name')
        if t.kind=='ref' and item.get('constraint','').startswith('unsigned-slice:') and v=={'kind':'goUnsignedSliceNil'}:
            v={'kind':'goUnsignedSliceNil'}
        elif t.kind=='ref' and item.get('constraint','').startswith('unsigned-slice:') and isinstance(v,dict) and set(v)=={'kind','values'} and v['kind']=='goUnsignedSliceLiteral':
            values=v['values'];bits=int(item['constraint'][16:])
            if not isinstance(values,list) or len(values)>1000000: fail('RESOURCE_LIMIT','unsigned slice initializer')
            decoded=[]
            for raw in values:
                if not isinstance(raw,str) or len(raw)>20 or not raw.isascii() or not raw.isdigit() or len(raw)>1 and raw[0]=='0': fail('INVALID_FORMAT','unsigned slice initializer')
                n=int(raw)
                if n>=1<<bits: fail('INVALID_FORMAT','unsigned slice initializer')
                decoded.append(raw)
            v={'kind':'goUnsignedSliceLiteral','values':decoded}
        elif t.kind=='dynamic' and isinstance(v,dict) and set(v)=={'kind'} and v['kind'] in ('jsnull','jsundefined'):
            from .values_v02 import DynamicValue, Type
            v=DynamicValue(Type(v['kind']),None)
        elif t.kind=='text' and not t.nullable and isinstance(v,list): v=Text(tuple(v))
        elif t.kind=='unicode' and not t.nullable and isinstance(v,list): v=UnicodeText(tuple(v))
        elif t.kind=='f64' and isinstance(v,str) and len(v)==16 and all(x in '0123456789abcdef' for x in v): v=Float64(int(v,16))
        elif t.kind=='bytes' and isinstance(v,list): v=ByteString(tuple(v))
        elif t.kind in ('i32','i64','bigint') and isinstance(v,str):
            try: n=int(v)
            except ValueError: fail('INVALID_FORMAT','stored integer')
            if str(n)!=v: fail('INVALID_FORMAT','stored integer')
            if t.kind=='bigint':
                from .values_v02 import bounded_bigint
                bounded_bigint(n)
            else:
                bits=32 if t.kind=='i32' else 64
                if not -(1<<(bits-1))<=n<(1<<(bits-1)): fail('INVALID_FORMAT','stored integer')
            v=n
        elif t.kind=='bool' and type(v) is bool: pass
        else: fail('UNSUPPORTED_FEATURE','stored global initializer')
        if item.get('constraint','').startswith('unsigned:') and not 0<=v<(1<<int(item['constraint'][10:])): fail('INVALID_FORMAT','unsigned global initializer')
        if item.get('constraint')=='binary32':
            from .values_v02 import f64_round_f32
            if f64_round_f32(v).bits!=v.bits: fail('INVALID_FORMAT','binary32 global initializer')
        names.append(name);declarations.append({'name':name,'type':item['type'],**({'constraint':item['constraint']} if 'constraint' in item else {})});initial[name]=v
    if names!=sorted(set(names)): fail('INVALID_FORMAT','stored global ordering')
    return {'format':'0.1','globals':declarations},initial

class SharedProject:
    @classmethod
    def from_collection(cls,collection,**options):
        if 'state' not in collection: fail('UNRESOLVED_BINDING','stored global state')
        manifest,initial=decode_initial_state(collection['state'])
        return cls(collection,manifest,initial,**options)
    def __init__(self,collection,manifest,initial_values,*,max_objects=10000,max_events=100000,max_bigint_digits=4096,javascript_realm_setup=None,symbol_agent=None):
        validate_collection(collection,allow_initializers=True);collection=copy.deepcopy(collection)
        if not isinstance(manifest,dict) or set(manifest)!={'format','globals'} or manifest['format']!='0.1' or not isinstance(manifest['globals'],list) or not isinstance(initial_values,dict): fail('INVALID_FORMAT','global manifest')
        if type(max_bigint_digits) is not int or not 1<=max_bigint_digits<=4096: fail('RESOURCE_LIMIT','bigint digit policy')
        if javascript_realm_setup is not None and not callable(javascript_realm_setup): fail('INVALID_FORMAT','JavaScript realm setup')
        self._max_bigint_digits=max_bigint_digits
        if 'state' in collection and decode_initial_state(collection['state'])[0]!=manifest: fail('INCOMPATIBLE_BUNDLE','stored global contract')
        self._types={};self._constraints={};self._values={};self._entries={};self._programs={};self._source_effects={};self._owned_c_entries=set();self._internal_entries=set();classes={};parents={}
        for declaration in manifest['globals']:
            if not isinstance(declaration,dict) or set(declaration) not in ({'name','type'},{'name','type','constraint'}): fail('INVALID_FORMAT','global declaration')
            if 'constraint' in declaration and not _valid_constraint(declaration['constraint'],declaration['type']): fail('INVALID_FORMAT','global constraint')
            name=declaration['name']
            if not isinstance(name,str) or not name or len(name.encode('utf-8'))>4096 or name in self._types: fail('INVALID_FORMAT','global name')
            t=_type(declaration['type'])
            if t.kind=='unit': fail('INVALID_FORMAT','global type')
            self._types[name]=t
            if 'constraint' in declaration: self._constraints[name]=declaration['constraint']
        if set(initial_values)!=set(self._types): fail('INVALID_FORMAT','global initial values')
        for module in collection['modules']:
            for entry in module['exports']:
                own,instructions=materialize(entry['program'])
                for name,fields in own.items():
                    if name in classes and (classes[name]!=fields or parents.get(name)!=getattr(own,'parents',{}).get(name)): fail('INCOMPATIBLE_BUNDLE','shared class conflict')
                    classes[name]=fields
                    if name in getattr(own,'parents',{}): parents[name]=own.parents[name]
                for child,parent in getattr(own,'parents',{}).items():
                    if child in parents and parents[child]!=parent: fail('INCOMPATIBLE_BUNDLE','shared parent conflict')
                    parents[child]=parent
                self._entries[(module['name'],entry['name'])]=(own,instructions);self._programs[(module['name'],entry['name'])]=entry['program']
                source_manifest=entry.get('sourceManifest',{})
                if source_manifest.get('profile')=='javascript-script-var-initializer': self._internal_entries.add((module['name'],entry['name']))
                if source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True:
                    self._owned_c_entries.add((module['name'],entry['name']))
                if isinstance(source_manifest,dict) and source_manifest.get('sourceLevel') in (17,21) and 'build' in source_manifest:
                    from .java_build_v02 import effect_manifest_from_build
                    self._source_effects[(module['name'],entry['name'])]=effect_manifest_from_build(source_manifest['build'],entry['program'])
                stack=[instructions]
                while stack:
                    node=stack.pop()
                    if isinstance(node,dict):
                        if node.get('op') in ('globalLoad','globalStore') and self._types.get(node['name'])!=node['type']: fail('INCOMPATIBLE_BUNDLE','global contract')
                        stack.extend(node.values())
                    elif isinstance(node,list): stack.extend(node)
        self._internal_global_names={name for name in self._types if name.startswith(('script::lexical::','script::lexical-init::'))} if self._internal_entries else set()
        self._initialization='open';self._used=False
        self.heap=Heap(max_objects=max_objects,max_events=max_events,symbol_agent=symbol_agent);self.heap._js_bigint_limit=max_bigint_digits
        for name,fields in classes.items(): self.heap.define_class(name,fields,parents.get(name))
        for name,t in self._types.items():
            if t.kind=='ref' and t.nominal not in classes: fail('UNRESOLVED_BINDING','global class')
            value=initial_values[name]
            if self._constraints.get(name,'').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'):
                nil=value['kind']=='goUnsignedSliceNil';items=[] if nil else [int(x) for x in value['values']];data=self.heap.allocate_array(Type('bigint'),len(items))
                for index,item in enumerate(items): self.heap.array_store(data,index,item)
                value=self.heap.allocate(t.nominal,{'data':data,'length':len(items),'capacity':len(items),'offset':0,'isNil':nil})
            self._check_global(name,t,value)
            self._values[name]=value
        if javascript_realm_setup is not None:
            self._initialization='configuring'
            try: javascript_realm_setup(self)
            except BaseException:
                self._initialization='failed';raise
            self._initialization='open'
        if 'initializers' in collection:
            results=self.initialize(collection['initializers'])
            if results and results[-1][0].kind=='throw': fail('INITIALIZATION_FAILED',str(results[-1][0].value))
    def _check_global(self,name,t,value):
        from .values_v02 import DynamicValue
        if self._constraints.get(name)=='js-object-or-nullish' and (not isinstance(value,DynamicValue) or value.type.kind not in ('jsobject','jsnull','jsundefined')): fail('INVALID_INPUT','JavaScript object global constraint')
        self._check_value(t,value)
        constraint=self._constraints.get(name,'')
        if constraint=='binary32':
            from .values_v02 import f64_round_f32
            if f64_round_f32(value).bits!=value.bits: fail('INVALID_INPUT','binary32 global constraint')
        if constraint.startswith('unsigned:') and not 0<=value<(1<<int(constraint[10:])): fail('INVALID_INPUT','unsigned global constraint')
        if constraint.startswith('unsigned-slice:'): self.heap.claim_unsigned_slice(value,int(constraint[16:]))
    def _check_value(self,t,value):
        from .values_v02 import DynamicValue, bounded_bigint
        self.heap._check(t,value)
        if t.kind=='bigint': bounded_bigint(value,self._max_bigint_digits)
        elif t.kind=='dynamic' and isinstance(value,DynamicValue): self._check_value(value.type,value.value)
    def configure_javascript_global_this(self, value):
        """Bind one project-owned object as the explicit host realm global-this.

        Module lexical state is deliberately independent of this object. The
        host is responsible for populating its global properties and intrinsics.
        Configure before invoking project entries or initializers.
        """
        if self._used: fail('CONFLICT','JavaScript realm must be configured before project invocation')
        self.heap.configure_js_global_this(value)
    def new_javascript_object(self):
        """Create a host-owned ordinary object in this project's heap."""
        from .values_v02 import DynamicValue
        prototype=self.heap.js_object_default_prototype()
        obj=self.heap.js_object_new()
        self.heap.js_object_set_prototype(obj,DynamicValue(Type('jsobject'),prototype))
        return DynamicValue(Type('jsobject'),obj)
    def bootstrap_javascript_global_this(self, *, install_date=False):
        """Install the globalThis property and bind a host-owned realm object.

        Object and Symbol callables, partial Reflect and scalar globals are installed; other
        standard globals and host-defined bindings remain the caller’s responsibility.
        The globalThis data property is writable and configurable.
        """
        from .values_v02 import Text
        if type(install_date) is not bool: fail('INVALID_FORMAT','JavaScript Date realm option')
        if self._used or self.heap._js_global_this is not None: fail('CONFLICT','JavaScript realm already used or configured')
        value=self.new_javascript_object()
        self.heap.js_object_define_data_descriptor(value.value,Text.from_string('globalThis'),value,True,False,True)
        from .values_v02 import DynamicValue
        self.heap.js_object_define_data_descriptor(value.value,Text.from_string('undefined'),DynamicValue(Type('jsundefined'),None),False,False,False)
        from .values_v02 import Float64
        for name,bits in (('NaN',0x7ff8000000000000),('Infinity',0x7ff0000000000000)):
            self.heap.js_object_define_data_descriptor(value.value,Text.from_string(name),DynamicValue(Type('f64'),Float64(bits)),False,False,False)
        for name in ('Object','Symbol','Array','String','Number','Boolean','BigInt','RegExp','Promise','parseInt','parseFloat','Map','Set','Error','TypeError','RangeError','ReferenceError','SyntaxError','URIError','EvalError','AggregateError'):
            self.heap.js_object_define_data_descriptor(value.value,Text.from_string(name),self.heap.js_intrinsic_callable(name),True,False,True)
        json_object=self.new_javascript_object()
        self.heap.js_object_set_prototype(json_object.value,DynamicValue(Type('jsobject'),self.heap.js_object_default_prototype()))
        for name in ('parse','stringify'):
            self.heap.js_object_define_data_descriptor(json_object.value,Text.from_string(name),self.heap.js_intrinsic_callable('JSON.'+name),True,False,True)
        self.heap.js_object_update_property_data_descriptor(json_object.value,self.heap.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('JSON')),True,False,False,True)
        self.heap.js_object_define_data_descriptor(value.value,Text.from_string('JSON'),json_object,True,False,True)
        self.heap.js_object_define_data_descriptor(value.value,Text.from_string('Math'),self.heap.js_math_object(),True,False,True)
        reflect=self.new_javascript_object()
        for name in ('apply', 'construct', 'defineProperty', 'deleteProperty', 'get', 'getOwnPropertyDescriptor', 'getPrototypeOf', 'has', 'isExtensible', 'ownKeys', 'preventExtensions', 'set', 'setPrototypeOf'):
            self.heap.js_object_define_data_descriptor(reflect.value,Text.from_string(name),self.heap.js_intrinsic_callable('Reflect.'+name),True,False,True)
        self.heap.js_object_update_property_data_descriptor(reflect.value,self.heap.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('Reflect')),True,False,False,True)
        self.heap.js_object_define_data_descriptor(value.value,Text.from_string('Reflect'),reflect,True,False,True)
        if install_date: self.heap.js_object_define_data_descriptor(value.value,Text.from_string('Date'),self.heap.js_date_constructor(),True,False,True)
        self.configure_javascript_global_this(value)
        return value
    def configure_javascript_clock(self,manifest,artifacts,adapters,permissions):
        """Install an explicitly authorized, project-lifetime millisecond clock."""
        if self._used or self.heap._js_clock_adapter is not None: fail('CONFLICT','JavaScript clock already used or configured')
        if not isinstance(manifest,dict) or set(manifest)!={'format','effects'} or manifest.get('format')!='0.1' or not isinstance(manifest.get('effects'),list) or len(manifest['effects'])!=1: fail('INVALID_FORMAT','JavaScript clock contract')
        item=manifest['effects'][0]
        if not isinstance(item,dict) or set(item)!={'symbol','params','returns','artifactSha256','permission'} or item['symbol']!='clock.nowMillis' or item['params']!=[] or item['returns']!={'kind':'i64'}: fail('INCOMPATIBLE_BUNDLE','JavaScript clock signature')
        if not isinstance(item['permission'],str) or not item['permission'] or len(item['permission'].encode('utf-8'))>4096 or not isinstance(item['artifactSha256'],str) or len(item['artifactSha256'])!=64 or any(c not in '0123456789abcdef' for c in item['artifactSha256']): fail('INVALID_FORMAT','JavaScript clock authorization')
        from .effects_v02 import bind_effects
        self.heap._js_clock_adapter=bind_effects(manifest,artifacts,adapters,permissions)['clock.nowMillis']

    def configure_javascript_timezone(self,manifest,artifacts,adapters,permissions):
        """Install explicitly authorized local/UTC civil-time adapters."""
        if self._used or self.heap._js_timezone_adapter is not None or self.heap._js_timezone_to_local_adapter is not None or self.heap._js_timezone_name_adapter is not None: fail('CONFLICT','JavaScript timezone already used or configured')
        if not isinstance(manifest,dict) or set(manifest)!={'format','effects'} or manifest.get('format')!='0.1' or not isinstance(manifest.get('effects'),list) or not 1<=len(manifest['effects'])<=3: fail('INVALID_FORMAT','JavaScript timezone contract')
        names=set()
        for item in manifest['effects']:
            if not isinstance(item,dict) or set(item)!={'symbol','params','returns','artifactSha256','permission'} or item['symbol'] not in ('timezone.localToUtc','timezone.utcToLocal','timezone.nameAt') or item['symbol'] in names or item['params']!=[{'kind':'i64'}] or item['returns']!=({'kind':'text','nullable':False} if item['symbol']=='timezone.nameAt' else {'kind':'i64'}): fail('INCOMPATIBLE_BUNDLE','JavaScript timezone signature')
            names.add(item['symbol'])
            if not isinstance(item['permission'],str) or not item['permission'] or len(item['permission'].encode('utf-8'))>4096 or not isinstance(item['artifactSha256'],str) or len(item['artifactSha256'])!=64 or any(c not in '0123456789abcdef' for c in item['artifactSha256']): fail('INVALID_FORMAT','JavaScript timezone authorization')
        from .effects_v02 import bind_effects
        bound=bind_effects(manifest,artifacts,adapters,permissions)
        self.heap._js_timezone_adapter=bound.get('timezone.localToUtc')
        self.heap._js_timezone_to_local_adapter=bound.get('timezone.utcToLocal')
        self.heap._js_timezone_name_adapter=bound.get('timezone.nameAt')

    def revoke_javascript_timezone(self):
        """Revoke installed local-time adapters for subsequent calls."""
        self.heap._js_timezone_adapter=None
        self.heap._js_timezone_to_local_adapter=None
        self.heap._js_timezone_name_adapter=None

    def revoke_javascript_clock(self):
        """Revoke the installed clock for subsequent realm calls."""
        self.heap._js_clock_adapter=None

    def new_javascript_symbol(self,description=None):
        """Create an opaque Symbol in this project's heap."""
        from .values_v02 import DynamicValue, Text
        if description is None:
            value=DynamicValue(Type('jsundefined'),None)
        elif type(description) is str:
            value=DynamicValue(Type('text'),Text.from_string(description))
        else: fail('INVALID_INPUT','JavaScript symbol description')
        return self.heap.js_symbol_new(value)
    def registered_javascript_symbol(self,key):
        """Resolve an agent-registered Symbol into this project's heap."""
        from .values_v02 import Text
        if type(key) is not str: fail('INVALID_INPUT','JavaScript symbol registry key')
        return self.heap.js_registered_symbol(Text.from_string(key))
    def import_registered_javascript_symbol(self,source,symbol):
        """Bridge a registered symbol from another project using the same agent."""
        if not isinstance(source,SharedProject): fail('INVALID_INPUT','source project')
        return self.heap.js_import_registered_symbol(source.heap,symbol)
    def import_javascript_symbol(self,source,symbol):
        """Bridge a same-agent registered, well-known, or unique symbol."""
        if not isinstance(source,SharedProject): fail('INVALID_INPUT','source project')
        return self.heap.js_import_shared_symbol(source.heap,symbol)
    def javascript_iterator_symbol(self):
        """Return this project's well-known iterator Symbol."""
        return self.heap.js_symbol_iterator()
    def _javascript_property_args(self,obj,key):
        from .values_v02 import DynamicValue, Text
        if not isinstance(obj,DynamicValue) or obj.type.kind!='jsobject': fail('INVALID_INPUT','JavaScript object handle')
        self._check_value(Type('dynamic'),obj)
        if type(key) is str: key=DynamicValue(Type('text'),Text.from_string(key))
        elif not isinstance(key,DynamicValue) or key.type.kind!='jssymbol': fail('INVALID_INPUT','JavaScript property key')
        self._check_value(Type('dynamic'),key)
        return obj.value,key
    def javascript_get_property(self,obj,key):
        ref,key=self._javascript_property_args(obj,key)
        return self.heap.js_object_get_property(ref,key)
    def javascript_has_property(self,obj,key,*,own=False):
        if type(own) is not bool: fail('INVALID_INPUT','JavaScript own property flag')
        ref,key=self._javascript_property_args(obj,key)
        return self.heap.js_object_has_property(ref,key,own=own)
    def javascript_set_property(self,obj,key,value,*,define=False):
        if type(define) is not bool: fail('INVALID_INPUT','JavaScript define property flag')
        ref,key=self._javascript_property_args(obj,key)
        self._check_value(Type('dynamic'),value)
        self.heap.js_object_set_property(ref,key,value,define=define)
    def javascript_delete_property(self,obj,key):
        ref,key=self._javascript_property_args(obj,key)
        return self.heap.js_object_delete_property(ref,key)
    def new_dictionary(self,element,items):
        """Create a typed Unicode-keyed dictionary owned by this project heap."""
        from .values_v02 import UnicodeText
        t=_type(element)
        if not isinstance(items,dict): fail('INVALID_FORMAT','dictionary entries')
        prepared=[]
        for key,value in items.items():
            if type(key) is not str: fail('INVALID_FORMAT','dictionary key')
            self._check_value(t,value)
            prepared.append((UnicodeText.from_string(key),value))
        if self.heap._array_elements+len(prepared)>1000000 or self.heap._dict_key_units+sum(len(k.points) for k,_ in prepared)>1000000 or len(self.heap._events)+1+len(prepared)>self.heap._max_events: fail('RESOURCE_LIMIT','dictionary input limit')
        result=self.heap.allocate_dict(t)
        for key,value in prepared: self.heap.dict_set(result,key,value)
        return result
    def dictionary_items(self,ref):
        """Return ordered keys and values; nested references remain project-owned."""
        from .values_v02 import UnicodeText
        _,values=self.heap._dict(ref)
        return [(UnicodeText(points).to_string(),value) for points,value in values.items()]
    def new_array(self,element,items):
        """Create a project-owned typed array, validating all items before allocation."""
        t=_type(element)
        if not isinstance(items,(list,tuple)): fail('INVALID_FORMAT','array entries')
        for value in items:
            self._check_value(t,value)
        if self.heap._array_elements+len(items)>1000000 or len(self.heap._events)+1+len(items)>self.heap._max_events: fail('RESOURCE_LIMIT','array input limit')
        result=self.heap.allocate_array(t,len(items))
        for index,value in enumerate(items): self.heap.array_store(result,index,value)
        return result
    def write_bigint_array(self,ref,index,value):
        """Write a same-heap bigint array element with registered contracts."""
        element,_=self.heap._array(ref)
        if element!=Type('bigint'): fail('INVALID_INPUT','bigint array required')
        self._check_value(element,value);self.heap.array_store(ref,index,value)
    def array_items(self,ref):
        """Return a snapshot; nested references remain owned by the project."""
        _,values=self.heap._array(ref)
        return list(values)
    def array_address(self,array,offset=0):
        """Mint an owned, bounded address into a project-owned scalar array."""
        return self.heap.address_array(array,offset)
    def field_address(self,object_ref,field):
        """Mint an owned address of a scalar field in a project-owned object."""
        return self.heap.address_field(object_ref,field)
    def _check_address(self,address,element):
        t=_type({'kind':'address','element':element,'nullable':False})
        self._check_value(t,address)
    def read_address(self,address,element):
        """Read a scalar through an owned, live address of the declared type."""
        self._check_address(address,element)
        return self.heap.address_load(address)
    def write_address(self,address,element,value):
        """Write a checked scalar through an owned, live address."""
        self._check_address(address,element)
        self._check_value(_type(element),value)
        self.heap.address_store(address,value)
    def advance_address(self,address,element,delta):
        self._check_address(address,element)
        if type(delta) is not int or not -(1<<63)<=delta<(1<<63): fail('INVALID_FORMAT','address delta')
        return self.heap.address_add(address,delta)
    def invalidate_address(self,address,element):
        self._check_address(address,element)
        base,_,_,_,_=self.heap._address(address)
        self.heap.address_invalidate(base)
    def invalidate_address_base(self,base):
        """End the address lifetime of a project-owned array or object."""
        self.heap.address_invalidate(base)
    def new_list(self,nominal,items):
        """Construct the importer's typed list representation in this heap."""
        from .values_v02 import Type
        schema=self.heap._classes.get(nominal)
        if not isinstance(schema,dict) or set(schema)!={'data','length'} or schema['length']!=Type('i32') or schema['data'].kind!='array' or schema['data'].nullable: fail('INVALID_FORMAT','list class layout')
        if not isinstance(items,(list,tuple)): fail('INVALID_FORMAT','list entries')
        element=schema['data'].element
        for value in items:
            self._check_value(element,value)
        if len(self.heap._objects)+len(self.heap._arrays)+len(self.heap._dicts)+2>self.heap._max_objects or self.heap._array_elements+len(items)>1000000 or len(self.heap._events)+2+len(items)>self.heap._max_events: fail('RESOURCE_LIMIT','list input limit')
        data=self.heap.allocate_array(element,len(items))
        for index,value in enumerate(items): self.heap.array_store(data,index,value)
        return self.heap.allocate(nominal,{'data':data,'length':len(items)})
    def list_items(self,ref):
        """Return a snapshot of a project-owned typed list."""
        from .values_v02 import Type
        nominal,fields=self.heap._object(ref);schema=self.heap._classes[nominal]
        if set(schema)!={'data','length'} or schema['length']!=Type('i32') or schema['data'].kind!='array' or schema['data'].nullable: fail('INVALID_FORMAT','list class layout')
        values=self.array_items(fields['data'])
        if type(fields['length']) is not int or fields['length']!=len(values): fail('INVALID_PROGRAM','list length mismatch')
        return values
    def new_object(self,nominal,fields):
        """Create an object of a declared nominal class in the shared heap."""
        schema=self.heap._classes.get(nominal)
        if schema is None: fail('UNRESOLVED_BINDING','class not defined')
        if not isinstance(fields,dict) or set(fields)!=set(schema): fail('INVALID_PROGRAM','object fields')
        for name,t in schema.items():
            self._check_value(t,fields[name])
        return self.heap.allocate(nominal,fields)
    def claim_owned_object_graph(self,root):
        """Claim a scalar/object value graph and couple its address lifetimes.

        The host must call this before passing the graph to a source profile
        requiring aggregate ownership. Other target runtimes do not yet expose
        the same operation.
        """
        self.heap.claim_object_graph(root)
    def object_fields(self,ref):
        """Return the nominal type and a snapshot of the project's object fields."""
        nominal,values=self.heap._object(ref)
        return nominal,dict(values)
    def read(self,name,t,*,_internal=False):
        if not _internal and name in self._internal_global_names: fail('UNRESOLVED_BINDING','private lexical state')
        if self._types.get(name)!=t: fail('INCOMPATIBLE_BUNDLE','global contract')
        self.heap._log(('global_load',name));return self._values[name]
    def write(self,name,t,value,*,_internal=False):
        if not _internal and name in self._internal_global_names: fail('UNRESOLVED_BINDING','private lexical state')
        if self._types.get(name)!=t: fail('INCOMPATIBLE_BUNDLE','global contract')
        self._check_global(name,t,value)
        self.heap._log(('global_store',name));self._values[name]=value
    def _effect_handlers(self,key,effect_manifest,effect_artifacts,effect_adapters,effect_permissions):
        classes,instructions=self._entries[key];bindings=(effect_manifest,effect_artifacts,effect_adapters,effect_permissions)
        if not any(item is not None for item in bindings):
            stack=[instructions]
            while stack:
                node=stack.pop()
                if isinstance(node,dict):
                    if node.get('op')=='effectCall': fail('UNSUPPORTED_FEATURE','effect not authorized')
                    stack.extend(node.values())
                elif isinstance(node,list): stack.extend(node)
            return None
        if any(item is None for item in bindings): fail('INVALID_FORMAT','complete effect binding required')
        from .effects_v02 import validate_effect_manifest,bind_effects
        validate_effect_manifest(self._programs[key],effect_manifest)
        if key in self._source_effects:
            from .codec import canonical
            actual=copy.deepcopy(effect_manifest);actual['effects'].sort(key=lambda item:item['symbol'])
            if canonical(actual)!=canonical(self._source_effects[key]): fail('INCOMPATIBLE_BUNDLE','effect differs from source build contract')
        adapters=bind_effects(effect_manifest,effect_artifacts,effect_adapters,effect_permissions);handlers={};stack=[instructions]
        while stack:
            node=stack.pop()
            if isinstance(node,dict):
                if node.get('op')=='effectCall': handlers[node['id']]=adapters[node['symbol']]
                stack.extend(node.values())
            elif isinstance(node,list): stack.extend(node)
        return handlers
    def _run_entry(self,key,arguments,max_steps,handlers):
        classes,instructions=self._entries[key];before=len(self.heap.events())
        result,events=evaluate(classes,instructions,arguments=arguments,max_steps=max_steps,_shared_state=self,effect_handlers=handlers,max_bigint_digits=self._max_bigint_digits)
        return result,events[before:]
    def initialize(self,steps,*,max_steps=100000):
        """Run explicitly selected zero-input entries once, in the given order.

        A failed initialization leaves prior state/effects intact and blocks runs.
        No source initializer or external adapter is discovered automatically.
        """
        if self._initialization!='open' or self._used: fail('CONFLICT','project initialization already started')
        if not isinstance(steps,list) or len(steps)>1000: fail('INVALID_FORMAT','project initializer steps')
        prepared=[];optional={'effect_manifest','effect_artifacts','effect_adapters','effect_permissions'}
        for step in steps:
            if not isinstance(step,dict) or not {'module','name'}<=set(step) or set(step)-{'module','name'}-optional: fail('INVALID_FORMAT','project initializer step')
            key=(step['module'],step['name'])
            if not all(isinstance(x,str) for x in key) or key not in self._entries: fail('UNRESOLVED_BINDING','project initializer entry')
            if any(op['op']=='input' for op in self._entries[key][1]): fail('INVALID_PROGRAM','initializer requires arguments')
            handlers=self._effect_handlers(key,*(step.get(name) for name in ('effect_manifest','effect_artifacts','effect_adapters','effect_permissions')))
            prepared.append((key,handlers))
        self._initialization='running';out=[]
        try:
            for key,handlers in prepared:
                result,events=self._run_entry(key,[],max_steps,handlers);out.append((result,events))
                if result.kind=='throw': self._initialization='failed';return out
        except BaseException:
            self._initialization='failed';raise
        self._initialization='ready';return out
    def run(self,module,name,*,arguments=None,max_steps=100000,effect_manifest=None,effect_artifacts=None,effect_adapters=None,effect_permissions=None):
        key=(module,name)
        if self._initialization in ('configuring','running','failed'): fail('CONFLICT','project initialization unavailable')
        if key not in self._entries or key in self._internal_entries: fail('UNRESOLVED_BINDING','public entry')
        if type(max_steps) is not int or not 0<=max_steps<=1000000: fail('RESOURCE_LIMIT','step limit')
        handlers=self._effect_handlers(key,effect_manifest,effect_artifacts,effect_adapters,effect_permissions)
        if key in self._owned_c_entries:
            inputs=[op['type'] for op in self._entries[key][1] if op['op']=='input']
            actual=[] if arguments is None else arguments
            if not isinstance(actual,list) or len(actual)!=len(inputs): fail('INVALID_PROGRAM','input arity')
            for t,value in zip(inputs,actual): self._check_value(t,value)
            self.heap.claim_object_graphs([value for t,value in zip(inputs,actual) if t.kind=='ref' and t.nullable and value is not None])
        return self._run_entry(key,arguments,max_steps,handlers)
    def drain_javascript_jobs(self,module,name,limit,*,max_steps=100000,effect_manifest=None,effect_artifacts=None,effect_adapters=None,effect_permissions=None):
        """Drain jobs using the selected entry's callback graph and authorization."""
        key=(module,name)
        if self._initialization in ('configuring','running','failed'): fail('CONFLICT','project initialization unavailable')
        if key not in self._entries or key in self._internal_entries: fail('UNRESOLVED_BINDING','public entry')
        if type(limit) is not int or not 0<=limit<=1000000: fail('INVALID_PROGRAM','JavaScript Promise drain limit')
        if type(max_steps) is not int or not 0<=max_steps<=1000000: fail('RESOURCE_LIMIT','step limit')
        handlers=self._effect_handlers(key,effect_manifest,effect_artifacts,effect_adapters,effect_permissions)
        classes,instructions=self._entries[key];functions=[op for op in instructions if op.get('op')=='function']
        used=set();pending=list(functions)
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if isinstance(item.get('id'),str): used.add(item['id'])
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        identifier=1
        while format(identifier,'032x') in used: identifier+=1
        drain_id=format(identifier,'032x');program=functions+[{'op':'jsPromiseDrain','id':drain_id,'limit':limit},{'op':'return','value':drain_id}]
        before=len(self.heap.events())
        result,events=evaluate(classes,program,arguments=[],max_steps=max_steps,_shared_state=self,effect_handlers=handlers,max_bigint_digits=self._max_bigint_digits)
        return result,events[before:]
    def globals(self): return copy.deepcopy(self._values)


def validate_global_manifest(program,manifest,*,allow_constraints=False,allow_unsigned=False,allow_unsigned_slice=False,allow_primitive_dynamic=False,allow_guarded_dynamic=False,allow_binary32=False):
    """Check every P global operation against an explicit type contract."""
    if not isinstance(manifest,dict) or set(manifest)!={'format','globals'} or manifest['format']!='0.1' or not isinstance(manifest['globals'],list): fail('INVALID_FORMAT','global manifest')
    declared={}
    for item in manifest['globals']:
        if not isinstance(item,dict) or set(item) not in ({'name','type'},{'name','type','constraint'}) or not isinstance(item['name'],str) or not item['name'] or item['name'] in declared: fail('INVALID_FORMAT','global declaration')
        if 'constraint' in item:
            if not _valid_constraint(item['constraint'],item['type']): fail('INVALID_FORMAT','global constraint')
            if not allow_constraints or item['constraint']=='binary32' and not allow_binary32 or item['constraint'].startswith('unsigned:') and not allow_unsigned or item['constraint'].startswith('unsigned-slice:') and not allow_unsigned_slice: fail('UNSUPPORTED_FEATURE','target global constraint')
        declared[item['name']]=_type(item['type'])
    _,instructions=materialize(program)
    if any('constraint' in item for item in manifest['globals']) and any(op.get('op')=='input' and (op['type'].kind in ('jsobject','jsiterator') or op['type'].kind=='dynamic' and not (allow_primitive_dynamic or allow_guarded_dynamic)) for op in instructions): fail('UNSUPPORTED_FEATURE','constrained project raw dynamic input ABI')
    stack=[instructions]
    while stack:
        node=stack.pop()
        if isinstance(node,dict):
            if node.get('op') in ('globalLoad','globalStore') and declared.get(node['name'])!=node['type']: fail('INCOMPATIBLE_BUNDLE','global contract')
            stack.extend(node.values())
        elif isinstance(node,list): stack.extend(node)
    return declared


def validate_project_state(state,manifest,classes,parents=None):
    if not isinstance(state,SharedProject): fail('INVALID_FORMAT','shared project state')
    declared={item['name']:_type(item['type']) for item in manifest['globals']}
    constraints={item['name']:item['constraint'] for item in manifest['globals'] if 'constraint' in item}
    if declared!=state._types or constraints!=state._constraints: fail('INCOMPATIBLE_BUNDLE','global contract')
    if any(state.heap._classes.get(name)!=fields for name,fields in classes.items()): fail('INCOMPATIBLE_BUNDLE','shared class contract')
    if parents is not None and any(state.heap._parents.get(name)!=parent for name,parent in parents.items()): fail('INCOMPATIBLE_BUNDLE','shared parent contract')
    return state
