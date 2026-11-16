"""Experimental PHP/GMP multi-entry source with a shared project heap."""
import hashlib
import copy
import re
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_php_v02 import emit_php
from .schema_v02 import materialize
from .values_v02 import Type


def emit_php_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);unsigned_slice=any(d.get('constraint','').startswith('unsigned-slice:') for d in manifest['globals']);prefix=None;parts=[];names={};function_ids=set();input_types={};input_specs={}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            _,ops=materialize(program);input_types[module['name']+'::'+entry['name']]=[op['type'].kind for op in ops if op['op']=='input'];input_specs[module['name']+'::'+entry['name']]=[op['type'] for op in ops if op['op']=='input'];source=emit_php(program,global_manifest=manifest,_owned_aggregate=owned,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=unsigned_slice);match=re.search(r'\nfunction (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','PHP emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','PHP runtime mismatch')
            tail=re.sub(r'\b_f([0-9a-f]{32})\b',lambda m:'_f'+m.group(1)+'_'+suffix,tail)
            tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('function run(', 'function '+public+'(')
            if module['name']+'::'+entry['name'] in internal_entries:
                marker='$_heap->jsRealmUsed=true;'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','PHP script initializer layout')
                tail=tail.replace(marker,'$_heap->jsRealmUsed=true; if($_heap->jsScriptInitializerUsed) throw new RuntimeException("CONFLICT: script initializer already invoked"); $_heap->jsScriptInitializerUsed=true;',1)
            elif guard_lifecycle:
                marker='$_heap=$project->heap;'
                if tail.count(marker)!=1: fail('INVALID_PROGRAM','PHP project lifecycle layout')
                tail=tail.replace(marker,'if($project->initializationState!==0) throw new RuntimeException("CONFLICT: project initialization unavailable"); '+marker,1)
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key="hex2bin('"+name.encode('utf-8').hex()+"')"
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='['+', '.join(str(x) for x in value.units)+']'
        elif kind=='unicode': expression='['+', '.join(str(x) for x in value.points)+']'
        elif kind=='f64': expression="new F64(hex2bin('"+format(value.bits,'016x')+"'))"
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='new Dynamic("'+repr(Type(value.type.kind))+'",null)'
        elif kind in ('i32','i64','bigint'): expression="gmp_init('"+str(value)+"',10)"
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression='["kind"=>"'+value['kind']+'","values"=>['+', '.join('"'+x+'"' for x in value.get('values',[]))+']]'
        else: fail('UNSUPPORTED_FEATURE','PHP project global initializer')
        values.append(key+' => '+expression)
    if unsigned_slice:
        slice_nominals={d['type']['nominal'] for d in manifest['globals'] if d.get('constraint','').startswith('unsigned-slice:')}
        if collection.get('initializers') or internal_entries or any(t.kind not in ('bool','i32','i64','bigint','ref','array') or t.kind=='ref' and (t.nullable or t.nominal not in slice_nominals) or t.kind=='array' and (t.nullable or t.element.nullable or t.element.kind not in ('bool','i32','i64','bigint')) for types in input_specs.values() for t in types): fail('UNSUPPORTED_FEATURE','PHP sealed slice project requires supported scalar/array or unsigned-slice inputs and no initializers')
        stack=[collection['modules']]
        while stack:
            node=stack.pop()
            if isinstance(node,dict):
                op=node.get('op')
                if isinstance(op,str) and (op.startswith('js') or op=='effectCall'): fail('UNSUPPORTED_FEATURE','PHP sealed slice project does not expose effects or JavaScript')
                stack.extend(node.values())
            elif isinstance(node,list): stack.extend(node)
        setup=['$__sealedStates=new WeakMap(); $__sealedHandles=new WeakMap();', '$__sealedState=static function($token) use ($__sealedStates) { if(!is_object($token) || !isset($__sealedStates[$token])) throw new InvalidArgumentException("invalid or closed project"); return $__sealedStates[$token]; };',
          '$__sealedNew=static function() use ($__sealedStates) { $p=newProject(['+', '.join(values)+']); $token=new stdClass(); $__sealedStates[$token]=$p; return $token; };',
          '$__sealedClose=static function($token) use ($__sealedStates,$__sealedHandles) { if(!is_object($token) || !isset($__sealedStates[$token])) throw new InvalidArgumentException("invalid or closed project"); $p=$__sealedStates[$token]; $old=[]; foreach($__sealedHandles as $h=>$record) if($record[0]===$p) $old[]=$h; foreach($old as $h) unset($__sealedHandles[$h]); unset($__sealedStates[$token]); };',
          '$__sealedSliceHandle=static function($token,$name) use ($__sealedState,$__sealedHandles) { $p=$__sealedState($token); $o=$p->heap->globalRead($name); if(!($o instanceof Obj)) throw new InvalidArgumentException("invalid slice global"); if(count($__sealedHandles)>=1000000) throw new RuntimeException("RESOURCE_LIMIT"); $h=new stdClass(); $__sealedHandles[$h]=[$p,$o,"slice",$o->kind]; return $h; };',
          '$__sealedAccess=static function($token,$name,$index) use ($__sealedState) { $p=$__sealedState($token); $o=$p->heap->globalRead($name); if(!($o instanceof Obj) || !is_int($index) || $index<0 || gmp_cmp($o->fields["length"],$index)<=0) throw new InvalidArgumentException("invalid slice access"); return [$p,$o,$index+gmp_intval($o->fields["offset"])]; };',
          '$__sealedScalar=static function($kind,$value) { if($kind==="bool") { if(!is_bool($value)) throw new InvalidArgumentException(); return $value; } if(!in_array($kind,["i32","i64","bigint"],true) || !is_string($value) || strlen($value)>4097 || !preg_match("/^-?(0|[1-9][0-9]*)$/D",$value)) throw new InvalidArgumentException(); $x=gmp_init($value,10); if($kind!=="bigint") { $bits=$kind==="i32" ? 32 : 64; if(gmp_cmp($x,gmp_neg(gmp_pow(2,$bits-1)))<0 || gmp_cmp($x,gmp_pow(2,$bits-1))>=0) throw new InvalidArgumentException(); } else _big($x); return $x; };',
          '$__sealedArray=static function($p,$handle,$kind) use ($__sealedHandles) { if(!is_object($handle) || !isset($__sealedHandles[$handle])) throw new InvalidArgumentException(); $record=$__sealedHandles[$handle]; if($record[0]!==$p || $record[2]!=="array" || $record[3]!==$kind || ($p->heap->arrays[spl_object_id($record[1])]??null)!==$record[1]) throw new InvalidArgumentException(); return $record[1]; };',
          '$__sealedNewArray=static function($token,$kind,$values) use ($__sealedState,$__sealedHandles,$__sealedScalar) { $p=$__sealedState($token); if(!in_array($kind,["bool","i32","i64","bigint"],true) || !is_array($values) || !array_is_list($values) || count($values)>1000000 || count($__sealedHandles)>=1000000) throw new InvalidArgumentException(); $checked=[]; foreach($values as $v) $checked[]=$__sealedScalar($kind,$v); $h=$p->heap; if($h->sequence+1>10000 || $h->elements+count($checked)>1000000 || count($h->events)+count($checked)+1>100000) throw new RuntimeException("RESOURCE_LIMIT"); $a=$h->arrayNew($kind,gmp_init(count($checked))); foreach($checked as $i=>$v) $h->arrayStore($a,gmp_init($i),$v); $token=new stdClass(); $__sealedHandles[$token]=[$p,$a,"array",$kind]; return $token; };',
          '$__sealedArrayRead=static function($token,$handle,$kind,$index) use ($__sealedState,$__sealedArray) { $p=$__sealedState($token); $a=$__sealedArray($p,$handle,$kind); if(!is_int($index)) throw new InvalidArgumentException(); $v=$p->heap->arrayLoad($a,gmp_init($index)); return $v instanceof GMP ? gmp_strval($v) : $v; };',
          '$__sealedArrayWrite=static function($token,$handle,$kind,$index,$value) use ($__sealedState,$__sealedArray,$__sealedScalar) { $p=$__sealedState($token); $a=$__sealedArray($p,$handle,$kind); if(!is_int($index)) throw new InvalidArgumentException(); $p->heap->arrayStore($a,gmp_init($index),$__sealedScalar($kind,$value)); };',
          '$__sealedRead=static function($token,$name,$index) use ($__sealedAccess) { [$p,$o,$i]=$__sealedAccess($token,$name,$index); return gmp_strval($p->heap->arrayLoad($o->fields["data"],gmp_init($i))); };',
          '$__sealedWrite=static function($token,$name,$index,$value) use ($__sealedAccess) { [$p,$o,$i]=$__sealedAccess($token,$name,$index); if(!is_string($value) || strlen($value)>20 || !preg_match("/^[0-9]+$/D",$value)) throw new InvalidArgumentException("invalid slice value"); $p->heap->arrayStore($o->fields["data"],gmp_init($i),gmp_init($value,10)); };',
          '$__sealedReplace=static function($token,$name,$values,$nil=false) use ($__sealedState) { $p=$__sealedState($token); if(!is_array($values) || !array_is_list($values) || !is_bool($nil)) throw new InvalidArgumentException("invalid slice"); $p->heap->globalWrite($name,["kind"=>$nil ? "goUnsignedSliceNil" : "goUnsignedSliceLiteral","values"=>$values]); };',
          '$__sealedPublic=static function($v) { if($v instanceof GMP) return gmp_strval($v); if($v===null || is_bool($v) || is_int($v) || is_string($v)) return $v; throw new RuntimeException("UNSUPPORTED_FEATURE: sealed return"); };']
        exports=['"newInitializedProject"=>$__sealedNew','"closeProject"=>$__sealedClose','"newArray"=>$__sealedNewArray','"arrayRead"=>$__sealedArrayRead','"arrayWrite"=>$__sealedArrayWrite','"unsignedSliceHandle"=>$__sealedSliceHandle','"unsignedSliceRead"=>$__sealedRead','"unsignedSliceWrite"=>$__sealedWrite','"unsignedSliceReplace"=>$__sealedReplace']
        for key,public in names.items():
            count=len(input_types[key]);local='$__sealedRun_'+public.removeprefix('run_')
            converters=' '.join('if(!is_string($args['+str(i)+']) || strlen($args['+str(i)+'])>4097 || !preg_match("/^-?(0|[1-9][0-9]*)$/D",$args['+str(i)+'])) throw new InvalidArgumentException("invalid numeric input"); $args['+str(i)+']=gmp_init($args['+str(i)+'],10);' for i,k in enumerate(input_types[key]) if k in ('i32','i64','bigint'))
            refs=' '.join('if(!is_object($args['+str(i)+']) || !isset($__sealedHandles[$args['+str(i)+']])) throw new InvalidArgumentException("invalid slice handle"); $record=$__sealedHandles[$args['+str(i)+']]; if($record[0]!==$p || $record[2]!=="slice" || $record[1]->kind!=="'+t.nominal+'") throw new InvalidArgumentException("foreign slice handle"); $args['+str(i)+']=new ObjectHandle($p->heap,$record[1]);' for i,t in enumerate(input_specs[key]) if t.kind=='ref')
            refs+=' '.join('$args['+str(i)+']=new ArrayHandle($p->heap,$__sealedArray($p,$args['+str(i)+'],"'+t.element.kind+'"));' for i,t in enumerate(input_specs[key]) if t.kind=='array')
            setup.append(local+'=static function(...$args) use ($__sealedState,$__sealedPublic,$__sealedHandles,$__sealedArray) { if(count($args)!=='+str(count+1)+') throw new InvalidArgumentException("invalid input count"); $p=$__sealedState(array_pop($args)); '+converters+' '+refs+' $args[]=$p; try { $r='+public+'(...$args); } catch(Throwable $e) { throw new RuntimeException("PROJECT_EXECUTION_ERROR"); } return ["kind"=>$r["kind"],"value"=>$__sealedPublic($r["value"])]; };')
            exports.append('"'+public+'"=>'+local)
        return {'source':prefix+'\n'.join(parts)+'\nreturn (static function() {\n'+'\n'.join(setup)+'\nreturn ['+', '.join(exports)+'];\n})();\n','public':names,'status':'unverified'}
    def php(value): return "hex2bin('"+value.encode('utf-8').hex()+"')"
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    kinds=('bool','i32','i64','bigint','f64','unicode');tags=', '.join(php(repr(Type(k)))+'=>'+php(k) for k in kinds);reversed_tags=', '.join(php(k)+'=>'+php(repr(Type(k))) for k in kinds)
    api=['function _project_value($kind,$value) { if($kind==="dynamic") { $tags=['+tags+']; if(!($value instanceof Dynamic) || !isset($tags[$value->tag()])) throw new InvalidArgumentException("invalid dynamic"); return new Dynamic($value->tag(),_project_value($tags[$value->tag()],$value->value())); } if($kind==="bool" && is_bool($value)) return $value; if($kind==="f64" && $value instanceof F64) return $value; if(($kind==="i32" || $kind==="i64" || $kind==="bigint") && $value instanceof GMP) { if($kind==="bigint") return _big($value); $bits=$kind==="i32" ? 32 : 64; if(gmp_cmp($value,gmp_neg(gmp_pow(2,$bits-1)))<0 || gmp_cmp($value,gmp_pow(2,$bits-1))>=0) throw new InvalidArgumentException(); return $value; } if($kind==="unicode" && is_array($value) && array_is_list($value) && count($value)<=1000000) { foreach($value as $v) if(!is_int($v) || $v<0 || $v>1114111) throw new InvalidArgumentException(); return $value; } throw new InvalidArgumentException("invalid field"); }',
      'function dynamicValue($kind,$value) { $tags=['+reversed_tags+']; if(!isset($tags[$kind])) throw new InvalidArgumentException(); return new Dynamic($tags[$kind],_project_value($kind,$value)); }', 'function newObject($project,$kind,$fields) { if(!($project instanceof Project) || !is_array($fields)) throw new InvalidArgumentException();']
    refs=', '.join(php(repr(Type('ref',cid,nullable)))+'=>['+', '.join(php(child) for child in classes if cid in class_mro[child])+']' for cid in classes for nullable in (False,True))
    nominal=', '.join(php(cid)+'=>'+php(repr(Type('ref',cid))) for cid in classes)
    api.extend([
      'function newJSSymbol($p,$description=null) { if(!($p instanceof Project)) throw new InvalidArgumentException(); $v=$description===null ? new Dynamic('+php(repr(Type('jsundefined')))+',null) : _jsHostText($description); return $p->heap->jsSymbolNew($v); }',
      'function jsIteratorSymbol($p) { if(!($p instanceof Project)) throw new InvalidArgumentException(); return $p->heap->jsSymbolIterator(); }',
      'function configureJSGlobalThis($p,$value) { _jsHostObject($p,$value); $h=$p->heap; if($h->jsRealmUsed || $h->jsGlobalThis!==null) throw new RuntimeException("CONFLICT: JavaScript realm already used or configured"); $h->jsGlobalThis=$value; }',
      'function bootstrapJSGlobalThis($p) { if(!($p instanceof Project) || $p->heap->jsRealmUsed || $p->heap->jsGlobalThis!==null) throw new RuntimeException("CONFLICT: JavaScript realm already used or configured"); $d=newJSObject($p); $p->heap->jsObjectDefineDataDescriptor($d->value(),array_values(unpack("C*","globalThis")),$d,true,false,true); $p->heap->jsObjectDefineDataDescriptor($d->value(),array_values(unpack("C*","undefined")),new Dynamic('+php(repr(Type('jsundefined')))+',null),false,false,false); foreach(["NaN"=>"7ff8000000000000","Infinity"=>"7ff0000000000000"] as $name=>$bits) $p->heap->jsObjectDefineDataDescriptor($d->value(),array_values(unpack("C*",$name)),new Dynamic('+php(repr(Type('f64')))+',new F64(hex2bin($bits))),false,false,false); foreach(["Object","Symbol"] as $name) $p->heap->jsObjectDefineDataDescriptor($d->value(),array_values(unpack("C*",$name)),$p->heap->jsIntrinsicCallable($name),true,false,true); $reflect=newJSObject($p); foreach(["apply","construct","defineProperty","deleteProperty","get","getOwnPropertyDescriptor","getPrototypeOf","has","isExtensible","ownKeys","preventExtensions","set","setPrototypeOf"] as $name) $p->heap->jsObjectDefineDataDescriptor($reflect->value(),array_values(unpack("C*",$name)),$p->heap->jsIntrinsicCallable("Reflect.".$name),true,false,true); $p->heap->jsObjectUpdatePropertyDataDescriptor($reflect->value(),$p->heap->jsSymbolWellKnown("toStringTag"),new Dynamic('+php(repr(Type('text')))+',array_values(unpack("C*","Reflect"))),true,false,false,true); $p->heap->jsObjectDefineDataDescriptor($d->value(),array_values(unpack("C*","Reflect")),$reflect,true,false,true); configureJSGlobalThis($p,$d); return $d; }',
      'function newJSObject($p) { if(!($p instanceof Project)) throw new InvalidArgumentException(); $h=$p->heap; $o=$h->jsObjectNew(); $h->jsSetPrototype($o,new Dynamic('+php(repr(Type('jsobject')))+',$h->jsObjectDefaultPrototype())); return new Dynamic('+php(repr(Type('jsobject')))+',$o); }',
      'function _jsHostText($v) { if(!is_array($v) || count($v)>1000000) throw new InvalidArgumentException(); foreach($v as $u) if(!is_int($u) || $u<0 || $u>65535) throw new InvalidArgumentException(); return new Dynamic('+php(repr(Type('text')))+',array_values($v)); }',
      'function _jsHostObject($p,$o) { if(!($p instanceof Project) || !($o instanceof Dynamic) || $p->heap->jsKind($o)!=="jsobject") throw new InvalidArgumentException(); return $o->value(); }',
      'function _jsHostKey($p,$key) { if(is_array($key)) return _jsHostText($key); if(!($key instanceof Dynamic) || $p->heap->jsKind($key)!=="jssymbol") throw new InvalidArgumentException(); return $key; }',
      'function _jsHostValue($p,$value) { if(!($value instanceof Dynamic)) throw new InvalidArgumentException(); if(_collectionSpec($value->tag())!==null) return _ownedCollection($p->heap,$value); $k=$p->heap->jsKind($value); if(in_array($k,["jsobject","jsfunction","jssymbol"],true)) return $value; if(in_array($k,["jsnull","jsundefined"],true)) { if($value->value()!==null) throw new InvalidArgumentException(); return $value; } if($k==="text") return _jsHostText($value->value()); return _owned_project_value($p,"dynamic",$value); }',
      'function jsGetProperty($p,$object,$key) { $o=_jsHostObject($p,$object); return $p->heap->jsObjectGetProperty($o,_jsHostKey($p,$key)); }',
      'function jsHasProperty($p,$object,$key,$own=false) { if(!is_bool($own)) throw new InvalidArgumentException(); $o=_jsHostObject($p,$object); return $p->heap->jsObjectHasProperty($o,_jsHostKey($p,$key),$own); }',
      'function jsSetProperty($p,$object,$key,$value,$define=false) { if(!is_bool($define)) throw new InvalidArgumentException(); $o=_jsHostObject($p,$object); $k=_jsHostKey($p,$key); $v=_jsHostValue($p,$value); $p->heap->jsObjectSetProperty($o,$k,$v,$define); }',
      'function jsDeleteProperty($p,$object,$key) { $o=_jsHostObject($p,$object); return $p->heap->jsObjectDeleteProperty($o,_jsHostKey($p,$key)); }'])
    api.insert(1,'function _owned_project_value($project,$kind,$value) { $refs=['+refs+']; if(isset($refs[$kind])) { $o=$value instanceof ObjectHandle ? $value->value : $value; if(!($o instanceof Obj) || ($project->heap->objects[spl_object_id($o)] ?? null)!==$o || !in_array($o->kind,$refs[$kind],true)) throw new InvalidArgumentException("invalid object ref"); return $o; } if($kind==="dynamic" && $value instanceof Dynamic) { if(_collectionSpec($value->tag())!==null) return _ownedCollection($project->heap,$value); $refs=['+refs+']; if(isset($refs[$value->tag()])) { $o=$value->value(); if(!($o instanceof Obj) || ($project->heap->objects[spl_object_id($o)] ?? null)!==$o || !in_array($o->kind,$refs[$value->tag()],true)) throw new InvalidArgumentException("invalid dynamic ref"); return new Dynamic($value->tag(),$o); } } return _project_value($kind,$value); }')
    api.insert(2,'function referenceKind($nominal) { $tags=['+nominal+']; if(!isset($tags[$nominal])) throw new InvalidArgumentException(); return $tags[$nominal]; }')
    api.insert(2,'function dynamicObject($project,$handle,$nominal) { $tags=['+nominal+']; if(!($handle instanceof ObjectHandle) || $handle->owner!==$project->heap || !isset($tags[$nominal])) throw new InvalidArgumentException(); return _owned_project_value($project,"dynamic",new Dynamic($tags[$nominal],$handle->value)); }')
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in (*kinds,'ref') or t.nullable and t.kind!='ref' for t in fields.values()): continue
        checks=[]
        for name,t in fields.items():
            value='$fields['+php(name)+']'
            if t.kind=='ref':
                converted='_owned_project_value($project,'+php(repr(Type('ref',t.nominal,t.nullable)))+','+value+')'
                if t.nullable: converted='('+value+'===null ? null : '+converted+')'
            else: converted='_project_value('+php(t.kind)+','+value+')'
            checks.append('if(!array_key_exists('+php(name)+',$fields)) throw new InvalidArgumentException(); $values['+php(name)+']='+converted+';')
        checks=' '.join(checks)
        api.append('  if($kind==='+php(cid)+') { if(count($fields)!=='+str(len(fields))+') throw new InvalidArgumentException(); $values=[]; '+checks+' return new ObjectHandle($project->heap,$project->heap->allocate($kind,$values)); }')
    api.extend(['  throw new InvalidArgumentException("unsupported object class");','}', 'function objectFields($project,$handle) { if(!($handle instanceof ObjectHandle) || $handle->owner!==$project->heap || ($project->heap->objects[spl_object_id($handle->value)] ?? null)!==$handle->value) throw new InvalidArgumentException(); $project->heap->checkOwnedAlive($handle->value); $out=[]; foreach($handle->value->fields as $k=>$v) $out[$k]=$v instanceof Obj ? new ObjectHandle($project->heap,$v) : $v; return $out; }', 'function _project_list_kind($kind) {'])
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','bigint','f64','dynamic') or length!=Type('i32'): continue
        api.append('  if($kind==='+php(cid)+') return '+php(data.element.kind)+';')
    api.extend(['  throw new InvalidArgumentException("unsupported list class");','}',
      'function newList($project,$kind,$items) { if(!($project instanceof Project) || !is_array($items) || !array_is_list($items)) throw new InvalidArgumentException(); $element=_project_list_kind($kind); $values=array_map(fn($x)=>_owned_project_value($project,$element,$x),$items); $h=$project->heap; if($h->sequence+2>10000 || $h->elements+count($values)>1000000 || count($h->events)+count($values)+2>100000) throw new RuntimeException("RESOURCE_LIMIT"); $a=$h->arrayNew($element,gmp_init(count($values))); foreach($values as $i=>$v) $h->arrayStore($a,gmp_init($i),$v); return new ObjectHandle($h,$h->allocate($kind,["data"=>$a,"length"=>gmp_init(count($values))])); }',
      'function listItems($project,$handle) { if(!($handle instanceof ObjectHandle) || $handle->owner!==$project->heap || ($project->heap->objects[spl_object_id($handle->value)] ?? null)!==$handle->value) throw new InvalidArgumentException(); _project_list_kind($handle->value->kind); $a=$handle->value->fields["data"]; $n=$handle->value->fields["length"]; if(!($a instanceof Arr) || !($n instanceof GMP) || gmp_cmp($n,count($a->values))!==0) throw new InvalidArgumentException(); return $a->values; }',
      'function newDictionary($project,$kind,$entries) { if(!($project instanceof Project) || !in_array($kind,["bool","i32","i64","bigint","f64","unicode","dynamic"'+''.join(', '+php(repr(Type('ref',cid))) for cid in classes)+'],true) || !is_array($entries) || !array_is_list($entries)) throw new InvalidArgumentException(); $checked=[]; $units=0; foreach($entries as $pair) { if(!is_array($pair) || count($pair)!==2) throw new InvalidArgumentException(); $key=_project_value("unicode",$pair[0]); $units+=count($key); if($units>1000000) throw new RuntimeException("RESOURCE_LIMIT"); $checked[]=[$key,_owned_project_value($project,$kind,$pair[1])]; } $h=$project->heap; if($h->sequence+1>10000 || $h->elements+count($checked)>1000000 || $h->keyUnits+$units>1000000 || count($h->events)+count($checked)+1>100000) throw new RuntimeException("RESOURCE_LIMIT"); $d=$h->dictNew($kind); foreach($checked as [$key,$value]) $h->dictSet($d,$key,$value); return new DictionaryHandle($h,$d); }',
      'function dictionaryItems($project,$handle) { if(!($handle instanceof DictionaryHandle) || $handle->owner!==$project->heap || ($project->heap->dictionaries[spl_object_id($handle->value)] ?? null)!==$handle->value) throw new InvalidArgumentException(); $out=[]; foreach($handle->value->values as $key=>$value) $out[]=[$key==="" ? [] : array_values(unpack("N*",$key)),($value instanceof Obj ? new ObjectHandle($project->heap,$value) : _owned_project_value($project,$handle->value->kind,$value))]; return $out; }'])
    for container,element_kinds,handle in (('array',('bool','i32','i64','bigint','f64','dynamic'),'ArrayHandle'),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'),'DictionaryHandle')):
        label='Array' if container=='array' else 'Dictionary'; inner='Arr' if container=='array' else 'PDict'
        cases=' '.join('if($kind==='+php(kind)+') $tag=$nullable ? '+php(repr(Type(container,nullable=True,element=Type(kind))))+' : '+php(repr(Type(container,element=Type(kind))))+';' for kind in element_kinds)
        api.append('function dynamic'+label+'($p,$h,$kind,$nullable=false) { if(!($p instanceof Project) || !is_bool($nullable) || $h===null && !$nullable || $h!==null && (!($h instanceof '+handle+') || $h->owner!==$p->heap || $h->value->kind!==$kind)) throw new InvalidArgumentException(); $tag=null; '+cases+' if($tag===null) throw new InvalidArgumentException(); return _ownedCollection($p->heap,new Dynamic($tag,$h===null ? null : $h->value)); }')
        api.append('function dynamic'+label+'Handle($p,$d,$kind) { if(!($p instanceof Project) || !($d instanceof Dynamic)) throw new InvalidArgumentException(); $spec=_collectionSpec($d->tag()); if($spec===null || $spec[0]!=='+php(container)+' || $spec[1]!==$kind) throw new InvalidArgumentException(); $d=_ownedCollection($p->heap,$d); $v=$d->value(); return $v===null ? null : new '+handle+'($p->heap,$v); }')
    api.extend(['function newArray($project,$kind,$items) { if(!($project instanceof Project) || !in_array($kind,["bool","i32","i64","bigint","f64","dynamic"],true) || !is_array($items) || !array_is_list($items)) throw new InvalidArgumentException(); $values=array_map(fn($x)=>_owned_project_value($project,$kind,$x),$items); $h=$project->heap; if($h->sequence+1>10000 || $h->elements+count($values)>1000000 || count($h->events)+count($values)+1>100000) throw new RuntimeException("RESOURCE_LIMIT"); $a=$h->arrayNew($kind,gmp_init(count($values))); foreach($values as $i=>$v) $h->arrayStore($a,gmp_init($i),$v); return new ArrayHandle($h,$a); }',
      'function arrayItems($project,$handle) { if(!($handle instanceof ArrayHandle) || $handle->owner!==$project->heap || ($project->heap->arrays[spl_object_id($handle->value)] ?? null)!==$handle->value) throw new InvalidArgumentException(); return array_map(fn($x)=>_owned_project_value($project,$handle->value->kind,$x),$handle->value->values); }'])
    api.extend(['function arrayAddress($project,$handle,$kind,$offset) { if(!($project instanceof Project) || !($handle instanceof ArrayHandle) || $handle->owner!==$project->heap || ($project->heap->arrays[spl_object_id($handle->value)]??null)!==$handle->value || $handle->value->kind!==$kind || !in_array($kind,["bool","i32","i64"],true)) throw new InvalidArgumentException("invalid address input"); $offset=_project_value("i64",$offset); return new AddressHandle($project->heap,$project->heap->addressArray($handle->value,$offset)); }',
      'function fieldAddress($project,$handle,$field) { if(!($project instanceof Project) || !($handle instanceof ObjectHandle) || $handle->owner!==$project->heap || ($project->heap->objects[spl_object_id($handle->value)]??null)!==$handle->value || !is_string($field)) throw new InvalidArgumentException("invalid object handle"); return new AddressHandle($project->heap,$project->heap->addressField($handle->value,$field)); }',
      'function _ownedAddress($project,$handle,$kind) { if(!($project instanceof Project) || !($handle instanceof AddressHandle) || $handle->owner!==$project->heap || !$project->heap->addressIs($handle->value,$kind)) throw new InvalidArgumentException("invalid address handle"); return $handle->value; }',
      'function addressRead($project,$handle,$kind) { return _project_value($kind,$project->heap->addressLoad(_ownedAddress($project,$handle,$kind))); }',
      'function addressWrite($project,$handle,$kind,$value) { $project->heap->addressStore(_ownedAddress($project,$handle,$kind),_project_value($kind,$value)); }',
      'function addressAdvance($project,$handle,$kind,$delta) { $p=_ownedAddress($project,$handle,$kind); return new AddressHandle($project->heap,$project->heap->addressAdd($p,_project_value("i64",$delta))); }',
      'function invalidateAddress($project,$handle,$kind) { $project->heap->invalidateAddress(_ownedAddress($project,$handle,$kind)); }'])
    startup=[]
    for step in collection.get('initializers',[]):
        call=names[step['module']+'::'+step['name']]
        startup.append('  $r='+call+'($p); if($r["kind"]!=="return") throw new VMThrow($r["value"]);')
    if startup: prefix=prefix.replace('function newProject(', 'function _newProject(',1)
    constructor='_newProject' if startup else 'newProject'
    init='\nfunction newInitializedProject($realmSetup=null) { $p='+constructor+'(['+', '.join(values)+']); if($realmSetup!==null) { if(!is_callable($realmSetup)) throw new InvalidArgumentException("invalid realm setup"); $realmSetup($p); }\n'+'\n'.join(startup)+'\n  return $p; }\n'
    if guard_lifecycle: init=init.replace(' if($realmSetup!==null) {',' $p->initializationState=1; try { if($realmSetup!==null) {',1).replace('  return $p; }','  $p->initializationState=0; return $p; } catch(Throwable $failure) { $p->initializationState=2; throw $failure; } }',1)
    return {'source':prefix+'\n'.join(parts)+'\n'.join(api)+init,'public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
