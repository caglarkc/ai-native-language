"""Experimental Java-like text, object identity and exception primitives.

These are isolated 0.2 design primitives, not 0.1 graph operations or a claim
that Java objects/exceptions are supported by the package codec or emitters.
"""
from dataclasses import dataclass
from typing import Optional
from .javascript_intrinsics_v02 import JS_WELL_KNOWN_SYMBOL_NAMES
import secrets
import struct
from collections import deque
import threading
import math
import re
from .codec import CoreError, fail
from .javascript_date_v02 import locked_date_iso_millis, extended_date_iso_millis, utc_set_timestamp, utc_components_timestamp, UTC_SETTERS
from .javascript_intrinsics_v02 import PRIMITIVE_PROTOTYPE_KEYS
from .javascript_array_v02 import array_index, length_after_index_definition, plan_length_shrink

class VMThrow(Exception):
    def __init__(self, type_name):
        self.exception_value=type_name if isinstance(type_name,ExceptionValue) else None
        self.type_name=type_name.type_name if self.exception_value is not None else type_name
        super().__init__(self.type_name)

class JSAsyncGeneratorDelegation(Exception):
    def __init__(self,value,callback,captures):
        self.value=value;self.callback=callback;self.captures=captures;self.iterator=None;self.next_method=None;self.sync=False

class JSGeneratorAwait(Exception):
    def __init__(self,value,callback,captures):
        self.value=value;self.callback=callback;self.captures=captures

class JSGeneratorTransfer(Exception):
    def __init__(self,callback,args):
        self.callback=callback;self.args=args

class JSGeneratorDelegation(Exception):
    def __init__(self,iterable,callback,captures):
        self.iterable=iterable;self.iterator=None;self.next_method=None;self.callback=callback;self.captures=captures

class JSGeneratorSuspension(Exception):
    def __init__(self,value,callback,captures):
        self.value=value;self.callback=callback;self.captures=captures

class JSAsyncTransfer(Exception):
    def __init__(self,callback,args):
        self.callback=callback;self.args=args

class JSAsyncSuspension(Exception):
    def __init__(self,value,callback,captures):
        self.value=value;self.callback=callback;self.captures=captures

@dataclass(frozen=True)
class Text:
    """UTF-16 code units; unpaired surrogates remain valid Java text values."""
    units: tuple[int,...]
    def __post_init__(self):
        if not isinstance(self.units,tuple) or len(self.units)>1000000 or any(type(v) is not int or not 0<=v<=65535 for v in self.units): fail('INVALID_PROGRAM','invalid UTF-16 code units')
    @classmethod
    def from_string(cls,value):
        if not isinstance(value,str): fail('INVALID_PROGRAM','text must be string')
        if len(value)>1000000: fail('RESOURCE_LIMIT','text limit')
        raw=value.encode('utf-16-le','surrogatepass')
        if len(raw)>2000000: fail('RESOURCE_LIMIT','text limit')
        return cls(tuple(raw[i] | raw[i+1]<<8 for i in range(0,len(raw),2)))
    def concat(self, other):
        if not isinstance(other,Text): fail('INVALID_PROGRAM','text operand')
        if len(self.units)+len(other.units)>1000000: fail('RESOURCE_LIMIT','text limit')
        return Text(self.units+other.units)
    def codepoint_length(self):
        count=0;i=0
        while i<len(self.units):
            if 0xd800<=self.units[i]<=0xdbff and i+1<len(self.units) and 0xdc00<=self.units[i+1]<=0xdfff: i+=1
            i+=1;count+=1
        return count
    def codepoint_at(self,index):
        if type(index) is not int: fail('INVALID_PROGRAM','text index type')
        if index<0: raise VMThrow('java.lang.StringIndexOutOfBoundsException')
        current=0;i=0
        while i<len(self.units):
            width=2 if 0xd800<=self.units[i]<=0xdbff and i+1<len(self.units) and 0xdc00<=self.units[i+1]<=0xdfff else 1
            if current==index: return Text(self.units[i:i+width])
            i+=width;current+=1
        raise VMThrow('java.lang.StringIndexOutOfBoundsException')
    def char_at(self,index):
        if type(index) is not int: fail('INVALID_PROGRAM','text index type')
        if not 0<=index<len(self.units): raise VMThrow('java.lang.StringIndexOutOfBoundsException')
        return self.units[index]

@dataclass(frozen=True)
class UnicodeText:
    """Python str code points, including independently stored surrogates."""
    points: tuple[int,...]
    def __post_init__(self):
        if not isinstance(self.points,tuple) or len(self.points)>1000000 or any(type(v) is not int or not 0<=v<=0x10ffff for v in self.points): fail('INVALID_PROGRAM','invalid Unicode code points')
    @classmethod
    def from_string(cls,value):
        if not isinstance(value,str): fail('INVALID_PROGRAM','Unicode text')
        if len(value)>1000000: fail('RESOURCE_LIMIT','text limit')
        return cls(tuple(ord(c) for c in value))
    def to_string(self): return ''.join(chr(x) for x in self.points)
    def concat(self,other):
        if not isinstance(other,UnicodeText): fail('INVALID_PROGRAM','Unicode text operand')
        if len(self.points)+len(other.points)>1000000: fail('RESOURCE_LIMIT','text limit')
        return UnicodeText(self.points+other.points)
    def at(self,index):
        if type(index) is not int: fail('INVALID_PROGRAM','text index')
        if index<0: index+=len(self.points)
        if not 0<=index<len(self.points): raise VMThrow('python.IndexError')
        return UnicodeText((self.points[index],))

@dataclass(frozen=True)
class Float64:
    """IEEE binary64 payload; arithmetic NaN payloads are host-dependent."""
    bits: int
    def __post_init__(self):
        if type(self.bits) is not int or not 0<=self.bits<1<<64: fail('INVALID_PROGRAM','binary64 bits')
    @classmethod
    def from_float(cls,value):
        import struct
        if type(value) is not float: fail('INVALID_PROGRAM','binary64 value')
        return cls(int.from_bytes(struct.pack('>d',value),'big'))
    def to_float(self):
        import struct
        return struct.unpack('>d',self.bits.to_bytes(8,'big'))[0]

def bounded_bigint(value,limit=4096):
    """Bound arbitrary precision integers to 4096 decimal digits."""
    if type(limit) is not int or not 1<=limit<=4096: fail('RESOURCE_LIMIT','bigint digit policy')
    if type(value) is not int: fail('INVALID_PROGRAM','bigint value')
    if value.bit_length()>13607: fail('RESOURCE_LIMIT','bigint limit')
    try: digits=len(str(abs(value)))
    except ValueError: fail('RESOURCE_LIMIT','bigint conversion limit')
    if digits>limit: fail('RESOURCE_LIMIT','bigint limit')
    return value

def js_to_int32(value):
    """ECMAScript ToInt32 on an already converted binary64 value."""
    number=value.to_float()
    if not math.isfinite(number) or number==0: return 0
    value=math.trunc(number) % (1 << 32)
    return value-(1 << 32) if value >= (1 << 31) else value


@dataclass(frozen=True)
class ByteString:
    """Immutable bytes, including arbitrary non-UTF-8 Go string contents."""
    units: tuple[int,...]
    def __post_init__(self):
        if not isinstance(self.units,tuple) or len(self.units)>1000000 or any(type(v) is not int or not 0<=v<=255 for v in self.units): fail('INVALID_PROGRAM','invalid byte string')
    def concat(self,other):
        if type(other) is not ByteString: fail('INVALID_PROGRAM','byte string operand')
        if len(self.units)+len(other.units)>1000000: fail('RESOURCE_LIMIT','byte string limit')
        return ByteString(self.units+other.units)

@dataclass(frozen=True)
class Type:
    kind: str
    nominal: Optional[str] = None
    nullable: bool = False
    element: Optional['Type'] = None
    def __post_init__(self):
        if self.kind not in ('bool','i32','i64','text','unicode','bytes','bigint','f64','ref','array','dict','address','dynamic','exception','unit','jsobject','jsiterator','jsundefined','jsnull','jsfunction','jssymbol','jsprivate'): fail('UNSUPPORTED_FEATURE','value type')
        if type(self.nullable) is not bool: fail('INVALID_PROGRAM','nullable flag')
        if self.kind=='array':
            if not isinstance(self.element,Type) or self.element.kind=='unit' or self.nominal is not None: fail('INVALID_PROGRAM','array element type')
            if self.element.kind in ('bytes','exception'): fail('UNSUPPORTED_FEATURE','array element default unavailable')
            if self.element.kind in ('ref','text','unicode','array','dict','address') and not self.element.nullable: fail('UNSUPPORTED_FEATURE','array reference element must allow null')
        elif self.kind=='address':
            if not isinstance(self.element,Type) or self.element.kind not in ('bool','i32','i64','f64') or self.nominal is not None: fail('UNSUPPORTED_FEATURE','address element type')
        elif self.kind=='dict':
            if not isinstance(self.element,Type) or self.element.kind=='unit' or self.nominal is not None: fail('INVALID_PROGRAM','dictionary element type')
        elif self.element is not None: fail('INVALID_PROGRAM','unexpected element type')
        if self.kind=='ref':
            if not isinstance(self.nominal,str) or not self.nominal or len(self.nominal)>4096: fail('INVALID_PROGRAM','nominal type')
        elif self.nominal is not None: fail('INVALID_PROGRAM','unexpected nominal type')
        if self.kind in ('bool','i32','i64','bytes','bigint','f64','dynamic','exception','unit','jsobject','jsiterator','jsundefined','jsnull','jsfunction','jssymbol','jsprivate') and self.nullable: fail('INVALID_PROGRAM','nullable primitive')

@dataclass(frozen=True)
class ExceptionValue:
    """Explicit exception type ancestry and immutable Unicode message."""
    type_name: str
    ancestors: tuple[str,...]
    message: UnicodeText
    def __post_init__(self):
        names=(self.type_name,)+self.ancestors if isinstance(self.ancestors,tuple) else ()
        if not names or len(names)>64 or len(set(names))!=len(names) or any(not isinstance(x,str) or not x or len(x)>4096 for x in names) or not isinstance(self.message,UnicodeText): fail('INVALID_PROGRAM','exception value')

@dataclass(frozen=True)
class DynamicValue:
    """Tagged value for explicit dynamic operations; references remain heap-owned."""
    type: Type
    value: object
    def __post_init__(self):
        if not isinstance(self.type,Type) or self.type.kind in ('dynamic','unit'): fail('INVALID_PROGRAM','dynamic value tag')

_JS_DESCRIPTOR_ABSENT = object()

@dataclass(frozen=True)
class JSForwardAccessor:
    """Accessor whose body forwards through a property on its actual receiver."""
    getter: Optional[Text] = None
    setter: Optional[Text] = None

@dataclass(frozen=True)
class JSBuiltinPlaceholder:
    name: str
    heap_id: str

@dataclass(frozen=True)
class JSUserFunction:
    heap_id: str
    object_id: str

@dataclass(frozen=True)
class JSPrivateName:
    heap_id: str
    name_id: str

@dataclass(frozen=True)
class JSSymbol:
    heap_id: str
    symbol_id: str

@dataclass(frozen=True)
class JSProtoAccessor:
    pass

@dataclass(frozen=True)
class JSCallableAccessor:
    callback: object
    captures: tuple
    def invoke(self,*args): return self.callback(*args,*self.captures)

@dataclass(frozen=True)
class JSReceiverCallableAccessor:
    callback: object
    captures: tuple
    this_mode: str
    def invoke(self,heap,receiver,*args):
        if not heap._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
        if self.this_mode=='sloppy' and receiver.type.kind not in ('jsobject','jsfunction'):
            if receiver.type.kind in ('jsnull','jsundefined'): receiver=heap.js_global_this()
            else: receiver=DynamicValue(Type('jsobject'),heap.js_to_object(receiver))
        return self.callback(receiver,*args,*self.captures)

@dataclass(frozen=True, eq=False)
class JSFunctionAccessor:
    function: DynamicValue
    def invoke(self,heap,receiver,*args):
        return heap.js_call(self.function,receiver,args)

def _js_accessor_size(value):
    if value is None: return 0
    if isinstance(value,Text): return len(value.units)
    if isinstance(value,JSFunctionAccessor): return 1
    if isinstance(value,(JSCallableAccessor,JSReceiverCallableAccessor)): return 1+len(value.captures)
    fail('INVALID_PROGRAM','JavaScript accessor target')

@dataclass(frozen=True)
class Ref:
    heap_id: str
    object_id: str

@dataclass(frozen=True)
class Address:
    # A random handle indexes a heap-private record.  Host-supplied handles
    # must belong to the same heap and must have been minted by it.
    heap_id: str
    handle_id: str


def js_number_to_string(value):
    """ECMAScript shortest binary64 decimal representation, including signed zero."""
    if not isinstance(value,Float64): fail('INVALID_PROGRAM','JavaScript Number value')
    number=value.to_float()
    if math.isnan(number): return 'NaN'
    if math.isinf(number): return '-Infinity' if number<0 else 'Infinity'
    if number==0: return '0'
    negative=number<0;number=abs(number);numerator,denominator=number.as_integer_ratio()
    exponent=len(str(numerator))-len(str(denominator))
    if exponent>=0:
        if numerator<denominator*10**exponent: exponent-=1
    elif numerator*10**(-exponent)<denominator: exponent-=1
    expected=Float64.from_float(number).bits
    for precision in range(1,18):
        scale=exponent-precision+1
        if scale>=0: n,d=numerator,denominator*10**scale
        else: n,d=numerator*10**(-scale),denominator
        digits,remainder=divmod(n,d)
        if remainder*2>d or remainder*2==d and digits%2: digits+=1
        try: candidate=float(str(digits)+'e'+str(scale))
        except OverflowError: continue
        if Float64.from_float(candidate).bits!=expected: continue
        while digits%10==0:
            digits//=10;scale+=1
        text=str(digits);point=len(text)+scale
        if 0<point<=21:
            result=text+'0'*(point-len(text)) if point>=len(text) else text[:point]+'.'+text[point:]
        elif -6<point<=0:
            result='0.'+'0'*(-point)+text
        else:
            power=point-1;result=text[0]+('.'+text[1:] if len(text)>1 else '')+'e'+('+' if power>=0 else '')+str(power)
        return ('-' if negative else '')+result
    fail('INVALID_PROGRAM','binary64 decimal formatting')

def f64_ieee_div(a,b):
    """Binary64 division with non-trapping zero behavior and canonical NaN."""
    import math
    if math.isnan(a) or math.isnan(b) or (a==0.0 and b==0.0) or (math.isinf(a) and math.isinf(b)):
        return Float64(0x7ff8000000000000)
    if b==0.0:
        negative=(math.copysign(1.0,a)!=math.copysign(1.0,b))
        return Float64(0xfff0000000000000 if negative else 0x7ff0000000000000)
    value=a/b
    return Float64(0x7ff8000000000000) if math.isnan(value) else Float64.from_float(value)

def f64_ieee_rem(a,b):
    """Truncating binary64 remainder with canonical NaN and signed zero."""
    if math.isnan(a) or math.isnan(b) or math.isinf(a) or b==0.0:
        return Float64(0x7ff8000000000000)
    return Float64.from_float(math.fmod(a,b))

def f64_round_f32(value):
    """Round binary64 to binary32 and widen exactly, with canonical NaN."""
    import struct
    if not isinstance(value,Float64): fail("INVALID_PROGRAM","binary64 operand")
    number=value.to_float()
    if math.isnan(number): return Float64(0x7ff8000000000000)
    try: rounded=struct.unpack(">f",struct.pack(">f",number))[0]
    except OverflowError: rounded=math.copysign(math.inf,number)
    return Float64.from_float(rounded)

class SymbolAgent:
    """Explicit, process-local registry for realms that share an agent.

    Symbols remain heap-owned; a registered symbol crosses a realm boundary
    only through the checked bridge, which resolves the same agent entry into
    the destination heap's local representation.
    """
    def __init__(self, *, max_registry_units=1000000, max_registry_entries=10000, max_unique_symbols=10000):
        if type(max_registry_units) is not int or max_registry_units<0 or type(max_registry_entries) is not int or max_registry_entries<0 or type(max_unique_symbols) is not int or max_unique_symbols<0:
            fail('INVALID_INPUT','symbol agent resource policy')
        self._max_units=max_registry_units;self._max_entries=max_registry_entries
        self._max_unique=max_unique_symbols;self._unique_count=0
        self._units=0;self._entries={};self._lock=threading.Lock()
    def _intern(self,key,create):
        with self._lock:
            new=key not in self._entries
            if new:
                if len(self._entries)>=self._max_entries or self._units+len(key)>self._max_units:
                    fail('RESOURCE_LIMIT','symbol agent registry')
            value=create()
            if new:
                self._entries[key]=object();self._units+=len(key)
            return value

class Heap:
    """Bounded in-memory object store; identity and mutation are explicit."""
    def __init__(self, *, max_objects=10000, max_events=100000, symbol_agent=None):
        if type(max_objects) is not int or not 0<=max_objects<=1000000 or type(max_events) is not int or not 0<=max_events<=1000000: fail('RESOURCE_LIMIT','heap limits')
        if symbol_agent is not None and not isinstance(symbol_agent,SymbolAgent): fail('INVALID_INPUT','symbol agent')
        self._symbol_agent=symbol_agent if symbol_agent is not None else SymbolAgent()
        self._heap_id=secrets.token_hex(16); self._max_objects=max_objects; self._max_events=max_events; self._classes={}; self._parents={}; self._objects={}; self._arrays={}; self._dicts={}; self._js_objects={}; self._js_symbols={}; self._js_symbol_iterator=None; self._js_well_known_symbols={}; self._js_symbol_registry={}; self._js_symbol_registry_reverse={}; self._js_symbol_units=0; self._js_default_prototype=None; self._js_array_prototype=None; self._js_date_prototype=None; self._js_date_setters_enabled=False; self._js_array_iterator_prototype=None; self._js_primitive_prototypes={}; self._js_builtin_functions={}; self._js_user_functions={}; self._js_function_backings={}; self._js_function_backing_values={}; self._js_function_prototype=None; self._js_function_accessors={}; self._js_function_units=0; self._js_iterators={}; self._js_iterator_key_units=0; self._js_accessor_units=0; self._js_callable_active=False; self._js_shared_dispatch=None; self._js_global_this=None; self._dict_key_units=0; self._array_elements=0; self._events=[]; self._addresses={}; self._address_epoch={}; self._address_dead=set(); self._owned_roots={}; self._owned_graphs={}; self._owned_edges=set()
        self._unsigned_slice_headers=set();self._unsigned_array_ranges={};self._unsigned_range_count=0
        self._js_symbol_origins={};self._js_symbol_origin_values={}
        self._js_bigint_limit=4096;self._js_regexp_prototype=None;self._js_math_object=None;self._js_promise_prototype=None;self._js_async_function_prototype=None;self._js_promise_jobs=deque();self._js_promise_reaction_count=0
        self._js_private_names=set();self._js_private_slots={};self._js_private_slot_count=0
        self._js_collection_prototypes={};self._js_collection_iterator_prototypes={};self._js_collection_entries=0
        self._js_template_sites={};self._js_template_units=0;self._js_template_segments=0
        self._js_new_target=None
        self._js_active_function=None;self._js_class_frames=[];self._js_async_frames=[];self._js_generator_frames=[];self._js_generator_prototype=None;self._js_generator_function_prototype=None;self._js_async_generator_prototype=None;self._js_async_generator_function_prototype=None
        self._js_error_prototypes={}
        self._js_clock_adapter=None;self._js_timezone_adapter=None;self._js_timezone_to_local_adapter=None;self._js_timezone_name_adapter=None;self._js_standalone_timezone_requires_name=False
    def define_class(self, nominal, fields, parent=None):
        if not isinstance(nominal,str) or not nominal or len(nominal)>4096 or not isinstance(fields,dict): fail('INVALID_PROGRAM','class definition')
        if nominal in self._classes: fail('CONFLICT','class already defined')
        if len(fields)>4096 or any(not isinstance(name,str) or not name or len(name)>4096 or not isinstance(t,Type) or t.kind=='unit' for name,t in fields.items()): fail('INVALID_PROGRAM','field definition')
        parents=() if parent is None else (parent,) if isinstance(parent,str) else parent
        if not isinstance(parents,tuple) or len(set(parents))!=len(parents) or any(not isinstance(x,str) or not x or x==nominal for x in parents): fail('INVALID_PROGRAM','parent class')
        self._classes[nominal]=dict(fields)
        if parents: self._parents[nominal]=parents
    def is_subclass(self,child,parent):
        seen=set();pending=[child]
        while pending:
            child=pending.pop()
            if child==parent: return True
            if child in seen: continue
            seen.add(child);pending.extend(self._parents.get(child,()))
        return False
    def object_class(self,ref): return self._object(ref)[0]
    def _log(self,event):
        if len(self._events)>=self._max_events: fail('RESOURCE_LIMIT','effect trace limit')
        self._events.append(event)
    def _check(self,t,value):
        if t.kind in ('jsundefined','jsnull') and value is None: return
        if value is None:
            if t.kind in ('ref','text','unicode','array','dict','address') and t.nullable: return
            fail('INVALID_PROGRAM','null value')
        if t.kind=='jsfunction' and isinstance(value,JSBuiltinPlaceholder) and value.heap_id==self._heap_id and self._js_builtin_functions.get(value.name) is value: return
        if t.kind=='jsfunction' and isinstance(value,JSUserFunction) and value.heap_id==self._heap_id and value.object_id in self._js_user_functions: return
        if t.kind=='jssymbol' and isinstance(value,JSSymbol) and value.heap_id==self._heap_id and value.symbol_id in self._js_symbols: return
        if t.kind=='jsprivate' and isinstance(value,JSPrivateName) and value.heap_id==self._heap_id and value.name_id in self._js_private_names: return
        if t.kind=='exception' and isinstance(value,ExceptionValue): return
        if t.kind=='dynamic' and isinstance(value,DynamicValue): self._check(value.type,value.value);return
        if t.kind=='bool' and type(value) is bool: return
        if t.kind in ('i32','i64') and type(value) is int and -(1<<(int(t.kind[1:])-1))<=value<(1<<(int(t.kind[1:])-1)): return
        if t.kind=='f64' and type(value) is Float64: return
        if t.kind=='bigint' and type(value) is int: bounded_bigint(value);return
        if t.kind=='text' and isinstance(value,Text): return
        if t.kind=='unicode' and isinstance(value,UnicodeText): return
        if t.kind=='bytes' and type(value) is ByteString: return
        if t.kind=='ref' and isinstance(value,Ref):
            obj=self._objects.get(value.object_id) if value.heap_id==self._heap_id and isinstance(value.object_id,str) else None
            if obj is not None and self.is_subclass(obj[0],t.nominal): return
        if t.kind in ('jsobject','jsiterator') and isinstance(value,Ref) and value.heap_id==self._heap_id and isinstance(value.object_id,str):
            if value.object_id in (self._js_objects if t.kind=='jsobject' else self._js_iterators): return
        if t.kind=='array' and isinstance(value,Ref):
            array=self._arrays.get(value.object_id) if value.heap_id==self._heap_id and isinstance(value.object_id,str) else None
            if array is not None and array[0]==t.element: return
        if t.kind=='address' and isinstance(value,Address):
            record=self._addresses.get(value.handle_id) if value.heap_id==self._heap_id and isinstance(value.handle_id,str) else None
            if record is not None and record[2]==t.element: return
        if t.kind=='dict' and isinstance(value,Ref):
            dictionary=self._dicts.get(value.object_id) if value.heap_id==self._heap_id and isinstance(value.object_id,str) else None
            if dictionary is not None and dictionary[0]==t.element: return
        fail('INVALID_PROGRAM','value type mismatch')
    def _object(self,ref):
        if ref is None: raise VMThrow('java.lang.NullPointerException')
        if not isinstance(ref,Ref) or ref.heap_id!=self._heap_id or not isinstance(ref.object_id,str) or ref.object_id not in self._objects: fail('INVALID_PROGRAM','invalid object reference')
        if ref.object_id in self._owned_roots and ref.object_id in self._address_dead: raise VMThrow('c.UndefinedBehavior')
        return self._objects[ref.object_id]
    def allocate(self, nominal, fields):
        if nominal not in self._classes: fail('UNRESOLVED_BINDING','class not defined')
        schema=self._classes[nominal]
        if not isinstance(fields,dict) or set(fields)!=set(schema): fail('INVALID_PROGRAM','object fields')
        if len(self._objects)+len(self._arrays)+len(self._dicts)+len(self._js_objects)+len(self._js_iterators)+len(self._js_user_functions)>=self._max_objects: fail('RESOURCE_LIMIT','heap limit')
        for name,t in schema.items(): self._check(t,fields[name])
        identifier=secrets.token_hex(16)
        while identifier in self._objects or identifier in self._arrays or identifier in self._dicts or identifier in self._js_objects or identifier in self._js_iterators or identifier in self._js_user_functions: identifier=secrets.token_hex(16)
        self._log(('allocate',identifier,nominal)); self._objects[identifier]=(nominal,dict(fields)); return Ref(self._heap_id,identifier)
    def load(self,ref,field):
        nominal,values=self._object(ref)
        if not isinstance(field,str) or field not in self._classes[nominal]: fail('UNRESOLVED_BINDING','field not defined')
        self._log(('load',ref.object_id,field)); return values[field]
    def store(self,ref,field,value):
        nominal,values=self._object(ref)
        if not isinstance(field,str) or field not in self._classes[nominal]: fail('UNRESOLVED_BINDING','field not defined')
        self._check(self._classes[nominal][field],value)
        if ref.object_id in self._unsigned_slice_headers and value!=values[field]: fail('INVALID_INPUT','unsigned slice header cannot be changed')
        if (ref.object_id,field) in self._owned_edges and value!=values[field]: fail('INVALID_PROGRAM','owned subobject cannot be rebound')
        self._log(('store',ref.object_id,field)); values[field]=value
    def claim_object_graph(self,root):
        """Claim an acyclic, uniquely owned scalar/object graph until its root dies.

        Every reference field is treated as an owned subobject; arrays, nullable
        references and other non-scalar fields are deliberately rejected.
        """
        self.claim_object_graphs([root])
    def claim_object_graphs(self,roots):
        """Validate all candidate trees before recording any ownership."""
        if not isinstance(roots,(list,tuple)): fail('INVALID_FORMAT','owned roots')
        planned={};owners={};all_edges=set()
        for root in roots:
            self._object(root)
            if root.object_id in planned: continue
            nodes=set();pending=[root]
            while pending:
                ref=pending.pop();nominal,fields=self._object(ref)
                if ref.object_id in nodes: fail('INVALID_PROGRAM','aliased or cyclic owned subobject')
                if ref.object_id in self._address_dead: raise VMThrow('c.UndefinedBehavior')
                owner=self._owned_roots.get(ref.object_id,owners.get(ref.object_id))
                if owner is not None and owner!=root.object_id: fail('CONFLICT','subobject already owned')
                nodes.add(ref.object_id);owners[ref.object_id]=root.object_id
                for field,t in self._classes[nominal].items():
                    if t.kind in ('bool','i32','i64','f64'): continue
                    if t.kind!='ref' or t.nullable: fail('UNSUPPORTED_FEATURE','owned object field type')
                    self._check(t,fields[field]);all_edges.add((ref.object_id,field));pending.append(fields[field])
            previous=self._owned_graphs.get(root.object_id)
            if previous is not None and previous!=nodes: fail('CONFLICT','owned object graph changed')
            planned[root.object_id]=nodes
        self._owned_roots.update(owners);self._owned_graphs.update(planned);self._owned_edges.update(all_edges)
    def _js_allocate_id(self):
        if len(self._objects)+len(self._arrays)+len(self._dicts)+len(self._js_objects)+len(self._js_iterators)+len(self._js_user_functions)>=self._max_objects: fail('RESOURCE_LIMIT','heap limit')
        identifier=secrets.token_hex(16)
        while any(identifier in table for table in (self._objects,self._arrays,self._dicts,self._js_objects,self._js_iterators,self._js_user_functions)): identifier=secrets.token_hex(16)
        return identifier
    def _js_object(self,ref):
        self._check(Type('jsobject'),ref)
        return self._js_objects[ref.object_id]
    def js_arguments_mark(self,ref):
        obj=self._js_object(ref)
        if obj.get('array_exotic') or obj.get('intrinsic') is not None or obj.get('boxed') is not None or 'date_time' in obj or obj.get('arguments_exotic'): fail('INVALID_PROGRAM','JavaScript arguments object')
        obj['arguments_exotic']=True
    def js_arguments_map(self,ref,key,cell):
        if not isinstance(key,Text) or array_index(key.units) is None: fail('INVALID_PROGRAM','JavaScript arguments index')
        obj=self._js_object(ref);element,values=self._array(cell)
        if obj.get('array_exotic') or obj.get('intrinsic') is not None or element!=Type('dynamic') or len(values)!=1 or not isinstance(obj['properties'].get(key.units),DynamicValue): fail('INVALID_PROGRAM','JavaScript arguments mapping')
        attrs=obj['data_descriptors'].get(key.units,(True,True,True))
        if not attrs[0]: fail('INVALID_PROGRAM','JavaScript arguments mapping requires writable property')
        mapping=obj.setdefault('arguments_map',{})
        if key.units in mapping: fail('INVALID_PROGRAM','duplicate JavaScript arguments mapping')
        mapping[key.units]=cell
    def _js_arguments_sync(self,obj,key):
        cell=obj.get('arguments_map',{}).get(key)
        if cell is not None: obj['properties'][key]=self.array_load(cell,0)
    def _js_arguments_write(self,obj,key,value):
        cell=obj.get('arguments_map',{}).get(key)
        if cell is not None: self.array_store(cell,0,value)
    def _js_arguments_unmap(self,obj,key):
        obj.get('arguments_map',{}).pop(key,None)
    def _js_value(self,value):
        self._check(Type('dynamic'),value)
        if value.type.kind not in ('jsundefined','jsnull','jsobject','jsfunction','jssymbol','bool','i32','f64','bigint','text'): fail('UNSUPPORTED_FEATURE','JavaScript dynamic value type')
        return value.type.kind,value.value
    def js_number_to_f64(self,value):
        kind,raw=self._js_value(value)
        if kind=='f64': return raw
        if kind=='i32': return Float64.from_float(float(raw))
        raise VMThrow('javascript.TypeError')

    def js_typeof(self,value):
        kind,_=self._js_value(value)
        return Text.from_string({'jsundefined':'undefined','jsnull':'object','jsobject':'object','jsfunction':'function','jssymbol':'symbol','bool':'boolean','i32':'number','f64':'number','bigint':'bigint','text':'string'}[kind])
    def js_to_property_key(self,value):
        kind,v=self._js_value(value)
        if kind=='text': return v
        if kind=='jsundefined': return Text.from_string('undefined')
        if kind=='jsnull': return Text.from_string('null')
        if kind=='bool': return Text.from_string('true' if v else 'false')
        if kind in ('i32','bigint'): return Text.from_string(str(v))
        fail('UNSUPPORTED_FEATURE','JavaScript property key conversion')
    def js_to_property_key_value(self,value):
        kind,_=self._js_value(value)
        if kind in ('jsobject','jsfunction'):
            value=self.js_to_primitive(value,'string');kind,_=self._js_value(value)
        return value if kind=='jssymbol' else DynamicValue(Type('text'),self.js_primitive_to_string(value))
    def _js_property_key_value(self,key):
        kind,value=self._js_value(key)
        if kind not in ('text','jssymbol'): fail('INVALID_PROGRAM','JavaScript property key value')
        return kind,value
    def js_object_property_is_enumerable(self,ref,key):
        kind,raw=self._js_property_key_value(key);obj=self._js_object(ref)
        if kind=='text':
            self._js_check_intrinsic_key(obj,raw);result=raw.units in obj['properties'] and raw.units not in obj['non_enumerable']
        else:
            self._js_check_intrinsic_symbol(obj,raw)
            value=obj['iterator_symbol'] if raw==self._js_symbol_iterator else obj['symbol_properties'].get(raw)
            attrs=obj['symbol_descriptors'].get(raw)
            result=value is not None and (attrs is None or attrs[1])
        self._log(('js_property_enumerable',ref.object_id));return result
    def js_object_get_property(self,ref,key):
        kind,value=self._js_property_key_value(key)
        return self.js_object_get_symbol(ref,key) if kind=='jssymbol' else self.js_object_get(ref,value)
    def js_object_has_property(self,ref,key,*,own=False):
        kind,value=self._js_property_key_value(key)
        return self.js_object_has_symbol(ref,key,own=own) if kind=='jssymbol' else self.js_object_has(ref,value,own=own)
    def js_object_set_property(self,ref,key,value,*,define=False):
        kind,raw=self._js_property_key_value(key)
        if kind=='jssymbol': self.js_object_set_symbol(ref,key,value,define=define)
        elif define: self.js_object_define_data(ref,raw,value)
        else: self.js_object_set(ref,raw,value)
    def js_object_delete_property(self,ref,key):
        kind,value=self._js_property_key_value(key)
        return self.js_object_delete_symbol(ref,key) if kind=='jssymbol' else self.js_object_delete(ref,value)
    def js_object_define_callable_property_accessor(self,ref,key,mode,callback,captures):
        kind,value=self._js_property_key_value(key)
        if kind=='jssymbol': self.js_object_define_callable_symbol_accessor(ref,key,mode,callback,captures)
        else: self.js_object_define_callable_accessor(ref,value,mode,callback,captures)
    def js_truthy(self,value):
        kind,v=self._js_value(value)
        if kind in ('jsundefined','jsnull'): return False
        if kind in ('jsobject','jssymbol'): return True
        if kind=='text': return bool(v.units)
        if kind=='f64':
            number=v.to_float();return number!=0.0 and number==number
        return bool(v)
    def js_strict_equal(self,left,right):
        a,x=self._js_value(left);b,y=self._js_value(right)
        if a in ('i32','f64') and b in ('i32','f64'):
            return (x.to_float() if a=='f64' else x)==(y.to_float() if b=='f64' else y)
        if a!=b: return False
        if a in ('jsundefined','jsnull'): return True
        if a=='jsfunction': return x is y if isinstance(x,JSBuiltinPlaceholder) else x==y
        return x==y
    def js_abstract_equal(self,left,right):
        """Coercive equality with observable ToPrimitive order and bounded work."""
        for _ in range(8):
            a,x=self._js_value(left); b,y=self._js_value(right)
            if a==b or a in ('i32','f64') and b in ('i32','f64'):
                return self.js_strict_equal(left,right)
            if a in ('jsnull','jsundefined') and b in ('jsnull','jsundefined'): return True
            if a in ('jsnull','jsundefined') or b in ('jsnull','jsundefined'): return False
            if a=='bool': left=DynamicValue(Type('i32'),1 if x else 0); continue
            if b=='bool': right=DynamicValue(Type('i32'),1 if y else 0); continue
            if a in ('i32','f64') and b=='text': right=DynamicValue(Type('f64'),self.js_to_number(right)); continue
            if b in ('i32','f64') and a=='text': left=DynamicValue(Type('f64'),self.js_to_number(left)); continue
            if a=='bigint' and b in ('i32','f64'): return x==(y.to_float() if b=='f64' else y)
            if b=='bigint' and a in ('i32','f64'): return y==(x.to_float() if a=='f64' else x)
            if (a=='bigint' and b=='text') or (b=='bigint' and a=='text'):
                parsed=self.js_string_to_bigint(y if b=='text' else x)
                return parsed is not None and (x if a=='bigint' else y)==parsed
            if a in ('jsobject','jsfunction') and b in ('text','i32','f64','bigint','jssymbol'):
                left=self.js_to_primitive(left,'default'); continue
            if b in ('jsobject','jsfunction') and a in ('text','i32','f64','bigint','jssymbol'):
                right=self.js_to_primitive(right,'default'); continue
            return False
        fail('RESOURCE_LIMIT','JavaScript equality coercion')

    def js_string_to_bigint(self,value):
        self._check(Type('text'),value)
        text=''.join(map(chr,value.units)).strip('\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff')
        if not text: return 0
        if not re.fullmatch(r'[+-]?[0-9]+|0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+',text): return None
        if len(text)>4096: fail('RESOURCE_LIMIT','JavaScript BigInt string conversion')
        return int(text,0 if text[:2].lower() in ('0x','0b','0o') else 10)

    def js_relational(self,left,right,operator):
        if operator not in ('<','<=','>','>='): fail('INVALID_PROGRAM','JavaScript relational operator')
        left=self.js_to_primitive(left,'number');right=self.js_to_primitive(right,'number')
        a,x=self._js_value(left);b,y=self._js_value(right)
        if a=='text' and b=='text': x,y=x.units,y.units
        elif a=='bigint' and b=='text':
            y=self.js_string_to_bigint(y)
            if y is None: return False
        elif a=='text' and b=='bigint':
            x=self.js_string_to_bigint(x)
            if x is None: return False
        else:
            left=self.js_to_numeric(left);right=self.js_to_numeric(right)
            a,x=self._js_value(left);b,y=self._js_value(right)
            if a=='f64': x=x.to_float()
            if b=='f64': y=y.to_float()
        return {'<':lambda:x<y,'<=':lambda:x<=y,'>':lambda:x>y,'>=':lambda:x>=y}[operator]()

    def js_intrinsic_callable(self,name):
        if name not in ('Promise','Promise.resolve','Promise.reject', 'Math.round','Math.sqrt','Math.pow','Math.fround','Math.hypot', 'Math.abs','Math.floor','Math.ceil','Math.trunc','Math.sign','Math.min','Math.max','Math.imul','Math.clz32', 'RegExp', 'BigInt', 'BigInt.asIntN', 'BigInt.asUintN', 'parseInt', 'parseFloat', 'Number.parseInt', 'Number.parseFloat', 'Number', 'Boolean', 'Number.isFinite', 'Number.isNaN', 'Number.isInteger', 'Number.isSafeInteger', 'Map', 'Map.groupBy', 'Set', 'JSON.parse', 'JSON.stringify', 'String', 'String.fromCharCode', 'String.fromCodePoint', 'String.raw', 'Array', 'Array.isArray', 'Array.from', 'Array.of', 'Error', 'TypeError', 'RangeError', 'ReferenceError', 'SyntaxError', 'URIError', 'EvalError', 'AggregateError', 'Object', 'Object.getOwnPropertyDescriptor', 'Object.hasOwn', 'Object.getPrototypeOf', 'Object.isExtensible', 'Object.preventExtensions', 'Object.is', 'Object.setPrototypeOf', 'Object.create', 'Object.defineProperties', 'Object.assign', 'Object.keys', 'Object.values', 'Object.entries', 'Object.getOwnPropertyNames', 'Object.getOwnPropertySymbols', 'Object.getOwnPropertyDescriptors', 'Object.freeze', 'Object.seal', 'Object.isFrozen', 'Object.isSealed', 'Object.fromEntries', 'Object.groupBy', 'Symbol', 'Symbol.for', 'Symbol.keyFor', 'Reflect.apply', 'Reflect.construct', 'Reflect.defineProperty', 'Reflect.deleteProperty', 'Reflect.get', 'Reflect.getOwnPropertyDescriptor', 'Reflect.getPrototypeOf', 'Reflect.has', 'Reflect.isExtensible', 'Reflect.ownKeys', 'Reflect.preventExtensions', 'Reflect.set', 'Reflect.setPrototypeOf'): fail('UNSUPPORTED_FEATURE','JavaScript intrinsic callable')
        key='global.'+(name[7:] if name in ('Number.parseInt','Number.parseFloat') else name)
        value=self._js_builtin_functions.get(key)
        if value is None:
            value=JSBuiltinPlaceholder(key,self._heap_id);self._js_builtin_functions[key]=value
        return DynamicValue(Type('jsfunction'),value)
    def js_function_new(self,arity,callback,captures,this_mode=None):
        if type(arity) is not int or not 0<=arity<=64 or not callable(callback) or not isinstance(captures,tuple) or len(captures)>64: fail('INVALID_PROGRAM','JavaScript function')
        if this_mode not in (None,'strict','sloppy'): fail('INVALID_PROGRAM','JavaScript function this mode')
        units=1+len(captures)
        if self._js_function_units+units>1000000: fail('RESOURCE_LIMIT','JavaScript function limit')
        identifier=self._js_allocate_id();ref=JSUserFunction(self._heap_id,identifier)
        self._js_user_functions[identifier]={'arity':arity,'callback':callback,'captures':captures,'this_mode':this_mode,'constructible':False};self._js_function_units+=units;self._log(('js_function_new',identifier));return DynamicValue(Type('jsfunction'),ref)
    def js_set_function_name(self,function,key,prefix):
        if prefix not in ('','get','set'): fail('INVALID_PROGRAM','JavaScript function name prefix')
        kind,raw=self._js_value(function)
        if kind!='jsfunction' or not isinstance(raw,JSUserFunction): fail('UNSUPPORTED_FEATURE','function naming target')
        key_kind,key_raw=self._js_property_key_value(key)
        if key_kind=='text': units=key_raw.units
        else:
            description=self._js_symbols[key_raw.symbol_id]
            units=() if description is None else (91,)+description.units+(93,)
        if prefix: units=tuple(map(ord,prefix+' '))+units
        if len(units)>4096: fail('RESOURCE_LIMIT','JavaScript function name limit')
        backing=self._js_function_own_backing(function);obj=self._js_object(backing);name_key=Text.from_string('name')
        if name_key.units not in obj['properties'] or not obj['data_descriptors'].get(name_key.units,(True,True,True))[2]: fail('INVALID_PROGRAM','function name descriptor')
        self.js_object_define_data_descriptor(backing,name_key,DynamicValue(Type('text'),Text(units)),False,False,True)

    def js_template_object(self,site,raw,cooked):
        if not isinstance(site,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',site): fail('INVALID_PROGRAM','JavaScript template site')
        if not isinstance(raw,list) or not isinstance(cooked,list) or not raw or len(raw)!=len(cooked): fail('INVALID_PROGRAM','JavaScript template segments')
        def valid(part): return isinstance(part,list) and all(type(unit) is int and 0<=unit<=65535 for unit in part)
        if any(not valid(part) for part in raw) or any(part is not None and not valid(part) for part in cooked): fail('INVALID_PROGRAM','JavaScript template text')
        signature=(tuple(tuple(part) for part in raw),tuple(None if part is None else tuple(part) for part in cooked))
        previous=self._js_template_sites.get(site)
        if previous is not None:
            if previous[0]!=signature: fail('CONFLICT','JavaScript template site collision')
            return previous[1]
        units=sum(map(len,raw))+sum(len(part) for part in cooked if part is not None)
        if len(self._js_template_sites)>=10000 or self._js_template_segments+len(raw)>1000000 or self._js_template_units+units>1000000: fail('RESOURCE_LIMIT','JavaScript template limit')
        raw_ref=self.js_array_new();cooked_ref=self.js_array_new()
        for index,(raw_part,cooked_part) in enumerate(zip(raw,cooked)):
            key=Text.from_string(str(index))
            self.js_object_define_data(raw_ref,key,DynamicValue(Type('text'),Text(tuple(raw_part))))
            value=DynamicValue(Type('jsundefined'),None) if cooked_part is None else DynamicValue(Type('text'),Text(tuple(cooked_part)))
            self.js_object_define_data(cooked_ref,key,value)
        self.js_object_define_data_descriptor(cooked_ref,Text.from_string('raw'),DynamicValue(Type('jsobject'),raw_ref),False,False,False)
        for ref in (raw_ref,cooked_ref):
            for index in range(len(raw)):
                key=Text.from_string(str(index));value=self.js_object_get(ref,key,own=True)
                self.js_array_define_data_descriptor(ref,key,value,False,True,False)
            self.js_array_define_data_descriptor(ref,Text.from_string('length'),self._js_array_number(len(raw)),False,False,False)
            self._js_object(ref)['extensible']=False
        value=DynamicValue(Type('jsobject'),cooked_ref)
        self._js_template_sites[site]=(signature,value);self._js_template_units+=units;self._js_template_segments+=len(raw)
        return value

    def js_private_name(self):
        if len(self._js_private_names)>=10000: fail('RESOURCE_LIMIT','JavaScript private name limit')
        identifier=secrets.token_hex(16)
        while identifier in self._js_private_names: identifier=secrets.token_hex(16)
        self._log(('js_private_name',identifier));self._js_private_names.add(identifier)
        return JSPrivateName(self._heap_id,identifier)

    def _js_private_object(self,receiver):
        kind,raw=self._js_value(receiver)
        if kind=='jsobject': return raw
        if kind=='jsfunction': return self._js_function_own_backing(receiver)
        raise VMThrow('javascript.TypeError')

    def js_private_define(self,receiver,name,value,kind):
        self._check(Type('jsprivate'),name);self._js_value(value)
        if kind not in ('field','method'): fail('INVALID_PROGRAM','private element kind')
        if kind=='method' and self._js_value(value)[0]!='jsfunction': fail('INVALID_PROGRAM','private method value')
        ref=self._js_private_object(receiver);slots=self._js_private_slots.get(ref.object_id)
        if slots is not None and name.name_id in slots: raise VMThrow('javascript.TypeError')
        if self._js_private_slot_count>=1000000: fail('RESOURCE_LIMIT','JavaScript private slot limit')
        self._log(('js_private_define',ref.object_id,name.name_id))
        if slots is None: slots={};self._js_private_slots[ref.object_id]=slots
        slots[name.name_id]=(kind,value);self._js_private_slot_count+=1

    def js_private_accessor_define(self,receiver,name,getter,setter):
        self._check(Type('jsprivate'),name)
        types=(self._js_value(getter)[0],self._js_value(setter)[0])
        if any(kind not in ('jsundefined','jsfunction') for kind in types) or types==('jsundefined','jsundefined'): fail('INVALID_PROGRAM','private accessor functions')
        ref=self._js_private_object(receiver);slots=self._js_private_slots.get(ref.object_id)
        if slots is not None and name.name_id in slots: raise VMThrow('javascript.TypeError')
        if self._js_private_slot_count>=1000000: fail('RESOURCE_LIMIT','JavaScript private slot limit')
        self._log(('js_private_define',ref.object_id,name.name_id))
        if slots is None: slots={};self._js_private_slots[ref.object_id]=slots
        slots[name.name_id]=('accessor',(getter,setter));self._js_private_slot_count+=1

    def js_private_get(self,receiver,name):
        self._check(Type('jsprivate'),name);ref=self._js_private_object(receiver)
        self._log(('js_private_get',ref.object_id,name.name_id));slot=self._js_private_slots.get(ref.object_id,{}).get(name.name_id)
        if slot is None: raise VMThrow('javascript.TypeError')
        if slot[0]=='accessor':
            getter=slot[1][0]
            if self._js_value(getter)[0]=='jsundefined': raise VMThrow('javascript.TypeError')
            return self.js_call(getter,receiver,[])
        return slot[1]

    def js_private_set(self,receiver,name,value):
        self._check(Type('jsprivate'),name);self._js_value(value);ref=self._js_private_object(receiver)
        self._log(('js_private_set',ref.object_id,name.name_id));slots=self._js_private_slots.get(ref.object_id,{})
        slot=slots.get(name.name_id)
        if slot is None or slot[0]=='method': raise VMThrow('javascript.TypeError')
        if slot[0]=='accessor':
            setter=slot[1][1]
            if self._js_value(setter)[0]=='jsundefined': raise VMThrow('javascript.TypeError')
            self.js_call(setter,receiver,[value]);return
        slots[name.name_id]=('field',value)

    def js_private_has(self,receiver,name):
        self._check(Type('jsprivate'),name);ref=self._js_private_object(receiver)
        self._log(('js_private_has',ref.object_id,name.name_id));return name.name_id in self._js_private_slots.get(ref.object_id,{})

    def js_class_new(self,constructor,base):
        kind,raw=self._js_value(constructor)
        if kind!='jsfunction' or not isinstance(raw,JSUserFunction): fail('UNSUPPORTED_FEATURE','class requires a user function')
        info=self._js_user_functions[raw.object_id]
        if info.get('class_constructor') or not info.get('constructible') or info.get('this_mode')!='strict': fail('INVALID_PROGRAM','class constructor function')
        base_kind,_=self._js_value(base);derived=base_kind!='jsundefined'
        if base_kind=='jsundefined': constructor_parent=self.js_function_default_prototype();prototype_parent=DynamicValue(Type('jsobject'),self.js_object_default_prototype())
        elif base_kind=='jsnull': constructor_parent=self.js_function_default_prototype();prototype_parent=base
        else:
            self._js_require_constructor(base)
            constructor_parent=base;prototype_parent=self.js_object_get_property_receiver(self._js_function_own_backing(base),DynamicValue(Type('text'),Text.from_string('prototype')),base)
            if self._js_value(prototype_parent)[0] not in ('jsobject','jsfunction','jsnull'): raise VMThrow('javascript.TypeError')
        backing=self._js_function_own_backing(constructor)
        own_prototype=self.js_object_get(backing,Text.from_string('prototype'),own=True)
        if self._js_value(own_prototype)[0]!='jsobject': fail('INVALID_PROGRAM','class prototype')
        self.js_object_set_prototype(own_prototype.value,prototype_parent)
        self.js_object_set_prototype(backing,constructor_parent)
        self.js_object_update_data_descriptor(backing,Text.from_string('prototype'),own_prototype,False,False,None,None)
        info['class_constructor']=True;info['derived_constructor']=derived
        return constructor

    def js_class_this(self):
        if not self._js_class_frames or self._js_active_function!=self._js_class_frames[-1]['function']: fail('UNSUPPORTED_FEATURE','class this outside constructor frame')
        value=self._js_class_frames[-1]['this']
        if value is None: raise VMThrow('javascript.ReferenceError')
        return value

    def js_super_prepare(self):
        if not self._js_class_frames or self._js_active_function!=self._js_class_frames[-1]['function']: fail('UNSUPPORTED_FEATURE','super outside constructor frame')
        frame=self._js_class_frames[-1]
        if not frame['derived']: fail('UNSUPPORTED_FEATURE','super in base constructor')
        return self.js_object_get_prototype(self._js_function_own_backing(frame['function']))

    def js_super_construct_prepared(self,constructor,args):
        if not self._js_class_frames or self._js_active_function!=self._js_class_frames[-1]['function']: fail('UNSUPPORTED_FEATURE','super outside constructor frame')
        frame=self._js_class_frames[-1]
        if not frame['derived']: fail('UNSUPPORTED_FEATURE','super in base constructor')
        value=self.js_construct(constructor,args,new_target=frame['new_target'])
        if frame['this'] is not None: raise VMThrow('javascript.ReferenceError')
        frame['this']=value
        return value

    def js_super_construct(self,args):
        return self.js_super_construct_prepared(self.js_super_prepare(),args)

    def js_super_construct_spread(self,constructor,args):
        kind,ref=self._js_value(args)
        if kind!='jsobject' or not self._js_object(ref).get('array_exotic'): fail('INVALID_PROGRAM','JavaScript spread argument array')
        key=lambda name:DynamicValue(Type('text'),Text.from_string(name))
        length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),args))
        if length>65536: fail('RESOURCE_LIMIT','JavaScript spread argument limit')
        values=[self.js_object_get_property_receiver(ref,key(str(index)),args) for index in range(length)]
        return self.js_super_construct_prepared(constructor,values)

    def js_super_forward(self):
        if not self._js_class_frames or self._js_active_function!=self._js_class_frames[-1]['function']: fail('UNSUPPORTED_FEATURE','super outside constructor frame')
        return self.js_super_construct(list(self._js_class_frames[-1]['args']))

    def js_super_get(self,home,receiver,key):
        self._js_object(home);self._js_value(receiver);self._js_property_key_value(key)
        parent=self.js_object_get_prototype(home)
        if self._js_value(parent)[0]=='jsnull': raise VMThrow('javascript.TypeError')
        return self.js_object_get_property_receiver(self.js_property_base(parent),key,receiver)

    def js_super_set(self,home,receiver,key,value):
        self._js_object(home);self._js_value(receiver);self._js_property_key_value(key);self._js_value(value)
        parent=self.js_object_get_prototype(home)
        if self._js_value(parent)[0]=='jsnull': raise VMThrow('javascript.TypeError')
        return self.js_object_set_property_receiver(self.js_property_base(parent),key,value,receiver)

    def js_function_default_prototype(self):
        if self._js_function_prototype is None:
            builtin=JSBuiltinPlaceholder('Function.prototype',self._heap_id)
            self._js_builtin_functions[builtin.name]=builtin
            value=DynamicValue(Type('jsfunction'),builtin); backing=self.js_object_new()
            self._js_function_backings[builtin]=backing; self._js_function_backing_values[backing]=value
            self.js_object_set_prototype(backing,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            self.js_object_define_data_descriptor(backing,Text.from_string('length'),DynamicValue(Type('i32'),0),False,False,True)
            self.js_object_define_data_descriptor(backing,Text.from_string('name'),DynamicValue(Type('text'),Text.from_string('')),False,False,True)
            for method in ('call','apply','bind'):
                function=JSBuiltinPlaceholder('Function.prototype.'+method,self._heap_id)
                self._js_builtin_functions[function.name]=function
                method_value=DynamicValue(Type('jsfunction'),function); method_backing=self.js_object_new()
                self._js_function_backings[function]=method_backing; self._js_function_backing_values[method_backing]=method_value
                self.js_object_set_prototype(method_backing,value)
                self.js_object_define_data_descriptor(method_backing,Text.from_string('length'),DynamicValue(Type('i32'),2 if method=='apply' else 1),False,False,True)
                self.js_object_define_data_descriptor(method_backing,Text.from_string('name'),DynamicValue(Type('text'),Text.from_string(method)),False,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string(method),method_value,True,False,True)
            method=JSBuiltinPlaceholder('Function.prototype.hasInstance',self._heap_id)
            self._js_builtin_functions[method.name]=method
            self.js_object_update_property_data_descriptor(backing,self.js_symbol_well_known('hasInstance'),DynamicValue(Type('jsfunction'),method),True,False,False,False)
            self._js_object(backing)['intrinsic']='Function'; self._js_function_prototype=value
        return self._js_function_prototype
    def js_function_bind(self,target,this_arg,bound_args):
        kind,raw=self._js_value(target)
        if kind!='jsfunction': raise VMThrow('javascript.TypeError')
        if len(bound_args)>62: fail('RESOURCE_LIMIT','bound function capture limit')
        self._js_value(this_arg)
        for arg in bound_args: self._js_value(arg)
        original=self._js_function_own_backing(target)
        parent=self.js_object_get_prototype(original)
        length_key=Text.from_string('length')
        length=0
        if self.js_object_has(original,length_key,own=True):
            value=self.js_object_get_receiver(original,length_key,target);number_kind,number=self._js_value(value)
            if number_kind=='i32': length=max(0,number-len(bound_args))
            elif number_kind=='f64':
                number=number.to_float()
                if math.isinf(number) and number>0 or math.isfinite(number) and number>2147483647: fail('UNSUPPORTED_FEATURE','bound function length outside i32')
                length=max(0,math.trunc(number)-len(bound_args)) if math.isfinite(number) else 0
        name=self.js_object_get_receiver(original,Text.from_string('name'),target)
        name_kind,name_value=self._js_value(name)
        name_units=Text.from_string('bound ').units+(name_value.units if name_kind=='text' else ())
        if len(name_units)>4096: fail('RESOURCE_LIMIT','bound function name')
        function=self.js_function_new(0,lambda *_: DynamicValue(Type('jsundefined'),None),(target,this_arg,*bound_args),'strict')
        info=self._js_user_functions[function.value.object_id]
        info['bound_target']=target;info['bound_this']=this_arg;info['bound_args']=tuple(bound_args)
        info['constructible']=raw.name in ('global.Object','global.Date','global.Array','global.String','global.Number','global.Boolean','global.RegExp','global.Promise','global.Map','global.Set','global.Error','global.TypeError','global.RangeError','global.ReferenceError','global.SyntaxError','global.URIError','global.EvalError','global.AggregateError') if isinstance(raw,JSBuiltinPlaceholder) else self._js_user_functions[raw.object_id].get('constructible',False)
        backing=self.js_object_new();self._js_function_backings[function.value]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,parent)
        self.js_object_define_data_descriptor(backing,length_key,DynamicValue(Type('i32'),length),False,False,True)
        self.js_object_define_data_descriptor(backing,Text.from_string('name'),DynamicValue(Type('text'),Text(name_units)),False,False,True)
        return function
    def js_function_new_object(self,arity,callback,captures,this_mode,name,constructible):
        if not isinstance(name,str) or len(name)>4096 or type(constructible) is not bool: fail('INVALID_PROGRAM','JavaScript function object metadata')
        function=self.js_function_new(arity,callback,captures,this_mode)
        self._js_user_functions[function.value.object_id]['constructible']=constructible
        backing=self.js_object_new();self._js_function_backings[function.value]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,self.js_function_default_prototype())
        self.js_object_define_data_descriptor(backing,Text.from_string('length'),DynamicValue(Type('i32'),arity),False,False,True)
        self.js_object_define_data_descriptor(backing,Text.from_string('name'),DynamicValue(Type('text'),Text.from_string(name)),False,False,True)
        if constructible:
            prototype=self.js_object_new();self.js_object_set_prototype(prototype,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            self.js_object_define_data_descriptor(prototype,Text.from_string('constructor'),function,True,False,True)
            self.js_object_define_data_descriptor(backing,Text.from_string('prototype'),DynamicValue(Type('jsobject'),prototype),True,False,False)
        return function
    def js_async_generator_function_prototype(self):
        if self._js_async_generator_function_prototype is not None: return self._js_async_generator_function_prototype
        ref=self.js_object_new();self._js_async_generator_function_prototype=ref
        self.js_object_set_prototype(ref,self.js_function_default_prototype())
        constructor=JSBuiltinPlaceholder('AsyncGeneratorFunction.constructor',self._heap_id);self._js_builtin_functions[constructor.name]=constructor
        self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),DynamicValue(Type('jsfunction'),constructor),False,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('prototype'),DynamicValue(Type('jsobject'),self.js_async_generator_prototype()),False,False,True)
        self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('AsyncGeneratorFunction')),True,False,False,True)
        return ref

    def js_async_generator_prototype(self):
        if self._js_async_generator_prototype is not None: return self._js_async_generator_prototype
        ref=self.js_object_new();self._js_async_generator_prototype=ref
        async_iterator=self.js_object_new();self.js_object_set_prototype(async_iterator,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        iterator=JSBuiltinPlaceholder('AsyncIterator.prototype.iterator',self._heap_id);self._js_builtin_functions[iterator.name]=iterator
        self.js_object_update_property_data_descriptor(async_iterator,self.js_symbol_well_known('asyncIterator'),DynamicValue(Type('jsfunction'),iterator),True,True,False,True)
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),async_iterator))
        for name in ('next','return','throw'):
            builtin=JSBuiltinPlaceholder('AsyncGenerator.prototype.'+name,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('jsfunction'),builtin),True,False,True)
        self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('AsyncGenerator')),True,False,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),DynamicValue(Type('jsobject'),self.js_async_generator_function_prototype()),False,False,True)
        return ref

    def js_async_generator_function_new(self,arity,callback,captures,this_mode,name,prepared=False):
        function=self.js_function_new_object(arity,callback,captures,this_mode,name,False)
        info=self._js_user_functions[function.value.object_id];info['async_generator_function']=True
        if prepared: info['variadic']=True;info['async_generator_prepared']=True
        backing=self._js_function_own_backing(function)
        self.js_object_set_prototype(backing,DynamicValue(Type('jsobject'),self.js_async_generator_function_prototype()))
        prototype=self.js_object_new();self.js_object_set_prototype(prototype,DynamicValue(Type('jsobject'),self.js_async_generator_prototype()))
        self.js_object_define_data_descriptor(backing,Text.from_string('prototype'),DynamicValue(Type('jsobject'),prototype),True,False,False)
        return function

    def js_async_generator_new(self,function,callback,args,active=None):
        generator=self.js_generator_new(function,callback,args,active=active,default_prototype=self.js_async_generator_prototype)
        self._js_object(generator.value)['async_generator_frame']={'requests':deque(),'busy':False,'pumping':False,'advancing':False,'advance_queue':deque()}
        return generator

    def js_async_generator_await(self,value,callback):
        awaited=self.js_promise_static('resolve',self.js_intrinsic_callable('Promise'),[value])
        if self._js_promise_reaction_count>=1000000: fail('RESOURCE_LIMIT','JavaScript Promise reactions')
        self._js_promise_reaction_count+=1;reaction=('async_generator',callback);obj=self._js_object(awaited.value)
        if obj['promise_state']=='pending': obj['promise_reactions'].append(reaction)
        else: self.js_promise_enqueue(('reaction',obj['promise_state'],obj['promise_value'],reaction))

    def js_async_generator_resume(self,method,receiver,args):
        kind,raw=self._js_value(receiver)
        if kind!='jsobject' or 'async_generator_frame' not in self._js_object(raw):
            promise=self.js_promise_new();self.js_promise_settle(promise,'rejected',self.js_error_from_throw('javascript.TypeError'));return promise
        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired async generator frame')
        promise=self.js_promise_new();frame=self._js_object(raw)['async_generator_frame'];value=args[0] if args else DynamicValue(Type('jsundefined'),None)
        if len(frame['requests'])>=1000000: fail('RESOURCE_LIMIT','JavaScript async generator requests')
        frame['requests'].append((method,value,promise));self.js_async_generator_pump(receiver)
        return promise

    def js_async_generator_pump(self,generator):
        frame=self._js_object(generator.value)['async_generator_frame']
        if frame['busy'] or frame['pumping']: return
        frame['pumping']=True
        def result(value,done):
            obj=self.js_object_new();self.js_object_set_prototype(obj,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            self.js_object_define_data(obj,Text.from_string('value'),value);self.js_object_define_data(obj,Text.from_string('done'),DynamicValue(Type('bool'),done))
            return DynamicValue(Type('jsobject'),obj)
        def finish(state,value):
            _,_,request=frame['requests'].popleft();self.js_promise_settle(request,state,value);frame['busy']=False
            if not frame['pumping']: self.js_async_generator_pump(generator)
        def delegate_step(method,value):
            generator_frame=self._js_object(generator.value)['generator_frame'];delegate=generator_frame['async_delegate'];closing_for_missing_throw=[False]
            def dispatch(kind,completion):
                generator_frame.pop('async_delegate',None)
                advance(('delegateNext','delegateReturn','delegateThrow')[kind],completion)
            def thrown(error): dispatch(2,self.js_promise_throw_value(error))
            def method_result(status,received):
                if status=='rejected': dispatch(2,received);return
                try:
                    if self._js_value(received)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                    base=self.js_property_base(received)
                    done=self.js_truthy(self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('done')),received))
                    output=self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('value')),received)
                    if done: dispatch(1 if method=='return' else 0,output)
                    else: finish('fulfilled',result(output,False))
                except VMThrow as error: thrown(error)
            def adapt_sync(received):
                if self._js_value(received)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                base=self.js_property_base(received)
                done=self.js_truthy(self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('done')),received))
                output=self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('value')),received)
                wrapped=self.js_promise_new()
                def settled(status,value):
                    if status=='rejected' and not done and method!='return':
                        self.js_async_from_sync_close_preserving(delegate.iterator)
                    self.js_promise_settle(wrapped,status,result(value,done) if status=='fulfilled' else value)
                try: self.js_async_generator_await(output,settled)
                except VMThrow as error: settled('rejected',self.js_promise_throw_value(error))
                self.js_async_generator_await(wrapped,method_result)
            def missing_throw():
                error=self.js_error_from_throw('javascript.TypeError')
                rejected=self.js_promise_static('reject',self.js_intrinsic_callable('Promise'),[error])
                self.js_async_generator_await(rejected,method_result)
            try:
                if delegate.iterator is None:
                    source=delegate.value
                    if self._js_value(source)[0] in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
                    async_method=self.js_object_get_property_receiver(self.js_property_base(source),self.js_symbol_well_known('asyncIterator'),source)
                    if self._js_value(async_method)[0] in ('jsundefined','jsnull'):
                        delegate.sync=True;async_method=self.js_object_get_property_receiver(self.js_property_base(source),self.js_symbol_iterator(),source)
                    iterator=self.js_call(async_method,source,[])
                    if self._js_value(iterator)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                    next_method=self.js_object_get_property_receiver(self.js_property_base(iterator),DynamicValue(Type('text'),Text.from_string('next')),iterator)
                    delegate.iterator=iterator;delegate.next_method=next_method
                iterator=delegate.iterator
                if method=='next': target=delegate.next_method
                else:
                    target=self.js_object_get_property_receiver(self.js_property_base(iterator),DynamicValue(Type('text'),Text.from_string(method)),iterator)
                    kind,_=self._js_value(target)
                    if kind in ('jsundefined','jsnull'):
                        if method=='return':
                            if delegate.sync:
                                wrapped=self.js_promise_new();self.js_promise_settle(wrapped,'fulfilled',result(value,True))
                                self.js_async_generator_await(wrapped,method_result)
                            else: dispatch(1,value)
                            return
                        closing_for_missing_throw[0]=True
                        close=self.js_object_get_property_receiver(self.js_property_base(iterator),DynamicValue(Type('text'),Text.from_string('return')),iterator)
                        close_kind,_=self._js_value(close)
                        if close_kind in ('jsundefined','jsnull'): missing_throw();return
                        if close_kind!='jsfunction': raise VMThrow('javascript.TypeError')
                        closed=self.js_call(close,iterator,[])
                        if delegate.sync:
                            if self._js_value(closed)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                            missing_throw();return
                        def closed_result(status,closed):
                            if status=='rejected': dispatch(2,closed)
                            elif self._js_value(closed)[0] not in ('jsobject','jsfunction'): dispatch(2,self.js_error_from_throw('javascript.TypeError'))
                            else: missing_throw()
                        self.js_async_generator_await(closed,closed_result);return
                    if kind!='jsfunction': raise VMThrow('javascript.TypeError')
                received=self.js_call(target,iterator,[value])
                if delegate.sync: adapt_sync(received)
                else: self.js_async_generator_await(received,method_result)
            except VMThrow as error:
                if delegate.sync and delegate.iterator is not None:
                    if method!='return' and not closing_for_missing_throw[0]: self.js_async_from_sync_close_preserving(delegate.iterator)
                    rejected=self.js_promise_static('reject',self.js_intrinsic_callable('Promise'),[self.js_promise_throw_value(error)])
                    self.js_async_generator_await(rejected,method_result)
                else: thrown(error)
        def advance_one(method,value):
            generator_frame=self._js_object(generator.value)['generator_frame']
            if generator_frame['state']=='suspendedAsyncDelegate' and method in ('next','return','throw'):
                delegate_step(method,value);return
            try: outcome=self.js_generator_resume(method,generator,[value],_async_internal=True)
            except VMThrow as error: finish('rejected',self.js_promise_throw_value(error));return
            if isinstance(outcome,JSAsyncGeneratorDelegation):
                delegate_step('next',DynamicValue(Type('jsundefined'),None));return
            if isinstance(outcome,JSGeneratorAwait):
                def await_body(status,settled): advance('awaitFulfilled' if status=='fulfilled' else 'awaitRejected',settled)
                try: self.js_async_generator_await(outcome.value,await_body)
                except VMThrow as error: await_body('rejected',self.js_promise_throw_value(error))
                return
            done=self.js_truthy(self.js_object_get(outcome.value,Text.from_string('done')))
            yielded=self.js_object_get(outcome.value,Text.from_string('value'))
            if method=='delegateReturn' and done and self._js_same_value(yielded,value):
                finish('fulfilled',result(yielded,True));return
            def awaited(state,settled):
                if state=='rejected':
                    if done: finish('rejected',settled)
                    else: advance('throw',settled)
                else: finish('fulfilled',result(settled,done))
            try: self.js_async_generator_await(yielded,awaited)
            except VMThrow as error: awaited('rejected',self.js_promise_throw_value(error))
        def advance(method,value):
            frame['advance_queue'].append((method,value))
            if frame['advancing']: return
            frame['advancing']=True
            try:
                while frame['advance_queue']:
                    queued_method,queued_value=frame['advance_queue'].popleft();advance_one(queued_method,queued_value)
            finally: frame['advancing']=False
        try:
            while frame['requests'] and not frame['busy']:
                frame['busy']=True;method,value,_=frame['requests'][0]
                state=self._js_object(generator.value)['generator_frame']['state']
                if state=='completed' and method=='next':
                    finish('fulfilled',result(DynamicValue(Type('jsundefined'),None),True));continue
                if state=='completed' and method=='throw': finish('rejected',value);continue
                if method=='return':
                    def return_awaited(status,settled,state=state):
                        if status=='rejected':
                            if state in ('completed','suspendedStart'):
                                self._js_object(generator.value)['generator_frame']['state']='completed';finish('rejected',settled)
                            else: advance('throw',settled)
                        elif state in ('completed','suspendedStart'):
                            self._js_object(generator.value)['generator_frame']['state']='completed';finish('fulfilled',result(settled,True))
                        else: advance('return',settled)
                    try: self.js_async_generator_await(value,return_awaited)
                    except VMThrow as error: return_awaited('rejected',self.js_promise_throw_value(error))
                else: advance(method,value)
        finally: frame['pumping']=False

    def js_generator_function_prototype(self):
        if self._js_generator_function_prototype is not None: return self._js_generator_function_prototype
        ref=self.js_object_new();self._js_generator_function_prototype=ref
        self.js_object_set_prototype(ref,self.js_function_default_prototype())
        constructor=JSBuiltinPlaceholder('GeneratorFunction.constructor',self._heap_id);self._js_builtin_functions[constructor.name]=constructor
        self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),DynamicValue(Type('jsfunction'),constructor),False,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('prototype'),DynamicValue(Type('jsobject'),self.js_generator_prototype()),False,False,True)
        self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('GeneratorFunction')),True,False,False,True)
        return ref

    def js_generator_prototype(self):
        if self._js_generator_prototype is not None: return self._js_generator_prototype
        ref=self.js_object_new();self._js_generator_prototype=ref
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_iterator_prototype()))
        for name in ('next','return','throw'):
            builtin=JSBuiltinPlaceholder('Generator.prototype.'+name,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('jsfunction'),builtin),True,False,True)
        self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('Generator')),True,False,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),DynamicValue(Type('jsobject'),self.js_generator_function_prototype()),False,False,True)
        return ref

    def js_generator_function_new(self,arity,callback,captures,this_mode,name,variadic=False,prepared=False):
        function=self.js_function_new_object(arity,callback,captures,this_mode,name,False)
        self._js_user_functions[function.value.object_id]['generator_function']=True
        if variadic: self._js_user_functions[function.value.object_id]['variadic']=True
        if prepared: self._js_user_functions[function.value.object_id]['generator_prepared']=True
        backing=self._js_function_own_backing(function)
        self.js_object_set_prototype(backing,DynamicValue(Type('jsobject'),self.js_generator_function_prototype()))
        prototype=self.js_object_new();self.js_object_set_prototype(prototype,DynamicValue(Type('jsobject'),self.js_generator_prototype()))
        self.js_object_define_data_descriptor(backing,Text.from_string('prototype'),DynamicValue(Type('jsobject'),prototype),True,False,False)
        return function

    def js_generator_body_new(self,callback,captures,flavor='neutral'):
        if flavor not in ('neutral','sync','async'): fail('INVALID_PROGRAM','generator body flavor')
        function=self.js_function_new_object(0,callback,captures,'strict','',False)
        self._js_user_functions[function.value.object_id]['generator_body']=True
        self._js_user_functions[function.value.object_id]['generator_body_flavor']=flavor
        return function

    def js_generator_new(self,function,callback,args,active=None,default_prototype=None):
        prototype=self._js_constructor_prototype(function,default_prototype or self.js_generator_prototype)
        ref=self.js_object_new();self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),prototype))
        self._js_object(ref)['generator_frame']={'state':'suspendedStart','function':function,'active':function if active is None else active,'callback':callback,'args':args,'captures':()}
        return DynamicValue(Type('jsobject'),ref)

    def js_async_generator_yield_star(self,value,callback,captures):
        if not self._js_generator_frames or self._js_active_function!=self._js_generator_frames[-1]: fail('UNSUPPORTED_FEATURE','async generator delegation outside active frame')
        self._js_value(value)
        raise JSAsyncGeneratorDelegation(value,callback,captures)

    def js_async_generator_await_suspend(self,value,callback,captures):
        if not self._js_generator_frames or self._js_active_function!=self._js_generator_frames[-1]: fail('UNSUPPORTED_FEATURE','JavaScript async generator await outside active frame')
        self._js_value(value)
        raise JSGeneratorAwait(value,callback,captures)

    def js_generator_yield(self,value,callback,captures):
        if not self._js_generator_frames or self._js_active_function!=self._js_generator_frames[-1]: fail('UNSUPPORTED_FEATURE','JavaScript yield outside active generator')
        self._js_value(value)
        raise JSGeneratorSuspension(value,callback,captures)

    def js_generator_yield_star(self,iterable,callback,captures):
        if not self._js_generator_frames or self._js_active_function!=self._js_generator_frames[-1]: fail('UNSUPPORTED_FEATURE','JavaScript yield delegation outside active generator')
        self._js_value(iterable)
        raise JSGeneratorDelegation(iterable,callback,captures)

    def js_generator_delegate_step(self,delegate,method,value):
        if delegate.iterator is None:
            iterable=delegate.iterable
            if self._js_value(iterable)[0] in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            iterator_method=self.js_object_get_property_receiver(self.js_property_base(iterable),self.js_symbol_iterator(),iterable)
            iterator=self.js_call(iterator_method,iterable,[])
            if self._js_value(iterator)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            next_method=self.js_object_get_property_receiver(self.js_property_base(iterator),DynamicValue(Type('text'),Text.from_string('next')),iterator)
            delegate.iterator=iterator;delegate.next_method=next_method
        iterator=delegate.iterator;undefined=DynamicValue(Type('jsundefined'),None)
        def get_method(name):
            result=self.js_object_get_property_receiver(self.js_property_base(iterator),DynamicValue(Type('text'),Text.from_string(name)),iterator)
            kind,_=self._js_value(result)
            if kind in ('jsnull','jsundefined'): return None
            if kind!='jsfunction': raise VMThrow('javascript.TypeError')
            return result
        if method=='next': target=delegate.next_method
        else:
            target=get_method(method)
            if target is None:
                if method=='return': return ('continue',value,1)
                close=get_method('return')
                if close is not None:
                    closed=self.js_call(close,iterator,[])
                    if self._js_value(closed)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                raise VMThrow('javascript.TypeError')
        result=self.js_call(target,iterator,[value])
        if self._js_value(result)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        done=self.js_object_get_property_receiver(self.js_property_base(result),DynamicValue(Type('text'),Text.from_string('done')),result)
        if not self.js_truthy(done): return ('yield',result)
        final=self.js_object_get_property_receiver(self.js_property_base(result),DynamicValue(Type('text'),Text.from_string('value')),result)
        return ('continue',final,1 if method=='return' else 0)

    def js_generator_continue(self,callback,args):
        if not self._js_generator_frames or self._js_active_function!=self._js_generator_frames[-1]: fail('UNSUPPORTED_FEATURE','JavaScript generator continuation outside active frame')
        raise JSGeneratorTransfer(callback,args)

    def js_generator_resume(self,method,receiver,args,*,_async_internal=False):
        kind,raw=self._js_value(receiver)
        if kind!='jsobject' or 'generator_frame' not in self._js_object(raw) or 'async_generator_frame' in self._js_object(raw) and not _async_internal: raise VMThrow('javascript.TypeError')
        frame=self._js_object(raw)['generator_frame'];state=frame['state'];undefined=DynamicValue(Type('jsundefined'),None)
        value=args[0] if args else undefined
        def result(value,done):
            ref=self.js_object_new();self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            self.js_object_define_data(ref,Text.from_string('value'),value)
            self.js_object_define_data(ref,Text.from_string('done'),DynamicValue(Type('bool'),done))
            return DynamicValue(Type('jsobject'),ref)
        if state=='executing': raise VMThrow('javascript.TypeError')
        if state=='suspendedAwait' and (not _async_internal or method not in ('awaitFulfilled','awaitRejected')): fail('INVALID_PROGRAM','async generator await resume')
        if state=='suspendedAsyncDelegate' and (not _async_internal or method not in ('delegateNext','delegateReturn','delegateThrow')): fail('INVALID_PROGRAM','async generator delegation resume')
        if state=='completed':
            if method=='throw': raise VMThrow(value)
            return result(value if method=='return' else undefined,True)
        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript generator frame')
        if state=='suspendedStart' and method!='next':
            frame['state']='completed'
            if method=='throw': raise VMThrow(value)
            return result(value,True)
        frame['state']='executing';previous=self._js_active_function;self._js_active_function=frame['active'];self._js_generator_frames.append(frame['active'])
        try:
            delegate=frame.get('delegate') if state=='suspendedYield' else None
            callback=(lambda:frame['callback'](*frame['args'])) if state=='suspendedStart' else (lambda:frame['callback'](value,method=='awaitRejected',*frame['captures'])) if state=='suspendedAwait' else (lambda:frame['callback'](value,{'delegateNext':0,'delegateReturn':1,'delegateThrow':2}[method],*frame['captures'])) if state=='suspendedAsyncDelegate' else (lambda:frame['callback'](value,{'next':0,'return':1,'throw':2}[method],*frame['captures']))
            while True:
                try:
                    if delegate is not None:
                        current=delegate;delegate=None;frame.pop('delegate',None)
                        try: step=self.js_generator_delegate_step(current,method,value)
                        except VMThrow as error:
                            reason=self.js_promise_throw_value(error)
                            callback=lambda current=current,reason=reason:current.callback(reason,2,*current.captures)
                            continue
                        if step[0]=='yield': frame['state']='suspendedYield';frame['delegate']=current;return step[1]
                        callback=lambda current=current,step=step:current.callback(step[1],step[2],*current.captures)
                        continue
                    output=callback();self._check(Type('dynamic'),output);frame['state']='completed';return result(output,True)
                except JSGeneratorTransfer as transfer:
                    callback=lambda transfer=transfer:transfer.callback(*transfer.args)
                except JSGeneratorDelegation as delegation:
                    delegate=delegation;method='next';value=undefined
                except JSAsyncGeneratorDelegation as suspension:
                    if not _async_internal:
                        frame['state']='completed';fail('UNSUPPORTED_FEATURE','async delegation in synchronous generator')
                    frame['state']='suspendedAsyncDelegate';frame['callback']=suspension.callback;frame['captures']=suspension.captures;frame['async_delegate']=suspension
                    return suspension
                except JSGeneratorAwait as suspension:
                    if not _async_internal:
                        frame['state']='completed';fail('UNSUPPORTED_FEATURE','await in synchronous generator')
                    frame['state']='suspendedAwait';frame['callback']=suspension.callback;frame['captures']=suspension.captures
                    return suspension
                except JSGeneratorSuspension as suspension:
                    frame['state']='suspendedYield';frame['callback']=suspension.callback;frame['captures']=suspension.captures
                    return result(suspension.value,False)
                except BaseException:
                    frame['state']='completed';raise
        finally: self._js_generator_frames.pop();self._js_active_function=previous

    def js_async_function_prototype(self):
        if self._js_async_function_prototype is not None: return self._js_async_function_prototype
        ref=self.js_object_new();self._js_async_function_prototype=ref
        self.js_object_set_prototype(ref,self.js_function_default_prototype())
        constructor=JSBuiltinPlaceholder('AsyncFunction.constructor',self._heap_id);self._js_builtin_functions[constructor.name]=constructor
        self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),DynamicValue(Type('jsfunction'),constructor),False,False,True)
        self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('AsyncFunction')),True,False,False,True)
        return ref

    def js_async_function_new(self,arity,callback,captures,this_mode,name,variadic=False):
        function=self.js_function_new_object(arity,callback,captures,this_mode,name,False)
        self._js_user_functions[function.value.object_id]['async_function']=True
        if variadic: self._js_user_functions[function.value.object_id]['variadic']=True
        self.js_object_set_prototype(self._js_function_own_backing(function),DynamicValue(Type('jsobject'),self.js_async_function_prototype()))
        return function

    def js_function_new_variadic(self,arity,callback,captures,this_mode,name,constructible):
        function=self.js_function_new_object(arity,callback,captures,this_mode,name,constructible)
        self._js_user_functions[function.value.object_id]['variadic']=True
        return function
    def _js_function_own_backing(self,function):
        kind,raw=self._js_value(function)
        if kind!='jsfunction': raise VMThrow('javascript.TypeError')
        backing=self._js_function_backings.get(raw)
        if backing is None and isinstance(raw,JSBuiltinPlaceholder):
            if raw.name=='global.Object':
                backing=self.js_object_new()
                self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
                self._js_object(backing)['object_static_pending']=True
                self.js_object_set_prototype(backing,self.js_function_default_prototype())
                self.js_object_define_data_descriptor(backing,Text.from_string('length'),DynamicValue(Type('i32'),1),False,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string('name'),DynamicValue(Type('text'),Text.from_string('Object')),False,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string('prototype'),DynamicValue(Type('jsobject'),self.js_object_default_prototype()),False,False,False)
                intrinsic=self._js_builtin_functions.get('global.Object.defineProperty')
                if intrinsic is None:
                    intrinsic=JSBuiltinPlaceholder('global.Object.defineProperty',self._heap_id);self._js_builtin_functions[intrinsic.name]=intrinsic
                self.js_object_define_data_descriptor(backing,Text.from_string('defineProperty'),DynamicValue(Type('jsfunction'),intrinsic),True,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string('getOwnPropertyDescriptor'),self.js_intrinsic_callable('Object.getOwnPropertyDescriptor'),True,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string('hasOwn'),self.js_intrinsic_callable('Object.hasOwn'),True,False,True)
                for method in ('getPrototypeOf','isExtensible','preventExtensions'):
                    self.js_object_define_data_descriptor(backing,Text.from_string(method),self.js_intrinsic_callable('Object.'+method),True,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string('is'),self.js_intrinsic_callable('Object.is'),True,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string('setPrototypeOf'),self.js_intrinsic_callable('Object.setPrototypeOf'),True,False,True)
                for method in ('create','defineProperties','assign','keys','values','entries','getOwnPropertyNames','getOwnPropertySymbols','getOwnPropertyDescriptors','freeze','seal','isFrozen','isSealed','fromEntries','groupBy'):
                    self.js_object_define_data_descriptor(backing,Text.from_string(method),self.js_intrinsic_callable('Object.'+method),True,False,True)
            if raw.name=='global.Symbol':
                backing=self.js_object_new()
                self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
                self._js_object(backing)['symbol_static_pending']=True
                self.js_object_set_prototype(backing,self.js_function_default_prototype())
                self.js_object_define_data_descriptor(backing,Text.from_string('length'),DynamicValue(Type('i32'),0),False,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string('name'),DynamicValue(Type('text'),Text.from_string('Symbol')),False,False,True)
                self.js_object_define_data_descriptor(backing,Text.from_string('prototype'),DynamicValue(Type('jsobject'),self._js_primitive_prototype('Symbol')),False,False,False)
                for name in ('for','keyFor'):
                    self.js_object_define_data_descriptor(backing,Text.from_string(name),self.js_intrinsic_callable('Symbol.'+name),True,False,True)
                for name in ('iterator',)+JS_WELL_KNOWN_SYMBOL_NAMES:
                    value=self.js_symbol_iterator() if name=='iterator' else self.js_symbol_well_known(name)
                    self.js_object_define_data_descriptor(backing,Text.from_string(name),value,False,False,False)
            names={'ThrowTypeError':'','Array.prototype.values':'values','Array.prototype.keys':'keys','Array.prototype.entries':'entries','ArrayIterator.prototype.next':'next','String.prototype.iterator':'[Symbol.iterator]','StringIterator.prototype.next':'next','Iterator.prototype.iterator':'[Symbol.iterator]'}
            from .javascript_intrinsics_v02 import DATE_METHOD_ARITY
            metadata={name:(label,0) for name,label in names.items()}
            metadata.update({'Date.prototype.'+name:('[Symbol.toPrimitive]' if name=='toPrimitive' else name,arity) for name,arity in DATE_METHOD_ARITY.items()})
            metadata.update({'global.Date.parse':('parse',1),'global.Date.UTC':('UTC',7),'global.Date.now':('now',0)})
            metadata['Function.prototype.hasInstance']=('[Symbol.hasInstance]',1)
            metadata['global.Array.isArray']=('isArray',1);metadata['global.Array.from']=('from',1);metadata['global.Array.of']=('of',0);metadata['Array.species']=('get [Symbol.species]',0)
            metadata.update({'String.prototype.'+method:(method,2 if method in ('slice','substring') else 1) for method in ('charAt','at','slice','includes','startsWith','endsWith','indexOf','lastIndexOf','substring','concat','repeat','padStart','padEnd')})
            metadata.update({'String.prototype.'+method:(method,0) for method in ('trim','trimStart','trimEnd','toUpperCase','toLowerCase')});metadata.update({'String.prototype.'+method:(method,1) for method in ('match','search')});metadata['String.prototype.codePointAt']=('codePointAt',1);metadata['String.prototype.charCodeAt']=('charCodeAt',1);metadata.update({'String.prototype.'+method:(method,2) for method in ('split','replace','replaceAll')})
            metadata['global.String.fromCharCode']=('fromCharCode',1);metadata['global.String.fromCodePoint']=('fromCodePoint',1);metadata['global.String.raw']=('raw',1);metadata['global.JSON.parse']=('parse',2);metadata['global.JSON.stringify']=('stringify',3)
            metadata.update({'global.Number.'+name:(name,1) for name in ('isFinite','isNaN','isInteger','isSafeInteger')})
            metadata['global.parseInt']=('parseInt',2);metadata['global.parseFloat']=('parseFloat',1)
            metadata['global.BigInt.asIntN']=('asIntN',2);metadata['global.BigInt.asUintN']=('asUintN',2);metadata['BigInt#valueOf']=('valueOf',0);metadata['BigInt#toString']=('toString',1)
            metadata.update({'RegExp.prototype.symbol.'+name:('[Symbol.'+name+']',2 if name in ('replace','split') else 1) for name in ('match','search','replace','split')})
            metadata.update({'global.Math.'+method:(method,2 if method in ('atan2','hypot','imul','min','max','pow') else 0 if method=='random' else 1) for method in self._JS_MATH_METHODS})
            metadata.update({'global.Promise.'+name:(name,0 if name=='withResolvers' else 1) for name in ('all','allSettled','any','race','withResolvers','try')})
            metadata.update({'Generator.prototype.'+name:(name,1) for name in ('next','return','throw')})
            metadata.update({'AsyncGenerator.prototype.'+name:(name,1) for name in ('next','return','throw')})
            metadata['AsyncIterator.prototype.iterator']=('[Symbol.asyncIterator]',0)
            metadata['AsyncGeneratorFunction.constructor']=('AsyncGeneratorFunction',1)
            metadata['GeneratorFunction.constructor']=('GeneratorFunction',1)
            metadata.update({'global.Promise.resolve':('resolve',1),'global.Promise.reject':('reject',1),'Promise.prototype.then':('then',2),'Promise.prototype.catch':('catch',1),'Promise.prototype.finally':('finally',1),'Promise.species':('get [Symbol.species]',0)})
            metadata['AsyncFunction.constructor']=('AsyncFunction',1)
            metadata['RegExp.species']=('get [Symbol.species]',0);metadata.update({'RegExp.prototype.'+method:(method,1 if method in ('exec','test') else 0) for method in ('exec','test','toString')});metadata.update({'RegExp.prototype.get.'+key:('get '+key,0) for key in ('source','flags','global','sticky','hasIndices','ignoreCase','multiline','dotAll','unicode','unicodeSets')})
            for category in ('String','Number','Boolean'):
                metadata[category+'#valueOf']=('valueOf',0);metadata[category+'#toString']=('toString',1 if category=='Number' else 0)
            metadata.update({'Number.prototype.'+method:(method,1) for method in ('toFixed','toExponential','toPrecision')})
            metadata['global.Map.groupBy']=('groupBy',2)
            for collection in ('Map','Set'):
                for method in ('get','set','add','has','delete','clear','keys','values','entries','forEach','union','intersection','difference','symmetricDifference','isSubsetOf','isSupersetOf','isDisjointFrom'):
                    metadata[collection+'.prototype.'+method]=(method,2 if method=='set' else 1 if method in ('get','add','has','delete','forEach','union','intersection','difference','symmetricDifference','isSubsetOf','isSupersetOf','isDisjointFrom') else 0)
                metadata[collection+'.prototype.size']=('get size',0);metadata[collection+'Iterator.prototype.next']=('next',0);metadata[collection+'.species']=('get [Symbol.species]',0)
            metadata['Array.prototype.push']=('push',1);metadata['Array.prototype.pop']=('pop',0)
            metadata['Array.prototype.at']=('at',1);metadata['Array.prototype.includes']=('includes',1)
            metadata['Array.prototype.indexOf']=('indexOf',1);metadata['Array.prototype.lastIndexOf']=('lastIndexOf',1);metadata['Array.prototype.join']=('join',1);metadata['Array.prototype.slice']=('slice',2);metadata['Array.prototype.concat']=('concat',1);metadata['Array.prototype.map']=('map',1);metadata['Array.prototype.filter']=('filter',1);metadata['Array.prototype.forEach']=('forEach',1);metadata['Array.prototype.reduce']=('reduce',1);metadata['Array.prototype.reduceRight']=('reduceRight',1);metadata['Array.prototype.splice']=('splice',2);metadata['Array.prototype.toSpliced']=('toSpliced',2);metadata['Array.prototype.sort']=('sort',1);metadata.update({'Array.prototype.'+name:(name,2 if name in ('copyWithin','with') else 1 if name in ('flatMap','fill','toSorted') else 0) for name in ('flat','flatMap','fill','copyWithin','toReversed','toSorted','with')});metadata.update({'Array.prototype.'+name:(name,1) for name in ('every','some','find','findIndex','findLast','findLastIndex')});metadata['Array.prototype.reverse']=('reverse',0)
            metadata['Error.prototype.toString']=('toString',0)
            metadata['global.Symbol.for']=('for',1); metadata['global.Symbol.keyFor']=('keyFor',1)
            metadata['global.Object.defineProperty']=('defineProperty',3)
            metadata['global.Object.getOwnPropertyDescriptor']=('getOwnPropertyDescriptor',2)
            metadata['global.Object.hasOwn']=('hasOwn',2)
            metadata.update({'global.Object.'+method:(method,1) for method in ('getPrototypeOf','isExtensible','preventExtensions')})
            metadata['global.Object.is']=('is',2)
            metadata['global.Object.setPrototypeOf']=('setPrototypeOf',2)
            metadata.update({'global.Object.'+method:(method,2) for method in ('create','defineProperties')})
            metadata['global.Object.assign']=('assign',2)
            metadata['global.Object.groupBy']=('groupBy',2)
            metadata.update({'global.Object.'+method:(method,1) for method in ('keys','values','entries','getOwnPropertyNames','getOwnPropertySymbols','getOwnPropertyDescriptors','freeze','seal','isFrozen','isSealed','fromEntries')})
            if raw.name=='global.Promise':
                self.js_promise_constructor();backing=self._js_function_backings.get(raw)
            elif raw.name=='global.RegExp':
                self.js_regexp_constructor();backing=self._js_function_backings.get(raw)
            elif raw.name=='global.BigInt':
                self.js_bigint_constructor();backing=self._js_function_backings.get(raw)
            elif raw.name in ('global.Number','global.Boolean'):
                self.js_scalar_constructor(raw.name[7:]);backing=self._js_function_backings.get(raw)
            elif raw.name in ('global.Map','global.Set'):
                self.js_collection_constructor(raw.name[7:]);backing=self._js_function_backings.get(raw)
            elif raw.name=='global.String':
                self.js_string_constructor();backing=self._js_function_backings.get(raw)
            elif raw.name=='global.Array':
                self.js_array_constructor();backing=self._js_function_backings.get(raw)
            elif raw.name in ('global.Error','global.TypeError','global.RangeError','global.ReferenceError','global.SyntaxError','global.URIError','global.EvalError','global.AggregateError'):
                self.js_error_constructor(raw.name[7:]);backing=self._js_function_backings.get(raw)
            elif raw.name=='global.Date':
                self.js_date_constructor();backing=self._js_function_backings.get(raw)
            elif backing is None and raw.name in metadata:
                label,arity=metadata[raw.name]
                parent=self.js_function_default_prototype();backing=self.js_object_new()
                self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
                self.js_object_set_prototype(backing,parent)
                configurable=raw.name!='ThrowTypeError'
                self.js_object_define_data_descriptor(backing,Text.from_string('length'),DynamicValue(Type('i32'),arity),False,False,configurable)
                self.js_object_define_data_descriptor(backing,Text.from_string('name'),DynamicValue(Type('text'),Text.from_string(label)),False,False,configurable)
                if raw.name=='AsyncFunction.constructor':
                    self._js_object(backing)['async_constructor']=True
                    self.js_object_define_data_descriptor(backing,Text.from_string('prototype'),DynamicValue(Type('jsobject'),self.js_async_function_prototype()),False,False,False)
                if not configurable: self._js_object(backing)['extensible']=False
        if backing is None: fail('UNSUPPORTED_FEATURE','JavaScript function object metadata')
        return backing
    _JS_OBJECT_STATIC_NAMES=()
    _JS_SYMBOL_UNMODELED_STATIC_NAMES=()

    def _js_reject_missing_object_static(self,ref,key):
        self._js_guard_pending_object_static(self._js_object(ref),key)

    def _js_guard_pending_object_static(self,obj,key):
        if obj.get('object_static_pending') and key.units not in obj['properties'] and any(key.units==tuple(map(ord,name)) for name in self._JS_OBJECT_STATIC_NAMES):
            fail('UNSUPPORTED_FEATURE','JavaScript Object static intrinsic not modeled')
        if obj.get('symbol_static_pending') and key.units not in obj['properties'] and any(key.units==tuple(map(ord,name)) for name in self._JS_SYMBOL_UNMODELED_STATIC_NAMES):
            fail('UNSUPPORTED_FEATURE','JavaScript Symbol static intrinsic not modeled')
        if obj.get('array_static_pending') and key.units not in obj['properties'] and key.units in {tuple(map(ord,name)) for name in ('fromAsync',)}:
            fail('UNSUPPORTED_FEATURE','JavaScript Array static intrinsic not modeled')
        if obj.get('number_static_pending') and key.units not in obj['properties'] and key.units in {tuple(map(ord,name)) for name in ('fromString',)}: fail('UNSUPPORTED_FEATURE','JavaScript Number static intrinsic not modeled')
        if obj.get('map_static_pending') and key.units not in obj['properties'] and key.units==Text.from_string('groupBy').units: fail('UNSUPPORTED_FEATURE','JavaScript Map static intrinsic not modeled')

    def js_function_own_get(self,function,key):
        backing=self._js_function_own_backing(function)
        if not self.js_object_has_property(backing,key,own=True):
            kind,raw=self._js_property_key_value(key)
            if kind=='text': self._js_reject_missing_object_static(backing,raw)
            return DynamicValue(Type('jsundefined'),None)
        return self.js_object_get_property_receiver(backing,key,function)
    def js_function_own_set(self,function,key,value):
        backing=self._js_function_own_backing(function)
        return self.js_object_set_property_receiver(backing,key,value,function)
    def js_function_own_define_data(self,function,key,value,writable,enumerable,configurable):
        self.js_object_update_property_data_descriptor(self._js_function_own_backing(function),key,value,True,writable,enumerable,configurable)
    def js_function_own_update_accessor(self,function,key,getter=_JS_DESCRIPTOR_ABSENT,setter=_JS_DESCRIPTOR_ABSENT,enumerable=None,configurable=None):
        self.js_object_update_accessor_value_descriptor(self._js_function_own_backing(function),key,getter=getter,setter=setter,enumerable=enumerable,configurable=configurable)
    def js_function_own_has(self,function,key):
        return self.js_object_has_property(self._js_function_own_backing(function),key,own=True)
    def js_function_own_delete(self,function,key):
        return self.js_object_delete_property(self._js_function_own_backing(function),key)
    def js_registered_symbol(self,key):
        if not isinstance(key,Text): fail('INVALID_INPUT','symbol registry key')
        symbol=self._js_symbol_registry.get(key.units)
        if symbol is None:
            symbol=self._symbol_agent._intern(key.units,lambda:self.js_symbol_new(DynamicValue(Type('text'),key)))
            self._js_symbol_registry[key.units]=symbol;self._js_symbol_registry_reverse[symbol.value]=key
        return symbol
    def js_import_registered_symbol(self,source,symbol):
        if not isinstance(source,Heap) or source._symbol_agent is not self._symbol_agent:
            fail('INVALID_INPUT','symbol agent mismatch')
        kind,raw=source._js_value(symbol)
        if kind!='jssymbol': fail('INVALID_INPUT','registered symbol')
        key=source._js_symbol_registry_reverse.get(raw)
        if key is None: fail('UNSUPPORTED_FEATURE','unregistered cross-realm symbol')
        return self.js_registered_symbol(key)
    def js_import_shared_symbol(self,source,symbol):
        """Resolve a same-agent symbol into a destination-owned handle."""
        if not isinstance(source,Heap) or source._symbol_agent is not self._symbol_agent:
            fail('INVALID_INPUT','symbol agent mismatch')
        kind,raw=source._js_value(symbol)
        if kind!='jssymbol': fail('INVALID_INPUT','symbol')
        if source is self: return symbol
        key=source._js_symbol_registry_reverse.get(raw)
        if key is not None: return self.js_registered_symbol(key)
        if source._js_symbol_iterator==raw: return self.js_symbol_iterator()
        for name,value in source._js_well_known_symbols.items():
            if value.value==raw: return self.js_symbol_well_known(name)
        agent=self._symbol_agent
        with agent._lock:
            origin=source._js_symbol_origins.get(raw)
            fresh=origin is None
            if fresh:
                if agent._unique_count>=agent._max_unique: fail('RESOURCE_LIMIT','symbol agent unique symbols')
                origin=object()
            existing=self._js_symbol_origin_values.get(origin)
            if existing is not None: return existing
            description=source._js_symbols[raw.symbol_id]
            arg=DynamicValue(Type('jsundefined'),None) if description is None else DynamicValue(Type('text'),description)
            local=self.js_symbol_new(arg)
            if fresh:
                agent._unique_count+=1
                source._js_symbol_origins[raw]=origin;source._js_symbol_origin_values[origin]=symbol
            self._js_symbol_origins[local.value]=origin;self._js_symbol_origin_values[origin]=local
            return local
    def js_symbol_new(self,description):
        kind,_=self._js_value(description)
        if kind=='jssymbol': raise VMThrow('javascript.TypeError')
        text=None if kind=='jsundefined' else self.js_to_property_key(description)
        size=0 if text is None else len(text.units)
        if self._js_symbol_units+size>1000000: fail('RESOURCE_LIMIT','JavaScript symbol description limit')
        identifier=self._js_allocate_id();symbol=JSSymbol(self._heap_id,identifier)
        self._log(('js_symbol_new',identifier));self._js_symbols[identifier]=text;self._js_symbol_units+=size
        return DynamicValue(Type('jssymbol'),symbol)
    def js_symbol_well_known(self,name):
        if name not in JS_WELL_KNOWN_SYMBOL_NAMES: fail('UNSUPPORTED_FEATURE','JavaScript well-known symbol')
        value=self._js_well_known_symbols.get(name)
        if value is None:
            value=self.js_symbol_new(DynamicValue(Type('text'),Text.from_string('Symbol.'+name)))
            self._js_well_known_symbols[name]=value
        return value
    def js_symbol_iterator(self):
        if self._js_symbol_iterator is None:
            self._js_symbol_iterator=self.js_symbol_new(DynamicValue(Type('text'),Text.from_string('Symbol.iterator'))).value
        return DynamicValue(Type('jssymbol'),self._js_symbol_iterator)
    def js_new_target(self):
        return self._js_new_target if self._js_new_target is not None else DynamicValue(Type('jsundefined'),None)
    def js_call(self,function,receiver,args,*,_new_target=None):
        previous=self._js_new_target;previous_function=self._js_active_function
        self._js_new_target=_new_target;self._js_active_function=function
        try: return self._js_call_inner(function,receiver,args)
        finally: self._js_new_target=previous;self._js_active_function=previous_function
    def _js_call_inner(self,function,receiver,args):
        kind,target=self._js_value(function)
        if kind!='jsfunction': raise VMThrow('javascript.TypeError')
        if isinstance(target,JSBuiltinPlaceholder): return self.js_call_builtin(function,receiver,args)
        info=self._js_user_functions[target.object_id]
        if info.get('class_constructor') and self._js_new_target is None: raise VMThrow('javascript.TypeError')
        if 'bound_target' in info: return self.js_call(info['bound_target'],info['bound_this'],list(info['bound_args'])+args)
        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired JavaScript function frame')
        if info.get('generator_body') and (not self._js_generator_frames or self._js_generator_frames[-1]!=function): fail('UNSUPPORTED_FEATURE','generator body outside active generator')
        receiver_kind,receiver_value=self._js_value(receiver)
        mode=info.get('this_mode')
        if mode is None:
            if receiver_kind!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript user function receiver')
            actual=receiver_value
        elif mode=='strict': actual=receiver
        elif receiver_kind in ('jsnull','jsundefined'): actual=self.js_global_this()
        elif receiver_kind in ('jsobject','jsfunction'): actual=receiver
        else: actual=DynamicValue(Type('jsobject'),self.js_to_object(receiver))
        if info.get('variadic',False):
            arguments=self.allocate_array(Type('dynamic'),len(args))
            for index,value in enumerate(args): self.array_store(arguments,index,value)
            if info.get('async_generator_function'):
                if info.get('async_generator_prepared'):
                    body=info['callback'](actual,arguments,*info['captures'])
                    kind,raw=self._js_value(body)
                    if kind!='jsfunction' or not isinstance(raw,JSUserFunction) or not self._js_user_functions[raw.object_id].get('generator_body'): fail('INVALID_PROGRAM','async generator preparation must return a body')
                    body_info=self._js_user_functions[raw.object_id]
                    if body_info.get('generator_body_flavor')=='sync': fail('UNSUPPORTED_FEATURE','synchronous body in async generator')
                    if body_info.get('generator_claimed'): fail('INVALID_PROGRAM','generator body already claimed')
                    body_info['generator_claimed']=True
                    undefined=DynamicValue(Type('jsundefined'),None)
                    return self.js_async_generator_new(function,lambda:self.js_call(body,undefined,[]),(),active=body)
                return self.js_async_generator_new(function,info['callback'],(actual,arguments,*info['captures']))
            if info.get('generator_function'):
                if info.get('generator_prepared'):
                    body=info['callback'](actual,arguments,*info['captures'])
                    kind,raw=self._js_value(body)
                    if kind!='jsfunction' or not isinstance(raw,JSUserFunction) or not self._js_user_functions[raw.object_id].get('generator_body'): fail('INVALID_PROGRAM','generator preparation must return a body')
                    body_info=self._js_user_functions[raw.object_id]
                    if body_info.get('generator_body_flavor')=='async': fail('UNSUPPORTED_FEATURE','asynchronous body in synchronous generator')
                    if body_info.get('generator_claimed'): fail('INVALID_PROGRAM','generator body already claimed')
                    body_info['generator_claimed']=True
                    undefined=DynamicValue(Type('jsundefined'),None)
                    return self.js_generator_new(function,lambda:self.js_call(body,undefined,[]),(),active=body)
                return self.js_generator_new(function,info['callback'],(actual,arguments,*info['captures']))
            if info.get('async_function'):
                promise=self.js_promise_new()
                self.js_async_run(promise,lambda:info['callback'](actual,arguments,*info['captures']),self._js_active_function)
                return promise
            result=info['callback'](actual,arguments,*info['captures']);self._check(Type('dynamic'),result);return result
        arguments=list(args[:info['arity']])
        while len(arguments)<info['arity']: arguments.append(DynamicValue(Type('jsundefined'),None))
        if info.get('async_generator_function'): return self.js_async_generator_new(function,info['callback'],(actual,*arguments,*info['captures']))
        if info.get('generator_function'): return self.js_generator_new(function,info['callback'],(actual,*arguments,*info['captures']))
        if info.get('async_function'):
            promise=self.js_promise_new()
            self.js_async_run(promise,lambda:info['callback'](actual,*arguments,*info['captures']),self._js_active_function)
            return promise
        result=info['callback'](actual,*arguments,*info['captures']);self._check(Type('dynamic'),result);return result
    def _js_argument_length(self,value):
        # ToLength applies ToNumber before truncation and the implementation's
        # argument-count limit.  Keep the original receiver during conversion.
        n=self.js_to_number(value).to_float()
        return 0 if math.isnan(n) or n<=0 else 1000001 if math.isinf(n) or n>=1000001 else int(n)
    def js_ordinary_has_instance(self,receiver,argument):
        if self._js_value(receiver)[0]!='jsfunction': return DynamicValue(Type('bool'),False)
        _,raw=self._js_value(receiver)
        if isinstance(raw,JSUserFunction):
            info=self._js_user_functions[raw.object_id]
            if 'bound_target' in info: return DynamicValue(Type('bool'),self.js_instanceof(argument,info['bound_target']))
        argument_kind,_=self._js_value(argument)
        if argument_kind not in ('jsobject','jsfunction'): return DynamicValue(Type('bool'),False)
        constructor=self._js_function_own_backing(receiver)
        prototype=self.js_object_get_receiver(constructor,Text.from_string('prototype'),receiver)
        prototype_kind,prototype_value=self._js_value(prototype)
        if prototype_kind=='jsfunction': prototype_value=self._js_function_own_backing(prototype)
        elif prototype_kind!='jsobject': raise VMThrow('javascript.TypeError')
        current=self._js_function_own_backing(argument) if argument_kind=='jsfunction' else argument.value
        seen=set()
        while True:
            current=self._js_object(current)['prototype']
            if current is None: return DynamicValue(Type('bool'),False)
            if current==prototype_value: return DynamicValue(Type('bool'),True)
            if current in seen: fail('INVALID_PROGRAM','JavaScript prototype cycle')
            seen.add(current)

    def js_instanceof(self,left,right):
        kind,_=self._js_value(right)
        if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        base=self.js_property_base(right)
        method=self.js_object_get_property_receiver(base,self.js_symbol_well_known('hasInstance'),right)
        method_kind,_=self._js_value(method)
        if method_kind not in ('jsundefined','jsnull'):
            return self.js_truthy(self.js_call(method,right,[left]))
        if kind!='jsfunction': raise VMThrow('javascript.TypeError')
        return self.js_ordinary_has_instance(right,left).value
    def js_call_builtin(self,function,receiver,args):
        kind,target=self._js_value(function)
        if kind!='jsfunction': raise VMThrow('javascript.TypeError')
        if not isinstance(target,JSBuiltinPlaceholder): fail('UNSUPPORTED_FEATURE','JavaScript builtin call target')
        receiver_kind,receiver_value=self._js_value(receiver)
        name=target.name
        if name=='AsyncGeneratorFunction.constructor': fail('UNSUPPORTED_FEATURE','JavaScript AsyncGeneratorFunction constructor')
        if name=='AsyncIterator.prototype.iterator': return receiver
        if name in ('AsyncGenerator.prototype.next','AsyncGenerator.prototype.return','AsyncGenerator.prototype.throw'): return self.js_async_generator_resume(name.rsplit('.',1)[1],receiver,args)
        if name=='GeneratorFunction.constructor': fail('UNSUPPORTED_FEATURE','JavaScript GeneratorFunction constructor')
        if name in ('Generator.prototype.next','Generator.prototype.return','Generator.prototype.throw'): return self.js_generator_resume(name.rsplit('.',1)[1],receiver,args)
        if name=='AsyncFunction.constructor': fail('UNSUPPORTED_FEATURE','JavaScript AsyncFunction constructor')
        if name=='global.Promise': raise VMThrow('javascript.TypeError')
        if name=='Promise.species': return receiver
        if name in ('global.Promise.resolve','global.Promise.reject','global.Promise.all','global.Promise.allSettled','global.Promise.any','global.Promise.race','global.Promise.withResolvers','global.Promise.try'): return self.js_promise_static(name.rsplit('.',1)[1],receiver,args)
        if name.startswith('Promise.prototype.'): return self.js_promise_method(name.rsplit('.',1)[1],receiver,args)
        if name.startswith('global.Math.'): return self.js_math_call(name[12:],args)
        if name=='global.RegExp': return self.js_regexp_construct(args,function)
        if name=='RegExp.species': return receiver
        if name.startswith('RegExp.prototype.'): return self.js_regexp_call(name,receiver,args)
        if name=='ThrowTypeError': raise VMThrow('javascript.TypeError')
        if name=='global.Map.groupBy': return self.js_map_group_by(args)
        if name in ('global.Map','global.Set'): raise VMThrow('javascript.TypeError')
        if name.startswith(('Map.prototype.','Set.prototype.')): return self.js_collection_call(name,receiver,args)
        if name in ('MapIterator.prototype.next','SetIterator.prototype.next'): return self.js_collection_iterator_next(receiver,name.startswith('Map'))
        if name=='global.JSON.parse': return self.js_json_parse(args)
        if name=='global.JSON.stringify': return self.js_json_stringify(args)
        if name=='global.BigInt': return DynamicValue(Type('bigint'),self.js_bigint_convert(args[0] if args else DynamicValue(Type('jsundefined'),None),allow_number=True))
        if name in ('global.BigInt.asIntN','global.BigInt.asUintN'): return self.js_bigint_as_n(name.endswith('asIntN'),args)
        if name in ('global.parseInt','global.parseFloat'): return self.js_parse_number(name[7:],args)
        if name in ('Number.prototype.toFixed','Number.prototype.toExponential','Number.prototype.toPrecision'): return self.js_number_format(name.rsplit('.',1)[1],receiver,args)
        if name in ('global.Number','global.Boolean'): return self.js_scalar_value(name[7:],args)
        if name in ('global.Number.isFinite','global.Number.isNaN','global.Number.isInteger','global.Number.isSafeInteger'):
            value=args[0] if args else DynamicValue(Type('jsundefined'),None);kind,raw=self._js_value(value)
            if kind not in ('i32','f64'): return DynamicValue(Type('bool'),False)
            number=float(raw) if kind=='i32' else raw.to_float();method=name.rsplit('.',1)[1]
            result=math.isnan(number) if method=='isNaN' else math.isfinite(number) if method=='isFinite' else math.isfinite(number) and number.is_integer() and (method!='isSafeInteger' or abs(number)<=9007199254740991)
            return DynamicValue(Type('bool'),result)
        if name=='global.String': return self.js_string_call(args)
        if name=='global.String.raw':
            undefined=DynamicValue(Type('jsundefined'),None);template=args[0] if args else undefined
            template_kind,template_raw=self._js_value(template)
            if template_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            template_ref=self._js_function_own_backing(template) if template_kind=='jsfunction' else template_raw if template_kind=='jsobject' else self.js_to_object(template)
            template_receiver=template if template_kind in ('jsobject','jsfunction') else DynamicValue(Type('jsobject'),template_ref)
            key=lambda name: DynamicValue(Type('text'),Text.from_string(name))
            raw=self.js_object_get_property_receiver(template_ref,key('raw'),template_receiver);raw_kind,raw_value=self._js_value(raw)
            if raw_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            raw_ref=self._js_function_own_backing(raw) if raw_kind=='jsfunction' else raw_value if raw_kind=='jsobject' else self.js_to_object(raw)
            raw_receiver=raw if raw_kind in ('jsobject','jsfunction') else DynamicValue(Type('jsobject'),raw_ref)
            length=self._js_argument_length(self.js_object_get_property_receiver(raw_ref,key('length'),raw_receiver))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript String.raw segments')
            units=[]
            def append(value):
                part=self.js_primitive_to_string(self.js_to_primitive(value,'string')).units
                if len(units)+len(part)>1000000: fail('RESOURCE_LIMIT','JavaScript String.raw output')
                units.extend(part)
            for index in range(length):
                append(self.js_object_get_property_receiver(raw_ref,key(str(index)),raw_receiver))
                if index+1<length and index+1<len(args): append(args[index+1])
            return DynamicValue(Type('text'),Text(tuple(units)))
        if name in ('global.String.fromCharCode','global.String.fromCodePoint'):
            units=[]
            for arg in args:
                number=self.js_to_number(arg).to_float()
                if name=='global.String.fromCharCode':
                    unit=0 if not math.isfinite(number) or number==0 else math.trunc(number)%65536
                    units.append(unit)
                else:
                    if not math.isfinite(number) or number<0 or number>0x10ffff or number!=math.trunc(number): raise VMThrow('javascript.RangeError')
                    point=int(number)
                    if point<0x10000: units.append(point)
                    else:
                        point-=0x10000;units.extend((0xd800+(point>>10),0xdc00+(point&1023)))
                if len(units)>1000000: fail('RESOURCE_LIMIT','JavaScript String code point output')
            return DynamicValue(Type('text'),Text(tuple(units)))
        if name in ('String.prototype.charAt','String.prototype.at','String.prototype.slice','String.prototype.includes','String.prototype.startsWith','String.prototype.endsWith','String.prototype.indexOf','String.prototype.lastIndexOf','String.prototype.substring','String.prototype.concat','String.prototype.repeat','String.prototype.padStart','String.prototype.padEnd','String.prototype.trim','String.prototype.trimStart','String.prototype.trimEnd','String.prototype.codePointAt','String.prototype.charCodeAt','String.prototype.split','String.prototype.replace','String.prototype.replaceAll','String.prototype.match','String.prototype.search','String.prototype.toUpperCase','String.prototype.toLowerCase'):
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            undefined=DynamicValue(Type('jsundefined'),None);method=name.rsplit('.',1)[1]
            if method in ('split','replace','replaceAll','match','search'):
                search=args[0] if args else undefined;other=args[1] if len(args)>1 else undefined
                search_kind,_=self._js_value(search)
                if search_kind not in ('jsnull','jsundefined'):
                    base=self._js_function_own_backing(search) if search_kind=='jsfunction' else search.value if search_kind=='jsobject' else self.js_to_object(search)
                    if method=='replaceAll' and search_kind in ('jsobject','jsfunction'):
                        match=self.js_object_get_property_receiver(base,self.js_symbol_well_known('match'),search)
                        is_regexp=self.js_truthy(match) if self._js_value(match)[0]!='jsundefined' else search_kind=='jsobject' and 'regexp_pattern' in self._js_object(search.value)
                        if is_regexp:
                            flags=self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('flags')),search)
                            if self._js_value(flags)[0] in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
                            if 103 not in self.js_primitive_to_string(self.js_to_primitive(flags,'string')).units: raise VMThrow('javascript.TypeError')
                    symbol=method if method in ('split','match','search') else 'replace'
                    handler=self.js_object_get_property_receiver(base,self.js_symbol_well_known(symbol),search);handler_kind,_=self._js_value(handler)
                    if handler_kind not in ('jsundefined','jsnull'):
                        if handler_kind!='jsfunction': raise VMThrow('javascript.TypeError')
                        return self.js_call(handler,search,[receiver] if method in ('match','search') else [receiver,other])
            text=self.js_primitive_to_string(self.js_to_primitive(receiver,'string'));units=text.units;length=len(units)
            if method in ('match','search'):
                regexp=self.js_regexp_construct([search],self.js_intrinsic_callable('RegExp'))
                handler=self.js_object_get_property_receiver(regexp.value,self.js_symbol_well_known(method),regexp)
                return self.js_call(handler,regexp,[DynamicValue(Type('text'),text)])
            if method in ('toUpperCase','toLowerCase'):
                from .javascript_unicode_case_v02 import UPPER, LOWER, UNASSIGNED_RANGES, UPPER_VERSION_DRIFT
                from bisect import bisect_right
                mapping=UPPER if method=='toUpperCase' else LOWER
                sigma_context=method=='toLowerCase' and 0x3a3 in units
                if sigma_context:
                    from .javascript_unicode_properties_v02 import CASED_RANGES, CASE_IGNORABLE_RANGES
                    def in_ranges(point,ranges):
                        i=bisect_right(ranges,(point,0x110000))-1
                        return i>=0 and point<=ranges[i][1]
                    # Store whether a cased character is reachable to the right
                    # through only case-ignorable characters, indexed by UTF-16 unit.
                    cased_after=bytearray(length);seen_cased=False;scan=length
                    while scan:
                        scan-=1;point=units[scan]
                        if 0xdc00<=point<=0xdfff and scan and 0xd800<=units[scan-1]<=0xdbff:
                            scan-=1;point=0x10000+((units[scan]-0xd800)<<10)+(point-0xdc00)
                        cased_after[scan]=seen_cased
                        if not in_ranges(point,CASE_IGNORABLE_RANGES): seen_cased=in_ranges(point,CASED_RANGES)
                    seen_cased=False
                converted=[];index=0
                while index<length:
                    start=index;unit=units[index];index+=1;point=unit;original=(unit,)
                    if 0xd800<=unit<=0xdbff and index<length and 0xdc00<=units[index]<=0xdfff:
                        low=units[index];index+=1;point=0x10000+((unit-0xd800)<<10)+(low-0xdc00);original=(unit,low)
                    range_index=bisect_right(UNASSIGNED_RANGES,(point,0x110000))-1
                    if range_index>=0 and point<=UNASSIGNED_RANGES[range_index][1]: fail('UNSUPPORTED_FEATURE','JavaScript Unicode version mismatch')
                    if method=='toUpperCase' and point in UPPER_VERSION_DRIFT: fail('UNSUPPORTED_FEATURE','JavaScript Unicode version mismatch')
                    mapped=(0x3c2 if seen_cased and not cased_after[start] else 0x3c3,) if sigma_context and point==0x3a3 else mapping.get(point,original)
                    if sigma_context:
                        if not in_ranges(point,CASE_IGNORABLE_RANGES): seen_cased=in_ranges(point,CASED_RANGES)
                    if len(converted)+len(mapped)>1000000: fail('RESOURCE_LIMIT','JavaScript case mapping length')
                    converted.extend(mapped)
                return DynamicValue(Type('text'),Text(tuple(converted)))
            def integer(value):
                number=self.js_to_number(value).to_float()
                return 0 if math.isnan(number) or number==0 else number if math.isinf(number) else math.trunc(number)
            if method=='split':
                if self._js_value(other)[0]=='jsundefined': limit=0xffffffff
                else:
                    number=self.js_to_number(other).to_float();limit=0 if not math.isfinite(number) or number==0 else math.trunc(number)%0x100000000
                out=self.js_array_new()
                if limit==0: return DynamicValue(Type('jsobject'),out)
                if self._js_value(search)[0]=='jsundefined': parts=[units]
                else:
                    separator=self.js_primitive_to_string(self.js_to_primitive(search,'string')).units
                    if not separator: parts=[(unit,) for unit in units[:min(limit,1000001)]]
                    else:
                        source=''.join(map(chr,units));pattern=''.join(map(chr,separator));parts=[];start=0
                        while len(parts)<limit:
                            at=source.find(pattern,start)
                            if at<0: parts.append(units[start:]);break
                            parts.append(units[start:at]);start=at+len(separator)
                            if len(parts)>1000000: fail('RESOURCE_LIMIT','JavaScript string split length')
                    if len(parts)>1000000: fail('RESOURCE_LIMIT','JavaScript string split length')
                for index,part in enumerate(parts[:limit]): self.js_object_define_data(out,Text.from_string(str(index)),DynamicValue(Type('text'),Text(tuple(part))))
                return DynamicValue(Type('jsobject'),out)
            if method in ('replace','replaceAll'):
                needle=self.js_primitive_to_string(self.js_to_primitive(search,'string')).units
                functional=self._js_value(other)[0]=='jsfunction'
                replacement=None if functional else self.js_primitive_to_string(self.js_to_primitive(other,'string')).units
                source=''.join(map(chr,units));pattern=''.join(map(chr,needle));result=[];position=0;last=0
                def append(part):
                    if len(result)+len(part)>1000000: fail('RESOURCE_LIMIT','JavaScript string replacement length')
                    result.extend(part)
                while position<=length:
                    at=source.find(pattern,position)
                    if at<0: break
                    append(units[last:at]);i=0
                    if functional:
                        mapped=self.js_call(other,undefined,[DynamicValue(Type('text'),Text(needle)),DynamicValue(Type('i32'),at),DynamicValue(Type('text'),text)])
                        append(self.js_primitive_to_string(self.js_to_primitive(mapped,'string')).units)
                    while not functional and i<len(replacement):
                        if replacement[i]==36 and i+1<len(replacement):
                            token=replacement[i+1]
                            if token==36: append((36,));i+=2;continue
                            if token==38: append(needle);i+=2;continue
                            if token==96: append(units[:at]);i+=2;continue
                            if token==39: append(units[at+len(needle):]);i+=2;continue
                        append((replacement[i],));i+=1
                    last=at+len(needle)
                    if method=='replace': break
                    position=at+max(1,len(needle))
                append(units[last:])
                return DynamicValue(Type('text'),Text(tuple(result)))
            if method=='concat':
                result=list(units)
                for arg in args:
                    part=self.js_primitive_to_string(self.js_to_primitive(arg,'string')).units
                    if len(result)+len(part)>1000000: fail('RESOURCE_LIMIT','JavaScript string concat length')
                    result.extend(part)
                return DynamicValue(Type('text'),Text(tuple(result)))
            if method=='repeat':
                count=integer(args[0] if args else undefined)
                if count<0 or math.isinf(count): raise VMThrow('javascript.RangeError')
                if len(units)*count>1000000: fail('RESOURCE_LIMIT','JavaScript string repeat length')
                return DynamicValue(Type('text'),Text(units*count))
            if method in ('padStart','padEnd'):
                maximum=self._js_argument_length(args[0] if args else undefined)
                if maximum<=length: return DynamicValue(Type('text'),text)
                fill=args[1] if len(args)>1 else undefined
                filler=Text.from_string(' ').units if self._js_value(fill)[0]=='jsundefined' else self.js_primitive_to_string(self.js_to_primitive(fill,'string')).units
                if not filler: return DynamicValue(Type('text'),text)
                if maximum>1000000: fail('RESOURCE_LIMIT','JavaScript string pad length')
                required=maximum-length;padding=(filler*((required+len(filler)-1)//len(filler)))[:required]
                return DynamicValue(Type('text'),Text(padding+units if method=='padStart' else units+padding))
            if method=='substring':
                start=max(0,min(integer(args[0] if args else undefined),length))
                end=length if len(args)<2 or self._js_value(args[1])[0]=='jsundefined' else max(0,min(integer(args[1]),length))
                return DynamicValue(Type('text'),Text(units[min(start,end):max(start,end)]))
            if method in ('indexOf','lastIndexOf'):
                search=args[0] if args else undefined;needle=self.js_primitive_to_string(self.js_to_primitive(search,'string')).units
                if method=='indexOf': position=max(0,min(integer(args[1] if len(args)>1 else undefined),length))
                else:
                    n=self.js_to_number(args[1] if len(args)>1 else undefined).to_float()
                    position=length if math.isnan(n) else max(0,min(n if math.isinf(n) else math.trunc(n),length))
                source=''.join(map(chr,units));pattern=''.join(map(chr,needle))
                found=source.find(pattern,position) if method=='indexOf' else source.rfind(pattern,0,min(length,position+len(needle)))
                return DynamicValue(Type('i32'),found)
            if method in ('trim','trimStart','trimEnd'):
                def whitespace(unit): return 9<=unit<=13 or unit in (32,160,5760,8232,8233,8239,8287,12288,65279) or 8192<=unit<=8202
                start=0;end=length
                if method!='trimEnd':
                    while start<end and whitespace(units[start]): start+=1
                if method!='trimStart':
                    while end>start and whitespace(units[end-1]): end-=1
                return DynamicValue(Type('text'),Text(units[start:end]))
            if method in ('codePointAt','charCodeAt'):
                index=integer(args[0] if args else undefined)
                if index<0 or index>=length: return DynamicValue(Type('f64'),Float64(0x7ff8000000000000)) if method=='charCodeAt' else undefined
                first=units[index]
                if method=='charCodeAt': return DynamicValue(Type('i32'),first)
                if 0xd800<=first<=0xdbff and index+1<length and 0xdc00<=units[index+1]<=0xdfff:
                    first=0x10000+((first-0xd800)<<10)+(units[index+1]-0xdc00)
                return DynamicValue(Type('i32'),first)
            if method in ('charAt','at'):
                index=integer(args[0] if args else undefined)
                if method=='at' and index<0: index+=length
                if index<0 or index>=length: return undefined if method=='at' else DynamicValue(Type('text'),Text(()))
                return DynamicValue(Type('text'),Text((units[index],)))
            if method=='slice':
                def clamp(value):
                    n=integer(value)
                    return max(length+n,0) if n<0 else min(n,length)
                start=clamp(args[0] if args else undefined);end=length if len(args)<2 or self._js_value(args[1])[0]=='jsundefined' else clamp(args[1])
                return DynamicValue(Type('text'),Text(units[start:max(start,end)]))
            search=args[0] if args else undefined;search_kind,search_raw=self._js_value(search)
            if search_kind in ('jsobject','jsfunction'):
                match=self.js_object_get_property_receiver(self.js_property_base(search),self.js_symbol_well_known('match'),search)
                if self._js_value(match)[0]!='jsundefined' and self.js_truthy(match): raise VMThrow('javascript.TypeError')
            needle=self.js_primitive_to_string(self.js_to_primitive(search,'string')).units
            if method=='endsWith' and (len(args)<2 or self._js_value(args[1])[0]=='jsundefined'): position=length
            else:
                n=integer(args[1] if len(args)>1 else undefined);position=max(0,min(n,length))
            source=''.join(map(chr,units));pattern=''.join(map(chr,needle))
            if method=='includes': result=source.find(pattern,position)>=0
            elif method=='startsWith': result=source.startswith(pattern,position)
            else: result=len(needle)<=position and source[position-len(needle):position]==pattern
            return DynamicValue(Type('bool'),result)
        if name=='global.Array': return self.js_array_construct(args,function)
        if name in ('Array.species','Map.species','Set.species'): return receiver
        if name in ('global.Array.from','global.Array.of'):
            undefined=DynamicValue(Type('jsundefined'),None)
            def constructor():
                if receiver_kind!='jsfunction': return False
                try: self._js_require_constructor(receiver);return True
                except VMThrow as error:
                    if error.type_name!='javascript.TypeError': raise
                    return False
            def create(length=None):
                if constructor(): return self.js_construct(receiver,[] if length is None else [self._js_array_number(length)])
                return DynamicValue(Type('jsobject'),self.js_array_new())
            def put(target,index,value):
                self.js_object_update_property_data_descriptor(self.js_property_base(target),DynamicValue(Type('text'),Text.from_string(str(index))),value,True,True,True,True)
            def finish(target,length):
                ref=self.js_property_base(target);key=DynamicValue(Type('text'),Text.from_string('length'))
                if not self.js_object_set_property_receiver(ref,key,self._js_array_number(length),target): raise VMThrow('javascript.TypeError')
                return target
            if name=='global.Array.of':
                if len(args)>1000000: fail('RESOURCE_LIMIT','JavaScript Array.of length')
                result=create(len(args))
                for index,value in enumerate(args): put(result,index,value)
                return finish(result,len(args))
            items=args[0] if args else undefined;mapper=args[1] if len(args)>1 else undefined;this_arg=args[2] if len(args)>2 else undefined
            mapper_kind,_=self._js_value(mapper);mapping=mapper_kind!='jsundefined'
            if mapping and mapper_kind!='jsfunction': raise VMThrow('javascript.TypeError')
            item_kind,item_raw=self._js_value(items)
            if item_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            source=self._js_function_own_backing(items) if item_kind=='jsfunction' else item_raw if item_kind=='jsobject' else self.js_to_object(items)
            source_receiver=items if item_kind in ('jsobject','jsfunction') else DynamicValue(Type('jsobject'),source)
            method=self.js_object_get_property_receiver(source,self.js_symbol_iterator(),items);method_kind,_=self._js_value(method)
            if method_kind not in ('jsundefined','jsnull'):
                if method_kind!='jsfunction': raise VMThrow('javascript.TypeError')
                result=create();iterator_value=self.js_call(method,items,[])
                if self._js_value(iterator_value)[0]=='jsfunction': fail('UNSUPPORTED_FEATURE','function-valued JavaScript iterator object')
                iterator=self.js_iterator_from_object(self.js_require_object(iterator_value));index=0
                while True:
                    if index>=1000000: fail('RESOURCE_LIMIT','JavaScript Array.from length')
                    value=self.js_iterator_next(iterator)
                    if self.js_iterator_done(iterator): return finish(result,index)
                    try:
                        mapped=self.js_call(mapper,this_arg,[value,self._js_array_number(index)]) if mapping else value
                        put(result,index,mapped)
                    except VMThrow:
                        try: self.js_iterator_close(iterator)
                        except VMThrow: pass
                        raise
                    index+=1
            length_key=DynamicValue(Type('text'),Text.from_string('length'))
            length=self._js_argument_length(self.js_object_get_property_receiver(source,length_key,source_receiver))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript Array.from length')
            result=create(length)
            for index in range(length):
                value=self.js_object_get_property_receiver(source,DynamicValue(Type('text'),Text.from_string(str(index))),source_receiver)
                mapped=self.js_call(mapper,this_arg,[value,self._js_array_number(index)]) if mapping else value
                put(result,index,mapped)
            return finish(result,length)
        if name=='global.Array.isArray':
            value=args[0] if args else DynamicValue(Type('jsundefined'),None);kind,raw=self._js_value(value)
            return DynamicValue(Type('bool'),kind=='jsobject' and bool(self._js_object(raw).get('array_exotic')))
        if name in ('global.Error','global.TypeError','global.RangeError','global.ReferenceError','global.SyntaxError','global.URIError','global.EvalError','global.AggregateError'):
            return self.js_error_construct(name[7:],args,function)
        if name=='Error.prototype.toString':
            if receiver_kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value
            def field(key,default):
                value=self.js_object_get_property_receiver(ref,DynamicValue(Type('text'),Text.from_string(key)),receiver)
                return Text.from_string(default) if self._js_value(value)[0]=='jsundefined' else self.js_primitive_to_string(self.js_to_primitive(value,'string'))
            error_name=field('name','Error');message=field('message','')
            result=message if not error_name.units else error_name if not message.units else error_name.concat(Text.from_string(': ')).concat(message)
            return DynamicValue(Type('text'),result)
        if name=='Function.prototype': return DynamicValue(Type('jsundefined'),None)
        if name=='Function.prototype.hasInstance': return self.js_ordinary_has_instance(receiver,args[0] if args else DynamicValue(Type('jsundefined'),None))
        if name=='Date.prototype.toPrimitive':
            if receiver_kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            hint=args[0] if args else DynamicValue(Type('jsundefined'),None);kind,raw=self._js_value(hint)
            if kind!='text': raise VMThrow('javascript.TypeError')
            hint_text=''.join(map(chr,raw.units))
            if hint_text not in ('default','string','number'): raise VMThrow('javascript.TypeError')
            return self.js_ordinary_to_primitive(receiver,'number' if hint_text=='number' else 'string')
        if name.startswith('Date.prototype.'):
            method=name.split('.',2)[2]
            if method=='toJSON':
                if receiver_kind=='jsfunction':
                    obj=self._js_function_own_backing(receiver);this=receiver
                else:
                    obj=self.js_to_object(receiver);this=DynamicValue(Type('jsobject'),obj)
                primitive=self.js_to_primitive(this,'number');kind,number=self._js_value(primitive)
                if kind=='f64' and not math.isfinite(number.to_float()): return DynamicValue(Type('jsnull'),None)
                key=DynamicValue(Type('text'),Text.from_string('toISOString'))
                target=self.js_object_get_property_receiver(obj,key,this)
                if self._js_value(target)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
                return self.js_call(target,this,[])
            local_getters=('getFullYear','getMonth','getDate','getDay','getHours','getMinutes','getSeconds','getMilliseconds','getYear','getTimezoneOffset')
            local_setters={'setYear':'setUTCFullYear','setFullYear':'setUTCFullYear','setMonth':'setUTCMonth','setDate':'setUTCDate','setHours':'setUTCHours','setMinutes':'setUTCMinutes','setSeconds':'setUTCSeconds','setMilliseconds':'setUTCMilliseconds'}
            supported=('toString','toDateString','toTimeString','toUTCString','toISOString','getTime','valueOf','getUTCFullYear','getUTCMonth','getUTCDate','getUTCDay','getUTCHours','getUTCMinutes','getUTCSeconds','getUTCMilliseconds')
            if method not in supported and method not in UTC_SETTERS and method not in local_getters and method not in local_setters: fail('UNSUPPORTED_FEATURE','JavaScript Date method')
            if receiver_kind!='jsobject': raise VMThrow('javascript.TypeError')
            obj=self._js_object(receiver_value)
            if 'date_time' not in obj: raise VMThrow('javascript.TypeError')
            timestamp=obj['date_time'];method=name.split('.',2)[2]
            if method in UTC_SETTERS:
                numbers=[self.js_to_number(value).to_float() for value in args[:UTC_SETTERS[method]]]
                result=utc_set_timestamp(timestamp,method,numbers,self._js_date_utc_fields);obj['date_time']=result
                return DynamicValue(Type('f64'),Float64(0x7ff8000000000000) if result is None else Float64.from_float(float(result)))
            if method in local_setters:
                count=1 if method=='setYear' else UTC_SETTERS[local_setters[method]]
                numeric=[self.js_to_number(value).to_float() for value in args[:count]]
                if method=='setYear' and numeric and math.isfinite(numeric[0]) and 0<=math.trunc(numeric[0])<=99:
                    numeric[0]=float(math.trunc(numeric[0])+1900)
                if not numeric or any(not math.isfinite(value) for value in numeric) or timestamp is None and method not in ('setFullYear','setYear'):
                    result=None
                else:
                    if self._js_timezone_to_local_adapter is None or self._js_timezone_adapter is None: fail('UNSUPPORTED_FEATURE','Date local setter requires authorized timezone adapters')
                    local=0 if timestamp is None else self._js_timezone_to_local_adapter(timestamp)
                    civil=utc_set_timestamp(local,local_setters[method],numeric,self._js_date_utc_fields,clip=False)
                    if civil is None: result=None
                    elif not -(1<<63)<=civil<(1<<63): fail('UNSUPPORTED_FEATURE','Date local setter outside adapter range')
                    else:
                        value=self._js_timezone_adapter(civil)
                        result=value if abs(value)<=8640000000000000 else None
                obj['date_time']=result
                return DynamicValue(Type('f64'),Float64(0x7ff8000000000000) if result is None else Float64.from_float(float(result)))
            if method in local_getters:
                if timestamp is None: return DynamicValue(Type('f64'),Float64(0x7ff8000000000000))
                if self._js_timezone_to_local_adapter is None: fail('UNSUPPORTED_FEATURE','Date local getter requires an authorized UTC-to-local adapter')
                local=self._js_timezone_to_local_adapter(timestamp)
                if method=='getTimezoneOffset': return DynamicValue(Type('f64'),Float64.from_float((timestamp-local)/60000.0))
                offsets={'getFullYear':0,'getMonth':1,'getDate':2,'getDay':3,'getHours':4,'getMinutes':5,'getSeconds':6,'getMilliseconds':7,'getYear':0}
                result=self._js_date_utc_fields(local)[offsets[method]]
                if method=='getMonth': result-=1
                elif method=='getYear': result-=1900
                return DynamicValue(Type('i32'),result)
            if method in ('toString','toDateString','toTimeString','toUTCString') and timestamp is None: return DynamicValue(Type('text'),Text.from_string('Invalid Date'))
            if method in ('toString','toDateString','toTimeString'):
                if method in ('toString','toTimeString') and self._js_standalone_timezone_requires_name and self._js_timezone_name_adapter is None: fail('UNSUPPORTED_FEATURE','Date local formatting requires an authorized timezone name')
                if self._js_timezone_to_local_adapter is None: fail('UNSUPPORTED_FEATURE','Date local formatting requires an authorized UTC-to-local adapter')
                local=self._js_timezone_to_local_adapter(timestamp)
                year,month,day,weekday,hour,minute,second,_=self._js_date_utc_fields(local)
                y=('-' if year<0 else '')+str(abs(year)).rjust(4,'0')
                date=f"{('Sun','Mon','Tue','Wed','Thu','Fri','Sat')[weekday]} {('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')[month-1]} {day:02d} {y}"
                if method=='toDateString': return DynamicValue(Type('text'),Text.from_string(date))
                offset=local-timestamp
                if abs(offset)>=86400000: fail('UNSUPPORTED_FEATURE','Date timezone offset outside supported range')
                hh,mm=divmod(abs(offset)//60000,60)
                clock=f"{hour:02d}:{minute:02d}:{second:02d} GMT{'+' if offset>=0 else '-'}{hh:02d}{mm:02d}"
                result=Text.from_string(clock if method=='toTimeString' else date+' '+clock)
                if self._js_timezone_name_adapter is not None:
                    name=self._js_timezone_name_adapter(timestamp)
                    if name.units: result=result.concat(Text.from_string(' (')).concat(name).concat(Text.from_string(')'))
                return DynamicValue(Type('text'),result)
            if method=='toUTCString':
                year,month,day,weekday,hour,minute,second,_=self._js_date_utc_fields(timestamp)
                y=('-' if year<0 else '')+str(abs(year)).rjust(4,'0')
                return DynamicValue(Type('text'),Text.from_string(f"{('Sun','Mon','Tue','Wed','Thu','Fri','Sat')[weekday]}, {day:02d} {('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')[month-1]} {y} {hour:02d}:{minute:02d}:{second:02d} GMT"))
            if method=='toISOString':
                if timestamp is None: raise VMThrow('javascript.RangeError')
                year,month,day,_,hour,minute,second,millisecond=self._js_date_utc_fields(timestamp)
                y=f'{year:04d}' if 0<=year<=9999 else ('+' if year>=0 else '-')+f'{abs(year):06d}'
                return DynamicValue(Type('text'),Text.from_string(f'{y}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}.{millisecond:03d}Z'))
            if method in ('getTime','valueOf'): return DynamicValue(Type('f64'),Float64(0x7ff8000000000000) if timestamp is None else Float64.from_float(float(timestamp)))
            offsets={'getUTCFullYear':0,'getUTCMonth':1,'getUTCDate':2,'getUTCDay':3,'getUTCHours':4,'getUTCMinutes':5,'getUTCSeconds':6,'getUTCMilliseconds':7}
            if method not in offsets: fail('UNSUPPORTED_FEATURE','JavaScript Date method')
            if timestamp is None: return DynamicValue(Type('f64'),Float64(0x7ff8000000000000))
            result=self._js_date_utc_fields(timestamp)[offsets[method]]
            return DynamicValue(Type('i32'),result-1 if method=='getUTCMonth' else result)

        if name in ('Array.prototype.flat','Array.prototype.flatMap','Array.prototype.fill','Array.prototype.copyWithin','Array.prototype.toReversed','Array.prototype.with'):
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text:DynamicValue(Type('text'),Text.from_string(text));undefined=DynamicValue(Type('jsundefined'),None)
            length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),this))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
            mode=name.rsplit('.',1)[1]
            def integer(value):
                number=self.js_to_number(value).to_float()
                return 0 if math.isnan(number) or number==0 else number if math.isinf(number) else math.trunc(number)
            def clamp(value):
                n=integer(value);return max(length+n,0) if n<0 else min(n,length)
            def get(index): return self.js_object_get_property_receiver(ref,key(str(index)),this)
            def set_index(index,value):
                if not self.js_object_set_property_receiver(ref,key(str(index)),value,this): raise VMThrow('javascript.TypeError')
            def delete(index):
                if not self.js_object_delete_property(ref,key(str(index))): raise VMThrow('javascript.TypeError')
            if mode=='fill':
                value=args[0] if args else undefined;start=clamp(args[1] if len(args)>1 else undefined);end=length if len(args)<3 or self._js_value(args[2])[0]=='jsundefined' else clamp(args[2])
                for index in range(start,end): set_index(index,value)
                return this
            if mode=='copyWithin':
                target=clamp(args[0] if args else undefined);start=clamp(args[1] if len(args)>1 else undefined);end=length if len(args)<3 or self._js_value(args[2])[0]=='jsundefined' else clamp(args[2]);count=min(max(end-start,0),length-target)
                direction=-1 if start<target<start+count else 1
                if direction<0: start+=count-1;target+=count-1
                for _ in range(count):
                    if self.js_object_has_property(ref,key(str(start))): set_index(target,get(start))
                    else: delete(target)
                    start+=direction;target+=direction
                return this
            if mode in ('toReversed','with'):
                if mode=='with':
                    relative=integer(args[0] if args else undefined);actual=relative if relative>=0 else length+relative
                    if actual<0 or actual>=length: raise VMThrow('javascript.RangeError')
                out=self.js_array_new();self.js_array_define_data_descriptor(out,Text.from_string('length'),self._js_array_number(length),True,False,False)
                for index in range(length):
                    value=(args[1] if len(args)>1 else undefined) if mode=='with' and index==actual else get(length-index-1 if mode=='toReversed' else index)
                    self.js_object_define_data(out,Text.from_string(str(index)),value)
                return DynamicValue(Type('jsobject'),out)
            mapper=None;this_arg=undefined;depth=1
            if mode=='flatMap':
                mapper=args[0] if args else undefined
                if self._js_value(mapper)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
                this_arg=args[1] if len(args)>1 else undefined
            elif args and self._js_value(args[0])[0]!='jsundefined': depth=max(0,integer(args[0]))
            target=self.js_array_species_create(this,0);target_ref=self.js_property_base(target);position=0;steps=0
            def flatten(source,source_value,source_length,remaining,nesting,apply_mapper):
                nonlocal position,steps
                if nesting>128: fail('RESOURCE_LIMIT','JavaScript flatten depth')
                for index in range(source_length):
                    steps+=1
                    if steps>1000000: fail('RESOURCE_LIMIT','JavaScript flatten traversal')
                    item_key=key(str(index))
                    if not self.js_object_has_property(source,item_key): continue
                    value=self.js_object_get_property_receiver(source,item_key,source_value)
                    if apply_mapper: value=self.js_call(mapper,this_arg,[value,self._js_array_number(index),this])
                    value_kind,value_ref=self._js_value(value)
                    if remaining>0 and value_kind=='jsobject' and self._js_object(value_ref).get('array_exotic'):
                        inner_length=self._js_argument_length(self.js_object_get_property_receiver(value_ref,key('length'),value))
                        if inner_length>1000000: fail('RESOURCE_LIMIT','JavaScript flatten length')
                        flatten(value_ref,value,inner_length,remaining-1,nesting+1,False)
                    else:
                        if position>=1000000: fail('RESOURCE_LIMIT','JavaScript flatten output')
                        self.js_object_update_property_data_descriptor(target_ref,key(str(position)),value,True,True,True,True);position+=1
            flatten(ref,this,length,depth,0,mode=='flatMap')
            return target
        if name in ('Array.prototype.splice','Array.prototype.toSpliced','Array.prototype.sort','Array.prototype.toSorted'):
            mode=name.rsplit('.',1)[1];undefined=DynamicValue(Type('jsundefined'),None)
            if mode in ('sort','toSorted'):
                comparator=args[0] if args else undefined;comparator_kind,_=self._js_value(comparator)
                if comparator_kind not in ('jsundefined','jsfunction'): raise VMThrow('javascript.TypeError')
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
            length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),this))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
            def get(index): return self.js_object_get_property_receiver(ref,key(str(index)),this)
            def has(index): return self.js_object_has_property(ref,key(str(index)))
            def set_index(index,value):
                if not self.js_object_set_property_receiver(ref,key(str(index)),value,this): raise VMThrow('javascript.TypeError')
            def delete(index):
                if not self.js_object_delete_property(ref,key(str(index))): raise VMThrow('javascript.TypeError')
            if mode in ('sort','toSorted'):
                from functools import cmp_to_key
                out=None
                if mode=='toSorted':
                    out=self.js_array_new();self.js_array_define_data_descriptor(out,Text.from_string('length'),self._js_array_number(length),True,False,False)
                values=[get(index) for index in range(length) if mode=='toSorted' or has(index)]
                def compare(left,right):
                    lk=self._js_value(left)[0];rk=self._js_value(right)[0]
                    if lk=='jsundefined' or rk=='jsundefined': return 0 if lk==rk else 1 if lk=='jsundefined' else -1
                    if comparator_kind=='jsfunction':
                        result=self.js_to_number(self.js_call(comparator,undefined,[left,right])).to_float()
                        return 0 if math.isnan(result) or result==0 else -1 if result<0 else 1
                    a=self.js_primitive_to_string(self.js_to_primitive(left,'string')).units
                    b=self.js_primitive_to_string(self.js_to_primitive(right,'string')).units
                    return -1 if a<b else 1 if a>b else 0
                values.sort(key=cmp_to_key(compare))
                if mode=='toSorted':
                    for index,value in enumerate(values): self.js_object_define_data(out,Text.from_string(str(index)),value)
                    return DynamicValue(Type('jsobject'),out)
                for index,value in enumerate(values): set_index(index,value)
                for index in range(len(values),length): delete(index)
                return this
            def integer(value):
                number=self.js_to_number(value).to_float()
                return 0 if math.isnan(number) or number==0 else number if math.isinf(number) else math.trunc(number)
            start=integer(args[0] if args else undefined);start=max(length+start,0) if start<0 else min(start,length)
            removed=0 if not args else length-start if len(args)==1 else max(0,min(integer(args[1]),length-start))
            insert=args[2:] if len(args)>2 else [];insert_count=len(insert);new_length=length-removed+insert_count
            if new_length>1000000: fail('RESOURCE_LIMIT','JavaScript array splice length')
            if mode=='toSpliced':
                out=self.js_array_new();write=0
                for index in range(start): self.js_object_define_data(out,Text.from_string(str(write)),get(index));write+=1
                for value in insert: self.js_object_define_data(out,Text.from_string(str(write)),value);write+=1
                for index in range(start+removed,length): self.js_object_define_data(out,Text.from_string(str(write)),get(index));write+=1
                return DynamicValue(Type('jsobject'),out)
            out=self.js_array_species_create(this,removed);out_ref=self.js_property_base(out)
            for index in range(removed):
                at=start+index
                if has(at): self.js_object_update_property_data_descriptor(out_ref,key(str(index)),get(at),True,True,True,True)
            if not self.js_object_set_property_receiver(out_ref,key('length'),self._js_array_number(removed),out): raise VMThrow('javascript.TypeError')
            if insert_count<removed:
                for index in range(start,length-removed):
                    source=index+removed;target=index+insert_count
                    if has(source): set_index(target,get(source))
                    else: delete(target)
                for index in range(length,new_length,-1): delete(index-1)
            elif insert_count>removed:
                for index in range(length-removed,start,-1):
                    source=index+removed-1;target=index+insert_count-1
                    if has(source): set_index(target,get(source))
                    else: delete(target)
            for index,value in enumerate(insert): set_index(start+index,value)
            if not self.js_object_set_property_receiver(ref,key('length'),self._js_array_number(new_length),this): raise VMThrow('javascript.TypeError')
            return out
        if name in ('Array.prototype.every','Array.prototype.some','Array.prototype.find','Array.prototype.findIndex','Array.prototype.findLast','Array.prototype.findLastIndex','Array.prototype.reverse'):
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
            length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),this))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
            mode=name.rsplit('.',1)[1];undefined=DynamicValue(Type('jsundefined'),None)
            if mode=='reverse':
                for lower in range(length//2):
                    upper=length-lower-1;lower_key=key(str(lower));upper_key=key(str(upper))
                    lower_has=self.js_object_has_property(ref,lower_key)
                    lower_value=self.js_object_get_property_receiver(ref,lower_key,this) if lower_has else undefined
                    upper_has=self.js_object_has_property(ref,upper_key)
                    upper_value=self.js_object_get_property_receiver(ref,upper_key,this) if upper_has else undefined
                    if lower_has and upper_has:
                        if not self.js_object_set_property_receiver(ref,lower_key,upper_value,this): raise VMThrow('javascript.TypeError')
                        if not self.js_object_set_property_receiver(ref,upper_key,lower_value,this): raise VMThrow('javascript.TypeError')
                    elif not lower_has and upper_has:
                        if not self.js_object_set_property_receiver(ref,lower_key,upper_value,this): raise VMThrow('javascript.TypeError')
                        if not self.js_object_delete_property(ref,upper_key): raise VMThrow('javascript.TypeError')
                    elif lower_has and not upper_has:
                        if not self.js_object_delete_property(ref,lower_key): raise VMThrow('javascript.TypeError')
                        if not self.js_object_set_property_receiver(ref,upper_key,lower_value,this): raise VMThrow('javascript.TypeError')
                return this
            callback=args[0] if args else undefined
            if self._js_value(callback)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
            this_arg=args[1] if len(args)>1 else undefined;backward=mode in ('findLast','findLastIndex');index=length-1 if backward else 0
            while 0<=index<length:
                index_key=key(str(index))
                if mode not in ('every','some') or self.js_object_has_property(ref,index_key):
                    value=self.js_object_get_property_receiver(ref,index_key,this)
                    matched=self.js_truthy(self.js_call(callback,this_arg,[value,self._js_array_number(index),this]))
                    if mode=='every' and not matched: return DynamicValue(Type('bool'),False)
                    if mode=='some' and matched: return DynamicValue(Type('bool'),True)
                    if mode in ('find','findLast') and matched: return value
                    if mode in ('findIndex','findLastIndex') and matched: return self._js_array_number(index)
                index+=-1 if backward else 1
            if mode in ('every','some'): return DynamicValue(Type('bool'),mode=='every')
            if mode in ('findIndex','findLastIndex'): return DynamicValue(Type('i32'),-1)
            return undefined
        if name in ('Array.prototype.map','Array.prototype.filter','Array.prototype.forEach','Array.prototype.reduce','Array.prototype.reduceRight'):
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
            length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),this))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
            undefined=DynamicValue(Type('jsundefined'),None);callback=args[0] if args else undefined
            if self._js_value(callback)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
            mode=name.rsplit('.',1)[1];result=self.js_array_species_create(this,length if mode=='map' else 0) if mode in ('map','filter') else None
            receiver_arg=args[1] if len(args)>1 and mode not in ('reduce','reduceRight') else undefined
            accumulator=args[1] if mode in ('reduce','reduceRight') and len(args)>1 else None;index=length-1 if mode=='reduceRight' else 0;out_index=0
            while 0<=index<length:
                item_key=key(str(index))
                if self.js_object_has_property(ref,item_key):
                    value=self.js_object_get_property_receiver(ref,item_key,this)
                    if mode in ('reduce','reduceRight'):
                        if accumulator is None: accumulator=value
                        else: accumulator=self.js_call(callback,undefined,[accumulator,value,self._js_array_number(index),this])
                    else:
                        mapped=self.js_call(callback,receiver_arg,[value,self._js_array_number(index),this])
                        if mode=='map' or mode=='filter' and self.js_truthy(mapped):
                            at=index if mode=='map' else out_index
                            self.js_object_update_property_data_descriptor(self.js_property_base(result),key(str(at)),mapped if mode=='map' else value,True,True,True,True)
                            if mode=='filter': out_index+=1
                index+=-1 if mode=='reduceRight' else 1
            if mode in ('reduce','reduceRight'):
                if accumulator is None: raise VMThrow('javascript.TypeError')
                return accumulator
            return result if mode in ('map','filter') else undefined
        if name in ('Array.prototype.slice','Array.prototype.concat'):
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
            undefined=DynamicValue(Type('jsundefined'),None)
            def create(length): return self.js_array_species_create(this,length)
            def put(out,index,value):
                self.js_object_update_property_data_descriptor(self.js_property_base(out),key(str(index)),value,True,True,True,True)
            def finish(out,length):
                if not self.js_object_set_property_receiver(self.js_property_base(out),key('length'),self._js_array_number(length),out): raise VMThrow('javascript.TypeError')
                return out
            if name=='Array.prototype.slice':
                length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),this))
                if length>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
                def clamp(value):
                    n=self.js_to_number(value).to_float()
                    n=0 if math.isnan(n) or n==0 else n if math.isinf(n) else math.trunc(n)
                    return max(length+n,0) if n<0 else min(n,length)
                start=clamp(args[0] if args else undefined);end=length if len(args)<2 or self._js_value(args[1])[0]=='jsundefined' else clamp(args[1])
                count=max(end-start,0);out=create(count);index=0
                while start<end:
                    k=key(str(start))
                    if self.js_object_has_property(ref,k): put(out,index,self.js_object_get_property_receiver(ref,k,this))
                    start+=1;index+=1
                return finish(out,count)
            out=create(0);index=0
            for element in [this]+args:
                kind,raw=self._js_value(element);spread=False
                if kind in ('jsobject','jsfunction'):
                    element_ref=self.js_property_base(element)
                    marker=self.js_object_get_property_receiver(element_ref,self.js_symbol_well_known('isConcatSpreadable'),element)
                    marker_kind,_=self._js_value(marker)
                    spread=self.js_truthy(marker) if marker_kind!='jsundefined' else kind=='jsobject' and bool(self._js_object(raw).get('array_exotic'))
                if spread:
                    length=self._js_argument_length(self.js_object_get_property_receiver(element_ref,key('length'),element))
                    if length>1000000 or index+length>1000000: fail('RESOURCE_LIMIT','JavaScript array concat length')
                    for at in range(length):
                        k=key(str(at))
                        if self.js_object_has_property(element_ref,k): put(out,index,self.js_object_get_property_receiver(element_ref,k,element))
                        index+=1
                else:
                    if index>=1000000: fail('RESOURCE_LIMIT','JavaScript array concat length')
                    put(out,index,element);index+=1
            return finish(out,index)
        if name=='Array.prototype.join':
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
            length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),this))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
            separator=args[0] if args else DynamicValue(Type('jsundefined'),None)
            separator_units=Text.from_string(',').units if self._js_value(separator)[0]=='jsundefined' else self.js_primitive_to_string(self.js_to_primitive(separator,'string')).units
            result=[]
            for index in range(length):
                if index:
                    if len(result)+len(separator_units)>1000000: fail('RESOURCE_LIMIT','JavaScript array join text')
                    result.extend(separator_units)
                value=self.js_object_get_property_receiver(ref,key(str(index)),this)
                kind,_=self._js_value(value)
                if kind not in ('jsnull','jsundefined'):
                    units=self.js_primitive_to_string(self.js_to_primitive(value,'string')).units
                    if len(result)+len(units)>1000000: fail('RESOURCE_LIMIT','JavaScript array join text')
                    result.extend(units)
            return DynamicValue(Type('text'),Text(tuple(result)))
        if name in ('Array.prototype.indexOf','Array.prototype.lastIndexOf'):
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
            length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),this))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
            if length==0: return DynamicValue(Type('i32'),-1)
            reverse=name=='Array.prototype.lastIndexOf'
            if len(args)>1:
                number=self.js_to_number(args[1]).to_float()
                index=0 if math.isnan(number) or number==0 else number if math.isinf(number) else math.trunc(number)
            else: index=length-1 if reverse else 0
            index=(min(index,length-1) if index>=0 else length+index) if reverse else (max(length+index,0) if index<0 else index)
            needle=args[0] if args else DynamicValue(Type('jsundefined'),None)
            while 0<=index<length:
                item_key=key(str(index))
                if self.js_object_has_property(ref,item_key) and self.js_strict_equal(self.js_object_get_property_receiver(ref,item_key,this),needle): return DynamicValue(Type('i32'),index)
                index+=-1 if reverse else 1
            return DynamicValue(Type('i32'),-1)
        if name in ('Array.prototype.at','Array.prototype.includes'):
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
            length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),this))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
            if name=='Array.prototype.includes' and length==0: return DynamicValue(Type('bool'),False)
            undefined=DynamicValue(Type('jsundefined'),None);index_arg=(args[0] if args else undefined) if name=='Array.prototype.at' else (args[1] if len(args)>1 else undefined)
            number=self.js_to_number(index_arg).to_float()
            index=0 if math.isnan(number) or number==0 else number if math.isinf(number) else math.trunc(number)
            if name=='Array.prototype.at':
                index=index if index>=0 else length+index
                if index<0 or index>=length: return undefined
                return self.js_object_get_property_receiver(ref,key(str(index)),this)
            if index==float('inf'): return DynamicValue(Type('bool'),False)
            index=max(length+index,0) if index<0 else index
            needle=args[0] if args else undefined;needle_kind,needle_raw=self._js_value(needle)
            while index<length:
                value=self.js_object_get_property_receiver(ref,key(str(index)),this);kind,raw=self._js_value(value)
                both_nan=kind=='f64' and needle_kind=='f64' and math.isnan(raw.to_float()) and math.isnan(needle_raw.to_float())
                if both_nan or self.js_strict_equal(value,needle): return DynamicValue(Type('bool'),True)
                index+=1
            return DynamicValue(Type('bool'),False)
        if name in ('Array.prototype.push','Array.prototype.pop'):
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(receiver) if receiver_kind=='jsfunction' else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver)
            this=receiver if receiver_kind in ('jsfunction','jsobject') else DynamicValue(Type('jsobject'),ref)
            key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
            length_key=key('length');length=self._js_argument_length(self.js_object_get_property_receiver(ref,length_key,this))
            if length>1000000 or name=='Array.prototype.push' and length+len(args)>1000000: fail('RESOURCE_LIMIT','JavaScript array method length')
            if name=='Array.prototype.push':
                for index,value in enumerate(args):
                    if not self.js_object_set_property_receiver(ref,key(str(length+index)),value,this): raise VMThrow('javascript.TypeError')
                result=length+len(args)
                if not self.js_object_set_property_receiver(ref,length_key,self._js_array_number(result),this): raise VMThrow('javascript.TypeError')
                return self._js_array_number(result)
            if length==0:
                if not self.js_object_set_property_receiver(ref,length_key,self._js_array_number(0),this): raise VMThrow('javascript.TypeError')
                return DynamicValue(Type('jsundefined'),None)
            last=key(str(length-1));value=self.js_object_get_property_receiver(ref,last,this)
            if not self.js_object_delete_property(ref,last): raise VMThrow('javascript.TypeError')
            if not self.js_object_set_property_receiver(ref,length_key,self._js_array_number(length-1),this): raise VMThrow('javascript.TypeError')
            return value
        if name in ('Array.prototype.values','Array.prototype.keys','Array.prototype.entries'): return self.js_array_iterator_new(receiver,name.rsplit('.',1)[1])
        if name=='ArrayIterator.prototype.next': return self.js_array_iterator_next(receiver)
        if name=='String.prototype.iterator': return self.js_string_iterator_new(receiver)
        if name=='StringIterator.prototype.next': return self.js_string_iterator_next(receiver)
        if name=='Iterator.prototype.iterator': return receiver
        if name=='Function.prototype.bind':
            return self.js_function_bind(receiver,args[0] if args else DynamicValue(Type('jsundefined'),None),args[1:])
        if name in ('Function.prototype.call','Function.prototype.apply'):
            undefined=DynamicValue(Type('jsundefined'),None)
            if self._js_value(receiver)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
            this_arg=args[0] if args else undefined
            if name.endswith('.call'): return self.js_call(receiver,this_arg,args[1:])
            arguments=args[1] if len(args)>1 else undefined
            if self._js_value(arguments)[0] in ('jsnull','jsundefined'): return self.js_call(receiver,this_arg,[])
            return self.js_call_builtin(self.js_intrinsic_callable('Reflect.apply'),undefined,[receiver,this_arg,arguments])

        if name in ('global.Reflect.apply','global.Reflect.construct'):
            undefined=DynamicValue(Type('jsundefined'),None)
            target=args[0] if args else undefined
            if self._js_value(target)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
            constructing=name=='global.Reflect.construct'
            if constructing:
                self._js_require_constructor(target)
                new_target=args[2] if len(args)>2 else target
                self._js_require_constructor(new_target)
                arguments=args[1] if len(args)>1 else undefined
            else:
                receiver=args[1] if len(args)>1 else undefined
                arguments=args[2] if len(args)>2 else undefined
            kind,ref=self._js_value(arguments)
            function_list=kind=='jsfunction'
            if function_list: ref=self._js_function_own_backing(arguments)
            elif kind!='jsobject': raise VMThrow('javascript.TypeError')
            def get_argument_property(name):
                text=Text.from_string(name)
                if not function_list: return self.js_object_get(ref,text)
                key=DynamicValue(Type('text'),text)
                return self.js_object_get_property_receiver(ref,key,arguments)
            count=self._js_argument_length(get_argument_property('length'))
            if count>1000000: fail('RESOURCE_LIMIT','JavaScript argument-list length')
            values=[get_argument_property(str(i)) for i in range(count)]
            return self.js_construct(target,values,new_target) if constructing else self.js_call(target,receiver,values)
        if name=='global.Object.defineProperty':
            undefined=DynamicValue(Type('jsundefined'),None)
            result=self.js_call_builtin(self.js_intrinsic_callable('Reflect.defineProperty'),undefined,args)
            if result.value is not True: raise VMThrow('javascript.TypeError')
            return args[0]
        if name=='global.Object.getOwnPropertyDescriptor':
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined;kind,_=self._js_value(target)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            if kind not in ('jsobject','jsfunction'):
                target=DynamicValue(Type('jsobject'),self.js_to_object(target));args=[target]+args[1:]
            return self.js_call_builtin(self.js_intrinsic_callable('Reflect.getOwnPropertyDescriptor'),undefined,args)
        if name=='global.Object.hasOwn':
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined;kind,raw=self._js_value(target)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(target) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(target)
            key=self.js_to_property_key_value(args[1] if len(args)>1 else undefined)
            return DynamicValue(Type('bool'),self.js_object_has_property(ref,key,own=True))
        if name=='global.Object.is':
            undefined=DynamicValue(Type('jsundefined'),None)
            return DynamicValue(Type('bool'),self._js_same_value(args[0] if args else undefined,args[1] if len(args)>1 else undefined))
        if name=='global.Object.groupBy':
            undefined=DynamicValue(Type('jsundefined'),None);iterable=args[0] if args else undefined;callback=args[1] if len(args)>1 else undefined
            if self._js_value(iterable)[0] in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            if self._js_value(callback)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
            kind,raw=self._js_value(iterable)
            source=self._js_function_own_backing(iterable) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(iterable)
            method=self.js_object_get_property_receiver(source,self.js_symbol_iterator(),iterable)
            iterator_value=self.js_call(method,iterable,[])
            if self._js_value(iterator_value)[0]=='jsfunction': fail('UNSUPPORTED_FEATURE','function-valued JavaScript iterator object')
            iterator=self.js_iterator_from_object(self.js_require_object(iterator_value));groups={};index=0
            result=self.js_object_new()
            while True:
                item=self.js_iterator_next(iterator)
                if self.js_iterator_done(iterator): break
                try:
                    if index>=1000000: fail('RESOURCE_LIMIT','JavaScript groupBy iteration limit')
                    raw_key=self.js_call(callback,undefined,[item,DynamicValue(Type('i32'),index)])
                    key=self.js_to_property_key_value(raw_key);key_kind,key_raw=self._js_property_key_value(key)
                    token=(key_kind,key_raw.units if key_kind=='text' else key_raw)
                    group=groups.get(token)
                    if group is None:
                        ref=self.js_array_new();group=[ref,0];groups[token]=group
                        self.js_object_update_property_data_descriptor(result,key,DynamicValue(Type('jsobject'),ref),True,True,True,True)
                    self.js_object_define_data(group[0],Text.from_string(str(group[1])),item);group[1]+=1;index+=1
                except VMThrow:
                    try: self.js_iterator_close(iterator)
                    except VMThrow: pass
                    raise
            return DynamicValue(Type('jsobject'),result)
        if name=='global.Object.fromEntries':
            undefined=DynamicValue(Type('jsundefined'),None);iterable=args[0] if args else undefined;kind,raw=self._js_value(iterable)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            source=self._js_function_own_backing(iterable) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(iterable)
            method=self.js_object_get_property_receiver(source,self.js_symbol_iterator(),iterable)
            iterator_value=self.js_call(method,iterable,[])
            if self._js_value(iterator_value)[0]=='jsfunction': fail('UNSUPPORTED_FEATURE','function-valued JavaScript iterator object')
            iterator=self.js_iterator_from_object(self.js_require_object(iterator_value))
            result=self.js_object_new();self.js_object_set_prototype(result,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            while True:
                item=self.js_iterator_next(iterator)
                if self.js_iterator_done(iterator): break
                try:
                    item_kind,item_raw=self._js_value(item)
                    if item_kind=='jsfunction': item_ref=self._js_function_own_backing(item)
                    elif item_kind=='jsobject': item_ref=item_raw
                    else: raise VMThrow('javascript.TypeError')
                    first=DynamicValue(Type('text'),Text.from_string('0'));second=DynamicValue(Type('text'),Text.from_string('1'))
                    raw_key=self.js_object_get_property_receiver(item_ref,first,item)
                    value=self.js_object_get_property_receiver(item_ref,second,item)
                    key=self.js_to_property_key_value(raw_key)
                    self.js_object_update_property_data_descriptor(result,key,value,True,True,True,True)
                except VMThrow:
                    try: self.js_iterator_close(iterator)
                    except VMThrow: pass
                    raise
            return DynamicValue(Type('jsobject'),result)
        if name in ('global.Object.freeze','global.Object.seal','global.Object.isFrozen','global.Object.isSealed'):
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined;kind,raw=self._js_value(target)
            checking=name in ('global.Object.isFrozen','global.Object.isSealed');frozen=name in ('global.Object.freeze','global.Object.isFrozen')
            if kind not in ('jsobject','jsfunction'): return DynamicValue(Type('bool'),True) if checking else target
            ref=self._js_function_own_backing(target) if kind=='jsfunction' else raw
            obj=self._js_object(ref)
            if checking:
                if obj['extensible']: return DynamicValue(Type('bool'),False)
            else: obj['extensible']=False
            keys=[]
            for iterator in (self.js_keys_iterator(ref,all_keys=True),self.js_symbol_keys_iterator(ref)):
                while True:
                    key=self.js_iterator_next(iterator)
                    if self.js_iterator_done(iterator): break
                    keys.append(key)
            for key in keys:
                descriptor=self.js_object_own_property_descriptor(ref,key)
                if self._js_value(descriptor)[0]=='jsundefined': continue
                dref=descriptor.value;configurable=self.js_truthy(self.js_object_get(dref,Text.from_string('configurable')))
                data=self.js_object_has(dref,Text.from_string('writable'),own=True)
                writable=data and self.js_truthy(self.js_object_get(dref,Text.from_string('writable')))
                if checking:
                    if configurable or frozen and writable: return DynamicValue(Type('bool'),False)
                elif frozen and data:
                    self.js_object_update_property_data_descriptor(ref,key,undefined,False,False,None,False)
                else:
                    self.js_object_update_generic_descriptor(ref,key,None,False)
            return DynamicValue(Type('bool'),True) if checking else target
        if name=='global.Object.getOwnPropertyDescriptors':
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined;kind,raw=self._js_value(target)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(target) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(target)
            keys=[]
            for iterator in (self.js_keys_iterator(ref,all_keys=True),self.js_symbol_keys_iterator(ref)):
                while True:
                    key=self.js_iterator_next(iterator)
                    if self.js_iterator_done(iterator): break
                    keys.append(key)
            result=self.js_object_new();self.js_object_set_prototype(result,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            for key in keys:
                descriptor=self.js_object_own_property_descriptor(ref,key)
                if self._js_value(descriptor)[0]=='jsundefined': continue
                self.js_object_update_property_data_descriptor(result,key,descriptor,True,True,True,True)
            return DynamicValue(Type('jsobject'),result)
        if name in ('global.Object.values','global.Object.entries','global.Object.getOwnPropertyNames','global.Object.getOwnPropertySymbols'):
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined;kind,raw=self._js_value(target)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(target) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(target)
            receiver=target if kind in ('jsobject','jsfunction') else DynamicValue(Type('jsobject'),ref)
            symbol=name.endswith('Symbols'); all_names=name.endswith('Names') or symbol
            iterator=self.js_symbol_keys_iterator(ref) if symbol else self.js_keys_iterator(ref,all_keys=True);keys=[]
            while True:
                key=self.js_iterator_next(iterator)
                if self.js_iterator_done(iterator): break
                keys.append(key)
            result=self.js_array_new();index=0
            for key in keys:
                if all_names: value=key
                else:
                    descriptor=self.js_object_own_property_descriptor(ref,key)
                    if self._js_value(descriptor)[0]=='jsundefined': continue
                    if not self.js_truthy(self.js_object_get(descriptor.value,Text.from_string('enumerable'))): continue
                    value=self.js_object_get_property_receiver(ref,key,receiver)
                    if name=='global.Object.entries':
                        pair=self.js_array_new();self.js_object_define_data(pair,Text.from_string('0'),key);self.js_object_define_data(pair,Text.from_string('1'),value)
                        value=DynamicValue(Type('jsobject'),pair)
                self.js_object_define_data(result,Text.from_string(str(index)),value);index+=1
            return DynamicValue(Type('jsobject'),result)
        if name=='global.Object.keys':
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined;kind,raw=self._js_value(target)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            ref=self._js_function_own_backing(target) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(target)
            iterator=self.js_keys_iterator(ref,all_keys=True);keys=[]
            while True:
                key=self.js_iterator_next(iterator)
                if self.js_iterator_done(iterator): break
                keys.append(key)
            result=self.js_array_new();index=0
            for key in keys:
                descriptor=self.js_object_own_property_descriptor(ref,key)
                if self._js_value(descriptor)[0]=='jsundefined': continue
                enumerable=self.js_object_get(descriptor.value,Text.from_string('enumerable'))
                if not self.js_truthy(enumerable): continue
                self.js_object_define_data(result,Text.from_string(str(index)),key);index+=1
            return DynamicValue(Type('jsobject'),result)
        if name=='global.Object.assign':
            undefined=DynamicValue(Type('jsundefined'),None)
            target=args[0] if args else undefined;kind,raw=self._js_value(target)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            target_ref=self._js_function_own_backing(target) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(target)
            target_receiver=target if kind in ('jsobject','jsfunction') else DynamicValue(Type('jsobject'),target_ref)
            for source in args[1:]:
                sk,sraw=self._js_value(source)
                if sk in ('jsnull','jsundefined'): continue
                source_ref=self._js_function_own_backing(source) if sk=='jsfunction' else sraw if sk=='jsobject' else self.js_to_object(source)
                source_receiver=source if sk in ('jsobject','jsfunction') else DynamicValue(Type('jsobject'),source_ref)
                keys=[]
                for iterator in (self.js_keys_iterator(source_ref,all_keys=True),self.js_symbol_keys_iterator(source_ref)):
                    while True:
                        key=self.js_iterator_next(iterator)
                        if self.js_iterator_done(iterator): break
                        keys.append(key)
                for key in keys:
                    descriptor=self.js_object_own_property_descriptor(source_ref,key)
                    if self._js_value(descriptor)[0]=='jsundefined': continue
                    enumerable=self.js_object_get(descriptor.value,Text.from_string('enumerable'))
                    if not self.js_truthy(enumerable): continue
                    value=self.js_object_get_property_receiver(source_ref,key,source_receiver)
                    if not self.js_object_set_property_receiver(target_ref,key,value,target_receiver): raise VMThrow('javascript.TypeError')
            return target_receiver
        if name in ('global.Object.create','global.Object.defineProperties'):
            undefined=DynamicValue(Type('jsundefined'),None)
            target=args[0] if args else undefined
            kind,raw=self._js_value(target)
            if name=='global.Object.create':
                if kind not in ('jsobject','jsfunction','jsnull'): raise VMThrow('javascript.TypeError')
                ref=self.js_object_new()
                self.js_object_set_prototype(ref,target)
                target=DynamicValue(Type('jsobject'),ref)
                if len(args)<2 or self._js_value(args[1])[0]=='jsundefined': return target
            else:
                if kind=='jsfunction': ref=self._js_function_own_backing(target)
                elif kind=='jsobject': ref=raw
                else: raise VMThrow('javascript.TypeError')
            props=args[1] if len(args)>1 else undefined
            pk,praw=self._js_value(props)
            if pk in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            props_ref=self._js_function_own_backing(props) if pk=='jsfunction' else praw if pk=='jsobject' else self.js_to_object(props)
            props_receiver=props if pk in ('jsobject','jsfunction') else DynamicValue(Type('jsobject'),props_ref)
            keys=[]
            for iterator in (self.js_keys_iterator(props_ref,all_keys=True),self.js_symbol_keys_iterator(props_ref)):
                while True:
                    item=self.js_iterator_next(iterator)
                    if self.js_iterator_done(iterator): break
                    keys.append(item)
            pending=[]
            for key in keys:
                descriptor=self.js_object_own_property_descriptor(props_ref,key)
                if self._js_value(descriptor)[0]=='jsundefined': continue
                enumerable=self.js_object_get(descriptor.value,Text.from_string('enumerable'))
                if not self.js_truthy(enumerable): continue
                value=self.js_object_get_property_receiver(props_ref,key,props_receiver)
                dk,draw=self._js_value(value)
                if dk=='jsfunction': draw=self._js_function_own_backing(value)
                elif dk!='jsobject': raise VMThrow('javascript.TypeError')
                pending.append((key,self.js_object_descriptor_fields(draw,receiver=value)))
            for key,fields in pending: self.js_object_apply_descriptor(ref,key,fields)
            return target
        if name=='global.Object.setPrototypeOf':
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined;prototype=args[1] if len(args)>1 else undefined;kind,_=self._js_value(target)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            if self._js_value(prototype)[0] not in ('jsobject','jsfunction','jsnull'): raise VMThrow('javascript.TypeError')
            if kind not in ('jsobject','jsfunction'): return target
            result=self.js_call_builtin(self.js_intrinsic_callable('Reflect.setPrototypeOf'),undefined,[target,prototype])
            if result.value is not True: raise VMThrow('javascript.TypeError')
            return target
        if name in ('global.Object.getPrototypeOf','global.Object.isExtensible','global.Object.preventExtensions'):
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined;kind,_=self._js_value(target)
            method=name.removeprefix('global.Object.')
            if kind not in ('jsobject','jsfunction'):
                if method=='isExtensible': return DynamicValue(Type('bool'),False)
                if method=='preventExtensions': return target
                if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
                target=DynamicValue(Type('jsobject'),self.js_to_object(target))
            result=self.js_call_builtin(self.js_intrinsic_callable('Reflect.'+method),undefined,[target])
            if method=='preventExtensions':
                if result.value is not True: raise VMThrow('javascript.TypeError')
                return target
            return result
        if name in ('global.Reflect.get','global.Reflect.set','global.Reflect.has','global.Reflect.deleteProperty','global.Reflect.getPrototypeOf','global.Reflect.setPrototypeOf','global.Reflect.defineProperty','global.Reflect.getOwnPropertyDescriptor','global.Reflect.isExtensible','global.Reflect.preventExtensions','global.Reflect.ownKeys'):
            undefined=DynamicValue(Type('jsundefined'),None);target=args[0] if args else undefined
            target_kind,target_ref=self._js_value(target)
            function_target=target_kind=='jsfunction'
            if function_target:
                target_ref=self._js_function_own_backing(target)
            elif target_kind!='jsobject': raise VMThrow('javascript.TypeError')
            if name=='global.Reflect.ownKeys':
                result=self.js_array_new();position=0
                for iterator in (self.js_keys_iterator(target_ref,all_keys=True),self.js_symbol_keys_iterator(target_ref)):
                    while True:
                        item=self.js_iterator_next(iterator)
                        if self.js_iterator_done(iterator): break
                        self.js_object_define_data(result,Text.from_string(str(position)),item);position+=1
                return DynamicValue(Type('jsobject'),result)
            if name=='global.Reflect.isExtensible': return DynamicValue(Type('bool'),self._js_object(target_ref)['extensible'])
            if name=='global.Reflect.preventExtensions':
                self._js_object(target_ref)['extensible']=False
                return DynamicValue(Type('bool'),True)
            if name=='global.Reflect.getPrototypeOf': return self.js_object_get_prototype(target_ref)
            if name=='global.Reflect.setPrototypeOf':
                prototype=args[1] if len(args)>1 else undefined;kind,_=self._js_value(prototype)
                if kind not in ('jsobject','jsfunction','jsnull'): raise VMThrow('javascript.TypeError')
                try: self.js_object_set_prototype(target_ref,prototype)
                except VMThrow as error:
                    if error.type_name!='javascript.TypeError': raise
                    return DynamicValue(Type('bool'),False)
                return DynamicValue(Type('bool'),True)
            key=self.js_to_property_key_value(args[1] if len(args)>1 else undefined)
            if name=='global.Reflect.getOwnPropertyDescriptor': return self.js_object_own_property_descriptor(target_ref,key)
            if name=='global.Reflect.defineProperty':
                descriptor=args[2] if len(args)>2 else undefined;kind,raw=self._js_value(descriptor)
                if kind=='jsfunction': raw=self._js_function_own_backing(descriptor)
                elif kind!='jsobject': raise VMThrow('javascript.TypeError')
                fields=self.js_object_descriptor_fields(raw,receiver=descriptor)
                try: self.js_object_apply_descriptor(target_ref,key,fields)
                except VMThrow as error:
                    if error.type_name!='javascript.TypeError': raise
                    return DynamicValue(Type('bool'),False)
                return DynamicValue(Type('bool'),True)
            if name=='global.Reflect.has': return DynamicValue(Type('bool'),self.js_object_has_property(target_ref,key))
            if name=='global.Reflect.deleteProperty': return DynamicValue(Type('bool'),self.js_object_delete_property(target_ref,key))
            if name=='global.Reflect.get':
                receiver=args[2] if len(args)>2 else target
                return self.js_object_get_property_receiver(target_ref,key,receiver)
            value=args[2] if len(args)>2 else undefined;receiver=args[3] if len(args)>3 else target
            return DynamicValue(Type('bool'),self.js_object_set_property_receiver(target_ref,key,value,receiver))
        if name.startswith('global.Reflect.'):
            fail('UNSUPPORTED_FEATURE','JavaScript Reflect intrinsic call')
        if name=='global.Date': fail('UNSUPPORTED_FEATURE','Date function requires authorized clock and local formatting')
        if name=='global.Date.now':
            if self._js_clock_adapter is None: fail('UNSUPPORTED_FEATURE','Date.now requires an authorized clock adapter')
            return DynamicValue(Type('f64'),Float64.from_float(float(self._js_clock_adapter())))
        if name=='global.Date.UTC':
            values=[self.js_to_number(value).to_float() for value in args[:7]]
            result=utc_components_timestamp(values)
            return DynamicValue(Type('f64'),Float64(0x7ff8000000000000) if result is None else Float64.from_float(float(result)))
        if name=='global.Date.parse':
            value=args[0] if args else DynamicValue(Type('jsundefined'),None)
            primitive=self.js_to_primitive(value,'string');text=self.js_primitive_to_string(primitive)
            return DynamicValue(Type('f64'),self.js_date_parse_extended(text))
        if name=='global.Symbol.for':
            arg=args[0] if args else DynamicValue(Type('jsundefined'),None)
            key=self.js_primitive_to_string(self.js_to_primitive(arg,'string'))
            return self.js_registered_symbol(key)
        if name=='global.Symbol.keyFor':
            arg=args[0] if args else DynamicValue(Type('jsundefined'),None)
            kind,symbol=self._js_value(arg)
            if kind!='jssymbol': raise VMThrow('javascript.TypeError')
            key=self._js_symbol_registry_reverse.get(symbol)
            return DynamicValue(Type('jsundefined'),None) if key is None else DynamicValue(Type('text'),key)
        if name=='global.Symbol':
            return self.js_symbol_new(args[0] if args else DynamicValue(Type('jsundefined'),None))
        if name=='global.Object':
            value=args[0] if args else DynamicValue(Type('jsundefined'),None)
            value_kind,_=self._js_value(value)
            if value_kind=='jsfunction': return value
            if value_kind in ('jsnull','jsundefined'):
                result=self.js_object_new();prototype=self.js_object_default_prototype()
                self.js_object_set_prototype(result,DynamicValue(Type('jsobject'),prototype))
            else: result=self.js_to_object(value)
            return DynamicValue(Type('jsobject'),result)
        if '#' in name:
            category,method=name.split('#',1)
            expected={'String':('text',),'Boolean':('bool',),'Number':('i32','f64'),'BigInt':('bigint',),'Symbol':('jssymbol',)}
            if category not in expected or method not in ('toString','valueOf','toPrimitive'): fail('UNSUPPORTED_FEATURE','JavaScript primitive builtin')
            if receiver_kind=='jsobject':
                obj=self._js_object(receiver_value)
                if obj.get('intrinsic')=='BigInt' and category=='BigInt': raise VMThrow('javascript.TypeError')
                if obj.get('intrinsic') is not None and not (category in ('String','Number','Boolean') and obj.get('intrinsic')==category and obj.get('boxed') is not None): fail('UNSUPPORTED_FEATURE','JavaScript intrinsic prototype receiver')
                receiver_value=obj.get('boxed')
                if receiver_value is None: raise VMThrow('javascript.TypeError')
                receiver_kind,raw=self._js_value(receiver_value)
            else: raw=receiver_value;receiver_value=receiver
            if receiver_kind not in expected[category]: raise VMThrow('javascript.TypeError')
            if method in ('valueOf','toPrimitive'): return receiver_value
            if category=='Symbol':
                description=self._js_symbols[raw.symbol_id];units=tuple(map(ord,'Symbol('))+(description.units if description is not None else ())+tuple(map(ord,')'))
                return DynamicValue(Type('text'),Text(units))
            if category in ('Number','BigInt'):
                radix=10
                if args and self._js_value(args[0])[0]!='jsundefined':
                    number=self.js_to_number(args[0]).to_float()
                    if not math.isfinite(number):
                        if math.isnan(number): number=0
                        else: raise VMThrow('javascript.RangeError')
                    radix=math.trunc(number)
                    if not 2<=radix<=36: raise VMThrow('javascript.RangeError')
                if radix==10:
                    result=js_number_to_string(raw) if receiver_kind=='f64' else str(raw)
                else:
                    number=raw.to_float() if receiver_kind=='f64' else raw
                    if isinstance(number,float) and not math.isfinite(number):
                        result=js_number_to_string(raw)
                    else:
                        if isinstance(number,float) and not number.is_integer(): fail('UNSUPPORTED_FEATURE','JavaScript fractional numeric toString radix')
                        number=int(number);negative=number<0;number=abs(number)
                        digits='0123456789abcdefghijklmnopqrstuvwxyz';parts=[]
                        while number:
                            number,remainder=divmod(number,radix);parts.append(digits[remainder])
                        result=('-' if negative else '')+(''.join(reversed(parts)) or '0')
                return DynamicValue(Type('text'),Text.from_string(result))
            if receiver_kind=='text': return receiver_value
            result=('true' if raw else 'false') if receiver_kind=='bool' else str(raw)
            return DynamicValue(Type('text'),Text.from_string(result))
        if name=='isPrototypeOf':
            arg_kind,arg_value=self._js_value(args[0] if args else DynamicValue(Type('jsundefined'),None))
            if arg_kind=='jsfunction': arg_value=self._js_function_own_backing(args[0])
            elif arg_kind!='jsobject': return DynamicValue(Type('bool'),False)
            if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            if receiver_kind=='jsfunction': receiver_value=self._js_function_own_backing(receiver)
            elif receiver_kind!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript primitive receiver boxing')
            cursor=self._js_object(arg_value)['prototype']
            while cursor is not None:
                if cursor==receiver_value: return DynamicValue(Type('bool'),True)
                cursor=self._js_object(cursor)['prototype']
            return DynamicValue(Type('bool'),False)
        if name=='toString':
            label={'jsnull':'Null','jsundefined':'Undefined','jsobject':'Object','jsfunction':'Function','bool':'Boolean','i32':'Number','f64':'Number','bigint':'BigInt','text':'String','jssymbol':'Symbol'}[receiver_kind]
            if receiver_kind not in ('jsnull','jsundefined'):
                objref=(self._js_function_own_backing(receiver) if receiver_kind=='jsfunction'
                        else receiver_value if receiver_kind=='jsobject' else self.js_to_object(receiver))
                obj=self._js_object(objref);boxed=obj.get('boxed')
                if 'date_time' in obj: label='Date'
                if obj.get('error_object'): label='Error'
                if obj.get('array_exotic'): label='Array'
                if obj.get('arguments_exotic'): label='Arguments'
                label=({'text':'String','bool':'Boolean','i32':'Number','f64':'Number','bigint':'BigInt','jssymbol':'Symbol'}.get(boxed.type.kind) if boxed is not None else None) or label
                tag=(self.js_object_get_property_receiver(objref,self.js_symbol_well_known('toStringTag'),receiver)
                     if receiver_kind=='jsfunction' else self.js_object_get_symbol(objref,self.js_symbol_well_known('toStringTag')))
                if tag.type.kind=='text':
                    return DynamicValue(Type('text'),Text(tuple(map(ord,'[object '))+tag.value.units+(93,)))
            return DynamicValue(Type('text'),Text.from_string('[object '+label+']'))
        if receiver_kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
        if receiver_kind!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript primitive receiver boxing')
        if name=='valueOf': return receiver
        if name in ('hasOwnProperty','propertyIsEnumerable'):
            key=self.js_to_property_key(args[0] if args else DynamicValue(Type('jsundefined'),None));obj=self._js_object(receiver_value)
            if obj.get('intrinsic') is not None: fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype descriptor')
            result=key.units in obj['properties'] and (name=='hasOwnProperty' or key.units not in obj['non_enumerable'])
            self._log(('js_property_has',receiver_value.object_id,key.units,True));return DynamicValue(Type('bool'),result)
        fail('UNSUPPORTED_FEATURE','JavaScript builtin function call')
    def js_standalone_realm(self):
        """Create an explicitly requested, heap-lifetime JavaScript global object."""
        if self._js_global_this is not None: fail('CONFLICT','JavaScript realm already configured')
        def ordinary():
            obj=self.js_object_new();self.js_object_set_prototype(obj,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            return DynamicValue(Type('jsobject'),obj)
        global_object=ordinary();ref=global_object.value
        self.js_object_define_data_descriptor(ref,Text.from_string('globalThis'),global_object,True,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('undefined'),DynamicValue(Type('jsundefined'),None),False,False,False)
        for name,bits in (('NaN',0x7ff8000000000000),('Infinity',0x7ff0000000000000)):
            self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('f64'),Float64(bits)),False,False,False)
        for name in ('Object','Symbol','Array','String','Number','Boolean','BigInt','RegExp','Promise','parseInt','parseFloat','Map','Set','Error','TypeError','RangeError','ReferenceError','SyntaxError','URIError','EvalError','AggregateError'):
            self.js_object_define_data_descriptor(ref,Text.from_string(name),self.js_intrinsic_callable(name),True,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('Date'),self.js_date_constructor(),True,False,True)
        json_object=ordinary()
        for name in ('parse','stringify'):
            self.js_object_define_data_descriptor(json_object.value,Text.from_string(name),self.js_intrinsic_callable('JSON.'+name),True,False,True)
        self.js_object_update_property_data_descriptor(json_object.value,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('JSON')),True,False,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('JSON'),json_object,True,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('Math'),self.js_math_object(),True,False,True)
        reflect=ordinary()
        for name in ('apply','construct','defineProperty','deleteProperty','get','getOwnPropertyDescriptor','getPrototypeOf','has','isExtensible','ownKeys','preventExtensions','set','setPrototypeOf'):
            self.js_object_define_data_descriptor(reflect.value,Text.from_string(name),self.js_intrinsic_callable('Reflect.'+name),True,False,True)
        self.js_object_update_property_data_descriptor(reflect.value,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('Reflect')),True,False,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('Reflect'),reflect,True,False,True)
        self.configure_js_global_this(global_object)
        self._js_standalone_timezone_requires_name=True
        return global_object.value

    def configure_js_global_this(self, value):
        """Install an explicitly host-provided global-this object once per heap.

        The host owns the realm contract and its properties. Lexical globals are
        separate and are never implicitly mirrored to this object.
        """
        self._check(Type('dynamic'),value)
        if value.type.kind!='jsobject': fail('INVALID_INPUT','JavaScript global this object')
        if self._js_global_this is not None: fail('CONFLICT','JavaScript global this already configured')
        self._js_global_this=value
    def js_global_this(self):
        if self._js_global_this is None: fail('UNSUPPORTED_FEATURE','sloppy global this requires an explicit realm')
        return self._js_global_this
    def js_error_prototype(self, name):
        """Lazily create this heap's bounded Error prototype chain."""
        if name not in ('Error','TypeError','RangeError','ReferenceError','SyntaxError','URIError','EvalError','AggregateError'):
            fail('UNSUPPORTED_FEATURE','JavaScript error type')
        if name in self._js_error_prototypes: return self._js_error_prototypes[name]
        parent=self.js_object_default_prototype() if name=='Error' else self.js_error_prototype('Error')
        proto=self.js_object_new()
        self.js_object_set_prototype(proto,DynamicValue(Type('jsobject'),parent))
        def define(key,value):
            self.js_object_define_data_descriptor(proto,Text.from_string(key),DynamicValue(Type('text',nullable=False),Text.from_string(value)),True,False,True)
        define('name',name)
        define('message','')
        if name=='Error':
            builtin=self._js_builtin_functions.get('Error.prototype.toString')
            if builtin is None:
                builtin=JSBuiltinPlaceholder('Error.prototype.toString',self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_define_data_descriptor(proto,Text.from_string('toString'),DynamicValue(Type('jsfunction'),builtin),True,False,True)
        self._js_error_prototypes[name]=proto
        constructor=self.js_error_constructor(name)
        self.js_object_define_data_descriptor(proto,Text.from_string('constructor'),constructor,True,False,True)
        return proto

    def js_error_constructor(self,name):
        if name not in ('Error','TypeError','RangeError','ReferenceError','SyntaxError','URIError','EvalError','AggregateError'): fail('UNSUPPORTED_FEATURE','JavaScript error type')
        prototype=self.js_error_prototype(name)
        function=self.js_intrinsic_callable(name);raw=function.value
        if raw in self._js_function_backings: return function
        parent=self.js_function_default_prototype() if name=='Error' else self.js_error_constructor('Error')
        backing=self.js_object_new();self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,parent)
        for key,value,writable,configurable in (('name',DynamicValue(Type('text'),Text.from_string(name)),False,True),('length',DynamicValue(Type('i32'),2 if name=='AggregateError' else 1),False,True),('prototype',DynamicValue(Type('jsobject'),prototype),False,False)):
            self.js_object_define_data_descriptor(backing,Text.from_string(key),value,writable,False,configurable)
        return function

    def js_error_construct(self,name,args,new_target):
        prototype=self._js_constructor_prototype(new_target,lambda:self.js_error_prototype(name))
        error=self.js_object_new();self._js_object(error)['error_object']=True
        self.js_object_set_prototype(error,DynamicValue(Type('jsobject'),prototype))
        aggregate=name=='AggregateError';message_index=1 if aggregate else 0;options_index=message_index+1
        if len(args)>message_index and self._js_value(args[message_index])[0]!='jsundefined':
            message=self.js_primitive_to_string(self.js_to_primitive(args[message_index],'string'))
            self.js_object_define_data_descriptor(error,Text.from_string('message'),DynamicValue(Type('text'),message),True,False,True)
        if len(args)>options_index:
            options=args[options_index];kind,raw=self._js_value(options)
            if kind in ('jsobject','jsfunction'):
                source=self._js_function_own_backing(options) if kind=='jsfunction' else raw
                key=DynamicValue(Type('text'),Text.from_string('cause'))
                if self.js_object_has_property(source,key):
                    cause=self.js_object_get_property_receiver(source,key,options)
                    self.js_object_define_data_descriptor(error,Text.from_string('cause'),cause,True,False,True)
        if aggregate:
            iterable=args[0] if args else DynamicValue(Type('jsundefined'),None)
            kind,raw=self._js_value(iterable)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            source=self._js_function_own_backing(iterable) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(iterable)
            method=self.js_object_get_property_receiver(source,self.js_symbol_iterator(),iterable)
            iterator_value=self.js_call(method,iterable,[])
            if self._js_value(iterator_value)[0]=='jsfunction': fail('UNSUPPORTED_FEATURE','function-valued JavaScript iterator object')
            iterator=self.js_iterator_from_object(self.js_require_object(iterator_value));values=[]
            while True:
                item=self.js_iterator_next(iterator)
                if self.js_iterator_done(iterator): break
                if len(values)>=1000000: fail('RESOURCE_LIMIT','AggregateError iterable limit')
                values.append(item)
            array=self.js_array_new()
            for index,item in enumerate(values): self.js_object_define_data(array,Text.from_string(str(index)),item)
            self.js_object_define_data_descriptor(error,Text.from_string('errors'),DynamicValue(Type('jsobject'),array),True,False,True)
        return DynamicValue(Type('jsobject'),error)

    def js_error_from_throw(self, thrown):
        """Convert supported typed JS errors to a new heap-owned value.

        Bare VM error names do not carry an implementation-specific message.
        Explicit ExceptionValue messages are retained as own properties.
        """
        name=thrown.type_name if isinstance(thrown,ExceptionValue) else thrown
        supported={'javascript.Error':'Error','javascript.TypeError':'TypeError',
                   'javascript.RangeError':'RangeError','javascript.ReferenceError':'ReferenceError',
                   'javascript.SyntaxError':'SyntaxError','javascript.URIError':'URIError','javascript.EvalError':'EvalError'}
        if not isinstance(name,str) or name not in supported: fail('UNSUPPORTED_FEATURE','JavaScript error type')
        prototype=self.js_error_prototype(supported[name]);error=self.js_object_new()
        self._js_object(error)['error_object']=True
        self.js_object_set_prototype(error,DynamicValue(Type('jsobject'),prototype))
        if isinstance(thrown,ExceptionValue):
            message=Text.from_string(thrown.message.to_string())
            self.js_object_define_data_descriptor(error,Text.from_string('message'),DynamicValue(Type('text',nullable=False),message),True,False,True)
        return DynamicValue(Type('jsobject'),error)

    def js_object_new(self):
        identifier=self._js_allocate_id();self._log(('js_object_new',identifier));self._js_objects[identifier]={'properties':{},'symbol_properties':{},'symbol_order':[],'prototype':None,'non_enumerable':set(),'data_descriptors':{},'symbol_descriptors':{},'iterator_symbol':None,'extensible':True};return Ref(self._heap_id,identifier)
    def js_date_default_prototype(self):
        if self._js_date_prototype is None:
            ref=self.js_object_new();obj=self._js_object(ref);obj['date_time']=None
            self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            from .javascript_intrinsics_v02 import DATE_PROTOTYPE_OWN_STRING_ORDER
            for name in DATE_PROTOTYPE_OWN_STRING_ORDER:
                target='toUTCString' if name=='toGMTString' else name
                identity='global.Date' if name=='constructor' else 'Date.prototype.'+target
                builtin=self._js_builtin_functions.get(identity)
                if builtin is None:
                    builtin=JSBuiltinPlaceholder(identity,self._heap_id);self._js_builtin_functions[identity]=builtin
                self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('jsfunction'),builtin),True,False,True)
            builtin=JSBuiltinPlaceholder('Date.prototype.toPrimitive',self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toPrimitive'),DynamicValue(Type('jsfunction'),builtin),True,False,False,True)
            obj['date_modeled_keys']=set(obj['properties']);obj['date_reordered_keys']=set();obj['intrinsic']='Date';self._js_date_prototype=ref
        return self._js_date_prototype
    def js_date_parse_extended(self, value):
        if not isinstance(value,Text): fail('INVALID_PROGRAM','Date ISO text')
        text=''.join(map(chr,value.units));adapter=self._js_timezone_adapter
        class AdapterError(Exception):
            def __init__(self,error): self.error=error
        def checked_adapter(timestamp):
            try: return adapter(timestamp)
            except Exception as error: raise AdapterError(error) from error
        try: return Float64.from_float(float(extended_date_iso_millis(text,local_to_utc=checked_adapter if adapter is not None else None)))
        except AdapterError as error: raise error.error
        except CoreError as error:
            # These failures are only emitted after the deterministic ISO
            # grammar matched; all unknown formats and host failures stay out.
            if error.code=='UNSUPPORTED_FEATURE' and str(error) in ('Date ISO year','Date ISO range','Date ISO offset','Date ISO TimeClip'):
                return Float64(0x7ff8000000000000)
            raise
    def js_date_parse_iso(self, value):
        if not isinstance(value,Text): fail('INVALID_PROGRAM','Date ISO text')
        return Float64.from_float(float(locked_date_iso_millis(''.join(map(chr,value.units)))))
    def js_date_set_utc(self, ref, method, args):
        obj=self._js_object(ref)
        if 'date_time' not in obj: raise VMThrow('javascript.TypeError')
        if any(not isinstance(value,Float64) for value in args): fail('INVALID_PROGRAM','Date setter arguments')
        timestamp=utc_set_timestamp(obj['date_time'],method,[value.to_float() for value in args],self._js_date_utc_fields)
        obj['date_time']=timestamp
        return Float64(0x7ff8000000000000) if timestamp is None else Float64.from_float(float(timestamp))
    def js_date_enable_setters(self):
        self._js_date_setters_enabled=True
        return self.js_date_default_prototype()
    def js_date_constructor(self):
        prototype=self.js_date_enable_setters();name='global.Date'
        builtin=self._js_builtin_functions.get(name)
        if builtin is None or builtin not in self._js_function_backings:
            if builtin is None:
                builtin=JSBuiltinPlaceholder(name,self._heap_id);self._js_builtin_functions[name]=builtin
            function=DynamicValue(Type('jsfunction'),builtin);backing=self.js_object_new()
            self._js_function_backings[builtin]=backing;self._js_function_backing_values[backing]=function
            self.js_object_set_prototype(backing,self.js_function_default_prototype())
            self.js_object_define_data_descriptor(backing,Text.from_string('name'),DynamicValue(Type('text'),Text.from_string('Date')),False,False,True)
            self.js_object_define_data_descriptor(backing,Text.from_string('length'),DynamicValue(Type('i32'),7),False,False,True)
            self.js_object_define_data_descriptor(backing,Text.from_string('prototype'),DynamicValue(Type('jsobject'),prototype),False,False,False)
            parse_builtin=JSBuiltinPlaceholder('global.Date.parse',self._heap_id);self._js_builtin_functions[parse_builtin.name]=parse_builtin
            self.js_object_define_data_descriptor(backing,Text.from_string('parse'),DynamicValue(Type('jsfunction'),parse_builtin),True,False,True)
            utc_builtin=JSBuiltinPlaceholder('global.Date.UTC',self._heap_id);self._js_builtin_functions[utc_builtin.name]=utc_builtin
            self.js_object_define_data_descriptor(backing,Text.from_string('UTC'),DynamicValue(Type('jsfunction'),utc_builtin),True,False,True)
            now_builtin=JSBuiltinPlaceholder('global.Date.now',self._heap_id);self._js_builtin_functions[now_builtin.name]=now_builtin
            self.js_object_define_data_descriptor(backing,Text.from_string('now'),DynamicValue(Type('jsfunction'),now_builtin),True,False,True)
        return DynamicValue(Type('jsfunction'),builtin)
    def _js_require_constructor(self,function):
        kind,target=self._js_value(function)
        if kind!='jsfunction': raise VMThrow('javascript.TypeError')
        if isinstance(target,JSBuiltinPlaceholder):
            if target.name in ('AsyncFunction.constructor','GeneratorFunction.constructor','AsyncGeneratorFunction.constructor'): fail('UNSUPPORTED_FEATURE','JavaScript dynamic function constructor')
            if target.name in ('global.Date','global.Object','global.Array','global.String','global.Number','global.Boolean','global.RegExp','global.Promise','global.Map','global.Set','global.Error','global.TypeError','global.RangeError','global.ReferenceError','global.SyntaxError','global.URIError','global.EvalError','global.AggregateError'): return
            raise VMThrow('javascript.TypeError')
        if not self._js_user_functions[target.object_id].get('constructible',False): raise VMThrow('javascript.TypeError')
    def _js_constructor_prototype(self,new_target,default):
        key=DynamicValue(Type('text'),Text.from_string('prototype'))
        prototype=self.js_object_get_property_receiver(self._js_function_own_backing(new_target),key,new_target)
        kind,value=self._js_value(prototype)
        if kind=='jsfunction': return self._js_function_own_backing(prototype)
        return value if kind=='jsobject' else default()
    def js_construct(self,function,args,new_target=None):
        self._js_require_constructor(function)
        if new_target is None: new_target=function
        self._js_require_constructor(new_target)
        kind,target=self._js_value(function)
        if isinstance(target,JSBuiltinPlaceholder):
            if target.name=='global.Promise': return self.js_promise_construct(args,new_target)
            if target.name=='global.RegExp': return self.js_regexp_construct(args,new_target)
            if target.name in ('global.Number','global.Boolean'): return self.js_scalar_construct(target.name[7:],args,new_target)
            if target.name in ('global.Map','global.Set'): return self.js_collection_construct(target.name[7:],args,new_target)
            if target.name=='global.String': return self.js_string_construct(args,new_target)
            if target.name=='global.Array': return self.js_array_construct(args,new_target)
            if target.name in ('global.Error','global.TypeError','global.RangeError','global.ReferenceError','global.SyntaxError','global.URIError','global.EvalError','global.AggregateError'):
                return self.js_error_construct(target.name[7:],args,new_target)
            if target.name=='global.Object':
                if self._js_value(new_target)[1]==target:
                    return self.js_call_builtin(function,DynamicValue(Type('jsundefined'),None),args)
                prototype=self._js_constructor_prototype(new_target,self.js_object_default_prototype)
                obj=self.js_object_new();self.js_object_set_prototype(obj,DynamicValue(Type('jsobject'),prototype))
                return DynamicValue(Type('jsobject'),obj)
            if target.name!='global.Date': fail('UNSUPPORTED_FEATURE','JavaScript builtin constructor')
            if not args:
                if self._js_clock_adapter is None: fail('UNSUPPORTED_FEATURE','Date constructor requires an authorized clock adapter')
                number=Float64.from_float(float(self._js_clock_adapter()))
            elif len(args)>1:
                values=[self.js_to_number(value).to_float() for value in args[:7]]
                local=utc_components_timestamp(values,clip=False)
                if local is None: number=Float64(0x7ff8000000000000)
                else:
                    if self._js_timezone_adapter is None: fail('UNSUPPORTED_FEATURE','Date constructor requires an authorized local-time adapter')
                    if not -(1<<63)<=local<(1<<63): fail('UNSUPPORTED_FEATURE','Date local-time adapter input outside i64')
                    number=Float64.from_float(float(self._js_timezone_adapter(local)))
            else:
                value=args[0];value_kind,raw=self._js_value(value)
                if value_kind=='jsobject' and 'date_time' in self._js_object(raw):
                    stamp=self._js_object(raw)['date_time'];number=Float64(0x7ff8000000000000) if stamp is None else Float64.from_float(float(stamp))
                else:
                    primitive=self.js_to_primitive(value,'default');primitive_kind,raw=self._js_value(primitive)
                    number=self.js_date_parse_extended(raw) if primitive_kind=='text' else self.js_to_number(primitive)
            prototype=self._js_constructor_prototype(new_target,self.js_date_default_prototype)
            return DynamicValue(Type('jsobject'),self.js_date_new(number,prototype=prototype))
        info=self._js_user_functions[target.object_id]
        if 'bound_target' in info:
            if not info.get('constructible',False): raise VMThrow('javascript.TypeError')
            forwarded=info['bound_target'] if self._js_value(new_target)[1]==target else new_target
            return self.js_construct(info['bound_target'],list(info['bound_args'])+args,forwarded)
        if not info.get('constructible',False): raise VMThrow('javascript.TypeError')
        if info.get('class_constructor'):
            derived=info.get('derived_constructor',False);receiver=DynamicValue(Type('jsundefined'),None)
            if not derived:
                proto=self._js_constructor_prototype(new_target,self.js_object_default_prototype)
                obj=self.js_object_new();self.js_object_set_prototype(obj,DynamicValue(Type('jsobject'),proto))
                receiver=DynamicValue(Type('jsobject'),obj)
            frame={'function':function,'new_target':new_target,'derived':derived,'this':None if derived else receiver,'args':tuple(args)}
            self._js_class_frames.append(frame)
            try: result=self.js_call(function,receiver,args,_new_target=new_target)
            finally: self._js_class_frames.pop()
            result_kind=self._js_value(result)[0]
            if result_kind in ('jsobject','jsfunction'): return result
            if derived and result_kind!='jsundefined': raise VMThrow('javascript.TypeError')
            if frame['this'] is None: raise VMThrow('javascript.ReferenceError')
            return frame['this']
        proto_value=self._js_constructor_prototype(new_target,self.js_object_default_prototype)
        obj=self.js_object_new();self.js_object_set_prototype(obj,DynamicValue(Type('jsobject'),proto_value))
        receiver=DynamicValue(Type('jsobject'),obj);result=self.js_call(function,receiver,args,_new_target=new_target)
        return result if self._js_value(result)[0] in ('jsobject','jsfunction') else receiver
    def js_date_new(self, value, *, prototype=None):
        if not isinstance(value,Float64): fail('INVALID_PROGRAM','JavaScript Date timestamp')
        number=value.to_float();timestamp=math.trunc(number) if math.isfinite(number) and abs(number)<=8640000000000000 else None
        if prototype is None: prototype=self.js_date_default_prototype()
        ref=self.js_object_new();self._js_object(ref)['date_time']=timestamp
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),prototype));return ref
    @staticmethod
    def _js_date_utc_fields(timestamp):
        days,within=divmod(timestamp,86400000);z=days+719468;era=z//146097;doe=z-era*146097
        yoe=(doe-doe//1460+doe//36524-doe//146096)//365;year=yoe+era*400;doy=doe-(365*yoe+yoe//4-yoe//100)
        mp=(5*doy+2)//153;day=doy-(153*mp+2)//5+1;month=mp+3 if mp<10 else mp-9;year+=int(month<=2)
        hour,within=divmod(within,3600000);minute,within=divmod(within,60000);second,millisecond=divmod(within,1000)
        return year,month,day,(days+4)%7,hour,minute,second,millisecond
    def _js_array_number(self,length):
        return DynamicValue(Type('i32'),length) if length < (1<<31) else DynamicValue(Type('f64'),Float64.from_float(float(length)))
    def js_collection_prototype(self,kind):
        if kind not in ('Map','Set'): fail('INVALID_PROGRAM','JavaScript collection kind')
        if kind in self._js_collection_prototypes: return self._js_collection_prototypes[kind]
        ref=self.js_object_new();self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        obj=self._js_object(ref);self._js_collection_prototypes[kind]=ref
        methods=('get','set','has','delete','clear','keys','values','entries','forEach') if kind=='Map' else ('add','has','delete','clear','values','entries','forEach','union','intersection','difference','symmetricDifference','isSubsetOf','isSupersetOf','isDisjointFrom')
        values={}
        for method in methods:
            name=kind+'.prototype.'+method;builtin=JSBuiltinPlaceholder(name,self._heap_id);self._js_builtin_functions[name]=builtin
            value=DynamicValue(Type('jsfunction'),builtin);values[method]=value
            self.js_object_define_data_descriptor(ref,Text.from_string(method),value,True,False,True)
        if kind=='Set': self.js_object_define_data_descriptor(ref,Text.from_string('keys'),values['values'],True,False,True)
        symbol=self.js_symbol_iterator().value;obj['iterator_symbol']=values['entries' if kind=='Map' else 'values'];obj['symbol_descriptors'][symbol]=(True,False,True);obj['symbol_order'].append(None);self._dict_key_units+=1
        getter=JSBuiltinPlaceholder(kind+'.prototype.size',self._heap_id);self._js_builtin_functions[getter.name]=getter
        self.js_object_update_accessor_value_descriptor(ref,DynamicValue(Type('text'),Text.from_string('size')),getter=DynamicValue(Type('jsfunction'),getter),setter=DynamicValue(Type('jsundefined'),None),enumerable=False,configurable=True)
        self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string(kind)),True,False,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),self.js_collection_constructor(kind),True,False,True)
        obj['collection_proto']=kind
        return ref

    def js_collection_constructor(self,kind):
        function=self.js_intrinsic_callable(kind);raw=function.value
        if raw in self._js_function_backings: return function
        prototype=self.js_collection_prototype(kind)
        if raw in self._js_function_backings: return function
        backing=self.js_object_new();self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,self.js_function_default_prototype())
        for key,value,writable,configurable in (('length',DynamicValue(Type('i32'),0),False,True),('name',DynamicValue(Type('text'),Text.from_string(kind)),False,True),('prototype',DynamicValue(Type('jsobject'),prototype),False,False)):
            self.js_object_define_data_descriptor(backing,Text.from_string(key),value,writable,False,configurable)
        if kind=='Map': self.js_object_define_data_descriptor(backing,Text.from_string('groupBy'),self.js_intrinsic_callable('Map.groupBy'),True,False,True)
        getter=JSBuiltinPlaceholder(kind+'.species',self._heap_id);self._js_builtin_functions[getter.name]=getter
        self.js_object_update_accessor_value_descriptor(backing,self.js_symbol_well_known('species'),getter=DynamicValue(Type('jsfunction'),getter),setter=DynamicValue(Type('jsundefined'),None),enumerable=False,configurable=True)
        return function

    def _js_collection_key(self,value):
        kind,raw=self._js_value(value)
        if kind in ('i32','f64'):
            number=raw if kind=='i32' else raw.to_float()
            if math.isnan(number): return ('number','nan'),value
            if number==0: return ('number',0),DynamicValue(Type('i32'),0)
            return ('number',number),value
        if kind=='text': return (kind,raw.units),value
        if kind=='jsfunction' and isinstance(raw,JSBuiltinPlaceholder): return (kind,raw.name,raw.heap_id),value
        if kind in ('jsnull','jsundefined'): return (kind,),value
        return (kind,raw),value

    def _js_collection_receiver(self,receiver,kind):
        receiver_kind,ref=self._js_value(receiver)
        if receiver_kind!='jsobject': raise VMThrow('javascript.TypeError')
        obj=self._js_object(ref)
        if obj.get('collection_kind')!=kind: raise VMThrow('javascript.TypeError')
        return ref,obj

    def js_collection_construct(self,kind,args,new_target):
        prototype=self._js_constructor_prototype(new_target,lambda:self.js_collection_prototype(kind))
        ref=self.js_object_new();obj=self._js_object(ref);obj['collection_kind']=kind;obj['collection_entries']=[];obj['collection_index']={}
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),prototype));target=DynamicValue(Type('jsobject'),ref)
        iterable=args[0] if args else DynamicValue(Type('jsundefined'),None);value_kind,raw=self._js_value(iterable)
        if value_kind in ('jsnull','jsundefined'): return target
        adder=self.js_object_get_property_receiver(ref,DynamicValue(Type('text'),Text.from_string('set' if kind=='Map' else 'add')),target)
        if self._js_value(adder)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
        source=self._js_function_own_backing(iterable) if value_kind=='jsfunction' else raw if value_kind=='jsobject' else self.js_to_object(iterable)
        method=self.js_object_get_property_receiver(source,self.js_symbol_iterator(),iterable);iterator_value=self.js_call(method,iterable,[])
        if self._js_value(iterator_value)[0]=='jsfunction': fail('UNSUPPORTED_FEATURE','function-valued JavaScript iterator object')
        iterator=self.js_iterator_from_object(self.js_require_object(iterator_value));count=0
        while True:
            if count>=1000000: fail('RESOURCE_LIMIT','JavaScript collection iterable limit')
            value=self.js_iterator_next(iterator)
            if self.js_iterator_done(iterator): return target
            try:
                if kind=='Map':
                    item_kind,_=self._js_value(value)
                    if item_kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                    item_ref=self.js_property_base(value)
                    first=self.js_object_get_property_receiver(item_ref,DynamicValue(Type('text'),Text.from_string('0')),value)
                    second=self.js_object_get_property_receiver(item_ref,DynamicValue(Type('text'),Text.from_string('1')),value)
                    self.js_call(adder,target,[first,second])
                else: self.js_call(adder,target,[value])
            except VMThrow:
                try: self.js_iterator_close(iterator)
                except VMThrow: pass
                raise
            count+=1

    def js_collection_call(self,name,receiver,args):
        kind,method=name.split('.prototype.',1);ref,obj=self._js_collection_receiver(receiver,kind)
        undefined=DynamicValue(Type('jsundefined'),None);key_value=args[0] if args else undefined
        if kind=='Set' and method in ('union','intersection','difference','symmetricDifference','isSubsetOf','isSupersetOf','isDisjointFrom'): return self.js_set_algebra(receiver,obj,method,key_value)
        if method=='size': return DynamicValue(Type('i32'),len(obj['collection_index']))
        if method in ('keys','values','entries'): return self.js_collection_iterator_new(receiver,kind,method)
        if method=='clear':
            self._js_collection_entries-=len(obj['collection_index']);obj['collection_index'].clear()
            for index in range(len(obj['collection_entries'])): obj['collection_entries'][index]=None
            return undefined
        if method=='forEach':
            if self._js_value(key_value)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
            this_arg=args[1] if len(args)>1 else undefined;index=0;steps=0
            while index<len(obj['collection_entries']):
                steps+=1
                if steps>1000000: fail('RESOURCE_LIMIT','JavaScript collection traversal limit')
                item=obj['collection_entries'][index];index+=1
                if item is None: continue
                _,stored_key,stored_value=item
                self.js_call(key_value,this_arg,[stored_value,stored_key if kind=='Map' else stored_value,receiver])
            return undefined
        token,stored_key=self._js_collection_key(key_value);index=obj['collection_index'].get(token)
        if method=='has': return DynamicValue(Type('bool'),index is not None)
        if method=='get' and kind=='Map': return undefined if index is None else obj['collection_entries'][index][2]
        if method=='delete':
            if index is None: return DynamicValue(Type('bool'),False)
            del obj['collection_index'][token];obj['collection_entries'][index]=None;self._js_collection_entries-=1
            return DynamicValue(Type('bool'),True)
        if method=='set' and kind=='Map' or method=='add' and kind=='Set':
            value=(args[1] if len(args)>1 else undefined) if kind=='Map' else stored_key;self._js_value(value)
            if index is None:
                if self._js_collection_entries>=1000000 or len(obj['collection_entries'])>=1000000: fail('RESOURCE_LIMIT','JavaScript collection entries')
                obj['collection_index'][token]=len(obj['collection_entries']);obj['collection_entries'].append((token,stored_key,value));self._js_collection_entries+=1
            else:
                old=obj['collection_entries'][index];obj['collection_entries'][index]=(token,old[1],value)
            return receiver
        fail('UNSUPPORTED_FEATURE','JavaScript collection method')

    def js_set_algebra(self,receiver,obj,method,other):
        other_kind,other_ref=self._js_value(other)
        if other_kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        if other_kind!='jsobject' or self._js_object(other_ref).get('collection_kind')!='Set': fail('UNSUPPORTED_FEATURE','custom set-like object')
        other_obj=self._js_object(other_ref);key=lambda text:DynamicValue(Type('text'),Text.from_string(text))
        number=self.js_to_number(self.js_object_get_property_receiver(other_ref,key('size'),other)).to_float()
        if math.isnan(number): raise VMThrow('javascript.TypeError')
        if number<0: raise VMThrow('javascript.RangeError')
        size=number if math.isinf(number) else math.trunc(number)
        has=self.js_object_get_property_receiver(other_ref,key('has'),other)
        if self._js_value(has)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
        keys=self.js_object_get_property_receiver(other_ref,key('keys'),other)
        if self._js_value(keys)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
        if size!=len(other_obj['collection_index']) or has.value is not self._js_builtin_functions.get('Set.prototype.has') or keys.value is not self._js_builtin_functions.get('Set.prototype.values'):
            fail('UNSUPPORTED_FEATURE','custom set-like methods')
        own_size=len(obj['collection_index']);original=[item[1] for item in obj['collection_entries'] if item is not None]
        def in_other(value): return self.js_truthy(self.js_call(has,other,[value]))
        def in_self(value): return self._js_collection_key(value)[0] in obj['collection_index']
        def iterate():
            iterator_value=self.js_call(keys,other,[])
            if self._js_value(iterator_value)[0]=='jsfunction': fail('UNSUPPORTED_FEATURE','function-valued JavaScript iterator object')
            return self.js_iterator_from_object(self.js_require_object(iterator_value))
        if method=='isSubsetOf':
            return DynamicValue(Type('bool'),own_size<=size and all(in_other(value) for value in original))
        if method=='isDisjointFrom' and own_size<=size:
            return DynamicValue(Type('bool'),all(not in_other(value) for value in original))
        if method=='isSupersetOf' and own_size<size: return DynamicValue(Type('bool'),False)
        result=[];result_index={}
        def add(value):
            token,canonical=self._js_collection_key(value)
            if token not in result_index: result_index[token]=len(result);result.append(canonical)
        def remove(value):
            token,_=self._js_collection_key(value);index=result_index.pop(token,None)
            if index is not None: result[index]=None
        if method in ('union','difference','symmetricDifference'):
            if method=='difference':
                for value in original: add(value)
            elif method in ('union','symmetricDifference'):
                iterator=iterate()
                for item in obj['collection_entries']:
                    if item is not None: add(item[1])
        if method=='difference' and own_size<=size:
            for value in original:
                if in_other(value): remove(value)
        elif method=='intersection' and own_size<=size:
            for value in original:
                if in_other(value): add(value)
        else:
            if method not in ('union','symmetricDifference'): iterator=iterate()
            count=0
            while True:
                if count>=1000000: fail('RESOURCE_LIMIT','JavaScript set algebra iteration limit')
                value=self.js_iterator_next(iterator)
                if self.js_iterator_done(iterator): break
                if method=='union': add(value)
                elif method=='difference': remove(value)
                elif method=='intersection':
                    if in_self(value): add(value)
                elif method=='symmetricDifference':
                    if in_self(value): remove(value)
                    else: add(value)
                elif method=='isSupersetOf' and not in_self(value) or method=='isDisjointFrom' and in_self(value):
                    self.js_iterator_close(iterator);return DynamicValue(Type('bool'),False)
                count+=1
            if method in ('isSupersetOf','isDisjointFrom'): return DynamicValue(Type('bool'),True)
        result_value=self.js_collection_construct('Set',[],self.js_intrinsic_callable('Set'))
        for value in result:
            if value is not None: self.js_collection_call('Set.prototype.add',result_value,[value])
        return result_value

    def js_map_group_by(self,args):
        undefined=DynamicValue(Type('jsundefined'),None);items=args[0] if args else undefined;callback=args[1] if len(args)>1 else undefined
        kind,raw=self._js_value(items)
        if kind in ('jsundefined','jsnull'): raise VMThrow('javascript.TypeError')
        if self._js_value(callback)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
        source=self._js_function_own_backing(items) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(items)
        method=self.js_object_get_property_receiver(source,self.js_symbol_iterator(),items);iterator_value=self.js_call(method,items,[])
        if self._js_value(iterator_value)[0]=='jsfunction': fail('UNSUPPORTED_FEATURE','function-valued JavaScript iterator object')
        iterator=self.js_iterator_from_object(self.js_require_object(iterator_value));groups=[];lookup={};index=0
        while True:
            if index>=1000000: fail('RESOURCE_LIMIT','JavaScript Map.groupBy iteration limit')
            value=self.js_iterator_next(iterator)
            if self.js_iterator_done(iterator): break
            try:
                group_key=self.js_call(callback,undefined,[value,self._js_array_number(index)]);token,canonical=self._js_collection_key(group_key)
                if token not in lookup: lookup[token]=len(groups);groups.append((canonical,[]))
                groups[lookup[token]][1].append(value)
            except VMThrow:
                try: self.js_iterator_close(iterator)
                except VMThrow: pass
                raise
            index+=1
        result=self.js_collection_construct('Map',[],self.js_intrinsic_callable('Map'))
        for group_key,values in groups:
            array=self.js_array_new()
            for position,value in enumerate(values): self.js_object_define_data(array,Text.from_string(str(position)),value)
            self.js_collection_call('Map.prototype.set',result,[group_key,DynamicValue(Type('jsobject'),array)])
        return result

    def js_collection_iterator_new(self,receiver,kind,mode):
        self._js_collection_receiver(receiver,kind)
        proto=self._js_collection_iterator_prototypes.get(kind)
        if proto is None:
            proto=self.js_object_new();self.js_object_set_prototype(proto,DynamicValue(Type('jsobject'),self.js_iterator_prototype()))
            name=kind+'Iterator.prototype.next';builtin=JSBuiltinPlaceholder(name,self._heap_id);self._js_builtin_functions[name]=builtin
            self.js_object_define_data_descriptor(proto,Text.from_string('next'),DynamicValue(Type('jsfunction'),builtin),True,False,True)
            self.js_object_update_property_data_descriptor(proto,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string(kind+' Iterator')),True,False,False,True)
            self._js_collection_iterator_prototypes[kind]=proto
        ref=self.js_object_new();obj=self._js_object(ref);obj['collection_iterator']=(receiver,kind,mode);obj['collection_iterator_index']=0;obj['collection_iterator_done']=False
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),proto));return DynamicValue(Type('jsobject'),ref)

    def js_collection_iterator_next(self,receiver,map_iterator):
        kind,ref=self._js_value(receiver)
        if kind!='jsobject': raise VMThrow('javascript.TypeError')
        iterator=self._js_object(ref);record=iterator.get('collection_iterator')
        if record is None or (record[1]=='Map')!=map_iterator: raise VMThrow('javascript.TypeError')
        target,collection_kind,mode=record;_,obj=self._js_collection_receiver(target,collection_kind);value=DynamicValue(Type('jsundefined'),None);done=iterator['collection_iterator_done']
        if not done:
            entries=obj['collection_entries'];index=iterator['collection_iterator_index']
            while index<len(entries) and entries[index] is None: index+=1
            if index==len(entries): done=True;iterator['collection_iterator_done']=True
            else:
                iterator['collection_iterator_index']=index+1;_,k,v=entries[index]
                if mode=='entries':
                    pair=self.js_array_new();self.js_object_define_data(pair,Text.from_string('0'),k);self.js_object_define_data(pair,Text.from_string('1'),v);value=DynamicValue(Type('jsobject'),pair)
                else: value=k if mode=='keys' else v
        out=self.js_object_new();self.js_object_set_prototype(out,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        self.js_object_define_data(out,Text.from_string('value'),value);self.js_object_define_data(out,Text.from_string('done'),DynamicValue(Type('bool'),done));return DynamicValue(Type('jsobject'),out)

    def js_array_constructor(self):
        function=self.js_intrinsic_callable('Array');raw=function.value
        if raw in self._js_function_backings: return function
        prototype=self.js_array_default_prototype()
        backing=self.js_object_new();self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,self.js_function_default_prototype())
        self._js_object(backing)['array_static_pending']=True
        for key,value,writable,configurable in (('name',DynamicValue(Type('text'),Text.from_string('Array')),False,True),('length',DynamicValue(Type('i32'),1),False,True),('prototype',DynamicValue(Type('jsobject'),prototype),False,False),('isArray',self.js_intrinsic_callable('Array.isArray'),True,True),('from',self.js_intrinsic_callable('Array.from'),True,True),('of',self.js_intrinsic_callable('Array.of'),True,True)):
            self.js_object_define_data_descriptor(backing,Text.from_string(key),value,writable,False,configurable)
        builtin=JSBuiltinPlaceholder('Array.species',self._heap_id);self._js_builtin_functions[builtin.name]=builtin
        self.js_object_update_accessor_value_descriptor(backing,self.js_symbol_well_known('species'),getter=DynamicValue(Type('jsfunction'),builtin),setter=DynamicValue(Type('jsundefined'),None),enumerable=False,configurable=True)
        return function

    def js_array_species_create(self,original,length):
        kind,raw=self._js_value(original)
        if kind=='jsobject' and self._js_object(raw).get('array_exotic'):
            key=DynamicValue(Type('text'),Text.from_string('constructor'))
            constructor=self.js_object_get_property_receiver(raw,key,original);constructor_kind,_=self._js_value(constructor)
            if constructor_kind in ('jsobject','jsfunction'):
                constructor=self.js_object_get_property_receiver(self.js_property_base(constructor),self.js_symbol_well_known('species'),constructor)
                constructor_kind,_=self._js_value(constructor)
                if constructor_kind=='jsnull': constructor=DynamicValue(Type('jsundefined'),None);constructor_kind='jsundefined'
            if constructor_kind!='jsundefined':
                self._js_require_constructor(constructor)
                return self.js_construct(constructor,[self._js_array_number(length)])
        out=self.js_array_new()
        self.js_array_define_data_descriptor(out,Text.from_string('length'),self._js_array_number(length),True,False,False)
        return DynamicValue(Type('jsobject'),out)

    def js_array_construct(self,args,new_target):
        prototype=self._js_constructor_prototype(new_target,self.js_array_default_prototype)
        ref=self.js_array_new();self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),prototype))
        if len(args)==1 and self._js_value(args[0])[0] in ('i32','f64'):
            self.js_array_define_data_descriptor(ref,Text.from_string('length'),args[0],True,False,False)
        else:
            if len(args)>1000000: fail('RESOURCE_LIMIT','JavaScript array constructor arguments')
            for index,value in enumerate(args): self.js_object_define_data(ref,Text.from_string(str(index)),value)
        return DynamicValue(Type('jsobject'),ref)

    def js_array_default_prototype(self):
        if self._js_array_prototype is None:
            ref=self.js_object_new();obj=self._js_object(ref)
            self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            self.js_object_define_data_descriptor(ref,Text.from_string('length'),self._js_array_number(0),True,False,False)
            self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),self.js_intrinsic_callable('Array'),True,False,True)
            obj['array_exotic']=True
            for name in ('values','keys','entries','push','pop','at','includes','indexOf','lastIndexOf','join','slice','concat','map','filter','forEach','reduce','reduceRight','every','some','find','findIndex','findLast','findLastIndex','reverse','splice','toSpliced','sort','flat','flatMap','fill','copyWithin','toReversed','toSorted','with'):
                method=JSBuiltinPlaceholder('Array.prototype.'+name,self._heap_id);self._js_builtin_functions[method.name]=method
                value=DynamicValue(Type('jsfunction'),method)
                self.js_object_define_data_descriptor(ref,Text.from_string(name),value,True,False,True)
                if name=='values': iterator_value=value
            if self._dict_key_units+1>1000000: fail('RESOURCE_LIMIT','JavaScript symbol property limit')
            symbol=self.js_symbol_iterator().value;obj['iterator_symbol']=iterator_value;obj['symbol_descriptors'][symbol]=(True,False,True);obj['symbol_order'].append(None);self._dict_key_units+=1
            obj['intrinsic']='Array';self._js_array_prototype=ref
        return self._js_array_prototype
    def js_arguments_thrower(self):
        name='ThrowTypeError'
        if name not in self._js_builtin_functions: self._js_builtin_functions[name]=JSBuiltinPlaceholder(name,self._heap_id)
        return DynamicValue(Type('jsfunction'),self._js_builtin_functions[name])
    def js_arguments_iterator(self):
        self.js_array_default_prototype()
        return DynamicValue(Type('jsfunction'),self._js_builtin_functions['Array.prototype.values'])
    def js_array_iterator_prototype(self):
        if self._js_array_iterator_prototype is None:
            ref=self.js_object_new();self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_iterator_prototype()))
            method=JSBuiltinPlaceholder('ArrayIterator.prototype.next',self._heap_id);self._js_builtin_functions[method.name]=method
            self.js_object_define_data_descriptor(ref,Text.from_string('next'),DynamicValue(Type('jsfunction'),method),True,False,True)
            self._js_object(ref)['intrinsic']='ArrayIterator';self._js_array_iterator_prototype=ref
        return self._js_array_iterator_prototype
    def js_iterator_prototype(self):
        proto=getattr(self,'_js_shared_iterator_prototype',None)
        if proto is None:
            if self._dict_key_units+1>1000000: fail('RESOURCE_LIMIT','JavaScript symbol property limit')
            proto=self.js_object_new();self.js_object_set_prototype(proto,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            symbol=self.js_symbol_iterator().value;method=JSBuiltinPlaceholder('Iterator.prototype.iterator',self._heap_id)
            self._js_builtin_functions[method.name]=method;obj=self._js_object(proto)
            obj['iterator_symbol']=DynamicValue(Type('jsfunction'),method);obj['symbol_descriptors'][symbol]=(True,False,True);obj['symbol_order'].append(None)
            obj['intrinsic']='Iterator';self._dict_key_units+=1;self._js_shared_iterator_prototype=proto
        return proto
    def js_array_iterator_new(self,receiver,mode='values'):
        kind,ref=self._js_value(receiver)
        if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
        if kind!='jsobject': ref=self.js_to_object(receiver)
        if mode not in ('values','keys','entries'): fail('INVALID_PROGRAM','JavaScript array iterator mode')
        iterator=self.js_object_new();obj=self._js_object(iterator);obj['array_iterator_target']=ref;obj['array_iterator_index']=0;obj['array_iterator_done']=False;obj['array_iterator_mode']=mode
        self.js_object_set_prototype(iterator,DynamicValue(Type('jsobject'),self.js_array_iterator_prototype()))
        return DynamicValue(Type('jsobject'),iterator)
    def js_array_iterator_next(self,receiver):
        kind,ref=self._js_value(receiver)
        if kind!='jsobject': raise VMThrow('javascript.TypeError')
        iterator=self._js_object(ref)
        if 'array_iterator_target' not in iterator: raise VMThrow('javascript.TypeError')
        target=iterator['array_iterator_target'];index=iterator['array_iterator_index']
        if iterator['array_iterator_done']: done=True;value=DynamicValue(Type('jsundefined'),None)
        else:
            length=self._js_argument_length(self.js_object_get(target,Text.from_string('length')))
            if length>1000000: fail('RESOURCE_LIMIT','JavaScript array iterator length')
            done=index>=length
            if done: iterator['array_iterator_done']=True;value=DynamicValue(Type('jsundefined'),None)
            else:
                iterator['array_iterator_index']=index+1
                mode=iterator['array_iterator_mode']
                if mode=='keys': value=self._js_array_number(index)
                else:
                    value=self.js_object_get(target,Text.from_string(str(index)))
                    if mode=='entries':
                        entry=self.js_array_new();self.js_object_define_data(entry,Text.from_string('0'),self._js_array_number(index));self.js_object_define_data(entry,Text.from_string('1'),value)
                        value=DynamicValue(Type('jsobject'),entry)
        result=self.js_object_new();self.js_object_set_prototype(result,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        self.js_object_define_data(result,Text.from_string('value'),value)
        self.js_object_define_data(result,Text.from_string('done'),DynamicValue(Type('bool'),done))
        return DynamicValue(Type('jsobject'),result)
    def js_array_new(self):
        # Array prototype members outside the modeled subset reject explicitly.
        ref=self.js_object_new(); obj=self._js_object(ref)
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_array_default_prototype()))
        self.js_object_define_data_descriptor(ref,Text.from_string('length'),self._js_array_number(0),True,False,False)
        obj['array_exotic']=True
        return ref
    def js_string_iterator_new(self,receiver):
        kind,raw=self._js_value(receiver)
        if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
        if kind=='jsobject':
            receiver=self._js_object(raw).get('boxed')
            if receiver is None: fail('UNSUPPORTED_FEATURE','JavaScript string iterator object conversion')
            kind,raw=self._js_value(receiver)
        if kind!='text': fail('UNSUPPORTED_FEATURE','JavaScript string iterator conversion')
        proto=getattr(self,'_js_string_iterator_prototype',None)
        if proto is None:
            proto=self.js_object_new();self.js_object_set_prototype(proto,DynamicValue(Type('jsobject'),self.js_iterator_prototype()))
            method=JSBuiltinPlaceholder('StringIterator.prototype.next',self._heap_id);self._js_builtin_functions[method.name]=method
            self.js_object_define_data_descriptor(proto,Text.from_string('next'),DynamicValue(Type('jsfunction'),method),True,False,True)
            self._js_object(proto)['intrinsic']='StringIterator';self._js_string_iterator_prototype=proto
        iterator=self.js_object_new();obj=self._js_object(iterator);obj['string_iterator_text']=raw;obj['string_iterator_index']=0
        self.js_object_set_prototype(iterator,DynamicValue(Type('jsobject'),proto))
        return DynamicValue(Type('jsobject'),iterator)
    def js_string_iterator_next(self,receiver):
        kind,ref=self._js_value(receiver)
        if kind!='jsobject': raise VMThrow('javascript.TypeError')
        iterator=self._js_object(ref);text=iterator.get('string_iterator_text')
        if text is None: raise VMThrow('javascript.TypeError')
        index=iterator['string_iterator_index'];done=index>=len(text.units)
        if done: value=DynamicValue(Type('jsundefined'),None)
        else:
            end=index+1;first=text.units[index]
            if 0xd800<=first<=0xdbff and end<len(text.units) and 0xdc00<=text.units[end]<=0xdfff: end+=1
            iterator['string_iterator_index']=end;value=DynamicValue(Type('text'),Text(text.units[index:end]))
        result=self.js_object_new();self.js_object_set_prototype(result,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        self.js_object_define_data(result,Text.from_string('value'),value);self.js_object_define_data(result,Text.from_string('done'),DynamicValue(Type('bool'),done))
        return DynamicValue(Type('jsobject'),result)
    def _js_array_ordinary_define(self,ref,key,value,writable,enumerable,configurable):
        obj=self._js_object(ref);obj['array_exotic']=False
        try: self.js_object_define_data_descriptor(ref,key,value,writable,enumerable,configurable)
        finally: obj['array_exotic']=True
    def _js_array_length_number(self,value):
        kind,raw=self._js_value(value)
        if kind in ('jsobject','jsfunction'):
            if kind=='jsfunction': raw=self._js_function_own_backing(value)
            exotic=self.js_object_get_symbol(raw,self.js_symbol_well_known('toPrimitive'))
            exotic_kind,_=self._js_value(exotic)
            if exotic_kind not in ('jsundefined','jsnull'):
                if exotic_kind!='jsfunction': raise VMThrow('javascript.TypeError')
                primitive=self.js_call(exotic,value,[DynamicValue(Type('text'),Text.from_string('number'))])
                if self._js_value(primitive)[0] in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                return self._js_array_length_number(primitive)
            for name in ('valueOf','toString'):
                method=self.js_object_get(raw,Text.from_string(name))
                if self._js_value(method)[0]!='jsfunction': continue
                primitive=self.js_call(method,value,[])
                if self._js_value(primitive)[0] not in ('jsobject','jsfunction'): return self._js_array_length_number(primitive)
            raise VMThrow('javascript.TypeError')
        if kind=='i32': return raw
        if kind=='f64': return raw.to_float()
        if kind=='bool': return int(raw)
        if kind=='jsnull': return 0
        if kind=='jsundefined': return float('nan')
        if kind in ('bigint','jssymbol'): raise VMThrow('javascript.TypeError')
        if kind!='text': fail('UNSUPPORTED_FEATURE','JavaScript array length object conversion')
        text=''.join(chr(x) for x in raw.units).strip('\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff')
        if not text: return 0
        if re.fullmatch(r'0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+',text):
            if len(text[2:].lstrip('0'))>1024: fail('UNSUPPORTED_FEATURE','JavaScript array length numeric string limit')
            try: return float(int(text,0))
            except OverflowError: return float('inf')
        if re.fullmatch(r'[+-]?(?:Infinity|(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?))',text): return float(text)
        return float('nan')
    def js_ordinary_to_primitive(self, value, hint):
        """Invoke ordinary conversion methods without consulting @@toPrimitive."""
        if hint not in ('number','string'): fail('INVALID_PROGRAM','ordinary JavaScript primitive hint')
        kind,raw=self._js_value(value)
        if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        obj=self._js_function_own_backing(value) if kind=='jsfunction' else raw
        for name in (('toString','valueOf') if hint=='string' else ('valueOf','toString')):
            method=self.js_object_get_property_receiver(obj,DynamicValue(Type('text'),Text.from_string(name)),value)
            if self._js_value(method)[0]!='jsfunction': continue
            result=self.js_call(method,value,[])
            if self._js_value(result)[0] not in ('jsobject','jsfunction'): return result
        raise VMThrow('javascript.TypeError')

    def js_to_primitive(self, value, hint="default"):
        """Ordinary ToPrimitive with an explicit hint and original receiver."""
        if hint not in ("default","number","string"): fail("INVALID_PROGRAM","JavaScript primitive hint")
        kind,raw=self._js_value(value)
        if kind not in ('jsobject','jsfunction'): return value
        obj=self._js_function_own_backing(value) if kind=='jsfunction' else raw
        exotic=self.js_object_get_property_receiver(obj,self.js_symbol_well_known('toPrimitive'),value)
        exotic_kind,_=self._js_value(exotic)
        if exotic_kind not in ('jsundefined','jsnull'):
            if exotic_kind!='jsfunction': raise VMThrow('javascript.TypeError')
            result=self.js_call(exotic,value,[DynamicValue(Type('text'),Text.from_string(hint))])
            if self._js_value(result)[0] in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            return result
        return self.js_ordinary_to_primitive(value,'string' if hint=='string' else 'number')

    def js_primitive_to_string(self, value):
        kind,raw=self._js_value(value)
        if kind=='text': return raw
        if kind=='jssymbol': raise VMThrow('javascript.TypeError')
        if kind=='jsundefined': result='undefined'
        elif kind=='jsnull': result='null'
        elif kind=='bool': result='true' if raw else 'false'
        elif kind in ('i32','bigint'): result=str(raw)
        elif kind=='f64': result=js_number_to_string(raw)
        else: fail('INVALID_PROGRAM','JavaScript primitive string operand')
        return Text.from_string(result)

    def js_to_number(self, value):
        """Experimental ToNumber; BigInt numeric operators remain unsupported."""
        kind,raw=self._js_value(value)
        if kind in ('jsobject','jsfunction'):
            obj=self._js_function_own_backing(value) if kind=='jsfunction' else raw
            exotic=self.js_object_get_property_receiver(obj,self.js_symbol_well_known('toPrimitive'),value)
            exotic_kind,_=self._js_value(exotic)
            if exotic_kind not in ('jsundefined','jsnull'):
                if exotic_kind!='jsfunction': raise VMThrow('javascript.TypeError')
                primitive=self.js_call(exotic,value,[DynamicValue(Type('text'),Text.from_string('number'))])
                if self._js_value(primitive)[0] in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                return self.js_to_number(primitive)
            for name in ('valueOf','toString'):
                method=self.js_object_get_property_receiver(obj,DynamicValue(Type('text'),Text.from_string(name)),value)
                if self._js_value(method)[0]!='jsfunction': continue
                primitive=self.js_call(method,value,[])
                if self._js_value(primitive)[0] not in ('jsobject','jsfunction'): return self.js_to_number(primitive)
            raise VMThrow('javascript.TypeError')
        if kind=='bigint': raise VMThrow('javascript.TypeError')
        number=float(self._js_array_length_number(value))
        return Float64(0x7ff8000000000000) if math.isnan(number) else Float64.from_float(number)

    def js_to_numeric(self, value):
        """ECMAScript ToNumeric with the active heap and callback receiver."""
        kind,raw=self._js_value(value)
        if kind in ('jsobject','jsfunction'):
            obj=self._js_function_own_backing(value) if kind=='jsfunction' else raw
            exotic=self.js_object_get_property_receiver(obj,self.js_symbol_well_known('toPrimitive'),value)
            exotic_kind,_=self._js_value(exotic)
            if exotic_kind not in ('jsundefined','jsnull'):
                if exotic_kind!='jsfunction': raise VMThrow('javascript.TypeError')
                primitive=self.js_call(exotic,value,[DynamicValue(Type('text'),Text.from_string('number'))])
                if self._js_value(primitive)[0] in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                return self.js_to_numeric(primitive)
            for name in ('valueOf','toString'):
                method=self.js_object_get_property_receiver(obj,DynamicValue(Type('text'),Text.from_string(name)),value)
                if self._js_value(method)[0]!='jsfunction': continue
                primitive=self.js_call(method,value,[])
                if self._js_value(primitive)[0] not in ('jsobject','jsfunction'): return self.js_to_numeric(primitive)
            raise VMThrow('javascript.TypeError')
        if kind=='bigint': return value
        number=float(self._js_array_length_number(value))
        return DynamicValue(Type('f64'),Float64(0x7ff8000000000000) if math.isnan(number) else Float64.from_float(number))

    def js_exponentiate(self,left,right):
        # Both coercions happen before checking for mixed numeric types.
        left=self.js_to_numeric(left);right=self.js_to_numeric(right)
        if left.type.kind!=right.type.kind: raise VMThrow('javascript.TypeError')
        if left.type.kind=='bigint':
            base=left.value;exponent=right.value
            if exponent<0: raise VMThrow('javascript.RangeError')
            if exponent==0: result=1
            elif base in (0,1): result=base
            elif base==-1: result=-1 if exponent&1 else 1
            else:
                # A lower bound avoids allocating a result over the digit limit.
                if (abs(base).bit_length()-1)*exponent>self._js_bigint_limit*3322//1000+1: fail('RESOURCE_LIMIT','bigint limit')
                result=pow(base,exponent)
            return DynamicValue(Type('bigint'),bounded_bigint(result,self._js_bigint_limit))
        base=left.value.to_float();exponent=right.value.to_float()
        if math.isnan(exponent): result=float('nan')
        elif exponent==0: result=1.0
        elif math.isnan(base): result=float('nan')
        elif math.isinf(exponent):
            magnitude=abs(base)
            result=float('nan') if magnitude==1 else math.inf if (magnitude>1)==(exponent>0) else 0.0
        elif math.isinf(base) or base==0:
            negative=math.copysign(1.0,base)<0 and exponent.is_integer() and abs(exponent)%2==1
            result=(math.inf if exponent>0 else 0.0) if math.isinf(base) else (0.0 if exponent>0 else math.inf)
            if negative: result=-result
        elif base<0 and not exponent.is_integer(): result=float('nan')
        elif exponent==1: result=base
        elif exponent==2: result=base*base
        else:
            numerator,denominator=abs(base).as_integer_ratio()
            power_of_two=numerator & (numerator-1)==0
            if power_of_two and exponent.is_integer():
                power=(numerator.bit_length()-denominator.bit_length())*int(exponent)
                result=math.inf if power>1023 else 0.0 if power<=-1075 else math.ldexp(1.0,power)
                if base<0 and abs(exponent)%2==1: result=-result
            elif base.is_integer() and exponent.is_integer() and 0<=exponent<=53 and abs(base)<=2**53:
                integer=pow(int(base),int(exponent))
                if abs(integer)>2**53: fail('UNSUPPORTED_FEATURE','JavaScript exponentiation rounding')
                result=float(integer)
            else: fail('UNSUPPORTED_FEATURE','JavaScript exponentiation rounding')
        return DynamicValue(Type('f64'),Float64.from_float(result))

    def js_array_define_data_descriptor(self,ref,key,value,writable,enumerable,configurable,*,soft=False):
        """Apply the bounded data-descriptor part of ArrayDefineOwnProperty."""
        obj=self._js_object(ref)
        if not obj.get('array_exotic'): fail('INVALID_PROGRAM','JavaScript array object')
        if not isinstance(key,Text): fail('INVALID_PROGRAM','JavaScript array key')
        length_key=Text.from_string('length'); index=array_index(key.units)
        if key.units==length_key.units:
            first=self._js_array_length_number(value)
            new_length=0 if not math.isfinite(first) or first==0 else math.trunc(first)%0x100000000
            number=self._js_array_length_number(value)
            if not math.isfinite(number) or number!=new_length: raise VMThrow('javascript.RangeError')
            length_value=obj['properties'][length_key.units]
            old_length=length_value.value if length_value.type.kind=='i32' else int(length_value.value.to_float())
            attrs=obj['data_descriptors'][length_key.units]
            if soft: writable=attrs[0]
            # Normal descriptor validation occurs before any truncation.
            if configurable or enumerable or not attrs[0] and (writable or new_length!=old_length):
                if soft: return False
                raise VMThrow('javascript.TypeError')
            if new_length>=old_length:
                self._js_array_ordinary_define(ref,key,self._js_array_number(new_length),writable,False,False);return True
            if not attrs[0]:
                if soft: return False
                raise VMThrow('javascript.TypeError')
            entries=[]
            for units in obj['properties']:
                i=array_index(units)
                if i is not None:
                    descriptor=obj['data_descriptors'].get(units)
                    entries.append((i,units,True if descriptor is None else descriptor[2]))
            plan=plan_length_shrink(new_length,entries)
            for units in plan.delete:
                if not self.js_object_delete(ref,Text(units)): fail('INVALID_PROGRAM','array shrink plan changed')
            self._js_array_ordinary_define(ref,key,self._js_array_number(plan.length),writable,False,False)
            if not plan.success:
                if soft: return False
                raise VMThrow('javascript.TypeError')
            return True
        length_value=obj['properties'][length_key.units]
        old_length=length_value.value if length_value.type.kind=='i32' else int(length_value.value.to_float())
        attrs=obj['data_descriptors'][length_key.units]
        if index is None:
            self._js_array_ordinary_define(ref,key,value,writable,enumerable,configurable);return
        result=length_after_index_definition(old_length,index,attrs[0])
        if result is None: raise VMThrow('javascript.TypeError')
        self._js_array_ordinary_define(ref,key,value,writable,enumerable,configurable)
        if result!=old_length: self._js_array_ordinary_define(ref,length_key,self._js_array_number(result),attrs[0],False,False)
    def _js_symbol_key(self,key):
        kind,symbol=self._js_value(key)
        if kind!='jssymbol': fail('INVALID_PROGRAM','JavaScript symbol property key')
        return symbol
    def js_object_get_symbol(self,ref,key,*,own=False):
        symbol=self._js_symbol_key(key);cursor=ref;self._js_object(ref)
        if symbol==self._js_symbol_iterator:
            if own: fail('UNSUPPORTED_FEATURE','own Symbol.iterator value lookup')
            return self.js_object_get_iterator_symbol(ref)
        while cursor is not None:
            obj=self._js_object(cursor)
            self._js_check_intrinsic_symbol(obj,symbol)
            value=obj['symbol_properties'].get(symbol)
            if value is not None:
                self._log(('js_symbol_get',ref.object_id,symbol.symbol_id))
                if isinstance(value,JSForwardAccessor):
                    if value.getter is None: return DynamicValue(Type('jsundefined'),None)
                    if isinstance(value.getter,(JSReceiverCallableAccessor,JSFunctionAccessor)): return value.getter.invoke(self,DynamicValue(Type('jsobject'),ref))
                    if isinstance(value.getter,JSCallableAccessor):
                        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                        return value.getter.invoke(ref)
                    return self.js_object_get(ref,value.getter)
                return value
            cursor=None if own else obj['prototype']
        self._log(('js_symbol_get',ref.object_id,symbol.symbol_id));return DynamicValue(Type('jsundefined'),None)
    def js_object_has_symbol(self,ref,key,*,own=False):
        symbol=self._js_symbol_key(key);cursor=ref;self._js_object(ref);found=False
        if symbol==self._js_symbol_iterator: return self.js_object_has_own_iterator_symbol(ref) if own else self.js_object_has_iterator_symbol(ref)
        while cursor is not None:
            obj=self._js_object(cursor)
            self._js_check_intrinsic_symbol(obj,symbol)
            if symbol in obj['symbol_properties']: found=True;break
            cursor=None if own else obj['prototype']
        self._log(('js_symbol_has',ref.object_id,symbol.symbol_id,own));return found
    def js_object_set_symbol(self,ref,key,value,*,define=False):
        symbol=self._js_symbol_key(key)
        if symbol==self._js_symbol_iterator:
            return self.js_object_define_iterator_symbol(ref,value) if define else self.js_object_set_iterator_symbol(ref,value)
        obj=self._js_object(ref);self._js_check_symbol_mutation(obj,symbol);self._check(Type('dynamic'),value);cursor=ref
        if define: self._js_require_symbol_reconfigurable(obj,symbol)
        if not define:
            while cursor is not None:
                candidate=self._js_object(cursor)
                self._js_check_intrinsic_symbol(candidate,symbol)
                descriptor=candidate['symbol_properties'].get(symbol)
                if isinstance(descriptor,JSForwardAccessor):
                    self._log(('js_symbol_set',ref.object_id,symbol.symbol_id))
                    if isinstance(descriptor.setter,(JSReceiverCallableAccessor,JSFunctionAccessor)): descriptor.setter.invoke(self,DynamicValue(Type('jsobject'),ref),value)
                    elif isinstance(descriptor.setter,JSCallableAccessor):
                        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                        descriptor.setter.invoke(ref,value)
                    elif descriptor.setter is not None: self.js_object_set(ref,descriptor.setter,value)
                    return
                if descriptor is not None:
                    attrs=candidate['symbol_descriptors'].get(symbol)
                    if attrs is not None and not attrs[0]: return
                    break
                cursor=candidate['prototype']
        old=obj['symbol_properties'].get(symbol);fresh=old is None
        if fresh and not obj['extensible']:
            if define: raise VMThrow('javascript.TypeError')
            return
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+1>1000000): fail('RESOURCE_LIMIT','JavaScript symbol property limit')
        self._log(('js_symbol_define' if define else 'js_symbol_set',ref.object_id,symbol.symbol_id));obj['symbol_properties'][symbol]=value
        if define: obj['symbol_descriptors'].pop(symbol,None)
        if fresh: self._dict_key_units+=1;obj['symbol_order'].append(symbol)
        elif isinstance(old,JSForwardAccessor): self._js_accessor_units-=_js_accessor_size(old.getter)+_js_accessor_size(old.setter)
    def js_object_delete_symbol(self,ref,key):
        symbol=self._js_symbol_key(key)
        if symbol==self._js_symbol_iterator: return self.js_object_delete_iterator_symbol(ref)
        obj=self._js_object(ref);self._js_check_symbol_mutation(obj,symbol);self._log(('js_symbol_delete',ref.object_id,symbol.symbol_id))
        attrs=obj['symbol_descriptors'].get(symbol)
        if attrs is not None and not attrs[2]: return False
        obj['symbol_descriptors'].pop(symbol,None);old=obj['symbol_properties'].pop(symbol,None)
        if old is not None:
            obj['symbol_order'].remove(symbol);self._dict_key_units-=1
            if isinstance(old,JSForwardAccessor): self._js_accessor_units-=_js_accessor_size(old.getter)+_js_accessor_size(old.setter)
        return True
    def js_object_define_callable_symbol_accessor(self,ref,key,mode,callback,captures):
        symbol=self._js_symbol_key(key)
        if symbol==self._js_symbol_iterator: return self.js_object_define_callable_iterator_accessor(ref,mode,callback,captures)
        obj=self._js_object(ref);self._js_check_symbol_mutation(obj,symbol);self._js_require_symbol_reconfigurable(obj,symbol)
        if mode not in ('get','set') or not callable(callback) or not isinstance(captures,tuple) or len(captures)>64: fail('INVALID_PROGRAM','JavaScript symbol accessor')
        old=obj['symbol_properties'].get(symbol);fresh=old is None
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+1>1000000): fail('RESOURCE_LIMIT','JavaScript symbol property limit')
        getter=old.getter if isinstance(old,JSForwardAccessor) else None;setter=old.setter if isinstance(old,JSForwardAccessor) else None
        previous=_js_accessor_size(getter)+_js_accessor_size(setter);target=JSCallableAccessor(callback,captures)
        descriptor=JSForwardAccessor(target if mode=='get' else getter,target if mode=='set' else setter)
        size=_js_accessor_size(descriptor.getter)+_js_accessor_size(descriptor.setter)
        if self._js_accessor_units-previous+size>1000000: fail('RESOURCE_LIMIT','JavaScript accessor limit')
        self._log(('js_symbol_accessor',ref.object_id,symbol.symbol_id,mode));obj['symbol_descriptors'].pop(symbol,None);obj['symbol_properties'][symbol]=descriptor;self._js_accessor_units+=size-previous
        if fresh: self._dict_key_units+=1;obj['symbol_order'].append(symbol)
    def js_object_default_prototype(self):
        if self._js_default_prototype is None:
            names=('constructor','__defineGetter__','__defineSetter__','hasOwnProperty','__lookupGetter__','__lookupSetter__','isPrototypeOf','propertyIsEnumerable','toString','valueOf','__proto__','toLocaleString')
            keys=[Text.from_string(name).units for name in names];units=sum(map(len,keys))
            if self._dict_key_units+units>1000000: fail('RESOURCE_LIMIT','JavaScript property limit')
            ref=self.js_object_new();obj=self._js_object(ref)
            for name,key in zip(names,keys):
                if name=='__proto__': obj['properties'][key]=JSProtoAccessor()
                elif name=='constructor': obj['properties'][key]=self.js_intrinsic_callable('Object')
                else:
                    builtin=JSBuiltinPlaceholder(name,self._heap_id);self._js_builtin_functions[name]=builtin;obj['properties'][key]=builtin
            obj['non_enumerable'].update(keys);self._dict_key_units+=units;self._js_default_prototype=ref
        return self._js_default_prototype
    def js_json_parse(self,args):
        import json
        undefined=DynamicValue(Type('jsundefined'),None);value=args[0] if args else undefined
        text=self.js_primitive_to_string(self.js_to_primitive(value,'string'))
        reviver=args[1] if len(args)>1 else undefined
        if len(text.units)>1000000: fail('RESOURCE_LIMIT','JSON input length')
        source=''.join(map(chr,text.units))
        class Pairs(list): pass
        def invalid(_): raise ValueError('JSON constant')
        try: parsed=json.loads(source,object_pairs_hook=Pairs,parse_int=float,parse_float=float,parse_constant=invalid)
        except RecursionError: fail('RESOURCE_LIMIT','JSON structure depth')
        except (ValueError,OverflowError): raise VMThrow('javascript.SyntaxError') from None
        reviver_kind,reviver_raw=self._js_value(reviver)
        if reviver_kind=='jsfunction':
            if not isinstance(reviver_raw,JSUserFunction): fail('UNSUPPORTED_FEATURE','JSON reviver context')
            info=self._js_user_functions[reviver_raw.object_id]
            if info.get('variadic') or 'bound_target' in info or info['arity']>2: fail('UNSUPPORTED_FEATURE','JSON reviver context')
        count=0
        def materialize(value,depth):
            nonlocal count
            count+=1
            if count>1000000 or depth>128: fail('RESOURCE_LIMIT','JSON structure limit')
            if value is None: return DynamicValue(Type('jsnull'),None)
            if type(value) is bool: return DynamicValue(Type('bool'),value)
            if type(value) is float: return DynamicValue(Type('f64'),Float64.from_float(value))
            if isinstance(value,str): return DynamicValue(Type('text'),Text.from_string(value))
            if isinstance(value,Pairs):
                obj=self.js_object_new();self.js_object_set_prototype(obj,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
                for key,item in value: self.js_object_define_data(obj,Text.from_string(key),materialize(item,depth+1))
                return DynamicValue(Type('jsobject'),obj)
            if isinstance(value,list):
                obj=self.js_array_new()
                for index,item in enumerate(value): self.js_object_define_data(obj,Text.from_string(str(index)),materialize(item,depth+1))
                return DynamicValue(Type('jsobject'),obj)
            fail('INVALID_PROGRAM','JSON parser value')
        result=materialize(parsed,0)
        if reviver_kind!='jsfunction': return result
        root=self.js_object_new();self.js_object_set_prototype(root,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        self.js_object_define_data(root,Text(()),result);walked=0
        def internalize(holder,key,depth):
            nonlocal walked
            walked+=1
            if walked>1000000 or depth>128: fail('RESOURCE_LIMIT','JSON reviver traversal')
            current=self.js_object_get_property_receiver(holder,key,DynamicValue(Type('jsobject'),holder));kind,ref=self._js_value(current)
            if kind in ('jsobject','jsfunction'):
                objref=self.js_property_base(current);obj=self._js_object(objref)
                if obj.get('array_exotic'):
                    length=self._js_argument_length(self.js_object_get_property_receiver(objref,DynamicValue(Type('text'),Text.from_string('length')),current))
                    if length>1000000: fail('RESOURCE_LIMIT','JSON reviver length')
                    keys=[DynamicValue(Type('text'),Text.from_string(str(index))) for index in range(length)]
                else:
                    iterator=self.js_keys_iterator(objref);keys=[]
                    while True:
                        member=self.js_iterator_next(iterator)
                        if self.js_iterator_done(iterator): break
                        keys.append(member)
                for member in keys:
                    new_value=internalize(objref,member,depth+1)
                    if self._js_value(new_value)[0]=='jsundefined': self.js_object_delete_property(objref,member)
                    else:
                        try: self.js_object_update_property_data_descriptor(objref,member,new_value,True,True,True,True)
                        except VMThrow as error:
                            if error.type_name!='javascript.TypeError': raise
            return self.js_call(reviver,DynamicValue(Type('jsobject'),holder),[key,current])
        return internalize(root,DynamicValue(Type('text'),Text(())),0)

    def js_json_stringify(self,args):
        undefined=DynamicValue(Type('jsundefined'),None);value=args[0] if args else undefined
        replacer=args[1] if len(args)>1 else undefined;replacer_kind,replacer_raw=self._js_value(replacer)
        replacer_fn=replacer if replacer_kind=='jsfunction' else None;property_list=None
        key=lambda text: DynamicValue(Type('text'),Text.from_string(text))
        if replacer_kind=='jsobject' and self._js_object(replacer_raw).get('array_exotic'):
            length=self._js_argument_length(self.js_object_get_property_receiver(replacer_raw,key('length'),replacer))
            if length>1000000: fail('RESOURCE_LIMIT','JSON replacer length')
            property_list=[];seen=set()
            for index in range(length):
                entry=self.js_object_get_property_receiver(replacer_raw,key(str(index)),replacer);kind,raw=self._js_value(entry)
                if kind=='jsobject':
                    boxed=self._js_object(raw).get('boxed')
                    if boxed is None or self._js_value(boxed)[0] not in ('text','i32','f64'): continue
                elif kind not in ('text','i32','f64'): continue
                name=self.js_primitive_to_string(self.js_to_primitive(entry,'string'))
                if name.units not in seen: seen.add(name.units);property_list.append(DynamicValue(Type('text'),name))
        space=args[2] if len(args)>2 else undefined;space_kind,space_raw=self._js_value(space)
        if space_kind=='jsobject':
            boxed=self._js_object(space_raw).get('boxed')
            if boxed is not None and self._js_value(boxed)[0] in ('i32','f64'):
                space=DynamicValue(Type('f64'),self.js_to_number(space));space_kind='f64';space_raw=space.value
            elif boxed is not None and self._js_value(boxed)[0]=='text':
                space=DynamicValue(Type('text'),self.js_primitive_to_string(self.js_to_primitive(space,'string')));space_kind='text';space_raw=space.value
        if space_kind in ('i32','f64'):
            number=space_raw if space_kind=='i32' else space_raw.to_float()
            gap=(32,)*(0 if math.isnan(number) or number<=0 else 10 if not math.isfinite(number) or number>=10 else math.trunc(number))
        elif space_kind=='text': gap=space_raw.units[:10]
        else: gap=()
        result=[];active=set();visited=0
        def append(units):
            if len(result)+len(units)>1000000: fail('RESOURCE_LIMIT','JSON output length')
            result.extend(units)
        def literal(value): append(tuple(map(ord,value)))
        def quote(text):
            append((34,));i=0
            while i<len(text.units):
                unit=text.units[i]
                if unit in (34,92): append((92,unit))
                elif unit in (8,9,10,12,13): append((92,{8:98,9:116,10:110,12:102,13:114}[unit]))
                elif unit<32 or 0xd800<=unit<=0xdfff and not (0xd800<=unit<=0xdbff and i+1<len(text.units) and 0xdc00<=text.units[i+1]<=0xdfff): literal('\\u%04x'%unit)
                elif 0xd800<=unit<=0xdbff:
                    append((unit,text.units[i+1]));i+=1
                else: append((unit,))
                i+=1
            append((34,))
        def newline(depth):
            if gap: append((10,));append(gap*depth)
        def write(holder,item_key,depth):
            nonlocal visited
            visited+=1
            if visited>1000000 or depth>128: fail('RESOURCE_LIMIT','JSON structure limit')
            item=self.js_object_get_property_receiver(holder,item_key,DynamicValue(Type('jsobject'),holder));kind,raw=self._js_value(item)
            if kind in ('jsobject','jsfunction','bigint'):
                ref=self.js_property_base(item) if kind!='bigint' else self.js_to_object(item)
                hook=self.js_object_get_property_receiver(ref,key('toJSON'),item)
                if self._js_value(hook)[0]=='jsfunction': item=self.js_call(hook,item,[item_key]);kind,raw=self._js_value(item)
            if replacer_fn is not None:
                item=self.js_call(replacer_fn,DynamicValue(Type('jsobject'),holder),[item_key,item]);kind,raw=self._js_value(item)
            if kind=='jsobject':
                obj=self._js_object(raw);boxed=obj.get('boxed')
                if boxed is not None:
                    boxed_kind,boxed_raw=self._js_value(boxed)
                    if boxed_kind in ('i32','f64'): item=DynamicValue(Type('f64'),self.js_to_number(item))
                    elif boxed_kind=='text': item=DynamicValue(Type('text'),self.js_primitive_to_string(self.js_to_primitive(item,'string')))
                    elif boxed_kind in ('bool','bigint'): item=boxed
                    kind,raw=self._js_value(item)
            if kind in ('jsundefined','jsfunction','jssymbol'): return False
            if kind=='jsnull': literal('null');return True
            if kind=='bool': literal('true' if raw else 'false');return True
            if kind=='bigint': raise VMThrow('javascript.TypeError')
            if kind=='i32': literal(str(raw));return True
            if kind=='f64':
                number=raw.to_float();literal('null' if not math.isfinite(number) else js_number_to_string(raw));return True
            if kind=='text': quote(raw);return True
            if kind!='jsobject': fail('UNSUPPORTED_FEATURE','JSON value')
            ref=raw;obj=self._js_object(ref)
            if ref.object_id in active: raise VMThrow('javascript.TypeError')
            active.add(ref.object_id)
            try:
                if obj.get('array_exotic'):
                    length=self._js_argument_length(self.js_object_get_property_receiver(ref,key('length'),item))
                    if length>1000000: fail('RESOURCE_LIMIT','JSON array length')
                    append((91,))
                    for index in range(length):
                        if index: append((44,))
                        newline(depth+1)
                        if not write(ref,key(str(index)),depth+1): literal('null')
                    if length: newline(depth)
                    append((93,))
                else:
                    if property_list is not None: keys=property_list
                    else:
                        iterator=self.js_keys_iterator(ref);keys=[]
                        while True:
                            member=self.js_iterator_next(iterator)
                            if self.js_iterator_done(iterator): break
                            keys.append(member)
                    append((123,));first=True
                    for member in keys:
                        before=len(result)
                        if not first: append((44,))
                        newline(depth+1);quote(member.value);append((58,))
                        if gap: append((32,))
                        if write(ref,member,depth+1): first=False
                        else: del result[before:]
                    if not first: newline(depth)
                    append((125,))
            finally: active.remove(ref.object_id)
            return True
        root=self.js_object_new();self.js_object_set_prototype(root,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        self.js_object_define_data(root,Text(()),value)
        if not write(root,DynamicValue(Type('text'),Text(())),0): return undefined
        return DynamicValue(Type('text'),Text(tuple(result)))

    def js_async_await(self,value,callback,captures):
        if not self._js_async_frames or self._js_active_function!=self._js_async_frames[-1]['active']:
            fail('UNSUPPORTED_FEATURE','JavaScript await outside active async frame')
        self._js_value(value)
        raise JSAsyncSuspension(value,callback,captures)

    def js_async_continue(self,callback,args):
        if not self._js_async_frames or self._js_active_function!=self._js_async_frames[-1]['active']:
            fail('UNSUPPORTED_FEATURE','JavaScript async continuation outside active frame')
        raise JSAsyncTransfer(callback,args)

    def js_async_run(self,promise,callback,active):
        self._js_async_frames.append({'active':active})
        try:
            while True:
                try:
                    result=callback();self._check(Type('dynamic'),result);self.js_promise_settle(promise,'fulfilled',result);break
                except JSAsyncTransfer as transfer:
                    callback=lambda transfer=transfer:transfer.callback(*transfer.args)
                except JSAsyncSuspension as suspension:
                    try: self.js_async_schedule(promise,suspension)
                    except VMThrow as error:
                        reason=self.js_promise_throw_value(error)
                        callback=lambda suspension=suspension,reason=reason:suspension.callback(reason,True,*suspension.captures)
                        continue
                    break
                except VMThrow as error:
                    self.js_promise_settle(promise,'rejected',self.js_promise_throw_value(error));break
        finally: self._js_async_frames.pop()

    def js_async_schedule(self,promise,suspension):
        awaited=self.js_promise_static('resolve',self.js_intrinsic_callable('Promise'),[suspension.value])
        if self._js_promise_reaction_count>=1000000: fail('RESOURCE_LIMIT','JavaScript Promise reactions')
        self._js_promise_reaction_count+=1;reaction=('async',promise,suspension.callback,suspension.captures)
        obj=self._js_object(awaited.value)
        if obj['promise_state']=='pending': obj['promise_reactions'].append(reaction)
        else: self.js_promise_enqueue(('reaction',obj['promise_state'],obj['promise_value'],reaction))

    def js_promise_prototype(self):
        if self._js_promise_prototype is not None: return self._js_promise_prototype
        ref=self.js_object_new();self._js_promise_prototype=ref
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        for name in ('then','catch','finally'):
            builtin=JSBuiltinPlaceholder('Promise.prototype.'+name,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('jsfunction'),builtin),True,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),self.js_intrinsic_callable('Promise'),True,False,True)
        self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('Promise')),True,False,False,True)
        return ref

    def js_promise_constructor(self):
        function=self.js_intrinsic_callable('Promise');raw=function.value
        if raw in self._js_function_backings: return function
        prototype=self.js_promise_prototype();backing=self.js_object_new()
        self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,self.js_function_default_prototype())
        for key,value,writable,configurable in (('length',DynamicValue(Type('i32'),1),False,True),('name',DynamicValue(Type('text'),Text.from_string('Promise')),False,True),('prototype',DynamicValue(Type('jsobject'),prototype),False,False)):
            self.js_object_define_data_descriptor(backing,Text.from_string(key),value,writable,False,configurable)
        for name in ('all','allSettled','any','race','resolve','reject','withResolvers','try'):
            builtin=JSBuiltinPlaceholder('global.Promise.'+name,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_define_data_descriptor(backing,Text.from_string(name),DynamicValue(Type('jsfunction'),builtin),True,False,True)
        getter=JSBuiltinPlaceholder('Promise.species',self._heap_id);self._js_builtin_functions[getter.name]=getter
        self.js_object_update_accessor_value_descriptor(backing,self.js_symbol_well_known('species'),getter=DynamicValue(Type('jsfunction'),getter),setter=DynamicValue(Type('jsundefined'),None),enumerable=False,configurable=True)
        return function

    def js_promise_new(self,prototype=None):
        if prototype is None: prototype=self.js_promise_prototype()
        ref=self.js_object_new();self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),prototype))
        obj=self._js_object(ref);obj['promise_state']='pending';obj['promise_value']=None;obj['promise_reactions']=[]
        return DynamicValue(Type('jsobject'),ref)

    def js_promise_enqueue(self,job):
        if len(self._js_promise_jobs)>=1000000: fail('RESOURCE_LIMIT','JavaScript Promise job queue')
        self._js_promise_jobs.append(job)

    def js_promise_settle(self,promise,state,value):
        obj=self._js_object(promise.value)
        if obj['promise_state']!='pending': return
        if state=='fulfilled':
            kind,raw=self._js_value(value)
            if kind=='jsobject' and raw==promise.value:
                state='rejected';value=self.js_error_from_throw('javascript.TypeError')
            elif kind in ('jsobject','jsfunction'):
                try: then=self.js_object_get_property_receiver(self.js_property_base(value),DynamicValue(Type('text'),Text.from_string('then')),value)
                except VMThrow as error:
                    state='rejected';value=self.js_promise_throw_value(error)
                else:
                    if self._js_value(then)[0]=='jsfunction':
                        self.js_promise_enqueue(('thenable',promise,value,then));return
        obj['promise_state']=state;obj['promise_value']=value
        for reaction in obj['promise_reactions']: self.js_promise_enqueue(('reaction',state,value,reaction))
        obj['promise_reactions']=[]

    def js_promise_resolvers(self,promise):
        once=[False];undefined=DynamicValue(Type('jsundefined'),None)
        def make(state):
            def callback(this,value):
                if not once[0]: once[0]=True;self.js_promise_settle(promise,state,value)
                return undefined
            return self.js_function_new_object(1,callback,(),'strict','',False)
        return make('fulfilled'),make('rejected'),once

    def js_promise_throw_value(self,error):
        value=error.exception_value or error.type_name
        if isinstance(value,DynamicValue): return value
        name=value.type_name if isinstance(value,ExceptionValue) else value
        if isinstance(name,str) and name.startswith('javascript.'): return self.js_error_from_throw(value)
        raise error

    def js_promise_construct(self,args,new_target):
        executor=args[0] if args else DynamicValue(Type('jsundefined'),None)
        if self._js_value(executor)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
        prototype=self._js_constructor_prototype(new_target,self.js_promise_prototype)
        promise=self.js_promise_new(prototype);undefined=DynamicValue(Type('jsundefined'),None)
        resolve,reject,once=self.js_promise_resolvers(promise)
        try: self.js_call(executor,undefined,[resolve,reject])
        except VMThrow as error:
            thrown=error.exception_value or error.type_name
            name=thrown.type_name if isinstance(thrown,ExceptionValue) else thrown
            if not isinstance(thrown,DynamicValue) and not (isinstance(name,str) and name.startswith('javascript.')): raise
            if not once[0]: once[0]=True;self.js_promise_settle(promise,'rejected',self.js_promise_throw_value(error))
        return promise

    def js_promise_capability(self,constructor):
        self._js_require_constructor(constructor)
        if self._js_same_value(constructor,self.js_intrinsic_callable('Promise')):
            promise=self.js_promise_new();resolve,reject,_=self.js_promise_resolvers(promise)
            return promise,resolve,reject
        undefined=DynamicValue(Type('jsundefined'),None);functions=[undefined,undefined]
        def executor(this,resolve,reject):
            if any(self._js_value(value)[0]!='jsundefined' for value in functions): raise VMThrow('javascript.TypeError')
            functions[:]=[resolve,reject]
            return undefined
        executor_value=self.js_function_new_object(2,executor,(),'strict','',False)
        promise=self.js_construct(constructor,[executor_value])
        if any(self._js_value(value)[0]!='jsfunction' for value in functions): raise VMThrow('javascript.TypeError')
        return promise,functions[0],functions[1]

    def js_promise_static(self,method,receiver,args):
        self._js_require_constructor(receiver)
        undefined=DynamicValue(Type('jsundefined'),None)
        if method=='withResolvers':
            promise,resolve,reject=self.js_promise_capability(receiver)
            result=self.js_object_new();self.js_object_set_prototype(result,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
            for key,value in (('promise',promise),('resolve',resolve),('reject',reject)): self.js_object_define_data(result,Text.from_string(key),value)
            return DynamicValue(Type('jsobject'),result)
        if method=='try':
            promise,resolve,reject=self.js_promise_capability(receiver)
            try: result=self.js_call(args[0] if args else undefined,undefined,args[1:])
            except VMThrow as error: self.js_call(reject,undefined,[self.js_promise_throw_value(error)])
            else: self.js_call(resolve,undefined,[result])
            return promise
        if method in ('all','allSettled','any','race'): return self.js_promise_combinator(method,receiver,args[0] if args else undefined)
        if method not in ('resolve','reject'): fail('UNSUPPORTED_FEATURE','JavaScript Promise static method')
        value=args[0] if args else undefined;kind,raw=self._js_value(value)
        if method=='resolve' and kind=='jsobject' and 'promise_state' in self._js_object(raw):
            ctor=self.js_object_get_property_receiver(raw,DynamicValue(Type('text'),Text.from_string('constructor')),value)
            if self._js_same_value(ctor,receiver): return value
        result,resolve,reject=self.js_promise_capability(receiver)
        self.js_call(resolve if method=='resolve' else reject,undefined,[value])
        return result

    def js_promise_combinator(self,method,receiver,iterable):
        promise,cap_resolve,cap_reject=self.js_promise_capability(receiver);undefined=DynamicValue(Type('jsundefined'),None)
        values=self.js_array_new();remaining=[1];index=0;iterator=None
        def finish():
            if remaining[0]!=0: return
            if method=='any':
                error=self.js_object_new();self._js_object(error)['error_object']=True
                self.js_object_set_prototype(error,DynamicValue(Type('jsobject'),self.js_error_prototype('AggregateError')))
                self.js_object_define_data_descriptor(error,Text.from_string('errors'),DynamicValue(Type('jsobject'),values),True,False,True)
                self.js_call(cap_reject,undefined,[DynamicValue(Type('jsobject'),error)])
            elif method!='race': self.js_call(cap_resolve,undefined,[DynamicValue(Type('jsobject'),values)])
        def callback_for(position,rejected,called):
            def callback(this,value):
                if method=='allSettled' or method=='all' and not rejected or method=='any' and rejected:
                    if called[0]: return undefined
                    called[0]=True
                if method=='race' or method=='all' and rejected or method=='any' and not rejected:
                    return self.js_call(cap_reject if rejected else cap_resolve,undefined,[value])
                else:
                    if method=='allSettled':
                        record=self.js_object_new();self.js_object_set_prototype(record,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
                        self.js_object_define_data(record,Text.from_string('status'),DynamicValue(Type('text'),Text.from_string('rejected' if rejected else 'fulfilled')))
                        self.js_object_define_data(record,Text.from_string('reason' if rejected else 'value'),value)
                        value=DynamicValue(Type('jsobject'),record)
                    self.js_object_define_data(values,Text.from_string(str(position)),value);remaining[0]-=1;finish()
                return undefined
            return self.js_function_new_object(1,callback,(),'strict','',False)
        try:
            resolve=self.js_object_get_property_receiver(self.js_property_base(receiver),DynamicValue(Type('text'),Text.from_string('resolve')),receiver)
            if self._js_value(resolve)[0]!='jsfunction': raise VMThrow('javascript.TypeError')
            kind,raw=self._js_value(iterable)
            if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
            source=self._js_function_own_backing(iterable) if kind=='jsfunction' else raw if kind=='jsobject' else self.js_to_object(iterable)
            method_value=self.js_object_get_property_receiver(source,self.js_symbol_iterator(),iterable)
            iterator_value=self.js_call(method_value,iterable,[])
            if self._js_value(iterator_value)[0]=='jsfunction': fail('UNSUPPORTED_FEATURE','function-valued JavaScript iterator object')
            iterator=self.js_iterator_from_object(self.js_require_object(iterator_value))
            while True:
                item=self.js_iterator_next(iterator)
                if self.js_iterator_done(iterator): break
                try:
                    if index>=1000000: fail('RESOURCE_LIMIT','JavaScript Promise iterable limit')
                    self.js_object_define_data(values,Text.from_string(str(index)),undefined)
                    remaining[0]+=1;called=[False]
                    next_promise=self.js_call(resolve,receiver,[item])
                    then=self.js_object_get_property_receiver(self.js_property_base(next_promise),DynamicValue(Type('text'),Text.from_string('then')),next_promise)
                    on_fulfilled=cap_resolve if method in ('race','any') else callback_for(index,False,called)
                    on_rejected=cap_reject if method in ('race','all') else callback_for(index,True,called)
                    self.js_call(then,next_promise,[on_fulfilled,on_rejected])
                    index+=1
                except VMThrow:
                    try: self.js_iterator_close(iterator)
                    except VMThrow: pass
                    raise
            remaining[0]-=1;finish()
        except VMThrow as error: self.js_call(cap_reject,undefined,[self.js_promise_throw_value(error)])
        return promise

    def js_promise_method(self,method,receiver,args):
        kind,ref=self._js_value(receiver);undefined=DynamicValue(Type('jsundefined'),None)
        if method=='catch':
            if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            then=self.js_object_get_property_receiver(self.js_property_base(receiver),DynamicValue(Type('text'),Text.from_string('then')),receiver)
            return self.js_call(then,receiver,[undefined,args[0] if args else undefined])
        if method=='then' and (kind!='jsobject' or 'promise_state' not in self._js_object(ref)): raise VMThrow('javascript.TypeError')
        if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        base=self.js_property_base(receiver)
        constructor=self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('constructor')),receiver);ck,_=self._js_value(constructor)
        species=self.js_intrinsic_callable('Promise')
        if ck!='jsundefined':
            if ck not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            candidate=self.js_object_get_property_receiver(self.js_property_base(constructor),self.js_symbol_well_known('species'),constructor)
            if self._js_value(candidate)[0] not in ('jsnull','jsundefined'):
                self._js_require_constructor(candidate);species=candidate
        if method=='finally':
            on_finally=args[0] if args else undefined
            then=self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('then')),receiver)
            if self._js_value(on_finally)[0]!='jsfunction': return self.js_call(then,receiver,[on_finally,on_finally])
            def wrap(rejected):
                def callback(this,value):
                    result=self.js_call(on_finally,undefined,[])
                    resolved=self.js_promise_static('resolve',species,[result])
                    def thunk(this2,ignored):
                        if rejected: raise VMThrow(value)
                        return value
                    continuation=self.js_function_new_object(1,thunk,(),'strict','',False)
                    resolved_then=self.js_object_get_property_receiver(self.js_property_base(resolved),DynamicValue(Type('text'),Text.from_string('then')),resolved)
                    return self.js_call(resolved_then,resolved,[continuation])
                return self.js_function_new_object(1,callback,(),'strict','',False)
            return self.js_call(then,receiver,[wrap(False),wrap(True)])
        target,resolve,reject=self.js_promise_capability(species)
        if self._js_promise_reaction_count>=1000000: fail('RESOURCE_LIMIT','JavaScript Promise reactions')
        self._js_promise_reaction_count+=1
        reaction=('then',args[0] if args else undefined,args[1] if len(args)>1 else undefined,resolve,reject)
        obj=self._js_object(ref)
        if obj['promise_state']=='pending': obj['promise_reactions'].append(reaction)
        else: self.js_promise_enqueue(('reaction',obj['promise_state'],obj['promise_value'],reaction))
        return target

    def js_promise_drain(self,limit):
        if type(limit) is not int or not 0<=limit<=1000000: fail('INVALID_PROGRAM','JavaScript Promise drain limit')
        count=0;undefined=DynamicValue(Type('jsundefined'),None)
        while count<limit and self._js_promise_jobs:
            job=self._js_promise_jobs.popleft();count+=1
            if job[0]=='thenable':
                _,promise,value,then=job;resolve,reject,once=self.js_promise_resolvers(promise)
                try: self.js_call(then,value,[resolve,reject])
                except VMThrow as error:
                    thrown=error.exception_value or error.type_name
                    name=thrown.type_name if isinstance(thrown,ExceptionValue) else thrown
                    if not isinstance(thrown,DynamicValue) and not (isinstance(name,str) and name.startswith('javascript.')): raise
                    if not once[0]: once[0]=True;self.js_promise_settle(promise,'rejected',self.js_promise_throw_value(error))
                continue
            _,state,value,reaction=job;self._js_promise_reaction_count-=1
            if reaction[0]=='async_generator':
                if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired async generator frame')
                reaction[1](state,value)
                continue
            if reaction[0]=='async':
                _,promise,callback,captures=reaction;previous=self._js_active_function;self._js_active_function=None
                try: self.js_async_run(promise,lambda:callback(value,state=='rejected',*captures),None)
                finally: self._js_active_function=previous
                continue
            _,fulfilled,rejected,resolve,reject=reaction;handler=fulfilled if state=='fulfilled' else rejected
            if self._js_value(handler)[0]!='jsfunction': self.js_call(resolve if state=='fulfilled' else reject,undefined,[value]);continue
            try: result=self.js_call(handler,undefined,[value])
            except VMThrow as error: self.js_call(reject,undefined,[self.js_promise_throw_value(error)])
            else: self.js_call(resolve,undefined,[result])
        return count

    _JS_MATH_METHODS=('abs','acos','acosh','asin','asinh','atan','atanh','atan2','ceil','cbrt','expm1','clz32','cos','cosh','exp','floor','fround','hypot','imul','log','log1p','log2','log10','max','min','pow','random','round','sign','sin','sinh','sqrt','tan','tanh','trunc','f16round')
    _JS_MATH_CONSTANTS=(('E',2.718281828459045),('LN10',2.302585092994046),('LN2',0.6931471805599453),('LOG10E',0.4342944819032518),('LOG2E',1.4426950408889634),('PI',3.141592653589793),('SQRT1_2',0.7071067811865476),('SQRT2',1.4142135623730951))
    def js_math_object(self):
        if self._js_math_object is not None: return self._js_math_object
        ref=self.js_object_new();value=DynamicValue(Type('jsobject'),ref);self._js_math_object=value
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        for name in self._JS_MATH_METHODS[:-1]:
            builtin=JSBuiltinPlaceholder('global.Math.'+name,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('jsfunction'),builtin),True,False,True)
        for name,number in self._JS_MATH_CONSTANTS:
            self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('f64'),Float64.from_float(number)),False,False,False)
        name='f16round';builtin=JSBuiltinPlaceholder('global.Math.'+name,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
        self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('jsfunction'),builtin),True,False,True)
        self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known('toStringTag'),DynamicValue(Type('text'),Text.from_string('Math')),True,False,False,True)
        return value

    def js_math_call(self,name,args):
        if name not in ('abs','floor','ceil','trunc','sign','min','max','imul','clz32','round','sqrt','pow','fround','hypot'): fail('UNSUPPORTED_FEATURE','JavaScript Math method')
        undefined=DynamicValue(Type('jsundefined'),None)
        if name in ('min','max'):
            result=math.inf if name=='min' else -math.inf;is_nan=False
            for arg in args:
                number=self.js_to_number(arg).to_float()
                if math.isnan(number): is_nan=True
                elif number<result if name=='min' else number>result: result=number
                elif number==0 and result==0:
                    if name=='min' and math.copysign(1,number)<0 or name=='max' and math.copysign(1,number)>0: result=number
            return DynamicValue(Type('f64'),Float64.from_float(float('nan') if is_nan else result))
        if name=='hypot':
            values=[self.js_to_number(arg).to_float() for arg in args]
            if any(math.isinf(value) for value in values): result=math.inf
            elif any(math.isnan(value) for value in values): result=float('nan')
            else:
                nonzero=[abs(value) for value in values if value!=0]
                if len(nonzero)>1: fail('UNSUPPORTED_FEATURE','JavaScript Math.hypot rounding')
                result=nonzero[0] if nonzero else 0.0
            return DynamicValue(Type('f64'),Float64.from_float(result))
        value=self.js_to_number(args[0] if args else undefined);number=value.to_float()
        if name=='pow':
            exponent=self.js_to_number(args[1] if len(args)>1 else undefined).to_float()
            if exponent==0: result=1.0
            elif exponent==1: result=number
            elif exponent==2: result=number*number
            else: fail('UNSUPPORTED_FEATURE','JavaScript Math.pow rounding')
            return DynamicValue(Type('f64'),Float64.from_float(result))
        if name=='sqrt':
            result=float('nan') if number<0 else math.sqrt(number)
            return DynamicValue(Type('f64'),Float64.from_float(result))
        if name=='fround':
            try: result=struct.unpack('>f',struct.pack('>f',number))[0]
            except OverflowError: result=math.copysign(math.inf,number)
            return DynamicValue(Type('f64'),Float64.from_float(result))
        if name=='round':
            if math.isfinite(number) and number!=0 and abs(number)<2**52:
                lower=math.floor(number);rounded=lower+(number-lower>=0.5)
                number=math.copysign(0.0,number) if rounded==0 else float(rounded)
            return DynamicValue(Type('f64'),Float64.from_float(number))
        if name=='imul':
            first=js_to_int32(value);second=js_to_int32(self.js_to_number(args[1] if len(args)>1 else undefined));product=(first*second)&0xffffffff
            return DynamicValue(Type('i32'),product-(1<<32) if product>=1<<31 else product)
        if name=='clz32':
            integer=js_to_int32(value)&0xffffffff;return DynamicValue(Type('i32'),32-integer.bit_length())
        if name=='abs': number=abs(number)
        elif name=='sign': number=number if math.isnan(number) or number==0 else math.copysign(1.0,number)
        elif math.isfinite(number) and number!=0:
            rounded=math.floor(number) if name=='floor' else math.ceil(number) if name=='ceil' else math.trunc(number)
            number=math.copysign(0.0,number) if rounded==0 else float(rounded)
        return DynamicValue(Type('f64'),Float64.from_float(number))

    def js_regexp_prototype(self):
        if self._js_regexp_prototype is not None: return self._js_regexp_prototype
        ref=self.js_object_new();self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        self._js_regexp_prototype=ref;obj=self._js_object(ref);obj['regexp_prototype']=True
        for name in ('exec','test','toString'):
            builtin=JSBuiltinPlaceholder('RegExp.prototype.'+name,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_define_data_descriptor(ref,Text.from_string(name),DynamicValue(Type('jsfunction'),builtin),True,False,True)
        for name in ('source','flags','global','sticky','hasIndices','ignoreCase','multiline','dotAll','unicode','unicodeSets'):
            builtin=JSBuiltinPlaceholder('RegExp.prototype.get.'+name,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_update_accessor_value_descriptor(ref,DynamicValue(Type('text'),Text.from_string(name)),getter=DynamicValue(Type('jsfunction'),builtin),setter=DynamicValue(Type('jsundefined'),None),enumerable=False,configurable=True)
        for symbol in ('match','matchAll','replace','search','split'):
            builtin=JSBuiltinPlaceholder('RegExp.prototype.symbol.'+symbol,self._heap_id);self._js_builtin_functions[builtin.name]=builtin
            self.js_object_update_property_data_descriptor(ref,self.js_symbol_well_known(symbol),DynamicValue(Type('jsfunction'),builtin),True,True,False,True)
        self.js_object_define_data_descriptor(ref,Text.from_string('constructor'),self.js_intrinsic_callable('RegExp'),True,False,True)
        return ref

    def js_regexp_constructor(self):
        function=self.js_intrinsic_callable('RegExp');raw=function.value
        if raw in self._js_function_backings: return function
        prototype=self.js_regexp_prototype();backing=self.js_object_new()
        self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,self.js_function_default_prototype())
        for key,value,writable,configurable in (('length',DynamicValue(Type('i32'),2),False,True),('name',DynamicValue(Type('text'),Text.from_string('RegExp')),False,True),('prototype',DynamicValue(Type('jsobject'),prototype),False,False)):
            self.js_object_define_data_descriptor(backing,Text.from_string(key),value,writable,False,configurable)
        getter=JSBuiltinPlaceholder('RegExp.species',self._heap_id);self._js_builtin_functions[getter.name]=getter
        self.js_object_update_accessor_value_descriptor(backing,self.js_symbol_well_known('species'),getter=DynamicValue(Type('jsfunction'),getter),setter=DynamicValue(Type('jsundefined'),None),enumerable=False,configurable=True)
        return function

    def _js_regexp_compile(self,pattern):
        units=pattern.units
        special=(40,41,42,43,46,63,91,92,93,94,123,124,125,36)
        if not any(unit in special for unit in units): return None
        if len(units)>256: fail('RESOURCE_LIMIT','JavaScript RegExp pattern limit')
        parts=[];stack=[];captures=0;quantifiers=0;can_quantify=False;i=0
        def unsupported(): fail('UNSUPPORTED_FEATURE','JavaScript RegExp pattern syntax')
        while i<len(units):
            ch=units[i];i+=1
            if ch==40:
                captures+=1
                if captures>50: fail('RESOURCE_LIMIT','JavaScript RegExp capture limit')
                stack.append(ch);parts.append('(');can_quantify=False
            elif ch==41:
                if not stack: unsupported()
                stack.pop();parts.append(')');can_quantify=False
            elif ch in (42,43,63,123):
                if not can_quantify: unsupported()
                quantifiers+=1
                if quantifiers>1: unsupported()
                if ch==123:
                    begin=i
                    while i<len(units) and 48<=units[i]<=57: i+=1
                    if begin==i: unsupported()
                    lower=int(''.join(map(chr,units[begin:i])))
                    upper=lower
                    if i<len(units) and units[i]==44:
                        i+=1;begin=i
                        while i<len(units) and 48<=units[i]<=57: i+=1
                        upper=None if begin==i else int(''.join(map(chr,units[begin:i])))
                    if i>=len(units) or units[i]!=125: unsupported()
                    i+=1
                    if lower>1000 or upper is not None and upper>1000: fail('RESOURCE_LIMIT','JavaScript RegExp quantifier limit')
                    if upper is not None and upper<lower: unsupported()
                    quantifier='{'+str(lower)+('' if upper==lower else ','+('' if upper is None else str(upper)))+'}'
                else: quantifier=chr(ch)
                if i<len(units) and units[i]==63: quantifier+='?';i+=1
                parts.append(quantifier);can_quantify=False
            elif ch==124: parts.append('|');can_quantify=False
            elif ch==92:
                if i>=len(units): unsupported()
                escape=units[i];i+=1
                classes={100:r'[0-9]',68:r'[^0-9]',119:r'[A-Za-z0-9_]',87:r'[^A-Za-z0-9_]',115:r'[\x09-\x0d\x20\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]',83:r'[^\x09-\x0d\x20\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]'}
                if escape not in classes: unsupported()
                parts.append(classes[escape]);can_quantify=True
            elif ch==46: parts.append('[^\n\r\u2028\u2029]');can_quantify=True
            elif ch in (94,36): parts.append('\\A' if ch==94 else '\\Z');can_quantify=False
            elif ch==91:
                neg=i<len(units) and units[i]==94
                if neg: i+=1
                chars=[]
                while i<len(units) and units[i]!=93:
                    first=units[i];i+=1
                    if first>127 or first in (45,91,92): unsupported()
                    if i<len(units) and units[i]==45:
                        i+=1
                        if i>=len(units) or units[i] in (45,91,92,93) or units[i]>127 or first>units[i]: unsupported()
                        chars.append('\\x%02x-\\x%02x' % (first,units[i]));i+=1
                    else: chars.append('\\x%02x' % first)
                if i>=len(units) or not chars: unsupported()
                i+=1;parts.append('['+('^' if neg else '')+''.join(chars)+']');can_quantify=True
            elif ch in (93,125): unsupported()
            else: parts.append(re.escape(chr(ch)));can_quantify=True
        if stack: unsupported()
        return re.compile(''.join(parts))

    def js_regexp_create(self,pattern,flags,prototype=None):
        self._check(Type('text'),pattern)
        if not isinstance(flags,str): fail('INVALID_PROGRAM','JavaScript RegExp flags')
        if any(flag not in 'dgimsuvy' for flag in flags) or len(set(flags))!=len(flags) or 'u' in flags and 'v' in flags: raise VMThrow('javascript.SyntaxError')
        if any(flag not in 'gy' for flag in flags): fail('UNSUPPORTED_FEATURE','JavaScript RegExp flags')
        compiled=self._js_regexp_compile(pattern)
        ref=self.js_object_new();obj=self._js_object(ref);obj['regexp_pattern']=pattern;obj['regexp_compiled']=compiled;obj['regexp_flags']=''.join(flag for flag in 'gy' if flag in flags)
        self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),self.js_regexp_prototype() if prototype is None else prototype))
        self.js_object_define_data_descriptor(ref,Text.from_string('lastIndex'),DynamicValue(Type('i32'),0),True,False,False)
        return DynamicValue(Type('jsobject'),ref)

    def js_regexp_construct(self,args,new_target):
        undefined=DynamicValue(Type('jsundefined'),None);pattern=args[0] if args else undefined;flags=args[1] if len(args)>1 else undefined
        kind,raw=self._js_value(pattern)
        if kind=='jsobject' and 'regexp_pattern' in self._js_object(raw): fail('UNSUPPORTED_FEATURE','RegExp from existing RegExp')
        if kind in ('jsobject','jsfunction'):
            match=self.js_object_get_property_receiver(self.js_property_base(pattern),self.js_symbol_well_known('match'),pattern)
            if self.js_truthy(match): fail('UNSUPPORTED_FEATURE','RegExp from regexp-like pattern')
        text=Text(()) if kind=='jsundefined' else self.js_primitive_to_string(self.js_to_primitive(pattern,'string'))
        flag_text=Text(()) if self._js_value(flags)[0]=='jsundefined' else self.js_primitive_to_string(self.js_to_primitive(flags,'string'))
        prototype=self._js_constructor_prototype(new_target,self.js_regexp_prototype)
        return self.js_regexp_create(text,''.join(map(chr,flag_text.units)),prototype)

    def js_regexp_call(self,name,receiver,args):
        undefined=DynamicValue(Type('jsundefined'),None);kind,raw=self._js_value(receiver);method=name[len('RegExp.prototype.'):]
        if method in ('symbol.match','symbol.search','symbol.replace','symbol.split'): return self.js_regexp_symbol(method[7:],receiver,args)
        if method.startswith('symbol.'): fail('UNSUPPORTED_FEATURE','RegExp symbol protocol')
        if method=='toString':
            if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            ref=self.js_property_base(receiver);key=lambda name:DynamicValue(Type('text'),Text.from_string(name))
            source=self.js_primitive_to_string(self.js_to_primitive(self.js_object_get_property_receiver(ref,key('source'),receiver),'string'))
            flags=self.js_primitive_to_string(self.js_to_primitive(self.js_object_get_property_receiver(ref,key('flags'),receiver),'string'))
            return DynamicValue(Type('text'),Text((47,)+source.units+(47,)+flags.units))
        if method=='get.flags':
            if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            ref=self.js_property_base(receiver);out=[]
            for key,flag in (('hasIndices','d'),('global','g'),('ignoreCase','i'),('multiline','m'),('dotAll','s'),('unicode','u'),('unicodeSets','v'),('sticky','y')):
                if self.js_truthy(self.js_object_get_property_receiver(ref,DynamicValue(Type('text'),Text.from_string(key)),receiver)): out.append(ord(flag))
            return DynamicValue(Type('text'),Text(tuple(out)))
        if method=='test':
            if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            text=self.js_primitive_to_string(self.js_to_primitive(args[0] if args else undefined,'string'))
            exec_method=self.js_object_get_property_receiver(self.js_property_base(receiver),DynamicValue(Type('text'),Text.from_string('exec')),receiver)
            if self._js_value(exec_method)[0]=='jsfunction':
                result=self.js_call(exec_method,receiver,[DynamicValue(Type('text'),text)]);result_kind,_=self._js_value(result)
                if result_kind=='jsnull': return DynamicValue(Type('bool'),False)
                if result_kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                return DynamicValue(Type('bool'),True)
            return DynamicValue(Type('bool'),self._js_value(self.js_regexp_exec(receiver,text))[0]!='jsnull')
        if kind!='jsobject': raise VMThrow('javascript.TypeError')
        obj=self._js_object(raw);is_proto=obj.get('regexp_prototype',False)
        if method.startswith('get.'):
            property_name=method[4:]
            if is_proto: pattern=Text(());flags=''
            elif 'regexp_pattern' in obj: pattern=obj['regexp_pattern'];flags=obj['regexp_flags']
            else: raise VMThrow('javascript.TypeError')
            if property_name=='source':
                if not pattern.units: return DynamicValue(Type('text'),Text.from_string('(?:)'))
                escaped=[]
                for unit in pattern.units:
                    escaped.extend((92,47) if unit==47 else (92,110) if unit==10 else (92,114) if unit==13 else tuple(map(ord,'\\u2028')) if unit==0x2028 else tuple(map(ord,'\\u2029')) if unit==0x2029 else (unit,))
                return DynamicValue(Type('text'),Text(tuple(escaped)))
            if is_proto: return undefined
            return DynamicValue(Type('bool'),property_name=='global' and 'g' in flags or property_name=='sticky' and 'y' in flags)
        if method == 'exec':
            text=self.js_primitive_to_string(self.js_to_primitive(args[0] if args else undefined,'string'))
            return self.js_regexp_exec(receiver,text)
        fail('UNSUPPORTED_FEATURE','JavaScript RegExp method')

    def js_regexp_exec_abstract(self,receiver,text):
        ref=self.js_property_base(receiver);key=DynamicValue(Type('text'),Text.from_string('exec'))
        method=self.js_object_get_property_receiver(ref,key,receiver)
        if self._js_value(method)[0]=='jsfunction':
            result=self.js_call(method,receiver,[DynamicValue(Type('text'),text)]);kind,_=self._js_value(result)
            if kind not in ('jsnull','jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            return result
        return self.js_regexp_exec(receiver,text)

    def js_regexp_symbol(self,method,receiver,args):
        kind,_=self._js_value(receiver)
        if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        undefined=DynamicValue(Type('jsundefined'),None);ref=self.js_property_base(receiver)
        text=self.js_primitive_to_string(self.js_to_primitive(args[0] if args else undefined,'string'))
        key=lambda name:DynamicValue(Type('text'),Text.from_string(name))
        last=key('lastIndex');zero=DynamicValue(Type('i32'),0)
        def get(k): return self.js_object_get_property_receiver(ref,k,receiver)
        def set_last(value):
            if not self.js_object_set_property_receiver(ref,last,value,receiver): raise VMThrow('javascript.TypeError')
        if method=='replace': return self.js_regexp_replace(receiver,text,args[1] if len(args)>1 else undefined)
        if method=='split': return self.js_regexp_split(receiver,text,args[1] if len(args)>1 else undefined)
        if method=='search':
            previous=get(last)
            if not self._js_same_value(previous,zero): set_last(zero)
            result=self.js_regexp_exec_abstract(receiver,text);current=get(last)
            if not self._js_same_value(current,previous): set_last(previous)
            if self._js_value(result)[0]=='jsnull': return DynamicValue(Type('i32'),-1)
            return self.js_object_get_property_receiver(self.js_property_base(result),key('index'),result)
        flags=self.js_primitive_to_string(self.js_to_primitive(get(key('flags')),'string')).units
        if 103 not in flags: return self.js_regexp_exec_abstract(receiver,text)
        full_unicode=117 in flags or 118 in flags;set_last(zero);out=self.js_array_new();count=0
        while True:
            if count>=1000000: fail('RESOURCE_LIMIT','JavaScript RegExp match count')
            result=self.js_regexp_exec_abstract(receiver,text)
            if self._js_value(result)[0]=='jsnull': return DynamicValue(Type('jsnull'),None) if count==0 else DynamicValue(Type('jsobject'),out)
            item=self.js_object_get_property_receiver(self.js_property_base(result),key('0'),result)
            matched=self.js_primitive_to_string(self.js_to_primitive(item,'string'))
            self.js_object_define_data(out,Text.from_string(str(count)),DynamicValue(Type('text'),matched));count+=1
            if not matched.units:
                index=self._js_argument_length(get(last));advance=1
                if full_unicode and index+1<len(text.units) and 0xd800<=text.units[index]<=0xdbff and 0xdc00<=text.units[index+1]<=0xdfff: advance=2
                set_last(self._js_array_number(index+advance))

    def js_regexp_split(self,receiver,text,limit_value):
        kind,raw=self._js_value(receiver);undefined=DynamicValue(Type('jsundefined'),None)
        if kind!='jsobject' or 'regexp_pattern' not in self._js_object(raw): fail('UNSUPPORTED_FEATURE','JavaScript RegExp split receiver')
        key=lambda name:DynamicValue(Type('text'),Text.from_string(name))
        def get(obj,name): return self.js_object_get_property_receiver(self.js_property_base(obj),key(name),obj)
        constructor=get(receiver,'constructor');constructor_kind,_=self._js_value(constructor)
        if constructor_kind!='jsundefined':
            if constructor_kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            constructor=self.js_object_get_property_receiver(self.js_property_base(constructor),self.js_symbol_well_known('species'),constructor)
            if self._js_value(constructor)[0] not in ('jsundefined','jsnull') and not self._js_same_value(constructor,self.js_intrinsic_callable('RegExp')): fail('UNSUPPORTED_FEATURE','JavaScript RegExp split species')
        flags=self.js_primitive_to_string(self.js_to_primitive(get(receiver,'flags'),'string'))
        flags_text=''.join(map(chr,flags.units));flags_text=flags_text if 'y' in flags_text else flags_text+'y'
        match_flag=self.js_object_get_property_receiver(raw,self.js_symbol_well_known('match'),receiver)
        if self._js_value(match_flag)[0]!='jsundefined' and not self.js_truthy(match_flag): fail('UNSUPPORTED_FEATURE','JavaScript RegExp split matcher override')
        source=self.js_primitive_to_string(self.js_to_primitive(get(receiver,'source'),'string'))
        expected=self.js_regexp_call('RegExp.prototype.get.source',receiver,[]).value
        if source.units!=expected.units: fail('UNSUPPORTED_FEATURE','JavaScript RegExp split source override')
        splitter=self.js_regexp_create(self._js_object(raw)['regexp_pattern'],flags_text)
        if self._js_value(limit_value)[0]=='jsundefined': limit=0xffffffff
        else:
            n=self.js_to_number(limit_value).to_float();limit=0 if not math.isfinite(n) or n==0 else math.trunc(n)%0x100000000
        out=self.js_array_new();count=0
        if limit==0: return DynamicValue(Type('jsobject'),out)
        def add(value):
            nonlocal count
            if count>=1000000: fail('RESOURCE_LIMIT','JavaScript RegExp split length')
            self.js_object_define_data(out,Text.from_string(str(count)),value);count+=1
        def set_last(index):
            if not self.js_object_set_property_receiver(splitter.value,key('lastIndex'),self._js_array_number(index),splitter): raise VMThrow('javascript.TypeError')
        if not text.units:
            if self._js_value(self.js_regexp_exec_abstract(splitter,text))[0]=='jsnull': add(DynamicValue(Type('text'),text))
            return DynamicValue(Type('jsobject'),out)
        p=0;q=0;steps=0
        while q<len(text.units):
            steps+=1
            if steps>1000000: fail('RESOURCE_LIMIT','JavaScript RegExp split iterations')
            set_last(q);result=self.js_regexp_exec_abstract(splitter,text)
            if self._js_value(result)[0]=='jsnull': q+=1;continue
            end=min(self._js_argument_length(get(splitter,'lastIndex')),len(text.units))
            if end==p: q+=1;continue
            add(DynamicValue(Type('text'),Text(text.units[p:q])))
            if count==limit: return DynamicValue(Type('jsobject'),out)
            p=end;length=self._js_argument_length(get(result,'length'))
            if length>10001: fail('RESOURCE_LIMIT','JavaScript RegExp capture count')
            for index in range(1,length):
                add(get(result,str(index)))
                if count==limit: return DynamicValue(Type('jsobject'),out)
            q=p
        add(DynamicValue(Type('text'),Text(text.units[p:])))
        return DynamicValue(Type('jsobject'),out)

    def js_regexp_replace(self,receiver,text,replacement):
        undefined=DynamicValue(Type('jsundefined'),None);ref=self.js_property_base(receiver)
        key=lambda name:DynamicValue(Type('text'),Text.from_string(name))
        def get(obj,name): return self.js_object_get_property_receiver(self.js_property_base(obj),key(name),obj)
        def set_last(value):
            if not self.js_object_set_property_receiver(ref,key('lastIndex'),value,receiver): raise VMThrow('javascript.TypeError')
        functional=self._js_value(replacement)[0]=='jsfunction'
        replacement_text=None if functional else self.js_primitive_to_string(self.js_to_primitive(replacement,'string'))
        flags=self.js_primitive_to_string(self.js_to_primitive(get(receiver,'flags'),'string')).units
        global_=103 in flags;unicode=117 in flags or 118 in flags;results=[]
        if global_: set_last(DynamicValue(Type('i32'),0))
        while True:
            if len(results)>=1000000: fail('RESOURCE_LIMIT','JavaScript RegExp replace count')
            result=self.js_regexp_exec_abstract(receiver,text)
            if self._js_value(result)[0]=='jsnull': break
            results.append(result)
            if not global_: break
            matched=self.js_primitive_to_string(self.js_to_primitive(get(result,'0'),'string'))
            if not matched.units:
                index=self._js_argument_length(get(receiver,'lastIndex'));advance=1
                if unicode and index+1<len(text.units) and 0xd800<=text.units[index]<=0xdbff and 0xdc00<=text.units[index+1]<=0xdfff: advance=2
                set_last(self._js_array_number(index+advance))
        out=[];end=0
        def append(units):
            if len(out)+len(units)>1000000: fail('RESOURCE_LIMIT','JavaScript RegExp replacement length')
            out.extend(units)
        for result in results:
            length=self._js_argument_length(get(result,'length'))
            if length>10001: fail('RESOURCE_LIMIT','JavaScript RegExp capture count')
            matched=self.js_primitive_to_string(self.js_to_primitive(get(result,'0'),'string'))
            number=self.js_to_number(get(result,'index')).to_float()
            position=0 if math.isnan(number) or number<=0 else len(text.units) if number>=len(text.units) else math.trunc(number)
            captures=[]
            for i in range(1,length):
                capture=get(result,str(i))
                captures.append(undefined if self._js_value(capture)[0]=='jsundefined' else DynamicValue(Type('text'),self.js_primitive_to_string(self.js_to_primitive(capture,'string'))))
            groups=get(result,'groups')
            if self._js_value(groups)[0]!='jsundefined': fail('UNSUPPORTED_FEATURE','JavaScript named RegExp replacement captures')
            if functional:
                value=self.js_call(replacement,undefined,[DynamicValue(Type('text'),matched)]+captures+[self._js_array_number(position),DynamicValue(Type('text'),text)])
                substitution=self.js_primitive_to_string(self.js_to_primitive(value,'string')).units
            else:
                source=replacement_text.units;built=[];i=0
                def sub(units):
                    if len(built)+len(units)>1000000: fail('RESOURCE_LIMIT','JavaScript RegExp replacement length')
                    built.extend(units)
                while i<len(source):
                    ch=source[i]
                    if ch==36 and i+1<len(source):
                        token=source[i+1]
                        if token==36: sub((36,));i+=2;continue
                        if token==38: sub(matched.units);i+=2;continue
                        if token==96: sub(text.units[:position]);i+=2;continue
                        if token==39: sub(text.units[min(len(text.units),position+len(matched.units)):]);i+=2;continue
                        if 48<=token<=57:
                            num=token-48;consumed=2
                            if i+2<len(source) and 48<=source[i+2]<=57 and 0<num*10+source[i+2]-48<=len(captures): num=num*10+source[i+2]-48;consumed=3
                            if 0<num<=len(captures):
                                cap=captures[num-1]
                                if self._js_value(cap)[0]!='jsundefined': sub(cap.value.units)
                                i+=consumed;continue
                    sub((ch,));i+=1
                substitution=tuple(built)
            if position>=end:
                append(text.units[end:position]);append(substitution);end=position+len(matched.units)
        append(text.units[end:]);return DynamicValue(Type('text'),Text(tuple(out)))

    def js_regexp_exec(self,receiver,text):
        kind,ref=self._js_value(receiver)
        if kind!='jsobject': raise VMThrow('javascript.TypeError')
        obj=self._js_object(ref)
        if 'regexp_pattern' not in obj: raise VMThrow('javascript.TypeError')
        flags=obj['regexp_flags'];key=DynamicValue(Type('text'),Text.from_string('lastIndex'));start=0
        if 'g' in flags or 'y' in flags: start=self._js_argument_length(self.js_object_get_property_receiver(ref,key,receiver))
        source=''.join(map(chr,text.units));pattern=''.join(map(chr,obj['regexp_pattern'].units));compiled=obj['regexp_compiled'];match=None
        if compiled is None:
            position=-1 if start>len(text.units) else start if 'y' in flags and source.startswith(pattern,start) else -1 if 'y' in flags else source.find(pattern,start)
            end=position+len(pattern)
        else:
            if len(text.units)>4096 or len(pattern)*len(text.units)>1000000: fail('RESOURCE_LIMIT','JavaScript RegExp matching limit')
            match=None if start>len(text.units) else compiled.match(source,start) if 'y' in flags else compiled.search(source,start)
            position=-1 if match is None else match.start();end=-1 if match is None else match.end()
        if 'g' in flags or 'y' in flags:
            next_index=0 if position<0 else end
            if not self.js_object_set_property_receiver(ref,key,self._js_array_number(next_index),receiver): raise VMThrow('javascript.TypeError')
        if position<0: return DynamicValue(Type('jsnull'),None)
        result=self.js_array_new();self.js_object_define_data(result,Text.from_string('0'),DynamicValue(Type('text'),Text(text.units[position:end])))
        if match is not None:
            for index in range(1,len(match.groups())+1):
                begin,finish=match.span(index)
                value=DynamicValue(Type('jsundefined'),None) if begin<0 else DynamicValue(Type('text'),Text(text.units[begin:finish]))
                self.js_object_define_data(result,Text.from_string(str(index)),value)
        self.js_object_define_data(result,Text.from_string('index'),self._js_array_number(position));self.js_object_define_data(result,Text.from_string('input'),DynamicValue(Type('text'),text));self.js_object_define_data(result,Text.from_string('groups'),DynamicValue(Type('jsundefined'),None))
        return DynamicValue(Type('jsobject'),result)

    def js_bigint_constructor(self):
        function=self.js_intrinsic_callable('BigInt');raw=function.value
        if raw in self._js_function_backings: return function
        prototype=self._js_primitive_prototype('BigInt')
        backing=self.js_object_new();self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,self.js_function_default_prototype())
        for key,value,writable,configurable in (('length',DynamicValue(Type('i32'),1),False,True),('name',DynamicValue(Type('text'),Text.from_string('BigInt')),False,True),('prototype',DynamicValue(Type('jsobject'),prototype),False,False),('asUintN',self.js_intrinsic_callable('BigInt.asUintN'),True,True),('asIntN',self.js_intrinsic_callable('BigInt.asIntN'),True,True)):
            self.js_object_define_data_descriptor(backing,Text.from_string(key),value,writable,False,configurable)
        return function

    def js_bigint_convert(self,value,*,allow_number=False):
        primitive=self.js_to_primitive(value,'number');kind,raw=self._js_value(primitive)
        if kind=='bigint': result=raw
        elif kind=='bool': result=int(raw)
        elif kind=='text':
            result=self.js_string_to_bigint(raw)
            if result is None: raise VMThrow('javascript.SyntaxError')
        elif allow_number and kind in ('i32','f64'):
            number=float(raw) if kind=='i32' else raw.to_float()
            if not math.isfinite(number) or not number.is_integer(): raise VMThrow('javascript.RangeError')
            result=int(number)
        else: raise VMThrow('javascript.TypeError')
        return bounded_bigint(result,self._js_bigint_limit)

    def js_bigint_as_n(self,signed,args):
        undefined=DynamicValue(Type('jsundefined'),None)
        number=self.js_to_number(args[0] if args else undefined).to_float()
        if math.isnan(number) or number==0: bits=0
        elif not math.isfinite(number): raise VMThrow('javascript.RangeError')
        else:
            bits=math.trunc(number)
            if bits<0 or bits>9007199254740991: raise VMThrow('javascript.RangeError')
        value=self.js_bigint_convert(args[1] if len(args)>1 else undefined)
        if bits==0: result=0
        elif not signed and value>=0 and value.bit_length()<=bits: result=value
        elif signed and (value.bit_length()<bits if value>=0 else (~value).bit_length()<bits): result=value
        else:
            if bits>13600: fail('RESOURCE_LIMIT','JavaScript BigInt width')
            modulus=1<<bits;result=value%modulus
            if signed and result >= (modulus>>1): result-=modulus
        return DynamicValue(Type('bigint'),bounded_bigint(result,self._js_bigint_limit))

    def js_number_format(self,method,receiver,args):
        kind,raw=self._js_value(receiver)
        if kind=='jsobject':
            boxed=self._js_object(raw).get('boxed')
            if boxed is None: raise VMThrow('javascript.TypeError')
            kind,raw=self._js_value(boxed)
        if kind not in ('i32','f64'): raise VMThrow('javascript.TypeError')
        value=float(raw) if kind=='i32' else raw.to_float();bits=Float64.from_float(value)
        absent=not args or self._js_value(args[0])[0]=='jsundefined'
        parameter=0
        if not absent:
            number=self.js_to_number(args[0]).to_float()
            parameter=0 if math.isnan(number) or number==0 else number if math.isinf(number) else math.trunc(number)
        if method=='toFixed' and not 0<=parameter<=100: raise VMThrow('javascript.RangeError')
        if method=='toPrecision' and absent: return DynamicValue(Type('text'),Text.from_string(js_number_to_string(bits)))
        if not math.isfinite(value): return DynamicValue(Type('text'),Text.from_string(js_number_to_string(bits)))
        if method=='toExponential' and not absent and not 0<=parameter<=100 or method=='toPrecision' and not 1<=parameter<=100: raise VMThrow('javascript.RangeError')
        sign='-' if value<0 else '';number=abs(value)
        if method=='toFixed':
            if number>=1e21: result=js_number_to_string(bits)
            else:
                numerator,denominator=number.as_integer_ratio();numerator*=10**parameter
                whole,remainder=divmod(numerator,denominator)
                if remainder*2>=denominator: whole+=1
                digits=str(whole).rjust(parameter+1,'0')
                result=sign+(digits if parameter==0 else digits[:-parameter]+'.'+digits[-parameter:])
            return DynamicValue(Type('text'),Text.from_string(result))
        if number==0.0: exponent=0
        else:
            numerator,denominator=number.as_integer_ratio();exponent=len(str(numerator))-len(str(denominator))
            if exponent>=0 and numerator<denominator*10**exponent or exponent<0 and numerator*10**(-exponent)<denominator: exponent-=1
        if method=='toExponential' and absent:
            source=js_number_to_string(Float64.from_float(number)).lower()
            mantissa,*exp=source.split('e');point=mantissa.find('.');point=len(mantissa) if point<0 else point
            digits=mantissa.replace('.','');leading=len(digits)-len(digits.lstrip('0'));digits=digits.lstrip('0')
            if not digits: digits='0';exponent=0
            else:
                exponent=(int(exp[0]) if exp else point-leading-1);digits=digits.rstrip('0') or '0'
        else:
            precision=parameter+1 if method=='toExponential' else parameter
            numerator,denominator=number.as_integer_ratio();scale=precision-1-exponent
            if scale>=0: numerator*=10**scale
            else: denominator*=10**(-scale)
            rounded,remainder=divmod(numerator,denominator)
            if remainder*2>=denominator: rounded+=1
            if rounded>=10**precision: rounded//=10;exponent+=1
            digits=str(rounded).rjust(precision,'0')
        if method=='toExponential' or exponent<-6 or exponent>=len(digits):
            body=digits[0]+('.'+digits[1:] if len(digits)>1 else '')+'e'+('+' if exponent>=0 else '-')+str(abs(exponent))
        else:
            point=exponent+1
            body='0.'+'0'*(-point)+digits if point<=0 else digits+'0'*(point-len(digits)) if point>=len(digits) else digits[:point]+'.'+digits[point:]
        return DynamicValue(Type('text'),Text.from_string(sign+body))

    def js_parse_number(self,kind,args):
        undefined=DynamicValue(Type('jsundefined'),None);value=args[0] if args else undefined
        text=self.js_primitive_to_string(self.js_to_primitive(value,'string'))
        chars=''.join(map(chr,text.units));start=0
        def whitespace(c):
            unit=ord(c);return 9<=unit<=13 or unit in (32,160,5760,8232,8233,8239,8287,12288,65279) or 8192<=unit<=8202
        while start<len(chars) and whitespace(chars[start]): start+=1
        chars=chars[start:]
        if kind=='parseFloat':
            match=re.match(r'[+-]?(?:Infinity|(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[eE][+-]?[0-9]+)?)',chars)
            number=float('nan') if match is None else float(match.group(0))
            return DynamicValue(Type('f64'),Float64.from_float(number))
        if kind!='parseInt': fail('INVALID_PROGRAM','JavaScript numeric parser')
        radix=js_to_int32(self.js_to_number(args[1] if len(args)>1 else undefined))
        if radix!=0 and not 2<=radix<=36: return DynamicValue(Type('f64'),Float64(0x7ff8000000000000))
        negative=False
        if chars.startswith(('+','-')): negative=chars[0]=='-';chars=chars[1:]
        if radix in (0,16) and chars[:2].lower()=='0x': chars=chars[2:];radix=16
        if radix==0: radix=10
        digits=[]
        for char in chars:
            code=ord(char);digit=code-48 if 48<=code<=57 else code-65+10 if 65<=code<=90 else code-97+10 if 97<=code<=122 else 99
            if digit>=radix: break
            digits.append(char)
        if not digits: return DynamicValue(Type('f64'),Float64(0x7ff8000000000000))
        significant=''.join(digits).lstrip('0')
        if not significant: return DynamicValue(Type('f64'),Float64(0x8000000000000000 if negative else 0))
        if len(significant)>1100: number=float('inf')
        else:
            integer=int(significant,radix)
            try: number=float(integer)
            except OverflowError: number=float('inf')
        return DynamicValue(Type('f64'),Float64.from_float(-number if negative else number))

    def js_scalar_value(self,kind,args):
        if kind=='Boolean': return DynamicValue(Type('bool'),False if not args else self.js_truthy(args[0]))
        if kind!='Number': fail('INVALID_PROGRAM','JavaScript scalar constructor')
        if not args: return DynamicValue(Type('f64'),Float64.from_float(0.0))
        primitive=self.js_to_primitive(args[0],'number');value_kind,raw=self._js_value(primitive)
        if value_kind=='bigint':
            try: number=float(raw)
            except OverflowError: number=float('-inf') if raw<0 else float('inf')
            return DynamicValue(Type('f64'),Float64.from_float(number))
        return DynamicValue(Type('f64'),self.js_to_number(primitive))

    def js_scalar_constructor(self,kind):
        if kind not in ('Number','Boolean'): fail('INVALID_PROGRAM','JavaScript scalar constructor')
        function=self.js_intrinsic_callable(kind);raw=function.value
        if raw in self._js_function_backings: return function
        prototype=self._js_primitive_prototype(kind)
        backing=self.js_object_new();self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,self.js_function_default_prototype())
        if kind=='Number': self._js_object(backing)['number_static_pending']=True
        for key,value,writable,configurable in (('length',DynamicValue(Type('i32'),1),False,True),('name',DynamicValue(Type('text'),Text.from_string(kind)),False,True),('prototype',DynamicValue(Type('jsobject'),prototype),False,False)):
            self.js_object_define_data_descriptor(backing,Text.from_string(key),value,writable,False,configurable)
        if kind=='Number':
            for name in ('isFinite','isInteger','isNaN','isSafeInteger'):
                self.js_object_define_data_descriptor(backing,Text.from_string(name),self.js_intrinsic_callable('Number.'+name),True,False,True)
            for name in ('parseFloat','parseInt'):
                self.js_object_define_data_descriptor(backing,Text.from_string(name),self.js_intrinsic_callable(name),True,False,True)
            for name,bits in (('MAX_VALUE',0x7fefffffffffffff),('MIN_VALUE',1),('NaN',0x7ff8000000000000),('NEGATIVE_INFINITY',0xfff0000000000000),('POSITIVE_INFINITY',0x7ff0000000000000),('MAX_SAFE_INTEGER',0x433fffffffffffff),('MIN_SAFE_INTEGER',0xc33fffffffffffff),('EPSILON',0x3cb0000000000000)):
                self.js_object_define_data_descriptor(backing,Text.from_string(name),DynamicValue(Type('f64'),Float64(bits)),False,False,False)
        return function

    def js_scalar_construct(self,kind,args,new_target):
        value=self.js_scalar_value(kind,args);prototype=self._js_constructor_prototype(new_target,lambda:self._js_primitive_prototype(kind))
        ref=self.js_to_object(value);self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),prototype))
        return DynamicValue(Type('jsobject'),ref)

    def js_string_call(self,args):
        if not args: return DynamicValue(Type('text'),Text(()))
        value=args[0];kind,raw=self._js_value(value)
        if kind=='jssymbol':
            description=self._js_symbols[raw.symbol_id]
            return DynamicValue(Type('text'),Text(tuple(map(ord,'Symbol('))+(description.units if description is not None else ())+(41,)))
        return DynamicValue(Type('text'),self.js_primitive_to_string(self.js_to_primitive(value,'string')))

    def js_string_constructor(self):
        function=self.js_intrinsic_callable('String');raw=function.value
        if raw in self._js_function_backings: return function
        prototype=self._js_primitive_prototype('String')
        backing=self.js_object_new();self._js_function_backings[raw]=backing;self._js_function_backing_values[backing]=function
        self.js_object_set_prototype(backing,self.js_function_default_prototype())
        for key,value,writable,configurable in (('length',DynamicValue(Type('i32'),1),False,True),('name',DynamicValue(Type('text'),Text.from_string('String')),False,True),('prototype',DynamicValue(Type('jsobject'),prototype),False,False),('fromCharCode',self.js_intrinsic_callable('String.fromCharCode'),True,True),('fromCodePoint',self.js_intrinsic_callable('String.fromCodePoint'),True,True),('raw',self.js_intrinsic_callable('String.raw'),True,True)):
            self.js_object_define_data_descriptor(backing,Text.from_string(key),value,writable,False,configurable)
        return function

    def js_string_construct(self,args,new_target):
        value=DynamicValue(Type('text'),Text(())) if not args else DynamicValue(Type('text'),self.js_primitive_to_string(self.js_to_primitive(args[0],'string')))
        prototype=self._js_constructor_prototype(new_target,lambda:self._js_primitive_prototype('String'))
        ref=self.js_to_object(value);self.js_object_set_prototype(ref,DynamicValue(Type('jsobject'),prototype))
        return DynamicValue(Type('jsobject'),ref)

    def _js_primitive_prototype(self,category):
        if category not in ('String','Boolean','Number','BigInt','Symbol'): fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype')
        proto=self._js_primitive_prototypes.get(category)
        if proto is None:
            root=self.js_object_default_prototype()
            if self._dict_key_units+15+(13 if category=='Symbol' else 0)>1000000 or category=='Symbol' and self._js_accessor_units+1>1000000: fail('RESOURCE_LIMIT','JavaScript prototype properties')
            proto=self.js_object_new();p=self._js_object(proto);p['prototype']=root;p['intrinsic']=category
            for name in ('toString','valueOf'):
                key=tuple(map(ord,name));builtin=JSBuiltinPlaceholder(category+'#'+name,self._heap_id)
                self._js_builtin_functions[builtin.name]=builtin;p['properties'][key]=builtin;p['non_enumerable'].add(key)
            self._dict_key_units+=15
            if category=='BigInt':
                constructor_key=Text.from_string('constructor').units;p['properties'][constructor_key]=self.js_intrinsic_callable('BigInt');p['data_descriptors'][constructor_key]=(True,False,True);p['non_enumerable'].add(constructor_key);self._dict_key_units+=len(constructor_key)
            if category in ('Number','Boolean'):
                p['boxed']=DynamicValue(Type('f64'),Float64.from_float(0.0)) if category=='Number' else DynamicValue(Type('bool'),False)
                if category=='Number':
                    for method in ('toFixed','toExponential','toPrecision'):
                        method_key=Text.from_string(method).units;builtin=JSBuiltinPlaceholder('Number.prototype.'+method,self._heap_id);self._js_builtin_functions[builtin.name]=builtin;p['properties'][method_key]=DynamicValue(Type('jsfunction'),builtin);p['data_descriptors'][method_key]=(True,False,True);p['non_enumerable'].add(method_key);self._dict_key_units+=len(method_key)
                constructor_key=Text.from_string('constructor').units;p['properties'][constructor_key]=self.js_intrinsic_callable(category);p['data_descriptors'][constructor_key]=(True,False,True);p['non_enumerable'].add(constructor_key);self._dict_key_units+=len(constructor_key)
            if category=='String':
                p['boxed']=DynamicValue(Type('text'),Text(()))
                for method in ('charAt','at','slice','includes','startsWith','endsWith','indexOf','lastIndexOf','substring','concat','repeat','padStart','padEnd'):
                    text_key=Text.from_string(method).units;builtin=JSBuiltinPlaceholder('String.prototype.'+method,self._heap_id)
                    self._js_builtin_functions[builtin.name]=builtin;p['properties'][text_key]=DynamicValue(Type('jsfunction'),builtin);p['data_descriptors'][text_key]=(True,False,True);p['non_enumerable'].add(text_key);self._dict_key_units+=len(text_key)
                for method in ('trim','trimStart','trimEnd','codePointAt','charCodeAt','split','replace','replaceAll','match','search','toUpperCase','toLowerCase'):
                    text_key=Text.from_string(method).units;builtin=JSBuiltinPlaceholder('String.prototype.'+method,self._heap_id)
                    self._js_builtin_functions[builtin.name]=builtin;p['properties'][text_key]=DynamicValue(Type('jsfunction'),builtin);p['data_descriptors'][text_key]=(True,False,True);p['non_enumerable'].add(text_key);self._dict_key_units+=len(text_key)
                for alias,target in (('trimLeft','trimStart'),('trimRight','trimEnd')):
                    text_key=Text.from_string(alias).units;p['properties'][text_key]=p['properties'][Text.from_string(target).units];p['data_descriptors'][text_key]=(True,False,True);p['non_enumerable'].add(text_key);self._dict_key_units+=len(text_key)
                constructor_key=Text.from_string('constructor').units;p['properties'][constructor_key]=self.js_intrinsic_callable('String');p['data_descriptors'][constructor_key]=(True,False,True);p['non_enumerable'].add(constructor_key);self._dict_key_units+=len(constructor_key)
                length_key=Text.from_string('length').units;p['properties'][length_key]=DynamicValue(Type('i32'),0);p['data_descriptors'][length_key]=(False,False,False);p['non_enumerable'].add(length_key);self._dict_key_units+=len(length_key)
                if self._dict_key_units+1>1000000: fail('RESOURCE_LIMIT','JavaScript symbol property limit')
                symbol=self.js_symbol_iterator().value;method=JSBuiltinPlaceholder('String.prototype.iterator',self._heap_id)
                self._js_builtin_functions[method.name]=method;p['iterator_symbol']=DynamicValue(Type('jsfunction'),method)
                p['symbol_descriptors'][symbol]=(True,False,True);p['symbol_order'].append(None);self._dict_key_units+=1
            if category=='Symbol':
                key=tuple(map(ord,'description'));target=JSReceiverCallableAccessor(lambda receiver:self.js_symbol_description(receiver),(),'strict')
                p['properties'][key]=JSForwardAccessor(target,None);p['non_enumerable'].add(key);self._dict_key_units+=len(key);self._js_accessor_units+=1
                for name,value in (('toPrimitive',DynamicValue(Type('jsfunction'),JSBuiltinPlaceholder('Symbol#toPrimitive',self._heap_id))),('toStringTag',DynamicValue(Type('text'),Text.from_string('Symbol')))):
                    symbol=self.js_symbol_well_known(name).value
                    if name=='toPrimitive': self._js_builtin_functions['Symbol#toPrimitive']=value.value
                    p['symbol_properties'][symbol]=value;p['symbol_descriptors'][symbol]=(False,False,True);p['symbol_order'].append(symbol);self._dict_key_units+=1
            self._js_primitive_prototypes[category]=proto
        return proto
    def js_symbol_description(self,receiver):
        kind,raw=self._js_value(receiver)
        if kind=='jsobject':
            obj=self._js_object(raw);boxed=obj.get('boxed')
            if boxed is None: raise VMThrow('javascript.TypeError')
            kind,raw=self._js_value(boxed)
        if kind!='jssymbol': raise VMThrow('javascript.TypeError')
        desc=self._js_symbols[raw.symbol_id]
        return DynamicValue(Type('jsundefined'),None) if desc is None else DynamicValue(Type('text'),desc)
    def js_property_base(self,value):
        kind,_=self._js_value(value)
        return self._js_function_own_backing(value) if kind=='jsfunction' else self.js_to_object(value)
    def js_to_object(self,value):
        kind,raw=self._js_value(value)
        if kind=='jsobject': return raw
        if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
        category={'text':'String','bool':'Boolean','i32':'Number','f64':'Number','bigint':'BigInt','jssymbol':'Symbol'}.get(kind)
        if category is None: fail('UNSUPPORTED_FEATURE','JavaScript primitive wrapper type')
        keys=[]
        if kind=='text':
            if len(raw.units)+1>1000000: fail('RESOURCE_LIMIT','JavaScript wrapper properties')
            units=sum(len(str(i)) for i in range(len(raw.units)))
            if self._dict_key_units+units+6>1000000: fail('RESOURCE_LIMIT','JavaScript wrapper properties')
            keys=[tuple(map(ord,str(i))) for i in range(len(raw.units))]
        proto=self._js_primitive_prototype(category)
        if kind=='text' and self._dict_key_units+sum(map(len,keys))+6>1000000: fail('RESOURCE_LIMIT','JavaScript wrapper properties')
        ref=self.js_object_new();obj=self._js_object(ref);obj['prototype']=proto;obj['boxed']=value
        if kind=='text':
            length=tuple(map(ord,'length'));obj['properties'][length]=DynamicValue(Type('i32'),len(raw.units));obj['non_enumerable'].add(length)
            obj['data_descriptors'][length]=(False,False,False)
            for i,key in enumerate(keys):
                obj['properties'][key]=DynamicValue(Type('text'),Text((raw.units[i],)));obj['data_descriptors'][key]=(False,True,False)
            self._dict_key_units+=6+sum(map(len,keys))
        return ref
    def _js_check_intrinsic_symbol(self,obj,symbol):
        if obj.get('intrinsic')=='Date': return
        if obj.get('intrinsic')=='Function': return
        if obj.get('intrinsic') is not None:
            known=obj.get('intrinsic') in ('Symbol','Date') and any(item.value==symbol for item in self._js_well_known_symbols.values()) or obj.get('intrinsic') in ('Array','String','Iterator','ArrayIterator','StringIterator') and self._js_well_known_symbols.get('asyncIterator') is not None and symbol==self._js_well_known_symbols['asyncIterator'].value or obj.get('intrinsic') in ('Array','String','Iterator','ArrayIterator','StringIterator') and symbol==self._js_symbol_iterator or obj.get('intrinsic') in ('Array','String') and self._js_well_known_symbols.get('toStringTag') is not None and symbol==self._js_well_known_symbols['toStringTag'].value or obj.get('intrinsic')=='Array' and self._js_well_known_symbols.get('isConcatSpreadable') is not None and symbol==self._js_well_known_symbols['isConcatSpreadable'].value or obj.get('intrinsic') in ('String','Boolean','Number','BigInt') and self._js_well_known_symbols.get('toPrimitive') is not None and symbol==self._js_well_known_symbols['toPrimitive'].value or obj.get('intrinsic') in ('String','Boolean','Number','BigInt') and any(self._js_well_known_symbols.get(name) is not None and symbol==self._js_well_known_symbols[name].value for name in ('split','replace','match','search'))
            if not known: fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype symbol')
    def _js_check_symbol_mutation(self,obj,symbol):
        if obj.get('boxed') is not None: fail('UNSUPPORTED_FEATURE','JavaScript wrapper symbol mutation')
        self._js_check_intrinsic_symbol(obj,symbol)
    def _js_reject_wrapper_mutation(self,obj):
        if obj.get('boxed') is not None or obj.get('intrinsic') not in (None,'Date'): fail('UNSUPPORTED_FEATURE','JavaScript wrapper mutation or descriptor')
    def _js_wrapper_key_is_fixed(self,obj,key):
        boxed=obj.get('boxed')
        if boxed is None or boxed.type.kind!='text': return False
        units=key.units
        if units==tuple(map(ord,'length')): return True
        if not units or len(units)>7 or len(units)>1 and units[0]==48 or any(c<48 or c>57 for c in units): return False
        return int(''.join(map(chr,units)))<len(boxed.value.units)
    def _js_check_wrapper_key_mutation(self,obj,key):
        self._js_guard_pending_object_static(obj,key)
        if obj.get('array_exotic') and (key.units==tuple(map(ord,'length')) or array_index(key.units) is not None): fail('UNSUPPORTED_FEATURE','JavaScript array accessor or generic descriptor')
        if obj.get('intrinsic') in ('Date','Function'): self._js_check_intrinsic_key(obj,key); return
        if obj.get('intrinsic') is not None or self._js_wrapper_key_is_fixed(obj,key): fail('UNSUPPORTED_FEATURE','JavaScript intrinsic or fixed string wrapper descriptor')
    def _js_check_intrinsic_key(self,obj,key):
        kind=obj.get('intrinsic')
        if kind=='Function' and key.units not in obj['properties'] and key.units in {tuple(map(ord,name)) for name in ('caller','arguments','constructor','toString')}: fail('UNSUPPORTED_FEATURE','JavaScript Function.prototype descriptor')
        if kind=='Date' and key.units in obj.get('date_modeled_keys',()): return
        if kind is not None and kind!='Function' and (kind not in PRIMITIVE_PROTOTYPE_KEYS or key.units in PRIMITIVE_PROTOTYPE_KEYS[kind] and key.units not in obj['properties']):
            fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype descriptor')
    def js_object_get_prototype(self,ref):
        if self._js_object(ref).get('async_constructor'): fail('UNSUPPORTED_FEATURE','JavaScript AsyncFunction constructor prototype')
        parent=self._js_object(ref)['prototype'];self._log(('js_prototype_get',ref.object_id))
        return DynamicValue(Type('jsnull'),None) if parent is None else self._js_function_backing_values.get(parent,DynamicValue(Type('jsobject'),parent))
    def js_object_set_prototype(self,ref,value):
        obj=self._js_object(ref)
        if obj.get('async_constructor'): fail('UNSUPPORTED_FEATURE','JavaScript AsyncFunction constructor prototype')
        if obj.get('intrinsic') not in (None,'Date'): fail('UNSUPPORTED_FEATURE','JavaScript intrinsic prototype mutation')
        self._check(Type('dynamic'),value)
        if value.type.kind=='jsnull': parent=None
        elif value.type.kind=='jsobject': parent=value.value;self._js_object(parent)
        elif value.type.kind=='jsfunction': parent=self._js_function_own_backing(value)
        else: raise VMThrow('javascript.TypeError')
        if (ref==self._js_default_prototype or not obj['extensible']) and parent!=obj['prototype']: raise VMThrow('javascript.TypeError')
        cursor=parent
        while cursor is not None:
            if cursor==ref: raise VMThrow('javascript.TypeError')
            cursor=self._js_object(cursor)['prototype']
        self._log(('js_prototype_set',ref.object_id));obj['prototype']=parent
    def js_object_get_iterator_symbol(self,ref):
        self._js_object(ref);cursor=ref
        while cursor is not None:
            obj=self._js_object(cursor)
            if obj.get('intrinsic') not in (None,'Date','Function','Array','String','Iterator','ArrayIterator','StringIterator'): fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype symbol')
            value=obj['iterator_symbol']
            if value is not None:
                self._log(('js_iterator_symbol_get',ref.object_id))
                if isinstance(value,JSForwardAccessor):
                    if value.getter is None: return DynamicValue(Type('jsundefined'),None)
                    if isinstance(value.getter,(JSReceiverCallableAccessor,JSFunctionAccessor)): return value.getter.invoke(self,self._js_function_backing_values.get(ref,DynamicValue(Type('jsobject'),ref)))
                    if ref in self._js_function_backing_values: fail('UNSUPPORTED_FEATURE','legacy accessor function receiver')
                    if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                    return value.getter.invoke(ref)
                return value
            cursor=obj['prototype']
        self._log(('js_iterator_symbol_get',ref.object_id));return DynamicValue(Type('jsundefined'),None)
    def js_object_has_iterator_symbol(self,ref):
        self._js_object(ref);cursor=ref;found=False
        while cursor is not None:
            obj=self._js_object(cursor)
            if obj.get('intrinsic') not in (None,'Date','Function','Array','String','Iterator','ArrayIterator','StringIterator'): fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype symbol')
            if obj['iterator_symbol'] is not None: found=True;break
            cursor=obj['prototype']
        self._log(('js_iterator_symbol_has_inherited',ref.object_id));return found
    def js_object_has_own_iterator_symbol(self,ref):
        obj=self._js_object(ref)
        if obj.get('intrinsic') not in (None,'Date'): fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype symbol')
        self._log(('js_iterator_symbol_has',ref.object_id));return obj['iterator_symbol'] is not None
    def js_object_set_iterator_symbol(self,ref,value):
        obj=self._js_object(ref);self._js_reject_wrapper_mutation(obj);self._check(Type('dynamic'),value);cursor=ref
        while cursor is not None:
            candidate=self._js_object(cursor)
            if candidate.get('intrinsic') not in (None,'Date'): fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype symbol setter')
            descriptor=candidate['iterator_symbol']
            if isinstance(descriptor,JSForwardAccessor):
                self._log(('js_iterator_symbol_set',ref.object_id))
                if descriptor.setter is not None:
                    if isinstance(descriptor.setter,(JSReceiverCallableAccessor,JSFunctionAccessor)): descriptor.setter.invoke(self,DynamicValue(Type('jsobject'),ref),value)
                    else:
                        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                        descriptor.setter.invoke(ref,value)
                return
            if descriptor is not None:
                attrs=candidate['symbol_descriptors'].get(self._js_symbol_iterator)
                if attrs is not None and not attrs[0]: return
                break
            cursor=candidate['prototype']
        if obj['iterator_symbol'] is None and not obj['extensible']: return
        if obj['iterator_symbol'] is None and (len(obj['properties'])+len(obj['symbol_properties'])>=1000000 or self._dict_key_units+1>1000000): fail('RESOURCE_LIMIT','JavaScript symbol property limit')
        self._log(('js_iterator_symbol_set',ref.object_id))
        if obj['iterator_symbol'] is None: self._dict_key_units+=1;obj['symbol_order'].append(None)
        obj['iterator_symbol']=value
    def js_object_define_iterator_symbol(self,ref,value):
        obj=self._js_object(ref);self._js_reject_wrapper_mutation(obj);self._js_require_symbol_reconfigurable(obj,self._js_symbol_iterator);self._check(Type('dynamic'),value);old=obj['iterator_symbol']
        if old is None and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if old is None and (len(obj['properties'])+len(obj['symbol_properties'])>=1000000 or self._dict_key_units+1>1000000): fail('RESOURCE_LIMIT','JavaScript symbol property limit')
        self._log(('js_iterator_symbol_define',ref.object_id))
        if old is None: self._dict_key_units+=1;obj['symbol_order'].append(None)
        elif isinstance(old,JSForwardAccessor): self._js_accessor_units-=_js_accessor_size(old.getter)+_js_accessor_size(old.setter)
        obj['symbol_descriptors'].pop(self._js_symbol_iterator,None);obj['iterator_symbol']=value
    def js_object_define_callable_iterator_accessor(self,ref,mode,callback,captures):
        if mode not in ('get','set') or not callable(callback) or not isinstance(captures,tuple) or len(captures)>64: fail('INVALID_PROGRAM','JavaScript symbol accessor')
        obj=self._js_object(ref);self._js_reject_wrapper_mutation(obj);self._js_require_symbol_reconfigurable(obj,self._js_symbol_iterator);old=obj['iterator_symbol'];fresh=old is None
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])>=1000000 or self._dict_key_units+1>1000000): fail('RESOURCE_LIMIT','JavaScript symbol property limit')
        getter=old.getter if isinstance(old,JSForwardAccessor) else None;setter=old.setter if isinstance(old,JSForwardAccessor) else None
        previous=_js_accessor_size(getter)+_js_accessor_size(setter);target=JSCallableAccessor(callback,captures)
        descriptor=JSForwardAccessor(target if mode=='get' else getter,target if mode=='set' else setter)
        size=_js_accessor_size(descriptor.getter)+_js_accessor_size(descriptor.setter)
        if self._js_accessor_units-previous+size>1000000: fail('RESOURCE_LIMIT','JavaScript accessor limit')
        self._log(('js_iterator_symbol_accessor',ref.object_id,mode));obj['symbol_descriptors'].pop(self._js_symbol_iterator,None);obj['iterator_symbol']=descriptor;self._js_accessor_units+=size-previous
        if fresh: self._dict_key_units+=1;obj['symbol_order'].append(None)
    def js_object_delete_iterator_symbol(self,ref):
        obj=self._js_object(ref);self._js_reject_wrapper_mutation(obj);self._log(('js_iterator_symbol_delete',ref.object_id))
        attrs=obj['symbol_descriptors'].get(self._js_symbol_iterator)
        if attrs is not None and not attrs[2]: return False
        obj['symbol_descriptors'].pop(self._js_symbol_iterator,None)
        old=obj['iterator_symbol']
        if old is not None:
            obj['iterator_symbol']=None;obj['symbol_order'].remove(None);self._dict_key_units-=1
            if isinstance(old,JSForwardAccessor): self._js_accessor_units-=_js_accessor_size(old.getter)+_js_accessor_size(old.setter)
        return True
    def js_primitive_get(self,value,key):
        kind,raw=self._js_value(value);self._check(Type('text'),key)
        if kind=='jsobject': return self.js_object_get(raw,key)
        if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
        if kind in ('bool','i32','f64','bigint') and key.units and len(key.units)<=7 and all(48<=c<=57 for c in key.units) and (len(key.units)==1 or key.units[0]!=48):
            return self.js_primitive_get(DynamicValue(Type('text'),Text(())),key)
        if kind=='text':
            if key.units==tuple(ord(c) for c in 'length'): return DynamicValue(Type('i32'),len(raw.units))
            units=key.units
            if units and all(48<=c<=57 for c in units) and (len(units)==1 or units[0]!=48) and len(units)<=7:
                index=int(''.join(chr(c) for c in units))
                if index<len(raw.units): return DynamicValue(Type('text'),Text((raw.units[index],)))
                if self._js_default_prototype is None or key.units not in self._js_object(self._js_default_prototype)['properties']: return DynamicValue(Type('jsundefined'),None)
                inherited=self._js_object(self._js_default_prototype)['properties'][key.units]
                if isinstance(inherited,DynamicValue): return inherited
        fail('UNSUPPORTED_FEATURE','JavaScript primitive property requires prototype boxing')
    def js_primitive_get_receiver(self,value,key):
        kind,raw=self._js_value(value);self._check(Type('text'),key)
        if kind=='jsobject': return self.js_object_get(raw,key)
        if kind=='jsfunction':
            boxed=DynamicValue(Type('text'),key)
            return self.js_object_get_property_receiver(self._js_function_own_backing(value),boxed,value)
        if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
        category={'text':'String','bool':'Boolean','i32':'Number','f64':'Number','bigint':'BigInt','jssymbol':'Symbol'}.get(kind)
        if category is None: fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype')
        if kind=='text':
            if key.units==tuple(map(ord,'length')): return DynamicValue(Type('i32'),len(raw.units))
            units=key.units
            if units and len(units)<=7 and all(48<=c<=57 for c in units) and (len(units)==1 or units[0]!=48):
                index=int(''.join(map(chr,units)))
                if index<len(raw.units): return DynamicValue(Type('text'),Text((raw.units[index],)))
        return self.js_object_get_receiver(self._js_primitive_prototype(category),key,value)
    def js_primitive_set_receiver(self,receiver,key,value):
        kind,raw=self._js_value(receiver);self._check(Type('text'),key);self._check(Type('dynamic'),value)
        if kind=='jsobject': return self.js_object_set_receiver(raw,key,value,receiver)
        if kind=='jsfunction':
            return self.js_object_set_receiver(self._js_function_own_backing(receiver),key,value,receiver)
        if kind in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
        category={'text':'String','bool':'Boolean','i32':'Number','f64':'Number','bigint':'BigInt','jssymbol':'Symbol'}.get(kind)
        if category is None: fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype')
        if kind=='text':
            if key.units==tuple(map(ord,'length')): return False
            units=key.units
            if units and len(units)<=7 and all(48<=c<=57 for c in units) and (len(units)==1 or units[0]!=48) and int(''.join(map(chr,units)))<len(raw.units): return False
        return self.js_object_set_receiver(self._js_primitive_prototype(category),key,value,receiver)
    def js_require_object(self,value):
        kind,ref=self._js_value(value)
        if kind!='jsobject': raise VMThrow('javascript.TypeError')
        return ref
    def js_async_iterator_open(self,iterable):
        if self._js_value(iterable)[0] in ('jsnull','jsundefined'): raise VMThrow('javascript.TypeError')
        method=self.js_object_get_property_receiver(self.js_property_base(iterable),self.js_symbol_well_known('asyncIterator'),iterable)
        sync=self._js_value(method)[0] in ('jsundefined','jsnull')
        if sync: method=self.js_object_get_property_receiver(self.js_property_base(iterable),self.js_symbol_iterator(),iterable)
        iterator=self.js_call(method,iterable,[])
        if self._js_value(iterator)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        next_method=self.js_object_get_property_receiver(self.js_property_base(iterator),DynamicValue(Type('text'),Text.from_string('next')),iterator)
        if self._js_iterator_key_units+1>1000000: fail('RESOURCE_LIMIT','JavaScript iterator limit')
        identifier=self._js_allocate_id();self._log(('js_async_iterator',identifier));self._js_iterator_key_units+=1
        self._js_iterators[identifier]={'async_record':True,'iterator':iterator,'next_method':next_method,'sync':sync,'done':False}
        return Ref(self._heap_id,identifier)

    def js_async_iterator_record(self,ref):
        self._check(Type('jsiterator'),ref);record=self._js_iterators[ref.object_id]
        if not record.get('async_record'): fail('INVALID_PROGRAM','expected async iterator record')
        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired async iterator frame')
        return record

    def js_async_from_sync_close_preserving(self,iterator):
        try:
            close=self.js_object_get_property_receiver(self.js_property_base(iterator),DynamicValue(Type('text'),Text.from_string('return')),iterator)
            if self._js_value(close)[0] not in ('jsundefined','jsnull'):
                closed=self.js_call(close,iterator,[])
                if self._js_value(closed)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        except VMThrow: pass

    def js_async_iterator_result(self,value,done):
        obj=self.js_object_new();self.js_object_set_prototype(obj,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        self.js_object_define_data(obj,Text.from_string('value'),value);self.js_object_define_data(obj,Text.from_string('done'),DynamicValue(Type('bool'),done))
        return DynamicValue(Type('jsobject'),obj)

    def js_async_from_sync_step(self,record,method):
        promise=self.js_promise_new();undefined=DynamicValue(Type('jsundefined'),None);iterator=record['iterator']
        def rejected(error):
            reason=self.js_promise_throw_value(error)
            if method=='next': self.js_async_from_sync_close_preserving(iterator)
            self.js_promise_settle(promise,'rejected',reason)
        try:
            if method=='next': target=record['next_method']
            else:
                target=self.js_object_get_property_receiver(self.js_property_base(iterator),DynamicValue(Type('text'),Text.from_string('return')),iterator)
                if self._js_value(target)[0] in ('jsundefined','jsnull'):
                    self.js_promise_settle(promise,'fulfilled',self.js_async_iterator_result(undefined,True));return promise
            received=self.js_call(target,iterator,[])
            if self._js_value(received)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            base=self.js_property_base(received)
            done=self.js_truthy(self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('done')),received))
            value=self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('value')),received)
            def settled(status,value):
                if status=='rejected' and not done and method=='next':
                    self.js_async_from_sync_close_preserving(iterator)
                self.js_promise_settle(promise,status,self.js_async_iterator_result(value,done) if status=='fulfilled' else value)
            try: self.js_async_generator_await(value,settled)
            except VMThrow as error: settled('rejected',self.js_promise_throw_value(error))
        except VMThrow as error: rejected(error)
        return promise

    def js_async_iterator_next(self,ref):
        record=self.js_async_iterator_record(ref)
        if record['done']: fail('INVALID_PROGRAM','async iterator already done')
        if record['sync']: return self.js_async_from_sync_step(record,'next')
        try: return self.js_call(record['next_method'],record['iterator'],[])
        except VMThrow:
            record['done']=True;raise

    def js_async_iterator_mark_done(self,ref):
        self.js_async_iterator_record(ref)['done']=True

    def js_async_iterator_unpack(self,ref,value):
        record=self.js_async_iterator_record(ref)
        try:
            if self._js_value(value)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
            base=self.js_property_base(value);done=self.js_truthy(self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('done')),value))
            if done: record['done']=True;return DynamicValue(Type('jsundefined'),None),True
            return self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('value')),value),False
        except VMThrow:
            record['done']=True;raise

    def js_async_iterator_close(self,ref):
        record=self.js_async_iterator_record(ref);undefined=DynamicValue(Type('jsundefined'),None)
        if record['done']: return undefined,False
        record['done']=True
        if record['sync']: return self.js_async_from_sync_step(record,'return'),True
        target=self.js_object_get_property_receiver(self.js_property_base(record['iterator']),DynamicValue(Type('text'),Text.from_string('return')),record['iterator'])
        if self._js_value(target)[0] in ('jsundefined','jsnull'): return undefined,False
        return self.js_call(target,record['iterator'],[]),True

    def js_async_iterator_close_validate(self,value):
        if self._js_value(value)[0] not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')

    def js_iterator_from_object(self,ref):
        self._js_object(ref);next_value=self.js_object_get(ref,Text.from_string('next'));units=1
        if self._js_iterator_key_units+units>1000000: fail('RESOURCE_LIMIT','JavaScript iterator limit')
        identifier=self._js_allocate_id();self._log(('js_user_iterator',ref.object_id));self._js_iterator_key_units+=units
        self._js_iterators[identifier]={'receiver':ref,'next_value':next_value,'done':False};return Ref(self._heap_id,identifier)
    def js_object_set_literal_prototype(self,ref,value):
        self._js_object(ref);kind,_=self._js_value(value)
        if kind in ('jsobject','jsfunction','jsnull'): self.js_object_set_prototype(ref,value)
    def js_object_get(self,ref,key,*,own=False,_depth=0):
        if _depth>128: fail('RESOURCE_LIMIT','JavaScript accessor depth')
        if not isinstance(key,Text): fail('INVALID_PROGRAM','JavaScript property key')
        self._js_object(ref);cursor=ref
        while cursor is not None:
            obj=self._js_object(cursor)
            self._js_check_intrinsic_key(obj,key)
            self._js_arguments_sync(obj,key.units);value=obj['properties'].get(key.units)
            if value is None: self._js_reject_missing_object_static(cursor,key)
            if value is not None:
                self._log(('js_property_get',ref.object_id,key.units))
                if isinstance(value,JSBuiltinPlaceholder): return DynamicValue(Type('jsfunction'),value)
                if isinstance(value,JSProtoAccessor):
                    prototype=self._js_object(ref)['prototype'];return DynamicValue(Type('jsnull'),None) if prototype is None else DynamicValue(Type('jsobject'),prototype)
                if isinstance(value,JSForwardAccessor):
                    if isinstance(value.getter,(JSReceiverCallableAccessor,JSFunctionAccessor)): return value.getter.invoke(self,DynamicValue(Type('jsobject'),ref))
                    if isinstance(value.getter,JSCallableAccessor):
                        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                        return value.getter.invoke(ref)
                    return DynamicValue(Type('jsundefined'),None) if value.getter is None else self.js_object_get(ref,value.getter,_depth=_depth+1)
                return value
            cursor=None if own else obj['prototype']
        self._log(('js_property_get',ref.object_id,key.units));return DynamicValue(Type('jsundefined'),None)
    def js_object_has(self,ref,key,*,own=False):
        if not isinstance(key,Text): fail('INVALID_PROGRAM','JavaScript property key')
        self._js_object(ref);cursor=ref;found=False
        while cursor is not None:
            obj=self._js_object(cursor)
            self._js_check_intrinsic_key(obj,key)
            if key.units in obj['properties']: found=True;break
            self._js_reject_missing_object_static(cursor,key)
            cursor=None if own else obj['prototype']
        self._log(('js_property_has',ref.object_id,key.units,own));return found
    def js_object_set(self,ref,key,value,*,_depth=0):
        if _depth>128: fail('RESOURCE_LIMIT','JavaScript accessor depth')
        if not isinstance(key,Text): fail('INVALID_PROGRAM','JavaScript property key')
        obj=self._js_object(ref)
        if obj.get('array_exotic') or obj.get('arguments_map'): self.js_object_set_receiver(ref,key,value,DynamicValue(Type('jsobject'),ref));return
        self._js_check_wrapper_key_mutation(obj,key);self._check(Type('dynamic'),value);cursor=ref
        while cursor is not None:
            candidate=self._js_object(cursor)
            self._js_check_intrinsic_key(candidate,key)
            descriptor=candidate['properties'].get(key.units)
            if isinstance(descriptor,JSProtoAccessor):
                self._log(('js_property_set',ref.object_id,key.units))
                if value.type.kind in ('jsobject','jsfunction','jsnull'): self.js_object_set_prototype(ref,value)
                return
            if isinstance(descriptor,JSForwardAccessor):
                self._log(('js_property_set',ref.object_id,key.units))
                if isinstance(descriptor.setter,(JSReceiverCallableAccessor,JSFunctionAccessor)): descriptor.setter.invoke(self,DynamicValue(Type('jsobject'),ref),value)
                elif isinstance(descriptor.setter,JSCallableAccessor):
                    if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                    descriptor.setter.invoke(ref,value)
                elif descriptor.setter is not None: self.js_object_set(ref,descriptor.setter,value,_depth=_depth+1)
                return
            if descriptor is not None:
                attrs=candidate['data_descriptors'].get(key.units)
                if attrs is not None and not attrs[0]: return
                break
            cursor=candidate['prototype']
        fresh=key.units not in obj['properties']
        if fresh and not obj['extensible']: return
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+len(key.units)>1000000): fail('RESOURCE_LIMIT','JavaScript property limit')
        self._log(('js_property_set',ref.object_id,key.units));obj['properties'][key.units]=value
        if fresh: self._dict_key_units+=len(key.units)
    def js_object_define_forward_accessor(self,ref,key,mode,field):
        if not isinstance(key,Text) or not isinstance(field,Text) or mode not in ('get','set'): fail('INVALID_PROGRAM','JavaScript accessor descriptor')
        obj=self._js_object(ref);self._js_check_wrapper_key_mutation(obj,key);self._js_require_reconfigurable(obj,key);old=obj['properties'].get(key.units);fresh=old is None
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+len(key.units)>1000000): fail('RESOURCE_LIMIT','JavaScript property limit')
        getter=old.getter if isinstance(old,JSForwardAccessor) else None;setter=old.setter if isinstance(old,JSForwardAccessor) else None
        previous=_js_accessor_size(getter)+_js_accessor_size(setter)
        descriptor=JSForwardAccessor(field if mode=='get' else getter,field if mode=='set' else setter)
        size=_js_accessor_size(descriptor.getter)+_js_accessor_size(descriptor.setter)
        if self._js_accessor_units-previous+size>1000000: fail('RESOURCE_LIMIT','JavaScript accessor limit')
        self._log(('js_accessor_define',ref.object_id,key.units,mode));self._js_arguments_unmap(obj,key.units);obj['data_descriptors'].pop(key.units,None);obj['properties'][key.units]=descriptor;obj['non_enumerable'].discard(key.units);self._js_accessor_units+=size-previous
        if fresh: self._dict_key_units+=len(key.units)
    def js_object_define_callable_accessor(self,ref,key,mode,callback,captures):
        if not isinstance(key,Text) or mode not in ('get','set') or not callable(callback) or not isinstance(captures,tuple) or len(captures)>64: fail('INVALID_PROGRAM','JavaScript callable accessor')
        obj=self._js_object(ref);self._js_check_wrapper_key_mutation(obj,key);self._js_require_reconfigurable(obj,key);old=obj['properties'].get(key.units);fresh=old is None
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+len(key.units)>1000000): fail('RESOURCE_LIMIT','JavaScript property limit')
        getter=old.getter if isinstance(old,JSForwardAccessor) else None;setter=old.setter if isinstance(old,JSForwardAccessor) else None
        previous=_js_accessor_size(getter)+_js_accessor_size(setter);target=JSCallableAccessor(callback,captures)
        descriptor=JSForwardAccessor(target if mode=='get' else getter,target if mode=='set' else setter)
        size=_js_accessor_size(descriptor.getter)+_js_accessor_size(descriptor.setter)
        if self._js_accessor_units-previous+size>1000000: fail('RESOURCE_LIMIT','JavaScript accessor limit')
        self._log(('js_accessor_define',ref.object_id,key.units,mode));self._js_arguments_unmap(obj,key.units);obj['data_descriptors'].pop(key.units,None);obj['properties'][key.units]=descriptor;obj['non_enumerable'].discard(key.units);self._js_accessor_units+=size-previous
        if fresh: self._dict_key_units+=len(key.units)
    def js_object_define_receiver_accessor(self,ref,key,mode,callback,captures,this_mode):
        if not isinstance(key,Text) or mode not in ('get','set') or this_mode not in ('strict','sloppy') or not callable(callback) or not isinstance(captures,tuple) or len(captures)>64: fail('INVALID_PROGRAM','JavaScript receiver accessor')
        obj=self._js_object(ref);self._js_check_wrapper_key_mutation(obj,key);self._js_require_reconfigurable(obj,key);old=obj['properties'].get(key.units);fresh=old is None
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+len(key.units)>1000000): fail('RESOURCE_LIMIT','JavaScript property limit')
        getter=old.getter if isinstance(old,JSForwardAccessor) else None;setter=old.setter if isinstance(old,JSForwardAccessor) else None
        previous=_js_accessor_size(getter)+_js_accessor_size(setter);target=JSReceiverCallableAccessor(callback,captures,this_mode)
        descriptor=JSForwardAccessor(target if mode=='get' else getter,target if mode=='set' else setter);size=_js_accessor_size(descriptor.getter)+_js_accessor_size(descriptor.setter)
        if self._js_accessor_units-previous+size>1000000: fail('RESOURCE_LIMIT','JavaScript accessor limit')
        self._log(('js_accessor_define',ref.object_id,key.units,mode));self._js_arguments_unmap(obj,key.units);obj['data_descriptors'].pop(key.units,None);obj['properties'][key.units]=descriptor;obj['non_enumerable'].discard(key.units);self._js_accessor_units+=size-previous
        if fresh: self._dict_key_units+=len(key.units)
    def js_object_get_receiver(self,ref,key,receiver):
        if not isinstance(key,Text): fail('INVALID_PROGRAM','JavaScript property key')
        self._js_value(receiver);self._js_object(ref);cursor=ref
        while cursor is not None:
            obj=self._js_object(cursor);self._js_check_intrinsic_key(obj,key);self._js_arguments_sync(obj,key.units);value=obj['properties'].get(key.units)
            if value is None: self._js_reject_missing_object_static(cursor,key)
            if value is not None:
                self._log(('js_property_get',ref.object_id,key.units))
                if isinstance(value,JSBuiltinPlaceholder): return DynamicValue(Type('jsfunction'),value)
                if isinstance(value,JSForwardAccessor):
                    getter=value.getter
                    if getter is None: return DynamicValue(Type('jsundefined'),None)
                    if isinstance(getter,(JSReceiverCallableAccessor,JSFunctionAccessor)): return getter.invoke(self,receiver)
                    if receiver.type.kind!='jsobject': fail('UNSUPPORTED_FEATURE','legacy accessor primitive receiver')
                    if isinstance(getter,JSCallableAccessor):
                        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                        return getter.invoke(receiver.value)
                    return self.js_object_get(receiver.value,getter)
                if isinstance(value,JSProtoAccessor):
                    if receiver.type.kind!='jsobject': fail('UNSUPPORTED_FEATURE','primitive prototype accessor receiver')
                    parent=self._js_object(receiver.value)['prototype'];return DynamicValue(Type('jsnull'),None) if parent is None else DynamicValue(Type('jsobject'),parent)
                return value
            cursor=obj['prototype']
        self._log(('js_property_get',ref.object_id,key.units));return DynamicValue(Type('jsundefined'),None)
    def js_object_set_receiver(self,ref,key,value,receiver):
        if not isinstance(key,Text): fail('INVALID_PROGRAM','JavaScript property key')
        self._check(Type('dynamic'),value);self._js_value(receiver);self._js_guard_pending_object_static(self._js_object(ref),key);cursor=ref
        while cursor is not None:
            obj=self._js_object(cursor);self._js_check_intrinsic_key(obj,key);descriptor=obj['properties'].get(key.units)
            if isinstance(descriptor,JSForwardAccessor):
                self._log(('js_property_set',ref.object_id,key.units));setter=descriptor.setter
                if setter is None: return False
                if isinstance(setter,(JSReceiverCallableAccessor,JSFunctionAccessor)): setter.invoke(self,receiver,value);return True
                if receiver.type.kind!='jsobject': fail('UNSUPPORTED_FEATURE','legacy accessor primitive receiver')
                if isinstance(setter,JSCallableAccessor):
                    if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                    setter.invoke(receiver.value,value)
                else: self.js_object_set(receiver.value,setter,value)
                return True
            if isinstance(descriptor,JSProtoAccessor): fail('UNSUPPORTED_FEATURE','prototype accessor explicit receiver')
            if descriptor is not None:
                attrs=obj['data_descriptors'].get(key.units)
                if attrs is not None and not attrs[0]: return False
                break
            cursor=obj['prototype']
        if receiver.type.kind=='jsfunction': receiver=DynamicValue(Type('jsobject'),self._js_function_own_backing(receiver))
        if receiver.type.kind!='jsobject': return False
        target=self._js_object(receiver.value);self._js_guard_pending_object_static(target,key);existing=target['properties'].get(key.units)
        if isinstance(existing,(JSForwardAccessor,JSProtoAccessor)): return False
        if existing is None and not target['extensible']: return False
        if isinstance(existing,JSBuiltinPlaceholder): fail('UNSUPPORTED_FEATURE','builtin descriptor explicit receiver')
        attrs=target['data_descriptors'].get(key.units)
        if attrs is not None:
            if not attrs[0]: return False
            if target.get('array_exotic'):
                if key.units==Text.from_string('length').units:
                    return self.js_array_define_data_descriptor(receiver.value,key,value,*attrs,soft=True)
                try: self.js_array_define_data_descriptor(receiver.value,key,value,*attrs)
                except VMThrow as error:
                    if error.type_name!='javascript.TypeError': raise
                    return False
                return True
            self._log(('js_property_set',receiver.value.object_id,key.units));target['properties'][key.units]=value;self._js_arguments_write(target,key.units,value);return True
        non_enumerable=key.units in target['non_enumerable']
        if target.get('array_exotic'):
            try: self.js_array_define_data_descriptor(receiver.value,key,value,True,True,True)
            except VMThrow as error:
                if error.type_name!='javascript.TypeError': raise
                return False
            return True
        self.js_object_define_data(receiver.value,key,value)
        if non_enumerable: target['non_enumerable'].add(key.units)
        return True
    def js_object_define_receiver_property_accessor(self,ref,key,mode,callback,captures,this_mode):
        kind,raw=self._js_value(key)
        if kind=='text': return self.js_object_define_receiver_accessor(ref,raw,mode,callback,captures,this_mode)
        if kind!='jssymbol' or this_mode not in ('strict','sloppy'): fail('INVALID_PROGRAM','JavaScript receiver accessor key')
        self.js_object_define_callable_symbol_accessor(ref,key,mode,callback,captures)
        obj=self._js_object(ref);iterator=raw==self._js_symbol_iterator
        descriptor=obj['iterator_symbol'] if iterator else obj['symbol_properties'][raw]
        target=JSReceiverCallableAccessor(callback,captures,this_mode)
        replacement=JSForwardAccessor(target if mode=='get' else descriptor.getter,target if mode=='set' else descriptor.setter)
        if iterator: obj['iterator_symbol']=replacement
        else: obj['symbol_properties'][raw]=replacement
    def js_object_own_property_descriptor(self,ref,key):
        kind,raw=self._js_property_key_value(key); obj=self._js_object(ref)
        if kind=='text':
            self._js_check_intrinsic_key(obj,raw);self._js_arguments_sync(obj,raw.units); old=obj['properties'].get(raw.units)
            attrs=obj['data_descriptors'].get(raw.units,(True,raw.units not in obj['non_enumerable'],True))
        else:
            self._js_check_intrinsic_symbol(obj,raw)
            old=obj['iterator_symbol'] if raw==self._js_symbol_iterator else obj['symbol_properties'].get(raw)
            attrs=obj['symbol_descriptors'].get(raw,(True,True,True))
        if old is None:
            if kind=='text': self._js_reject_missing_object_static(ref,raw)
            return DynamicValue(Type('jsundefined'),None)
        if isinstance(old,JSProtoAccessor): fail('UNSUPPORTED_FEATURE','JavaScript intrinsic accessor identity')
        fields=[]
        if isinstance(old,JSForwardAccessor):
            def accessor_value(accessor):
                if accessor is None: return DynamicValue(Type('jsundefined'),None)
                if isinstance(accessor,JSFunctionAccessor): return accessor.function
                fail('UNSUPPORTED_FEATURE','JavaScript legacy accessor identity')
            fields.extend((('get',accessor_value(old.getter)),('set',accessor_value(old.setter))))
        else:
            value=DynamicValue(Type('jsfunction'),old) if isinstance(old,JSBuiltinPlaceholder) else old
            self._check(Type('dynamic'),value)
            fields.extend((('value',value),('writable',DynamicValue(Type('bool'),attrs[0]))))
        fields.extend((('enumerable',DynamicValue(Type('bool'),attrs[1])),('configurable',DynamicValue(Type('bool'),attrs[2]))))
        result=self.js_object_new()
        self.js_object_set_prototype(result,DynamicValue(Type('jsobject'),self.js_object_default_prototype()))
        for name,value in fields: self.js_object_define_data(result,Text.from_string(name),value)
        return DynamicValue(Type('jsobject'),result)
    def js_object_descriptor_fields(self,descriptor,*,receiver=None):
        self._js_object(descriptor);fields={}
        if receiver is None: receiver=DynamicValue(Type('jsobject'),descriptor)
        for name in ('enumerable','configurable','value','writable','get','set','cause'):
            text=Text.from_string(name)
            if self.js_object_has(descriptor,text):
                value=self.js_object_get_property_receiver(descriptor,DynamicValue(Type('text'),text),receiver)
                fields[name]=self.js_function_accessor(value) if name in ('get','set') else self.js_truthy(value) if name in ('enumerable','configurable','writable') else value
        if ('get' in fields or 'set' in fields) and ('value' in fields or 'writable' in fields): raise VMThrow('javascript.TypeError')
        return fields
    def js_object_apply_descriptor(self,ref,key,fields):
        self._js_object(ref);self._js_property_key_value(key)
        enumerable=fields.get('enumerable');configurable=fields.get('configurable')
        if 'get' in fields or 'set' in fields:
            kwargs={name:fields[source] for name,source in (('getter','get'),('setter','set')) if source in fields}
            self.js_object_update_accessor_descriptor(ref,key,enumerable=enumerable,configurable=configurable,**kwargs)
        elif 'value' in fields or 'writable' in fields:
            value=fields.get('value',DynamicValue(Type('jsundefined'),None))
            self.js_object_update_property_data_descriptor(ref,key,value,'value' in fields,fields.get('writable'),enumerable,configurable)
        else: self.js_object_update_generic_descriptor(ref,key,enumerable,configurable)
    def js_object_define_from_descriptor(self,ref,key,descriptor):
        self._js_object(ref);self._js_property_key_value(key)
        self.js_object_apply_descriptor(ref,key,self.js_object_descriptor_fields(descriptor))
    def js_function_accessor(self,value):
        kind,ref=self._js_value(value)
        if kind=='jsundefined': return None
        if kind!='jsfunction': raise VMThrow('javascript.TypeError')
        token=('builtin',ref.name) if isinstance(ref,JSBuiltinPlaceholder) else ('user',ref.object_id)
        accessor=self._js_function_accessors.get(token)
        if accessor is None:
            accessor=JSFunctionAccessor(value);self._js_function_accessors[token]=accessor
        return accessor
    def js_object_update_accessor_value_descriptor(self,ref,key,getter=_JS_DESCRIPTOR_ABSENT,setter=_JS_DESCRIPTOR_ABSENT,enumerable=None,configurable=None):
        options={}
        if getter is not _JS_DESCRIPTOR_ABSENT: options['getter']=self.js_function_accessor(getter)
        if setter is not _JS_DESCRIPTOR_ABSENT: options['setter']=self.js_function_accessor(setter)
        self.js_object_update_accessor_descriptor(ref,key,enumerable=enumerable,configurable=configurable,**options)
    def js_object_update_accessor_descriptor(self,ref,key,getter=_JS_DESCRIPTOR_ABSENT,setter=_JS_DESCRIPTOR_ABSENT,enumerable=None,configurable=None):
        """Atomically apply an accessor descriptor using stable accessor identities."""
        if any(x is not None and type(x) is not bool for x in (enumerable,configurable)): fail('INVALID_PROGRAM','JavaScript accessor attributes')
        valid=(JSCallableAccessor,JSReceiverCallableAccessor,JSFunctionAccessor)
        if any(x is not _JS_DESCRIPTOR_ABSENT and x is not None and not isinstance(x,valid) for x in (getter,setter)): fail('INVALID_PROGRAM','JavaScript accessor identity')
        kind,raw=self._js_property_key_value(key);obj=self._js_object(ref)
        array_length=None
        if kind=='text':
            if obj.get('array_exotic'):
                index=array_index(raw.units)
                if index is not None:
                    length_key=Text.from_string('length'); current=obj['properties'][length_key.units]
                    old_length=current.value if current.type.kind=='i32' else int(current.value.to_float())
                    array_length=length_after_index_definition(old_length,index,obj['data_descriptors'][length_key.units][0])
                    if array_length is None: raise VMThrow('javascript.TypeError')
            else: self._js_check_wrapper_key_mutation(obj,raw)
            k=raw.units;old=obj['properties'].get(k)
            if isinstance(old,(JSBuiltinPlaceholder,JSProtoAccessor)): fail('UNSUPPORTED_FEATURE','intrinsic descriptor update')
            attrs=(False,False,False) if old is None else obj['data_descriptors'].get(k,(True,k not in obj['non_enumerable'],True))
        else:
            self._js_check_symbol_mutation(obj,raw);iterator=raw==self._js_symbol_iterator
            old=obj['iterator_symbol'] if iterator else obj['symbol_properties'].get(raw)
            attrs=(False,False,False) if old is None else obj['symbol_descriptors'].get(raw,(True,True,True))
        fresh=old is None;prior=old if isinstance(old,JSForwardAccessor) else JSForwardAccessor()
        next_get=prior.getter if getter is _JS_DESCRIPTOR_ABSENT else getter
        next_set=prior.setter if setter is _JS_DESCRIPTOR_ABSENT else setter
        e=attrs[1] if enumerable is None else enumerable;c=attrs[2] if configurable is None else configurable
        if not fresh and not attrs[2]:
            if c or e!=attrs[1] or not isinstance(old,JSForwardAccessor): raise VMThrow('javascript.TypeError')
            if getter is not _JS_DESCRIPTOR_ABSENT and getter is not prior.getter: raise VMThrow('javascript.TypeError')
            if setter is not _JS_DESCRIPTOR_ABSENT and setter is not prior.setter: raise VMThrow('javascript.TypeError')
        previous=_js_accessor_size(prior.getter)+_js_accessor_size(prior.setter)
        size=_js_accessor_size(next_get)+_js_accessor_size(next_set)
        if self._js_accessor_units-previous+size>1000000: fail('RESOURCE_LIMIT','JavaScript accessor limit')
        units=len(raw.units) if kind=='text' else 1
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+units>1000000): fail('RESOURCE_LIMIT','JavaScript property limit')
        descriptor=JSForwardAccessor(next_get,next_set)
        if kind=='text':
            self._log(('js_accessor_define',ref.object_id,k));self._js_arguments_unmap(obj,k);obj['properties'][k]=descriptor;obj['data_descriptors'][k]=(False,e,c)
            if e: obj['non_enumerable'].discard(k)
            else: obj['non_enumerable'].add(k)
        else:
            self._log(('js_symbol_accessor',ref.object_id,raw.symbol_id))
            if iterator: obj['iterator_symbol']=descriptor
            else: obj['symbol_properties'][raw]=descriptor
            obj['symbol_descriptors'][raw]=(False,e,c)
            if fresh: obj['symbol_order'].append(None if iterator else raw)
        if fresh: self._dict_key_units+=units
        self._js_accessor_units+=size-previous
        if array_length is not None and array_length!=old_length:
            self._js_array_ordinary_define(ref,length_key,self._js_array_number(array_length),True,False,False)
    def js_object_update_generic_descriptor(self,ref,key,enumerable,configurable):
        if any(x is not None and type(x) is not bool for x in (enumerable,configurable)): fail('INVALID_PROGRAM','JavaScript generic descriptor')
        kind,raw=self._js_property_key_value(key);obj=self._js_object(ref)
        if kind=='text':
            if not obj.get('array_exotic'): self._js_check_wrapper_key_mutation(obj,raw)
            k=raw.units;old=obj['properties'].get(k)
            if isinstance(old,(JSBuiltinPlaceholder,JSProtoAccessor)): fail('UNSUPPORTED_FEATURE','intrinsic descriptor update')
            if old is None:
                return self.js_object_define_data_descriptor(ref,raw,DynamicValue(Type('jsundefined'),None),False,False if enumerable is None else enumerable,False if configurable is None else configurable)
            attrs=obj['data_descriptors'].get(k,(True,k not in obj['non_enumerable'],True))
            e=attrs[1] if enumerable is None else enumerable;c=attrs[2] if configurable is None else configurable
            if not attrs[2] and (c or e!=attrs[1]): raise VMThrow('javascript.TypeError')
            self._log(('js_property_define',ref.object_id,k));obj['data_descriptors'][k]=(attrs[0],e,c)
            if e: obj['non_enumerable'].discard(k)
            else: obj['non_enumerable'].add(k)
            return
        self._js_check_symbol_mutation(obj,raw);iterator=raw==self._js_symbol_iterator
        old=obj['iterator_symbol'] if iterator else obj['symbol_properties'].get(raw)
        if old is None:
            return self.js_object_update_property_data_descriptor(ref,key,DynamicValue(Type('jsundefined'),None),True,False,False if enumerable is None else enumerable,False if configurable is None else configurable)
        attrs=obj['symbol_descriptors'].get(raw,(True,True,True));e=attrs[1] if enumerable is None else enumerable;c=attrs[2] if configurable is None else configurable
        if not attrs[2] and (c or e!=attrs[1]): raise VMThrow('javascript.TypeError')
        self._log(('js_symbol_define',ref.object_id,raw.symbol_id));obj['symbol_descriptors'][raw]=(attrs[0],e,c)
    def js_object_update_property_data_descriptor(self,ref,key,value,has_value,writable,enumerable,configurable):
        kind,raw=self._js_property_key_value(key)
        if kind=='text': return self.js_object_update_data_descriptor(ref,raw,value,has_value,writable,enumerable,configurable)
        if type(has_value) is not bool or not has_value and writable is None or any(x is not None and type(x) is not bool for x in (writable,enumerable,configurable)): fail('INVALID_PROGRAM','JavaScript partial data descriptor')
        obj=self._js_object(ref);self._js_check_symbol_mutation(obj,raw);self._check(Type('dynamic'),value);iterator=raw==self._js_symbol_iterator
        old=obj['iterator_symbol'] if iterator else obj['symbol_properties'].get(raw);fresh=old is None
        attrs=(False,False,False) if fresh else obj['symbol_descriptors'].get(raw,(True,True,True))
        current=old if isinstance(old,DynamicValue) else DynamicValue(Type('jsundefined'),None)
        w=(isinstance(old,DynamicValue) and attrs[0]) if writable is None else writable
        e=attrs[1] if enumerable is None else enumerable;c=attrs[2] if configurable is None else configurable
        if not fresh and not attrs[2]:
            if c or e!=attrs[1] or isinstance(old,JSForwardAccessor): raise VMThrow('javascript.TypeError')
            if not attrs[0] and (w or not self._js_same_value(old,value if has_value else current)): raise VMThrow('javascript.TypeError')
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+1>1000000): fail('RESOURCE_LIMIT','JavaScript symbol property limit')
        self._log(('js_symbol_define',ref.object_id,raw.symbol_id));new=value if has_value else current
        if iterator: obj['iterator_symbol']=new
        else: obj['symbol_properties'][raw]=new
        obj['symbol_descriptors'][raw]=(w,e,c)
        if fresh: self._dict_key_units+=1;obj['symbol_order'].append(None if iterator else raw)
        elif isinstance(old,JSForwardAccessor): self._js_accessor_units-=_js_accessor_size(old.getter)+_js_accessor_size(old.setter)
    def _js_require_symbol_reconfigurable(self,obj,symbol):
        attrs=obj['symbol_descriptors'].get(symbol)
        if attrs is not None and not attrs[2]: raise VMThrow('javascript.TypeError')
    def js_object_get_property_receiver(self,ref,key,receiver):
        kind,raw=self._js_value(key)
        if kind=='text': return self.js_object_get_receiver(ref,raw,receiver)
        if kind!='jssymbol': fail('INVALID_PROGRAM','JavaScript property key')
        self._js_value(receiver);self._js_object(ref);cursor=ref
        while cursor is not None:
            obj=self._js_object(cursor)
            if not (raw==self._js_symbol_iterator and obj.get('intrinsic') in ('Boolean','Number','BigInt','Symbol')):
                self._js_check_intrinsic_symbol(obj,raw)
            value=obj['iterator_symbol'] if raw==self._js_symbol_iterator else obj['symbol_properties'].get(raw)
            if value is not None:
                self._log(('js_symbol_get',ref.object_id,raw.symbol_id))
                if isinstance(value,JSForwardAccessor):
                    getter=value.getter
                    if getter is None: return DynamicValue(Type('jsundefined'),None)
                    if isinstance(getter,(JSReceiverCallableAccessor,JSFunctionAccessor)): return getter.invoke(self,receiver)
                    if receiver.type.kind!='jsobject': fail('UNSUPPORTED_FEATURE','legacy accessor primitive receiver')
                    if isinstance(getter,JSCallableAccessor):
                        if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                        return getter.invoke(receiver.value)
                    return self.js_object_get(receiver.value,getter)
                return value
            cursor=obj['prototype']
        self._log(('js_symbol_get',ref.object_id,raw.symbol_id));return DynamicValue(Type('jsundefined'),None)
    def js_object_set_property_receiver(self,ref,key,value,receiver):
        kind,raw=self._js_value(key)
        if kind=='text': return self.js_object_set_receiver(ref,raw,value,receiver)
        if kind!='jssymbol': fail('INVALID_PROGRAM','JavaScript property key')
        self._check(Type('dynamic'),value);self._js_value(receiver);self._js_object(ref);cursor=ref
        while cursor is not None:
            obj=self._js_object(cursor)
            self._js_check_intrinsic_symbol(obj,raw)
            descriptor=obj['iterator_symbol'] if raw==self._js_symbol_iterator else obj['symbol_properties'].get(raw)
            if isinstance(descriptor,JSForwardAccessor):
                self._log(('js_symbol_set',ref.object_id,raw.symbol_id));setter=descriptor.setter
                if setter is None: return False
                if isinstance(setter,(JSReceiverCallableAccessor,JSFunctionAccessor)): setter.invoke(self,receiver,value);return True
                if receiver.type.kind!='jsobject': fail('UNSUPPORTED_FEATURE','legacy accessor primitive receiver')
                if isinstance(setter,JSCallableAccessor):
                    if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired callable accessor frame')
                    setter.invoke(receiver.value,value)
                else: self.js_object_set(receiver.value,setter,value)
                return True
            if descriptor is not None:
                attrs=obj['symbol_descriptors'].get(raw)
                if attrs is not None and not attrs[0]: return False
                break
            cursor=obj['prototype']
        if receiver.type.kind=='jsfunction': receiver=DynamicValue(Type('jsobject'),self._js_function_own_backing(receiver))
        if receiver.type.kind!='jsobject': return False
        target=self._js_object(receiver.value)
        existing=target['iterator_symbol'] if raw==self._js_symbol_iterator else target['symbol_properties'].get(raw)
        if isinstance(existing,JSForwardAccessor): return False
        if existing is None and not target['extensible']: return False
        attrs=target['symbol_descriptors'].get(raw)
        if attrs is not None:
            if not attrs[0]: return False
            self._log(('js_symbol_set',receiver.value.object_id,raw.symbol_id))
            if raw==self._js_symbol_iterator: target['iterator_symbol']=value
            else: target['symbol_properties'][raw]=value
            return True
        self.js_object_set_symbol(receiver.value,key,value,define=True);return True
    def _js_same_value(self,left,right):
        a,x=self._js_value(left);b,y=self._js_value(right)
        if a in ('i32','f64') and b in ('i32','f64'):
            x=x.to_float() if a=='f64' else float(x);y=y.to_float() if b=='f64' else float(y)
            if math.isnan(x) and math.isnan(y): return True
            if x==0 and y==0: return math.copysign(1.0,x)==math.copysign(1.0,y)
            return x==y
        return self.js_strict_equal(left,right)
    def js_object_define_data_descriptor(self,ref,key,value,writable,enumerable,configurable):
        if not isinstance(key,Text) or any(type(x) is not bool for x in (writable,enumerable,configurable)): fail('INVALID_PROGRAM','JavaScript data descriptor')
        obj=self._js_object(ref)
        if obj.get('array_exotic'): return self.js_array_define_data_descriptor(ref,key,value,writable,enumerable,configurable)
        self._js_check_wrapper_key_mutation(obj,key);self._check(Type('dynamic'),value);k=key.units
        self._js_arguments_sync(obj,k);old=obj['properties'].get(k);fresh=old is None
        if isinstance(old,(JSBuiltinPlaceholder,JSProtoAccessor)): fail('UNSUPPORTED_FEATURE','intrinsic descriptor update')
        attrs=obj['data_descriptors'].get(k,(True,k not in obj['non_enumerable'],True))
        if not fresh and not attrs[2]:
            if configurable or enumerable!=attrs[1] or isinstance(old,JSForwardAccessor): raise VMThrow('javascript.TypeError')
            if not attrs[0] and (writable or not self._js_same_value(old,value)): raise VMThrow('javascript.TypeError')
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+len(k)>1000000): fail('RESOURCE_LIMIT','JavaScript property limit')
        self._log(('js_property_define',ref.object_id,k));obj['properties'][k]=value;obj['data_descriptors'][k]=(writable,enumerable,configurable);self._js_arguments_write(obj,k,value)
        if not writable: self._js_arguments_unmap(obj,k)
        if enumerable: obj['non_enumerable'].discard(k)
        else: obj['non_enumerable'].add(k)
        if fresh: self._dict_key_units+=len(k)
        elif isinstance(old,JSForwardAccessor): self._js_accessor_units-=_js_accessor_size(old.getter)+_js_accessor_size(old.setter)
    def js_object_update_data_descriptor(self,ref,key,value,has_value,writable,enumerable,configurable):
        if not isinstance(key,Text) or type(has_value) is not bool or not has_value and writable is None or any(x is not None and type(x) is not bool for x in (writable,enumerable,configurable)): fail('INVALID_PROGRAM','JavaScript partial data descriptor')
        obj=self._js_object(ref)
        if not obj.get('array_exotic'): self._js_check_wrapper_key_mutation(obj,key)
        self._check(Type('dynamic'),value)
        self._js_arguments_sync(obj,key.units);old=obj['properties'].get(key.units);fresh=old is None
        if isinstance(old,(JSBuiltinPlaceholder,JSProtoAccessor)): fail('UNSUPPORTED_FEATURE','intrinsic descriptor update')
        attrs=obj['data_descriptors'].get(key.units,(True,key.units not in obj['non_enumerable'],True)) if not fresh else (False,False,False)
        current=old if isinstance(old,DynamicValue) else DynamicValue(Type('jsundefined'),None)
        self.js_object_define_data_descriptor(ref,key,value if has_value else current,attrs[0] if writable is None and isinstance(old,DynamicValue) else False if writable is None else writable,attrs[1] if enumerable is None else enumerable,attrs[2] if configurable is None else configurable)
    def _js_require_reconfigurable(self,obj,key):
        attrs=obj['data_descriptors'].get(key.units)
        if attrs is not None and not attrs[2]: raise VMThrow('javascript.TypeError')
    def js_object_define_data(self,ref,key,value):
        if not isinstance(key,Text): fail('INVALID_PROGRAM','JavaScript property key')
        obj=self._js_object(ref)
        if obj.get('array_exotic'): return self.js_array_define_data_descriptor(ref,key,value,True,True,True)
        self._js_check_wrapper_key_mutation(obj,key);self._js_require_reconfigurable(obj,key);self._check(Type('dynamic'),value);old=obj['properties'].get(key.units);fresh=old is None
        if fresh and not obj['extensible']: raise VMThrow('javascript.TypeError')
        if fresh and (len(obj['properties'])+len(obj['symbol_properties'])+(obj['iterator_symbol'] is not None)>=1000000 or self._dict_key_units+len(key.units)>1000000): fail('RESOURCE_LIMIT','JavaScript property limit')
        self._log(('js_property_define',ref.object_id,key.units));obj['data_descriptors'].pop(key.units,None);obj['properties'][key.units]=value;obj['non_enumerable'].discard(key.units);self._js_arguments_write(obj,key.units,value)
        if fresh: self._dict_key_units+=len(key.units)
        elif isinstance(old,JSForwardAccessor): self._js_accessor_units-=_js_accessor_size(old.getter)+_js_accessor_size(old.setter)
    def js_object_delete(self,ref,key):
        if not isinstance(key,Text): fail('INVALID_PROGRAM','JavaScript property key')
        obj=self._js_object(ref)
        self._js_guard_pending_object_static(obj,key)
        if obj.get('intrinsic')=='Date': self._js_check_intrinsic_key(obj,key)
        elif obj.get('intrinsic') is not None: fail('UNSUPPORTED_FEATURE','JavaScript intrinsic descriptor')
        self._log(('js_property_delete',ref.object_id,key.units))
        if self._js_wrapper_key_is_fixed(obj,key): return False
        attrs=obj['data_descriptors'].get(key.units)
        if attrs is not None and not attrs[2]: return False
        if key.units in obj['properties']:
            if obj.get('intrinsic')=='Date' and key.units in obj.get('date_modeled_keys',()): obj['date_reordered_keys'].add(key.units)
            self._js_arguments_unmap(obj,key.units);obj['data_descriptors'].pop(key.units,None);old=obj['properties'].pop(key.units);obj['non_enumerable'].discard(key.units);self._dict_key_units-=len(key.units)
            if isinstance(old,JSForwardAccessor): self._js_accessor_units-=_js_accessor_size(old.getter)+_js_accessor_size(old.setter)
        return True
    def js_keys_iterator(self,ref,*,all_keys=False):
        obj=self._js_object(ref)
        if all_keys:
            if obj.get('array_static_pending') and Text.from_string('fromAsync').units not in obj['properties']: fail('UNSUPPORTED_FEATURE','JavaScript Array static intrinsic enumeration')
            if obj.get('map_static_pending') and Text.from_string('groupBy').units not in obj['properties']: fail('UNSUPPORTED_FEATURE','JavaScript Map static intrinsic enumeration')
            for name in self._JS_OBJECT_STATIC_NAMES+self._JS_SYMBOL_UNMODELED_STATIC_NAMES:
                key=Text.from_string(name)
                if key.units not in obj['properties']: self._js_reject_missing_object_static(ref,key)
        if obj.get('intrinsic') is not None and obj.get('intrinsic')!='Date': fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype enumeration')
        keys=[key for key in obj['properties'] if all_keys or key not in obj['non_enumerable']]
        if obj.get('intrinsic')=='Date' and all_keys:
            from .javascript_intrinsics_v02 import DATE_PROTOTYPE_OWN_STRING_ORDER
            original=[tuple(map(ord,name)) for name in DATE_PROTOTYPE_OWN_STRING_ORDER]
            modeled=obj['date_modeled_keys'];reordered=obj['date_reordered_keys'];present=obj['properties']
            keys=[key for key in original if key not in reordered and (key not in modeled or key in present)]
            keys.extend(key for key in present if key not in original or key in reordered)
        indices=sorted((array_index(k),k) for k in keys if array_index(k) is not None)
        ordered=[k for _,k in indices]+[k for k in keys if array_index(k) is None]
        size=sum(len(k)+1 for k in ordered)
        if self._js_iterator_key_units+size>1000000: fail('RESOURCE_LIMIT','JavaScript iterator key limit')
        identifier=self._js_allocate_id();self._log(('js_keys_iterator',ref.object_id));self._js_iterator_key_units+=size;self._js_iterators[identifier]={'keys':ordered,'index':0,'done':False};return Ref(self._heap_id,identifier)
    def js_symbol_keys_iterator(self,ref):
        obj=self._js_object(ref)
        if obj.get('intrinsic') not in (None,'Date'): fail('UNSUPPORTED_FEATURE','JavaScript primitive prototype enumeration')
        keys=[self.js_symbol_iterator() if symbol is None else DynamicValue(Type('jssymbol'),symbol) for symbol in obj['symbol_order']]
        if self._js_iterator_key_units+len(keys)>1000000: fail('RESOURCE_LIMIT','JavaScript iterator key limit')
        identifier=self._js_allocate_id();self._log(('js_symbol_keys_iterator',ref.object_id));self._js_iterator_key_units+=len(keys);self._js_iterators[identifier]={'keys':keys,'index':0,'done':False,'symbol_keys':True};return Ref(self._heap_id,identifier)
    def js_user_iterator_new(self,receiver,next_callback,close_callback,captures):
        self._js_object(receiver)
        if not callable(next_callback) or close_callback is not None and not callable(close_callback) or not isinstance(captures,tuple) or len(captures)>64: fail('INVALID_PROGRAM','JavaScript user iterator')
        units=1+len(captures)
        if self._js_iterator_key_units+units>1000000: fail('RESOURCE_LIMIT','JavaScript iterator limit')
        identifier=self._js_allocate_id();self._log(('js_user_iterator',receiver.object_id));self._js_iterator_key_units+=units
        self._js_iterators[identifier]={'receiver':receiver,'next':JSCallableAccessor(next_callback,captures),'close':JSCallableAccessor(close_callback,captures) if close_callback is not None else None,'done':False}
        return Ref(self._heap_id,identifier)
    def js_iterator_next(self,ref):
        self._check(Type('jsiterator'),ref);it=self._js_iterators[ref.object_id]
        self._log(('js_iterator_next',ref.object_id))
        if 'next' in it or 'next_value' in it:
            if it['done']: return DynamicValue(Type('jsundefined'),None)
            if not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired user iterator frame')
            try:
                result=self.js_call(it['next_value'],DynamicValue(Type('jsobject'),it['receiver']),[]) if 'next_value' in it else it['next'].invoke(it['receiver']);kind,obj=self._js_value(result)
                if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
                base=self.js_property_base(result)
                done=self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('done')),result)
                if self.js_truthy(done): it['done']=True;return DynamicValue(Type('jsundefined'),None)
                return self.js_object_get_property_receiver(base,DynamicValue(Type('text'),Text.from_string('value')),result)
            except VMThrow:
                it['done']=True
                raise
        if it['done'] or it['index']>=len(it['keys']): it['done']=True;return DynamicValue(Type('jsundefined'),None)
        key=it['keys'][it['index']];it['index']+=1;return key if it.get('symbol_keys') else DynamicValue(Type('text',nullable=False),Text(key))
    def js_iterator_done(self,ref):
        self._check(Type('jsiterator'),ref);return self._js_iterators[ref.object_id]['done']
    def js_iterator_close(self,ref):
        self._check(Type('jsiterator'),ref);it=self._js_iterators[ref.object_id]
        was_done=it['done']
        if not was_done and ('next_value' in it or it.get('close') is not None) and not self._js_callable_active: fail('UNSUPPORTED_FEATURE','expired user iterator frame')
        self._log(('js_iterator_close',ref.object_id));it['done']=True
        if not was_done and ('next_value' in it or it.get('close') is not None):
            if 'next_value' in it:
                method=self.js_object_get(it['receiver'],Text.from_string('return'));method_kind,_=self._js_value(method)
                if method_kind in ('jsundefined','jsnull'): it['done']=True;return
                result=self.js_call(method,DynamicValue(Type('jsobject'),it['receiver']),[])
            else: result=it['close'].invoke(it['receiver'])
            kind,_=self._js_value(result)
            if kind not in ('jsobject','jsfunction'): raise VMThrow('javascript.TypeError')
        it['done']=True
    def allocate_array(self,element,length):
        if not isinstance(element,Type) or type(length) is not int: fail('INVALID_PROGRAM','array arguments')
        Type('array',nullable=False,element=element)
        if length<0: raise VMThrow('java.lang.NegativeArraySizeException')
        if len(self._objects)+len(self._arrays)+len(self._dicts)+len(self._js_objects)+len(self._js_iterators)+len(self._js_user_functions)>=self._max_objects or length>1000000 or self._array_elements+length>1000000: fail('RESOURCE_LIMIT','array limit')
        identifier=secrets.token_hex(16)
        while identifier in self._objects or identifier in self._arrays or identifier in self._dicts or identifier in self._js_objects or identifier in self._js_iterators or identifier in self._js_user_functions: identifier=secrets.token_hex(16)
        default=False if element.kind=='bool' else 0 if element.kind in ('i32','i64','bigint') else Float64(0) if element.kind=='f64' else DynamicValue(Type('bool'),False) if element.kind=='dynamic' else None
        self._log(('array_new',identifier,length));self._arrays[identifier]=(element,[default]*length);self._array_elements+=length
        return Ref(self._heap_id,identifier)
    def _array(self,ref):
        if ref is None: raise VMThrow('java.lang.NullPointerException')
        if not isinstance(ref,Ref) or ref.heap_id!=self._heap_id or not isinstance(ref.object_id,str) or ref.object_id not in self._arrays: fail('INVALID_PROGRAM','invalid array reference')
        return self._arrays[ref.object_id]
    def array_length(self,ref):
        _,values=self._array(ref);self._log(('array_length',ref.object_id));return len(values)
    def array_load(self,ref,index):
        _,values=self._array(ref)
        if type(index) is not int: fail('INVALID_PROGRAM','array index')
        if not 0<=index<len(values): raise VMThrow('java.lang.ArrayIndexOutOfBoundsException')
        self._log(('array_load',ref.object_id,index));return values[index]
    def claim_unsigned_slice(self,header,bits):
        if bits not in (8,16,32,64): fail('INVALID_FORMAT','unsigned slice width')
        _,fields=self._object(header)
        if set(fields)!={'data','length','capacity','offset','isNil'}: fail('INVALID_INPUT','unsigned slice header')
        data=fields['data'];element,values=self._array(data);length=fields['length'];capacity=fields['capacity'];offset=fields['offset'];nil=fields['isNil']
        if element!=Type('bigint') or any(type(v) is not int for v in (length,capacity,offset)) or type(nil) is not bool or not 0<=length<=capacity or not 0<=offset<=len(values) or capacity>len(values)-offset or nil and capacity!=0: fail('INVALID_INPUT','unsigned slice header')
        limit=1<<bits;end=offset+capacity
        if any(type(v) is not int or not 0<=v<limit for v in values[offset:end]): fail('INVALID_INPUT','unsigned slice element')
        ranges=self._unsigned_array_ranges.get(data.object_id,[]);entry=(offset,end,bits)
        if entry not in ranges:
            if self._unsigned_range_count>=1000000: fail('RESOURCE_LIMIT','unsigned slice contracts')
            self._unsigned_array_ranges.setdefault(data.object_id,[]).append(entry);self._unsigned_range_count+=1
        self._unsigned_slice_headers.add(header.object_id)
    def array_store(self,ref,index,value):
        element,values=self._array(ref)
        if type(index) is not int: fail('INVALID_PROGRAM','array index')
        if not 0<=index<len(values): raise VMThrow('java.lang.ArrayIndexOutOfBoundsException')
        self._check(element,value)
        for start,end,bits in self._unsigned_array_ranges.get(ref.object_id,()):
            if start<=index<end and (type(value) is not int or not 0<=value<(1<<bits)): fail('INVALID_INPUT','unsigned slice element')
        self._log(('array_store',ref.object_id,index));values[index]=value
    def _address(self,address):
        if address is None: raise VMThrow('c.UndefinedBehavior')
        if not isinstance(address,Address) or address.heap_id!=self._heap_id or not isinstance(address.handle_id,str) or address.handle_id not in self._addresses: fail('INVALID_PROGRAM','invalid address handle')
        base,field,element,offset,epoch=self._addresses[address.handle_id]
        if base.object_id in self._address_dead or self._address_epoch.get(base.object_id,0)!=epoch: raise VMThrow('c.UndefinedBehavior')
        length=len(self._array(base)[1]) if field is None else 1
        if not 0<=offset<=length: raise VMThrow('c.UndefinedBehavior')
        return base,field,element,offset,length
    def _mint_address(self,base,field,element,offset):
        if base.object_id in self._address_dead: raise VMThrow('c.UndefinedBehavior')
        if len(self._addresses)>=self._max_objects: fail('RESOURCE_LIMIT','address handle limit')
        identifier=secrets.token_hex(16)
        while identifier in self._addresses: identifier=secrets.token_hex(16)
        self._addresses[identifier]=(base,field,element,offset,self._address_epoch.get(base.object_id,0));return Address(self._heap_id,identifier)
    def address_array(self,base,offset):
        if base is None: raise VMThrow('c.UndefinedBehavior')
        element,values=self._array(base)
        if element.kind not in ('bool','i32','i64','f64') or type(offset) is not int: fail('INVALID_PROGRAM','address array type')
        if not 0<=offset<=len(values): raise VMThrow('c.UndefinedBehavior')
        return self._mint_address(base,None,element,offset)
    def address_field(self,base,field):
        if base is None: raise VMThrow('c.UndefinedBehavior')
        nominal,_=self._object(base);element=self._classes[nominal].get(field)
        if element is None or element.kind not in ('bool','i32','i64','f64'): fail('INVALID_PROGRAM','address field type')
        return self._mint_address(base,field,element,0)
    def address_add(self,address,delta):
        base,field,element,offset,length=self._address(address)
        if type(delta) is not int or not 0<=offset+delta<=length: raise VMThrow('c.UndefinedBehavior')
        return self._mint_address(base,field,element,offset+delta)
    def address_load(self,address):
        base,field,_,offset,length=self._address(address)
        if offset==length: raise VMThrow('c.UndefinedBehavior')
        return self.array_load(base,offset) if field is None else self.load(base,field)
    def address_store(self,address,value):
        base,field,_,offset,length=self._address(address)
        if offset==length: raise VMThrow('c.UndefinedBehavior')
        if field is None: self.array_store(base,offset,value)
        else: self.store(base,field,value)
    def address_compare(self,left,right,operation):
        if operation=='eq' and (left is None or right is None): return left is right
        a=self._address(left);b=self._address(right)
        if a[:2]!=b[:2]: raise VMThrow('c.UnsupportedPointerComparison')
        return a[3]==b[3] if operation=='eq' else a[3]<b[3] if operation=='lt' else a[3]-b[3]
    def address_invalidate(self,base):
        if not isinstance(base,Ref) or base.heap_id!=self._heap_id or base.object_id not in self._arrays and base.object_id not in self._objects: fail('INVALID_PROGRAM','invalid address base')
        owner=self._owned_roots.get(base.object_id)
        if owner is not None and owner!=base.object_id: fail('INVALID_PROGRAM','cannot end owned subobject lifetime independently')
        self._address_dead.update(self._owned_graphs.get(base.object_id,{base.object_id}))
    def array_append(self,ref,value):
        element,values=self._array(ref);self._check(element,value)
        if ref.object_id in self._unsigned_array_ranges: fail('INVALID_INPUT','unsigned slice backing cannot resize')
        if len(values)>=1000000 or self._array_elements>=1000000: fail('RESOURCE_LIMIT','array limit')
        self._log(('array_append',ref.object_id,len(values)));values.append(value);self._array_elements+=1;self._address_epoch[ref.object_id]=self._address_epoch.get(ref.object_id,0)+1
    def array_pop(self,ref):
        _,values=self._array(ref)
        if ref.object_id in self._unsigned_array_ranges: fail('INVALID_INPUT','unsigned slice backing cannot resize')
        if not values: raise VMThrow('java.lang.ArrayIndexOutOfBoundsException')
        self._log(('array_pop',ref.object_id,len(values)-1));values.pop();self._array_elements-=1;self._address_epoch[ref.object_id]=self._address_epoch.get(ref.object_id,0)+1
    def allocate_dict(self,element):
        Type('dict',element=element)
        if len(self._objects)+len(self._arrays)+len(self._dicts)+len(self._js_objects)+len(self._js_iterators)+len(self._js_user_functions)>=self._max_objects: fail('RESOURCE_LIMIT','heap limit')
        identifier=secrets.token_hex(16)
        while identifier in self._objects or identifier in self._arrays or identifier in self._dicts or identifier in self._js_objects or identifier in self._js_iterators or identifier in self._js_user_functions: identifier=secrets.token_hex(16)
        self._log(('dict_new',identifier));self._dicts[identifier]=(element,{})
        return Ref(self._heap_id,identifier)
    def _dict(self,ref):
        if ref is None: raise VMThrow('java.lang.NullPointerException')
        if not isinstance(ref,Ref) or ref.heap_id!=self._heap_id or not isinstance(ref.object_id,str) or ref.object_id not in self._dicts: fail('INVALID_PROGRAM','invalid dictionary reference')
        return self._dicts[ref.object_id]
    def dict_length(self,ref):
        _,values=self._dict(ref);self._log(('dict_length',ref.object_id));return len(values)
    def dict_contains(self,ref,key):
        _,values=self._dict(ref)
        if not isinstance(key,UnicodeText): fail('INVALID_PROGRAM','dictionary key')
        self._log(('dict_contains',ref.object_id,key.points));return key.points in values
    def dict_key_at(self,ref,index):
        _,values=self._dict(ref)
        if type(index) is not int: fail('INVALID_PROGRAM','dictionary index')
        if not 0<=index<len(values): raise VMThrow('python.IndexError')
        self._log(('dict_key_at',ref.object_id,index));return UnicodeText(next(k for i,k in enumerate(values) if i==index))
    def dict_get(self,ref,key):
        _,values=self._dict(ref)
        if not isinstance(key,UnicodeText): fail('INVALID_PROGRAM','dictionary key')
        if key.points not in values: raise VMThrow('python.KeyError')
        self._log(('dict_get',ref.object_id,key.points));return values[key.points]
    def dict_set(self,ref,key,value):
        element,values=self._dict(ref)
        if not isinstance(key,UnicodeText): fail('INVALID_PROGRAM','dictionary key')
        self._check(element,value);new=key.points not in values
        if new and (self._array_elements>=1000000 or self._dict_key_units+len(key.points)>1000000): fail('RESOURCE_LIMIT','dictionary limit')
        self._log(('dict_set',ref.object_id,key.points));values[key.points]=value
        if new: self._array_elements+=1;self._dict_key_units+=len(key.points)
    def dict_delete(self,ref,key):
        _,values=self._dict(ref)
        if not isinstance(key,UnicodeText): fail('INVALID_PROGRAM','dictionary key')
        if key.points not in values: raise VMThrow('python.KeyError')
        self._log(('dict_delete',ref.object_id,key.points));del values[key.points];self._array_elements-=1;self._dict_key_units-=len(key.points)
    def events(self): return tuple(self._events)

@dataclass(frozen=True)
class Completion:
    """Normal, return, or typed/dynamic throw; host exceptions are never swallowed."""
    kind: str
    value: object = None
    def __post_init__(self):
        if self.kind not in ('normal','return','throw'): fail('INVALID_PROGRAM','completion kind')
        if self.kind=='throw' and not isinstance(self.value,(ExceptionValue,DynamicValue)) and (not isinstance(self.value,str) or not self.value): fail('INVALID_PROGRAM','exception type')
    @classmethod
    def normal(cls,value=None): return cls('normal',value)
    @classmethod
    def returning(cls,value=None): return cls('return',value)
    @classmethod
    def throwing(cls,type_name): return cls('throw',type_name)

def try_catch_finally(body, handlers, cleanup):
    """Execute exact-type catches and Java-style finally completion precedence.

    `body`, selected handler and `cleanup` return Completion. A VMThrow from any
    callback is converted to a typed throw; unrelated host exceptions propagate.
    Subtyping, Java exception objects and graph-level regions are not implemented.
    """
    if not callable(body) or not isinstance(handlers,dict) or not callable(cleanup): fail('INVALID_PROGRAM','exception region')
    if any(not isinstance(k,str) or not k or not callable(v) for k,v in handlers.items()): fail('INVALID_PROGRAM','exception handler')
    def invoke(fn):
        try: result=fn()
        except VMThrow as ex: return Completion.throwing(ex.type_name)
        if not isinstance(result,Completion): fail('INVALID_PROGRAM','region completion')
        return result
    pending=invoke(body)
    if pending.kind=='throw' and isinstance(pending.value,str) and pending.value in handlers: pending=invoke(handlers[pending.value])
    final=invoke(cleanup)
    return pending if final.kind=='normal' else final

_EXCEPTION_PARENT={
    'javascript.TypeError':'javascript.Error',
    'javascript.ReferenceError':'javascript.Error',
    'javascript.RangeError':'javascript.Error',
    'java.lang.ArithmeticException':'java.lang.RuntimeException',
    'java.lang.NullPointerException':'java.lang.RuntimeException',
    'java.lang.NegativeArraySizeException':'java.lang.RuntimeException',
    'java.lang.ArrayIndexOutOfBoundsException':'java.lang.IndexOutOfBoundsException',
    'java.lang.StringIndexOutOfBoundsException':'java.lang.IndexOutOfBoundsException',
    'java.lang.IndexOutOfBoundsException':'java.lang.RuntimeException',
    'java.lang.RuntimeException':'java.lang.Exception',
    'java.lang.Exception':'java.lang.Throwable',
}

def exception_matches(thrown,caught):
    """Known Java exception hierarchy; unknown names match only exactly."""
    if not isinstance(caught,str): fail('INVALID_PROGRAM','exception type')
    if isinstance(thrown,ExceptionValue): return thrown.type_name==caught or caught in thrown.ancestors
    if not isinstance(thrown,str): fail('INVALID_PROGRAM','exception type')
    while thrown:
        if thrown==caught: return True
        thrown=_EXCEPTION_PARENT.get(thrown)
    return False
