"""Direct experimental P 0.2 region lowering to standalone JavaScript."""
import json
from .codec import fail
from .schema_v02 import materialize, reject_dict_abi
from .values_v02 import Type

def emit_javascript(program, *, effect_manifest=None, global_manifest=None):
    if effect_manifest is not None:
        from .effects_v02 import validate_effect_manifest
        from .codec import canonical, parse
        validate_effect_manifest(program,effect_manifest)
        effect_manifest=parse(canonical(effect_manifest))
    if global_manifest is not None:
        from .shared_project_v02 import validate_global_manifest
        from .codec import canonical, parse
        validate_global_manifest(program,global_manifest)
        global_manifest=parse(canonical(global_manifest))
        if any(x['type']['kind'] not in ('bool','i32','i64','bigint','f64','text','unicode','bytes') for x in global_manifest['globals']): fail('UNSUPPORTED_FEATURE','JavaScript shared global type')
    classes,instructions=materialize(program)
    if global_manifest is None and any(op['op']=='input' and op['type'].kind=='address' for op in instructions): fail('UNSUPPORTED_FEATURE','JavaScript address input requires project state')
    reject_dict_abi(instructions,allow_scalar_handles=global_manifest is not None,allow_object_handles=global_manifest is not None,allow_dynamic_handles=global_manifest is not None,allow_dynamic_ref=True,allow_ref_handles=global_manifest is not None,allow_address=True)
    ref_inputs=[op['type'] for op in instructions if op['op']=='input' and op['type'].kind=='ref']
    if ref_inputs:
        for t in ref_inputs:
            for cid,fields in classes.items():
                if t.nominal in classes.mro[cid] and any(field.kind not in ('bool','i32','i64','bigint','f64','unicode','text','bytes','ref') and not (field.kind=='array' and not field.nullable and field.element.kind in ('bool','i32','i64','bigint','f64','dynamic') and not field.element.nullable) for field in fields.values()): fail('UNSUPPORTED_FEATURE','JavaScript object input field ABI')
    functions={op['id']:op for op in instructions if op['op']=='function'}
    inputs=[op for op in instructions if op['op']=='input'];input_positions={op['id']:i for i,op in enumerate(inputs)}
    def v(key): return '_v'+key
    pending=[instructions];has_cfg_jump=False
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('op')=='cfgJump': has_cfg_jump=True
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    def q(value): return json.dumps(value,ensure_ascii=True,separators=(',',':'))
    def dict_kind(t): return repr(t) if t.kind=='ref' else t.kind+('?' if t.nullable else '')
    lines=['class PException { constructor(type,ancestors,message) { this.type=type; this.ancestors=Object.freeze([...ancestors]); this.message=Object.freeze([...message]); Object.freeze(this); } }', 'class VMThrow extends Error { constructor(value) { const exceptionValue=value instanceof PException ? value : null; super(exceptionValue ? exceptionValue.type : value); this.type=exceptionValue ? exceptionValue.type : value; this.exceptionValue=exceptionValue; } }', 'const _parents = new Map([["java.lang.ArithmeticException","java.lang.RuntimeException"],["java.lang.NullPointerException","java.lang.RuntimeException"],["java.lang.NegativeArraySizeException","java.lang.RuntimeException"],["java.lang.ArrayIndexOutOfBoundsException","java.lang.IndexOutOfBoundsException"],["java.lang.StringIndexOutOfBoundsException","java.lang.IndexOutOfBoundsException"],["java.lang.IndexOutOfBoundsException","java.lang.RuntimeException"],["java.lang.RuntimeException","java.lang.Exception"],["java.lang.Exception","java.lang.Throwable"]]);', 'function _matches(thrown,caught) { if(thrown instanceof PException) return thrown.type===caught || thrown.ancestors.includes(caught); while (thrown) { if (thrown === caught) return true; thrown = _parents.get(thrown); } return false; }', 'function _div(a,b,bits) { if (b === 0n) throw new VMThrow("java.lang.ArithmeticException"); return BigInt.asIntN(bits,a / b); }', 'function _text(s) { if (s === null) throw new VMThrow("java.lang.NullPointerException"); return s; }', 'function _unicodeAt(s,i) { if (i < 0n) i += BigInt(s.length); if (i < 0n || i >= BigInt(s.length)) throw new VMThrow("python.IndexError"); return Object.freeze([s[Number(i)]]); }', 'function _codePointLength(s) { s = _text(s); let n = 0; for (let i = 0; i < s.length; i++, n++) if (s[i] >= 0xd800 && s[i] <= 0xdbff && i + 1 < s.length && s[i+1] >= 0xdc00 && s[i+1] <= 0xdfff) i++; return BigInt(n); }', 'function _codePointAt(s,index) { s = _text(s); if (index < 0n) throw new VMThrow("java.lang.StringIndexOutOfBoundsException"); let n = 0n; for (let i = 0; i < s.length; n++) { const width = s[i] >= 0xd800 && s[i] <= 0xdbff && i + 1 < s.length && s[i+1] >= 0xdc00 && s[i+1] <= 0xdfff ? 2 : 1; if (n === index) return Object.freeze(s.slice(i,i+width)); i += width; } throw new VMThrow("java.lang.StringIndexOutOfBoundsException"); }', 'function _charAt(s,i) { s = _text(s); if (i < 0n || i >= BigInt(s.length)) throw new VMThrow("java.lang.StringIndexOutOfBoundsException"); return BigInt(s[Number(i)]); }', 'function _concat(a,b) { if (a.length + b.length > 1000000) throw new Error("RESOURCE_LIMIT"); return Object.freeze(a.concat(b)); }', 'function _textEq(a,b) { return a === null || b === null ? a === b : a.length === b.length && a.every((x,i) => x === b[i]); }', 'function _execute(_heap'+''.join(', _in'+str(i) for i in range(len(inputs)))+') {']
    extras=(', _effects' if effect_manifest is not None else '')+(', _state' if global_manifest is not None else '')
    if extras: lines[-1]=lines[-1][:-3]+extras+') {'
    lines.insert(-1, 'function _f64Bits(bits) { if(typeof bits!=="bigint" || bits<0n || bits>=1n<<64n) throw new TypeError("invalid binary64 bits"); return Object.freeze({bits}); }')
    lines.insert(-1, 'function _f64Value(x) { if(!x || typeof x!=="object") throw new TypeError("invalid binary64"); return _f64Bits(x.bits); }')
    lines.insert(-1, 'function _f64Number(x) { const a=new DataView(new ArrayBuffer(8)); a.setBigUint64(0,_f64Value(x).bits); return a.getFloat64(0); }')
    lines.insert(-1, 'function _f64From(x) { const a=new DataView(new ArrayBuffer(8)); a.setFloat64(0,x); return _f64Bits(a.getBigUint64(0)); }')
    lines.insert(-1, 'function _f64Op(a,b,k) { a=_f64Number(a); b=_f64Number(b); if(k==="f64Div" && b===0) throw new VMThrow("python.ZeroDivisionError"); if(k==="f64Eq") return a===b; if(k==="f64Lt") return a<b; if(k==="f64Le") return a<=b; if(k==="f64Gt") return a>b; if(k==="f64Ge") return a>=b; return _f64From(k==="f64Add" ? a+b : k==="f64Sub" ? a-b : k==="f64Mul" ? a*b : a/b); }')
    lines.insert(-1, 'function _dynamic(tag,value) { return Object.freeze({tag,value}); }')
    lines.insert(-1, 'function _dynamicUnbox(x,tag) { if(!x || x.tag!==tag) throw new VMThrow("python.TypeError"); return x.value; }')
    lines.insert(-1, 'function _big(x) { if (typeof x!=="bigint" || (x<0n?-x:x).toString().length>4096) throw new Error("RESOURCE_LIMIT"); return x; }')
    lines.insert(-1, 'function _bigDiv(a,b,kind) { if(b===0n) throw new VMThrow("python.ZeroDivisionError"); let q=a/b, r=a%b; if(r!==0n && ((a<0n)!==(b<0n))) { q-=1n; r+=b; } return _big(kind==="floorDiv"?q:r); }')
    if effect_manifest is not None:
        lines.insert(-1, 'function _effectValue(x,kind) { if (kind === "bytes") { if (!Array.isArray(x) || x.length>1000000 || Array.from(x).some(v=>!Number.isInteger(v)||v<0||v>255)) throw new TypeError("invalid effect result"); return Object.freeze([...x]); } if (kind === "bool") { if (typeof x!=="boolean") throw new TypeError("invalid effect result"); return x; } let bits=kind === "i32" ? 32n : 64n; if (typeof x!=="bigint" || x < -(1n << (bits-1n)) || x >= (1n << (bits-1n))) throw new TypeError("invalid effect result"); return x; }')
        lines.insert(-1, 'function _bindEffects(spec,b) { if (!b || !(b.artifacts instanceof Map) || !(b.adapters instanceof Map) || !(b.permissions instanceof Set) || b.artifacts.size!==spec.length || b.adapters.size!==spec.length) throw new TypeError("invalid effect bindings"); const out=new Map(); const crypto=require("node:crypto"); for (const e of spec) { if (!b.permissions.has(e.permission)) throw new Error("effect permission denied"); const data=b.artifacts.get(e.symbol), adapter=b.adapters.get(e.symbol); if (!Buffer.isBuffer(data) || crypto.createHash("sha256").update(data).digest("hex")!==e.artifactSha256) throw new Error("adapter integrity failure"); if (typeof adapter!=="function") throw new TypeError("invalid adapter"); out.set(e.symbol,adapter); } return out; }')
    if has_cfg_jump: lines.insert(0,'class _StateRef { constructor(cell) { this.cell=cell; } } class _CfgJump { constructor(target,args) { this.target=target; this.args=args; } }')
    slot_types={}
    def emit(region,scope,indent):
        for op in region:
            kind=op['op'];prefix=indent
            if kind=='input':
                scope[op['id']]=op['type'];name='_in'+str(input_positions[op['id']]);expr=('('+name+' === null ? null : Object.freeze([...'+name+']))' if op['type'].kind in ('text','unicode','bytes') and op['type'].nullable else 'Object.freeze([...'+name+'])' if op['type'].kind in ('text','unicode','bytes') else name);lines.append(prefix+'let '+v(op['id'])+' = '+expr+';')
            elif kind=='function': continue
            elif kind=='virtualCall':
                first=next(iter(op['candidates'].values()));scope[op['id']]=functions[first]['returns'];choices='Object.fromEntries(['+', '.join('['+q(name)+', _f'+callee+']' for name,callee in sorted(op['candidates'].items()))+'])'
                lines.append(prefix+'let '+v(op['id'])+' = '+choices+'[_heap.objectClass('+v(op['receiver'])+')]('+', '.join([v(op['receiver'])]+[v(x) for x in op['args']])+').value;')
            elif kind=='call':
                scope[op['id']]=functions[op['callee']]['returns'];lines.append(prefix+'let '+v(op['id'])+' = _f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+').value;')
            elif kind=='callUnit': lines.append(prefix+'_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+');')
            elif kind=='globalLoad':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                scope[op['id']]=op['type'];lines.append(prefix+'let '+v(op['id'])+' = _state.read('+q(op['name'])+');')
            elif kind=='globalStore':
                if global_manifest is None: fail('UNSUPPORTED_FEATURE','global manifest required')
                lines.append(prefix+'_state.write('+q(op['name'])+', '+v(op['value'])+');')
            elif kind=='effectCall':
                if effect_manifest is None: fail('UNSUPPORTED_FEATURE','effect manifest required')
                scope[op['id']]=op['type'];lines.append(prefix+'let '+v(op['id'])+' = _effectValue(_effects.get('+q(op['symbol'])+')('+', '.join(v(x) for x in op['args'])+'), '+q(op['type'].kind)+');')
            elif kind=='const':
                scope[op['id']]=op['type']; value=op['value'];expr='null' if value is None else ('true' if value else 'false') if type(value) is bool else str(value)+'n';lines.append(prefix+'let '+v(op['id'])+' = '+expr+';')
            elif kind=='text': scope[op['id']]=Type('text');lines.append(prefix+'let '+v(op['id'])+' = Object.freeze('+q(op['units'])+');')
            elif kind=='not': scope[op['id']]=Type('bool');lines.append(prefix+'let '+v(op['id'])+' = !'+v(op['value'])+';')
            elif kind in ('add','sub','mul','div','floorDiv','mod','eq','lt'):
                left=v(op['left']);right=v(op['right']);t=scope[op['left']]
                if kind=='eq': expr='_textEq('+left+', '+right+')' if t.kind in ('text','unicode','bytes') else left+' === '+right;out=Type('bool')
                elif kind=='lt': expr=left+' < '+right;out=Type('bool')
                elif kind=='div': expr='_div('+left+', '+right+', '+t.kind[1:]+')';out=t
                elif kind in ('floorDiv','mod'): expr='_bigDiv('+left+', '+right+', '+q(kind)+')';out=t
                elif t.kind=='bigint': expr='_big('+left+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+right+')';out=t
                else: expr='BigInt.asIntN('+t.kind[1:]+', '+left+' '+{'add':'+','sub':'-','mul':'*'}[kind]+' '+right+')';out=t
                scope[op['id']]=out;lines.append(prefix+'let '+v(op['id'])+' = '+expr+';')
            elif kind=='f64': scope[op['id']]=Type('f64');lines.append(prefix+'let '+v(op['id'])+' = _f64Bits(0x'+op['bits']+'n);')
            elif kind=='f64Neg': scope[op['id']]=Type('f64');lines.append(prefix+'let '+v(op['id'])+' = _f64Bits('+v(op['value'])+'.bits ^ (1n<<63n));')
            elif kind in ('f64Add','f64Sub','f64Mul','f64Div','f64Eq','f64Lt','f64Le','f64Gt','f64Ge'):
                scope[op['id']]=Type('bool' if kind in ('f64Eq','f64Lt','f64Le','f64Gt','f64Ge') else 'f64');lines.append(prefix+'let '+v(op['id'])+' = _f64Op('+v(op['left'])+', '+v(op['right'])+', '+q(kind)+');')
            elif kind=='bigintToIndex':
                scope[op['id']]=Type('i32');lines.append(prefix+'if ('+v(op['value'])+' < -2147483648n || '+v(op['value'])+' >= 2147483648n) throw new VMThrow("python.IndexError");');lines.append(prefix+'let '+v(op['id'])+' = '+v(op['value'])+';')
            elif kind=='i64ToI32': scope[op['id']]=Type('i32');lines.append(prefix+'let '+v(op['id'])+' = BigInt.asIntN(32, '+v(op['value'])+');')
            elif kind=='i32ToI64': scope[op['id']]=Type('i64');lines.append(prefix+'let '+v(op['id'])+' = '+v(op['value'])+';')
            elif kind=='i32ToBigint': scope[op['id']]=Type('bigint');lines.append(prefix+'let '+v(op['id'])+' = '+v(op['value'])+';')
            elif kind=='unicodeAtBig': scope[op['id']]=Type('unicode');lines.append(prefix+'let '+v(op['id'])+' = _unicodeAt('+v(op['text'])+', '+v(op['index'])+');')
            elif kind=='bytes': scope[op['id']]=Type('bytes');lines.append(prefix+'let '+v(op['id'])+' = Object.freeze('+q(op['units'])+');')
            elif kind=='bytesConcat': scope[op['id']]=Type('bytes');lines.append(prefix+'let '+v(op['id'])+' = _concat('+v(op['left'])+', '+v(op['right'])+');')
            elif kind=='bytesLength': scope[op['id']]=Type('i32');lines.append(prefix+'let '+v(op['id'])+' = BigInt('+v(op['text'])+'.length);')
            elif kind=='bytesToUnicode': scope[op['id']]=Type('unicode');lines.append(prefix+'let '+v(op['id'])+' = Object.freeze([...'+v(op['text'])+']);')
            elif kind=='unicode': scope[op['id']]=Type('unicode');lines.append(prefix+'let '+v(op['id'])+' = Object.freeze('+q(op['points'])+');')
            elif kind=='unicodeConcat': scope[op['id']]=Type('unicode');lines.append(prefix+'let '+v(op['id'])+' = _concat('+v(op['left'])+', '+v(op['right'])+');')
            elif kind=='unicodeLength': scope[op['id']]=Type('i32');lines.append(prefix+'let '+v(op['id'])+' = BigInt('+v(op['text'])+'.length);')
            elif kind=='unicodeAt': scope[op['id']]=Type('unicode');lines.append(prefix+'let '+v(op['id'])+' = _unicodeAt('+v(op['text'])+', '+v(op['index'])+');')
            elif kind=='unicodeEquals': scope[op['id']]=Type('bool');lines.append(prefix+'let '+v(op['id'])+' = _textEq('+v(op['left'])+', '+v(op['right'])+');')
            elif kind=='textOrElse': scope[op['id']]=Type('text');lines.append(prefix+'let '+v(op['id'])+' = '+v(op['text'])+' === null ? '+v(op['fallback'])+' : '+v(op['text'])+';')
            elif kind=='textEquals': scope[op['id']]=Type('bool');lines.append(prefix+'let '+v(op['id'])+' = _textEq(_text('+v(op['left'])+'), '+v(op['right'])+');')
            elif kind=='concat': scope[op['id']]=Type('text');lines.append(prefix+'let '+v(op['id'])+' = _concat('+v(op['left'])+', '+v(op['right'])+');')
            elif kind=='length': scope[op['id']]=Type('i32');lines.append(prefix+'let '+v(op['id'])+' = BigInt(_text('+v(op['text'])+').length);')
            elif kind=='codePointLength': scope[op['id']]=Type('i32');lines.append(prefix+'let '+v(op['id'])+' = _codePointLength('+v(op['text'])+');')
            elif kind=='codePointAt': scope[op['id']]=Type('text');lines.append(prefix+'let '+v(op['id'])+' = _codePointAt('+v(op['text'])+', '+v(op['index'])+');')
            elif kind=='charAt': scope[op['id']]=Type('i32');lines.append(prefix+'let '+v(op['id'])+' = _charAt('+v(op['text'])+', '+v(op['index'])+');')
            elif kind=='exceptionNew': scope[op['id']]=Type('exception');lines.append(prefix+'let '+v(op['id'])+' = new PException('+q(op['name'])+', '+q(op['ancestors'])+', '+v(op['message'])+');')
            elif kind=='exceptionMessage': scope[op['id']]=Type('unicode');lines.append(prefix+'let '+v(op['id'])+' = '+v(op['value'])+'.message;')
            elif kind=='exceptionIs': scope[op['id']]=Type('bool');lines.append(prefix+'let '+v(op['id'])+' = _matches('+v(op['value'])+', '+q(op['name'])+');')
            elif kind=='throwValue': lines.append(prefix+'throw new VMThrow('+v(op['value'])+');')
            elif kind=='dynamicBox': scope[op['id']]=Type('dynamic');lines.append(prefix+'let '+v(op['id'])+' = _dynamic('+q(repr(scope[op['value']]))+', '+v(op['value'])+');')
            elif kind in ('jsUndefined','jsNull'):
                scope[op['id']]=Type('dynamic');lines.append(prefix+'let '+v(op['id'])+' = _dynamic('+q(repr(Type('jsundefined' if kind=='jsUndefined' else 'jsnull')))+', null);')
            elif kind=='jsObjectNew': scope[op['id']]=Type('jsobject');lines.append(prefix+'let '+v(op['id'])+' = _heap.jsObjectNew();')
            elif kind in ('jsObjectGet','jsObjectHas','jsObjectHasOwn','jsObjectDelete'):
                scope[op['id']]=Type('dynamic' if kind=='jsObjectGet' else 'bool');method={'jsObjectGet':'jsObjectGet','jsObjectHas':'jsObjectHas','jsObjectHasOwn':'jsObjectHas','jsObjectDelete':'jsObjectDelete'}[kind]
                lines.append(prefix+'let '+v(op['id'])+' = _heap.'+method+'('+v(op['object'])+', '+v(op['key'])+(', true' if kind=='jsObjectHasOwn' else '')+');')
            elif kind=='jsObjectSet': lines.append(prefix+'_heap.jsObjectSet('+v(op['object'])+', '+v(op['key'])+', '+v(op['value'])+');')
            elif kind=='jsObjectSetPrototype': lines.append(prefix+'_heap.jsSetPrototype('+v(op['object'])+', '+v(op['prototype'])+');')
            elif kind=='jsObjectKeys': scope[op['id']]=Type('jsiterator');lines.append(prefix+'let '+v(op['id'])+' = _heap.jsObjectKeys('+v(op['object'])+');')
            elif kind in ('jsIteratorNext','jsIteratorDone'):
                scope[op['id']]=Type('dynamic' if kind=='jsIteratorNext' else 'bool');lines.append(prefix+'let '+v(op['id'])+' = _heap.'+('jsIteratorNext' if kind=='jsIteratorNext' else 'jsIteratorDone')+'('+v(op['iterator'])+');')
            elif kind=='jsIteratorClose': lines.append(prefix+'_heap.jsIteratorClose('+v(op['iterator'])+');')
            elif kind in ('dynamicRefIs','dynamicRefUnbox'):
                tags=[repr(Type('ref',cid,nullable)) for cid in classes for nullable in (False,True)]
                allowed=[cid for cid in classes if op['type'].nominal in classes.mro[cid]]
                source=v(op['value']);condition=q(tags)+'.includes('+source+'.tag) && _heap.objectIs('+source+'.value, '+q(allowed)+')'
                if kind=='dynamicRefIs': scope[op['id']]=Type('bool');lines.append(prefix+'let '+v(op['id'])+' = '+condition+';')
                else: scope[op['id']]=op['type'];lines.append(prefix+'if (!('+condition+')) throw new VMThrow("python.TypeError");');lines.append(prefix+'let '+v(op['id'])+' = '+source+'.value;')
            elif kind=='dynamicIs': scope[op['id']]=Type('bool');lines.append(prefix+'let '+v(op['id'])+' = '+v(op['value'])+'.tag === '+q(repr(op['type']))+';')
            elif kind=='dynamicUnbox': scope[op['id']]=op['type'];lines.append(prefix+'let '+v(op['id'])+' = _dynamicUnbox('+v(op['value'])+', '+q(repr(op['type']))+');')
            elif kind=='dictNew': scope[op['id']]=Type('dict',element=op['element']);lines.append(prefix+'let '+v(op['id'])+' = _heap.dictNew('+q(dict_kind(op['element']))+');')
            elif kind=='dictLength': scope[op['id']]=Type('i32');lines.append(prefix+'let '+v(op['id'])+' = _heap.dictLength('+v(op['dict'])+');')
            elif kind=='dictKeyAt': scope[op['id']]=Type('unicode');lines.append(prefix+'let '+v(op['id'])+' = _heap.dictKeyAt('+v(op['dict'])+', '+v(op['index'])+');')
            elif kind=='dictContains': scope[op['id']]=Type('bool');lines.append(prefix+'let '+v(op['id'])+' = _heap.dictContains('+v(op['dict'])+', '+v(op['key'])+');')
            elif kind=='dictGet': scope[op['id']]=scope[op['dict']].element;lines.append(prefix+'let '+v(op['id'])+' = _heap.dictGet('+v(op['dict'])+', '+v(op['key'])+');')
            elif kind=='dictSet': lines.append(prefix+'_heap.dictSet('+v(op['dict'])+', '+v(op['key'])+', '+v(op['value'])+');')
            elif kind=='dictDelete': lines.append(prefix+'_heap.dictDelete('+v(op['dict'])+', '+v(op['key'])+');')
            elif kind=='addressFromArray': scope[op['id']]=Type('address',element=scope[op['array']].element);lines.append(prefix+'let '+v(op['id'])+' = _heap.addressArray('+v(op['array'])+', '+v(op['index'])+');')
            elif kind=='addressFromField': scope[op['id']]=Type('address',element=classes[scope[op['object']].nominal][op['field']]);lines.append(prefix+'let '+v(op['id'])+' = _heap.addressField('+v(op['object'])+', '+q(op['field'])+');')
            elif kind=='addressAdd': scope[op['id']]=Type('address',element=scope[op['address']].element);lines.append(prefix+'let '+v(op['id'])+' = _heap.addressAdd('+v(op['address'])+', '+v(op['delta'])+');')
            elif kind=='addressLoad': scope[op['id']]=scope[op['address']].element;lines.append(prefix+'let '+v(op['id'])+' = _heap.addressLoad('+v(op['address'])+');')
            elif kind=='addressStore': lines.append(prefix+'_heap.addressStore('+v(op['address'])+', '+v(op['value'])+');')
            elif kind in ('addressEq','addressLt','addressDiff'):
                scope[op['id']]=Type('i64' if kind=='addressDiff' else 'bool');lines.append(prefix+'let '+v(op['id'])+' = _heap.addressCompare('+v(op['left'])+', '+v(op['right'])+', '+q({'addressEq':'eq','addressLt':'lt','addressDiff':'diff'}[kind])+');')
            elif kind=='addressInvalidate': lines.append(prefix+'_heap.addressInvalidate('+v(op['base'])+');')
            elif kind=='arrayNew':
                scope[op['id']]=Type('array',element=op['element']);lines.append(prefix+'let '+v(op['id'])+' = _heap.arrayNew('+q(op['element'].kind)+', '+v(op['length'])+');')
            elif kind=='arrayLength':
                scope[op['id']]=Type('i32');lines.append(prefix+'let '+v(op['id'])+' = _heap.arrayLength('+v(op['array'])+');')
            elif kind=='arrayLoad':
                scope[op['id']]=scope[op['array']].element;lines.append(prefix+'let '+v(op['id'])+' = _heap.arrayLoad('+v(op['array'])+', '+v(op['index'])+');')
            elif kind=='arrayStore': lines.append(prefix+'_heap.arrayStore('+v(op['array'])+', '+v(op['index'])+', '+v(op['value'])+');')
            elif kind=='arrayAppend': lines.append(prefix+'_heap.arrayAppend('+v(op['array'])+', '+v(op['value'])+');')
            elif kind=='arrayPop': lines.append(prefix+'_heap.arrayPop('+v(op['array'])+');')
            elif kind=='alloc':
                scope[op['id']]=Type('ref',op['class']);fields='Object.fromEntries(['+', '.join('['+q(k)+', '+v(x)+']' for k,x in op['fields'].items())+'])'
                lines.append(prefix+'let '+v(op['id'])+' = _heap.allocate('+q(op['class'])+', '+fields+');')
            elif kind=='load':
                t=scope[op['object']];scope[op['id']]=classes[t.nominal][op['field']];lines.append(prefix+'let '+v(op['id'])+' = _heap.load('+v(op['object'])+', '+q(op['field'])+');')
            elif kind=='store': lines.append(prefix+'_heap.store('+v(op['object'])+', '+q(op['field'])+', '+v(op['value'])+');')
            elif kind=='stateScope':
                lines.append(prefix+'{')
                for slot in op['slots']: slot_types[slot['id']]=slot['type'];lines.append(indent+'  let '+v(slot['id'])+' = {value: '+v(slot['initial'])+'};')
                emit(op['body'],dict(scope),indent+'  ')
                for slot in op['slots']: del slot_types[slot['id']]
                lines.append(prefix+'}')
            elif kind=='stateGet':
                scope[op['id']]=slot_types[op['slot']];lines.append(prefix+'let '+v(op['id'])+' = '+v(op['slot'])+'.value;')
            elif kind=='stateSet': lines.append(prefix+v(op['slot'])+'.value = '+v(op['value'])+';')
            elif kind=='cfgJump':
                refs={item['index']:item['slot'] for item in op.get('slotArgs',[])}
                args=[('new _StateRef('+v(refs[i])+')' if i in refs else v(value)) for i,value in enumerate(op['args'])]
                lines.append(prefix+'throw new _CfgJump('+q(op['target'])+', ['+', '.join(args)+']);')
            elif kind=='throw': lines.append(prefix+'throw new VMThrow('+q(op['type'])+');')
            elif kind=='returnUnit': lines.append(prefix+'return {kind:"return",value:null};')
            elif kind=='return': lines.append(prefix+'return {kind:"return",value:'+v(op['value'])+'};')
            elif kind=='if':
                lines.append(prefix+'if ('+v(op['condition'])+') {');emit(op['then'],dict(scope),indent+'  ');lines.append(prefix+'} else {');emit(op['else'],dict(scope),indent+'  ');lines.append(prefix+'}')
            elif kind in ('cfg','cfgUnit'):
                blocks={b['id']:b for b in op['blocks']};numbers={b['id']:i for i,b in enumerate(op['blocks'])};pc='_pc'+(op['id'] if kind=='cfg' else op['entry']);params=[param for block in op['blocks'] for param in block['params']]
                if params: lines.append(prefix+'let '+', '.join(v(x['id']) for x in params)+';')
                if kind=='cfg': lines.append(prefix+'let '+v(op['id'])+';')
                def edge(target,args,level):
                    values=blocks[target]['params']
                    if values: lines.append(level+'['+', '.join(v(x['id']) for x in values)+'] = ['+', '.join(v(x) for x in args)+'];')
                    lines.append(level+pc+' = '+str(numbers[target])+';');lines.append(level+'continue;')
                entry=blocks[op['entry']]
                if entry['params']: lines.append(prefix+'['+', '.join(v(x['id']) for x in entry['params'])+'] = ['+', '.join(v(x) for x in op['args'])+'];')
                lines.append(prefix+'let '+pc+' = '+str(numbers[op['entry']])+';');lines.append(prefix+'while (true) {')
                if has_cfg_jump: lines.append(indent+'  try {')
                branch_indent=indent+('    ' if has_cfg_jump else '  ')
                for index,block in enumerate(op['blocks']):
                    local=dict(scope);local.update({param['id']:param['type'] for param in block['params']});lines.append(branch_indent+('if' if index==0 else 'else if')+' ('+pc+' === '+str(index)+') {')
                    emit(block['body'],local,branch_indent+'  ');term=block['term'];level=branch_indent+'  '
                    if term['kind']=='yield': lines.append(level+v(op['id'])+' = '+v(term['value'])+';');lines.append(level+'break;')
                    elif term['kind']=='yieldUnit': lines.append(level+'break;')
                    elif term['kind']=='jump': edge(term['target'],term['args'],level)
                    else:
                        lines.append(level+'if ('+v(term['condition'])+') {');edge(term['trueTarget'],term['trueArgs'],level+'  ');lines.append(level+'} else {');edge(term['falseTarget'],term['falseArgs'],level+'  ');lines.append(level+'}')
                    lines.append(branch_indent+'}')
                lines.append(branch_indent+'else { throw new Error("invalid CFG program counter"); }')
                if has_cfg_jump:
                    lines.append(indent+'  } catch (_jump) {')
                    lines.append(indent+'    if (!(_jump instanceof _CfgJump)) throw _jump;')
                    for index,block in enumerate(op['blocks']):
                        level=indent+'    ';lines.append(level+('if' if index==0 else 'else if')+' (_jump.target === '+q(block['id'])+') {')
                        if block['params']: lines.append(level+'  ['+', '.join(v(x['id']) for x in block['params'])+'] = _jump.args.map(x => x instanceof _StateRef ? x.cell.value : x);')
                        lines.append(level+'  '+pc+' = '+str(index)+';');lines.append(level+'}')
                    lines.append(indent+'    else { throw _jump; }')
                    lines.append(indent+'  }')
                lines.append(prefix+'}')
                if kind=='cfg': scope[op['id']]=op['type']
            elif kind=='loop':
                loop_scope=dict(scope)
                for item in op['state']:
                    loop_scope[item['id']]=scope[item['initial']];lines.append(prefix+'let '+v(item['id'])+' = '+v(item['initial'])+';')
                lines.append(prefix+'while (true) {');emit(op['condition'],loop_scope,indent+'  ');lines.append(indent+'  if (!'+v(op['test'])+') break;');emit(op['body'],loop_scope,indent+'  ')
                if op['state']: lines.append(indent+'  ['+', '.join(v(x['id']) for x in op['state'])+'] = ['+', '.join(v(x) for x in op['next'])+'];')
                lines.append(prefix+'}')
                for item in op['state']: scope[item['result']]=loop_scope[item['id']];lines.append(prefix+'let '+v(item['result'])+' = '+v(item['id'])+';')
            elif kind=='try':
                lines.append(prefix+'try {');emit(op['body'],dict(scope),indent+'  ');lines.append(prefix+'}')
                if op['handlers']:
                    lines.append(prefix+'catch (_error) {');lines.append(indent+'  if (!(_error instanceof VMThrow)) throw _error;')
                    handlers=[(name,body,False,None) for name,body in op['handlers'].items()] if isinstance(op['handlers'],dict) else [(item['type'],item['body'],True,item.get('bind')) for item in op['handlers']]
                    for index,(name,body,polymorphic,bind) in enumerate(handlers):
                        condition='_matches(_error.exceptionValue || _error.type, '+q(name)+')' if polymorphic else '_error.type === '+q(name)
                        lines.append(indent+'  '+('if' if index==0 else 'else if')+' ('+condition+') {');local=dict(scope)
                        if bind is not None:
                            local[bind]=Type('exception');lines.append(indent+'    if (!_error.exceptionValue) throw new Error("exception payload unavailable");');lines.append(indent+'    let '+v(bind)+' = _error.exceptionValue;')
                        emit(body,local,indent+'    ');lines.append(indent+'  }')
                    lines.extend([indent+'  else { throw _error; }',prefix+'}'])
                lines.append(prefix+'finally {');emit(op['finally'],dict(scope),indent+'  ');lines.append(prefix+'}')
            else: fail('UNSUPPORTED_FEATURE','0.2 operation lowering')
    for fn in functions.values():
        lines.append('  function _f'+fn['id']+'('+', '.join(v(x['id']) for x in fn['params'])+') {')
        emit(fn['body'],{x['id']:x['type'] for x in fn['params']},'    ');lines.append('  }')
    emit(instructions,{},'  ');lines += ['  return {kind:"normal",value:null};', '}', 'function run('+', '.join(['_in'+str(i) for i in range(len(inputs))]+(['_effectBindings'] if effect_manifest is not None else [])+(['_state'] if global_manifest is not None else []))+') {', '  if (arguments.length !== '+str(len(inputs)+(1 if effect_manifest is not None else 0)+(1 if global_manifest is not None else 0))+') throw new TypeError("input arity");']
    if effect_manifest is not None: lines.append('  const _effects = _bindEffects('+q(effect_manifest['effects'])+', _effectBindings);')
    for index,item in enumerate(inputs):
        name='_in'+str(index);kind=item['type'].kind
        if kind=='address':
            condition='!_state || !_state._storage || '+(name+' !== null && ' if item['type'].nullable else '')+'!_state._storage.heap.addressIs('+name+', '+q(item['type'].element.kind)+')'
            lines.append('  if ('+condition+') throw new TypeError("invalid address handle");');continue
        if kind=='array':
            if item['type'].element.kind not in ('bool','i32','i64','bigint','f64','dynamic') or item['type'].element.nullable: fail('UNSUPPORTED_FEATURE','JavaScript array input type')
            condition='!_state || !_state._storage || '+(name+' !== null && ' if item['type'].nullable else '')+'!_state._storage.heap.arrayIs('+name+', '+q(item['type'].element.kind)+')'
            lines.append('  if ('+condition+') throw new TypeError("invalid array handle");')
            lines.append('  '+('if ('+name+' !== null) ' if item['type'].nullable else '')+'_state._storage.heap.arrayValidate('+name+');');continue
        if kind=='ref':
            allowed=[cid for cid in classes if item['type'].nominal in classes.mro[cid]]
            condition='!_state || !_state._storage || '+(name+' !== null && ' if item['type'].nullable else '')+'!_state._storage.heap.objectIs('+name+', '+q(allowed)+')'
            lines.append('  if ('+condition+') throw new TypeError("invalid object handle");')
            lines.append('  '+('if ('+name+' !== null) ' if item['type'].nullable else '')+'_state._storage.heap.objectValidate('+name+', '+q({c['id']:c['fields'] for c in program['classes']})+');');continue
        if kind=='dict':
            condition='!_state || !_state._storage || '+(name+' !== null && ' if item['type'].nullable else '')+'!_state._storage.heap.dictIs('+name+', '+q(dict_kind(item['type'].element))+')'
            lines.append('  if ('+condition+') throw new TypeError("invalid dictionary handle");');continue
        if kind=='f64':
            lines.append('  '+name+' = _f64Value('+name+');');continue
        if kind=='bigint':
            lines.append('  _big('+name+');');continue
        condition=('typeof '+name+' !== "boolean"' if kind=='bool' else ('('+name+' !== null && ' if item['type'].nullable else '(')+'(!Array.isArray('+name+') || '+name+'.length > 1000000 || Array.from('+name+').some(x => !Number.isInteger(x) || x < 0 || x > '+('65535' if kind=='text' else '255' if kind=='bytes' else '1114111')+')))' if kind in ('text','unicode','bytes') else 'typeof '+name+' !== "bigint" || '+name+' < -(1n << '+str(int(kind[1:])-1)+'n) || '+name+' >= (1n << '+str(int(kind[1:])-1)+'n)')
        lines.append('  if ('+condition+') throw new TypeError("invalid input");')
    lines += ['  const events = []; const dictionaries = new WeakMap(); const objects = new WeakMap(); const arrays = new WeakMap(); const addresses = new WeakMap(); const epochs = new WeakMap(); const dead = new WeakSet(); let addressCount = 0; let sequence = 0; let allocated = 0; let keyUnits = 0;', '  function _array(object) { if(object===null) throw new VMThrow("java.lang.NullPointerException"); if(typeof object!=="object" || !arrays.has(object)) throw new TypeError("invalid array handle"); return arrays.get(object); }', '  function _object(object) { if(object===null) throw new VMThrow("java.lang.NullPointerException"); if(typeof object!=="object" || !objects.has(object)) throw new TypeError("invalid object handle"); return objects.get(object); }', '  function _dict(object) { if(object===null) throw new VMThrow("java.lang.NullPointerException"); if(typeof object!=="object" || !dictionaries.has(object)) throw new TypeError("invalid dictionary handle"); return dictionaries.get(object); }', '  function _dictKey(key) { if(!Array.isArray(key) || key.length>1000000 || key.some(x=>!Number.isInteger(x)||x<0||x>1114111)) throw new TypeError("invalid dictionary key"); return key.join(","); }', '  function _dictValue(value,kind) { if(kind==="bool") { if(typeof value!=="boolean") throw new TypeError("invalid dictionary value"); } else if(kind==="i32" || kind==="i64") { const n=kind==="i32"?32n:64n; if(typeof value!=="bigint" || value<-(1n<<(n-1n)) || value>=(1n<<(n-1n))) throw new TypeError("invalid dictionary value"); } else if(kind==="bigint") return _big(value); else if(kind==="f64") return _f64Value(value); else if(kind==="unicode" || kind==="unicode?") { if(value===null && kind==="unicode?") return null; _dictKey(value); return Object.freeze([...value]); } return value; }', '  function _record(event) { if (events.length >= 100000) throw new Error("RESOURCE_LIMIT"); events.push(event); }', '  function _addressMint(base,field,offset,kind) { if(dead.has(base)) throw new VMThrow("c.UndefinedBehavior"); if(addressCount>=10000) throw new Error("RESOURCE_LIMIT"); const p=Object.freeze({}); addresses.set(p,{base,field,offset,kind,epoch:epochs.get(base)||0}); addressCount++; return p; }', '  const heap = {', '    dictCreate(kind,entries) { const pending=[], seen=new Set(); let extraKeys=0; for(const pair of entries) { if(!Array.isArray(pair) || pair.length!==2) throw new TypeError("invalid dictionary entry"); const key=[...pair[0]], encoded=_dictKey(key), value=_dictValue(pair[1],kind); pending.push([key,value]); if(!seen.has(encoded)) { seen.add(encoded); extraKeys+=key.length; } } if(sequence>=10000 || allocated+seen.size>1000000 || keyUnits+extraKeys>1000000 || events.length+1+pending.length>100000) throw new Error("RESOURCE_LIMIT"); const d=this.dictNew(kind); for(const [key,value] of pending) this.dictSet(d,key,value); return d; },', '    dictNew(kind) { if(sequence>=10000) throw new Error("RESOURCE_LIMIT"); const object=Object.freeze({id:++sequence}); dictionaries.set(object,{kind,values:new Map()}); _record(["dict_new",object.id]); return object; },', '    dictIs(object,kind) { return object!==null && typeof object==="object" && dictionaries.has(object) && dictionaries.get(object).kind===kind; },', '    dictLength(object) { const d=_dict(object); _record(["dict_length",object.id]); return BigInt(d.values.size); },', '    dictKeyAt(object,index) { const d=_dict(object); if(index<0n || index>=BigInt(d.values.size)) throw new VMThrow("python.IndexError"); _record(["dict_key_at",object.id,Number(index)]); return Object.freeze([...Array.from(d.values.values())[Number(index)].key]); },', '    dictContains(object,key) { const d=_dict(object), k=_dictKey(key); _record(["dict_contains",object.id,[...key]]); return d.values.has(k); },', '    dictGet(object,key) { const d=_dict(object), k=_dictKey(key); if(!d.values.has(k)) throw new VMThrow("python.KeyError"); _record(["dict_get",object.id,[...key]]); return d.values.get(k).value; },', '    dictSet(object,key,value) { const d=_dict(object), k=_dictKey(key), fresh=!d.values.has(k); value=_dictValue(value,d.kind); if(fresh && (allocated>=1000000 || keyUnits+key.length>1000000)) throw new Error("RESOURCE_LIMIT"); _record(["dict_set",object.id,[...key]]); d.values.set(k,{key:[...key],value}); if(fresh) { allocated++; keyUnits+=key.length; } },', '    dictDelete(object,key) { const d=_dict(object), k=_dictKey(key); if(!d.values.has(k)) throw new VMThrow("python.KeyError"); _record(["dict_delete",object.id,[...key]]); d.values.delete(k); allocated--; keyUnits-=key.length; },', '    arrayNew(element,length) { if (length < 0n) throw new VMThrow("java.lang.NegativeArraySizeException"); if (length > 1000000n || allocated + Number(length) > 1000000 || sequence >= 10000) throw new Error("RESOURCE_LIMIT"); allocated += Number(length); const object = Object.freeze({id:++sequence}); arrays.set(object,{element,values:Array(Number(length)).fill(element === "bool" ? false : (element === "i32" || element === "i64" || element === "bigint") ? 0n : element === "f64" ? _f64Bits(0n) : element === "dynamic" ? _dynamic('+q(repr(Type('bool')))+',false) : null)}); _record(["array_new",object.id,Number(length)]); return object; },', '    arrayIs(object,element) { return object!==null && typeof object==="object" && arrays.has(object) && arrays.get(object).element===element; },', '    arrayValidate(object) { const a=_array(object); a.values=a.values.map(value=>_globalValue(value,{kind:a.element})); },', '    arrayCreate(element,items) { if(!["bool","i32","i64","bigint","f64","dynamic"].includes(element) || !Array.isArray(items)) throw new TypeError("invalid array contract"); const values=items.map(value=>_globalValue(value,{kind:element})); if(sequence>=10000 || allocated+values.length>1000000 || events.length+1+values.length>100000) throw new Error("RESOURCE_LIMIT"); const a=this.arrayNew(element,BigInt(values.length)); for(let i=0;i<values.length;i++) this.arrayStore(a,BigInt(i),values[i]); return a; },', '    arrayLength(object) { const a=_array(object); _record(["array_length",object.id]); return BigInt(a.values.length); },', '    arrayLoad(object,index) { const a=_array(object); if (index < 0n || index >= BigInt(a.values.length)) throw new VMThrow("java.lang.ArrayIndexOutOfBoundsException"); _record(["array_load",object.id,Number(index)]); return a.values[Number(index)]; },', '    arrayStore(object,index,value) { const a=_array(object); if (index < 0n || index >= BigInt(a.values.length)) throw new VMThrow("java.lang.ArrayIndexOutOfBoundsException"); _record(["array_store",object.id,Number(index)]); a.values[Number(index)] = value; },', '    arrayAppend(object,value) { const a=_array(object); if (a.values.length >= 1000000 || allocated >= 1000000) throw new Error("RESOURCE_LIMIT"); _record(["array_append",object.id,a.values.length]); a.values.push(value); allocated++; epochs.set(object,(epochs.get(object)||0)+1); },', '    arrayPop(object) { const a=_array(object); if (!a.values.length) throw new VMThrow("java.lang.ArrayIndexOutOfBoundsException"); _record(["array_pop",object.id,a.values.length-1]); a.values.pop(); allocated--; epochs.set(object,(epochs.get(object)||0)+1); },', '    addressIs(p,kind) { return p!==null && typeof p==="object" && addresses.has(p) && addresses.get(p).kind===kind; },',
           '    addressRecord(p) { if(p===null) throw new VMThrow("c.UndefinedBehavior"); const a=addresses.get(p); if(!a) throw new TypeError("invalid address handle"); if(dead.has(a.base) || (epochs.get(a.base)||0)!==a.epoch) throw new VMThrow("c.UndefinedBehavior"); const length=a.field===null ? BigInt(_array(a.base).values.length) : 1n; if(a.offset<0n || a.offset>length) throw new VMThrow("c.UndefinedBehavior"); return {...a,length}; },',
           '    addressArray(base,offset) { if(base===null) throw new VMThrow("c.UndefinedBehavior"); const a=_array(base); if(typeof offset!=="bigint") throw new TypeError("invalid address offset"); if(offset<0n || offset>BigInt(a.values.length)) throw new VMThrow("c.UndefinedBehavior"); return _addressMint(base,null,offset,a.element); },',
           '    addressField(base,field) { if(base===null) throw new VMThrow("c.UndefinedBehavior"); const o=_object(base), specs='+q({cid:{name:t.kind for name,t in fields.items() if t.kind in ('bool','i32','i64')} for cid,fields in classes.items()})+'; if(!Object.hasOwn(specs,o.type) || !Object.hasOwn(specs[o.type],field)) throw new TypeError("invalid field"); return _addressMint(base,field,0n,specs[o.type][field]); },',
           '    addressAdd(p,delta) { const a=this.addressRecord(p); if(typeof delta!=="bigint") throw new TypeError("invalid address delta"); const offset=a.offset+delta; if(offset<0n || offset>a.length) throw new VMThrow("c.UndefinedBehavior"); return _addressMint(a.base,a.field,offset,a.kind); },',
           '    addressLoad(p) { const a=this.addressRecord(p); if(a.offset===a.length) throw new VMThrow("c.UndefinedBehavior"); return _dictValue(a.field===null ? this.arrayLoad(a.base,a.offset) : this.load(a.base,a.field),a.kind); },',
           '    addressStore(p,value) { const a=this.addressRecord(p); if(a.offset===a.length) throw new VMThrow("c.UndefinedBehavior"); value=_dictValue(value,a.kind); if(a.field===null) this.arrayStore(a.base,a.offset,value); else this.store(a.base,a.field,value); },',
           '    addressCompare(p,q,op) { if(op==="eq" && (p===null || q===null)) return p===q; const a=this.addressRecord(p),b=this.addressRecord(q); if(a.base!==b.base || a.field!==b.field) throw new VMThrow("c.UnsupportedPointerComparison"); return op==="eq" ? a.offset===b.offset : op==="lt" ? a.offset<b.offset : a.offset-b.offset; },',
           '    addressInvalidate(base) { if(base===null || typeof base!=="object" || (!arrays.has(base) && !objects.has(base))) throw new TypeError("invalid address base"); dead.add(base); },',
           '    objectClass(object) { return _object(object).type; },', '    objectIs(object,allowed) { return object!==null && typeof object==="object" && objects.has(object) && allowed.includes(objects.get(object).type); },', '    objectValidate(object,specs,seen=new Set(),depth=0) { if(depth>128) throw new Error("RESOURCE_LIMIT"); if(seen.has(object)) return; seen.add(object); const o=_object(object), spec=specs[o.type], allowed='+q({cid:[child for child in classes if cid in classes.mro[child]] for cid in classes})+'; if(!spec || Object.keys(o.fields).length!==spec.length) throw new TypeError("invalid object fields"); const values=Object.create(null); for(const f of spec) { if(!Object.hasOwn(o.fields,f.name)) throw new TypeError("invalid object field"); if(f.type.kind==="ref") { const v=o.fields[f.name]; if(v===null && f.type.nullable) values[f.name]=null; else { if(!this.objectIs(v,allowed[f.type.nominal] || [])) throw new TypeError("invalid object reference"); this.objectValidate(v,specs,seen,depth+1); values[f.name]=v; } } else if(f.type.kind==="array") { if(!this.arrayIs(o.fields[f.name],f.type.element.kind)) throw new TypeError("invalid array field"); this.arrayValidate(o.fields[f.name]); values[f.name]=o.fields[f.name]; } else values[f.name]=_globalValue(o.fields[f.name],f.type); } if(spec.length===2 && spec.some(f=>f.name==="data" && f.type.kind==="array") && spec.some(f=>f.name==="length" && f.type.kind==="i32") && BigInt(_array(values.data).values.length)!==values.length) throw new TypeError("invalid list length"); o.fields=values; },', '    allocate(type,fields) { if (sequence >= 10000) throw new Error(\"RESOURCE_LIMIT\"); const object = Object.freeze({id: ++sequence}); objects.set(object,{type,fields:{...fields}}); _record(["allocate",object.id,type]); return object; },', '    load(object,field) { const o=_object(object); _record(["load",object.id,field]); return o.fields[field]; },', '    store(object,field,value) { const o=_object(object); _record(["store",object.id,field]); o.fields[field] = value; }', '  };', '  try { return {result:_execute(heap'+''.join(', _in'+str(i) for i in range(len(inputs)))+(', _effects' if effect_manifest is not None else '')+(', _state' if global_manifest is not None else '')+'),events}; }', '  catch (error) { if (!(error instanceof VMThrow)) throw error; return {result:{kind:"throw",value:error.exceptionValue || error.type},events}; }', '}', 'module.exports = {run, VMThrow};']
    heap_start=lines.index('  const heap = {')
    lines.insert(heap_start,'  const jsObjects=new WeakMap(), jsIterators=new WeakMap(); let jsKeyUnits=0, jsIteratorUnits=0;')
    heap_end=lines.index('  };',heap_start)
    lines.insert(heap_end,',   jsObjectNew() { if(sequence>=10000) throw new Error("RESOURCE_LIMIT"); const o=Object.freeze({id:++sequence}); jsObjects.set(o,{properties:new Map(),prototype:null}); _record(["js_object_new",o.id]); return o; }, jsSetPrototype(o,v) { const obj=jsObjects.get(o); if(!obj || !v) throw new TypeError("invalid JavaScript object"); let p; if(v.tag==='+q(repr(Type('jsnull')))+') p=null; else if(v.tag==='+q(repr(Type('jsobject')))+' && jsObjects.has(v.value)) p=v.value; else throw new VMThrow("javascript.TypeError"); for(let x=p;x!==null;x=jsObjects.get(x).prototype) if(x===o) throw new VMThrow("javascript.TypeError"); _record(["js_prototype_set",o.id]); obj.prototype=p; }, jsObjectGet(o,key) { const base=jsObjects.get(o); if(!base) throw new TypeError("invalid JavaScript object"); const k=key.join(","); for(let x=o;x!==null;x=jsObjects.get(x).prototype) { const p=jsObjects.get(x).properties; if(p.has(k)) { _record(["js_property_get",o.id,key]); return p.get(k).value; } } _record(["js_property_get",o.id,key]); return _dynamic('+q(repr(Type('jsundefined')))+',null); }, jsObjectHas(o,key,own=false) { if(!jsObjects.has(o)) throw new TypeError("invalid JavaScript object"); const k=key.join(","); let found=false; for(let x=o;x!==null;x=own ? null : jsObjects.get(x).prototype) if(jsObjects.get(x).properties.has(k)) { found=true; break; } _record(["js_property_has",o.id,key,own]); return found; }, jsObjectSet(o,key,value) { const obj=jsObjects.get(o); if(!obj) throw new TypeError("invalid JavaScript object"); const k=key.join(","), fresh=!obj.properties.has(k); if(fresh && (obj.properties.size>=1000000 || keyUnits+key.length>1000000)) throw new Error("RESOURCE_LIMIT"); _record(["js_property_set",o.id,key]); obj.properties.set(k,{key:[...key],value}); if(fresh) keyUnits+=key.length; }, jsObjectDelete(o,key) { const obj=jsObjects.get(o); if(!obj) throw new TypeError("invalid JavaScript object"); const k=key.join(","); _record(["js_property_delete",o.id,key]); if(obj.properties.delete(k)) keyUnits-=key.length; return true; }, jsObjectKeys(o) { const obj=jsObjects.get(o); if(!obj) throw new TypeError("invalid JavaScript object"); const keys=Array.from(obj.properties.values(),x=>x.key), index=k=>{ if(!k.length || k.length>10 || k.some(x=>x<48 || x>57) || (k.length>1 && k[0]===48)) return null; const n=Number(String.fromCharCode(...k)); return n<4294967295 ? n : null; }; const ordered=keys.filter(k=>index(k)!==null).sort((a,b)=>index(a)-index(b)).concat(keys.filter(k=>index(k)===null)); const size=ordered.reduce((n,k)=>n+k.length+1,0); if(sequence>=10000 || jsIteratorUnits+size>1000000) throw new Error("RESOURCE_LIMIT"); const it=Object.freeze({id:++sequence}); _record(["js_keys_iterator",o.id]); jsIteratorUnits+=size; jsIterators.set(it,{keys:ordered,index:0,done:false}); return it; }, jsIteratorNext(it) { const x=jsIterators.get(it); if(!x) throw new TypeError("invalid iterator"); _record(["js_iterator_next",it.id]); if(x.done || x.index>=x.keys.length) { x.done=true; return _dynamic('+q(repr(Type('jsundefined')))+',null); } return _dynamic('+q(repr(Type('text')))+',Object.freeze([...x.keys[x.index++]])); }, jsIteratorDone(it) { const x=jsIterators.get(it); if(!x) throw new TypeError("invalid iterator"); return x.done; }, jsIteratorClose(it) { const x=jsIterators.get(it); if(!x) throw new TypeError("invalid iterator"); _record(["js_iterator_close",it.id]); x.done=true; }')
    if global_manifest is not None:
        for i,line in enumerate(lines):
            if line.startswith('  function _dictValue('): lines[i]=line.replace('else if(kind==="bigint")', 'else if(kind==="dynamic") return _globalValue(value,{kind:"dynamic"}); else if(kind==="bigint")')
        contract=json.dumps(global_manifest,ensure_ascii=True,sort_keys=True,separators=(',',':'))
        start=lines.index('  const events = []; const dictionaries = new WeakMap(); const objects = new WeakMap(); const arrays = new WeakMap(); const addresses = new WeakMap(); const epochs = new WeakMap(); const dead = new WeakSet(); let addressCount = 0; let sequence = 0; let allocated = 0; let keyUnits = 0;');end=lines.index('  };',start)
        heap_lines=lines[start:end+1];del lines[start:end+1]
        # Owned aggregate graphs are opt-in; ordinary P reference behavior is unchanged.
        heap_lines[0]+=' const ownedRoots=new WeakMap(), ownedGraphs=new WeakMap(), ownedEdges=new WeakMap();'
        for i,line in enumerate(heap_lines):
            if line.startswith('  function _object('): heap_lines[i]=line.replace('return objects.get(object);', 'if(ownedRoots.has(object) && dead.has(object)) throw new VMThrow("c.UndefinedBehavior"); return objects.get(object);')
            elif 'addressInvalidate(base) {' in line: heap_lines[i]=line.replace('dead.add(base);', 'const owner=ownedRoots.get(base); if(owner && owner!==base) throw new TypeError("cannot invalidate owned subobject"); for(const node of ownedGraphs.get(base) || [base]) dead.add(node);')
            elif 'store(object,field,value) {' in line: heap_lines[i]=line.replace('_record(["store",object.id,field]);', 'if(ownedEdges.get(object)?.has(field) && o.fields[field]!==value) throw new TypeError("owned subobject cannot be rebound"); _record(["store",object.id,field]);')
        heap_lines.insert(-1,',   claimOwnedRoots(roots,specs) { const plans=new Map(), owners=new Map(), edges=[]; for(const root of roots) { if(plans.has(root)) continue; const pending=[root], nodes=new Set(); while(pending.length) { const ref=pending.pop(), obj=_object(ref), spec=specs[obj.type]; if(nodes.has(ref)) throw new TypeError("aliased or cyclic owned subobject"); if(dead.has(ref)) throw new VMThrow("c.UndefinedBehavior"); const owner=ownedRoots.get(ref) || owners.get(ref); if(owner && owner!==root) throw new TypeError("subobject already owned"); if(!spec) throw new TypeError("unknown owned class"); nodes.add(ref); owners.set(ref,root); for(const f of spec) { if(["bool","i32","i64"].includes(f.type.kind)) continue; if(f.type.kind!=="ref" || f.type.nullable) throw new TypeError("unsupported owned field"); edges.push([ref,f.name]); pending.push(obj.fields[f.name]); } } const old=ownedGraphs.get(root); if(old && (old.size!==nodes.size || [...nodes].some(x=>!old.has(x)))) throw new TypeError("owned graph changed"); plans.set(root,nodes); } for(const [node,root] of owners) ownedRoots.set(node,root); for(const [root,nodes] of plans) ownedGraphs.set(root,nodes); for(const [node,field] of edges) { if(!ownedEdges.has(node)) ownedEdges.set(node,new Set()); ownedEdges.get(node).add(field); } }')
        ref_tags={repr(Type('ref',cid,nullable)):[child for child in classes if cid in classes.mro[child]] for cid in classes for nullable in (False,True)}
        nominal_tags={cid:repr(Type('ref',cid)) for cid in classes}
        ref_helper='  function _ownedValue(kind,value) { if(kind!=="dynamic") return _globalValue(value,{kind}); const tags='+q(ref_tags)+'; if(value && Object.hasOwn(tags,value.tag)) { const object=value.value; if(object===null || typeof object!=="object" || !objects.has(object) || !tags[value.tag].includes(objects.get(object).type)) throw new TypeError("invalid dynamic reference"); return _dynamic(value.tag,object); } return _globalValue(value,{kind}); }'
        heap_lines.insert(1,ref_helper)
        heap_lines=[line.replace('else if(kind==="bigint")', 'else if(Object.hasOwn('+q(ref_tags)+',kind)) { const tags='+q(ref_tags)+'; if(value===null || typeof value!=="object" || !objects.has(value) || !tags[kind].includes(objects.get(value).type)) throw new TypeError("invalid object reference"); return value; } else if(kind==="bigint")') if line.startswith('  function _dictValue(') else line for line in heap_lines]
        heap_lines=[line.replace('_globalValue(value,{kind:element})','_ownedValue(element,value)').replace('_globalValue(value,{kind:a.element})','_ownedValue(a.element,value)').replace('_globalValue(value,{kind:"dynamic"})','_ownedValue("dynamic",value)') for line in heap_lines]
        heap_lines=[line.replace('    objectClass(object) {', '    referenceKind(nominal) { const tags='+q(nominal_tags)+'; if(!Object.hasOwn(tags,nominal)) throw new TypeError("unknown class"); return tags[nominal]; }, dictKindAllowed(kind) { return ["bool","i32","i64","bigint","f64","unicode","dynamic"].includes(kind) || Object.hasOwn('+q(ref_tags)+',kind); }, dynamicObject(object,nominal) { const tags='+q(nominal_tags)+'; if(!Object.hasOwn(tags,nominal)) throw new TypeError("unknown class"); return _ownedValue("dynamic",{tag:tags[nominal],value:object}); }, objectClass(object) {') for line in heap_lines]
        lines[start:start]=['  if (!_state || _state.contract !== '+q(contract)+' || !_state._storage) throw new TypeError("invalid project state");', '  const {heap,events} = _state._storage; const eventStart=events.length;']
        insert_at=next(i for i,x in enumerate(lines) if x.startswith('function _execute('))
        object_specs={item['id']:item['fields'] for item in program['classes']}
        dynamic_tags={repr(Type(kind)):kind for kind in ('bool','i32','i64','bigint','f64','unicode')}
        helper=['function _makeHeap() {']+heap_lines+['  return {heap,events,record:_record,isVMThrow:error=>error instanceof VMThrow};','}',
            'function _globalValue(value,t) { if(t.kind==="dynamic") { const tags='+q(dynamic_tags)+'; if(!value || typeof value!=="object" || !Object.hasOwn(tags,value.tag)) throw new TypeError("invalid dynamic value"); return _dynamic(value.tag,_globalValue(value.value,{kind:tags[value.tag]})); } if(value===null && t.nullable) return null; if(t.kind==="bool") { if(typeof value!=="boolean") throw new TypeError("invalid global value"); return value; } if(t.kind==="f64") return _f64Value(value); if(t.kind==="bigint") return _big(value); if(t.kind==="i32" || t.kind==="i64") { const n=t.kind==="i32"?32n:64n; if(typeof value!=="bigint" || value<-(1n<<(n-1n)) || value>=(1n<<(n-1n))) throw new TypeError("invalid global value"); return value; } const max=t.kind==="bytes"?255:t.kind==="text"?65535:1114111; if(!Array.isArray(value) || value.length>1000000 || Array.from(value).some(x=>!Number.isInteger(x)||x<0||x>max)) throw new TypeError("invalid global value"); return Object.freeze([...value]); }',
            'function createProjectState(initial) { const spec='+q(global_manifest['globals'])+'; if(!(initial instanceof Map) || initial.size!==spec.length) throw new TypeError("invalid initial globals"); const slots=new Map(), types=new Map(); const storage=_makeHeap(); for(const d of spec) { if(!initial.has(d.name)) throw new TypeError("missing global"); types.set(d.name,d.type); slots.set(d.name,_globalValue(initial.get(d.name),d.type)); } return {contract:'+q(contract)+', _storage:storage, dynamic(kind,value) { const tags='+q({kind:repr(Type(kind)) for kind in ('bool','i32','i64','bigint','f64','unicode')})+'; if(!Object.hasOwn(tags,kind)) throw new TypeError("invalid dynamic kind"); return _globalValue({tag:tags[kind],value},{kind:"dynamic"}); }, referenceKind(nominal) { return storage.heap.referenceKind(nominal); }, dynamicObject(object,nominal) { return storage.heap.dynamicObject(object,nominal); }, newArray(kind,items) { return storage.heap.arrayCreate(kind,items); }, arrayAddress(array,kind,offset=0n) { if(!["bool","i32","i64"].includes(kind) || !storage.heap.arrayIs(array,kind) || typeof offset!=="bigint") throw new TypeError("invalid address input"); return storage.heap.addressArray(array,offset); }, fieldAddress(object,field) { return storage.heap.addressField(object,field); }, addressRead(address,kind) { if(!storage.heap.addressIs(address,kind)) throw new TypeError("invalid address handle"); return storage.heap.addressLoad(address); }, addressWrite(address,kind,value) { if(!storage.heap.addressIs(address,kind)) throw new TypeError("invalid address handle"); storage.heap.addressStore(address,value); }, addressAdvance(address,kind,delta) { if(!storage.heap.addressIs(address,kind) || typeof delta!=="bigint") throw new TypeError("invalid address handle"); return storage.heap.addressAdd(address,delta); }, invalidateAddress(address,kind) { if(!storage.heap.addressIs(address,kind)) throw new TypeError("invalid address handle"); storage.heap.addressInvalidate(storage.heap.addressRecord(address).base); }, invalidateAddressBase(base) { storage.heap.addressInvalidate(base); }, arrayItems(a,kind) { if(!storage.heap.arrayIs(a,kind)) throw new TypeError("invalid array handle"); const out=[]; for(let i=0,n=Number(storage.heap.arrayLength(a));i<n;i++) out.push(storage.heap.arrayLoad(a,BigInt(i))); return out; }, newList(type,items) { const specs='+q(object_specs)+'; const spec=specs[type]; if(!spec || spec.length!==2) throw new TypeError("invalid list class"); const data=spec.find(f=>f.name==="data"), length=spec.find(f=>f.name==="length"); if(!data || !length || data.type.kind!=="array" || length.type.kind!=="i32") throw new TypeError("invalid list layout"); const a=storage.heap.arrayCreate(data.type.element.kind,items); return storage.heap.allocate(type,{data:a,length:BigInt(items.length)}); }, listItems(object) { const specs='+q(object_specs)+'; const type=storage.heap.objectClass(object), spec=specs[type]; if(!spec || spec.length!==2) throw new TypeError("invalid list class"); const data=spec.find(f=>f.name==="data"), length=spec.find(f=>f.name==="length"); if(!data || !length || data.type.kind!=="array" || length.type.kind!=="i32") throw new TypeError("invalid list layout"); const a=storage.heap.load(object,"data"), n=storage.heap.load(object,"length"); if(!storage.heap.arrayIs(a,data.type.element.kind) || storage.heap.arrayLength(a)!==n) throw new TypeError("invalid list contents"); const out=[]; for(let i=0;i<Number(n);i++) out.push(storage.heap.arrayLoad(a,BigInt(i))); return out; }, newObject(type,fields) { const specs='+q(object_specs)+'; const spec=specs[type]; if(!spec || fields===null || typeof fields!=="object" || Array.isArray(fields) || Object.keys(fields).length!==spec.length) throw new TypeError("invalid object contract"); const values=Object.create(null); for(const f of spec) { if(!Object.hasOwn(fields,f.name)) throw new TypeError("unsupported object field"); if(f.type.kind==="ref") { const v=fields[f.name], allowed='+q({cid:[child for child in classes if cid in classes.mro[child]] for cid in classes})+'; if(v===null && f.type.nullable) values[f.name]=null; else { if(!storage.heap.objectIs(v,allowed[f.type.nominal] || [])) throw new TypeError("invalid object reference"); storage.heap.objectValidate(v,specs); values[f.name]=v; } } else if(f.type.kind==="array") { const v=fields[f.name]; if(!storage.heap.arrayIs(v,f.type.element.kind)) throw new TypeError("invalid array field"); storage.heap.arrayValidate(v); values[f.name]=v; } else if(["bool","i32","i64","bigint","f64","unicode","text","bytes"].includes(f.type.kind)) values[f.name]=_globalValue(fields[f.name],f.type); else throw new TypeError("unsupported object field"); } return storage.heap.allocate(type,values); }, objectFields(object) { const specs='+q(object_specs)+'; const type=storage.heap.objectClass(object), spec=specs[type]; if(!spec) throw new TypeError("unknown object class"); const fields=Object.create(null); for(const f of spec) fields[f.name]=storage.heap.load(object,f.name); return {type,fields}; }, newDictionary(kind,entries) { if(!storage.heap.dictKindAllowed(kind) || !Array.isArray(entries)) throw new TypeError("invalid dictionary contract"); return storage.heap.dictCreate(kind,entries); }, dictionaryItems(d,kind) { if(!storage.heap.dictIs(d,kind)) throw new TypeError("invalid dictionary handle"); const out=[]; const n=Number(storage.heap.dictLength(d)); for(let i=0;i<n;i++) { const key=storage.heap.dictKeyAt(d,BigInt(i)); out.push([key,storage.heap.dictGet(d,key)]); } return out; }, read(name) { if(!types.has(name)) throw new TypeError("unknown global"); storage.record(["global_load",name]); return slots.get(name); }, write(name,value) { if(!types.has(name)) throw new TypeError("unknown global"); value=_globalValue(value,types.get(name)); storage.record(["global_store",name]); slots.set(name,value); }}; }']
        lines[insert_at:insert_at]=helper
        for i,line in enumerate(lines):
            line=line.replace('!(_error instanceof VMThrow)', '!(_error instanceof VMThrow) && !(typeof _state._storage.isVMThrow === "function" && _state._storage.isVMThrow(_error))').replace('!(error instanceof VMThrow)', '!(error instanceof VMThrow) && !(typeof _state._storage.isVMThrow === "function" && _state._storage.isVMThrow(error))')
            lines[i]=line
            if line.startswith('  try { return {result:_execute('): lines[i]=line.replace('),events}; }', '),events:events.slice(eventStart)}; }')
            elif line.startswith('  catch (error) {'): lines[i]=line.replace('},events}; }','},events:events.slice(eventStart)}; }')
        lines[-1]='module.exports = {run, VMThrow, createProjectState};'
    return '\n'.join(lines)+'\n'
