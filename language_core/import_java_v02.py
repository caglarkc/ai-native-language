"""Javac-bound P 0.2 importer for a single explicit primitive-parameter entry."""
import json
import hashlib
import math
import re
import secrets
import struct
import shutil
import subprocess
import tempfile
from pathlib import Path
from .codec import fail
from .float_lower_v02 import i64_to_f64, f64_to_java_integer, bigint_to_f64
from .numeric_lower_v02 import signed_i64_to_bigint
from .bitwise_lower_v02 import bit_not, bit_binary, bit_shift, masked_shift_count
from .schema_v02 import validate
from .lower_cfg_v02 import lower_cfg
from .values_v02 import Text

def import_java(source,filename,*,java=None,program_id=None,timeout=20,entry_signature=None,source_context=None,source_level=21,graph_metadata=None,stateful=False,project_handles=False,nominal_namespace=None,_classpath=None,_external_bindings=None):
    if type(stateful) is not bool or type(project_handles) is not bool: fail('INVALID_FORMAT','Java stateful option')
    if _external_bindings is None: _external_bindings={}
    if not isinstance(_external_bindings,dict) or _classpath is not None and (not isinstance(_classpath,str) or source_context is None): fail('INVALID_FORMAT','Java resolved build context')
    if _external_bindings and _classpath is None: fail('INVALID_FORMAT','Java external bindings without classpath')
    if nominal_namespace is not None and (not isinstance(nominal_namespace,str) or not re.fullmatch(r'[0-9a-f]{64}',nominal_namespace)): fail('INVALID_FORMAT','Java nominal namespace')
    if source_level not in (17,21): fail('UNSUPPORTED_FEATURE','Java source level')
    if graph_metadata is not None and (not isinstance(graph_metadata,dict) or graph_metadata): fail('INVALID_FORMAT','Java graph metadata output')
    if not isinstance(source,str): fail('INVALID_FORMAT','Java source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','Java source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    if not isinstance(filename,str) or any(x in ('.','..') for x in filename.split('/')) or not re.fullmatch(r'(?:[A-Za-z0-9_$.-]+/)*[A-Za-z_$][A-Za-z0-9_$]*\.java',filename): fail('INVALID_FORMAT','Java filename')
    payload=raw;mode='v02'
    if source_context is not None:
        if not isinstance(source_context,dict) or not 1<=len(source_context)<=100 or filename not in source_context or source_context[filename]!=source: fail('INVALID_FORMAT','Java source context')
        chunks=[struct.pack('>I',len(source_context))];total=0
        for name,content in sorted(source_context.items()):
            if not isinstance(name,str) or any(x in ('.','..') for x in name.split('/')) or not re.fullmatch(r'(?:[A-Za-z0-9_$.-]+/)*[A-Za-z_$][A-Za-z0-9_$]*\.java',name) or not isinstance(content,str): fail('INVALID_FORMAT','Java context source')
            try: data=content.encode('utf-8'); encoded_name=name.encode('utf-8')
            except UnicodeError: fail('INVALID_FORMAT','Java context Unicode')
            total+=len(data)
            if len(data)>1024*1024 or total>32*1024*1024 or len(encoded_name)>256: fail('RESOURCE_LIMIT','Java source context')
            chunks.extend((struct.pack('>I',len(encoded_name)),encoded_name,struct.pack('>I',len(data)),data))
        payload=b''.join(chunks);mode='v02-multi'
    if stateful:
        if source_context is None: fail('INVALID_FORMAT','Java stateful graph context')
        mode='v02-graph'
    if source_level==17: mode+='-17'
    exe=java or shutil.which('java')
    if not exe: fail('UNSUPPORTED_FEATURE','JDK 21 unavailable')
    helper=(Path(__file__).parent/'java'/'Extract.java').resolve()
    command=[exe,'--source',str(source_level),str(helper),filename,mode]
    if _classpath is not None: command.extend([_classpath,*sorted(_external_bindings)])
    root=Path(__file__).resolve().parent.parent/'.agent-local';root.mkdir(parents=True,exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix='java-source-',dir=root) as directory:
            done=subprocess.run(command,input=payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,cwd=directory)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','javac deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','JDK unavailable')
    if done.returncode:
        message=done.stderr.decode('utf-8','replace')
        fail('UNSUPPORTED_FEATURE',message.split('UNSUPPORTED_FEATURE:',1)[1].strip()[:256] if 'UNSUPPORTED_FEATURE:' in message else 'JDK extraction failed')
    if len(done.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','extractor output')
    try: parsed=json.loads(done.stdout)
    except (ValueError,UnicodeError): fail('INVALID_FORMAT','extractor response')
    methods=parsed.get('methods',[])
    entries=[m for m in methods if m['public'] and (entry_signature is None or (m['signature']==entry_signature or source_context is not None and m['signature'].endswith('.'+entry_signature)))]
    if len(entries)!=1: fail('UNSUPPORTED_FEATURE','choose one public entry signature')
    issued=set()
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in issued: issued.add(value);return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident(); mapping={'int':'i32','long':'i64','double':'f64','float':'f32','boolean':'bool','java.lang.String':'text','void':'unit'}
    def class_id(name):
        if nominal_namespace is None: return ident()
        value=hashlib.sha256((nominal_namespace+'\0class\0'+name).encode('utf-8')).hexdigest()[:32]
        if value=='0'*32 or value in issued: fail('CONFLICT','Java nominal identity collision')
        issued.add(value);return value
    class_ids={item['name']:class_id(item['name']) for item in parsed.get('classes',[])}
    mapping.update({name:'ref:'+cid for name,cid in class_ids.items()})
    base_types=list(mapping.items())
    for raw,kind in base_types:
        for depth in range(1,5): mapping[raw+'[]'*depth]='array:'*depth+kind
    def descriptor(kind):
        if kind=='f32': return {'kind':'f64'}
        if kind.startswith('array:'): return {'kind':'array','element':descriptor(kind[6:]),'nullable':True}
        if kind=='text': return {'kind':'text','nullable':True}
        if kind.startswith('ref:'): return {'kind':'ref','nominal':kind[4:],'nullable':True}
        return {'kind':kind}
    classes=[];class_fields={};class_initializers={item['name']:item['initializers'] for item in parsed.get('classes',[])};class_constructor_params={item['name']:item.get('constructorParams',[]) for item in parsed.get('classes',[])};class_super_args={item['name']:item.get('superArgs',[]) for item in parsed.get('classes',[])}
    class_parents={item['name']:item.get('parent') for item in parsed.get('classes',[])}
    def is_subclass(child,parent):
        seen=set()
        while child is not None and child not in seen:
            if child==parent: return True
            seen.add(child);child=class_parents.get(child)
        return False
    names_by_id={value:name for name,value in class_ids.items()}
    def compatible_java(actual,expected):
        if actual==expected or (actual,expected) in (('i32','i64'),('i32','f64'),('i64','f64'),('i32','f32'),('i64','f32'),('f32','f64')): return True
        return actual.startswith('ref:') and expected.startswith('ref:') and is_subclass(names_by_id[actual[4:]],names_by_id[expected[4:]])
    records={item['name']:item for item in parsed.get('classes',[])}
    if project_handles and any(field.get('type')=='float' or field.get('type','').startswith('float[') for record in records.values() for field in record.get('fields',[])): fail('UNSUPPORTED_FEATURE','Java public float field requires binary32 host contract')
    def build_layout(name,active=None):
        if name in class_fields: return
        active=set() if active is None else active
        if name in active or name not in records: fail('UNRESOLVED_BINDING','Java superclass layout')
        active.add(name);item=records[name];parent=item.get('parent');fields={}
        if parent:
            build_layout(parent,active);fields.update(class_fields[parent])
        for field in item['fields']:
            if field['name'] in fields: fail('UNSUPPORTED_FEATURE','Java inherited field shadowing')
            fields[field['name']]=mapping[field['type']]
        active.remove(name);class_fields[name]=fields
    for name in records: build_layout(name)
    for item in parsed.get('classes',[]):
        fields=class_fields[item['name']]
        classes.append({'id':class_ids[item['name']],'name':item['name'],**({'parent':class_ids[item['parent']]} if item.get('parent') else {}),'fields':[{'name':name,'type':descriptor(fields[name])} for name in sorted(fields)]})
    classes.sort(key=lambda item:item['id'])
    signatures={m['signature']:(ident(),[mapping[p['type']] for p in m['params']],mapping[m['type']]) for m in methods}
    nonnull_ids=set();nonnull_text_ids=set();virtual_wrappers={};upcast_wrappers={};wrapper_definitions=[]
    def coerce(value,actual,expected,region):
        if actual==expected: return value
        if (actual,expected)==('f32','f64'): return value
        if (actual,expected)==('i64','f32'):
            bigint=signed_i64_to_bigint(region,ident,value);return bigint_to_f64(region,ident,bigint,precision=24)
        if (actual,expected)==('i32','f32'):
            converted=ident();result=ident();region.extend([{'op':'i32ToF64','id':converted,'value':value},{'op':'f64RoundF32','id':result,'value':converted}]);return result
        if (actual,expected)==('i64','f64'): return i64_to_f64(region,ident,value)
        if (actual,expected)==('i32','f64'):
            result=ident();region.append({'op':'i32ToF64','id':result,'value':value});return result
        if (actual,expected)==('i32','i64'):
            result=ident();region.append({'op':'i32ToI64','id':result,'value':value});return result
        if not compatible_java(actual,expected): fail('UNSUPPORTED_FEATURE','Java local conversion')
        key=(actual,expected)
        if key not in upcast_wrappers:
            wrapper=ident();argument=ident()
            wrapper_definitions.append({'op':'function','id':wrapper,'params':[{'id':argument,'type':descriptor(actual)}],'returns':descriptor(expected),'body':[{'op':'return','value':argument}]})
            upcast_wrappers[key]=wrapper
        result=ident();region.append({'op':'call','id':result,'callee':upcast_wrappers[key],'args':[value]})
        return result
    def virtual_candidates(call):
        if not call.get('instance'): return None
        head,_,tail=call['callee'].partition('(');owner,method=head.rsplit('.',1);method+='('+tail
        if owner not in class_ids: fail('UNRESOLVED_BINDING','Java instance owner')
        descendants=[name for name in class_ids if is_subclass(name,owner)]
        if len(descendants)<=1: return None
        _,expected,returns=signatures[call['callee']];candidates={}
        for child in descendants:
            current=child
            while current is not None and current+'.'+method not in signatures: current=class_parents.get(current)
            if current is None: fail('UNRESOLVED_BINDING','Java virtual method')
            target,params,result=signatures[current+'.'+method]
            if params[1:]!=expected[1:] or result!=returns: fail('UNSUPPORTED_FEATURE','Java override signature')
            key=(child,target)
            if key not in virtual_wrappers:
                wrapper=ident();inputs=[{'id':ident(),'type':{'kind':'ref','nominal':class_ids[child],'nullable':False}}]
                inputs.extend({'id':ident(),'type':descriptor(t)} for t in params[1:]);result_id=ident()
                if result=='unit':
                    body=[{'op':'callUnit','callee':target,'args':[p['id'] for p in inputs]},{'op':'const','id':result_id,'type':{'kind':'bool'},'value':True},{'op':'return','value':result_id}]
                    wrapper_returns={'kind':'bool'}
                else:
                    body=[{'op':'call','id':result_id,'callee':target,'args':[p['id'] for p in inputs]},{'op':'return','value':result_id}];wrapper_returns=descriptor(result)
                wrapper_definitions.append({'op':'function','id':wrapper,'params':inputs,'returns':wrapper_returns,'body':body})
                virtual_wrappers[key]=wrapper
            candidates[class_ids[child]]=virtual_wrappers[key]
        return candidates
    def check_instance_receiver(call,operands,region):
        if not call.get('instance'): return
        if not operands or not operands[0][1].startswith('ref:'): fail('INVALID_PROGRAM','Java instance receiver')
        receiver,kind=operands[0]
        if receiver in nonnull_ids: return
        null=ident();test=ident()
        region.append({'op':'const','id':null,'type':descriptor(kind),'value':None})
        region.append({'op':'eq','id':test,'left':receiver,'right':null})
        region.append({'op':'if','condition':test,'then':[{'op':'throw','type':'java.lang.NullPointerException'}],'else':[]})
    def java_string(value,kind,region):
        if kind=='text':
            if value in nonnull_text_ids: return value
            fallback=ident();result=ident();region.extend([{'op':'text','id':fallback,'units':[110,117,108,108]},{'op':'textOrElse','id':result,'text':value,'fallback':fallback}]);nonnull_text_ids.add(result);return result
        if kind in ('i32','i64'):
            if kind=='i32': value=coerce(value,'i32','i64',region)
            from .numeric_lower_v02 import signed_i64_text
            result=signed_i64_text(region,ident,value);nonnull_text_ids.add(result);return result
        if kind=='bool':
            entry=ident();yes=ident();no=ident();positive=ident();negative=ident();result=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':value,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'text','id':positive,'units':[116,114,117,101]}],'term':{'kind':'yield','value':positive}},{'id':no,'params':[],'body':[{'op':'text','id':negative,'units':[102,97,108,115,101]}],'term':{'kind':'yield','value':negative}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':'text','nullable':False},'entry':entry,'args':[],'blocks':blocks});nonnull_text_ids.add(result);return result
        fail('UNSUPPORTED_FEATURE','Java string conversion')
    def expression(x,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','expression depth')
        kind=x['kind'];typ=mapping[x['type']]
        if kind=='switchExpr':
            selector,selector_type=expression(x['selector'],region,scope,depth+1)
            if selector_type not in ('i32','text'): fail('UNSUPPORTED_FEATURE','Java switch expression selector')
            if selector_type=='text': checked=ident();region.append({'op':'length','id':checked,'text':selector})
            tests=[];blocks=[];default=None
            for case_index,case in enumerate(x['cases']):
                values=case['tests'];arm_region=[];arm_value,arm_type=expression(case['value'],arm_region,dict(scope),depth+1)
                arm_value=coerce(arm_value,arm_type,typ,arm_region);arm_id=ident();blocks.append({'id':arm_id,'params':[],'body':arm_region,'term':{'kind':'yield','value':arm_value}})
                if not values:
                    if default is not None: fail('UNSUPPORTED_FEATURE','Java switch expression duplicate default')
                    default=arm_id
                else: tests.extend((value,arm_id) for value in values)
            if default is None: fail('UNSUPPORTED_FEATURE','Java switch expression exhaustiveness')
            test_ids=[ident() for _ in tests]
            for index,(test,arm_id) in enumerate(tests):
                test_region=[];right,rt=expression(test,test_region,scope,depth+1)
                if rt!=selector_type: fail('UNSUPPORTED_FEATURE','Java switch expression case type')
                equal=ident();test_region.append({'op':'textEquals' if rt=='text' else 'eq','id':equal,'left':selector,'right':right});other=test_ids[index+1] if index+1<len(tests) else default
                blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':{'kind':'branch','condition':equal,'trueTarget':arm_id,'trueArgs':[],'falseTarget':other,'falseArgs':[]}})
            result=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':descriptor(typ),'entry':test_ids[0] if test_ids else default,'args':[],'blocks':blocks});return result,typ
        if kind=='global':
            result=ident();region.append({'op':'globalLoad','id':result,'name':x['name'],'type':descriptor(typ)});return result,typ
        if kind=='parameter':
            if x['name'] not in scope: fail('UNRESOLVED_BINDING','Java local')
            return scope[x['name']]
        if kind=='literal':
            result=ident()
            if typ=='text': region.append({'op':'text','id':result,'units':list(Text.from_string(x['value']).units)});nonnull_text_ids.add(result)
            elif typ=='f32':
                if not re.fullmatch(r'[0-9a-f]{16}',x['value']): fail('INVALID_FORMAT','Java binary32 literal')
                region.append({'op':'f64','id':result,'bits':x['value']})
            elif typ=='f64':
                try: number=float(x['value'])
                except (ValueError,OverflowError): fail('INVALID_FORMAT','Java binary64 literal')
                if not math.isfinite(number): fail('UNSUPPORTED_FEATURE','Java nonfinite literal')
                region.append({'op':'f64','id':result,'bits':struct.pack('>d',number).hex()})
            else: region.append({'op':'const','id':result,'type':{'kind':typ},'value':x['value']=='true' if typ=='bool' else x['value']})
            return result,typ
        if kind=='arrayNew':
            if not typ.startswith('array:'): fail('INVALID_PROGRAM','array type')
            length,t=expression(x['length'],region,scope,depth+1)
            if t!='i32': fail('INVALID_PROGRAM','array length type')
            result=ident();region.append({'op':'arrayNew','id':result,'element':descriptor(typ[6:]),'length':length});return result,typ
        if kind=='arrayLength':
            array,t=expression(x['array'],region,scope,depth+1)
            if not t.startswith('array:'): fail('INVALID_PROGRAM','array receiver')
            result=ident();region.append({'op':'arrayLength','id':result,'array':array});return result,'i32'
        if kind=='arrayLoad':
            array,t=expression(x['array'],region,scope,depth+1);index,index_type=expression(x['index'],region,scope,depth+1)
            if not t.startswith('array:') or index_type!='i32': fail('INVALID_PROGRAM','array load type')
            result=ident();region.append({'op':'arrayLoad','id':result,'array':array,'index':index});return result,typ
        if kind=='alloc':
            if x['type'] not in class_fields: fail('UNRESOLVED_BINDING','Java class')
            params=class_constructor_params[x['type']]; args=[expression(item,region,scope,depth+1) for item in x.get('args',[])]
            if len(args)!=len(params) or any(not compatible_java(t,mapping[p['type']]) for (_,t),p in zip(args,params)): fail('INVALID_PROGRAM','Java constructor arguments')
            args=[(coerce(value,t,mapping[p['type']],region),mapping[p['type']]) for (value,t),p in zip(args,params)]
            constructor_scope=dict(scope);constructor_scope.update({p['name']:value for p,value in zip(params,args)})
            fields={}
            for name,t in class_fields[x['type']].items():
                value=ident();default=False if t=='bool' else None if t=='text' or t.startswith(('ref:','array:')) else '0'
                region.append({'op':'f64','id':value,'bits':'0000000000000000'} if t in ('f32','f64') else {'op':'const','id':value,'type':descriptor(t),'value':default});fields[name]=value
            result=ident();region.append({'op':'alloc','id':result,'class':class_ids[x['type']],'fields':fields});nonnull_ids.add(result);constructor_scope['@this']=(result,typ)
            def initialize_class(name,current_scope,level=0):
                if level>64: fail('RESOURCE_LIMIT','Java constructor depth')
                parent=class_parents.get(name)
                if parent:
                    values=[expression(arg,region,current_scope,depth+1) for arg in class_super_args[name]];parameters=class_constructor_params[parent]
                    if len(values)!=len(parameters) or any(not compatible_java(t,mapping[p['type']]) for (_,t),p in zip(values,parameters)): fail('INVALID_PROGRAM','Java super constructor arguments')
                    values=[(coerce(value,t,mapping[p['type']],region),mapping[p['type']]) for (value,t),p in zip(values,parameters)]
                    parent_scope=dict(scope);parent_scope['@this']=(result,typ);parent_scope.update({p['name']:value for p,value in zip(parameters,values)})
                    initialize_class(parent,parent_scope,level+1)
                elif class_super_args[name]: fail('UNSUPPORTED_FEATURE','external Java super constructor arguments')
                for initializer in class_initializers[name]:
                    value,actual=expression(initializer['expression'],region,current_scope,depth+1);value=coerce(value,actual,class_fields[name][initializer['field']],region);region.append({'op':'store','object':result,'field':initializer['field'],'value':value})
            initialize_class(x['type'],constructor_scope)
            return result,typ
        if kind=='load':
            obj,obj_type=expression(x['object'],region,scope,depth+1)
            if not obj_type.startswith('ref:'): fail('INVALID_PROGRAM','field receiver')
            result=ident();region.append({'op':'load','id':result,'object':obj,'field':x['field']});return result,typ
        if kind=='narrow':
            value,t=expression(x['value'],region,scope,depth+1)
            if t!='i64' or typ!='i32': fail('INVALID_PROGRAM','Java numeric cast')
            result=ident();region.append({'op':'i64ToI32','id':result,'value':value});return result,'i32'
        if kind=='bitNot':
            value,t=expression(x['value'],region,scope,depth+1)
            if t!=typ: fail('INVALID_PROGRAM','Java bitwise type')
            return bit_not(region,ident,value,t),t
        if kind=='floatConvert':
            value,t=expression(x['value'],region,scope,depth+1)
            if typ=='f32' and t=='f64':
                result=ident();region.append({'op':'f64RoundF32','id':result,'value':value});return result,'f32'
            if not compatible_java(t,typ): fail('UNSUPPORTED_FEATURE','Java floating cast')
            return coerce(value,t,typ,region),typ
        if kind=='floatToInteger':
            value,t=expression(x['value'],region,scope,depth+1)
            if t not in ('f32','f64') or typ not in ('i32','i64'): fail('INVALID_PROGRAM','Java floating narrowing')
            return f64_to_java_integer(region,ident,value,typ),typ
        if kind=='floatUnary':
            value,t=expression(x['value'],region,scope,depth+1)
            if t not in ('f32','f64') or typ!=t: fail('INVALID_PROGRAM','Java floating unary')
            if not x['negative']: return value,t
            result=ident();region.append({'op':'f64Neg','id':result,'value':value});return result,t
        if kind=='not':
            value,t=expression(x['value'],region,scope,depth+1)
            if t!='bool': fail('INVALID_PROGRAM','boolean operand')
            result=ident();region.append({'op':'not','id':result,'value':value});return result,'bool'
        if kind=='logical':
            left,t=expression(x['left'],region,scope,depth+1)
            if t!='bool': fail('INVALID_PROGRAM','boolean operand')
            entry=ident();yes=ident();no=ident();result=ident();literal=ident();right_region=[]
            right,rt=expression(x['right'],right_region,scope,depth+1)
            if rt!='bool': fail('INVALID_PROGRAM','boolean operand')
            is_and=x['operator']=='and';constant={'op':'const','id':literal,'type':{'kind':'bool'},'value':not is_and}
            yes_body=right_region if is_and else [constant];yes_value=right if is_and else literal
            no_body=[constant] if is_and else right_region;no_value=literal if is_and else right
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},{'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_value}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return result,'bool'
        if kind=='textEquals':
            left,lt=expression(x['left'],region,scope,depth+1);right,rt=expression(x['right'],region,scope,depth+1)
            if lt!='text' or rt!='text': fail('INVALID_PROGRAM','text equality')
            result=ident();region.append({'op':'textEquals','id':result,'left':left,'right':right});return result,'bool'
        if kind=='binary':
            left,lt=expression(x['left'],region,scope,depth+1);right,rt=expression(x['right'],region,scope,depth+1)
            if typ=='text' and x['op']=='add':
                left=java_string(left,lt,region);right=java_string(right,rt,region);result=ident();region.append({'op':'concat','id':result,'left':left,'right':right});nonnull_text_ids.add(result);return result,'text'
            if x['op'] in ('shiftLeft','shiftRight','shiftUnsignedRight'):
                if lt not in ('i32','i64') or rt not in ('i32','i64') or typ!=lt: fail('INVALID_PROGRAM','Java shift types')
                if rt=='i64': narrowed=ident();region.append({'op':'i64ToI32','id':narrowed,'value':right});right=narrowed
                count=masked_shift_count(region,ident,right,32 if lt=='i32' else 64)
                return bit_shift(region,ident,left,count,lt,{'shiftLeft':'left','shiftRight':'right','shiftUnsignedRight':'unsignedRight'}[x['op']]),lt
            if 'f64' in (lt,rt) or 'f32' in (lt,rt):
                if lt not in ('f32','f64','i32','i64') or rt not in ('f32','f64','i32','i64'): fail('UNSUPPORTED_FEATURE','Java floating operands')
                promoted='f64' if 'f64' in (lt,rt) else 'f32'
                left=coerce(left,lt,promoted,region);right=coerce(right,rt,promoted,region)
                operation={'add':'f64Add','sub':'f64Sub','mul':'f64Mul','div':'f64DivIEEE','rem':'f64RemIEEE','eq':'f64Eq','ne':'f64Eq','lt':'f64Lt','le':'f64Le','gt':'f64Gt','ge':'f64Ge'}.get(x['op'])
                if operation is None: fail('UNSUPPORTED_FEATURE','Java floating operation')
                result=ident();region.append({'op':operation,'id':result,'left':left,'right':right})
                if x['op']=='ne': inverted=ident();region.append({'op':'not','id':inverted,'value':result});result=inverted
                if typ=='f32': rounded=ident();region.append({'op':'f64RoundF32','id':rounded,'value':result});result=rounded
                return result,typ
            if lt!=rt:
                if {lt,rt}!={'i32','i64'}: fail('UNSUPPORTED_FEATURE','Java conversion')
                if lt=='i32': left=coerce(left,lt,'i64',region)
                if rt=='i32': right=coerce(right,rt,'i64',region)
            if x['op'] in ('bitAnd','bitOr','bitXor'):
                return bit_binary(region,ident,left,right,typ,{'bitAnd':'and','bitOr':'or','bitXor':'xor'}[x['op']]),typ
            op=x['op']
            if op=='rem':
                quotient=ident();product=ident();result=ident();region.extend([{'op':'div','id':quotient,'left':left,'right':right},{'op':'mul','id':product,'left':quotient,'right':right},{'op':'sub','id':result,'left':left,'right':product}]);return result,typ
            if op in ('ne','le','gt','ge'):
                if op in ('le','gt'): left,right=right,left
                result=ident();region.append({'op':'eq' if op=='ne' else 'lt','id':result,'left':left,'right':right})
                if op in ('ne','le','ge'): inverted=ident();region.append({'op':'not','id':inverted,'value':result});result=inverted
                return result,typ
            op='concat' if typ=='text' and op=='add' else op;result=ident();region.append({'op':op,'id':result,'left':left,'right':right});return result,typ
        if kind=='textIsEmpty':
            value,t=expression(x['text'],region,scope,depth+1)
            if t!='text': fail('INVALID_PROGRAM','Java String.isEmpty receiver')
            length=ident();zero=ident();result=ident();region.extend([{'op':'length','id':length,'text':value},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'eq','id':result,'left':length,'right':zero}]);return result,'bool'
        if kind=='integerCompare':
            args=[expression(arg,region,scope,depth+1) for arg in x['args']]
            if len(args)!=2 or args[0][1] not in ('i32','i64') or args[0][1]!=args[1][1] or typ!='i32': fail('INVALID_PROGRAM','Java integer comparison')
            left,right=args[0][0],args[1][0];less=ident();equal=ident();minus=ident();zero=ident();plus=ident();entry=ident();negative=ident();check=ident();same=ident();greater=ident();result=ident()
            region.extend([{'op':'lt','id':less,'left':left,'right':right},{'op':'eq','id':equal,'left':left,'right':right},{'op':'const','id':minus,'type':{'kind':'i32'},'value':'-1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':plus,'type':{'kind':'i32'},'value':'1'}])
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':less,'trueTarget':negative,'trueArgs':[],'falseTarget':check,'falseArgs':[]}},{'id':negative,'params':[],'body':[],'term':{'kind':'yield','value':minus}},{'id':check,'params':[],'body':[],'term':{'kind':'branch','condition':equal,'trueTarget':same,'trueArgs':[],'falseTarget':greater,'falseArgs':[]}},{'id':same,'params':[],'body':[],'term':{'kind':'yield','value':zero}},{'id':greater,'params':[],'body':[],'term':{'kind':'yield','value':plus}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks});return result,'i32'
        if kind=='math':
            args=[expression(arg,region,scope,depth+1) for arg in x['args']];name=x['name']
            if typ not in ('i32','i64') or name not in ('abs','min','max') or len(args)!=(1 if name=='abs' else 2) or any(t!=typ for _,t in args): fail('INVALID_PROGRAM','Java Math signature')
            entry=ident();yes=ident();no=ident();result=ident();test=ident();left=args[0][0];right=args[-1][0];yes_body=[]
            if name=='abs':
                zero=ident();neg=ident();region.append({'op':'const','id':zero,'type':{'kind':typ},'value':'0'});region.append({'op':'lt','id':test,'left':left,'right':zero});yes_body=[{'op':'sub','id':neg,'left':zero,'right':left}];yes_value=neg;no_value=left
            else:
                region.append({'op':'lt','id':test,'left':left,'right':right});yes_value=left if name=='min' else right;no_value=right if name=='min' else left
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':test,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':no_value}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':{'kind':typ},'entry':entry,'args':[],'blocks':blocks});return result,typ
        if kind=='externalCall':
            binding=_external_bindings.get(x['signature'])
            if not isinstance(binding,dict): fail('UNRESOLVED_BINDING','Java external binding')
            if 'javaReturns' in binding: fail('INCOMPATIBLE_BUNDLE','Java external return contract')
            args=[expression(arg,region,scope,depth+1) for arg in x['args']]
            expected=[param['kind'] for param in binding['params']]
            if len(args)!=len(expected) or any(not compatible_java(actual,wanted) for (_,actual),wanted in zip(args,expected)) or descriptor(typ)!=binding['returns']: fail('INCOMPATIBLE_BUNDLE','Java external method signature')
            args=[(coerce(value,actual,wanted,region),wanted) for (value,actual),wanted in zip(args,expected)]
            result=ident();region.append({'op':'effectCall','id':result,'symbol':binding['symbol'],'args':[value for value,_ in args],'params':binding['params'],'type':binding['returns']});return result,typ
        if kind=='call':
            if x['callee'] not in signatures: fail('UNRESOLVED_BINDING','Java call target')
            callee,expected,returns=signatures[x['callee']];operands=[expression(arg,region,scope,depth+1) for arg in x['args']]
            if len(operands)!=len(expected) or any(not compatible_java(actual,wanted) for (_,actual),wanted in zip(operands,expected)) or returns!=typ: fail('INVALID_PROGRAM','Java call type')
            operands=[(coerce(value,actual,wanted,region),wanted) if (actual,wanted)==('i32','i64') else (value,actual) for (value,actual),wanted in zip(operands,expected)]
            check_instance_receiver(x,operands,region)
            result=ident();candidates=virtual_candidates(x)
            if candidates: region.append({'op':'virtualCall','id':result,'receiver':operands[0][0],'candidates':candidates,'args':[value for value,_ in operands[1:]]})
            else: region.append({'op':'call','id':result,'callee':callee,'args':[value for value,_ in operands]})
            return result,typ
        if kind=='charAt':
            text,t=expression(x['text'],region,scope,depth+1);index,index_type=expression(x['index'],region,scope,depth+1)
            if t!='text' or index_type!='i32': fail('INVALID_PROGRAM','charAt arguments')
            result=ident();region.append({'op':'charAt','id':result,'text':text,'index':index});return result,'i32'
        if kind=='length':
            text,t=expression(x['text'],region,scope,depth+1)
            if t!='text': fail('INVALID_PROGRAM','text receiver')
            result=ident();region.append({'op':'length','id':result,'text':text});return result,'i32'
        fail('UNSUPPORTED_FEATURE','Java 0.2 expression')
    def statement(node,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','control depth')
        region=[]
        if node['kind']=='sequence':
            for item in node['items']: region.extend(statement(item,scope,depth+1))
        elif node['kind']=='globalStore':
            value,t=expression(node['value'],region,scope);expected=mapping[node['type']]
            value=coerce(value,t,expected,region)
            region.append({'op':'globalStore','name':node['name'],'type':descriptor(expected),'value':value})
        elif node['kind']=='local':
            name=node['name']
            if name in scope: fail('INVALID_PROGRAM','duplicate Java local')
            value,t=expression(node['expression'],region,scope);expected=mapping[node['type']]
            value=coerce(value,t,expected,region)
            scope[name]=(value,expected)
        elif node['kind']=='arrayStore':
            array,t=expression(node['array'],region,scope);index,index_type=expression(node['index'],region,scope);value,actual=expression(node['value'],region,scope)
            if not t.startswith('array:') or index_type!='i32': fail('INVALID_PROGRAM','array store type')
            value=coerce(value,actual,t[6:],region);region.append({'op':'arrayStore','array':array,'index':index,'value':value})
        elif node['kind']=='store':
            obj,t=expression(node['object'],region,scope)
            if not t.startswith('ref:'): fail('INVALID_PROGRAM','field receiver')
            value,actual=expression(node['value'],region,scope);expected=class_fields[names_by_id[t[4:]]][node['field']];value=coerce(value,actual,expected,region);region.append({'op':'store','object':obj,'field':node['field'],'value':value})
        elif node['kind']=='returnUnit': region.append({'op':'returnUnit'})
        elif node['kind']=='callUnit':
            call=node['expression']
            if call['kind']=='externalCall':
                binding=_external_bindings.get(call['signature'])
                if not isinstance(binding,dict) or binding.get('javaReturns')!='void' or binding['returns']!={'kind':'bool'}: fail('INCOMPATIBLE_BUNDLE','Java void effect contract')
                operands=[expression(arg,region,scope,depth+1) for arg in call['args']];expected=[param['kind'] for param in binding['params']]
                if len(operands)!=len(expected) or any(not compatible_java(actual,wanted) for (_,actual),wanted in zip(operands,expected)): fail('INCOMPATIBLE_BUNDLE','Java void effect signature')
                operands=[(coerce(value,actual,wanted,region),wanted) for (value,actual),wanted in zip(operands,expected)]
                region.append({'op':'effectCall','id':ident(),'symbol':binding['symbol'],'args':[value for value,_ in operands],'params':binding['params'],'type':binding['returns']})
                return region
            callee,expected,returns=signatures[call['callee']];operands=[expression(arg,region,scope,depth+1) for arg in call['args']]
            if returns!='unit' or len(operands)!=len(expected) or any(not compatible_java(actual,wanted) for (_,actual),wanted in zip(operands,expected)): fail('INVALID_PROGRAM','Java unit call')
            operands=[(coerce(value,actual,wanted,region),wanted) if (actual,wanted)==('i32','i64') else (value,actual) for (value,actual),wanted in zip(operands,expected)]
            check_instance_receiver(call,operands,region)
            candidates=virtual_candidates(call)
            if candidates: region.append({'op':'virtualCall','id':ident(),'receiver':operands[0][0],'candidates':candidates,'args':[value for value,_ in operands[1:]]})
            else: region.append({'op':'callUnit','callee':callee,'args':[value for value,_ in operands]})
        elif node['kind']=='return':
            value,t=expression(node['expression'],region,scope);value=coerce(value,t,current_return,region);region.append({'op':'return','value':value})
        elif node['kind']=='if':
            condition,t=expression(node['condition'],region,scope)
            if t!='bool': fail('INVALID_PROGRAM','condition type')
            region.append({'op':'if','condition':condition,'then':statement(node['then'],dict(scope),depth+1),'else':[] if node['else'] is None else statement(node['else'],dict(scope),depth+1)})
        elif node['kind']=='try':
            handlers=[];seen=set()
            for item in node['handlers']:
                if item['type'] in seen: fail('INVALID_PROGRAM','duplicate catch')
                seen.add(item['type']);handlers.append({'type':item['type'],'body':statement(item['body'],dict(scope),depth+1)})
            cleanup=[] if node['finally'] is None else statement(node['finally'],dict(scope),depth+1)
            region.append({'op':'try','body':statement(node['body'],dict(scope),depth+1),'handlers':handlers,'finally':cleanup})
        elif node['kind']=='loop':
            names=list(scope)
            for item in node['initializers']:
                name=item['name']
                if name in scope: fail('INVALID_PROGRAM','duplicate Java local')
                value,t=expression(item['expression'],region,scope)
                if t!=mapping[item['type']]: fail('INVALID_PROGRAM','Java local type')
                scope[name]=(value,t);names.append(name)
            state=[];inner={}
            for name in names:
                value,t=scope[name];slot=ident();result=ident();state.append({'id':slot,'initial':value,'result':result});inner[name]=(slot,t)
            condition_region=[];test,t=expression(node['condition'],condition_region,inner)
            if t!='bool': fail('INVALID_PROGRAM','Java loop condition')
            body=[]
            for item in node['assignments']:
                if item.get('kind')=='action':
                    body.extend(statement(item['statement'],inner,depth+1));continue
                name=item['name']
                if name not in inner: fail('UNRESOLVED_BINDING','Java loop local')
                value,t=expression(item['expression'],body,inner)
                if t!=inner[name][1]: fail('INVALID_PROGRAM','Java assignment type')
                inner[name]=(value,t)
            region.append({'op':'loop','state':state,'condition':condition_region,'test':test,'body':body,'next':[inner[n][0] for n in names]})
            for name,item in zip(names,state): scope[name]=(item['result'],scope[name][1])
            region.extend(statement(node['after'],scope,depth+1))
        else: fail('UNSUPPORTED_FEATURE','Java 0.2 statement')
        return region
    definitions=[]
    for method in methods:
        fid,parameter_types,returns=signatures[method['signature']];current_return=returns;params=[];scope={}
        for param,t in zip(method['params'],parameter_types):
            pid=ident();params.append({'id':pid,'type':descriptor(t)});scope[param['name']]=(pid,t)
        checks=[]
        for param,t in zip(method['params'],parameter_types):
            if t=='f32':
                original,_=scope[param['name']];rounded=ident();checks.append({'op':'f64RoundF32','id':rounded,'value':original});scope[param['name']]=(rounded,t)
        if method['body']['kind']=='cfg':
            def cfg_record(node,depth=0):
                if depth>64: fail('RESOURCE_LIMIT','Java CFG depth')
                kind=node['kind']
                if kind=='sequence': return {'kind':'sequence','items':[cfg_record(x,depth+1) for x in node['items']]}
                if kind=='switch':
                    name='@switch_'+ident();selector=node['selector'];cases=[]
                    for case in node['cases']:
                        test=case['test'];left={'kind':'parameter','name':name,'type':selector['type']}
                        condition=None if test is None else {'kind':'textEquals','type':'boolean','left':left,'right':test} if selector['type']=='java.lang.String' else {'kind':'binary','type':'boolean','op':'eq','left':left,'right':test}
                        cases.append({'condition':condition,'body':cfg_record(case['body'],depth+1)})
                    return {'kind':'sequence','items':[{'kind':'local','synthetic':'switchInit','name':name,'source':selector},{'kind':'switch','cases':cases,'dropNames':[name]}]}
                if kind=='if': return {'kind':'if','condition':node['condition'],'then':cfg_record(node['then'],depth+1),'else':cfg_record(node['else'],depth+1)}
                if kind=='loop': return {'kind':'loop','condition':node['condition'],'body':cfg_record(node['body'],depth+1),'post':cfg_record(node.get('post',{'kind':'sequence','items':[]}),depth+1),'postTest':node.get('postTest',False)}
                if kind=='try': return {'kind':'try','stateful':node.get('stateful',False),'body':cfg_record(node['body'],depth+1),'handlers':[{'type':entry['type'],'body':cfg_record(entry['body'],depth+1)} for entry in node['handlers']],'finally':cfg_record(node['finally'],depth+1)}
                if kind in ('break','continue'):
                    result={'kind':kind}
                    if 'label' in node: result['label']=node['label']
                    return result
                if kind=='label':
                    result=cfg_record(node['body'],depth+1)
                    if not node['loop']: return {'kind':'labelBlock','label':node['label'],'body':result}
                    loop=result if result.get('kind')=='loop' else result['items'][-1]
                    if loop.get('kind')!='loop' or loop.get('label') is not None: fail('UNSUPPORTED_FEATURE','Java nested loop label')
                    loop['label']=node['label'];return result
                if kind=='assign': return {'kind':'local','source':node}
                if kind=='leaf': return {'kind':'return' if node['value']['kind'] in ('return','returnUnit') else 'local','source':node['value']}
                fail('UNSUPPORTED_FEATURE','Java CFG statement')
            def cfg_leaf(node,local,depth):
                source=node['source']
                if node.get('synthetic')=='switchInit':
                    region=[];value,t=expression(source,region,local,depth)
                    if t=='text': checked=ident();region.append({'op':'length','id':checked,'text':value})
                    local[node['name']]=(value,t);return region
                if source['kind']=='assign':
                    name=source['name']
                    if name not in local: fail('UNRESOLVED_BINDING','Java CFG local assignment')
                    region=[];value,t=expression(source['expression'],region,local,depth)
                    value=coerce(value,t,local[name][1],region)
                    local[name]=(value,local[name][1]);return region
                return statement(source,local,depth)
            body=lower_cfg(cfg_record(method['body']['body']),scope,ident=ident,expression=expression,descriptor=descriptor,leaf=cfg_leaf)
        else: body=statement(method['body'],scope)
        if returns=='unit': body.append({'op':'returnUnit'})
        definitions.append({'op':'function','id':fid,'params':params,'returns':descriptor(returns),'body':checks+body})
    if graph_metadata is not None:
        graph_metadata.update({'dependencies':parsed.get('dependencies',[]),'classSources':parsed.get('classSources',[]),'globals':parsed.get('globals',[]),'symbols':{m['signature']:{'id':signatures[m['signature']][0],'public':m['public']} for m in methods}})
    entry_id,entry_types,entry_return=signatures[entries[0]['signature']]
    if any(t.startswith('array:') and t.endswith('f32') for t in entry_types+[entry_return]): fail('UNSUPPORTED_FEATURE','Java public float array requires binary32 host contract')
    if any(t not in ('bool','i32','i64','f32','f64','text') and not (project_handles and t.startswith(('ref:','array:'))) for t in entry_types): fail('UNSUPPORTED_FEATURE','entry input type')
    inputs=[{'op':'input','id':ident(),'type':descriptor(t)} for t in entry_types]
    if entry_return=='unit': entry=[{'op':'callUnit','callee':entry_id,'args':[x['id'] for x in inputs]},{'op':'returnUnit'}]
    else:
        result=ident();entry=[{'op':'call','id':result,'callee':entry_id,'args':[x['id'] for x in inputs]},{'op':'return','value':result}]
    program={'programId':program_id,'revision':revision,'classes':classes,'instructions':definitions+wrapper_definitions+inputs+entry}
    return validate(program)
