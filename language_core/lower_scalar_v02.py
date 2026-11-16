"""Shared lowering for typed scalar source extractor records into P/0.2."""
import re
import secrets
import hashlib
from .float_lower_v02 import i64_to_f64, unsigned_u64_to_f64, f64_to_unsigned_checked, bigint_to_f64
from .codec import fail
from .numeric_lower_v02 import signed_i64_to_bigint, bigint_to_signed_width
from .bitwise_lower_v02 import bit_not, bit_binary, bit_shift, checked_shift_count, bigint_bit_binary, bigint_shift_dynamic, unsigned_shift_count
from .schema_v02 import validate
from .lower_cfg_v02 import lower_cfg


def scalar_slice_nominal(namespace, kind):
    if not isinstance(namespace,str) or not re.fullmatch(r'[0-9a-f]{64}',namespace) or not isinstance(kind,str) or not kind.startswith('slice:'): fail('INVALID_FORMAT','scalar slice identity')
    return hashlib.sha256(('scalar-slice-v1\0'+namespace+'\0'+kind).encode('utf-8')).hexdigest()[:32]


def lower_scalar(nodes,*,entry_name,program_id=None,symbol_metadata=None,allow_internal=False,nominal_namespace=None,extra_slice_kinds=()):
    if nominal_namespace is not None and (not isinstance(nominal_namespace,str) or not re.fullmatch(r'[0-9a-f]{64}',nominal_namespace)): fail('INVALID_FORMAT','scalar nominal namespace')
    entries=[n for n in nodes if (allow_internal or n.get('public',True)) and n['name']==entry_name]
    if len(entries)!=1: fail('UNRESOLVED_BINDING','scalar entry')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident()
    struct_ids={};struct_fields={};slice_ids={}
    def descriptor(kind):
        if kind in ('u8','u16','u32','u64'): return {'kind':'bigint'}
        if kind=='f32': return {'kind':'f64'}
        if kind.startswith('ptr:struct:'): kind=kind[4:]
        if kind.startswith('struct:'):
            if kind not in struct_ids: fail('UNRESOLVED_BINDING','Scalar struct type')
            return {'kind':'ref','nominal':struct_ids[kind],'nullable':False}
        if kind.startswith('slice:'):
            if kind not in slice_ids:
                if nominal_namespace is None: slice_ids[kind]=ident()
                else:
                    nominal=scalar_slice_nominal(nominal_namespace,kind)
                    if nominal=='0'*32 or nominal in issued: fail('CONFLICT','scalar nominal identity')
                    issued.add(nominal);slice_ids[kind]=nominal
            return {'kind':'ref','nominal':slice_ids[kind],'nullable':False}
        return {'kind':kind}
    if not isinstance(extra_slice_kinds,(tuple,list)) or any(k not in ('slice:u8','slice:u16','slice:u32','slice:u64') for k in extra_slice_kinds): fail('INVALID_FORMAT','scalar extra slice kinds')
    for slice_kind in extra_slice_kinds: descriptor(slice_kind)
    signatures={n['name']:(ident(),[p['type'] for p in n['params']],n['returns']) for n in nodes}
    def unsigned_normalize(region,value,kind):
        modulus=ident();result=ident();region.extend([{'op':'const','id':modulus,'type':{'kind':'bigint'},'value':str(1 << int(kind[1:]))},{'op':'mod','id':result,'left':value,'right':modulus}]);return result
    def unsigned_check(region,value,kind):
        zero,limit,negative,inside,outside=(ident() for _ in range(5));region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'const','id':limit,'type':{'kind':'bigint'},'value':str(1 << int(kind[1:]))},{'op':'lt','id':negative,'left':value,'right':zero},{'op':'if','condition':negative,'then':[{'op':'throw','type':'go.InvalidInput'}],'else':[]},{'op':'lt','id':inside,'left':value,'right':limit},{'op':'not','id':outside,'value':inside},{'op':'if','condition':outside,'then':[{'op':'throw','type':'go.InvalidInput'}],'else':[]}])
    def slice_box(value,kind,region):
        if kind!='bytes': return value
        result=ident();region.append({'op':'dynamicBox','id':result,'value':value});return result
    def slice_index(node,region,scope,depth,array):
        if isinstance(node,int) and not isinstance(node,bool):
            result=ident();region.append({'op':'const','id':result,'type':{'kind':'i32'},'value':str(node)});return result
        checked=isinstance(node,dict) and node.get('kind')=='checkedIndex'
        value,kind=expression(node['value'] if checked else node,region,scope,depth+1)
        if not checked:
            if kind!='i32': fail('INVALID_PROGRAM','Scalar slice index')
            return value
        if kind not in ('i32','i64','u8','u16','u32','u64'): fail('INVALID_PROGRAM','Go slice index')
        length=ident();region.append({'op':'load','id':length,'object':array,'field':'length'});compare_length=length;physical_kind='bigint' if kind.startswith('u') else kind
        if physical_kind=='i64': compare_length=ident();region.append({'op':'i32ToI64','id':compare_length,'value':length})
        elif physical_kind=='bigint': compare_length=ident();region.append({'op':'i32ToBigint','id':compare_length,'value':length})
        if physical_kind!='bigint':
            zero=ident();negative=ident();region.extend([{'op':'const','id':zero,'type':{'kind':physical_kind},'value':'0'},{'op':'lt','id':negative,'left':value,'right':zero},{'op':'if','condition':negative,'then':[{'op':'throw','type':'go.runtime.Panic'}],'else':[]}])
        inside=ident();outside=ident();region.extend([{'op':'lt','id':inside,'left':value,'right':compare_length},{'op':'not','id':outside,'value':inside},{'op':'if','condition':outside,'then':[{'op':'throw','type':'go.runtime.Panic'}],'else':[]}])
        if physical_kind!='i32':
            narrowed=ident();region.append({'op':'i64ToI32' if physical_kind=='i64' else 'bigintToIndex','id':narrowed,'value':value});value=narrowed
        return value
    def slice_unbox(value,kind,region):
        if kind!='bytes': return value
        result=ident();region.append({'op':'dynamicUnbox','id':result,'value':value,'type':descriptor(kind)});return result
    def expression(node,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','Scalar expression depth')
        k=node['kind'];t=node['type']
        if k=='global':
            out=ident();region.append({'op':'globalLoad','id':out,'name':node['name'],'type':descriptor(t)})
            if t in ('u8','u16','u32','u64'): unsigned_check(region,out,t)
            return out,t
        if k=='variable':
            if node['name'] not in scope: fail('UNRESOLVED_BINDING','Scalar variable')
            return scope[node['name']]
        if k=='literal':
            out=ident();region.append({'op':'f64','id':out,'bits':node['bits']} if t in ('f64','f32') else {'op':'bytes','id':out,'units':node['value']} if t=='bytes' else {'op':'const','id':out,'type':descriptor(t),'value':node['value']});return out,t
        if k=='castFloatUnsigned':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind not in ('f32','f64') or t not in ('u8','u16','u32','u64'): fail('INVALID_PROGRAM','unsigned float cast contract')
            return f64_to_unsigned_checked(region,ident,value,int(t[1:]),invalid_body=[{'op':'throw','type':'go.UnsupportedFloatConversion'}]),t
        if k=='castFloat':
            value,kind=expression(node['value'],region,scope,depth+1)
            if t not in ('f32','f64'): fail('INVALID_PROGRAM','float cast contract')
            if kind=='f32' and t=='f64' or kind==t: return value,t
            if t=='f32' and kind in ('i64','u64'):
                if kind=='i64': value=signed_i64_to_bigint(region,ident,value)
                value=bigint_to_f64(region,ident,value,precision=24)
            elif kind=='i64': value=i64_to_f64(region,ident,value)
            elif kind in ('u8','u16','u32','u64'): value=unsigned_u64_to_f64(region,ident,value)
            elif kind=='i32': out=ident();region.append({'op':'i32ToF64','id':out,'value':value});value=out
            elif kind not in ('f32','f64'): fail('UNSUPPORTED_FEATURE','float cast operand')
            if t=='f32': out=ident();region.append({'op':'f64RoundF32','id':out,'value':value});value=out
            return value,t
        if k=='floatUnary':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind not in ('f32','f64') or t!=kind or type(node.get('negative')) is not bool: fail('INVALID_PROGRAM','float unary contract')
            if not node['negative']: return value,t
            out=ident();region.append({'op':'f64Neg','id':out,'value':value});return out,t
        if k=='castInteger':
            value,kind=expression(node['value'],region,scope,depth+1)
            if t not in ('i32','i64','u8','u16','u32','u64') or kind not in ('i32','i64','u8','u16','u32','u64'): fail('INVALID_PROGRAM','integer cast contract')
            if kind==t: return value,t
            if kind in ('i32','i64') and t in ('i32','i64'):
                out=ident();region.append({'op':'i32ToI64' if kind=='i32' else 'i64ToI32','id':out,'value':value});return out,t
            if kind=='i32': wide=ident();region.append({'op':'i32ToBigint','id':wide,'value':value});value=wide
            elif kind=='i64': value=signed_i64_to_bigint(region,ident,value)
            if t in ('u8','u16','u32','u64'): return unsigned_normalize(region,value,t),t
            return bigint_to_signed_width(region,ident,value,t),t
        if k=='derefStruct':
            value,kind=expression(node['value'],region,scope,depth+1)
            if not t.startswith('struct:') or kind!='ptr:'+t: fail('INVALID_PROGRAM','Scalar struct dereference')
            return value,t
        if k=='addressStruct':
            value,kind=expression(node['value'],region,scope,depth+1)
            if not t.startswith('ptr:struct:') or t[4:]!=kind: fail('INVALID_PROGRAM','Scalar struct pointer')
            return value,t
        if k=='structNew':
            fields=node['fields'];declared={item['name']:item['type'] for item in fields};order=node['fieldOrder']
            if not t.startswith('struct:') or len(declared)!=len(fields) or not isinstance(order,list) or len(order)!=len(declared) or set(order)!=set(declared) or any(kind not in ('bool','i32','i64','bytes') for kind in declared.values()): fail('INVALID_PROGRAM','Scalar struct fields')
            declared={name:declared[name] for name in order}
            if t not in struct_ids: struct_ids[t]=ident();struct_fields[t]=declared
            elif struct_fields[t]!=declared: fail('INVALID_PROGRAM','Scalar struct shape')
            values={}
            for item in fields:
                value,kind=expression(item['value'],region,scope,depth+1)
                if kind!=item['type']: fail('INVALID_PROGRAM','Scalar struct field')
                values[item['name']]=value
            out=ident();region.append({'op':'alloc','id':out,'class':struct_ids[t],'fields':dict(sorted(values.items()))});return out,t
        if k=='structEq':
            left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
            if lt!=rt or lt not in struct_fields or node['op'] not in ('eq','ne'): fail('INVALID_PROGRAM','Scalar struct comparison')
            names=[name for name in struct_fields[lt] if name!='_'];entry=ident();yes=ident();no=ident();result=ident();true=ident();false=ident()
            region.extend([{'op':'const','id':true,'type':{'kind':'bool'},'value':node['op']=='eq'},{'op':'const','id':false,'type':{'kind':'bool'},'value':node['op']=='ne'}])
            blocks=[{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':true}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':false}}]
            if not names: blocks.append({'id':entry,'params':[],'body':[],'term':{'kind':'jump','target':yes,'args':[]}})
            else:
                current=entry
                for i,name in enumerate(names):
                    a=ident();b=ident();equal=ident();nxt=yes if i==len(names)-1 else ident()
                    blocks.append({'id':current,'params':[],'body':[{'op':'load','id':a,'object':left,'field':name},{'op':'load','id':b,'object':right,'field':name},{'op':'eq','id':equal,'left':a,'right':b}],'term':{'kind':'branch','condition':equal,'trueTarget':nxt,'trueArgs':[],'falseTarget':no,'falseArgs':[]}});current=nxt
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return result,'bool'
        if k=='structLoad':
            obj,kind=expression(node['object'],region,scope,depth+1)
            shape=kind[4:] if kind.startswith('ptr:struct:') else kind
            if shape not in struct_fields or struct_fields[shape].get(node['field'])!=t: fail('INVALID_PROGRAM','Scalar struct load')
            out=ident();region.append({'op':'load','id':out,'object':obj,'field':node['field']});return out,t
        if k=='sliceNil':
            element=t[6:] if t.startswith('slice:') else None
            if element not in ('i32','i64','u8','u16','u32','u64','bool','bytes'): fail('INVALID_PROGRAM','Scalar nil slice')
            zero=ident();flag=ident();array=ident();header=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':flag,'type':{'kind':'bool'},'value':True},{'op':'arrayNew','id':array,'element':({'kind':'dynamic'} if element=='bytes' else descriptor(element)),'length':zero},{'op':'alloc','id':header,'class':descriptor(t)['nominal'],'fields':{'data':array,'length':zero,'capacity':zero,'offset':zero,'isNil':flag}}]);return header,t
        if k=='sliceIsNil':
            value,kind=expression(node['value'],region,scope,depth+1)
            if not kind.startswith('slice:'): fail('INVALID_PROGRAM','Scalar nil comparison')
            result=ident();region.append({'op':'load','id':result,'object':value,'field':'isNil'})
            if node['invert']:
                inverted=ident();region.append({'op':'not','id':inverted,'value':result});result=inverted
            return result,'bool'
        if k=='sliceNew':
            element=t[6:] if t.startswith('slice:') else None
            if element not in ('i32','i64','u8','u16','u32','u64','bool','bytes'): fail('INVALID_PROGRAM','Scalar slice element')
            values=[expression(item,region,scope,depth+1) for item in node['values']]
            if any(kind!=element for _,kind in values): fail('INVALID_PROGRAM','Scalar slice value')
            length=ident();array=ident();region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':str(len(values))},{'op':'arrayNew','id':array,'element':({'kind':'dynamic'} if element=='bytes' else descriptor(element)),'length':length}])
            for i,(value,_) in enumerate(values):
                value=slice_box(value,element,region);index=ident();region.extend([{'op':'const','id':index,'type':{'kind':'i32'},'value':str(i)},{'op':'arrayStore','array':array,'index':index,'value':value}])
            offset=ident();flag=ident();header=ident();region.extend([{'op':'const','id':offset,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':flag,'type':{'kind':'bool'},'value':False},{'op':'alloc','id':header,'class':descriptor(t)['nominal'],'fields':{'data':array,'length':length,'capacity':length,'offset':offset,'isNil':flag}}]);return header,t
        if k=='sliceMake':
            element=t[6:] if t.startswith('slice:') else None;size=node['length'];capacity=node['capacity']
            if element not in ('i32','i64','u8','u16','u32','u64','bool','bytes') or not 0<=size<=capacity<=1000000: fail('INVALID_PROGRAM','Scalar slice allocation')
            length=ident();cap=ident();zero=ident();array=ident();header=ident();region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':str(size)},{'op':'const','id':cap,'type':{'kind':'i32'},'value':str(capacity)},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':array,'element':({'kind':'dynamic'} if element=='bytes' else descriptor(element)),'length':cap}])
            if element=='bytes':
                empty=ident();boxed=ident();one=ident();index=ident();final=ident();test=ident();next_index=ident();region.extend([{'op':'bytes','id':empty,'units':[]},{'op':'dynamicBox','id':boxed,'value':empty},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':index,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':index,'right':cap}],'test':test,'body':[{'op':'arrayStore','array':array,'index':index,'value':boxed},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]}])
            flag=ident();region.extend([{'op':'const','id':flag,'type':{'kind':'bool'},'value':False},{'op':'alloc','id':header,'class':descriptor(t)['nominal'],'fields':{'data':array,'length':length,'capacity':cap,'offset':zero,'isNil':flag}}]);return header,t
        if k=='sliceReslice':
            source,kind=expression(node['array'],region,scope,depth+1)
            if kind!=t or not t.startswith('slice:'): fail('INVALID_PROGRAM','Scalar reslice type')
            data=ident();offset=ident();low=ident();new_offset=ident();length=ident();cap=ident();result=ident();region.extend([{'op':'load','id':data,'object':source,'field':'data'},{'op':'load','id':offset,'object':source,'field':'offset'},{'op':'const','id':low,'type':{'kind':'i32'},'value':str(node['low'])},{'op':'add','id':new_offset,'left':offset,'right':low}])
            if node['length']<0:
                oldlength=ident();region.extend([{'op':'load','id':oldlength,'object':source,'field':'length'},{'op':'sub','id':length,'left':oldlength,'right':low}])
            else: region.append({'op':'const','id':length,'type':{'kind':'i32'},'value':str(node['length'])})
            if node['capacity']<0:
                oldcap=ident();region.extend([{'op':'load','id':oldcap,'object':source,'field':'capacity'},{'op':'sub','id':cap,'left':oldcap,'right':low}])
            else: region.append({'op':'const','id':cap,'type':{'kind':'i32'},'value':str(node['capacity'])})
            flag=ident();region.extend([{'op':'load','id':flag,'object':source,'field':'isNil'},{'op':'alloc','id':result,'class':descriptor(t)['nominal'],'fields':{'data':data,'offset':new_offset,'length':length,'capacity':cap,'isNil':flag}}]);return result,t
        if k=='sliceAppend':
            source,kind=expression(node['array'],region,scope,depth+1)
            if kind!=t or not t.startswith('slice:'): fail('INVALID_PROGRAM','Scalar append type')
            element=t[6:];values=[expression(value,region,scope,depth+1) for value in node['values']];count=node.get('count',len(values));snapshot=None
            if any(value_type!=element for _,value_type in values) or type(count) is not int or not -1<=count<=1000000 or count<0 and 'sourceRange' not in node: fail('INVALID_PROGRAM','Scalar append element')
            if 'sourceRange' in node:
                other,other_type=expression(node['sourceRange'],region,scope,depth+1)
                if other_type!=t or values: fail('INVALID_PROGRAM','Scalar append source')
                size=ident();snapshot=ident();other_data=ident();other_offset=ident();zero=ident();one=ident();index=ident();final=ident();test=ident();physical=ident();item=ident();next_index=ident()
                region.append({'op':'load','id':size,'object':other,'field':'length'} if count<0 else {'op':'const','id':size,'type':{'kind':'i32'},'value':str(count)})
                region.extend([{'op':'arrayNew','id':snapshot,'element':({'kind':'dynamic'} if element=='bytes' else descriptor(element)),'length':size},{'op':'load','id':other_data,'object':other,'field':'data'},{'op':'load','id':other_offset,'object':other,'field':'offset'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':index,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':index,'right':size}],'test':test,'body':[{'op':'add','id':physical,'left':other_offset,'right':index},{'op':'arrayLoad','id':item,'array':other_data,'index':physical},{'op':'arrayStore','array':snapshot,'index':index,'value':item},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]}]);runtime_count=size
            data=ident();offset=ident();length=ident();cap=ident();region.extend([{'op':'load','id':data,'object':source,'field':'data'},{'op':'load','id':offset,'object':source,'field':'offset'},{'op':'load','id':length,'object':source,'field':'length'},{'op':'load','id':cap,'object':source,'field':'capacity'}])
            count_id=runtime_count if count<0 else ident()
            if count>=0: region.append({'op':'const','id':count_id,'type':{'kind':'i32'},'value':str(count)})
            new_length=ident();region.append({'op':'add','id':new_length,'left':length,'right':count_id})
            def finish_append(grow,body):
                target_data=data;target_offset=offset;target_cap=cap
                if grow:
                    newdata=ident();zero=ident();one=ident();index=ident();final=ident();test=ident();physical=ident();item=ident();next_index=ident()
                    body.extend([{'op':'arrayNew','id':newdata,'element':({'kind':'dynamic'} if element=='bytes' else descriptor(element)),'length':new_length},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':index,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':index,'right':length}],'test':test,'body':[{'op':'add','id':physical,'left':offset,'right':index},{'op':'arrayLoad','id':item,'array':data,'index':physical},{'op':'arrayStore','array':newdata,'index':index,'value':item},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]}]);target_data=newdata;target_offset=zero;target_cap=new_length
                for n,(value,_) in enumerate(values):
                    delta=ident();base=ident();physical=ident();value=slice_box(value,element,body);body.extend([{'op':'const','id':delta,'type':{'kind':'i32'},'value':str(n)},{'op':'add','id':base,'left':length,'right':delta},{'op':'add','id':physical,'left':target_offset,'right':base},{'op':'arrayStore','array':target_data,'index':physical,'value':value}])
                if snapshot is not None:
                    zero=ident();one=ident();index=ident();final=ident();test=ident();base=ident();physical=ident();item=ident();next_index=ident()
                    body.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':index,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':index,'right':runtime_count}],'test':test,'body':[{'op':'arrayLoad','id':item,'array':snapshot,'index':index},{'op':'add','id':base,'left':length,'right':index},{'op':'add','id':physical,'left':target_offset,'right':base},{'op':'arrayStore','array':target_data,'index':physical,'value':item},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]}])
                result=ident();flag=ident()
                if count<0:
                    zero=ident();is_empty=ident();old_flag=ident();entry=ident();yes=ident();no=ident();false=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_empty,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':old_flag}},{'id':no,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}}];blocks.sort(key=lambda x:x['id']);body.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'eq','id':is_empty,'left':count_id,'right':zero},{'op':'load','id':old_flag,'object':source,'field':'isNil'},{'op':'cfg','id':flag,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks}])
                else: body.append({'op':'const','id':flag,'type':{'kind':'bool'},'value':False} if count else {'op':'load','id':flag,'object':source,'field':'isNil'})
                body.append({'op':'alloc','id':result,'class':descriptor(t)['nominal'],'fields':{'data':target_data,'offset':target_offset,'length':new_length,'capacity':target_cap,'isNil':flag}});return result
            if node.get('grow')=='conditional':
                test=ident();entry=ident();yes=ident();no=ident();result=ident();yes_body=[];no_body=[];yes_value=finish_append(True,yes_body);no_value=finish_append(False,no_body)
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':test,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},{'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_value}}];blocks.sort(key=lambda x:x['id']);region.extend([{'op':'lt','id':test,'left':cap,'right':new_length},{'op':'cfg','id':result,'type':descriptor(t),'entry':entry,'args':[],'blocks':blocks}]);return result,t
            return finish_append(bool(node.get('grow')),region),t
        if k=='sliceClear':
            header,kind=expression(node['array'],region,scope,depth+1);count=node['count']
            if not kind.startswith('slice:') or type(count) is not int or not -1<=count<=1000000: fail('INVALID_PROGRAM','Scalar slice clear')
            element=kind[6:];data=ident();offset=ident();zero=ident();one=ident();limit=ident();cleared=ident();index=ident();final=ident();test=ident();physical=ident();next_index=ident()
            region.extend([{'op':'load','id':data,'object':header,'field':'data'},{'op':'load','id':offset,'object':header,'field':'offset'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}]);region.append({'op':'load','id':limit,'object':header,'field':'length'} if count<0 else {'op':'const','id':limit,'type':{'kind':'i32'},'value':str(count)})
            if element=='bytes':
                empty=ident();region.extend([{'op':'bytes','id':empty,'units':[]},{'op':'dynamicBox','id':cleared,'value':empty}])
            elif element in ('i32','i64','bool'): region.append({'op':'const','id':cleared,'type':{'kind':element},'value':False if element=='bool' else '0'})
            else: fail('UNSUPPORTED_FEATURE','Scalar slice clear element')
            region.append({'op':'loop','state':[{'id':index,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':index,'right':limit}],'test':test,'body':[{'op':'add','id':physical,'left':offset,'right':index},{'op':'arrayStore','array':data,'index':physical,'value':cleared},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]});return zero,'i32'
        if k=='sliceCopy':
            destination,dt=expression(node['destination'],region,scope,depth+1);source,st=expression(node['source'],region,scope,depth+1);count=node['count']
            if dt!=st or not dt.startswith('slice:') or type(count) is not int or not -1<=count<=1000000: fail('INVALID_PROGRAM','Scalar slice copy')
            src_data=ident();src_offset=ident();dst_data=ident();dst_offset=ident();region.extend([{'op':'load','id':src_data,'object':source,'field':'data'},{'op':'load','id':src_offset,'object':source,'field':'offset'},{'op':'load','id':dst_data,'object':destination,'field':'data'},{'op':'load','id':dst_offset,'object':destination,'field':'offset'}]);values=[]
            if 0<=count<=256:
                for i in range(count):
                    index=ident();physical=ident();value=ident();region.extend([{'op':'const','id':index,'type':{'kind':'i32'},'value':str(i)},{'op':'add','id':physical,'left':src_offset,'right':index},{'op':'arrayLoad','id':value,'array':src_data,'index':physical}]);values.append((index,value))
                for index,value in values:
                    physical=ident();region.extend([{'op':'add','id':physical,'left':dst_offset,'right':index},{'op':'arrayStore','array':dst_data,'index':physical,'value':value}])
            else:
                element=dt[6:];size=ident();scratch=ident();zero=ident();one=ident()
                if count<0:
                    left=ident();right=ident();test=ident();entry=ident();yes=ident();no=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':test,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':left}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':right}}];blocks.sort(key=lambda x:x['id']);region.extend([{'op':'load','id':left,'object':destination,'field':'length'},{'op':'load','id':right,'object':source,'field':'length'},{'op':'lt','id':test,'left':left,'right':right},{'op':'cfg','id':size,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks}])
                else: region.append({'op':'const','id':size,'type':{'kind':'i32'},'value':str(count)})
                region.extend([{'op':'arrayNew','id':scratch,'element':({'kind':'dynamic'} if element=='bytes' else descriptor(element)),'length':size},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}])
                for src,dst,offset_src,offset_dst in ((src_data,scratch,src_offset,zero),(scratch,dst_data,zero,dst_offset)):
                    index=ident();final=ident();test=ident();src_index=ident();dst_index=ident();value=ident();next_index=ident()
                    region.append({'op':'loop','state':[{'id':index,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':index,'right':size}],'test':test,'body':[{'op':'add','id':src_index,'left':offset_src,'right':index},{'op':'arrayLoad','id':value,'array':src,'index':src_index},{'op':'add','id':dst_index,'left':offset_dst,'right':index},{'op':'arrayStore','array':dst,'index':dst_index,'value':value},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]})
            if count<0: return size,'i32'
            result=ident();region.append({'op':'const','id':result,'type':{'kind':'i32'},'value':str(count)});return result,'i32'
        if k=='sliceRangeLoad':
            array,kind=expression(node['array'],region,scope,depth+1);index,index_kind=expression(node['index'],region,scope,depth+1)
            if kind!='slice:'+t or index_kind!='i32': fail('INVALID_PROGRAM','Scalar slice range index')
            data=ident();offset=ident();physical=ident();out=ident();region.extend([{'op':'load','id':data,'object':array,'field':'data'},{'op':'load','id':offset,'object':array,'field':'offset'},{'op':'add','id':physical,'left':offset,'right':index},{'op':'arrayLoad','id':out,'array':data,'index':physical}]);return slice_unbox(out,t,region),t
        if k=='sliceIndex':
            array,kind=expression(node['array'],region,scope,depth+1)
            if kind!='slice:'+t: fail('INVALID_PROGRAM','Scalar slice index type')
            index=slice_index(node['index'],region,scope,depth,array);data=ident();offset=ident();physical=ident();out=ident();region.extend([{'op':'load','id':data,'object':array,'field':'data'},{'op':'load','id':offset,'object':array,'field':'offset'},{'op':'add','id':physical,'left':offset,'right':index},{'op':'arrayLoad','id':out,'array':data,'index':physical}]);return slice_unbox(out,t,region),t
        if k=='length':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind!='bytes' and not kind.startswith('slice:'): fail('INVALID_PROGRAM','Scalar length operand')
            out=ident();region.append({'op':'load','id':out,'object':value,'field':'length'} if kind.startswith('slice:') else {'op':'bytesLength','id':out,'text':value});return out,'i32'
        if k=='capacity':
            value,kind=expression(node['value'],region,scope,depth+1)
            if not kind.startswith('slice:'): fail('INVALID_PROGRAM','Scalar capacity operand')
            out=ident();region.append({'op':'load','id':out,'object':value,'field':'capacity'});return out,'i32'
        if k=='shiftDynamic':
            value,kind=expression(node['value'],region,scope,depth+1);count,count_kind=expression(node['count'],region,scope,depth+1);mode=node.get('mode');exception=node.get('exception')
            if kind!=t or kind not in ('i32','i64','u8','u16','u32','u64') or count_kind not in ('i32','i64','u8','u16','u32','u64') or mode not in ('left','right') or exception not in ('dart.ArgumentError','go.runtime.Panic'): fail('INVALID_PROGRAM','Scalar dynamic shift')
            width=int(kind[1:])
            count=unsigned_shift_count(region,ident,count,width) if count_kind in ('u8','u16','u32','u64') else checked_shift_count(region,ident,count,count_kind,width,exception)
            if kind in ('u8','u16','u32','u64'):
                wide=ident();region.append({'op':'i32ToBigint','id':wide,'value':count});result=bigint_shift_dynamic(region,ident,value,wide,mode,reverse_negative=False)
                return unsigned_normalize(region,result,kind) if mode=='left' else result,kind
            return bit_shift(region,ident,value,count,kind,mode),kind
        if k=='shiftConst':
            value,kind=expression(node['value'],region,scope,depth+1);count=node.get('count');mode=node.get('mode')
            if kind!=t or kind not in ('i32','i64','u8','u16','u32','u64') or type(count) is not int or not 0<=count<=int(kind[1:]) or mode not in ('left','right'): fail('INVALID_PROGRAM','Scalar shift contract')
            count_id=ident();region.append({'op':'const','id':count_id,'type':{'kind':'i32'},'value':str(count)})
            if kind in ('u8','u16','u32','u64'):
                wide=ident();region.append({'op':'i32ToBigint','id':wide,'value':count_id});result=bigint_shift_dynamic(region,ident,value,wide,mode,reverse_negative=False)
                return unsigned_normalize(region,result,kind) if mode=='left' else result,kind
            return bit_shift(region,ident,value,count_id,kind,mode),kind
        if k=='bitNot':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind!=t: fail('INVALID_PROGRAM','Scalar bitwise type')
            result=bit_not(region,ident,value,'bigint' if kind in ('u8','u16','u32','u64') else kind)
            return unsigned_normalize(region,result,kind) if kind in ('u8','u16','u32','u64') else result,kind
        if k=='not':
            value,kind=expression(node['value'],region,scope,depth+1)
            if kind!='bool': fail('INVALID_PROGRAM','Scalar boolean operand')
            out=ident();region.append({'op':'not','id':out,'value':value});return out,'bool'
        if k=='call':
            if node['callee'] not in signatures: fail('UNRESOLVED_BINDING','Scalar call target')
            fid,expected,returns=signatures[node['callee']];args=[expression(x,region,scope,depth+1) for x in node['args']]
            if [t for _,t in args]!=expected or returns!=t: fail('INVALID_PROGRAM','Scalar call signature')
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[x for x,_ in args]});return out,returns
        if k=='matchExpr':
            selector,selector_type=expression(node['selector'],region,scope,depth+1)
            if selector_type not in ('bool','i32','i64'): fail('UNSUPPORTED_FEATURE','Scalar match selector')
            tests=[];blocks=[];default=None
            for index,case in enumerate(node['cases']):
                arm_region=[];value,kind=expression(case['value'],arm_region,scope,depth+1)
                if kind!=t: fail('INVALID_PROGRAM','Scalar match arm type')
                arm_id=ident();blocks.append({'id':arm_id,'params':[],'body':arm_region,'term':{'kind':'yield','value':value}})
                labels=case['tests']
                if not labels:
                    if case.get('guard') is not None:
                        tests.append((None,arm_id,case['guard'],index))
                    else:
                        if default is not None or index+1!=len(node['cases']): fail('INVALID_PROGRAM','Scalar match default')
                        default=arm_id
                else: tests.extend((label,arm_id,case.get('guard'),index) for label in labels)
            if default is None and node.get('exhaustiveBool') and selector_type=='bool' and tests:
                values={label.get('value') for label,_,guard,_ in tests if guard is None and label is not None and label.get('kind')=='literal' and label.get('type')=='bool'}
                last_label,_,last_guard,_=tests[-1]
                if values!={True,False} or last_guard is not None or last_label is None or last_label.get('kind')!='literal' or last_label.get('type')!='bool' or type(last_label.get('value')) is not bool: fail('INVALID_PROGRAM','Scalar match exhaustiveness')
                default=tests[-1][1];tests=tests[:-1]
            if default is None: fail('UNSUPPORTED_FEATURE','Scalar match exhaustiveness')
            test_ids=[ident() for _ in tests]
            for index,(label,arm_id,guard,case_index) in enumerate(tests):
                test_region=[];matched=arm_id
                if label is not None:
                    right,rt=expression(label,test_region,scope,depth+1)
                    if rt!=selector_type: fail('INVALID_PROGRAM','Scalar match pattern type')
                    equal=ident();test_region.append({'op':'eq','id':equal,'left':selector,'right':right})
                if guard is not None:
                    guard_region=[];guard_value,guard_type=expression(guard,guard_region,scope,depth+1)
                    if guard_type!='bool': fail('INVALID_PROGRAM','Scalar match guard type')
                    matched=ident();guard_other=next((test_ids[j] for j in range(index+1,len(tests)) if tests[j][3]>case_index),default)
                    blocks.append({'id':matched,'params':[],'body':guard_region,'term':{'kind':'branch','condition':guard_value,'trueTarget':arm_id,'trueArgs':[],'falseTarget':guard_other,'falseArgs':[]}})
                other=test_ids[index+1] if index+1<len(tests) else default
                term={'kind':'jump','target':matched,'args':[]} if label is None else {'kind':'branch','condition':equal,'trueTarget':matched,'trueArgs':[],'falseTarget':other,'falseArgs':[]}
                blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':term})
            result=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':descriptor(t),'entry':test_ids[0] if test_ids else default,'args':[],'blocks':blocks});return result,t
        if k=='conditional':
            condition,ct=expression(node['condition'],region,scope,depth+1)
            if ct!='bool': fail('INVALID_PROGRAM','Scalar conditional type')
            yes_body=[];yes_value,yes_type=expression(node['then'],yes_body,scope,depth+1)
            no_body=[];no_value,no_type=expression(node['else'],no_body,scope,depth+1)
            if yes_type!=t or no_type!=t: fail('INVALID_PROGRAM','Scalar conditional branches')
            entry=ident();yes=ident();no=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},
                    {'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_value}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':descriptor(t),'entry':entry,'args':[],'blocks':blocks});return out,t
        if k=='binary':
            op=node['op'];left,lt=expression(node['left'],region,scope,depth+1)
            if op in ('and','or'):
                if lt!='bool': fail('INVALID_PROGRAM','Scalar boolean operand')
                right_body=[];right,rt=expression(node['right'],right_body,scope,depth+1)
                if rt!='bool': fail('INVALID_PROGRAM','Scalar boolean operand')
                entry=ident();yes=ident();no=ident();out=ident();literal=ident();is_and=op=='and';constant={'op':'const','id':literal,'type':{'kind':'bool'},'value':not is_and}
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':right_body if is_and else [constant],'term':{'kind':'yield','value':right if is_and else literal}},{'id':no,'params':[],'body':[constant] if is_and else right_body,'term':{'kind':'yield','value':literal if is_and else right}}]
                blocks.sort(key=lambda x:x['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
            right,rt=expression(node['right'],region,scope,depth+1)
            if lt!=rt: fail('INVALID_PROGRAM','Scalar operand types')
            if lt in ('f32','f64'):
                operation={'add':'f64Add','sub':'f64Sub','mul':'f64Mul','div':'f64DivIEEE','eq':'f64Eq','ne':'f64Eq','lt':'f64Lt','le':'f64Le','gt':'f64Gt','ge':'f64Ge'}.get(op)
                if operation is None or t!=('bool' if op in ('eq','ne','lt','le','gt','ge') else lt): fail('UNSUPPORTED_FEATURE','Scalar float operation')
                out=ident();region.append({'op':operation,'id':out,'left':left,'right':right})
                if op=='ne': inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
                if lt=='f32' and t=='f32': rounded=ident();region.append({'op':'f64RoundF32','id':rounded,'value':out});out=rounded
                return out,t
            if lt in ('u8','u16','u32','u64'):
                if op in ('bitAnd','bitOr','bitXor','bitAndNot'):
                    if t!=lt: fail('INVALID_PROGRAM','unsigned bitwise result')
                    if op=='bitAndNot': right=bit_not(region,ident,right,'bigint')
                    return bigint_bit_binary(region,ident,left,right,{'bitAnd':'and','bitOr':'or','bitXor':'xor','bitAndNot':'and'}[op]),lt
                if op in ('add','sub','mul'):
                    if t!=lt: fail('INVALID_PROGRAM','unsigned arithmetic result')
                    out=ident();region.append({'op':op,'id':out,'left':left,'right':right});return unsigned_normalize(region,out,lt),lt
                if op in ('div','rem'):
                    if t!=lt: fail('INVALID_PROGRAM','unsigned division result')
                    zero=ident();bad=ident();out=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'eq','id':bad,'left':right,'right':zero},{'op':'if','condition':bad,'then':[{'op':'throw','type':'go.runtime.Panic'}],'else':[]},{'op':'floorDiv' if op=='div' else 'mod','id':out,'left':left,'right':right}]);return out,lt
            if op in ('bitAnd','bitOr','bitXor','bitAndNot'):
                if t!=lt: fail('INVALID_PROGRAM','Scalar bitwise result')
                if op=='bitAndNot': right=bit_not(region,ident,right,lt)
                return bit_binary(region,ident,left,right,lt,{'bitAnd':'and','bitOr':'or','bitXor':'xor','bitAndNot':'and'}[op]),lt
            if op=='div': fail('UNSUPPORTED_FEATURE','Scalar panic semantics for division')
            if lt=='bytes' and op not in ('add','eq','ne'): fail('UNSUPPORTED_FEATURE','Scalar string ordering')
            if op in ('gt','le'): left,right=right,left
            operation={'add':'add','sub':'sub','mul':'mul','eq':'eq','ne':'eq','lt':'lt','gt':'lt','le':'lt','ge':'lt'}.get(op)
            if operation is None: fail('UNSUPPORTED_FEATURE','Scalar binary operation')
            if lt=='bytes' and op=='add': operation='bytesConcat'
            out=ident();region.append({'op':operation,'id':out,'left':left,'right':right})
            if op in ('ne','le','ge'):
                inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
            return out,t
        fail('UNSUPPORTED_FEATURE','Scalar expression')
    expansion=[0]
    def changes_local(node):
        pending=[node]
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('kind')=='local' and not item.get('new'): return True
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        return False
    def flatten_sequence(items, depth=0):
        # Extractors use unique binding identities, so nested lexical blocks can
        # share this continuation without introducing source-name collisions.
        if depth>64: fail('RESOURCE_LIMIT','Scalar control depth')
        result=[]
        for item in items:
            if item.get('kind')=='sequence': result.extend(flatten_sequence(item['items'],depth+1))
            else: result.append(item)
            if len(result)>20000: fail('RESOURCE_LIMIT','Scalar control expansion')
        return result
    def statements(node,scope,returns,depth=0,*,branch=False,loop=False):
        if depth>64: fail('RESOURCE_LIMIT','Scalar control depth')
        k=node['kind'];region=[]
        if k=='sequence':
            items=flatten_sequence(node['items']);expansion[0]+=len(items)
            if expansion[0]>20000: fail('RESOURCE_LIMIT','Scalar control expansion')
            for position,item in enumerate(items):
                if item.get('kind')=='if' and changes_local(item):
                    if loop:
                        region.extend(statements(item,scope,returns,depth+1,loop=True));continue
                    condition,t=expression(item['condition'],region,scope)
                    if t!='bool': fail('INVALID_PROGRAM','Scalar condition type')
                    tail=items[position+1:]
                    yes={'kind':'sequence','items':[item['then'],*tail]};no={'kind':'sequence','items':[item['else'],*tail]}
                    region.append({'op':'if','condition':condition,'then':statements(yes,dict(scope),returns,depth+1),'else':statements(no,dict(scope),returns,depth+1)})
                    return region
                region.extend(statements(item,scope,returns,depth+1,branch=branch,loop=loop))
        elif k=='local':
            name=node['name'];is_new=node['new']
            if is_new and name in scope or not is_new and name not in scope: fail('UNRESOLVED_BINDING','Scalar local binding')
            if branch and not is_new: fail('UNSUPPORTED_FEATURE','Scalar branch assignment')
            value,t=expression(node['value'],region,scope)
            if t!=node['type'] or not is_new and scope[name][1]!=t: fail('INVALID_PROGRAM','Scalar local type')
            if t.startswith('struct:') and node['value']['kind']!='structNew':
                copied={}
                for field in sorted(struct_fields[t]):
                    item=ident();region.append({'op':'load','id':item,'object':value,'field':field});copied[field]=item
                value=ident();region.append({'op':'alloc','id':value,'class':struct_ids[t],'fields':copied})
            scope[name]=(value,t)
        elif k=='loop':
            if branch: fail('UNSUPPORTED_FEATURE','Scalar loop in branch')
            names=list(scope);state=[];inner={}
            for name in names:
                initial,t=scope[name];slot=ident();result=ident();state.append({'id':slot,'initial':initial,'result':result});inner[name]=(slot,t)
            condition=[];test,t=expression(node['condition'],condition,inner)
            if t!='bool': fail('INVALID_PROGRAM','Scalar loop condition')
            body_scope=dict(inner);body=statements(node['body'],body_scope,returns,depth+1,loop=True)
            region.append({'op':'loop','state':state,'condition':condition,'test':test,'body':body,'next':[body_scope[n][0] for n in names]})
            for name,item in zip(names,state): scope[name]=(item['result'],scope[name][1])
        elif k=='effect':
            expression(node['value'],region,scope,depth+1)
        elif k=='structWrite':
            pointer,pt=expression(node['pointer'],region,scope,depth+1);value,t=expression(node['value'],region,scope,depth+1)
            if pt!='ptr:'+t or t not in struct_fields: fail('INVALID_PROGRAM','Scalar struct pointer assignment')
            values={}
            for field in struct_fields[t]:
                current=ident();region.append({'op':'load','id':current,'object':value,'field':field});values[field]=current
            for field,current in values.items(): region.append({'op':'store','object':pointer,'field':field,'value':current})
        elif k=='objectSet':
            obj,kind=expression(node['object'],region,scope,depth+1);value,t=expression(node['value'],region,scope,depth+1)
            shape=kind[4:] if kind.startswith('ptr:struct:') else kind
            if shape not in struct_fields or struct_fields[shape].get(node['field'])!=t: fail('INVALID_PROGRAM','Scalar struct assignment')
            region.append({'op':'store','object':obj,'field':node['field'],'value':value})
        elif k=='arraySet':
            array,kind=expression(node['array'],region,scope,depth+1);index_node=node['index'];index_scope=scope
            if isinstance(index_node,dict) and index_node.get('kind')=='checkedIndex':
                saved,saved_kind=expression(index_node['value'],region,scope,depth+1);name='@go_index_'+ident();index_scope=dict(scope);index_scope[name]=(saved,saved_kind);index_node={'kind':'checkedIndex','value':{'kind':'variable','name':name,'type':saved_kind}}
                index=None
            else: index=slice_index(index_node,region,scope,depth,array)
            value,t=expression(node['value'],region,scope,depth+1)
            if kind!='slice:'+t: fail('INVALID_PROGRAM','Scalar slice assignment')
            if index is None: index=slice_index(index_node,region,index_scope,depth,array)
            value=slice_box(value,t,region);data=ident();offset=ident();physical=ident();region.extend([{'op':'load','id':data,'object':array,'field':'data'},{'op':'load','id':offset,'object':array,'field':'offset'},{'op':'add','id':physical,'left':offset,'right':index},{'op':'arrayStore','array':data,'index':physical,'value':value}])
        elif k=='globalSet':
            value,t=expression(node['value'],region,scope)
            if t!=node['type']: fail('INVALID_PROGRAM','Scalar global assignment')
            if t in ('u8','u16','u32','u64'): unsigned_check(region,value,t)
            region.append({'op':'globalStore','name':node['name'],'type':descriptor(t),'value':value})
        elif k=='return':
            value,t=expression(node['value'],region,scope)
            if t!=returns: fail('INVALID_PROGRAM','Scalar return type')
            region.append({'op':'return','value':value})
        elif k=='if':
            condition,t=expression(node['condition'],region,scope)
            if t!='bool': fail('INVALID_PROGRAM','Scalar condition type')
            if loop and changes_local(node):
                changed=set();pending=[node]
                while pending:
                    item=pending.pop()
                    if isinstance(item,dict):
                        if item.get('kind')=='local' and not item.get('new'): changed.add(item['name'])
                        if item.get('kind')=='return': fail('UNSUPPORTED_FEATURE','Scalar loop branch return')
                        pending.extend(item.values())
                    elif isinstance(item,list): pending.extend(item)
                if len(changed)!=1: fail('UNSUPPORTED_FEATURE','Scalar loop branch multiple assignments')
                name=next(iter(changed))
                if name not in scope: fail('UNRESOLVED_BINDING','Scalar loop branch local')
                yes_scope=dict(scope);no_scope=dict(scope)
                yes_body=statements(node['then'],yes_scope,returns,depth+1,loop=True)
                no_body=statements(node['else'],no_scope,returns,depth+1,loop=True)
                entry=ident();yes=ident();no=ident();result=ident()
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                        {'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_scope[name][0]}},
                        {'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_scope[name][0]}}]
                blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':descriptor(scope[name][1]),'entry':entry,'args':[],'blocks':blocks});scope[name]=(result,scope[name][1])
            else:
                region.append({'op':'if','condition':condition,'then':statements(node['then'],dict(scope),returns,depth+1,branch=True,loop=loop),'else':statements(node['else'],dict(scope),returns,depth+1,branch=True,loop=loop)})
        else: fail('UNSUPPORTED_FEATURE','Scalar statement')
        return region
    functions=[]
    for n in nodes:
        fid,kinds,returns=signatures[n['name']];scope={};params=[]
        for p,t in zip(n['params'],kinds):
            value=ident();scope[p['name']]=(value,t);params.append({'id':value,'type':descriptor(t)})
        # Go and Dart records can use the same CFG machinery, including nested
        # branches and all live locals; post executes on continue but not break.
        checks=[]
        for param,kind in zip(params,kinds):
            if kind=='f32':
                rounded=ident();checks.append({'op':'f64RoundF32','id':rounded,'value':param['id']})
                name=next(p['name'] for p in n['params'] if scope[p['name']][0]==param['id']);scope[name]=(rounded,kind)
            if kind in ('u8','u16','u32','u64'):
                unsigned_check(checks,param['id'],kind)
        functions.append({'op':'function','id':fid,'params':params,'returns':descriptor(returns),'body':checks+lower_cfg(n['body'],scope,ident=ident,expression=expression,descriptor=descriptor,leaf=lambda item,local,depth:statements(item,local,returns,depth))})
    if symbol_metadata is not None:
        if not isinstance(symbol_metadata,dict) or symbol_metadata: fail('INVALID_FORMAT','symbol metadata output')
        symbol_metadata.update({n['name']:{'id':signatures[n['name']][0],'public':n.get('public',True),'source':n.get('source','')} for n in nodes})
    selected=entries[0];fid,kinds,returns=signatures[selected['name']]
    inputs=[{'op':'input','id':ident(),'type':descriptor(t)} for t in kinds];out=ident();entry_checks=[]
    for input_node,kind in zip(inputs,kinds):
        if not kind.startswith('slice:u'): continue
        element=kind[6:];header=input_node['id'];data,length,capacity,offset,nil,zero,one,array_length=(ident() for _ in range(8))
        entry_checks.extend([{'op':'load','id':data,'object':header,'field':'data'},{'op':'load','id':length,'object':header,'field':'length'},{'op':'load','id':capacity,'object':header,'field':'capacity'},{'op':'load','id':offset,'object':header,'field':'offset'},{'op':'load','id':nil,'object':header,'field':'isNil'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayLength','id':array_length,'array':data}])
        def reject_if(test,body=entry_checks): body.append({'op':'if','condition':test,'then':[{'op':'throw','type':'go.InvalidInput'}],'else':[]})
        for field in (length,capacity,offset):
            bad=ident();entry_checks.append({'op':'lt','id':bad,'left':field,'right':zero});reject_if(bad)
        for left,right in ((capacity,length),(array_length,offset)):
            bad=ident();entry_checks.append({'op':'lt','id':bad,'left':left,'right':right});reject_if(bad)
        space,bad=(ident() for _ in range(2));entry_checks.extend([{'op':'sub','id':space,'left':array_length,'right':offset},{'op':'lt','id':bad,'left':space,'right':capacity}]);reject_if(bad)
        nil_empty,nil_bad=(ident() for _ in range(2));entry_checks.extend([{'op':'eq','id':nil_empty,'left':capacity,'right':zero},{'op':'not','id':nil_bad,'value':nil_empty},{'op':'if','condition':nil,'then':[{'op':'if','condition':nil_bad,'then':[{'op':'throw','type':'go.InvalidInput'}],'else':[]}],'else':[]}])
        low,high=(ident() for _ in range(2));entry_checks.extend([{'op':'const','id':low,'type':{'kind':'bigint'},'value':'0'},{'op':'const','id':high,'type':{'kind':'bigint'},'value':str(1 << int(element[1:]))}])
        index,final,test,physical,value,negative,inside,outside,next_index=(ident() for _ in range(9));body=[{'op':'add','id':physical,'left':offset,'right':index},{'op':'arrayLoad','id':value,'array':data,'index':physical},{'op':'lt','id':negative,'left':value,'right':low}];reject_if(negative,body);body.extend([{'op':'lt','id':inside,'left':value,'right':high},{'op':'not','id':outside,'value':inside}]);reject_if(outside,body);body.append({'op':'add','id':next_index,'left':index,'right':one})
        entry_checks.append({'op':'loop','state':[{'id':index,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':index,'right':capacity}],'test':test,'body':body,'next':[next_index]})
    return validate({'programId':program_id,'revision':revision,'entryName':selected['name'],'classes':sorted([{'id':struct_ids[kind],'fields':[{'name':name,'type':descriptor(t)} for name,t in sorted(struct_fields[kind].items())]} for kind in struct_ids]+[{'id':cid,'fields':[{'name':'capacity','type':{'kind':'i32'}},{'name':'data','type':{'kind':'array','element':({'kind':'dynamic'} if kind[6:]=='bytes' else descriptor(kind[6:])),'nullable':False}},{'name':'isNil','type':{'kind':'bool'}},{'name':'length','type':{'kind':'i32'}},{'name':'offset','type':{'kind':'i32'}}]} for kind,cid in slice_ids.items()],key=lambda item:item['id']),'instructions':functions+inputs+entry_checks+[{'op':'call','id':out,'callee':fid,'args':[x['id'] for x in inputs]},{'op':'return','value':out}]})
