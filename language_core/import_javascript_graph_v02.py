"""Bounded ES-module graph importer with explicit entry signatures.

Imports are statically bound to supplied artifacts. Module state can contain
selected primitive values and pure initializers; a collection may also request
the separately bounded runtime initialization profile. Dynamic import and
unsupported module effects remain rejected. Node/Acorn are external tooling.
"""
import copy
import hashlib
import json
import math
import re
import struct
import posixpath
import shutil
import subprocess
from pathlib import Path
from .codec import CoreError,canonical,fail
from .import_javascript_ast_v02 import import_javascript
from .javascript_number_v02 import js_number_power
from .schema_v02 import validate


def import_javascript_graph(manifest,sources,*,program_id=None,node=None,_collection=False):
    fields={'format','entryModule','entry','sources','signatures'};optional={'runtimeInitialization','runtimeRoot','numberProfile','numericCoercion','dateProfile','effectManifest'}
    if not isinstance(manifest,dict) or not fields<=set(manifest) or set(manifest)-fields-optional or manifest['format']!='0.1': fail('INVALID_FORMAT','JavaScript graph manifest')
    if type(manifest.get('runtimeInitialization',False)) is not bool or 'runtimeRoot' in manifest and (not manifest.get('runtimeInitialization',False) or not isinstance(manifest['runtimeRoot'],str)): fail('INVALID_FORMAT','JavaScript runtime initialization')
    numeric_coercion=manifest.get('numericCoercion','closed')
    if numeric_coercion not in ('closed','extended'): fail('INVALID_FORMAT','JavaScript numeric coercion profile')
    date_profile=manifest.get('dateProfile','closed')
    if date_profile not in ('closed','locked-utc','locked-utc-clock','realm-utc','dynamic-realm'): fail('INVALID_FORMAT','JavaScript graph Date profile')
    if date_profile=='dynamic-realm' and not _collection: fail('UNSUPPORTED_FEATURE','dynamic Date requires shared realm collection')
    if _collection and date_profile=='locked-utc-clock' and 'effectManifest' not in manifest: fail('UNRESOLVED_BINDING','JavaScript graph clock effect contract')
    number_profile=manifest.get('numberProfile','i32')
    if number_profile not in ('i32','f64'): fail('INVALID_FORMAT','JavaScript number profile')
    records=manifest['sources'];signatures=copy.deepcopy(manifest['signatures'])
    if not isinstance(records,list) or not 1<=len(records)<=100 or not isinstance(sources,dict) or not isinstance(signatures,dict): fail('INVALID_FORMAT','JavaScript graph sources')
    executable=node or shutil.which('node');parser=Path(__file__).parent/'javascript'/'parse_module.cjs'
    if not executable or not (parser.parent/'node_modules'/'acorn'/'package.json').is_file(): fail('UNSUPPORTED_FEATURE','Node or Acorn unavailable')
    trees={};names=[];total=0
    for record in records:
        if not isinstance(record,dict) or set(record)!={'path','sha256'}: fail('INVALID_FORMAT','JavaScript source record')
        path=record['path'];digest=record['sha256']
        if not isinstance(path,str) or not path or path.startswith('/') or '\\' in path or any(x in ('','.','..') for x in path.split('/')): fail('INVALID_FORMAT','JavaScript source path')
        raw=sources.get(path)
        if not isinstance(raw,bytes) or not isinstance(digest,str) or hashlib.sha256(raw).hexdigest()!=digest: fail('INTEGRITY_FAILURE','JavaScript source artifact')
        total+=len(raw)
        if len(raw)>1024*1024 or total>32*1024*1024: fail('RESOURCE_LIMIT','JavaScript graph size')
        try: raw.decode('utf-8');result=subprocess.run([executable,str(parser)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,check=False)
        except UnicodeError: fail('INVALID_FORMAT','JavaScript source Unicode')
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','JavaScript parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','Node unavailable')
        if result.returncode or len(result.stdout)>8*1024*1024: fail('UNSUPPORTED_FEATURE','JavaScript module syntax')
        try: trees[path]=json.loads(result.stdout)
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','JavaScript parser response')
        names.append(path)
    if names!=sorted(set(names)) or set(sources)!=set(names) or set(signatures)!=set(names): fail('INVALID_FORMAT','JavaScript source set')
    functions={};global_vars={};exports={};imports={};import_order={};aliases={};module_globals={};module_values={};state=[];module_steps={};declared_vars=set();var_state_indices={}
    undefined_value=object();optional_skip=object()
    class StaticBigInt(int): pass
    def static_bigint(value):
        from .values_v02 import bounded_bigint
        return StaticBigInt(bounded_bigint(int(value)))
    def text_units(value):
        data=value.encode('utf-16-le','surrogatepass')
        return [data[i] | data[i+1]<<8 for i in range(0,len(data),2)]
    def static_string(value):
        if value is undefined_value: return 'undefined'
        if value is None: return 'null'
        if type(value) is bool: return 'true' if value else 'false'
        if type(value) is StaticBigInt: return str(value)
        if type(value) is str: return value
        if type(value) in (int,float):
            from .values_v02 import Float64, js_number_to_string
            return js_number_to_string(Float64.from_float(float(value)))
        fail('UNSUPPORTED_FEATURE','JavaScript initializer string conversion')
    def static_number(value):
        if value is undefined_value: return float('nan')
        if value is None: return 0.0
        if type(value) is bool: return float(value)
        if type(value) in (int,float): return float(value)
        if type(value) is str:
            from .values_v02 import DynamicValue, Heap, Text, Type
            return Heap().js_to_number(DynamicValue(Type('text'),Text(tuple(text_units(value))))).to_float()
        fail('UNSUPPORTED_FEATURE','JavaScript initializer numeric conversion')
    def static_uint32(value):
        number=static_number(value)
        return math.trunc(number)%0x100000000 if math.isfinite(number) else 0
    def signed32(value):
        value &= 0xffffffff
        return value-0x100000000 if value&0x80000000 else value
    def static_string_bigint(value):
        # StringToBigInt whitespace and grammar, bounded by the P BigInt policy.
        text=value.strip('\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff')
        if not text: return 0
        if re.fullmatch(r'[+-]?[0-9]+',text): base=10
        elif re.fullmatch(r'0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+',text): base=0
        else: return None
        if len(text)>4098: fail('RESOURCE_LIMIT','JavaScript BigInt comparison text')
        try: return int(text,base)
        except ValueError: fail('RESOURCE_LIMIT','JavaScript BigInt comparison text')
    def static_truthy(value):
        if value is undefined_value or value is None: return False
        if type(value) is bool: return value
        if type(value) is StaticBigInt: return value!=0
        if type(value) in (int,float): return value!=0 and not math.isnan(value)
        if type(value) is str: return bool(value)
        fail('UNSUPPORTED_FEATURE','JavaScript initializer truthiness')
    def static_value(node,path,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','JavaScript initializer depth')
        kind=node.get('type')
        # The parser serializes BigInt values as JSON strings; retain their
        # numeric identity rather than treating them as JavaScript text.
        if kind=='Literal' and 'bigint' in node:
            raw=node['bigint']
            if not isinstance(raw,str) or not raw.isascii() or not raw.isdigit() or len(raw)>4096: fail('RESOURCE_LIMIT','JavaScript BigInt initializer')
            return static_bigint(raw)
        if kind=='Literal' and node.get('value') is None and node.get('raw')=='null': return None
        if kind=='Literal' and node.get('value') is None:
            # JSON.stringify turns the parser's nonfinite Number into null;
            # recover numeric literals only, never a null or regexp literal.
            raw=node.get('raw','').replace('_','')
            if re.fullmatch(r'(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?',raw):
                value=float(raw)
                if math.isinf(value): return value
            elif re.fullmatch(r'0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+',raw):
                try: value=float(int(raw,0))
                except OverflowError: value=math.inf
                if math.isinf(value): return value
            fail('UNSUPPORTED_FEATURE','JavaScript nonfinite literal')
        if kind=='Literal' and type(node.get('value')) is bool: return node['value']
        if kind=='Literal' and type(node.get('value')) is str: return node['value']
        if kind=='TemplateLiteral':
            quasis=node.get('quasis',[]);expressions=node.get('expressions',[])
            if len(quasis)!=len(expressions)+1: fail('INVALID_FORMAT','JavaScript initializer template')
            parts=[];length=0
            for index,quasi in enumerate(quasis):
                cooked=quasi.get('value',{}).get('cooked')
                if not isinstance(cooked,str): fail('UNSUPPORTED_FEATURE','JavaScript initializer template escape')
                part=cooked if index==0 else static_string(static_value(expressions[index-1],path,depth+1))+cooked
                length+=len(text_units(part))
                if length>1000000: fail('RESOURCE_LIMIT','JavaScript initializer text')
                parts.append(part)
            return ''.join(parts)
        if kind=='Literal' and type(node.get('value')) in (int,float):
            value=node['value']
            if type(value) is int and 0<=value<(1<<31) and number_profile=='i32': return value
            try: value=float(value)
            except (OverflowError,ValueError): fail('UNSUPPORTED_FEATURE','JavaScript initializer number')
            if not math.isfinite(value): fail('UNSUPPORTED_FEATURE','JavaScript nonfinite initializer')
            return value
        if kind=='Identifier' and node.get('name') in module_values[path]: return module_values[path][node['name']]
        if kind=='ChainExpression':
            value=static_value(node['expression'],path,depth+1)
            return undefined_value if value is optional_skip else value
        if kind=='MemberExpression':
            target=static_value(node['object'],path,depth+1)
            if target is optional_skip: return optional_skip
            if node.get('optional') and (target is None or target is undefined_value): return optional_skip
            if type(target) is not str: fail('UNSUPPORTED_FEATURE','JavaScript initializer member receiver')
            prop=node.get('property',{})
            if node.get('computed'):
                key=static_string(static_value(prop,path,depth+1))
            elif prop.get('type')=='Identifier': key=prop.get('name')
            else: fail('UNSUPPORTED_FEATURE','JavaScript initializer member key')
            units=text_units(target)
            if key=='length': return len(units) if number_profile=='i32' else float(len(units))
            # A present string index is an immutable own property; absent keys
            # can consult a mutable prototype and therefore remain unsupported.
            if isinstance(key,str) and re.fullmatch(r'0|[1-9][0-9]*',key) and len(key)<=7:
                index=int(key)
                if index<len(units): return chr(units[index])
            fail('UNSUPPORTED_FEATURE','JavaScript initializer string property')
        if kind=='SequenceExpression':
            expressions=node.get('expressions')
            if not isinstance(expressions,list) or not expressions: fail('INVALID_FORMAT','JavaScript initializer sequence')
            if len(expressions)>10000: fail('RESOURCE_LIMIT','JavaScript initializer sequence')
            for item in expressions: value=static_value(item,path,depth+1)
            return value
        if kind=='UnaryExpression' and node.get('operator')=='void':
            static_value(node['argument'],path,depth+1)
            return undefined_value
        if kind=='UnaryExpression' and node.get('operator')=='typeof':
            value=static_value(node['argument'],path,depth+1)
            if value is undefined_value: return 'undefined'
            if value is None: return 'object'
            if type(value) is bool: return 'boolean'
            if type(value) is StaticBigInt: return 'bigint'
            if type(value) in (int,float): return 'number'
            if type(value) is str: return 'string'
            fail('UNSUPPORTED_FEATURE','JavaScript initializer typeof')
        if kind=='UnaryExpression' and node.get('operator')=='-' and node.get('argument',{}).get('type')=='Literal':
            value=node['argument'].get('value')
            if type(value) is int and 0<value<=1<<31 and number_profile=='i32': return -value
            if type(value) in (int,float):
                try: value=-float(value)
                except (OverflowError,ValueError): fail('UNSUPPORTED_FEATURE','JavaScript initializer number')
                if not math.isfinite(value): fail('UNSUPPORTED_FEATURE','JavaScript nonfinite initializer')
                return value
        if kind=='UnaryExpression' and node.get('operator') in ('+','-'):
            operand=static_value(node['argument'],path,depth+1)
            if type(operand) is StaticBigInt:
                if node['operator']=='+': fail('UNSUPPORTED_FEATURE','JavaScript BigInt unary plus')
                return static_bigint(-operand)
            value=static_number(operand);value=value if node['operator']=='+' else -value
            if number_profile=='i32' and value.is_integer() and -(1<<31)<=value<(1<<31) and (value!=0 or math.copysign(1,value)>0): return int(value)
            return value
        if kind=='UnaryExpression' and node.get('operator')=='!':
            value=static_value(node['argument'],path,depth+1)
            return not static_truthy(value)
        if kind=='UnaryExpression' and node.get('operator')=='~':
            value=static_value(node['argument'],path,depth+1)
            if type(value) is StaticBigInt: return static_bigint(~value)
            return signed32(~static_uint32(value))
        if kind=='LogicalExpression' and node.get('operator') in ('&&','||','??'):
            left=static_value(node['left'],path,depth+1)
            op=node['operator']
            if op=='??':
                if left is not None and left is not undefined_value: return left
            elif op=='&&' and not static_truthy(left) or op=='||' and static_truthy(left): return left
            return static_value(node['right'],path,depth+1)
        if kind=='ConditionalExpression':
            condition=static_value(node['test'],path,depth+1)
            return static_value(node['consequent'] if static_truthy(condition) else node['alternate'],path,depth+1)
        if kind=='BinaryExpression' and node.get('operator') in ('+','-','*','/','%','**','&','|','^','<<','>>','>>>'):
            left=static_value(node['left'],path,depth+1);right=static_value(node['right'],path,depth+1)
            if node['operator']=='+' and (type(left) is str or type(right) is str):
                value=static_string(left)+static_string(right)
                if len(text_units(value))>1000000: fail('RESOURCE_LIMIT','JavaScript initializer text')
                return value
            if type(left) is StaticBigInt or type(right) is StaticBigInt:
                if type(left) is not StaticBigInt or type(right) is not StaticBigInt: fail('UNSUPPORTED_FEATURE','mixed BigInt initializer arithmetic')
                operator=node['operator']
                if operator=='>>>': fail('UNSUPPORTED_FEATURE','BigInt unsigned shift initializer')
                if operator in ('/','%') and right==0: fail('UNSUPPORTED_FEATURE','BigInt initializer division by zero')
                if operator=='+': value=left+right
                elif operator=='-': value=left-right
                elif operator=='*': value=left*right
                elif operator in ('&','|','^'):
                    value=left & right if operator=='&' else left | right if operator=='|' else left ^ right
                elif operator in ('<<','>>'):
                    shift=int(right) if operator=='<<' else -int(right)
                    if shift>13607 and left!=0: fail('RESOURCE_LIMIT','BigInt initializer shift')
                    if shift < -13607: value=0 if left>=0 else -1
                    else: value=left<<shift if shift>=0 else left>>-shift
                elif operator=='**':
                    if right<0: fail('UNSUPPORTED_FEATURE','negative BigInt initializer exponent')
                    if abs(left)>1 and right*(abs(left).bit_length()-1)>13607: fail('RESOURCE_LIMIT','BigInt initializer exponent')
                    if right>13607: value=1 if left==1 or left==-1 and right%2==0 else -1 if left==-1 else 0
                    else: value=pow(left,right)
                else:
                    quotient=abs(left)//abs(right)
                    if (left<0)!=(right<0): quotient=-quotient
                    value=quotient if operator=='/' else left-quotient*right
                return static_bigint(value)
            if node['operator']=='**':
                return js_number_power(static_number(left),static_number(right))
            if node['operator'] in ('&','|','^','<<','>>','>>>'):
                operator=node['operator'];a=static_uint32(left);b=static_uint32(right)
                if operator=='>>>':
                    result=a>>(b&31)
                    return result if result<(1<<31) else float(result)
                if operator=='&': result=a&b
                elif operator=='|': result=a|b
                elif operator=='^': result=a^b
                elif operator=='<<': result=a<<(b&31)
                else: result=signed32(a)>>(b&31)
                return signed32(result)
            if node['operator'] not in ('+','-','*','/','%'): fail('UNSUPPORTED_FEATURE','JavaScript numeric initializer operator')
            # JavaScript Number arithmetic rounds every operation to binary64.
            left=static_number(left);right=static_number(right);operator=node['operator']
            if operator in ('/','%'):
                from .values_v02 import f64_ieee_div, f64_ieee_rem
                value=(f64_ieee_div(left,right) if operator=='/' else f64_ieee_rem(left,right)).to_float()
            else: value=left+right if operator=='+' else left-right if operator=='-' else left*right
            # Preserve negative zero rather than silently converting it to i32.
            if number_profile=='i32' and math.isfinite(value) and value.is_integer() and -(1<<31)<=value<(1<<31) and (value!=0 or math.copysign(1,value)>0): return int(value)
            return value
        if kind=='BinaryExpression' and node.get('operator') in ('===','!==','==','!=','<','>','<=','>='):
            left=static_value(node['left'],path,depth+1);right=static_value(node['right'],path,depth+1);op=node['operator']
            numeric=type(left) in (int,float) and type(right) in (int,float)
            both_bigint=type(left) is StaticBigInt and type(right) is StaticBigInt
            if op in ('===','!==','==','!='):
                equal=(left==right if type(left) is StaticBigInt and type(right) is StaticBigInt
                       else text_units(left)==text_units(right) if type(left) is str and type(right) is str
                       else left==right if numeric or type(left) is bool and type(right) is bool
                       else left is right if left is None or left is undefined_value else False)
                if op in ('==','!=') and not equal:
                    if (left is None or left is undefined_value) and (right is None or right is undefined_value): equal=True
                    elif type(left) is StaticBigInt or type(right) is StaticBigInt:
                        bigint,other=(left,right) if type(left) is StaticBigInt else (right,left)
                        if type(other) is str:
                            parsed=static_string_bigint(other);equal=parsed is not None and bigint==parsed
                        elif type(other) in (bool,int,float): equal=bigint==other
                    elif not both_bigint and not (type(left) is str and type(right) is str) and left is not None and left is not undefined_value and right is not None and right is not undefined_value:
                        equal=static_number(left)==static_number(right)
                return equal if op in ('===','==') else not equal
            if type(left) is str and type(right) is str: left,right=text_units(left),text_units(right)
            elif type(left) is StaticBigInt or type(right) is StaticBigInt:
                if type(left) is str: left=static_string_bigint(left)
                elif type(left) is not StaticBigInt: left=static_number(left)
                if type(right) is str: right=static_string_bigint(right)
                elif type(right) is not StaticBigInt: right=static_number(right)
                if left is None or right is None: return False
            elif not numeric and not both_bigint: left,right=static_number(left),static_number(right)
            if op=='<': return left<right
            if op=='>': return left>right
            if op=='<=': return left<=right
            return left>=right
        fail('UNSUPPORTED_FEATURE','JavaScript global initializer')
    def add_decl(path,decl,exported,*,runtime_decl=False):
        kind=decl.get('type')
        if kind=='FunctionDeclaration':
            if decl.get('async') or decl.get('generator') or not isinstance(decl.get('id'),dict): fail('UNSUPPORTED_FEATURE','JavaScript function form')
            name=decl['id']['name'];key=(path,name)
            if key in functions or name in module_globals[path]: fail('CONFLICT','JavaScript binding')
            functions[key]=decl
            if exported: exports[path][name]=('function',key)
        elif kind=='ClassDeclaration':
            if not _collection or not manifest.get('runtimeInitialization',False): fail('UNSUPPORTED_FEATURE','JavaScript module class requires runtime initializer')
            name=decl.get('id',{}).get('name')
            if not isinstance(name,str) or not name or name in module_globals[path] or (path,name) in functions: fail('CONFLICT','JavaScript class binding')
            alias='__p_class_init_'+hashlib.sha256((path+'\0'+name).encode('utf-8')).hexdigest()
            if alias.encode('utf-8') in sources[path] or alias in module_globals[path]: fail('CONFLICT','JavaScript class initializer alias')
            flag=path+'::class-init::'+name;binding={'name':path+'::'+name,'kind':'dynamic','mutable':True,'lexicalFlag':flag};init_binding=dict(binding,lexicalInitializer=True)
            module_globals[path][name]=binding;global_vars[(path,name)]=binding;module_globals[path][alias]=init_binding;global_vars[(path,alias)]=init_binding
            state.extend([{'name':binding['name'],'type':{'kind':'dynamic'},'initial':{'kind':'jsundefined'}},{'name':flag,'type':{'kind':'bool'},'initial':False}])
            initializer=dict(copy.deepcopy(decl),type='ClassExpression',id=None,_moduleClassName=name,_displayName=decl.get('_displayName',name))
            module_steps[path].append({'type':'AssignmentExpression','operator':'=','left':{'type':'Identifier','name':alias},'right':initializer})
            if exported: exports[path][name]=('global',(path,name))
        elif kind=='VariableDeclaration':
            if decl.get('kind') not in ('let','const','var'): fail('UNSUPPORTED_FEATURE','JavaScript global declaration')
            for var in decl['declarations']:
                ident=var.get('id',{});init=var.get('init')
                if ident.get('type')!='Identifier' or init is None and decl.get('kind')=='const' or init is not None and not isinstance(init,dict): fail('UNSUPPORTED_FEATURE','JavaScript global initializer')
                name=ident['name'];key=(path,name)
                repeated=decl['kind']=='var' and key in declared_vars
                if (name in module_globals[path] and not repeated) or key in functions: fail('CONFLICT','JavaScript binding')
                if repeated and init is None:
                    if exported: exports[path][name]=('global',key)
                    continue
                requires_runtime=(runtime_decl and (init is not None or decl['kind']!='var') or
                                  isinstance(init,dict) and init.get('type') in ('ObjectExpression','ArrayExpression'))
                if not requires_runtime and init is not None:
                    try: value=static_value(init,path)
                    except CoreError as error:
                        if error.code!='UNSUPPORTED_FEATURE' or not _collection or not manifest.get('runtimeInitialization',False): raise
                        requires_runtime=True
                elif init is None: value=undefined_value
                if requires_runtime and repeated:
                    binding=module_globals[path][name]
                    if binding.get('kind')=='dynamic':
                        binding.pop('objectOnly',None)
                        for item in state:
                            if item['name']==binding['name']: item.pop('constraint',None);break
                    module_values[path].pop(name,None)
                    module_steps[path].append({'type':'AssignmentExpression','operator':'=','left':{'type':'Identifier','name':name},'right':copy.deepcopy(init)})
                    runtime_decl=True
                    if exported: exports[path][name]=('global',key)
                    continue
                if requires_runtime:
                    if not _collection or not manifest.get('runtimeInitialization',False) or repeated:
                        fail('UNSUPPORTED_FEATURE','JavaScript runtime module initializer')
                    alias='__p_value_init_'+hashlib.sha256((path+'\0'+name).encode('utf-8')).hexdigest()
                    if alias.encode('utf-8') in sources[path] or alias in module_globals[path]: fail('CONFLICT','JavaScript initializer alias')
                    binding={'name':path+'::'+name,'kind':'dynamic','mutable':decl['kind'] in ('let','var')}
                    if decl['kind']!='var':
                        flag=path+'::value-init::'+name;binding['lexicalFlag']=flag
                        state.append({'name':flag,'type':{'kind':'bool'},'initial':False})
                    init_binding=dict(binding,mutable=True,lexicalInitializer=True)
                    module_globals[path][name]=binding;global_vars[key]=binding
                    module_globals[path][alias]=init_binding;global_vars[(path,alias)]=init_binding
                    module_values[path].pop(name,None)
                    state.append({'name':binding['name'],'type':{'kind':'dynamic'},'initial':{'kind':'jsundefined'}})
                    rhs=copy.deepcopy(init) if init is not None else {'type':'UnaryExpression','operator':'void','prefix':True,'argument':{'type':'Literal','value':0,'raw':'0'}}
                    module_steps[path].append({'type':'AssignmentExpression','operator':'=','left':{'type':'Identifier','name':alias},'right':rhs})
                    runtime_decl=True
                    if decl['kind']=='var': declared_vars.add(key)
                    if exported: exports[path][name]=('global',key)
                    continue
                kind='dynamic' if value is None or value is undefined_value else 'bool' if type(value) is bool else 'text' if type(value) is str else 'bigint' if type(value) is StaticBigInt else 'f64' if type(value) is float else 'i32'
                module_values[path][name]=value
                binding={'name':path+'::'+name,'kind':kind,'mutable':decl['kind'] in ('let','var')}
                if kind=='dynamic': binding['objectOnly']=True
                state_item={'name':binding['name'],'type':{'kind':kind,**({'nullable':False} if kind=='text' else {})},'initial':{'kind':'jsundefined' if value is undefined_value else 'jsnull'} if kind=='dynamic' else text_units(value) if kind=='text' else value if kind=='bool' else struct.pack('>d',value).hex() if kind=='f64' else str(value),**({'constraint':'js-object-or-nullish'} if kind=='dynamic' else {})}
                if repeated:
                    previous=module_globals[path][name];previous.clear();previous.update(binding);binding=previous
                    state[var_state_indices[key]]=state_item
                else:
                    if decl['kind']=='var': declared_vars.add(key);var_state_indices[key]=len(state)
                    state.append(state_item)
                module_globals[path][name]=binding;global_vars[key]=binding
                if exported: exports[path][name]=('global',key)
        else: fail('UNSUPPORTED_FEATURE','JavaScript module initialization')
    def export_name(node):
        if node.get('type')=='Identifier' and isinstance(node.get('name'),str): return node['name']
        if node.get('type')=='Literal' and isinstance(node.get('value'),str): return node['value']
        fail('UNSUPPORTED_FEATURE','JavaScript module export name')
    pending_local_exports=[]
    for path in names:
        def flatten_var_block(statement,depth=0):
            if depth>64: fail('RESOURCE_LIMIT','JavaScript module block depth')
            if statement.get('type')=='VariableDeclaration' and statement.get('kind')=='var': return [statement]
            if statement.get('type')!='BlockStatement': return None
            flattened=[]
            for child in statement.get('body',[]):
                part=flatten_var_block(child,depth+1)
                if part is None: return None
                flattened.extend(part)
            return flattened
        body=[]
        for statement in trees[path].get('body',[]):
            flattened=flatten_var_block(statement) if statement.get('type')=='BlockStatement' else None
            body.extend(flattened if flattened is not None else [statement])
        # A module's top-level var names are initialized to undefined before
        # its body executes. Unsupported nested var forms still fail later.
        hoisted_vars=set()
        for statement in body:
            declaration=statement.get('declaration') if statement.get('type')=='ExportNamedDeclaration' else statement
            if isinstance(declaration,dict) and declaration.get('type')=='VariableDeclaration' and declaration.get('kind')=='var':
                for item in declaration.get('declarations',[]):
                    target=item.get('id',{})
                    if target.get('type')=='Identifier': hoisted_vars.add(target['name'])
        exports[path]={};imports[path]=set();import_order[path]=[];aliases[path]={};module_globals[path]={};module_values[path]={name:undefined_value for name in hoisted_vars};module_steps[path]=[];after_runtime=False
        for decl in body:
            k=decl.get('type')
            if k=='ExpressionStatement' and decl.get('expression',{}).get('type') in ('CallExpression','ChainExpression'):
                call=decl['expression'];callee=call.get('callee',{})
                if not manifest.get('runtimeInitialization',False) or not _collection or call['type']=='CallExpression' and (not isinstance(callee,dict) or not isinstance(call.get('arguments'),list)): fail('UNSUPPORTED_FEATURE','JavaScript runtime initializer call')
                module_steps[path].append(copy.deepcopy(call));after_runtime=True;continue
            if (after_runtime or manifest.get('runtimeInitialization',False) and _collection) and k=='ExpressionStatement' and decl.get('expression',{}).get('type') in ('AssignmentExpression','UpdateExpression'):
                assignment=decl['expression'];target=assignment.get('left',{})
                if assignment.get('type')=='UpdateExpression': target=assignment.get('argument',{})
                if assignment.get('operator') not in ('=','+=','-=','*=','/=','%=','**=','<<=','>>=','>>>=','&=','|=','^=','&&=','||=','??=','++','--') or target.get('type')!='Identifier' or target['name'] not in module_globals[path] or not module_globals[path][target['name']]['mutable']: fail('UNSUPPORTED_FEATURE','JavaScript runtime global assignment')
                module_steps[path].append(copy.deepcopy(assignment));after_runtime=True;continue
            if (after_runtime or manifest.get('runtimeInitialization',False) and _collection) and k in ('IfStatement','WhileStatement','ForStatement'):
                def supported_step(statement,depth=0,loops=0):
                    if depth>64: fail('RESOURCE_LIMIT','JavaScript initializer control depth')
                    kind=statement.get('type')
                    if kind=='BlockStatement':
                        for child in statement.get('body',[]): supported_step(child,depth+1,loops)
                    elif kind=='IfStatement':
                        supported_step(statement['consequent'],depth+1,loops)
                        if statement.get('alternate') is not None: supported_step(statement['alternate'],depth+1,loops)
                    elif kind in ('WhileStatement','ForStatement'):
                        if kind=='ForStatement':
                            for part in (statement.get('init'),statement.get('update')):
                                if part is not None: supported_step({'type':'ExpressionStatement','expression':part},depth+1,loops)
                        supported_step(statement['body'],depth+1,loops+1)
                    elif kind=='TryStatement':
                        if statement.get('handler') is not None or statement.get('finalizer') is None: fail('UNSUPPORTED_FEATURE','JavaScript initializer catch or missing finally')
                        supported_step(statement['block'],depth+1,loops);supported_step(statement['finalizer'],depth+1,loops)
                    elif kind in ('BreakStatement','ContinueStatement'):
                        if not loops or statement.get('label') is not None: fail('UNSUPPORTED_FEATURE','JavaScript initializer loop control')
                    elif kind=='ExpressionStatement':
                        assignment=statement.get('expression',{})
                        if assignment.get('type')=='UpdateExpression' and assignment.get('operator') in ('++','--'):
                            target=assignment.get('argument',{})
                        elif assignment.get('type')=='AssignmentExpression' and assignment.get('operator') in ('=','+=','-=','*=','/=','%=','**=','<<=','>>=','>>>=','&=','|=','^=','&&=','||=','??='):
                            target=assignment.get('left',{})
                        else: fail('UNSUPPORTED_FEATURE','JavaScript initializer control statement')
                        if target.get('type')!='Identifier' or target['name'] not in module_globals[path] or not module_globals[path][target['name']]['mutable']: fail('UNSUPPORTED_FEATURE','JavaScript initializer control statement')
                    else: fail('UNSUPPORTED_FEATURE','JavaScript initializer control statement')
                supported_step(decl);module_steps[path].append(copy.deepcopy(decl));after_runtime=True;continue
            if after_runtime:
                declaration=decl.get('declaration') if k in ('ExportNamedDeclaration','ExportDefaultDeclaration') else decl
                allowed=k in ('ImportDeclaration','ExportAllDeclaration') or k=='ExportNamedDeclaration' and declaration is None or isinstance(declaration,dict) and (declaration.get('type') in ('FunctionDeclaration','ClassDeclaration') or _collection and manifest.get('runtimeInitialization',False) and (declaration.get('type')=='VariableDeclaration' or k=='ExportDefaultDeclaration'))
                if not allowed: fail('UNSUPPORTED_FEATURE','JavaScript statement after runtime initializer')
            if k in ('ImportDeclaration','ExportAllDeclaration'): continue
            if k=='ExportDefaultDeclaration':
                # Function declarations have live module bindings. Pure default
                # expressions get a distinct, immutable snapshot binding.
                default_decl=decl.get('declaration',{})
                if default_decl.get('type')=='ClassDeclaration':
                    default_decl=copy.deepcopy(default_decl)
                    if default_decl.get('id') is None:
                        internal='__p_default_class_'+hashlib.sha256(path.encode('utf-8')).hexdigest();default_decl['id']={'type':'Identifier','name':internal};default_decl['_displayName']='default'
                    add_decl(path,default_decl,False)
                    if 'default' in exports[path]: fail('CONFLICT','JavaScript default export')
                    exports[path]['default']=('global',(path,default_decl['id']['name']));after_runtime=True;continue
                if default_decl.get('type')!='FunctionDeclaration':
                    # A bounded pure expression is captured at this source point;
                    # unlike `export {x as default}`, it is not a live alias.
                    internal='__p_default_value_'+hashlib.sha256(path.encode('utf-8')).hexdigest()
                    synthetic={'type':'VariableDeclaration','kind':'const','declarations':[{'type':'VariableDeclarator','id':{'type':'Identifier','name':internal},'init':default_decl}]}
                    previous_steps=len(module_steps[path])
                    add_decl(path,synthetic,False,runtime_decl=after_runtime)
                    if len(module_steps[path])!=previous_steps: after_runtime=True
                    if 'default' in exports[path]: fail('CONFLICT','JavaScript default export')
                    exports[path]['default']=('global',(path,internal));continue
                if default_decl.get('id') is None:
                    internal='__p_default_'+hashlib.sha256(path.encode('utf-8')).hexdigest()
                    if not isinstance(signatures.get(path),dict) or 'default' not in signatures[path] or internal in signatures[path]: fail('INVALID_FORMAT','JavaScript default function signature')
                    signatures[path][internal]=signatures[path].pop('default');default_decl=copy.deepcopy(default_decl);default_decl['id']={'type':'Identifier','name':internal}
                if not isinstance(default_decl.get('id'),dict): fail('UNSUPPORTED_FEATURE','JavaScript default export form')
                add_decl(path,default_decl,False)
                if 'default' in exports[path]: fail('CONFLICT','JavaScript default export')
                exports[path]['default']=('function',(path,default_decl['id']['name']))
                continue
            if k=='ExportNamedDeclaration':
                if decl.get('source') is None and decl.get('declaration') is not None:
                    previous_steps=len(module_steps[path])
                    add_decl(path,decl['declaration'],True,runtime_decl=after_runtime)
                    if len(module_steps[path])!=previous_steps: after_runtime=True
            else:
                previous_steps=len(module_steps[path])
                add_decl(path,decl,False,runtime_decl=after_runtime)
                if len(module_steps[path])!=previous_steps: after_runtime=True
        for decl in trees[path]['body']:
            if decl.get('type')=='ExportNamedDeclaration' and decl.get('declaration') is None and decl.get('source') is None:
                for spec in decl.get('specifiers',[]):
                    local=spec['local']['name'];public=export_name(spec['exported']);key=(path,local)
                    value=('function',key) if key in functions else ('global',key) if key in global_vars else None
                    if public in exports[path] or any(p==path and n==public for p,n,_ in pending_local_exports): fail('CONFLICT','JavaScript export')
                    if value is None: pending_local_exports.append((path,public,local))
                    else: exports[path][public]=value
    # Resolve named re-exports to the original live binding. Build dependency
    # order from source order before resolving names, so initialization order is
    # independent of how many re-export hops a symbol travels.
    pending_reexports=[];pending_imports=[];declared_imports=set();stars={path:[] for path in names};namespaces={path:{} for path in names}
    for path in names:
        for decl in trees[path]['body']:
            if decl.get('type') not in ('ImportDeclaration','ExportNamedDeclaration','ExportAllDeclaration') or decl.get('source') is None: continue
            specifier=decl['source'].get('value')
            if not isinstance(specifier,str) or not specifier.startswith(('./','../')): fail('UNSUPPORTED_FEATURE','JavaScript external import')
            target=posixpath.normpath(posixpath.join(posixpath.dirname(path),specifier))
            if target not in trees: fail('UNRESOLVED_BINDING','JavaScript import source')
            imports[path].add(target)
            if target not in import_order[path]: import_order[path].append(target)
            if decl.get('type')=='ExportAllDeclaration':
                if decl.get('exported') is None: stars[path].append(target)
                else:
                    public=export_name(decl['exported'])
                    if public in exports[path] or any(p==path and name==public for p,_,name,_ in pending_reexports) or any(p==path and name==public for p,name,_ in pending_local_exports): fail('CONFLICT','JavaScript namespace re-export')
                    exports[path][public]=('namespace',target)
            elif decl.get('type')=='ExportNamedDeclaration':
                for spec in decl.get('specifiers',[]):
                    public=export_name(spec['exported']);remote=export_name(spec['local'])
                    if public in exports[path] or any(p==path and name==public for p,_,name,_ in pending_reexports): fail('CONFLICT','JavaScript re-export binding')
                    pending_reexports.append((path,target,public,remote))
            else:
                for spec in decl.get('specifiers',[]):
                    if spec.get('type')=='ImportDefaultSpecifier': public='default'
                    elif spec.get('type')=='ImportSpecifier': public=export_name(spec['imported'])
                    elif spec.get('type')=='ImportNamespaceSpecifier': public=None
                    else: fail('UNSUPPORTED_FEATURE','JavaScript import form')
                    local=spec['local']['name']
                    if (path,local) in declared_imports or (path,local) in functions or local in module_globals[path]: fail('CONFLICT','JavaScript import binding')
                    declared_imports.add((path,local))
                    if public is None: namespaces[path][local]=target
                    else: pending_imports.append((path,target,local,public))
    # Resolve explicit and star exports together. Repeated stars that resolve
    # to the same binding agree; different bindings make the name ambiguous.
    explicit={(path,name):('binding',binding) for path in names for name,binding in exports[path].items()}
    for path,target,public,remote in pending_reexports:
        if (path,public) in explicit: fail('CONFLICT','JavaScript re-export binding')
        explicit[(path,public)]=('remote',(target,remote))
    for path,public,local in pending_local_exports:
        if (path,public) in explicit: fail('CONFLICT','JavaScript export binding')
        explicit[(path,public)]=('local',local)
    import_rules={(path,local):(target,public) for path,target,local,public in pending_imports}
    ambiguous=object();resolution_work=[0]
    def resolve_export(path,name,seen):
        resolution_work[0]+=1
        if resolution_work[0]>1000000: fail('RESOURCE_LIMIT','JavaScript export resolution work')
        key=(path,name)
        if key in seen: return None
        seen=seen|{key};rule=explicit.get(key)
        if rule is not None:
            if rule[0]=='binding': return rule[1]
            if rule[0]=='remote': return resolve_export(*rule[1],seen)
            target=import_rules.get((path,rule[1]));return resolve_export(*target,seen) if target is not None else None
        if name=='default': return None
        resolved=None
        for target in stars[path]:
            candidate=resolve_export(target,name,seen)
            if candidate is ambiguous: return ambiguous
            if candidate is None: continue
            if resolved is not None and resolved!=candidate: return ambiguous
            resolved=candidate
        return resolved
    candidate_names={name for _,name in explicit}
    if len(candidate_names)*len(names)>100000: fail('RESOURCE_LIMIT','JavaScript export graph size')
    for path in names:
        for name in candidate_names:
            binding=resolve_export(path,name,set())
            if binding is not None and binding is not ambiguous: exports[path][name]=binding
        for module,name in explicit:
            if module==path and name not in exports[path]: fail('UNRESOLVED_BINDING','JavaScript export symbol')
    for path,target,local,public in pending_imports:
        binding=resolve_export(target,public,set())
        if binding is None or binding is ambiguous: fail('UNRESOLVED_BINDING','JavaScript imported symbol')
        if binding[0]=='namespace': namespaces[path][local]=binding[1]
        else: aliases[path][local]=binding
    # Keep the narrow object-only contract only when every source assignment
    # is syntactically an ordinary object or a nullish literal. Other writes
    # require the general dynamic global contract.
    for (path,_),fn in functions.items():
        pending=[fn['body']]
        while pending:
            node=pending.pop()
            if isinstance(node,dict):
                if node.get('type')=='AssignmentExpression' and node.get('left',{}).get('type')=='Identifier':
                    binding=module_globals[path].get(node['left'].get('name'));rhs=node.get('right',{})
                    if binding and binding.get('objectOnly'):
                        safe=rhs.get('type')=='ObjectExpression' or rhs.get('type')=='Literal' and rhs.get('value') is None and rhs.get('raw')=='null'
                        if not safe: binding['objectOnly']=False
                pending.extend(node.values())
            elif isinstance(node,list): pending.extend(node)
    for item in state:
        if item.get('constraint')=='js-object-or-nullish' and not global_vars[next(key for key,binding in global_vars.items() if binding['name']==item['name'])].get('objectOnly'):
            del item['constraint']
    visiting=set();done=set();order=[];cycle_found=[False]
    def visit(path):
        if path in visiting:
            cycle_found[0]=True;return
        if path in done: return
        visiting.add(path)
        for dep in import_order[path]: visit(dep)
        visiting.remove(path);done.add(path);order.append(path)
    if not isinstance(manifest['entryModule'],str) or not isinstance(manifest['entry'],str): fail('INVALID_FORMAT','JavaScript graph entry')
    root=manifest.get('runtimeRoot',manifest['entryModule'])
    if root not in trees: fail('UNRESOLVED_BINDING','JavaScript runtime root')
    visit(root);reachable=set(done)
    if manifest.get('runtimeInitialization',False) and reachable!=set(trees): fail('UNSUPPORTED_FEATURE','JavaScript runtime initializer requires reachable graph')
    if cycle_found[0] and manifest.get('runtimeInitialization',False):
        # Only class bindings have runtime initialization flags today. Other
        # top-level bindings are preinitialized, which would erase cyclic TDZ.
        if any(not binding.get('lexicalFlag') for path in names for binding in module_globals[path].values()): fail('UNSUPPORTED_FEATURE','JavaScript cyclic lexical initialization')
        for path in names:
            for step in module_steps[path]:
                target=step.get('left',{}) if step.get('type')=='AssignmentExpression' else {}
                if target.get('type')!='Identifier' or not module_globals[path].get(target.get('name'),{}).get('lexicalInitializer'): fail('UNSUPPORTED_FEATURE','JavaScript cyclic initializer effects')
    for path in names: visit(path)
    # Validate the supplied signature table before adding private wrappers.
    for path in names:
        if not isinstance(signatures.get(path),dict) or set(signatures[path])!={name for mod,name in functions if mod==path}: fail('INVALID_FORMAT','JavaScript function signatures')
    def source_mentions(name):
        pending=list(trees.values())
        while pending:
            obj=pending.pop()
            if isinstance(obj,dict):
                if obj.get('type')=='Identifier' and obj.get('name')==name: return True
                pending.extend(obj.values())
            elif isinstance(obj,list): pending.extend(obj)
        return False
    runtime_steps=[];synthetic_exports=set()
    for path in order:
        for call in module_steps[path]:
            if call.get('type') in ('AssignmentExpression','UpdateExpression','IfStatement','WhileStatement','ForStatement'):
                internal='__p_init_assignment_'+hashlib.sha256((path+'\0'+str(len(runtime_steps))).encode('utf-8')).hexdigest()
                if (path,internal) in functions or internal in module_globals[path] or internal in aliases[path] or source_mentions(internal): fail('CONFLICT','JavaScript initializer name')
                statement={'type':'ExpressionStatement','expression':call} if call['type'] in ('AssignmentExpression','UpdateExpression') else call
                fn={'type':'FunctionDeclaration','id':{'type':'Identifier','name':internal},'params':[],'body':{'type':'BlockStatement','body':[statement,{'type':'ReturnStatement','argument':{'type':'Literal','value':0}}]}}
                functions[(path,internal)]=fn;signatures[path][internal]={'params':[],'returns':'i32'}
                exports[path][internal]=('function',(path,internal));synthetic_exports.add((path,internal));runtime_steps.append({'module':path,'name':internal});continue
            if call.get('type')=='ChainExpression' or call.get('type')=='CallExpression' and (call.get('optional') or call.get('callee',{}).get('type')!='Identifier'):
                internal='__p_init_call_'+hashlib.sha256((path+'\0'+str(len(runtime_steps))).encode('utf-8')).hexdigest()
                if (path,internal) in functions or internal in module_globals[path] or internal in aliases[path] or source_mentions(internal): fail('CONFLICT','JavaScript initializer name')
                fn={'type':'FunctionDeclaration','id':{'type':'Identifier','name':internal},'params':[],'body':{'type':'BlockStatement','body':[{'type':'ExpressionStatement','expression':call},{'type':'ReturnStatement','argument':{'type':'Literal','value':0}}]}}
                functions[(path,internal)]=fn;signatures[path][internal]={'params':[],'returns':'i32'}
                exports[path][internal]=('function',(path,internal));synthetic_exports.add((path,internal));runtime_steps.append({'module':path,'name':internal});continue
            name=call['callee']['name']
            binding=aliases[path].get(name,('function',(path,name)))
            if binding[0]!='function' or binding[1] not in functions: fail('UNRESOLVED_BINDING','JavaScript initializer function')
            target_path,target_name=binding[1]
            sig=signatures[target_path].get(target_name) if isinstance(signatures[target_path],dict) else None
            if not isinstance(sig,dict): fail('UNSUPPORTED_FEATURE','JavaScript initializer signature')
            if call['arguments']:
                internal='__p_init_call_'+hashlib.sha256((path+'\0'+str(len(runtime_steps))).encode('utf-8')).hexdigest();temporary=internal+'_result'
                if (path,internal) in functions or internal in module_globals[path] or internal in aliases[path] or source_mentions(internal) or source_mentions(temporary): fail('CONFLICT','JavaScript initializer name')
                ident=lambda name:{'type':'Identifier','name':name}
                fn={'type':'FunctionDeclaration','id':ident(internal),'params':[],'body':{'type':'BlockStatement','body':[{'type':'VariableDeclaration','kind':'const','declarations':[{'type':'VariableDeclarator','id':ident(temporary),'init':call}]},{'type':'ReturnStatement','argument':{'type':'Literal','value':0}}]}}
                functions[(path,internal)]=fn;signatures[path][internal]={'params':[],'returns':'i32'};binding=('function',(path,internal));target_path,target_name=binding[1]
            elif sig.get('params')!=[]: fail('UNSUPPORTED_FEATURE','JavaScript initializer signature')
            public=target_name
            if exports[target_path].get(target_name)!=('function',binding[1]):
                public='__p_init_'+hashlib.sha256((target_path+'\0'+target_name).encode('utf-8')).hexdigest()
                if public in exports[target_path] and (target_path,public) not in synthetic_exports: fail('CONFLICT','JavaScript initializer name')
                exports[target_path][public]=('function',binding[1]);synthetic_exports.add((target_path,public))
            runtime_steps.append({'module':target_path,'name':public})
    entry=exports.get(manifest['entryModule'],{}).get(manifest['entry'])
    if entry is None or entry[0]!='function': fail('UNRESOLVED_BINDING','JavaScript public entry')
    encoded={key:'p_'+hashlib.sha256((key[0]+'\0'+key[1]).encode('utf-8')).hexdigest() for key in functions};all_signatures={}
    for path in names:
        table=signatures[path];expected={name for mod,name in functions if mod==path}
        if not isinstance(table,dict) or set(table)!=expected: fail('INVALID_FORMAT','JavaScript function signatures')
        for name,sig in table.items(): all_signatures[encoded[(path,name)]]=sig
    global_bindings={};combined=[]
    error_names={'Error','TypeError','RangeError','ReferenceError','SyntaxError','URIError','EvalError','AggregateError','Array','String','JSON','Map','Set','Number','Boolean','BigInt','RegExp','Math','Promise','parseInt','parseFloat'};used_errors=set();pending=list(trees.values())
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if node.get('type')=='Identifier' and node.get('name') in error_names: used_errors.add(node['name'])
            if node.get('type') in ('VariableDeclarator','FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','CatchClause'):
                patterns=([node.get('id')] if node.get('type') in ('VariableDeclarator','FunctionDeclaration','FunctionExpression') else [node.get('param')] if node.get('type')=='CatchClause' else [])+node.get('params',[])
                for pattern in patterns:
                    stack=[pattern]
                    while stack:
                        part=stack.pop()
                        if isinstance(part,dict):
                            if part.get('type')=='Identifier' and part.get('name') in error_names: fail('UNSUPPORTED_FEATURE','JavaScript Error binding shadow')
                            stack.extend(part.values())
                        elif isinstance(part,list): stack.extend(part)
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
    if used_errors and not _collection: fail('UNSUPPORTED_FEATURE','JavaScript Error globals require shared realm')
    for name in used_errors: global_bindings[name]={'kind':'dynamic','mutable':True,'scriptProperty':name,'scriptIntrinsic':True}
    for key,fn in sorted(functions.items()):
        path,name=key;fn=copy.deepcopy(fn);reserved={n for mod,n in functions if mod==path}|set(aliases[path])|set(module_globals[path])|set(namespaces[path]);locals_=set();stack=[(fn['body'],None)]
        def collect_binding(pattern):
            if pattern is None: return
            if not isinstance(pattern,dict): fail('INVALID_FORMAT','JavaScript binding pattern')
            kind=pattern.get('type')
            if kind=='Identifier': locals_.add(pattern['name']);return
            if kind=='AssignmentPattern': collect_binding(pattern.get('left'));return
            if kind=='RestElement': collect_binding(pattern.get('argument'));return
            if kind=='ArrayPattern':
                for element in pattern.get('elements',[]): collect_binding(element)
                return
            if kind=='ObjectPattern':
                for prop in pattern.get('properties',[]): collect_binding(prop.get('argument') if prop.get('type')=='RestElement' else prop.get('value'))
                return
            fail('UNSUPPORTED_FEATURE','JavaScript binding pattern')
        for param in fn.get('params',[]): collect_binding(param)
        while stack:
            obj,parent=stack.pop()
            if isinstance(obj,dict):
                kind=obj.get('type')
                if kind in ('ClassDeclaration','ClassExpression') and not obj.get('_moduleClassName'): fail('UNSUPPORTED_FEATURE','nested JavaScript class scope')
                if kind in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'):
                    if obj.get('async') or obj.get('generator'): fail('UNSUPPORTED_FEATURE','async JavaScript nested function')
                    if obj.get('id') is not None: collect_binding(obj['id'])
                    for param in obj.get('params',[]): collect_binding(param)
                if kind=='VariableDeclarator': collect_binding(obj.get('id'))
                if kind=='CatchClause': collect_binding(obj.get('param'))
                stack.extend((value,obj) for value in obj.values())
            elif isinstance(obj,list): stack.extend((value,parent) for value in obj)
        if locals_ & reserved: fail('UNSUPPORTED_FEATURE','JavaScript binding shadow')
        bindings={n:('function',(path,n)) for mod,n in functions if mod==path};bindings.update({n:('global',(path,n)) for n in module_globals[path]});bindings.update(aliases[path])
        replacements={}
        for local,(kind,target) in bindings.items():
            if kind=='function': replacements[local]=encoded[target]
            else:
                encoded_global='g_'+hashlib.sha256((path+'\0'+local).encode('utf-8')).hexdigest();binding=copy.copy(global_vars[target]);binding['mutable']=binding['mutable'] and target[0]==path
                global_bindings[encoded_global]=binding;replacements[local]=encoded_global
        def rewrite(obj,parent=None,slot=None):
            if isinstance(obj,dict):
                kind=obj.get('type')
                if kind=='ClassExpression' and obj.get('_moduleClassName'):
                    name=obj['_moduleClassName']
                    if name not in replacements: fail('UNRESOLVED_BINDING','JavaScript module class name')
                    obj['_classSelfName']=replacements[name]
                if kind=='MemberExpression' and obj.get('object',{}).get('type')=='Identifier' and obj['object'].get('name') in namespaces[path]:
                    namespace=obj['object']['name'];property_node=obj.get('property',{})
                    public=property_node.get('value') if obj.get('computed') and property_node.get('type')=='Literal' else property_node.get('name') if not obj.get('computed') and property_node.get('type')=='Identifier' else None
                    if not isinstance(public,str) or obj.get('optional'): fail('UNSUPPORTED_FEATURE','dynamic JavaScript namespace access')
                    if isinstance(parent,dict) and (parent.get('type') in ('AssignmentExpression','UpdateExpression') and slot in ('left','argument') or parent.get('type')=='UnaryExpression' and parent.get('operator')=='delete'): fail('UNSUPPORTED_FEATURE','JavaScript namespace mutation')
                    binding=exports[namespaces[path][namespace]].get(public)
                    if binding is None: fail('UNSUPPORTED_FEATURE','JavaScript namespace missing or ambiguous export')
                    binding_kind,target=binding
                    if binding_kind=='function': replacement=encoded[target]
                    elif binding_kind=='namespace': fail('UNSUPPORTED_FEATURE','nested JavaScript namespace object')
                    else:
                        replacement='g_'+hashlib.sha256((path+'\0'+namespace+'\0'+public).encode('utf-8')).hexdigest();value=copy.copy(global_vars[target]);value['mutable']=False;global_bindings[replacement]=value
                    obj.clear();obj.update({'type':'Identifier','name':replacement});return
                if kind=='Identifier' and obj.get('name') in namespaces[path]: fail('UNSUPPORTED_FEATURE','JavaScript namespace object escape')
                if kind=='Identifier' and obj.get('name') in replacements: obj['name']=replacements[obj['name']]
                elif kind=='MemberExpression' and not obj.get('computed'): rewrite(obj.get('object'),obj,'object')
                elif kind=='Property' and not obj.get('computed'): rewrite(obj.get('value'),obj,'value')
                else:
                    for name,value in list(obj.items()): rewrite(value,obj,name)
            elif isinstance(obj,list):
                for value in obj: rewrite(value,parent,slot)
        fn['id']['name']=encoded[key];rewrite(fn['body']);combined.append(fn)
    selected=encoded[entry[1]];main=all_signatures[selected]
    if not isinstance(main,dict) or set(main)!={'params','returns'}: fail('INVALID_FORMAT','JavaScript entry signature')
    if _collection:
        # Module lexical bindings have already been renamed; unbound names
        # resolve through the shared realm rather than fixed builtins.
        mentioned=set();pending=[combined]
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('type')=='Identifier' and item.get('name') in ('Object','Symbol','Reflect'): mentioned.add(item['name'])
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        for name in mentioned & {'Object','Symbol'}:
            global_bindings[name]={'kind':'dynamic','mutable':True,'scriptProperty':name,'scriptIntrinsic':True}
        if 'Reflect' in mentioned: global_bindings['Reflect']={'kind':'dynamic','mutable':True,'scriptProperty':'Reflect'}
        if date_profile=='dynamic-realm': global_bindings['Date']={'kind':'dynamic','mutable':True,'scriptProperty':'Date','scriptIntrinsic':True}
    sig={'params':main['params'],'returns':main['returns'],'helpers':{name:value for name,value in all_signatures.items() if name!=selected}};metadata={}
    graph_seed=hashlib.sha256(json.dumps({'tree':combined,'signatures':all_signatures,'globals':global_bindings},sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('utf-8')).digest() if _collection else None
    program=import_javascript('',signature=sig,entry_name=selected,program_id=program_id,node=executable,_tree={'body':combined,'sourceType':'module'},symbol_metadata=metadata,global_bindings=global_bindings,_identity_seed=graph_seed,numeric_coercion=numeric_coercion,date_profile=date_profile)
    program['entryName']=manifest['entryModule']+'::'+manifest['entry'];validate(program)
    if 'effectManifest' in manifest:
        from .effects_v02 import validate_effect_manifest
        validate_effect_manifest(program,manifest['effectManifest'])
    symbols={path+'::'+name:{'id':metadata[encoded[(path,name)]],'public':any(value==('function',(path,name)) and (path,exported) not in synthetic_exports for exported,value in exports[path].items()),'source':path} for path,name in sorted(functions)}
    return {'program':program,'imports':{p:sorted(v) for p,v in sorted(imports.items())},'symbols':symbols,'state':{'format':'0.1','globals':sorted(state,key=lambda x:x['name'])},'initializers':runtime_steps,'sourceManifestHash':hashlib.sha256(canonical(manifest)).hexdigest(),'status':'unverified'}


def import_javascript_graph_collection(manifest,sources,entries):
    from .multi_project_v02 import validate_collection, _revision
    if not isinstance(entries,list) or not 1<=len(entries)<=1000: fail('INVALID_FORMAT','JavaScript public entries')
    modules={};graph=None;state=None;runtime_steps=None
    if manifest.get('runtimeInitialization',False) and any(not isinstance(entry,dict) or entry.get('module')!=manifest.get('entryModule') for entry in entries): fail('UNSUPPORTED_FEATURE','JavaScript runtime initializers require root public entries')
    pending=list(entries);seen=set();index=0
    while index<len(pending):
        entry=pending[index];index+=1
        if not isinstance(entry,dict) or set(entry)!={'module','name'} or not isinstance(entry['module'],str) or not isinstance(entry['name'],str): fail('INVALID_FORMAT','JavaScript public entry')
        key=(entry['module'],entry['name'])
        if key in seen: continue
        seen.add(key)
        selected=copy.deepcopy(manifest);selected['entryModule']=entry['module'];selected['entry']=entry['name']
        if manifest.get('runtimeInitialization',False): selected['runtimeRoot']=manifest.get('runtimeRoot',manifest['entryModule'])
        result=import_javascript_graph(selected,sources,_collection=True)
        if runtime_steps is None: runtime_steps=result['initializers'];pending.extend(runtime_steps)
        elif runtime_steps!=result['initializers']: fail('CONFLICT','JavaScript runtime initialization changed')
        if graph is not None and (graph!=result['imports'] or state!=result['state']): fail('CONFLICT','JavaScript source graph changed')
        graph=result['imports'];state=result['state'];module=entry['module']
        record=modules.setdefault(module,{'name':module,'exports':[],'dependencies':[],'effects':[],'sourceImports':graph[module]})
        record['exports'].append({'name':entry['name'],'sourceManifestHash':result['sourceManifestHash'],'sourceManifest':selected,'symbols':result['symbols'],'program':result['program']})
    for record in modules.values(): record['exports'].sort(key=lambda x:x['name'])
    collection={'format':'0.1','revision':_revision(),'modules':[modules[k] for k in sorted(modules)],'state':state}
    if runtime_steps: collection['initializers']=runtime_steps
    return {'collection':validate_collection(collection,allow_initializers=True),'imports':graph,'status':'unverified'}
