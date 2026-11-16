"""Import conservative, statically bound Python str expressions into P 0.2."""
import ast
import copy
import hashlib
import re
import secrets
from .float_lower_v02 import bigint_to_f64, compare_bigint_f64, f64_to_bigint_finite
from .bitwise_lower_v02 import bigint_shift_constant, bigint_shift_dynamic, bit_not, bigint_bit_binary
from .codec import fail
from .schema_v02 import validate
from .lower_cfg_v02 import lower_cfg
from .numeric_lower_v02 import unsigned_i32_decimal, bigint_power
from .collection_lower_v02 import normalize_bound, normalize_reverse_bound, ordered_end, copy_range, delete_range, replace_range, stride_copy, stride_unicode, delete_stride, stride_count, stride_write, _choose

def import_python(source,*,program_id=None,entry_name=None,symbol_metadata=None,global_bindings=None,integer_profile="i32",float_profile=False,project_handles=False,nominal_namespace=None):
    if nominal_namespace is not None and (not isinstance(nominal_namespace,str) or not re.fullmatch(r'[0-9a-f]{64}',nominal_namespace)): fail('INVALID_FORMAT','Python nominal namespace')
    if type(project_handles) is not bool: fail('INVALID_FORMAT','Python project handles')
    if type(float_profile) is not bool: fail('INVALID_FORMAT','Python float profile')
    if integer_profile not in ('i32','bigint'): fail('INVALID_FORMAT','Python integer profile')
    if not isinstance(source,str): fail('INVALID_FORMAT','Python source')
    try:
        if len(source.encode('utf-8'))>1024*1024: fail('RESOURCE_LIMIT','source size')
        tree=ast.parse(source,mode='exec');compile(tree,'<source>','exec')
    except (SyntaxError,UnicodeError,ValueError,RecursionError): fail('INVALID_FORMAT','Python source')
    nodes=[n for n in tree.body if not (isinstance(n,ast.ImportFrom) and n.level==0 and n.module=='__future__' and [(x.name,x.asname) for x in n.names]==[('annotations',None)])]
    if not nodes or any(not isinstance(n,(ast.FunctionDef,ast.ClassDef)) for n in nodes): fail('UNSUPPORTED_FEATURE','Python functions and simple classes required')
    class_nodes=[n for n in nodes if isinstance(n,ast.ClassDef)];nodes=[n for n in nodes if isinstance(n,ast.FunctionDef)]
    if len(nodes)>1000: fail('RESOURCE_LIMIT','function count')
    entries=[n for n in nodes if (entry_name is None and not n.name.startswith('_')) or n.name==entry_name]
    if len(entries)!=1: fail('UNSUPPORTED_FEATURE','choose one public entry')
    if global_bindings is None: global_bindings={}
    if not isinstance(global_bindings,dict): fail('INVALID_FORMAT','Python globals')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    def nominal_id(kind,name):
        if nominal_namespace is None: return ident()
        value=hashlib.sha256((nominal_namespace+'\0'+kind+'\0'+name).encode('utf-8')).hexdigest()[:32]
        if value=='0'*32 or value in issued: fail('CONFLICT','Python nominal identity collision')
        issued.add(value);return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident()
    def annotation(node,*,allow_list=False):
        if allow_list and isinstance(node,ast.Subscript) and isinstance(node.value,ast.Name) and node.value.id=='dict':
            if 'dict' in global_bindings or any(isinstance(item,(ast.FunctionDef,ast.ClassDef)) and item.name=='dict' for item in tree.body): fail('UNRESOLVED_BINDING','Python dict annotation shadowing')
            if not isinstance(node.slice,ast.Tuple) or len(node.slice.elts)!=2 or not isinstance(node.slice.elts[0],ast.Name) or node.slice.elts[0].id!='str': fail('UNSUPPORTED_FEATURE','Python dictionary annotation')
            value_type=node.slice.elts[1]
            if isinstance(value_type,ast.Name) and value_type.id=='object':
                if 'object' in class_specs or 'object' in global_bindings or any(fn.name=='object' for fn in nodes): fail('UNRESOLVED_BINDING','Python object annotation shadowing')
                kind='dynamic'
            else: kind=annotation(value_type,allow_list=True)
            if kind not in ('bool','i32','bigint','f64','unicode','dynamic') and not kind.startswith(('list:','map:','object:')): fail('UNSUPPORTED_FEATURE','Python dictionary annotation')
            return 'map:'+kind
        if allow_list and isinstance(node,ast.Subscript) and isinstance(node.value,ast.Name) and node.value.id=='list':
            if 'list' in global_bindings or any(isinstance(item,(ast.FunctionDef,ast.ClassDef)) and item.name=='list' for item in tree.body): fail('UNRESOLVED_BINDING','Python list annotation shadowing')
            if isinstance(node.slice,ast.Name) and node.slice.id=='object':
                if 'object' in class_specs or 'object' in global_bindings or any(fn.name=='object' for fn in nodes): fail('UNRESOLVED_BINDING','Python object annotation shadowing')
                kind='dynamic'
            else: kind=annotation(node.slice)
            if kind not in ('bool','i32','bigint','f64','unicode','dynamic'): fail('UNSUPPORTED_FEATURE','Python list annotation')
            if kind not in list_specs: list_specs[kind]=nominal_id('list',kind)
            return 'list:'+kind
        name=node.id if isinstance(node,ast.Name) else node.value if isinstance(node,ast.Constant) and isinstance(node.value,str) else None
        if isinstance(name,str) and name in ('int','bool','str','float') and name in global_bindings: fail('UNRESOLVED_BINDING','Python annotation shadowing')
        if isinstance(name,str) and name in class_specs: return 'object:'+name
        if name=='float' and float_profile: return 'f64'
        if name not in ('str','int','bool'): fail('UNSUPPORTED_FEATURE','Python annotation')
        return {'str':'unicode','int':integer_profile,'bool':'bool'}[name]
    class_specs={};method_owners={};method_origins={};list_specs={}
    def descriptor(kind):
        if kind.startswith('map:'): return {'kind':'dict','element':descriptor(kind[4:]),'nullable':False}
        if kind.startswith('object:'): return {'kind':'ref','nominal':class_specs[kind[7:]]['id'],'nullable':False}
        if kind.startswith('list:'): return {'kind':'ref','nominal':list_specs[kind[5:]],'nullable':False}
        return {'kind':'unicode','nullable':False} if kind=='unicode' else {'kind':kind}
    exception_parents={'IndexError':'LookupError','KeyError':'LookupError','ZeroDivisionError':'ArithmeticError','OverflowError':'ArithmeticError','LookupError':'Exception','ArithmeticError':'Exception','ValueError':'Exception','TypeError':'Exception','AssertionError':'Exception','RuntimeError':'Exception','Exception':'BaseException','BaseException':None}
    exception_names=set(exception_parents)
    def catches(thrown,caught):
        while thrown is not None:
            if thrown==caught: return True
            thrown=exception_parents[thrown]
        return False
    custom_exceptions=set()
    for cls in class_nodes:
        if len(cls.bases)==1 and isinstance(cls.bases[0],ast.Name) and cls.bases[0].id in exception_names:
            if cls.name in exception_names or cls.name in class_specs or cls.keywords or cls.decorator_list or len(cls.body)!=1 or not isinstance(cls.body[0],ast.Pass): fail('UNSUPPORTED_FEATURE','Python exception class form')
            exception_parents[cls.name]=cls.bases[0].id;exception_names.add(cls.name);custom_exceptions.add(cls.name);continue
        if cls.name in class_specs or cls.name in ('len','str','int','bool','float','isinstance','super') or cls.keywords or cls.decorator_list: fail('UNSUPPORTED_FEATURE','Python class form')
        if cls.bases:
            if len(cls.bases)>32 or any(not isinstance(base,ast.Name) or base.id not in class_specs for base in cls.bases) or not cls.body or any(not isinstance(x,(ast.FunctionDef,ast.Pass)) for x in cls.body): fail('UNSUPPORTED_FEATURE','Python inheritance form')
            parents=[base.id for base in cls.bases]
            if len(set(parents))!=len(parents): fail('INVALID_PROGRAM','duplicate Python base')
            parent=class_specs[parents[0]]
            if any(class_specs[x]['params']!=parent['params'] or class_specs[x]['fields']!=parent['fields'] for x in parents): fail('UNSUPPORTED_FEATURE','Python inherited constructor layout')
            sequences=[list(class_specs[x]['mro']) for x in parents]+[list(parents)];mro=[cls.name]
            while any(sequences):
                sequences=[seq for seq in sequences if seq]
                candidate=next((seq[0] for seq in sequences if all(seq[0] not in other[1:] for other in sequences)),None)
                if candidate is None: fail('INVALID_PROGRAM','inconsistent Python method resolution order')
                mro.append(candidate)
                for seq in sequences:
                    if seq[0]==candidate: seq.pop(0)
            sources={}
            for method in cls.body:
                if isinstance(method,ast.Pass): continue
                if method.name.startswith('__') or method.name in sources or method.name in parent['fields'] or not method.args.args or method.args.args[0].arg!='self' or method.args.args[0].annotation is not None: fail('UNSUPPORTED_FEATURE','Python inherited method form')
                sources[method.name]=method
            class_specs[cls.name]={'id':nominal_id('class',cls.name),'params':parent['params'],'fields':parent['fields'],'own_methods':sources,'parents':parents,'mro':mro}
            continue
        if not cls.body or any(not isinstance(x,ast.FunctionDef) for x in cls.body): fail('UNSUPPORTED_FEATURE','Python class form')
        constructors=[x for x in cls.body if x.name=='__init__']
        if len(constructors)!=1: fail('UNSUPPORTED_FEATURE','Python constructor required')
        init=constructors[0];args=init.args
        if init.name!='__init__' or init.decorator_list or init.returns is not None or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg or args.defaults or args.kw_defaults or not args.args or args.args[0].arg!='self' or args.args[0].annotation is not None: fail('UNSUPPORTED_FEATURE','Python constructor form')
        params=args.args[1:];param_types={x.arg:annotation(x.annotation) for x in params}
        if len(param_types)!=len(params) or 'self' in param_types: fail('INVALID_PROGRAM','Python constructor parameters')
        fields={}
        for stmt in init.body:
            if not isinstance(stmt,ast.Assign) or len(stmt.targets)!=1 or not isinstance(stmt.targets[0],ast.Attribute) or not isinstance(stmt.targets[0].value,ast.Name) or stmt.targets[0].value.id!='self' or not isinstance(stmt.value,ast.Name) or stmt.value.id not in param_types or stmt.targets[0].attr.startswith('__') or stmt.targets[0].attr in fields: fail('UNSUPPORTED_FEATURE','Python constructor field')
            fields[stmt.targets[0].attr]=(stmt.value.id,param_types[stmt.value.id])
        if not fields: fail('UNSUPPORTED_FEATURE','Python constructor fields')
        methods={}
        for method in cls.body:
            if method is init: continue
            if method.name.startswith('__') or method.name in methods or method.name in fields or not method.args.args or method.args.args[0].arg!='self' or method.args.args[0].annotation is not None: fail('UNSUPPORTED_FEATURE','Python method form')
            methods[method.name]=method
        class_specs[cls.name]={'id':nominal_id('class',cls.name),'params':[(x.arg,param_types[x.arg]) for x in params],'fields':fields,'own_methods':methods,'parents':[],'mro':[cls.name]}
    for owner,spec in class_specs.items():
        spec['methods']={};spec['method_impls']={}
        for origin in spec['mro']:
            for name,method in class_specs[origin]['own_methods'].items():
                generated='_p_method_'+ident();spec['methods'].setdefault(name,generated);spec['method_impls'][(origin,name)]=generated;method_owners[generated]=owner;method_origins[generated]=origin;fn=copy.deepcopy(method);fn.name=generated;nodes.append(fn)
    if (exception_names | set(class_specs)).intersection(global_bindings) or exception_names.intersection(class_specs): fail('UNSUPPORTED_FEATURE','Python exception name shadowing')
    signatures={};names=set()
    for fn in nodes:
        a=fn.args
        if fn.name in names or fn.name in exception_names or fn.name in class_specs or fn.name in ('len','str','int','bool','float','isinstance','super') or fn.decorator_list or getattr(fn,'type_params',[]) or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg or a.defaults or a.kw_defaults or len(a.args)>64 or not fn.body: fail('UNSUPPORTED_FEATURE','Python function form')
        if any(arg.arg in exception_names or arg.arg in class_specs or arg.arg in ('len','str','int','bool','float','isinstance','super') for arg in a.args): fail('UNSUPPORTED_FEATURE','Python exception name shadowing')
        names.add(fn.name);params=[('object:'+method_owners[fn.name]) if i==0 and fn.name in method_owners else annotation(x.annotation,allow_list=True) for i,x in enumerate(a.args)];signatures[fn.name]=(ident(),params,annotation(fn.returns,allow_list=True))
    def subtype(child,parent):
        return parent in class_specs[child]['mro']
    def compatible_type(actual,expected):
        return actual==expected or actual.startswith('object:') and expected.startswith('object:') and subtype(actual[7:],expected[7:])
    upcast_wrappers={};wrapper_definitions=[]
    def coerce_reference(value,actual,expected,region):
        if actual==expected: return value
        if not compatible_type(actual,expected): fail('INVALID_PROGRAM','Python reference conversion')
        key=(actual,expected)
        if key not in upcast_wrappers:
            function=ident();parameter=ident();upcast_wrappers[key]=function
            wrapper_definitions.append({'op':'function','id':function,'params':[{'id':parameter,'type':descriptor(actual)}],'returns':descriptor(expected),'body':[{'op':'return','value':parameter}]})
        result=ident();region.append({'op':'call','id':result,'callee':upcast_wrappers[key],'args':[value]});return result
    def exception_payload(name,ancestors,message):
        text=ident();error=ident()
        return [{'op':'unicode','id':text,'points':[ord(c) for c in message]},{'op':'exceptionNew','id':error,'name':'python.'+name,'ancestors':['python.'+x for x in ancestors],'message':text},{'op':'throwValue','value':error}]
    def index_error(message): return exception_payload('IndexError',['LookupError','Exception','BaseException'],message)
    def list_index_value(value,kind,region,message='list index out of range'):
        if kind=='bigint':
            for lower,upper,text in [(-(1<<63),1<<63,"cannot fit 'int' into an index-sized integer"), (-(1<<31),1<<31,message)]:
                lo=ident();hi=ident();test_lo=ident();test_hi=ident()
                region.extend([{'op':'const','id':lo,'type':{'kind':'bigint'},'value':str(lower)},{'op':'const','id':hi,'type':{'kind':'bigint'},'value':str(upper)},{'op':'lt','id':test_lo,'left':value,'right':lo},{'op':'lt','id':test_hi,'left':value,'right':hi},{'op':'if','condition':test_lo,'then':index_error(text),'else':[]}])
                outside=ident();region.extend([{'op':'not','id':outside,'value':test_hi},{'op':'if','condition':outside,'then':index_error(text),'else':[]}])
            result=ident();region.append({'op':'bigintToIndex','id':result,'value':value});return result
        if kind=='bool':
            entry=ident();yes=ident();no=ident();one=ident();zero=ident();result=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':value,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}],'term':{'kind':'yield','value':one}},{'id':no,'params':[],'body':[{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'}],'term':{'kind':'yield','value':zero}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks});return result
        if kind!='i32': fail('UNSUPPORTED_FEATURE','Python list index type')
        return value
    def bool_as_integer(value,kind,region):
        result=list_index_value(value,'bool',region)
        if kind=='bigint':
            converted=ident();region.append({'op':'i32ToBigint','id':converted,'value':result});return converted
        return result
    def exact_float(value,kind,region):
        if kind=='f64': return value
        if kind=='bigint': return bigint_to_f64(region,ident,value,overflow_body=exception_payload('OverflowError',['ArithmeticError','Exception','BaseException'],'int too large to convert to float'))
        if kind=='bool': value=bool_as_integer(value,'i32',region);kind='i32'
        if kind!='i32': fail('UNSUPPORTED_FEATURE','Python exact float conversion')
        converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});return converted
    def slice_range(node,obj,region,scope,depth):
        if literal_step(node)!=1: fail('UNSUPPORTED_FEATURE','Python slice step')
        operands=[]
        for part in (node.lower,node.upper):
            if part is None or isinstance(part,ast.Constant) and part.value is None: operands.append(None);continue
            value,kind=expr(part,region,scope,depth+1)
            if kind=='bool': value=bool_as_integer(value,'i32',region);kind='i32'
            if kind not in ('i32','bigint'): fail('UNSUPPORTED_FEATURE','Python slice bound type')
            operands.append((value,kind))
        length=ident();array=ident();zero=ident();region.extend([{'op':'load','id':length,'object':obj,'field':'length'},{'op':'load','id':array,'object':obj,'field':'data'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'}])
        start=zero if operands[0] is None else normalize_bound(region,ident,*operands[0],length)
        end=length if operands[1] is None else normalize_bound(region,ident,*operands[1],length)
        end=ordered_end(region,ident,start,end)
        return array,length,start,end
    def literal_step(node):
        step=node.step
        if step is None or isinstance(step,ast.Constant) and step.value is None: return 1
        try: stride=ast.literal_eval(step)
        except (ValueError,TypeError,SyntaxError,MemoryError,RecursionError): return None
        if type(stride) is not int or stride==0: return None
        return max(-1000001,min(1000001,stride))
    def dynamic_strided_range(node,obj,kind,region,scope,depth):
        operands=[]
        for part in (node.lower,node.upper):
            if part is None or isinstance(part,ast.Constant) and part.value is None: operands.append(None);continue
            bound,bt=expr(part,region,scope,depth+1)
            if bt=='bool': bound=bool_as_integer(bound,'i32',region);bt='i32'
            if bt not in ('i32','bigint'): fail('UNSUPPORTED_FEATURE','Python slice bound type')
            operands.append((bound,bt))
        step,st=expr(node.step,region,scope,depth+1)
        if st=='bool': step=bool_as_integer(step,'i32',region);st='i32'
        if st not in ('i32','bigint'): fail('UNSUPPORTED_FEATURE','Python slice step type')
        zero=ident();low=ident();high=ident();is_zero=ident();below=ident();above=ident();region.extend([{'op':'const','id':zero,'type':{'kind':st},'value':'0'},{'op':'const','id':low,'type':{'kind':st},'value':'-1000001'},{'op':'const','id':high,'type':{'kind':st},'value':'1000001'},{'op':'eq','id':is_zero,'left':step,'right':zero},{'op':'if','condition':is_zero,'then':exception_payload('ValueError',['Exception','BaseException'],'slice step cannot be zero'),'else':[]},{'op':'lt','id':below,'left':step,'right':low}]);step=_choose(region,ident,below,low,step,st)
        region.append({'op':'lt','id':above,'left':high,'right':step});step=_choose(region,ident,above,high,step,st)
        if st=='bigint': converted=ident();region.append({'op':'bigintToIndex','id':converted,'value':step});step=converted
        izero=ident();minus=ident();positive=ident();length=ident();last=ident();region.extend([{'op':'const','id':izero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':minus,'type':{'kind':'i32'},'value':'-1'},{'op':'lt','id':positive,'left':izero,'right':step}])
        if kind=='unicode': array=obj;region.append({'op':'unicodeLength','id':length,'text':obj})
        else: array=ident();region.extend([{'op':'load','id':length,'object':obj,'field':'length'},{'op':'load','id':array,'object':obj,'field':'data'}])
        region.append({'op':'add','id':last,'left':length,'right':minus})
        def choose_bound(operand,forward_default,reverse_default):
            forward=[];reverse=[]
            if operand is None: f=forward_default;r=reverse_default
            else: f=normalize_bound(forward,ident,*operand,length);r=normalize_reverse_bound(reverse,ident,*operand,length)
            return _choose(region,ident,positive,f,r,'i32',yes_body=forward,no_body=reverse)
        start=choose_bound(operands[0],izero,last);end=choose_bound(operands[1],length,minus)
        return array,length,start,end,(step,positive)
    def strided_range(node,obj,kind,stride,region,scope,depth):
        operands=[]
        for part in (node.lower,node.upper):
            if part is None or isinstance(part,ast.Constant) and part.value is None: operands.append(None);continue
            bound,bt=expr(part,region,scope,depth+1)
            if bt=='bool': bound=bool_as_integer(bound,'i32',region);bt='i32'
            if bt not in ('i32','bigint'): fail('UNSUPPORTED_FEATURE','Python slice bound type')
            operands.append((bound,bt))
        length=ident();zero=ident()
        if kind=='unicode': array=obj;region.append({'op':'unicodeLength','id':length,'text':obj})
        else: array=ident();region.extend([{'op':'load','id':length,'object':obj,'field':'length'},{'op':'load','id':array,'object':obj,'field':'data'}])
        region.append({'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'})
        if stride>0:
            start=zero if operands[0] is None else normalize_bound(region,ident,*operands[0],length)
            end=length if operands[1] is None else normalize_bound(region,ident,*operands[1],length)
        else:
            minus_one=ident();last=ident();region.extend([{'op':'const','id':minus_one,'type':{'kind':'i32'},'value':'-1'},{'op':'add','id':last,'left':length,'right':minus_one}])
            start=last if operands[0] is None else normalize_reverse_bound(region,ident,*operands[0],length)
            end=minus_one if operands[1] is None else normalize_reverse_bound(region,ident,*operands[1],length)
        return array,length,start,end
    def list_index(obj,index,region,message='list index out of range'):
        array=ident();region.append({'op':'load','id':array,'object':obj,'field':'data'})
        zero=ident();region.append({'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'})
        length=ident();region.append({'op':'load','id':length,'object':obj,'field':'length'})
        neg=ident();region.append({'op':'lt','id':neg,'left':index,'right':zero})
        entry=ident();yes=ident();no=ident();normalized=ident();adjusted=ident()
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':neg,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'add','id':adjusted,'left':index,'right':length}],'term':{'kind':'yield','value':adjusted}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':index}}];blocks.sort(key=lambda x:x['id'])
        region.append({'op':'cfg','id':normalized,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks})
        low=ident();region.append({'op':'lt','id':low,'left':normalized,'right':zero})
        region.append({'op':'if','condition':low,'then':index_error(message),'else':[]})
        valid=ident();region.append({'op':'lt','id':valid,'left':normalized,'right':length})
        invalid=ident();region.append({'op':'not','id':invalid,'value':valid})
        region.append({'op':'if','condition':invalid,'then':index_error(message),'else':[]})
        return array,normalized
    def truthy(value,kind,region):
        if kind=='bool': return value
        if kind=='unicode':
            length=ident();region.append({'op':'unicodeLength','id':length,'text':value});value=length;kind='i32'
        elif kind.startswith('list:'):
            length=ident();region.append({'op':'load','id':length,'object':value,'field':'length'});value=length;kind='i32'
        elif kind.startswith('map:'):
            length=ident();region.append({'op':'dictLength','id':length,'dict':value});value=length;kind='i32'
        if kind in ('i32','bigint'):
            zero=ident();equal=ident();result=ident();region.extend([{'op':'const','id':zero,'type':{'kind':kind},'value':'0'},{'op':'eq','id':equal,'left':value,'right':zero},{'op':'not','id':result,'value':equal}]);return result
        if kind=='f64':
            zero=ident();equal=ident();result=ident();region.extend([{'op':'f64','id':zero,'bits':'0000000000000000'},{'op':'f64Eq','id':equal,'left':value,'right':zero},{'op':'not','id':result,'value':equal}]);return result
        fail('UNSUPPORTED_FEATURE','Python truthiness')
    def expr(node,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','expression depth')
        if isinstance(node,ast.Name) and node.id in scope: return scope[node.id]
        if isinstance(node,ast.Name) and node.id in global_bindings:
            binding=global_bindings[node.id];result=ident();region.append({'op':'globalLoad','id':result,'name':binding['name'],'type':descriptor(binding['kind'])});return result,binding['kind']
        if isinstance(node,ast.Attribute):
            obj,kind=expr(node.value,region,scope,depth+1)
            if not kind.startswith('object:') or node.attr not in class_specs[kind[7:]]['fields']: fail('UNSUPPORTED_FEATURE','Python object field')
            field=class_specs[kind[7:]]['fields'][node.attr];result=ident();region.append({'op':'load','id':result,'object':obj,'field':node.attr});return result,field[1]
        if isinstance(node,ast.Dict):
            if not node.keys or len(node.keys)>1000 or any(k is None for k in node.keys): fail('UNSUPPORTED_FEATURE','Python dictionary literal')
            pairs=[]
            for key,value in zip(node.keys,node.values):
                k,kt=expr(key,region,scope,depth+1);v,vt=expr(value,region,scope,depth+1)
                if kt!='unicode': fail('UNSUPPORTED_FEATURE','Python dictionary key type')
                pairs.append((k,v,vt))
            kind=pairs[0][2]
            if kind not in ('bool','i32','bigint','f64','unicode') and not kind.startswith(('list:','map:','object:')): fail('UNSUPPORTED_FEATURE','Python dictionary value type')
            heterogeneous=any(t!=kind for _,_,t in pairs)
            if heterogeneous:
                boxed=[]
                for k,v,t in pairs:
                    if t=='dynamic': boxed.append((k,v,t));continue
                    item=ident();region.append({'op':'dynamicBox','id':item,'value':v});boxed.append((k,item,'dynamic'))
                pairs=boxed;kind='dynamic'
            result=ident();region.append({'op':'dictNew','id':result,'element':descriptor(kind)})
            for k,v,_ in pairs: region.append({'op':'dictSet','dict':result,'key':k,'value':v})
            return result,'map:'+kind
        if isinstance(node,ast.List):
            if not node.elts or len(node.elts)>1000000: fail('UNSUPPORTED_FEATURE','Python list literal size')
            values=[expr(x,region,scope,depth+1) for x in node.elts];kind=values[0][1]
            if any(t not in ('bool','i32','bigint','f64','unicode') for _,t in values): fail('UNSUPPORTED_FEATURE','Python list value type')
            heterogeneous=any(t!=kind for _,t in values)
            if heterogeneous or kind=='unicode':
                boxed=[]
                for value,t in values:
                    box=ident();region.append({'op':'dynamicBox','id':box,'value':value});boxed.append((box,'dynamic'))
                values=boxed
                if heterogeneous: kind='dynamic'
            length=ident();region.append({'op':'const','id':length,'type':{'kind':'i32'},'value':str(len(values))})
            array=ident();region.append({'op':'arrayNew','id':array,'element':descriptor('dynamic' if kind=='unicode' else kind),'length':length})
            for i,(value,_) in enumerate(values):
                index=ident();region.append({'op':'const','id':index,'type':{'kind':'i32'},'value':str(i)});region.append({'op':'arrayStore','array':array,'index':index,'value':value})
            if kind not in list_specs: list_specs[kind]=nominal_id('list',kind)
            cid=list_specs[kind];obj=ident();region.append({'op':'alloc','id':obj,'class':cid,'fields':{'data':array,'length':length}})
            return obj,'list:'+kind
        if isinstance(node,ast.Constant):
            value=node.value;vid=ident()
            if type(value) is float and float_profile:
                from .values_v02 import Float64
                region.append({'op':'f64','id':vid,'bits':format(Float64.from_float(value).bits,'016x')});return vid,'f64'
            if isinstance(value,str): region.append({'op':'unicode','id':vid,'points':[ord(c) for c in value]});return vid,'unicode'
            if type(value) is bool: region.append({'op':'const','id':vid,'type':{'kind':'bool'},'value':value});return vid,'bool'
            if type(value) is int and integer_profile=='bigint':
                from .values_v02 import bounded_bigint
                bounded_bigint(value);region.append({'op':'const','id':vid,'type':{'kind':'bigint'},'value':str(value)});return vid,'bigint'
            if type(value) is int and -(1<<31)<=value<(1<<31): region.append({'op':'const','id':vid,'type':{'kind':'i32'},'value':str(value)});return vid,'i32'
            fail('UNSUPPORTED_FEATURE','Python literal')
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub) and isinstance(node.operand,ast.Constant) and type(node.operand.value) is int: return expr(ast.Constant(value=-node.operand.value),region,scope,depth+1)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            value,t=expr(node.operand,region,scope,depth+1)
            if integer_profile=='bigint' and t=='bool': value=bool_as_integer(value,'bigint',region);t='bigint'
            if t=='bigint':
                if isinstance(node.op,ast.UAdd): return value,t
                zero=ident();result=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'sub','id':result,'left':zero,'right':value}]);return result,t
            if t=='f64' and float_profile:
                if isinstance(node.op,ast.UAdd): return value,t
                result=ident();region.append({'op':'f64Neg','id':result,'value':value});return result,t
            fail('UNSUPPORTED_FEATURE','Python unary numeric operand')
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.Invert):
            if integer_profile!='bigint': fail('UNSUPPORTED_FEATURE','Python arbitrary integer complement')
            value,kind=expr(node.operand,region,scope,depth+1)
            if kind=='bool': value=bool_as_integer(value,'bigint',region);kind='bigint'
            if kind!='bigint': fail('UNSUPPORTED_FEATURE','Python complement operand')
            return bit_not(region,ident,value,kind),kind
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.Not):
            value,t=expr(node.operand,region,scope,depth+1)
            value=truthy(value,t,region)
            result=ident();region.append({'op':'not','id':result,'value':value});return result,'bool'
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Call) and isinstance(node.func.value.func,ast.Name) and node.func.value.func.id=='super':
            if node.keywords or node.func.value.args or node.func.value.keywords or fn.name not in method_owners: fail('UNSUPPORTED_FEATURE','Python super form')
            owner=method_owners[fn.name];origin=method_origins[fn.name];spec=class_specs[owner];tail=spec['mro'][spec['mro'].index(origin)+1:]
            target=next((spec['method_impls'][(base,node.func.attr)] for base in tail if (base,node.func.attr) in spec['method_impls']),None)
            if target is None or 'self' not in scope: fail('UNRESOLVED_BINDING','Python super method')
            callee,expected,returns=signatures[target];args=[expr(ast.Name(id='self',ctx=ast.Load()),region,scope,depth+1)]+[expr(x,region,scope,depth+1) for x in node.args]
            if len(args)!=len(expected) or any(not compatible_type(t,e) for (_,t),e in zip(args,expected)): fail('INVALID_PROGRAM','Python super signature')
            result=ident();region.append({'op':'call','id':result,'callee':callee,'args':[x for x,_ in args]});return result,returns
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and not node.keywords:
            obj,kind=expr(node.func.value,region,scope,depth+1)
            if kind.startswith('map:') and node.func.attr in ('get','setdefault','pop'):
                if len(node.args)!=2: fail('UNSUPPORTED_FEATURE','Python dictionary default arguments')
                key,kt=expr(node.args[0],region,scope,depth+1);default,dt=expr(node.args[1],region,scope,depth+1);element=kind[4:]
                if kt!='unicode': fail('UNSUPPORTED_FEATURE','Python dictionary key type')
                if element=='dynamic' and dt!='dynamic':
                    boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':default});default=boxed;dt='dynamic'
                if not compatible_type(dt,element): fail('UNSUPPORTED_FEATURE','Python dictionary default type')
                if dt!=element: default=coerce_reference(default,dt,element,region)
                exists=ident();entry=ident();yes=ident();no=ident();present=ident();result=ident();missing_body=[]
                if node.func.attr=='setdefault': missing_body.append({'op':'dictSet','dict':obj,'key':key,'value':default})
                present_body=[{'op':'dictGet','id':present,'dict':obj,'key':key}]
                if node.func.attr=='pop': present_body.append({'op':'dictDelete','dict':obj,'key':key})
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':exists,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':present_body,'term':{'kind':'yield','value':present}},{'id':no,'params':[],'body':missing_body,'term':{'kind':'yield','value':default}}];blocks.sort(key=lambda x:x['id']);region.extend([{'op':'dictContains','id':exists,'dict':obj,'key':key},{'op':'cfg','id':result,'type':descriptor(element),'entry':entry,'args':[],'blocks':blocks}]);return result,element
            if kind.startswith('list:') and node.func.attr=='pop':
                if len(node.args)>1: fail('UNSUPPORTED_FEATURE','Python list pop arguments')
                requested=None;requested_type=None
                if node.args:
                    requested,requested_type=expr(node.args[0],region,scope,depth+1)
                    if requested_type=='bigint':
                        lo=ident();hi=ident();below=ident();inside=ident();above=ident();overflow=exception_payload('OverflowError',['ArithmeticError','Exception','BaseException'],'Python int too large to convert to C ssize_t')
                        region.extend([{'op':'const','id':lo,'type':{'kind':'bigint'},'value':str(-(1<<63))},{'op':'const','id':hi,'type':{'kind':'bigint'},'value':str(1<<63)},{'op':'lt','id':below,'left':requested,'right':lo},{'op':'lt','id':inside,'left':requested,'right':hi},{'op':'not','id':above,'value':inside},{'op':'if','condition':below,'then':overflow,'else':[]},{'op':'if','condition':above,'then':exception_payload('OverflowError',['ArithmeticError','Exception','BaseException'],'Python int too large to convert to C ssize_t'),'else':[]}])
                    elif requested_type not in ('bool','i32'): fail('UNSUPPORTED_FEATURE','Python list pop index type')
                element=kind[5:];length=ident();zero=ident();empty=ident();one=ident();last=ident();value=ident()
                region.extend([{'op':'load','id':length,'object':obj,'field':'length'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'eq','id':empty,'left':length,'right':zero},{'op':'if','condition':empty,'then':index_error('pop from empty list'),'else':[]},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'sub','id':last,'left':length,'right':one}])
                if requested is None:
                    index=last;array=ident();region.append({'op':'load','id':array,'object':obj,'field':'data'})
                else:
                    requested=list_index_value(requested,requested_type,region,'pop index out of range');array,index=list_index(obj,requested,region,'pop index out of range')
                region.append({'op':'arrayLoad','id':value,'array':array,'index':index})
                if requested is not None:
                    cursor=ident();final=ident();test=ident();next_cursor=ident();next_value=ident();region.append({'op':'loop','state':[{'id':cursor,'initial':index,'result':final}],'condition':[{'op':'lt','id':test,'left':cursor,'right':last}],'test':test,'body':[{'op':'add','id':next_cursor,'left':cursor,'right':one},{'op':'arrayLoad','id':next_value,'array':array,'index':next_cursor},{'op':'arrayStore','array':array,'index':cursor,'value':next_value}],'next':[next_cursor]})
                region.extend([{'op':'arrayPop','array':array},{'op':'store','object':obj,'field':'length','value':last}])
                if element=='unicode':
                    unboxed=ident();region.append({'op':'dynamicUnbox','id':unboxed,'value':value,'type':descriptor('unicode')});value=unboxed
                return value,element
            if kind.startswith('list:') and node.func.attr=='copy':
                if node.args: fail('UNSUPPORTED_FEATURE','Python list copy arguments')
                element=kind[5:];stored='dynamic' if element=='unicode' else element
                if stored not in ('bool','i32','bigint','f64','dynamic'): fail('UNSUPPORTED_FEATURE','Python list copy element')
                length=ident();source=ident();array=ident();zero=ident();one=ident();index=ident();final_index=ident();test=ident();value=ident();next_index=ident();result=ident()
                region.extend([{'op':'load','id':length,'object':obj,'field':'length'},{'op':'load','id':source,'object':obj,'field':'data'},{'op':'arrayNew','id':array,'element':descriptor(stored),'length':length},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':index,'initial':zero,'result':final_index}],'condition':[{'op':'lt','id':test,'left':index,'right':length}],'test':test,'body':[{'op':'arrayLoad','id':value,'array':source,'index':index},{'op':'arrayStore','array':array,'index':index,'value':value},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]},{'op':'alloc','id':result,'class':list_specs[element],'fields':{'data':array,'length':length}}])
                return result,kind
            if kind.startswith('map:') and node.func.attr=='copy':
                if node.args: fail('UNSUPPORTED_FEATURE','Python dictionary copy arguments')
                element=kind[4:];length=ident();result=ident();zero=ident();one=ident();index=ident();final_index=ident();test=ident();key=ident();value=ident();next_index=ident()
                region.extend([{'op':'dictLength','id':length,'dict':obj},{'op':'dictNew','id':result,'element':descriptor(element)},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':index,'initial':zero,'result':final_index}],'condition':[{'op':'lt','id':test,'left':index,'right':length}],'test':test,'body':[{'op':'dictKeyAt','id':key,'dict':obj,'index':index},{'op':'dictGet','id':value,'dict':obj,'key':key},{'op':'dictSet','dict':result,'key':key,'value':value},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]}])
                return result,kind
            if not kind.startswith('object:') or node.func.attr not in class_specs[kind[7:]]['methods']: fail('UNSUPPORTED_FEATURE','Python method binding')
            base=kind[7:];callee,expected,returns=signatures[class_specs[base]['methods'][node.func.attr]];args=[(obj,kind)]+[expr(x,region,scope,depth+1) for x in node.args]
            if len(args)!=len(expected) or any(not compatible_type(t,e) for (_,t),e in zip(args,expected)): fail('INVALID_PROGRAM','Python method signature')
            descendants=[name for name in class_specs if subtype(name,base)]
            result=ident()
            if len(descendants)>1:
                candidates={}
                for name in descendants:
                    spec=class_specs[name];method=spec['methods'].get(node.func.attr)
                    if method is None: fail('UNSUPPORTED_FEATURE','Python virtual method binding')
                    target,types,ret=signatures[method]
                    if ret!=returns or types[1:]!=expected[1:]: fail('UNSUPPORTED_FEATURE','Python override signature')
                    candidates[spec['id']]=target
                region.append({'op':'virtualCall','id':result,'receiver':obj,'candidates':candidates,'args':[x for x,_ in args[1:]]})
            else: region.append({'op':'call','id':result,'callee':callee,'args':[x for x,_ in args]})
            return result,returns
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
            name=node.func.id
            if name in scope or name in global_bindings: fail('UNRESOLVED_BINDING','binding shadows call target')
            if name in ('list','dict') and len(node.args)==1 and name not in signatures and name not in class_specs and not any(isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) and n.id==name for n in ast.walk(fn)):
                value,kind=expr(node.args[0],region,scope,depth+1)
                if not kind.startswith('list:' if name=='list' else 'map:'): fail('UNSUPPORTED_FEATURE','Python container conversion operand')
                temporary='__p_copy_'+ident()
                if temporary in scope or temporary in global_bindings or temporary in signatures: fail('CONFLICT','Python list temporary')
                copied_scope=dict(scope);copied_scope[temporary]=(value,kind)
                return expr(ast.Call(func=ast.Attribute(value=ast.Name(id=temporary,ctx=ast.Load()),attr='copy',ctx=ast.Load()),args=[],keywords=[]),region,copied_scope,depth+1)
            if name=='bool' and len(node.args)<=1:
                if not node.args:
                    result=ident();region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':False});return result,'bool'
                value,kind=expr(node.args[0],region,scope,depth+1);return truthy(value,kind,region),'bool'
            if name=='float' and float_profile and len(node.args)<=1:
                if not node.args:
                    result=ident();region.append({'op':'f64','id':result,'bits':'0000000000000000'});return result,'f64'
                value,kind=expr(node.args[0],region,scope,depth+1);return exact_float(value,kind,region),'f64'
            if name=='int' and len(node.args)<=1:
                if not node.args:
                    result=ident();region.append({'op':'const','id':result,'type':{'kind':integer_profile},'value':'0'});return result,integer_profile
                value,kind=expr(node.args[0],region,scope,depth+1)
                if kind=='bool': return bool_as_integer(value,integer_profile,region),integer_profile
                if kind==integer_profile: return value,kind
                if kind=='f64' and integer_profile=='bigint':
                    same=ident();nan=ident();inf=ident();neg_inf=ident();positive=ident();negative=ident();region.extend([{'op':'f64Eq','id':same,'left':value,'right':value},{'op':'not','id':nan,'value':same},{'op':'if','condition':nan,'then':exception_payload('ValueError',['Exception','BaseException'],'cannot convert float NaN to integer'),'else':[]},{'op':'f64','id':inf,'bits':'7ff0000000000000'},{'op':'f64','id':neg_inf,'bits':'fff0000000000000'},{'op':'f64Eq','id':positive,'left':value,'right':inf},{'op':'f64Eq','id':negative,'left':value,'right':neg_inf},{'op':'if','condition':positive,'then':exception_payload('OverflowError',['ArithmeticError','Exception','BaseException'],'cannot convert float infinity to integer'),'else':[]},{'op':'if','condition':negative,'then':exception_payload('OverflowError',['ArithmeticError','Exception','BaseException'],'cannot convert float infinity to integer'),'else':[]}])
                    result,_,_=f64_to_bigint_finite(region,ident,value);return result,'bigint'
                fail('UNSUPPORTED_FEATURE','Python int conversion')
            if name=='str' and not node.args:
                result=ident();region.append({'op':'unicode','id':result,'points':[]});return result,'unicode'
            if name in custom_exceptions:
                if len(node.args)>1: fail('UNSUPPORTED_FEATURE','Python exception arguments')
                if node.args:
                    message,mt=expr(node.args[0],region,scope,depth+1)
                    if mt!='unicode': fail('UNSUPPORTED_FEATURE','Python exception message')
                else: message=ident();region.append({'op':'unicode','id':message,'points':[]})
                ancestors=[];parent=exception_parents[name]
                while parent is not None: ancestors.append('python.'+parent);parent=exception_parents[parent]
                result=ident();region.append({'op':'exceptionNew','id':result,'name':'python.'+name,'ancestors':ancestors,'message':message});return result,'exception'
            if name=='str' and len(node.args)==1:
                value,kind=expr(node.args[0],region,scope,depth+1)
                if kind=='unicode': return value,kind
                if kind=='bool':
                    entry=ident();yes=ident();no=ident();truth=ident();false=ident();result=ident()
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':value,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'unicode','id':truth,'points':[84,114,117,101]}],'term':{'kind':'yield','value':truth}},{'id':no,'params':[],'body':[{'op':'unicode','id':false,'points':[70,97,108,115,101]}],'term':{'kind':'yield','value':false}}];blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':descriptor('unicode'),'entry':entry,'args':[],'blocks':blocks});return result,'unicode'
                if kind!='exception': fail('UNSUPPORTED_FEATURE','Python str conversion')
                result=ident();region.append({'op':'exceptionMessage','id':result,'value':value});return result,'unicode'
            if name in class_specs:
                spec=class_specs[name];args=[expr(x,region,scope,depth+1) for x in node.args]
                if [t for _,t in args]!=[t for _,t in spec['params']]: fail('INVALID_PROGRAM','Python constructor signature')
                values=dict(zip([n for n,_ in spec['params']],[v for v,_ in args]));result=ident();region.append({'op':'alloc','id':result,'class':spec['id'],'fields':{field:values[param] for field,(param,_) in sorted(spec['fields'].items())}});return result,'object:'+name
            if name=='isinstance' and len(node.args)==2 and isinstance(node.args[1],ast.Name):
                value,kind=expr(node.args[0],region,scope,depth+1);target_name=node.args[1].id
                if target_name in global_bindings: fail('UNRESOLVED_BINDING','Python isinstance target shadowing')
                target={'str':'unicode','bool':'bool','int':integer_profile,**({'float':'f64'} if float_profile else {})}.get(target_name)
                if target_name=='object':
                    if 'object' in class_specs or 'object' in signatures: fail('UNRESOLVED_BINDING','Python object shadowing')
                    result=ident();region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':True});return result,'bool'
                if kind=='exception' and target_name in exception_names:
                    result=ident();region.append({'op':'exceptionIs','id':result,'value':value,'name':'python.'+node.args[1].id});return result,'bool'
                if target_name in class_specs: target='object:'+target_name
                if target is None: fail('UNSUPPORTED_FEATURE','Python isinstance target')
                if kind!='dynamic':
                    if kind.startswith('object:') and target.startswith('object:'):
                        boxed=ident();result=ident();region.extend([{'op':'dynamicBox','id':boxed,'value':value},{'op':'dynamicRefIs','id':result,'value':boxed,'type':descriptor(target)}]);return result,'bool'
                    result=ident();matches=(kind==target or kind=='bool' and target==integer_profile)
                    region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':matches});return result,'bool'
                result=ident();region.append({'op':'dynamicRefIs' if target.startswith('object:') else 'dynamicIs','id':result,'value':value,'type':descriptor(target)})
                if node.args[1].id=='int':
                    bool_test=ident();region.append({'op':'dynamicIs','id':bool_test,'value':value,'type':descriptor('bool')})
                    entry=ident();yes=ident();no=ident();merged=ident();truth=ident()
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':result,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'const','id':truth,'type':{'kind':'bool'},'value':True}],'term':{'kind':'yield','value':truth}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':bool_test}}];blocks.sort(key=lambda x:x['id']);region.append({'op':'cfg','id':merged,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});result=merged
                return result,'bool'
            if name=='len' and len(node.args)==1:
                value,kind=expr(node.args[0],region,scope,depth+1)
                if kind!='unicode' and not kind.startswith(('list:','map:')): fail('UNSUPPORTED_FEATURE','len operand')
                result=ident()
                if kind.startswith('map:'): region.append({'op':'dictLength','id':result,'dict':value})
                elif kind.startswith('list:'): region.append({'op':'load','id':result,'object':value,'field':'length'})
                else: region.append({'op':'unicodeLength','id':result,'text':value})
                if integer_profile=='bigint':
                    converted=ident();region.append({'op':'i32ToBigint','id':converted,'value':result});return converted,'bigint'
                return result,'i32'
            if name in signatures:
                callee,expected,returns=signatures[name];args=[expr(x,region,scope,depth+1) for x in node.args]
                if len(args)!=len(expected) or any(not compatible_type(t,e) for (_,t),e in zip(args,expected)): fail('INVALID_PROGRAM','Python call signature')
                result=ident();region.append({'op':'call','id':result,'callee':callee,'args':[x for x,_ in args]});return result,returns
            fail('UNRESOLVED_BINDING','Python call')
        if isinstance(node,ast.Subscript):
            value,kind=expr(node.value,region,scope,depth+1)
            if isinstance(node.slice,ast.Slice):
                if kind=='unicode' and node.slice.lower is None and node.slice.upper is None and node.slice.step is None: return value,kind
                if kind!='unicode' and not kind.startswith('list:'): fail('UNSUPPORTED_FEATURE','Python slice operand')
                stride=literal_step(node.slice)
                if stride!=1 or kind=='unicode':
                    if stride is None: array,length,start,end,stride=dynamic_strided_range(node.slice,value,kind,region,scope,depth)
                    else: array,length,start,end=strided_range(node.slice,value,kind,stride,region,scope,depth)
                    if kind=='unicode': return stride_unicode(region,ident,value,start,end,stride),'unicode'
                    element=kind[5:];stored='dynamic' if element=='unicode' else element
                    if stored not in ('bool','i32','bigint','f64','dynamic'): fail('UNSUPPORTED_FEATURE','Python slice element type')
                    result_array,size=stride_copy(region,ident,array,descriptor(stored),start,end,stride);result=ident();region.append({'op':'alloc','id':result,'class':list_specs[element],'fields':{'data':result_array,'length':size}});return result,kind
                array,length,start,end=slice_range(node.slice,value,region,scope,depth);element=kind[5:];stored='dynamic' if element=='unicode' else element
                if stored not in ('bool','i32','bigint','f64','dynamic'): fail('UNSUPPORTED_FEATURE','Python slice element type')
                result_array,size=copy_range(region,ident,array,descriptor(stored),start,end);result=ident();region.append({'op':'alloc','id':result,'class':list_specs[element],'fields':{'data':result_array,'length':size}});return result,kind
            if kind.startswith('map:'):
                key,kt=expr(node.slice,region,scope,depth+1)
                if kt!='unicode': fail('UNSUPPORTED_FEATURE','Python dictionary key type')
                result=ident();region.append({'op':'dictGet','id':result,'dict':value,'key':key});return result,kind[4:]
            index,t=expr(node.slice,region,scope,depth+1)
            if kind.startswith('list:'):
                index=list_index_value(index,t,region)
                array,index=list_index(value,index,region);result=ident();region.append({'op':'arrayLoad','id':result,'array':array,'index':index})
                if kind=='list:unicode':
                    unboxed=ident();region.append({'op':'dynamicUnbox','id':unboxed,'value':result,'type':descriptor('unicode')});result=unboxed
                return result,kind[5:]
            if kind!='unicode' or t not in (integer_profile,'bool'): fail('UNSUPPORTED_FEATURE','string index')
            index=list_index_value(index,t,region,'string index out of range')
            length=ident();zero=ident();negative=ident();entry=ident();yes=ident();no=ident();adjusted=ident();normalized=ident()
            region.extend([{'op':'unicodeLength','id':length,'text':value},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'lt','id':negative,'left':index,'right':zero}])
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':negative,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'add','id':adjusted,'left':index,'right':length}],'term':{'kind':'yield','value':adjusted}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':index}}];blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':normalized,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks})
            low=ident();valid=ident();invalid=ident();region.extend([{'op':'lt','id':low,'left':normalized,'right':zero},{'op':'if','condition':low,'then':index_error('string index out of range'),'else':[]},{'op':'lt','id':valid,'left':normalized,'right':length},{'op':'not','id':invalid,'value':valid},{'op':'if','condition':invalid,'then':index_error('string index out of range'),'else':[]}])
            result=ident();region.append({'op':'unicodeAt','id':result,'text':value,'index':normalized});return result,'unicode'
        if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Pow):
            if integer_profile!='bigint' or not isinstance(node.right,ast.Constant) or type(node.right.value) is not int or node.right.value<0: fail('UNSUPPORTED_FEATURE','Python integer power exponent')
            base,kind=expr(node.left,region,scope,depth+1);exponent,count_kind=expr(node.right,region,scope,depth+1)
            if kind=='bool': base=bool_as_integer(base,'bigint',region);kind='bigint'
            if kind!='bigint' or count_kind!='bigint': fail('UNSUPPORTED_FEATURE','Python integer power operands')
            return bigint_power(region,ident,base,exponent,negative_error='python.ValueError'),'bigint'
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.BitAnd,ast.BitOr,ast.BitXor)):
            if integer_profile!='bigint': fail('UNSUPPORTED_FEATURE','Python arbitrary integer bitwise')
            left,lt=expr(node.left,region,scope,depth+1);right,rt=expr(node.right,region,scope,depth+1)
            if lt==rt=='bool':
                if isinstance(node.op,ast.BitXor):
                    equal=ident();out=ident();region.extend([{'op':'eq','id':equal,'left':left,'right':right},{'op':'not','id':out,'value':equal}]);return out,'bool'
                constant=ident();is_and=isinstance(node.op,ast.BitAnd);region.append({'op':'const','id':constant,'type':{'kind':'bool'},'value':not is_and})
                entry,yes,no,out=(ident() for _ in range(4));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':right if is_and else constant}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':constant if is_and else right}}];blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
            if lt=='bool': left=bool_as_integer(left,'bigint',region);lt='bigint'
            if rt=='bool': right=bool_as_integer(right,'bigint',region);rt='bigint'
            if lt!=rt or lt!='bigint': fail('UNSUPPORTED_FEATURE','Python bitwise operands')
            return bigint_bit_binary(region,ident,left,right,{ast.BitAnd:'and',ast.BitOr:'or',ast.BitXor:'xor'}[type(node.op)]),'bigint'
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.LShift,ast.RShift)):
            if integer_profile!='bigint': fail('UNSUPPORTED_FEATURE','Python bigint shift profile')
            value,kind=expr(node.left,region,scope,depth+1);count,count_kind=expr(node.right,region,scope,depth+1)
            if kind=='bool': value=bool_as_integer(value,'bigint',region);kind='bigint'
            if count_kind=='bool': count=bool_as_integer(count,'bigint',region);count_kind='bigint'
            if kind!='bigint' or count_kind!='bigint': fail('UNSUPPORTED_FEATURE','Python shift operands')
            zero=ident();negative=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'lt','id':negative,'left':count,'right':zero},{'op':'if','condition':negative,'then':exception_payload('ValueError',['Exception','BaseException'],'negative shift count'),'else':[]}])
            return bigint_shift_dynamic(region,ident,value,count,'left' if isinstance(node.op,ast.LShift) else 'right',reverse_negative=False),'bigint'
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod)):
            left,lt=expr(node.left,region,scope,depth+1);right,rt=expr(node.right,region,scope,depth+1)
            if float_profile and (lt=='f64' and rt in ('i32','bool','bigint') or rt=='f64' and lt in ('i32','bool','bigint')):
                left=exact_float(left,lt,region);right=exact_float(right,rt,region);lt=rt='f64'
            if integer_profile=='bigint' and lt in ('bool','bigint') and rt in ('bool','bigint'):
                if lt=='bool': left=bool_as_integer(left,'bigint',region);lt='bigint'
                if rt=='bool': right=bool_as_integer(right,'bigint',region);rt='bigint'
            if lt==rt=='unicode' and isinstance(node.op,ast.Add): operation='unicodeConcat';result_type='unicode'
            elif lt==rt=='f64' and type(node.op) in (ast.Add,ast.Sub,ast.Mult,ast.Div): operation={ast.Add:'f64Add',ast.Sub:'f64Sub',ast.Mult:'f64Mul',ast.Div:'f64Div'}[type(node.op)];result_type='f64'
            elif lt==rt=='bigint' and not isinstance(node.op,ast.Div): operation={ast.Add:'add',ast.Sub:'sub',ast.Mult:'mul',ast.FloorDiv:'floorDiv',ast.Mod:'mod'}[type(node.op)];result_type='bigint'
            else: fail('UNSUPPORTED_FEATURE','Python arithmetic')
            result=ident();region.append({'op':operation,'id':result,'left':left,'right':right});return result,result_type
        if isinstance(node,ast.Compare) and len(node.ops)==1 and isinstance(node.ops[0],(ast.In,ast.NotIn)):
            key,kt=expr(node.left,region,scope,depth+1);obj,kind=expr(node.comparators[0],region,scope,depth+1)
            if kind.startswith('map:'):
                if kt!='unicode': fail('UNSUPPORTED_FEATURE','Python dictionary membership')
                result=ident();region.append({'op':'dictContains','id':result,'dict':obj,'key':key})
            elif kind.startswith('list:'):
                element=kind[5:]
                numeric=('bool',integer_profile)
                if element not in ('unicode','bool',integer_profile) or not (kt==element or kt in numeric and element in numeric): fail('UNSUPPORTED_FEATURE','Python list membership types')
                if kt=='bool' and element==integer_profile: key=bool_as_integer(key,integer_profile,region);kt=integer_profile
                zero=ident();one=ident();initial=ident();index=ident();final_index=ident();found=ident();result=ident()
                region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':initial,'type':{'kind':'bool'},'value':False}])
                length=ident();within=ident();not_found=ident();test=ident();entry=ident();inside=ident();outside=ident();false=ident()
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':within,'trueTarget':inside,'trueArgs':[],'falseTarget':outside,'falseArgs':[]}},{'id':inside,'params':[],'body':[],'term':{'kind':'yield','value':not_found}},{'id':outside,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}}];blocks.sort(key=lambda x:x['id'])
                condition=[{'op':'load','id':length,'object':obj,'field':'length'},{'op':'lt','id':within,'left':index,'right':length},{'op':'not','id':not_found,'value':found},{'op':'cfg','id':test,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks}]
                array=ident();value=ident();body=[{'op':'load','id':array,'object':obj,'field':'data'},{'op':'arrayLoad','id':value,'array':array,'index':index}]
                if element=='unicode':
                    unboxed=ident();body.append({'op':'dynamicUnbox','id':unboxed,'value':value,'type':descriptor('unicode')});value=unboxed
                if element=='bool' and kt==integer_profile: value=bool_as_integer(value,integer_profile,body)
                elif kt=='bool' and element==integer_profile: fail('INVALID_PROGRAM','Python membership numeric coercion')
                equal=ident();next_index=ident();body.extend([{'op':'unicodeEquals' if element=='unicode' else 'eq','id':equal,'left':key,'right':value},{'op':'add','id':next_index,'left':index,'right':one}])
                region.append({'op':'loop','state':[{'id':index,'initial':zero,'result':final_index},{'id':found,'initial':initial,'result':result}],'condition':condition,'test':test,'body':body,'next':[next_index,equal]})
            else: fail('UNSUPPORTED_FEATURE','Python membership operand')
            if isinstance(node.ops[0],ast.NotIn):
                inverted=ident();region.append({'op':'not','id':inverted,'value':result});result=inverted
            return result,'bool'
        if isinstance(node,ast.Compare) and len(node.ops)==1 and isinstance(node.ops[0],(ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE)):
            left,lt=expr(node.left,region,scope,depth+1);right,rt=expr(node.comparators[0],region,scope,depth+1)
            comparison=node.ops[0]
            if float_profile and {lt,rt}=={'bigint','f64'}:
                operator={ast.Eq:'eq',ast.NotEq:'ne',ast.Lt:'lt',ast.LtE:'le',ast.Gt:'gt',ast.GtE:'ge'}[type(comparison)]
                if lt=='f64': left,right=right,left;operator={'eq':'eq','ne':'ne','lt':'gt','le':'ge','gt':'lt','ge':'le'}[operator]
                return compare_bigint_f64(region,ident,left,right,operator),'bool'
            if float_profile and (lt=='f64' and rt in ('i32','bool') or rt=='f64' and lt in ('i32','bool')):
                left=exact_float(left,lt,region);right=exact_float(right,rt,region);lt=rt='f64'
            if lt in ('bool',integer_profile) and rt in ('bool',integer_profile) and (lt!=rt or lt=='bool' and not isinstance(comparison,(ast.Eq,ast.NotEq))):
                if lt=='bool': left=bool_as_integer(left,integer_profile,region);lt=integer_profile
                if rt=='bool': right=bool_as_integer(right,integer_profile,region);rt=integer_profile
            if lt!=rt: fail('UNSUPPORTED_FEATURE','Python comparison types')
            if lt=='f64':
                operation={ast.Eq:'f64Eq',ast.NotEq:'f64Eq',ast.Lt:'f64Lt',ast.LtE:'f64Le',ast.Gt:'f64Gt',ast.GtE:'f64Ge'}[type(comparison)];result=ident();region.append({'op':operation,'id':result,'left':left,'right':right})
                if isinstance(comparison,ast.NotEq):
                    inverted=ident();region.append({'op':'not','id':inverted,'value':result});result=inverted
                return result,'bool'
            if isinstance(comparison,(ast.Eq,ast.NotEq)):
                if lt not in ('unicode','i32','bigint','bool'): fail('UNSUPPORTED_FEATURE','Python equality')
                operation='unicodeEquals' if lt=='unicode' else 'eq'
                result=ident();region.append({'op':operation,'id':result,'left':left,'right':right})
                invert=isinstance(comparison,ast.NotEq)
            else:
                if lt not in ('i32','bigint'): fail('UNSUPPORTED_FEATURE','Python ordering')
                if isinstance(comparison,(ast.Gt,ast.LtE)): left,right=right,left
                result=ident();region.append({'op':'lt','id':result,'left':left,'right':right})
                invert=isinstance(comparison,(ast.LtE,ast.GtE))
            if invert:
                inverted=ident();region.append({'op':'not','id':inverted,'value':result});result=inverted
            return result,'bool'
        if isinstance(node,ast.BoolOp) and isinstance(node.op,(ast.And,ast.Or)) and len(node.values)>=2:
            def logical(values,destination,level):
                if level>64: fail('RESOURCE_LIMIT','boolean depth')
                left,t=expr(values[0],destination,scope,level+1)
                if len(values)==1: return left,t
                condition=truthy(left,t,destination);right_region=[];right,rt=logical(values[1:],right_region,level+1);is_and=isinstance(node.op,ast.And)
                if t!=rt: fail('UNSUPPORTED_FEATURE','Python logical operand types')
                entry=ident();yes=ident();no=ident();result=ident()
                ybody=right_region if is_and else [];yvalue=right if is_and else left;nbody=[] if is_and else right_region;nvalue=left if is_and else right
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':ybody,'term':{'kind':'yield','value':yvalue}},{'id':no,'params':[],'body':nbody,'term':{'kind':'yield','value':nvalue}}];blocks.sort(key=lambda b:b['id']);destination.append({'op':'cfg','id':result,'type':descriptor(t),'entry':entry,'args':[],'blocks':blocks});return result,t
            return logical(node.values,region,depth+1)
        if isinstance(node,ast.IfExp):
            condition,ct=expr(node.test,region,scope,depth+1)
            condition=truthy(condition,ct,region)
            yesbody=[];nobody=[];yes,yt=expr(node.body,yesbody,scope,depth+1);no,nt=expr(node.orelse,nobody,scope,depth+1)
            if yt!=nt: fail('UNSUPPORTED_FEATURE','conditional result type')
            entry=ident();yb=ident();nb=ident();result=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yb,'trueArgs':[],'falseTarget':nb,'falseArgs':[]}},{'id':yb,'params':[],'body':yesbody,'term':{'kind':'yield','value':yes}},{'id':nb,'params':[],'body':nobody,'term':{'kind':'yield','value':no}}];blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':descriptor(yt),'entry':entry,'args':[],'blocks':blocks});return result,yt
        fail('UNSUPPORTED_FEATURE','Python str expression')
    definitions=[]
    for fn in nodes:
        fid,kinds,returns=signatures[fn.name];params=[];scope={};body=[]
        for arg,t in zip(fn.args.args,kinds):
            if arg.arg in signatures or arg.arg in ('len','str','int','bool','float','isinstance','super'): fail('UNSUPPORTED_FEATURE','call target shadowing')
            value=ident();params.append({'id':value,'type':descriptor(t)});scope[arg.arg]=(value,t)
        # Python treats an assignment anywhere in a function as a local binding.
        # Reject shadowing up front even when the assignment occurs in a branch.
        for item in ast.walk(fn):
            if isinstance(item,ast.Name) and isinstance(item.ctx,(ast.Store,ast.Del)) and item.id in (set(signatures)|exception_names|set(class_specs)|{'len','str','int','bool','float','isinstance','super'}):
                fail('UNSUPPORTED_FEATURE','call target shadowing')
        expansion=[0]
        def statements(items,scope,depth=0,*,branch=False,loop=False):
            if depth>64: fail('RESOURCE_LIMIT','statement depth')
            expansion[0]+=len(items)
            if expansion[0]>20000: fail('RESOURCE_LIMIT','Python control expansion')
            region=[]
            for position,item in enumerate(items):
                if isinstance(item,ast.Raise):
                    call=item.exc
                    if item.cause is not None: fail('UNSUPPORTED_FEATURE','Python exception cause')
                    if isinstance(call,ast.Name) and call.id in scope and scope[call.id][1]=='exception': region.append({'op':'throwValue','value':scope[call.id][0]});break
                    if not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name) or call.func.id not in exception_names or call.keywords: fail('UNSUPPORTED_FEATURE','Python exception construction')
                    if call.func.id in custom_exceptions:
                        value,t=expr(call,region,scope);region.append({'op':'throwValue','value':value});break
                    if call.args: fail('UNSUPPORTED_FEATURE','Python builtin exception payload')
                    region.append({'op':'throw','type':'python.'+call.func.id});break
                elif isinstance(item,ast.Try):
                    if item.orelse or any(isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) for n in ast.walk(item)): fail('UNSUPPORTED_FEATURE','Python try local binding or else')
                    if any(isinstance(n,ast.Return) for stmt in item.finalbody for n in ast.walk(stmt)): fail('UNSUPPORTED_FEATURE','Python finally return')
                    handlers={};seen=set();bound={}
                    for handler in item.handlers:
                        if not isinstance(handler.type,ast.Name) or handler.type.id not in exception_names or handler.type.id in seen: fail('UNSUPPORTED_FEATURE','Python exception handler')
                        if handler.name is not None and (handler.type.id not in custom_exceptions or handler.name in scope or handler.name in signatures or handler.name in exception_names or handler.name in class_specs or handler.name in ('len','str','int','bool','float','isinstance','super')): fail('UNSUPPORTED_FEATURE','Python bound exception handler')
                        seen.add(handler.type.id)
                        for thrown in sorted(exception_names):
                            if catches(thrown,handler.type.id) and thrown not in handlers:
                                local=dict(scope);bind=ident() if handler.name is not None else None
                                if bind is not None: local[handler.name]=(bind,'exception')
                                handlers[thrown]=statements(handler.body,local,depth+1,branch=True,loop=loop);bound[thrown]=bind
                    if any(x is not None for x in bound.values()):
                        entries=[]
                        for name,body in handlers.items():
                            entry={'type':'python.'+name,'body':body}
                            if bound[name] is not None: entry['bind']=bound[name]
                            entries.append(entry)
                        handlers_value=entries
                    else: handlers_value={'python.'+name:body for name,body in handlers.items()}
                    region.append({'op':'try','body':statements(item.body,dict(scope),depth+1,branch=True,loop=loop),'handlers':handlers_value,'finally':statements(item.finalbody,dict(scope),depth+1,branch=True,loop=loop)})
                elif isinstance(item,ast.Return) and item.value is not None:
                    value,t=expr(item.value,region,scope)
                    if not compatible_type(t,returns): fail('INVALID_PROGRAM','return annotation mismatch')
                    region.append({'op':'return','value':value});break
                elif isinstance(item,ast.Expr) and isinstance(item.value,ast.Call) and isinstance(item.value.func,ast.Attribute) and item.value.func.attr=='update' and len(item.value.args)==1 and not item.value.keywords:
                    obj,kind=expr(item.value.func.value,region,scope);other,other_kind=expr(item.value.args[0],region,scope)
                    if not kind.startswith('map:') or other_kind!=kind: fail('UNSUPPORTED_FEATURE','Python dictionary update type')
                    length=ident();zero=ident();one=ident();index=ident();final=ident();test=ident();key=ident();value=ident();next_index=ident();region.extend([{'op':'dictLength','id':length,'dict':other},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':index,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':index,'right':length}],'test':test,'body':[{'op':'dictKeyAt','id':key,'dict':other,'index':index},{'op':'dictGet','id':value,'dict':other,'key':key},{'op':'dictSet','dict':obj,'key':key,'value':value},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]}])
                elif isinstance(item,ast.Expr) and isinstance(item.value,ast.Call) and isinstance(item.value.func,ast.Attribute) and item.value.func.attr=='insert' and len(item.value.args)==2 and not item.value.keywords:
                    call=item.value;obj,kind=expr(call.func.value,region,scope);position,pt=expr(call.args[0],region,scope);value,vt=expr(call.args[1],region,scope)
                    if not kind.startswith('list:') or pt not in ('bool','i32','bigint'): fail('UNSUPPORTED_FEATURE','Python list insert')
                    element=kind[5:]
                    if element=='dynamic' and vt!='dynamic':
                        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed;vt='dynamic'
                    if element!=vt: fail('UNSUPPORTED_FEATURE','Python list insert value type')
                    if element=='unicode':
                        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed
                    if pt=='bool': position=bool_as_integer(position,'i32',region);pt='i32'
                    if pt=='bigint':
                        lo=ident();hi=ident();below=ident();inside=ident();above=ident();region.extend([{'op':'const','id':lo,'type':{'kind':'bigint'},'value':str(-(1<<63))},{'op':'const','id':hi,'type':{'kind':'bigint'},'value':str(1<<63)},{'op':'lt','id':below,'left':position,'right':lo},{'op':'lt','id':inside,'left':position,'right':hi},{'op':'not','id':above,'value':inside},{'op':'if','condition':below,'then':exception_payload('OverflowError',['ArithmeticError','Exception','BaseException'],'Python int too large to convert to C ssize_t'),'else':[]},{'op':'if','condition':above,'then':exception_payload('OverflowError',['ArithmeticError','Exception','BaseException'],'Python int too large to convert to C ssize_t'),'else':[]}])
                    array=ident();length=ident();zero=ident();one=ident();region.extend([{'op':'load','id':array,'object':obj,'field':'data'},{'op':'load','id':length,'object':obj,'field':'length'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}])
                    numeric_zero=zero;numeric_length=length
                    if pt=='bigint':
                        numeric_zero=ident();numeric_length=ident();region.extend([{'op':'const','id':numeric_zero,'type':{'kind':'bigint'},'value':'0'},{'op':'i32ToBigint','id':numeric_length,'value':length}])
                    def choose(condition,yes_value,no_value,yes_body=None):
                        entry=ident();yes=ident();no=ident();result=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':yes_body or [],'term':{'kind':'yield','value':yes_value}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':no_value}}];blocks.sort(key=lambda x:x['id']);region.append({'op':'cfg','id':result,'type':descriptor(pt),'entry':entry,'args':[],'blocks':blocks});return result
                    negative=ident();adjusted=ident();region.append({'op':'lt','id':negative,'left':position,'right':numeric_zero});position=choose(negative,adjusted,position,[{'op':'add','id':adjusted,'left':position,'right':numeric_length}])
                    below=ident();region.append({'op':'lt','id':below,'left':position,'right':numeric_zero});position=choose(below,numeric_zero,position)
                    above=ident();region.append({'op':'lt','id':above,'left':numeric_length,'right':position});position=choose(above,numeric_length,position)
                    if pt=='bigint':
                        converted=ident();region.append({'op':'bigintToIndex','id':converted,'value':position});position=converted
                    cursor=ident();final=ident();test=ident();previous=ident();old=ident();size=ident();region.extend([{'op':'arrayAppend','array':array,'value':value},{'op':'loop','state':[{'id':cursor,'initial':length,'result':final}],'condition':[{'op':'lt','id':test,'left':position,'right':cursor}],'test':test,'body':[{'op':'sub','id':previous,'left':cursor,'right':one},{'op':'arrayLoad','id':old,'array':array,'index':previous},{'op':'arrayStore','array':array,'index':cursor,'value':old}],'next':[previous]},{'op':'arrayStore','array':array,'index':position,'value':value},{'op':'add','id':size,'left':length,'right':one},{'op':'store','object':obj,'field':'length','value':size}])
                elif isinstance(item,ast.Expr) and isinstance(item.value,ast.Call) and isinstance(item.value.func,ast.Attribute) and item.value.func.attr in ('clear','reverse','extend') and not item.value.keywords:
                    call=item.value;name=call.func.attr;obj,kind=expr(call.func.value,region,scope)
                    if kind.startswith('map:') and name=='clear' and not call.args:
                        zero=ident();one=ident();length=ident();count=ident();final=ident();test=ident();key=ident();next_count=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'dictLength','id':length,'dict':obj},{'op':'loop','state':[{'id':count,'initial':length,'result':final}],'condition':[{'op':'lt','id':test,'left':zero,'right':count}],'test':test,'body':[{'op':'dictKeyAt','id':key,'dict':obj,'index':zero},{'op':'dictDelete','dict':obj,'key':key},{'op':'sub','id':next_count,'left':count,'right':one}],'next':[next_count]}]);continue
                    if not kind.startswith('list:') or len(call.args)!=(1 if name=='extend' else 0): fail('UNSUPPORTED_FEATURE','Python list mutation method')
                    other=None
                    if name=='extend':
                        other,other_kind=expr(call.args[0],region,scope)
                        if other_kind!=kind: fail('UNSUPPORTED_FEATURE','Python list extend element type')
                    array=ident();length=ident();zero=ident();one=ident();region.extend([{'op':'load','id':array,'object':obj,'field':'data'},{'op':'load','id':length,'object':obj,'field':'length'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}])
                    if name=='clear':
                        count=ident();final=ident();test=ident();next_count=ident();region.extend([{'op':'loop','state':[{'id':count,'initial':length,'result':final}],'condition':[{'op':'lt','id':test,'left':zero,'right':count}],'test':test,'body':[{'op':'arrayPop','array':array},{'op':'sub','id':next_count,'left':count,'right':one}],'next':[next_count]},{'op':'store','object':obj,'field':'length','value':zero}])
                    elif name=='reverse':
                        left=ident();right=ident();end=ident();left_final=ident();right_final=ident();test=ident();first=ident();last=ident();next_left=ident();next_right=ident();region.extend([{'op':'sub','id':end,'left':length,'right':one},{'op':'loop','state':[{'id':left,'initial':zero,'result':left_final},{'id':right,'initial':end,'result':right_final}],'condition':[{'op':'lt','id':test,'left':left,'right':right}],'test':test,'body':[{'op':'arrayLoad','id':first,'array':array,'index':left},{'op':'arrayLoad','id':last,'array':array,'index':right},{'op':'arrayStore','array':array,'index':left,'value':last},{'op':'arrayStore','array':array,'index':right,'value':first},{'op':'add','id':next_left,'left':left,'right':one},{'op':'sub','id':next_right,'left':right,'right':one}],'next':[next_left,next_right]}])
                    else:
                        source=ident();count=ident();cursor=ident();final=ident();test=ident();value=ident();next_cursor=ident();size=ident();region.extend([{'op':'load','id':source,'object':other,'field':'data'},{'op':'load','id':count,'object':other,'field':'length'},{'op':'loop','state':[{'id':cursor,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':cursor,'right':count}],'test':test,'body':[{'op':'arrayLoad','id':value,'array':source,'index':cursor},{'op':'arrayAppend','array':array,'value':value},{'op':'add','id':next_cursor,'left':cursor,'right':one}],'next':[next_cursor]},{'op':'add','id':size,'left':length,'right':count},{'op':'store','object':obj,'field':'length','value':size}])
                elif isinstance(item,ast.Expr) and isinstance(item.value,ast.Call) and isinstance(item.value.func,ast.Attribute) and item.value.func.attr=='pop' and len(item.value.args)<=2 and not item.value.keywords:
                    expr(item.value,region,scope)
                elif isinstance(item,ast.Expr) and isinstance(item.value,ast.Call) and isinstance(item.value.func,ast.Attribute) and item.value.func.attr=='append' and len(item.value.args)==1 and not item.value.keywords:
                    obj,kind=expr(item.value.func.value,region,scope);value,t=expr(item.value.args[0],region,scope)
                    if kind=='list:dynamic' and t!='dynamic':
                        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed;t='dynamic'
                    if not kind.startswith('list:') or kind[5:]!=t: fail('UNSUPPORTED_FEATURE','Python list append type')
                    if kind=='list:unicode':
                        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed
                    array=ident();length=ident();one=ident();size=ident()
                    region.extend([{'op':'load','id':array,'object':obj,'field':'data'},{'op':'load','id':length,'object':obj,'field':'length'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'add','id':size,'left':length,'right':one},{'op':'arrayAppend','array':array,'value':value},{'op':'store','object':obj,'field':'length','value':size}])
                elif isinstance(item,ast.Delete) and len(item.targets)==1 and isinstance(item.targets[0],ast.Subscript):
                    obj,kind=expr(item.targets[0].value,region,scope)
                    if isinstance(item.targets[0].slice,ast.Slice):
                        if not kind.startswith('list:'): fail('UNSUPPORTED_FEATURE','Python slice deletion')
                        stride=literal_step(item.targets[0].slice)
                        if stride==1:
                            array,length,start,end=slice_range(item.targets[0].slice,obj,region,scope,depth);new_length=delete_range(region,ident,array,length,start,end)
                        else:
                            if stride is None: array,length,start,end,stride=dynamic_strided_range(item.targets[0].slice,obj,kind,region,scope,depth)
                            else: array,length,start,end=strided_range(item.targets[0].slice,obj,kind,stride,region,scope,depth)
                            new_length=delete_stride(region,ident,array,length,start,end,stride)
                        region.append({'op':'store','object':obj,'field':'length','value':new_length});continue
                    key,kt=expr(item.targets[0].slice,region,scope)
                    if kind.startswith('list:'):
                        index=list_index_value(key,kt,region,'list assignment index out of range');array,index=list_index(obj,index,region,'list assignment index out of range')
                        length=ident();one=ident();last=ident();cursor=ident();final=ident();test=ident();next_cursor=ident();next_value=ident()
                        region.extend([{'op':'load','id':length,'object':obj,'field':'length'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'sub','id':last,'left':length,'right':one},{'op':'loop','state':[{'id':cursor,'initial':index,'result':final}],'condition':[{'op':'lt','id':test,'left':cursor,'right':last}],'test':test,'body':[{'op':'add','id':next_cursor,'left':cursor,'right':one},{'op':'arrayLoad','id':next_value,'array':array,'index':next_cursor},{'op':'arrayStore','array':array,'index':cursor,'value':next_value}],'next':[next_cursor]},{'op':'arrayPop','array':array},{'op':'store','object':obj,'field':'length','value':last}]);continue
                    if not kind.startswith('map:') or kt!='unicode': fail('UNSUPPORTED_FEATURE','Python dictionary delete')
                    region.append({'op':'dictDelete','dict':obj,'key':key})
                elif isinstance(item,ast.Assign) and len(item.targets)==1 and isinstance(item.targets[0],ast.Attribute):
                    value,t=expr(item.value,region,scope);obj,kind=expr(item.targets[0].value,region,scope);field=item.targets[0].attr
                    if not kind.startswith('object:') or field not in class_specs[kind[7:]]['fields'] or class_specs[kind[7:]]['fields'][field][1]!=t: fail('UNSUPPORTED_FEATURE','Python object field assignment')
                    region.append({'op':'store','object':obj,'field':field,'value':value})
                elif isinstance(item,ast.Assign) and len(item.targets)==1 and isinstance(item.targets[0],ast.Subscript):
                    empty=isinstance(item.value,ast.List) and not item.value.elts
                    if empty: value=None;t=None
                    else: value,t=expr(item.value,region,scope)
                    array,kind=expr(item.targets[0].value,region,scope);key=item.targets[0].slice
                    if isinstance(key,ast.Slice):
                        if not kind.startswith('list:') or not empty and t!=kind: fail('UNSUPPORTED_FEATURE','Python slice assignment type')
                        stride=literal_step(key)
                        if stride==1: data,length,start,end=slice_range(key,array,region,scope,depth)
                        elif stride is None: data,length,start,end,stride=dynamic_strided_range(key,array,kind,region,scope,depth)
                        else: data,length,start,end=strided_range(key,array,kind,stride,region,scope,depth)
                        zero=ident();region.append({'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'})
                        element=kind[5:];stored='dynamic' if element=='unicode' else element
                        if stored not in ('bool','i32','bigint','f64','dynamic'): fail('UNSUPPORTED_FEATURE','Python slice assignment element')
                        if empty:
                            snapshot=ident();count=zero;region.append({'op':'arrayNew','id':snapshot,'element':descriptor(stored),'length':zero})
                        else:
                            source=ident();source_length=ident();region.extend([{'op':'load','id':source,'object':value,'field':'data'},{'op':'load','id':source_length,'object':value,'field':'length'}]);snapshot,count=copy_range(region,ident,source,descriptor(stored),zero,source_length)
                        def contiguous(body):
                            unit_end=ordered_end(body,ident,start,end);size=replace_range(body,ident,data,length,start,unit_end,snapshot,count);body.append({'op':'store','object':array,'field':'length','value':size})
                        def extended(body):
                            expected=stride_count(body,ident,start,end,stride);equal=ident();mismatch=ident();body.extend([{'op':'eq','id':equal,'left':count,'right':expected},{'op':'not','id':mismatch,'value':equal}]);error_body=[]
                            actual_text=unsigned_i32_decimal(error_body,ident,count);expected_text=unsigned_i32_decimal(error_body,ident,expected);prefix=ident();middle=ident();first=ident();second=ident();message=ident();error=ident()
                            error_body.extend([{'op':'unicode','id':prefix,'points':[ord(c) for c in 'attempt to assign sequence of size ']},{'op':'unicode','id':middle,'points':[ord(c) for c in ' to extended slice of size ']},{'op':'unicodeConcat','id':first,'left':prefix,'right':actual_text},{'op':'unicodeConcat','id':second,'left':first,'right':middle},{'op':'unicodeConcat','id':message,'left':second,'right':expected_text},{'op':'exceptionNew','id':error,'name':'python.ValueError','ancestors':['python.Exception','python.BaseException'],'message':message},{'op':'throwValue','value':error}]);body.append({'op':'if','condition':mismatch,'then':error_body,'else':[]});stride_write(body,ident,data,snapshot,start,end,stride)
                        if isinstance(stride,tuple):
                            one=ident();is_unit=ident();unit_body=[];extended_body=[];contiguous(unit_body);extended(extended_body);region.extend([{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'eq','id':is_unit,'left':stride[0],'right':one},{'op':'if','condition':is_unit,'then':unit_body,'else':extended_body}])
                        elif stride==1: contiguous(region)
                        else: extended(region)
                        continue
                    if empty: fail('UNSUPPORTED_FEATURE','Python empty list assignment')
                    if kind.startswith('map:'):
                        index,it=expr(key,region,scope)
                        if kind=='map:dynamic' and t!='dynamic':
                            boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed;t='dynamic'
                        if it!='unicode' or kind[4:]!=t: fail('UNSUPPORTED_FEATURE','Python dictionary assignment types')
                        region.append({'op':'dictSet','dict':array,'key':index,'value':value});continue
                    index,it=expr(key,region,scope)
                    if kind=='list:dynamic' and t!='dynamic':
                        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed;t='dynamic'
                    if not kind.startswith('list:') or kind[5:]!=t: fail('UNSUPPORTED_FEATURE','Python list assignment types')
                    index=list_index_value(index,it,region,'list assignment index out of range')
                    if kind=='list:unicode':
                        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed
                    array,index=list_index(array,index,region,'list assignment index out of range');region.append({'op':'arrayStore','array':array,'index':index,'value':value})
                elif isinstance(item,ast.Assign) and len(item.targets)==1 and isinstance(item.targets[0],ast.Name):
                    name=item.targets[0].id
                    if name in global_bindings:
                        value,t=expr(item.value,region,scope);binding=global_bindings[name]
                        if t!=binding['kind']: fail('INVALID_PROGRAM','Python global assignment type')
                        region.append({'op':'globalStore','name':binding['name'],'type':descriptor(t),'value':value});continue
                    if branch and name in scope: fail('UNSUPPORTED_FEATURE','branch reassignment')
                    if loop and name not in scope: fail('UNSUPPORTED_FEATURE','uninitialized loop local')
                    value,t=expr(item.value,region,scope)
                    if loop and scope[name][1]!=t: fail('UNSUPPORTED_FEATURE','loop local type change')
                    scope[name]=(value,t)
                elif isinstance(item,ast.AnnAssign) and isinstance(item.target,ast.Name) and item.value is not None:
                    name=item.target.id
                    if branch and name in scope: fail('UNSUPPORTED_FEATURE','branch reassignment')
                    if loop and name not in scope: fail('UNSUPPORTED_FEATURE','uninitialized loop local')
                    expected=annotation(item.annotation,allow_list=True)
                    if expected=='list:dynamic' and isinstance(item.value,ast.List) and item.value.elts:
                        if len(item.value.elts)>1000000: fail('RESOURCE_LIMIT','Python list literal size')
                        values=[]
                        for element in item.value.elts:
                            current,kind=expr(element,region,scope,depth+1)
                            if kind!='dynamic':
                                boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':current});current=boxed
                            values.append(current)
                        length=ident();array=ident();value=ident();region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':str(len(values))},{'op':'arrayNew','id':array,'element':descriptor('dynamic'),'length':length}])
                        for index,current in enumerate(values):
                            offset=ident();region.extend([{'op':'const','id':offset,'type':{'kind':'i32'},'value':str(index)},{'op':'arrayStore','array':array,'index':offset,'value':current}])
                        region.append({'op':'alloc','id':value,'class':list_specs['dynamic'],'fields':{'data':array,'length':length}});t=expected
                    elif expected=='map:dynamic' and isinstance(item.value,ast.Dict) and item.value.keys:
                        if len(item.value.keys)>1000 or any(key is None for key in item.value.keys): fail('UNSUPPORTED_FEATURE','Python dictionary literal')
                        pairs=[]
                        for key,element in zip(item.value.keys,item.value.values):
                            k,kt=expr(key,region,scope,depth+1);current,kind=expr(element,region,scope,depth+1)
                            if kt!='unicode': fail('UNSUPPORTED_FEATURE','Python dictionary key type')
                            if kind!='dynamic':
                                boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':current});current=boxed
                            pairs.append((k,current))
                        value=ident();region.append({'op':'dictNew','id':value,'element':descriptor('dynamic')})
                        for key,current in pairs: region.append({'op':'dictSet','dict':value,'key':key,'value':current})
                        t=expected
                    elif expected.startswith('map:') and isinstance(item.value,ast.Dict) and not item.value.keys:
                        value=ident();region.append({'op':'dictNew','id':value,'element':descriptor(expected[4:])});t=expected
                    elif expected.startswith('list:') and isinstance(item.value,ast.List) and not item.value.elts:
                        kind=expected[5:];length=ident();array=ident();value=ident();region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':array,'element':descriptor('dynamic' if kind=='unicode' else kind),'length':length},{'op':'alloc','id':value,'class':list_specs[kind],'fields':{'data':array,'length':length}}]);t=expected
                    else: value,t=expr(item.value,region,scope)
                    if not compatible_type(t,expected): fail('INVALID_PROGRAM','local annotation mismatch')
                    if t!=expected: value=coerce_reference(value,t,expected,region);t=expected
                    if loop and scope[name][1]!=t: fail('UNSUPPORTED_FEATURE','loop local type change')
                    scope[name]=(value,t)
                elif isinstance(item,ast.For):
                    mode='keys';source=item.iter
                    if isinstance(source,ast.Call) and isinstance(source.func,ast.Attribute) and source.func.attr in ('keys','values','items') and not source.args and not source.keywords:
                        mode=source.func.attr;source=source.func.value
                    targets=item.target.elts if mode=='items' and isinstance(item.target,ast.Tuple) and len(item.target.elts)==2 else [item.target]
                    if item.orelse or (mode=='items' and len(targets)!=2) or any(not isinstance(t,ast.Name) for t in targets): fail('UNSUPPORTED_FEATURE','Python dictionary loop binding')
                    target_names=[t.id for t in targets]
                    if len(set(target_names))!=len(target_names) or any(name in scope or name in global_bindings or name in signatures or name in class_specs or name in exception_names for name in target_names): fail('UNSUPPORTED_FEATURE','Python dictionary loop binding')
                    if any(isinstance(n,ast.Name) and n.id in target_names and isinstance(n.ctx,ast.Load) for tail in items[position+1:] for n in ast.walk(tail)): fail('UNSUPPORTED_FEATURE','Python loop variable escape')
                    dictionary,kind=expr(source,region,scope)
                    if not kind.startswith(('map:','list:')) or kind.startswith('list:') and mode!='keys': fail('UNSUPPORTED_FEATURE','Python iteration operand')
                    if kind.startswith('map:') and any(isinstance(n,(ast.Call,ast.Delete)) or isinstance(n,(ast.Assign,ast.AnnAssign,ast.AugAssign)) and any(isinstance(target,(ast.Subscript,ast.Attribute)) and isinstance(target.ctx,(ast.Store,ast.Del)) for target in ast.walk(n)) for stmt in item.body for n in ast.walk(stmt)): fail('UNSUPPORTED_FEATURE','Python dictionary mutation during iteration')
                    length=ident();zero=ident();one=ident();length_op={'op':'dictLength','id':length,'dict':dictionary} if kind.startswith('map:') else {'op':'load','id':length,'object':dictionary,'field':'length'}
                    if kind.startswith('map:'): region.append(length_op)
                    region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}])
                    names=list(scope);state=[];inner={}
                    for name in names:
                        initial,t=scope[name];slot=ident();result=ident();state.append({'id':slot,'initial':initial,'result':result});inner[name]=(slot,t)
                    index=ident();index_result=ident();state.append({'id':index,'initial':zero,'result':index_result});test=ident();condition=([length_op] if kind.startswith('list:') else [])+[{'op':'lt','id':test,'left':index,'right':length}]
                    key=ident();body_scope=dict(inner)
                    if kind.startswith('list:'):
                        array=ident();body=[{'op':'load','id':array,'object':dictionary,'field':'data'},{'op':'arrayLoad','id':key,'array':array,'index':index}]
                        if kind=='list:unicode':
                            unboxed=ident();body.append({'op':'dynamicUnbox','id':unboxed,'value':key,'type':descriptor('unicode')});key=unboxed
                        body_scope[target_names[0]]=(key,kind[5:])
                    else:
                        body=[{'op':'dictKeyAt','id':key,'dict':dictionary,'index':index}]
                        if mode in ('keys','items'): body_scope[target_names[0]]=(key,'unicode')
                        if mode in ('values','items'):
                            value=ident();body.append({'op':'dictGet','id':value,'dict':dictionary,'key':key});body_scope[target_names[-1]]=(value,kind[4:])
                    body+=statements(item.body,body_scope,depth+1,loop=True)
                    next_index=ident();body.append({'op':'add','id':next_index,'left':index,'right':one});region.append({'op':'loop','state':state,'condition':condition,'test':test,'body':body,'next':[body_scope[name][0] for name in names]+[next_index]})
                    for name,item_state in zip(names,state): scope[name]=(item_state['result'],scope[name][1])
                elif isinstance(item,ast.While):
                    if branch or item.orelse: fail('UNSUPPORTED_FEATURE','Python loop branch or else')
                    names=list(scope);state=[];inner={}
                    for name in names:
                        initial,t=scope[name];slot=ident();result=ident()
                        state.append({'id':slot,'initial':initial,'result':result});inner[name]=(slot,t)
                    condition=[];test_node=item.test;body_items=item.body
                    if body_items and isinstance(body_items[0],ast.If):
                        guard=body_items[0]
                        if not guard.orelse and len(guard.body)==1 and isinstance(guard.body[0],ast.Break):
                            test_node=ast.BoolOp(op=ast.And(),values=[item.test,ast.UnaryOp(op=ast.Not(),operand=guard.test)])
                            body_items=body_items[1:]
                        elif not guard.orelse and len(guard.body)==1 and isinstance(guard.body[0],ast.Continue):
                            body_items=[ast.If(test=guard.test,body=[],orelse=body_items[1:])]
                    test,t=expr(test_node,condition,inner)
                    test=truthy(test,t,condition)
                    body_scope=dict(inner);body=statements(body_items,body_scope,depth+1,loop=True)
                    region.append({'op':'loop','state':state,'condition':condition,'test':test,'body':body,'next':[body_scope[name][0] for name in names]})
                    for name,item_state in zip(names,state): scope[name]=(item_state['result'],scope[name][1])
                elif isinstance(item,ast.If):
                    condition,t=expr(item.test,region,scope)
                    condition=truthy(condition,t,region)
                    if isinstance(item.test,ast.Call) and isinstance(item.test.func,ast.Name) and item.test.func.id=='isinstance' and len(item.test.args)==2 and isinstance(item.test.args[0],ast.Name) and isinstance(item.test.args[1],ast.Name) and item.test.args[0].id in scope and scope[item.test.args[0].id][1]=='dynamic' and item.test.args[1].id!='int':
                        name=item.test.args[0].id;target={'str':'unicode','bool':'bool',**({'float':'f64'} if float_profile else {})}.get(item.test.args[1].id)
                        if item.test.args[1].id in class_specs: target='object:'+item.test.args[1].id
                        if target is None: fail('UNSUPPORTED_FEATURE','Python dynamic isinstance')
                        narrowed=ident();yes_scope=dict(scope);yes_scope[name]=(narrowed,target);yes=[{'op':'dynamicRefUnbox' if target.startswith('object:') else 'dynamicUnbox','id':narrowed,'value':scope[name][0],'type':descriptor(target)}]+statements(item.body,yes_scope,depth+1,branch=True,loop=loop)
                        region.append({'op':'if','condition':condition,'then':yes,'else':statements(item.orelse,dict(scope),depth+1,branch=True,loop=loop)});continue
                    assigned=any(isinstance(node,ast.Name) and isinstance(node.ctx,(ast.Store,ast.Del)) and node.id not in global_bindings for node in ast.walk(item))
                    if assigned and loop:
                        changed={node.id for node in ast.walk(item) if isinstance(node,ast.Name) and isinstance(node.ctx,(ast.Store,ast.Del)) and node.id not in global_bindings}
                        if len(changed)!=1: fail('UNSUPPORTED_FEATURE','loop branch multi-variable assignment')
                        name=next(iter(changed))
                        if name not in scope: fail('UNSUPPORTED_FEATURE','uninitialized loop local')
                        yes_scope=dict(scope);no_scope=dict(scope)
                        yes=statements(item.body,yes_scope,depth+1,loop=True)
                        no=statements(item.orelse,no_scope,depth+1,loop=True)
                        entry=ident();yes_id=ident();no_id=ident();result=ident()
                        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes_id,'trueArgs':[],'falseTarget':no_id,'falseArgs':[]}},
                                {'id':yes_id,'params':[],'body':yes,'term':{'kind':'yield','value':yes_scope[name][0]}},
                                {'id':no_id,'params':[],'body':no,'term':{'kind':'yield','value':no_scope[name][0]}}]
                        blocks.sort(key=lambda block:block['id'])
                        region.append({'op':'cfg','id':result,'type':descriptor(scope[name][1]),'entry':entry,'args':[],'blocks':blocks})
                        scope[name]=(result,scope[name][1]);continue
                    if assigned and not loop:
                        # Duplicate the continuation into each arm, so each local
                        # binding stays in its validated branch scope without a
                        # synthetic heap object or a guessed phi value.
                        tail=items[position+1:]
                        region.append({'op':'if','condition':condition,
                            'then':statements(item.body+tail,dict(scope),depth+1),
                            'else':statements(item.orelse+tail,dict(scope),depth+1)})
                        return region
                    region.append({'op':'if','condition':condition,'then':statements(item.body,dict(scope),depth+1,branch=True,loop=loop),'else':statements(item.orelse,dict(scope),depth+1,branch=True,loop=loop)})
                else: fail('UNSUPPORTED_FEATURE','Python str statement')
            return region
        def cfg_record(item,depth=0):
            if depth>64: fail('RESOURCE_LIMIT','Python CFG depth')
            if isinstance(item,ast.Match):
                name='@python_match_'+ident();cases=[];wildcard=False;bool_patterns=set();only_bool=True;single_capture=None
                for index,case in enumerate(item.cases):
                    guard=case.guard
                    if guard is not None: only_bool=False
                    pattern=case.pattern
                    capture=None;after_match=False
                    if isinstance(pattern,ast.MatchAs) and pattern.pattern is not None and pattern.name is not None:
                        capture=pattern.name;pattern=pattern.pattern;after_match=True;only_bool=False
                        if capture in global_bindings: fail('UNSUPPORTED_FEATURE','Python compound capture')
                    if isinstance(pattern,ast.MatchAs) and pattern.pattern is None:
                        capture=pattern.name
                        if guard is None:
                            if wildcard or index+1!=len(item.cases): fail('UNSUPPORTED_FEATURE','Python match wildcard order')
                            wildcard=True;patterns=[None]
                        else: patterns=['guardCapture' if capture is not None else 'guardOnly']
                        if capture in global_bindings: fail('UNSUPPORTED_FEATURE','Python match global capture')
                        if capture is not None and index==0: single_capture=capture
                    else:
                        patterns=pattern.patterns if isinstance(pattern,ast.MatchOr) else [pattern]
                    prefix=[] if capture is None else [{'kind':'local','synthetic':'pythonMatchCapture','name':capture,'subject':name}]
                    body={'kind':'sequence','items':prefix+[{'kind':'sequence','items':[cfg_record(x,depth+1) for x in case.body]},{'kind':'switchExit'}]}
                    group_end=len(cases)+len(patterns)-1
                    for position,part in enumerate(patterns):
                        if part is None: condition=None
                        elif part=='guardOnly': condition={'synthetic':'pythonMatchGuardOnly','guard':guard}
                        elif part=='guardCapture': condition={'synthetic':'pythonMatchGuardOnly','guard':guard}
                        elif isinstance(part,ast.MatchSingleton) and type(part.value) is bool:
                            if guard is None: bool_patterns.add(part.value)
                            condition={'synthetic':'pythonMatchBool','name':name,'value':part.value,'guard':None}
                        elif isinstance(part,ast.MatchValue) and (isinstance(part.value,ast.Constant) and type(part.value.value) is int or isinstance(part.value,ast.UnaryOp) and isinstance(part.value.op,ast.USub) and isinstance(part.value.operand,ast.Constant) and type(part.value.operand.value) is int):
                            only_bool=False;condition={'synthetic':'pythonMatchInt','name':name,'value':part.value,'guard':None}
                        elif isinstance(part,ast.MatchValue) and isinstance(part.value,ast.Constant) and isinstance(part.value.value,str):
                            only_bool=False;condition={'synthetic':'pythonMatchText','name':name,'value':part.value,'guard':None}
                        else: fail('UNSUPPORTED_FEATURE','Python match pattern')
                        record={'condition':condition,'body':body if position+1==len(patterns) else {'kind':'sequence','items':[]}}
                        if part=='guardCapture': record['prelude']={'kind':'local','synthetic':'pythonMatchCapture','name':capture,'subject':name,'existingOnly':True}
                        if after_match: record['afterMatch']={'kind':'local','synthetic':'pythonMatchCapture','name':capture,'subject':name,'existingOnly':True}
                        if guard is not None and part not in ('guardOnly','guardCapture'):
                            record['guard']={'synthetic':'pythonMatchGuardOnly','guard':guard};record['guardGroupEnd']=group_end
                        cases.append(record)
                operation={'kind':'switch','cases':cases,'dropNames':[name],'unlabeledBreak':False}
                exhaustive=not wildcard and only_bool and bool_patterns=={True,False}
                return {'kind':'sequence','items':[{'kind':'local','synthetic':'pythonMatchInit','name':name,'source':item.subject,'exhaustive':exhaustive,'operation':operation,'prebind':single_capture},operation]}
            if isinstance(item,ast.Try):
                def local_writes(items):
                    return {n.id for stmt in items for n in ast.walk(stmt) if isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) and n.id not in global_bindings} | {n.name for stmt in items for n in ast.walk(stmt) if isinstance(n,(ast.MatchAs,ast.MatchStar)) and n.name is not None and n.name not in global_bindings}
                body_writes=local_writes(item.body);handler_writes=set().union(*(local_writes(h.body) for h in item.handlers))
                changed=body_writes|handler_writes|local_writes(item.orelse)|local_writes(item.finalbody);stateful=bool(changed)
                handlers={};seen=set()
                for handler in item.handlers:
                    if handler.name is not None or not isinstance(handler.type,ast.Name) or handler.type.id not in exception_names or handler.type.id in seen: fail('UNSUPPORTED_FEATURE','Python CFG exception handler')
                    seen.add(handler.type.id)
                    for thrown in sorted(exception_names):
                        key='python.'+thrown
                        if catches(thrown,handler.type.id) and key not in handlers: handlers[key]={'kind':'sequence','items':[cfg_record(x,depth+1) for x in handler.body]}
                body={'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.body]}
                cleanup={'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.finalbody]}
                prefix=[]
                if item.orelse:
                    flag='__p_try_else_'+ident()
                    if any(isinstance(n,ast.Name) and n.id==flag or isinstance(n,ast.arg) and n.arg==flag for n in ast.walk(fn)) or flag in global_bindings: fail('CONFLICT','Python try else temporary')
                    def flag_store(value):
                        return {'kind':'local','source':ast.Assign(targets=[ast.Name(id=flag,ctx=ast.Store())],value=ast.Constant(value=value))}
                    prefix.append(flag_store(False));body['items'].append(flag_store(True));changed.add(flag);stateful=True
                    conditional={'kind':'if','condition':ast.Name(id=flag,ctx=ast.Load()),'then':{'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.orelse]},'else':{'kind':'sequence','items':[]}}
                    cleanup={'kind':'try','stateful':False,'body':conditional,'handlers':{},'finally':cleanup}
                operation={'kind':'try','stateful':stateful,'statefulNames':sorted(changed),'body':body,'handlers':handlers,'finally':cleanup}
                return {'kind':'sequence','items':prefix+[operation]} if prefix else operation
            if isinstance(item,ast.If):
                return {'kind':'if','condition':item.test,'then':{'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.body]},'else':{'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.orelse]}}
            if isinstance(item,ast.While):
                return {'kind':'loop','condition':item.test,'body':{'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.body]},'else':{'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.orelse]}}
            if isinstance(item,ast.For):
                targets=item.target.elts if isinstance(item.target,ast.Tuple) and len(item.target.elts)==2 else [item.target]
                nested_items=len(targets)==2 and isinstance(targets[0],ast.Name) and isinstance(targets[1],ast.Tuple) and len(targets[1].elts)==2
                if nested_items: targets=[targets[0],*targets[1].elts]
                if any(not isinstance(target,ast.Name) for target in targets): fail('UNSUPPORTED_FEATURE','Python CFG loop binding')
                names=[target.id for target in targets]
                if len(names)!=len(set(names)) or any(name in global_bindings or name in signatures or name in class_specs or name in exception_names or name in ('len','str','int','bool','float','isinstance','super') for name in names): fail('UNSUPPORTED_FEATURE','Python CFG loop binding')
                is_range=isinstance(item.iter,ast.Call) and isinstance(item.iter.func,ast.Name) and item.iter.func.id=='range'
                if not is_range:
                    # Mapping iteration can only enter this path with a statically
                    # identified dictionary name. Calls and writes are excluded so
                    # its key set cannot change through an alias during iteration.
                    source_expr=item.iter;map_mode='keys';enumerated=False;start=None;view=False
                    if isinstance(source_expr,ast.Call) and isinstance(source_expr.func,ast.Name) and source_expr.func.id=='enumerate':
                        keywords=source_expr.keywords
                        if not 1<=len(source_expr.args)<=2 or len(keywords)>1 or keywords and (keywords[0].arg!='start' or len(source_expr.args)!=1) or (len(source_expr.args)==2 or keywords) and integer_profile!='bigint' or 'enumerate' in scope or 'enumerate' in global_bindings or 'enumerate' in signatures or 'enumerate' in class_specs or any(isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) and n.id=='enumerate' for n in ast.walk(fn)): fail('UNSUPPORTED_FEATURE','Python enumerate binding')
                        enumerated=True;start=source_expr.args[1] if len(source_expr.args)==2 else keywords[0].value if keywords else None;source_expr=source_expr.args[0]
                    if isinstance(source_expr,ast.Call) and isinstance(source_expr.func,ast.Attribute) and source_expr.func.attr in ('keys','values','items') and not source_expr.args and not source_expr.keywords:
                        view=True;map_mode=source_expr.func.attr;source_expr=source_expr.func.value
                    mapping=isinstance(source_expr,ast.Name) and source_expr.id in map_names
                    if view and not mapping or not enumerated and source_expr is not item.iter and not mapping or (enumerated and map_mode=='items' and (not nested_items or len(names)!=3)) or (not (enumerated and map_mode=='items') and (nested_items or (map_mode=='items' or enumerated)!=(len(names)==2))): fail('UNSUPPORTED_FEATURE','Python CFG mapping view')
                    if mapping and any(isinstance(n,(ast.Call,ast.Delete)) or isinstance(n,(ast.Assign,ast.AnnAssign,ast.AugAssign)) and any(isinstance(t,(ast.Subscript,ast.Attribute)) and isinstance(t.ctx,(ast.Store,ast.Del)) for t in ast.walk(n)) for statement in item.body for n in ast.walk(statement)): fail('UNSUPPORTED_FEATURE','Python dictionary mutation during CFG iteration')
                    token=ident();counter='__p_list_counter_'+token;source='__p_list_source_'+token;ordinal='__p_list_ordinal_'+token
                    mentioned={n.id for n in ast.walk(fn) if isinstance(n,ast.Name)}
                    if ordinal in mentioned or ordinal in global_bindings or ordinal in signatures or ordinal in class_specs or counter in mentioned or source in mentioned or counter in global_bindings or source in global_bindings or counter in signatures or source in signatures or counter in class_specs or source in class_specs: fail('CONFLICT','Python list temporary name')
                    init={'kind':'local','synthetic':'listInit','source':source_expr,'counter':counter,'list':source,'mapping':mapping,'enumerated':enumerated,'ordinal':ordinal,'start':start}
                    value={'kind':'local','synthetic':'listValue','targets':names,'counter':counter,'list':source,'map_mode':map_mode,'enumerated':enumerated,'ordinal':ordinal}
                    post={'kind':'local','synthetic':'listAdvance','counter':counter,'ordinal':ordinal,'enumerated':enumerated}
                    loop={'kind':'loop','condition':{'synthetic':'listCondition','counter':counter,'list':source},'body':{'kind':'sequence','items':[value]+[cfg_record(x,depth+1) for x in item.body]},'post':post,'else':{'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.orelse]}}
                    return {'kind':'sequence','items':[init,loop]}
                if len(names)!=1 or integer_profile!='bigint' or not 1<=len(item.iter.args)<=3 or item.iter.keywords or 'range' in scope or 'range' in global_bindings or 'range' in signatures or 'range' in class_specs or any(isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) and n.id=='range' for n in ast.walk(fn)): fail('UNSUPPORTED_FEATURE','Python CFG range loop')
                token=ident();counter='__p_range_counter_'+token;limit='__p_range_limit_'+token;step='__p_range_step_'+token
                mentioned={n.id for n in ast.walk(fn) if isinstance(n,ast.Name)}
                if any(name in mentioned or name in global_bindings or name in signatures or name in class_specs for name in (counter,limit,step)): fail('CONFLICT','Python range temporary name')
                def load(name): return ast.Name(id=name,ctx=ast.Load())
                def store(name,value): return {'kind':'local','source':ast.Assign(targets=[ast.Name(id=name,ctx=ast.Store())],value=value)}
                if len(item.iter.args)==1:
                    initialize=[store(limit,item.iter.args[0]),store(counter,ast.Constant(value=0))]
                else:
                    initialize=[store(counter,item.iter.args[0]),store(limit,item.iter.args[1])]
                initialize.append(store(step,item.iter.args[2] if len(item.iter.args)==3 else ast.Constant(value=1)))
                initialize.append({'kind':'local','synthetic':'rangeValidate','names':[counter,limit,step]})
                body=[store(item.target.id,load(counter))]+[cfg_record(x,depth+1) for x in item.body]
                post=store(counter,ast.BinOp(left=load(counter),op=ast.Add(),right=load(step)))
                positive=ast.BoolOp(op=ast.And(),values=[ast.Compare(left=load(step),ops=[ast.Gt()],comparators=[ast.Constant(value=0)]),ast.Compare(left=load(counter),ops=[ast.Lt()],comparators=[load(limit)])])
                negative=ast.BoolOp(op=ast.And(),values=[ast.Compare(left=load(step),ops=[ast.Lt()],comparators=[ast.Constant(value=0)]),ast.Compare(left=load(counter),ops=[ast.Gt()],comparators=[load(limit)])])
                loop={'kind':'loop','condition':ast.BoolOp(op=ast.Or(),values=[positive,negative]),'body':{'kind':'sequence','items':body},'post':post,'else':{'kind':'sequence','items':[cfg_record(x,depth+1) for x in item.orelse]}}
                return {'kind':'sequence','items':initialize+[loop]}
            if isinstance(item,(ast.Break,ast.Continue)): return {'kind':'break' if isinstance(item,ast.Break) else 'continue'}
            if isinstance(item,ast.Pass): return {'kind':'sequence','items':[]}
            if isinstance(item,(ast.Return,ast.Raise)): return {'kind':'return','source':item}
            if isinstance(item,(ast.Assign,ast.AnnAssign,ast.Delete,ast.Expr)): return {'kind':'local','source':item}
            fail('UNSUPPORTED_FEATURE','Python CFG statement')
        range_loops=[item for item in ast.walk(fn) if isinstance(item,ast.For)]
        list_names={item.target.id for item in ast.walk(fn) if isinstance(item,ast.AnnAssign) and isinstance(item.target,ast.Name) and isinstance(item.annotation,ast.Subscript) and isinstance(item.annotation.value,ast.Name) and item.annotation.value.id=='list'}
        list_names.update(arg.arg for arg in fn.args.args if isinstance(arg.annotation,ast.Subscript) and isinstance(arg.annotation.value,ast.Name) and arg.annotation.value.id=='list')
        string_names={item.target.id for item in ast.walk(fn) if isinstance(item,ast.AnnAssign) and isinstance(item.target,ast.Name) and isinstance(item.annotation,ast.Name) and item.annotation.id=='str'}
        string_names.update(arg.arg for arg in fn.args.args if isinstance(arg.annotation,ast.Name) and arg.annotation.id=='str')
        map_names={item.target.id for item in ast.walk(fn) if isinstance(item,ast.AnnAssign) and isinstance(item.target,ast.Name) and isinstance(item.annotation,ast.Subscript) and isinstance(item.annotation.value,ast.Name) and item.annotation.value.id=='dict'}
        map_names.update(arg.arg for arg in fn.args.args if isinstance(arg.annotation,ast.Subscript) and isinstance(arg.annotation.value,ast.Name) and arg.annotation.value.id=='dict')
        supported_ranges=all((isinstance(item.iter,ast.Call) and isinstance(item.iter.func,ast.Name) and item.iter.func.id=='range') or isinstance(item.iter,ast.List) or isinstance(item.iter,ast.Constant) and isinstance(item.iter.value,str) or isinstance(item.iter,ast.Name) and item.iter.id in list_names|string_names|map_names or isinstance(item.iter,ast.Call) and isinstance(item.iter.func,ast.Name) and item.iter.func.id=='enumerate' or isinstance(item.iter,ast.Call) and isinstance(item.iter.func,ast.Attribute) and item.iter.func.attr in ('keys','values','items') and isinstance(item.iter.func.value,ast.Name) and item.iter.func.value.id in map_names or item.orelse or any(isinstance(n,(ast.Break,ast.Continue)) for statement in item.body for n in ast.walk(statement)) for item in range_loops)
        try_needs_cfg=any(isinstance(item,ast.Try) and (bool(item.orelse) or any(isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) for n in ast.walk(item)) or any(isinstance(n,ast.Return) for stmt in item.finalbody for n in ast.walk(stmt))) for item in ast.walk(fn))
        use_cfg=(any(isinstance(item,(ast.While,ast.Match)) for item in ast.walk(fn)) or bool(range_loops) or try_needs_cfg) and supported_ranges
        if use_cfg:
            record={'kind':'sequence','items':[cfg_record(item) for item in fn.body]}
            def cfg_expression(node,region,local):
                if isinstance(node,dict) and node.get('synthetic')=='pythonMatchGuardOnly':
                    value,t=expr(node['guard'],region,local);return truthy(value,t,region),'bool'
                if isinstance(node,dict) and node.get('synthetic') in ('pythonMatchBool','pythonMatchInt','pythonMatchText'):
                    left,t=local[node['name']]
                    if node['synthetic']=='pythonMatchBool':
                        if t!='bool':
                            result=ident();region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':False});return result,'bool'
                        right=ident();region.append({'op':'const','id':right,'type':{'kind':'bool'},'value':node['value']})
                    else:
                        right,rt=expr(node['value'],region,local)
                        if node['synthetic']=='pythonMatchInt' and t=='bool': left=bool_as_integer(left,rt,region);t=rt
                        if t!=rt:
                            result=ident();region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':False});return result,'bool'
                    result=ident();region.append({'op':'unicodeEquals' if node['synthetic']=='pythonMatchText' else 'eq','id':result,'left':left,'right':right})
                    if node.get('guard') is not None:
                        guarded=[];guard,gt=expr(node['guard'],guarded,local);guard=truthy(guard,gt,guarded)
                        entry=ident();yes=ident();no=ident();false=ident();merged=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':result,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':guarded,'term':{'kind':'yield','value':guard}},{'id':no,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':merged,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});result=merged
                    return result,'bool'
                if isinstance(node,dict) and node.get('synthetic')=='listCondition':
                    obj,kind=local[node['list']];index,index_kind=local[node['counter']]
                    if not (kind.startswith(('list:','map:')) or kind=='unicode') or index_kind!='i32': fail('INVALID_PROGRAM','Python iteration state')
                    length=ident();test=ident();length_op={'op':'unicodeLength','id':length,'text':obj} if kind=='unicode' else {'op':'dictLength','id':length,'dict':obj} if kind.startswith('map:') else {'op':'load','id':length,'object':obj,'field':'length'};region.extend([length_op,{'op':'lt','id':test,'left':index,'right':length}]);return test,'bool'
                value,t=expr(node,region,local);return truthy(value,t,region),'bool'
            def cfg_leaf(item,local,depth):
                synthetic=item.get('synthetic');region=[]
                if synthetic=='pythonMatchInit':
                    value,t=expr(item['source'],region,local,depth)
                    if t not in ('bool','i32','bigint','unicode'): fail('UNSUPPORTED_FEATURE','Python match subject type')
                    if t=='bool' and item['exhaustive']: item['operation']['exhaustiveLast']=len(item['operation']['cases'])-1
                    if item['prebind'] is not None:
                        if item['prebind'] in local and local[item['prebind']][1]!=t: fail('UNSUPPORTED_FEATURE','Python match capture type change')
                        local[item['prebind']]=(value,t)
                    local[item['name']]=(value,t);return region
                if synthetic=='pythonMatchCapture':
                    value,t=local[item['subject']]
                    if item.get('existingOnly') and item['name'] not in local: fail('UNSUPPORTED_FEATURE','Python guarded capture requires existing local')
                    if item['name'] in local and local[item['name']][1]!=t: fail('UNSUPPORTED_FEATURE','Python match capture type change')
                    local[item['name']]=(value,t);return region
                if synthetic=='rangeValidate':
                    for name in item['names']:
                        value,kind=local[name]
                        if kind=='bool': value=bool_as_integer(value,'bigint',region);kind='bigint'
                        if kind!='bigint': fail('UNSUPPORTED_FEATURE','Python range argument type')
                        local[name]=(value,kind)
                    step,_=local[item['names'][2]];zero=ident();empty=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'eq','id':empty,'left':step,'right':zero},{'op':'if','condition':empty,'then':exception_payload('ValueError',['Exception','BaseException'],'range() arg 3 must not be zero'),'else':[]}]);return region
                if synthetic=='listInit':
                    value,t=expr(item['source'],region,local,depth)
                    if not (t.startswith(('list:','map:')) or t=='unicode') or t.startswith('map:') and not item['mapping']: fail('UNSUPPORTED_FEATURE','Python CFG iteration operand')
                    if item['enumerated']:
                        if item['start'] is None:
                            ordinal=ident();number_type='bigint' if integer_profile=='bigint' else 'i32';region.append({'op':'const','id':ordinal,'type':{'kind':number_type},'value':'0'})
                        else:
                            ordinal,number_type=expr(item['start'],region,local,depth)
                            if number_type!='bigint': fail('UNSUPPORTED_FEATURE','Python enumerate start type')
                        local[item['ordinal']]=(ordinal,number_type)
                    zero=ident();region.append({'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'});local[item['list']]=(value,t);local[item['counter']]=(zero,'i32');return region
                if synthetic=='listValue':
                    obj,kind=local[item['list']];index,index_kind=local[item['counter']]
                    if not (kind.startswith(('list:','map:')) or kind=='unicode') or index_kind!='i32': fail('INVALID_PROGRAM','Python iteration state')
                    value=ident()
                    if kind=='unicode': region.append({'op':'unicodeAt','id':value,'text':obj,'index':index});t='unicode'
                    elif kind.startswith('map:'):
                        region.append({'op':'dictKeyAt','id':value,'dict':obj,'index':index});t='unicode'
                        if item['map_mode'] in ('values','items'):
                            key=value;value=ident();t=kind[4:];region.append({'op':'dictGet','id':value,'dict':obj,'key':key})
                            if item['map_mode']=='items':
                                target=item['targets'][1 if item['enumerated'] else 0]
                                if target in local and local[target][1]!='unicode': fail('UNSUPPORTED_FEATURE','Python mapping loop binding type')
                                local[target]=(key,'unicode')
                    else:
                        array=ident();region.extend([{'op':'load','id':array,'object':obj,'field':'data'},{'op':'arrayLoad','id':value,'array':array,'index':index}]);t=kind[5:]
                        if t=='unicode':
                            unboxed=ident();region.append({'op':'dynamicUnbox','id':unboxed,'value':value,'type':descriptor('unicode')});value=unboxed
                    if item['enumerated']:
                        target=item['targets'][0];number,number_type=local[item['ordinal']]
                        if target in local and local[target][1]!=number_type: fail('UNSUPPORTED_FEATURE','Python enumerate index binding type')
                        local[target]=(number,number_type)
                    target=item['targets'][-1]
                    if target in local and local[target][1]!=t: fail('UNSUPPORTED_FEATURE','Python list loop binding type')
                    local[target]=(value,t);return region
                if synthetic=='listAdvance':
                    index,t=local[item['counter']]
                    if t!='i32': fail('INVALID_PROGRAM','Python list iteration index')
                    one=ident();next_index=ident();region.extend([{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'add','id':next_index,'left':index,'right':one}]);local[item['counter']]=(next_index,'i32')
                    if item['enumerated']:
                        number,number_type=local[item['ordinal']];one=ident();next_number=ident();region.extend([{'op':'const','id':one,'type':{'kind':number_type},'value':'1'},{'op':'add','id':next_number,'left':number,'right':one}]);local[item['ordinal']]=(next_number,number_type)
                    return region
                return statements([item['source']],local,depth)
            body=lower_cfg(record,scope,ident=ident,expression=cfg_expression,descriptor=descriptor,leaf=cfg_leaf)
        else: body=statements(fn.body,scope)
        definitions.append({'op':'function','id':fid,'params':params,'returns':descriptor(returns),'body':body})
    if symbol_metadata is not None:
        if not isinstance(symbol_metadata,dict) or symbol_metadata: fail('INVALID_FORMAT','symbol metadata output')
        symbol_metadata.update({name:info[0] for name,info in signatures.items()})
    if project_handles and 'unicode' in list_specs: fail('UNSUPPORTED_FEATURE','Python string list project handle ABI')
    entry=entries[0];fid,kinds,entry_return=signatures[entry.name]
    if not project_handles and any(k.startswith(('object:','list:')) or ':object:' in k or ':list:' in k for k in kinds+[entry_return]): fail('UNSUPPORTED_FEATURE','Python public object or list ABI requires project handles')
    inputs=[{'op':'input','id':ident(),'type':descriptor(t)} for t in kinds];result=ident()
    classes=[{'id':spec['id'],'name':name,**({'parent':class_specs[spec['parents'][0]]['id']} if len(spec['parents'])==1 else {'parents':[class_specs[x]['id'] for x in spec['parents']]} if spec['parents'] else {}),'fields':[{'name':field,'type':descriptor(t)} for field,(_,t) in sorted(spec['fields'].items())]} for name,spec in class_specs.items()];classes.extend({'id':cid,'fields':[{'name':'data','type':{'kind':'array','element':descriptor('dynamic' if kind=='unicode' else kind),'nullable':False}},{'name':'length','type':{'kind':'i32'}}]} for kind,cid in list_specs.items());classes.sort(key=lambda x:x['id'])
    return validate({'programId':program_id,'revision':revision,'entryName':entry.name,'classes':classes,'instructions':wrapper_definitions+definitions+inputs+[{'op':'call','id':result,'callee':fid,'args':[x['id'] for x in inputs]},{'op':'return','value':result}]})
