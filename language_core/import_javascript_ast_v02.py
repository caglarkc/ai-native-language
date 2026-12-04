"""Acorn-bound JavaScript subset importer for explicit typed profiles.

Numeric inputs use explicit i32 or binary64 profiles; unsupported JavaScript
coercions, syntax and bindings are rejected.
"""
import json
import copy
import math
import struct
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from .codec import CoreError, fail
from .numeric_lower_v02 import trunc_bigint_divmod, bigint_power
from .float_lower_v02 import i64_to_f64
from .javascript_date_v02 import locked_date_iso_millis, UTC_SETTERS
from .javascript_intrinsics_v02 import JS_WELL_KNOWN_SYMBOL_NAMES
from .bitwise_lower_v02 import bit_not, bit_binary, bit_shift, masked_shift_count, bigint_shift_constant, bigint_bit_binary, bigint_shift_dynamic, unsigned_i32_f64
from .schema_v02 import validate
from .lower_cfg_v02 import lower_cfg
from .collection_lower_v02 import normalize_bound, ordered_end, copy_range, replace_range



def import_javascript(source,*,signature,entry_name=None,program_id=None,node=None,_tree=None,symbol_metadata=None,global_bindings=None,_identity_seed=None,numeric_coercion="closed",date_profile="closed",standalone_realm=False,standalone_clock=False,standalone_timezone_offset=None,standalone_timezone_rules=False):
    if type(standalone_realm) is not bool: fail('INVALID_FORMAT','JavaScript standalone realm option')
    if type(standalone_clock) is not bool or standalone_clock and not standalone_realm: fail('INVALID_FORMAT','JavaScript standalone clock option')
    if standalone_timezone_offset is not None and (not standalone_realm or type(standalone_timezone_offset) is not int or not -1439<=standalone_timezone_offset<=1439): fail('INVALID_FORMAT','JavaScript standalone timezone option')
    if type(standalone_timezone_rules) is not bool or standalone_timezone_rules and (not standalone_realm or standalone_timezone_offset is not None): fail('INVALID_FORMAT','JavaScript standalone timezone rules option')
    if standalone_realm and (global_bindings is not None or _tree is not None or _identity_seed is not None): fail('UNSUPPORTED_FEATURE','JavaScript standalone realm requires standalone source')
    if standalone_realm:
        if date_profile not in ('closed','dynamic-realm'): fail('UNSUPPORTED_FEATURE','JavaScript standalone realm Date profile')
        date_profile='dynamic-realm'
    if numeric_coercion not in ('closed','extended'): fail('INVALID_FORMAT','JavaScript numeric coercion profile')
    if date_profile not in ('closed','locked-utc','locked-utc-clock','realm-utc','dynamic-realm'): fail('INVALID_FORMAT','JavaScript Date profile')
    if not isinstance(source,str): fail('INVALID_FORMAT','JavaScript source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    if _tree is None:
        executable=node or shutil.which('node')
        if not executable: fail('UNSUPPORTED_FEATURE','Node runtime unavailable')
        parser=Path(__file__).parent/'javascript'/'parse.cjs'
        if not (parser.parent/'node_modules'/'acorn'/'package.json').is_file(): fail('UNSUPPORTED_FEATURE','Acorn parser dependency unavailable')
        try: result=subprocess.run([executable,str(parser)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,check=False)
        except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','JavaScript parser deadline')
        except OSError: fail('UNSUPPORTED_FEATURE','Node runtime unavailable')
        if result.returncode: fail('INVALID_FORMAT','JavaScript parse failed or parser unavailable')
        if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','JavaScript AST size')
        try: tree=json.loads(result.stdout)
        except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','JavaScript parser response')
    else:
        if not isinstance(_tree,dict): fail('INVALID_FORMAT','JavaScript AST')
        tree=_tree
    if date_profile in ('locked-utc','locked-utc-clock','realm-utc'):
        # Only direct calls to locked intrinsics are allowed; mutable bindings
        # and indirect references require a live realm implementation.
        pending_date=[(tree,None,None,None)]
        while pending_date:
            item,parent,key,grand=pending_date.pop()
            if isinstance(item,dict):
                if item.get('type')=='Identifier' and item.get('name')=='Date':
                    constructor=isinstance(parent,dict) and parent.get('type')=='NewExpression' and key=='callee'
                    now=(isinstance(parent,dict) and parent.get('type')=='MemberExpression' and key=='object' and not parent.get('computed') and not parent.get('optional') and parent.get('property',{}).get('name') in (('now','parse') if date_profile=='locked-utc-clock' else ('parse',)) and isinstance(grand,dict) and grand.get('type')=='CallExpression' and grand.get('callee') is parent and not grand.get('optional'))
                    if not (constructor or now): fail('UNSUPPORTED_FEATURE','JavaScript Date binding requires locked constructor')
                if item.get('type')=='Identifier' and item.get('name')=='globalThis': fail('UNSUPPORTED_FEATURE','JavaScript Date profile excludes mutable globalThis')
                pending_date.extend((v,item,k,parent) for k,v in item.items())
            elif isinstance(item,list): pending_date.extend((v,parent,key,grand) for v in item)
    if global_bindings is None: global_bindings={}
    if standalone_realm:
        names=('Object','Symbol','Reflect','Array','String','Number','Boolean','BigInt','RegExp','Promise','parseInt','parseFloat','Map','Set','Error','TypeError','RangeError','ReferenceError','SyntaxError','URIError','EvalError','AggregateError','JSON','Math','Date')
        global_bindings={name:{'kind':'dynamic','mutable':True,'scriptProperty':name,'scriptIntrinsic':True} for name in names}
    if not isinstance(global_bindings,dict): fail('INVALID_FORMAT','JavaScript globals')
    if date_profile=='dynamic-realm' and (not isinstance(global_bindings.get('Date'),dict) or global_bindings['Date'].get('scriptProperty')!='Date'): fail('UNSUPPORTED_FEATURE','dynamic Date requires explicit realm binding')
    # Date setters in this sealed standalone profile cannot observe a replaced
    # prototype method: member mutation, object literals and external realms
    # are excluded. Numeric expressions evaluate left-to-right before mutation.
    has_date_setter=False
    if date_profile in ('locked-utc','locked-utc-clock'):
        pending_setter=[(tree,None,None)]
        while pending_setter:
            item,parent,key=pending_setter.pop()
            if isinstance(item,dict):
                if item.get('type')=='MemberExpression' and not item.get('computed') and item.get('property',{}).get('name') in UTC_SETTERS:
                    has_date_setter=True
                    if not isinstance(parent,dict) or parent.get('type')!='CallExpression' or key!='callee' or parent.get('optional') or item.get('optional'): fail('UNSUPPORTED_FEATURE','Date setter requires direct method call')
                    args=parent.get('arguments',[])
                    if any(arg.get('type')=='SpreadElement' for arg in args): fail('UNSUPPORTED_FEATURE','Date setter spread arguments')
                pending_setter.extend((v,item,k) for k,v in item.items())
            elif isinstance(item,list): pending_setter.extend((v,parent,key) for v in item)
    if has_date_setter:
        if global_bindings or _identity_seed is not None: fail('UNSUPPORTED_FEATURE','Date setter requires standalone realm')
        pending_setter=[tree]
        while pending_setter:
            item=pending_setter.pop()
            if isinstance(item,dict):
                kind=item.get('type')
                if kind=='ObjectExpression': fail('UNSUPPORTED_FEATURE','Date setter profile excludes object literals')
                if kind=='MemberExpression' and item.get('computed'): fail('UNSUPPORTED_FEATURE','Date setter profile excludes dynamic member access')
                target=item.get('left') if kind=='AssignmentExpression' else item.get('argument') if kind in ('UpdateExpression','UnaryExpression') and (kind!='UnaryExpression' or item.get('operator')=='delete') else None
                if isinstance(target,dict) and target.get('type')=='MemberExpression': fail('UNSUPPORTED_FEATURE','Date setter profile excludes member mutation')
                if kind=='Identifier' and item.get('name') in ('Object','Reflect','Symbol','Proxy'): fail('UNSUPPORTED_FEATURE','Date setter profile excludes mutable intrinsic access')
                pending_setter.extend(item.values())
            elif isinstance(item,list): pending_setter.extend(item)
    # Mutable realm names cannot be compiled as fixed intrinsic operations.
    # Profiles with an explicit binding route use dynamic lookup; until a
    # profile provides that route, conservatively reject even shadowed names.
    pending=[tree]
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            if item.get('type')=='Identifier' and item.get('name') in ('Object','Symbol','Reflect') and item['name'] not in global_bindings:
                fail('UNSUPPORTED_FEATURE','JavaScript mutable intrinsic binding requires realm lookup')
            if item.get('type')=='MemberExpression' and item.get('object',{}).get('type')=='Identifier' and item['object'].get('name')=='Object' and global_bindings.get('Object',{}).get('scriptIntrinsic'):
                prop=item.get('property',{});name=prop.get('value') if item.get('computed') and prop.get('type')=='Literal' else prop.get('name') if not item.get('computed') and prop.get('type')=='Identifier' else None
            pending.extend(item.values())
        elif isinstance(item,list): pending.extend(item)
    if not isinstance(signature,dict) or set(signature) not in ({'params','returns'},{'params','returns','helpers'}): fail('INVALID_FORMAT','JavaScript signature')
    def sig(value):
        if not isinstance(value,dict) or set(value)!={'params','returns'} or not isinstance(value['params'],list) or len(value['params'])>64 or any(x not in ('i32','f64','bool','text','dynamic') for x in value['params']) or value['returns'] not in ('i32','f64','bool','text','dynamic'): fail('INVALID_FORMAT','JavaScript signature')
        return value['params'],value['returns']
    entry_sig=sig({'params':signature['params'],'returns':signature['returns']})
    helpers=signature.get('helpers',{})
    if not isinstance(helpers,dict) or len(helpers)>1000: fail('INVALID_FORMAT','JavaScript helper signatures')
    def normalize_classes(value):
        if isinstance(value,list):
            for item in value: normalize_classes(item)
        elif isinstance(value,dict):
            if value.get('type')=='ClassDeclaration':
                name=value.get('id',{}).get('name')
                if not isinstance(name,str): fail('UNSUPPORTED_FEATURE','anonymous JavaScript class declaration')
                initializer=dict(value,type='ClassExpression',id=None,_classDeclaration=True,_inferredName=name,_classSelfName=name)
                value.clear();value.update({'type':'VariableDeclaration','kind':'let','declarations':[{'type':'VariableDeclarator','id':{'type':'Identifier','name':name},'init':initializer}]})
            for child in list(value.values()): normalize_classes(child)
    normalize_classes(tree.get('body',[]))
    nodes=tree.get('body')
    if not isinstance(nodes,list) or not nodes or len(nodes)>1000 or any(n.get('type')!='FunctionDeclaration' or n.get('async') and not (n.get('generator') and standalone_realm) or n.get('generator') and not standalone_realm for n in nodes): fail('UNSUPPORTED_FEATURE','JavaScript top-level functions')
    fn_names=[n['id']['name'] for n in nodes]
    if standalone_realm:
        function_shadows=set(fn_names)
        if function_shadows&{'globalThis','undefined','NaN','Infinity'}: fail('UNSUPPORTED_FEATURE','JavaScript standalone realm function binding')
        for name in function_shadows: global_bindings[name]={'kind':'dynamic','mutable':True,'scriptProperty':name,'scriptFunction':True}
        allowed_var_shadows=set();var_shadow_patterns={}
        def parse_var_object(pattern,level=0):
            if level>8: fail('RESOURCE_LIMIT','JavaScript var destructuring depth')
            fields=[];properties=pattern.get('properties',[])
            for index,prop in enumerate(properties):
                if prop.get('type')=='RestElement':
                    value=prop.get('argument',{})
                    if index!=len(properties)-1 or value.get('type')!='Identifier': return None
                    fields.append((None,value.get('name'),None));continue
                key=prop.get('key',{});name=key if prop.get('computed') else key.get('name') if key.get('type')=='Identifier' else key.get('value') if key.get('type')=='Literal' else None;value=prop.get('value',{});default=None
                if value.get('type')=='AssignmentPattern': default=value.get('right');value=value.get('left',{})
                if prop.get('type')!='Property' or prop.get('kind')!='init' or not isinstance(name,(str,dict)): return None
                if value.get('type')=='Identifier': target=value.get('name')
                elif value.get('type') in ('ObjectPattern','ArrayPattern'):
                    nested=(parse_var_object if value['type']=='ObjectPattern' else parse_var_array)(value,level+1)
                    if not nested: return None
                    target=('object' if value['type']=='ObjectPattern' else 'array',nested)
                else: return None
                fields.append((name,target,default))
            return fields or None
        def parse_var_array(pattern,level=0):
            if level>8: fail('RESOURCE_LIMIT','JavaScript var destructuring depth')
            fields=[];elements=pattern.get('elements',[])
            for index,element in enumerate(elements):
                if element is None: fields.append((index,None,None));continue
                if element.get('type')=='RestElement':
                    value=element.get('argument',{})
                    if index!=len(elements)-1 or value.get('type')!='Identifier': return None
                    fields.append(('rest',value.get('name'),None));continue
                value=element;default=None
                if value.get('type')=='AssignmentPattern': default=value.get('right');value=value.get('left',{})
                if value.get('type')=='Identifier': target=value.get('name')
                elif value.get('type') in ('ObjectPattern','ArrayPattern'):
                    nested=(parse_var_object if value['type']=='ObjectPattern' else parse_var_array)(value,level+1)
                    if not nested: return None
                    target=('object' if value['type']=='ObjectPattern' else 'array',nested)
                else: return None
                fields.append((index,target,default))
            return fields or None
        def var_pattern_names(fields):
            result=[]
            for _,name,_ in fields:
                if isinstance(name,tuple): result.extend(var_pattern_names(name[1]))
                elif name is not None: result.append(name)
            return result
        for function_node in nodes:
            params={param.get('name') for param in function_node.get('params',[]) if param.get('type')=='Identifier'}
            pending_statements=list(function_node.get('body',{}).get('body',[]))
            while pending_statements:
                item=pending_statements.pop()
                if item.get('type')=='BlockStatement': pending_statements.extend(item.get('body',[]))
                elif item.get('type')=='IfStatement': pending_statements.extend(arm for arm in (item.get('consequent'),item.get('alternate')) if arm is not None)
                elif item.get('type') in ('WhileStatement','ForStatement'): pending_statements.append(item.get('body',{}))
                elif item.get('type')=='TryStatement':
                    pending_statements.append(item.get('block',{}));handler=item.get('handler');finalizer=item.get('finalizer')
                    if handler is not None: pending_statements.append(handler.get('body',{}))
                    if finalizer is not None: pending_statements.append(finalizer)
                declarations=item.get('declarations',[]) if item.get('type')=='VariableDeclaration' and item.get('kind')=='var' else []
                specs=[]
                for decl in declarations:
                    target=decl.get('id',{});init=decl.get('init')
                    if target.get('type')=='Identifier': specs.append((decl,[(None,target.get('name'),None)]));continue
                    if target.get('type')=='ArrayPattern' and isinstance(init,dict):
                        fields=parse_var_array(target)
                        if not fields: break
                        specs.append((decl,fields));continue
                    if target.get('type')!='ObjectPattern' or not isinstance(init,dict): break
                    fields=parse_var_object(target)
                    if not fields: break
                    specs.append((decl,fields))
                names=[name for _,fields in specs for name in var_pattern_names(fields)]
                if declarations and len(specs)==len(declarations) and any(name in global_bindings for name in names) and all(isinstance(name,str) and name not in params and name not in fn_names for name in names): allowed_var_shadows.add(id(item));var_shadow_patterns[id(item)]=specs
        pending=[nodes]
        while pending:
            part=pending.pop()
            if isinstance(part,list): pending.extend(part);continue
            if not isinstance(part,dict): continue
            if part.get('type')=='VariableDeclaration' and part.get('kind')=='var' and id(part) not in allowed_var_shadows:
                for declaration in part.get('declarations',[]):
                    bindings=[declaration.get('id',{})]
                    while bindings:
                        binding=bindings.pop()
                        if isinstance(binding,list): bindings.extend(binding);continue
                        if not isinstance(binding,dict): continue
                        if binding.get('type')=='Identifier' and binding.get('name') in global_bindings: fail('UNSUPPORTED_FEATURE','JavaScript standalone realm var shadowing')
                        bindings.extend(binding.values())
            pending.extend(part.values())
    if len(fn_names)!=len(set(fn_names)): fail('INVALID_PROGRAM','duplicate JavaScript function')
    if entry_name is None:
        if len(nodes)!=1: fail('UNSUPPORTED_FEATURE','JavaScript entry selection')
        entry_name=fn_names[0]
    if entry_name not in fn_names or set(helpers)!=set(fn_names)-{entry_name}: fail('UNRESOLVED_BINDING','JavaScript function signatures')
    if _identity_seed is not None and (not isinstance(_identity_seed,bytes) or len(_identity_seed)!=32): fail('INVALID_FORMAT','JavaScript graph identity seed')
    issued=set();counter=0
    def ident():
        nonlocal counter
        while True:
            if _identity_seed is None: x=secrets.token_hex(16)
            else:
                import hashlib
                counter+=1;x=hashlib.sha256(_identity_seed+counter.to_bytes(8,'big')).hexdigest()[:32]
                if x=='0'*32 or x in issued: fail('CONFLICT','JavaScript graph identity collision')
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None:
        if _identity_seed is None: program_id=ident()
        else:
            program_id=secrets.token_hex(16)
            while program_id=='0'*32: program_id=secrets.token_hex(16)
            issued.add(program_id)
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident();signatures={}
    for n in nodes:
        name=n['id']['name'];args,returns=entry_sig if name==entry_name else sig(helpers[name])
        if n.get('generator') and returns!='dynamic': fail('UNSUPPORTED_FEATURE','JavaScript generator signature return')
        if n.get('generator'):
            fixed=[p for p in n['params'] if p.get('type')!='RestElement']
            if len(fixed)!=len(args) or any(p.get('type')=='RestElement' for p in n['params'][:-1]): fail('UNSUPPORTED_FEATURE','JavaScript generator signature parameters')
        else:
            if len(n['params'])!=len(args) or any(x.get('type')!='Identifier' for x in n['params']): fail('UNSUPPORTED_FEATURE','JavaScript parameters')
            names=[p['name'] for p in n['params']]
            if len(names)!=len(set(names)) or set(names)&set(fn_names): fail('UNSUPPORTED_FEATURE','JavaScript target shadowing')
        signatures[name]=(ident(),args,returns)
    object_shapes={};object_fields={}
    pending_symbols=[tree];has_iterator_symbol=False;has_symbol_accessor=False;has_arbitrary_symbols=False;has_reflect_receiver=any(isinstance(binding,dict) and 'scriptProperty' in binding for binding in global_bindings.values());has_define_property=False;has_object_assign=False
    while pending_symbols:
        candidate=pending_symbols.pop()
        if isinstance(candidate,dict):
            if candidate.get('type')=='Identifier' and candidate.get('name')=='globalThis': has_reflect_receiver=True
            if candidate.get('type')=='ClassExpression': has_reflect_receiver=True
            if candidate.get('type')=='CallExpression' and candidate.get('callee',{}).get('type')=='Identifier' and candidate['callee'].get('name')=='Symbol': has_arbitrary_symbols=True
            if candidate.get('type')=='CallExpression' and candidate.get('callee',{}).get('type')=='MemberExpression' and candidate['callee'].get('object',{}).get('name')=='Reflect' and candidate['callee'].get('property',{}).get('name') in ('get','set'): has_reflect_receiver=True
            if candidate.get('type')=='CallExpression' and candidate.get('callee',{}).get('type')=='MemberExpression' and candidate['callee'].get('object',{}).get('name')=='Object' and candidate['callee'].get('property',{}).get('name')=='defineProperty': has_reflect_receiver=True;has_define_property=True
            if candidate.get('type')=='CallExpression' and candidate.get('callee',{}).get('type')=='MemberExpression' and candidate['callee'].get('object',{}).get('name')=='Object' and candidate['callee'].get('property',{}).get('name')=='assign': has_object_assign=True
            if candidate.get('type')=='MemberExpression' and candidate.get('object',{}).get('name')=='Symbol' and candidate.get('property',{}).get('name')=='iterator': has_iterator_symbol=True
            if candidate.get('type')=='Property' and candidate.get('computed') and candidate.get('kind') in ('get','set') and candidate.get('key',{}).get('type')=='MemberExpression' and candidate['key'].get('object',{}).get('name')=='Symbol' and candidate['key'].get('property',{}).get('name')=='iterator': has_symbol_accessor=True
            pending_symbols.extend(candidate.values())
        elif isinstance(candidate,list): pending_symbols.extend(candidate)
    def descriptor(kind):
        if kind=='symbol': return {'kind':'dynamic'}
        if kind=='jsuseriterator': return {'kind':'jsiterator'}
        if kind.startswith('object:'): return {'kind':'ref','nominal':kind[7:],'nullable':False}
        if kind=='text': return {'kind':'text','nullable':False}
        if kind.startswith('cell:'): return {'kind':'array','element':{'kind':'dynamic' if kind[5:] in ('text','jsobject','symbol','tdz-let','tdz-const') else kind[5:]},'nullable':False}
        if kind.startswith('array:'):
            _,element,_=kind.split(':');return {'kind':'array','element':{'kind':'dynamic' if element=='text' else element},'nullable':False}
        return {'kind':kind}
    def array_box(value,element,region):
        if element not in ('text','jsobject'): return value
        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});return boxed
    def array_unbox(value,element,region):
        if element not in ('text','jsobject'): return value
        unboxed=ident();region.append({'op':'dynamicUnbox','id':unboxed,'value':value,'type':descriptor(element)});return unboxed
    def dynamic_value(value,kind,region):
        if kind in ('dynamic','symbol'): return value
        if kind not in ('i32','f64','bigint','bool','text','jsobject'): fail('UNSUPPORTED_FEATURE','JavaScript dynamic value')
        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});return boxed
    def dynamic_number(value,region):
        # Closed primitive ToNumber profile. Unknown values are explicitly
        # outside this profile; they are not silently coerced.
        kinds=('i32','f64','bool','jsnull','jsundefined');tests=[]
        for kind in kinds:
            test=ident();region.append({'op':'dynamicIs','id':test,'value':value,'type':{'kind':kind}});tests.append(test)
        zero=ident();one=ident();nan=ident();region.extend([{'op':'f64','id':zero,'bits':'0000000000000000'},{'op':'f64','id':one,'bits':'3ff0000000000000'},{'op':'f64','id':nan,'bits':'7ff8000000000000'}])
        entries=[ident() for _ in kinds];arms=[ident() for _ in kinds];unsupported=ident();blocks=[]
        for i,test in enumerate(tests):
            blocks.append({'id':entries[i],'params':[],'body':[],'term':{'kind':'branch','condition':test,'trueTarget':arms[i],'trueArgs':[],'falseTarget':entries[i+1] if i+1<len(entries) else unsupported,'falseArgs':[]}})
        iv=ident();ivf=ident();blocks.append({'id':arms[0],'params':[],'body':[{'op':'dynamicUnbox','id':iv,'value':value,'type':{'kind':'i32'}},{'op':'i32ToF64','id':ivf,'value':iv}],'term':{'kind':'yield','value':ivf}})
        fv=ident();blocks.append({'id':arms[1],'params':[],'body':[{'op':'dynamicUnbox','id':fv,'value':value,'type':{'kind':'f64'}}],'term':{'kind':'yield','value':fv}})
        bv=ident();yes=ident();no=ident();blocks.extend([{'id':arms[2],'params':[],'body':[{'op':'dynamicUnbox','id':bv,'value':value,'type':{'kind':'bool'}}],'term':{'kind':'branch','condition':bv,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':one}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':zero}},{'id':arms[3],'params':[],'body':[],'term':{'kind':'yield','value':zero}},{'id':arms[4],'params':[],'body':[],'term':{'kind':'yield','value':nan}},{'id':unsupported,'params':[],'body':[{'op':'throw','type':'javascript.UnsupportedNumericCoercion'}],'term':{'kind':'yield','value':nan}}])
        blocks.sort(key=lambda block:block['id']);out=ident();region.append({'op':'cfg','id':out,'type':{'kind':'f64'},'entry':entries[0],'args':[],'blocks':blocks});return out
    def dynamic_numeric_arithmetic(left,right,operator,region):
        # ToNumeric evaluates each operand exactly once in source order.
        left_numeric=ident();right_numeric=ident();region.extend([{'op':'jsToNumeric','id':left_numeric,'value':left},{'op':'jsToNumeric','id':right_numeric,'value':right}]);left,right=left_numeric,right_numeric
        lb=ident();rb=ident();dummy=ident();region.extend([{'op':'dynamicIs','id':lb,'value':left,'type':{'kind':'bigint'}},{'op':'dynamicIs','id':rb,'value':right,'type':{'kind':'bigint'}},{'op':'jsUndefined','id':dummy}])
        entry,left_big,right_check,both,mixed_left,mixed_right,numeric=(ident() for _ in range(7))
        a=ident();b=ident();bigbody=[{'op':'dynamicUnbox','id':a,'value':left,'type':{'kind':'bigint'}},{'op':'dynamicUnbox','id':b,'value':right,'type':{'kind':'bigint'}}]
        if operator in ('/','%'): value=trunc_bigint_divmod(bigbody,ident,a,b,remainder=operator=='%')
        else: value=ident();bigbody.append({'op':{'+':'add','-':'sub','*':'mul'}[operator],'id':value,'left':a,'right':b})
        bigout=ident();bigbody.append({'op':'dynamicBox','id':bigout,'value':value})
        lbody=[{'op':'throw','type':'javascript.TypeError'}]
        rbody=[{'op':'throw','type':'javascript.TypeError'}]
        fa=ident();fb=ident();number=ident();numberout=ident();nbody=[{'op':'dynamicUnbox','id':fa,'value':left,'type':{'kind':'f64'}},{'op':'dynamicUnbox','id':fb,'value':right,'type':{'kind':'f64'}},{'op':{'+':'f64Add','-':'f64Sub','*':'f64Mul','/':'f64DivIEEE','%':'f64RemIEEE'}[operator],'id':number,'left':fa,'right':fb},{'op':'dynamicBox','id':numberout,'value':number}]
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':lb,'trueTarget':left_big,'trueArgs':[],'falseTarget':right_check,'falseArgs':[]}},{'id':left_big,'params':[],'body':[],'term':{'kind':'branch','condition':rb,'trueTarget':both,'trueArgs':[],'falseTarget':mixed_left,'falseArgs':[]}},{'id':right_check,'params':[],'body':[],'term':{'kind':'branch','condition':rb,'trueTarget':mixed_right,'trueArgs':[],'falseTarget':numeric,'falseArgs':[]}},{'id':both,'params':[],'body':bigbody,'term':{'kind':'yield','value':bigout}},{'id':mixed_left,'params':[],'body':lbody,'term':{'kind':'yield','value':dummy}},{'id':mixed_right,'params':[],'body':rbody,'term':{'kind':'yield','value':dummy}},{'id':numeric,'params':[],'body':nbody,'term':{'kind':'yield','value':numberout}}]
        blocks.sort(key=lambda block:block['id']);out=ident();region.append({'op':'cfg','id':out,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});return out
    def dynamic_update(value,operator,region):
        numeric=ident();is_big=ident();region.extend([{'op':'jsToNumeric','id':numeric,'value':value},{'op':'dynamicIs','id':is_big,'value':numeric,'type':{'kind':'bigint'}}])
        entry,yes,no,one=(ident() for _ in range(4));big,bb,small,sf,fb=(ident() for _ in range(5))
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_big,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'const','id':big,'type':{'kind':'bigint'},'value':'1'},{'op':'dynamicBox','id':bb,'value':big}],'term':{'kind':'yield','value':bb}},{'id':no,'params':[],'body':[{'op':'const','id':small,'type':{'kind':'i32'},'value':'1'},{'op':'i32ToF64','id':sf,'value':small},{'op':'dynamicBox','id':fb,'value':sf}],'term':{'kind':'yield','value':fb}}]
        blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':one,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks})
        return numeric,dynamic_numeric_arithmetic(numeric,one,'+' if operator=='++' else '-',region)
    def dynamic_bitwise(left,right,operator,region):
        ln=ident();rn=ident();lb=ident();rb=ident();dummy=ident()
        region.extend([{'op':'jsToNumeric','id':ln,'value':left},{'op':'jsToNumeric','id':rn,'value':right},{'op':'dynamicIs','id':lb,'value':ln,'type':{'kind':'bigint'}},{'op':'dynamicIs','id':rb,'value':rn,'type':{'kind':'bigint'}},{'op':'jsUndefined','id':dummy}])
        entry,left_big,right_check,both,mixed_left,mixed_right,numeric=(ident() for _ in range(7))
        a=ident();b=ident();bigbody=[{'op':'dynamicUnbox','id':a,'value':ln,'type':{'kind':'bigint'}},{'op':'dynamicUnbox','id':b,'value':rn,'type':{'kind':'bigint'}}]
        if operator=='>>>': bigbody.append({'op':'throw','type':'javascript.TypeError'});bigout=dummy
        else:
            value=bigint_shift_dynamic(bigbody,ident,a,b,'left' if operator=='<<' else 'right',reverse_negative=True) if operator in ('<<','>>') else bigint_bit_binary(bigbody,ident,a,b,{'&':'and','|':'or','^':'xor'}[operator])
            bigout=ident();bigbody.append({'op':'dynamicBox','id':bigout,'value':value})
        mixed=[{'op':'throw','type':'javascript.TypeError'}]
        fa,fb,ia,ib=(ident() for _ in range(4));nbody=[{'op':'dynamicUnbox','id':fa,'value':ln,'type':{'kind':'f64'}},{'op':'dynamicUnbox','id':fb,'value':rn,'type':{'kind':'f64'}},{'op':'jsToInt32','id':ia,'value':fa},{'op':'jsToInt32','id':ib,'value':fb}]
        if operator in ('<<','>>','>>>'):
            count=masked_shift_count(nbody,ident,ib,32);value=bit_shift(nbody,ident,ia,count,'i32',{'<<':'left','>>':'right','>>>':'unsignedRight'}[operator])
            if operator=='>>>': value=unsigned_i32_f64(nbody,ident,value)
        else: value=bit_binary(nbody,ident,ia,ib,'i32',{'&':'and','|':'or','^':'xor'}[operator])
        numberout=ident();nbody.append({'op':'dynamicBox','id':numberout,'value':value})
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':lb,'trueTarget':left_big,'trueArgs':[],'falseTarget':right_check,'falseArgs':[]}},{'id':left_big,'params':[],'body':[],'term':{'kind':'branch','condition':rb,'trueTarget':both,'trueArgs':[],'falseTarget':mixed_left,'falseArgs':[]}},{'id':right_check,'params':[],'body':[],'term':{'kind':'branch','condition':rb,'trueTarget':mixed_right,'trueArgs':[],'falseTarget':numeric,'falseArgs':[]}},{'id':both,'params':[],'body':bigbody,'term':{'kind':'yield','value':bigout}},{'id':mixed_left,'params':[],'body':mixed,'term':{'kind':'yield','value':dummy}},{'id':mixed_right,'params':[],'body':list(mixed),'term':{'kind':'yield','value':dummy}},{'id':numeric,'params':[],'body':nbody,'term':{'kind':'yield','value':numberout}}]
        blocks.sort(key=lambda block:block['id']);out=ident();region.append({'op':'cfg','id':out,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});return out
    def dynamic_addition(left,right,region):
        first=ident();second=ident();lt=ident();rt=ident()
        region.extend([{'op':'jsToPrimitive','id':first,'value':left},{'op':'jsToPrimitive','id':second,'value':right},{'op':'dynamicIs','id':lt,'value':first,'type':{'kind':'text','nullable':False}},{'op':'dynamicIs','id':rt,'value':second,'type':{'kind':'text','nullable':False}}])
        entry=ident();right_check=ident();strings=ident();numbers=ident()
        a=ident();b=ident();joined=ident();string_result=ident()
        string_body=[{'op':'jsPrimitiveToString','id':a,'value':first},{'op':'jsPrimitiveToString','id':b,'value':second},{'op':'concat','id':joined,'left':a,'right':b},{'op':'dynamicBox','id':string_result,'value':joined}]
        numeric_body=[];number_result=dynamic_numeric_arithmetic(first,second,'+',numeric_body)
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':lt,'trueTarget':strings,'trueArgs':[],'falseTarget':right_check,'falseArgs':[]}},{'id':right_check,'params':[],'body':[],'term':{'kind':'branch','condition':rt,'trueTarget':strings,'trueArgs':[],'falseTarget':numbers,'falseArgs':[]}},{'id':strings,'params':[],'body':string_body,'term':{'kind':'yield','value':string_result}},{'id':numbers,'params':[],'body':numeric_body,'term':{'kind':'yield','value':number_result}}]
        blocks.sort(key=lambda block:block['id']);out=ident();region.append({'op':'cfg','id':out,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});return out
    def property_key_value(value,kind,region):
        if kind=='text': return value
        if kind=='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript object property key conversion')
        boxed=dynamic_value(value,kind,region);out=ident();region.append({'op':'jsToPropertyKey','id':out,'value':boxed});return out
    def iterator_symbol(node,scope):
        return node.get('type')=='MemberExpression' and not node.get('computed') and not node.get('optional') and node.get('object',{}).get('type')=='Identifier' and node['object'].get('name')=='Symbol' and node.get('property',{}).get('name')=='iterator' and unshadowed_builtin('Symbol',scope)
    capture_work=[0]
    def captures_name(node,name):
        pending=[(node,False)]
        while pending:
            candidate,inside=pending.pop();capture_work[0]+=1
            if capture_work[0]>2000000: fail('RESOURCE_LIMIT','JavaScript closure analysis')
            if isinstance(candidate,dict):
                kind=candidate.get('type');inside=inside or kind in ('FunctionExpression','FunctionDeclaration','ArrowFunctionExpression')
                if inside and kind=='Identifier' and candidate.get('name')==name: return True
                pending.extend((value,inside) for value in candidate.values())
            elif isinstance(candidate,list): pending.extend((value,inside) for value in candidate)
        return False
    def forward_lexical_cells(items,scope,mutable,region):
        """Allocate observable lexical cells before closures which capture them."""
        declarations=[]
        for index,item in enumerate(items):
            if item.get('type')!='VariableDeclaration' or item.get('kind') not in ('let','const'): continue
            for decl in item.get('declarations',[]):
                name=decl.get('id',{}).get('name')
                if not isinstance(name,str): continue
                earlier=items[:index]+([decl.get('init')] if decl.get('init') is not None else [])+[x for x in items if x.get('type')=='FunctionDeclaration']
                if (decl.get('init') or {}).get('_classDeclaration') or any(captures_name(node,name) for node in earlier if node is not None): declarations.append((name,item['kind']))
        if len({name for name,_ in declarations})!=len(declarations): fail('UNSUPPORTED_FEATURE','duplicate forward lexical binding')
        for name,kind in declarations:
            if name in scope or name in signatures: fail('UNSUPPORTED_FEATURE','forward lexical shadowing')
            length,index,cell,flag,boxed=(ident() for _ in range(5));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':index,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'const','id':flag,'type':{'kind':'bool'},'value':False},{'op':'dynamicBox','id':boxed,'value':flag},{'op':'arrayStore','array':cell,'index':index,'value':boxed}]);scope[name]=(cell,'cell:tdz-'+kind);mutable[name]=kind=='let'
    def guard_lexical_cell(region,cell):
        index,boxed,ready,missing=(ident() for _ in range(4));region.extend([{'op':'const','id':index,'type':{'kind':'i32'},'value':'1'},{'op':'arrayLoad','id':boxed,'array':cell,'index':index},{'op':'dynamicUnbox','id':ready,'value':boxed,'type':{'kind':'bool'}},{'op':'not','id':missing,'value':ready},{'op':'if','condition':missing,'then':[{'op':'throw','type':'javascript.ReferenceError'}],'else':[]}])
    def safe_user_iterator_body(node):
        def expression_safe(x):
            if not isinstance(x,dict): return False
            kind=x.get('type')
            if kind in ('Literal','Identifier'): return True
            if kind=='UnaryExpression' and x.get('operator')=='!': return expression_safe(x.get('argument'))
            if kind in ('BinaryExpression','LogicalExpression') and x.get('operator') in ('===','!==','&&','||'): return expression_safe(x.get('left')) and expression_safe(x.get('right'))
            return False
        kind=node.get('type')
        if kind=='BlockStatement': return all(safe_user_iterator_body(x) for x in node.get('body',[]))
        if kind in ('EmptyStatement','BreakStatement','ContinueStatement'): return node.get('label') is None
        if kind=='ReturnStatement': return node.get('argument') is not None and expression_safe(node['argument'])
        if kind=='IfStatement': return expression_safe(node.get('test')) and safe_user_iterator_body(node.get('consequent',{})) and (node.get('alternate') is None or safe_user_iterator_body(node['alternate']))
        if kind=='ExpressionStatement':
            e=node.get('expression',{});return e.get('type')=='AssignmentExpression' and e.get('operator')=='=' and e.get('left',{}).get('type')=='Identifier' and expression_safe(e.get('right'))
        return False
    def guardable_user_iterator_body(node):
        kind=node.get('type')
        if kind=='BlockStatement': return all(guardable_user_iterator_body(x) for x in node.get('body',[]))
        if kind=='IfStatement': return guardable_user_iterator_body(node.get('consequent',{})) and (node.get('alternate') is None or guardable_user_iterator_body(node['alternate']))
        if kind in ('WhileStatement','DoWhileStatement','ForStatement','ForOfStatement','LabeledStatement'): return guardable_user_iterator_body(node.get('body',{}))
        if kind=='TryStatement':
            pieces=[node.get('block',{})]+([node['handler']['body']] if node.get('handler') else [])+([node['finalizer']] if node.get('finalizer') else [])
            return all(guardable_user_iterator_body(part) for part in pieces)
        if kind=='SwitchStatement': return all(guardable_user_iterator_body(part) for case in node.get('cases',[]) for part in case.get('consequent',[]))
        if kind in ('BreakStatement','ContinueStatement'): return node.get('label') is None or node['label'].get('type')=='Identifier'
        return kind in ('EmptyStatement','ExpressionStatement','VariableDeclaration','ThrowStatement','ReturnStatement')
    def iterator_body_needs_completion_guard(node):
        # Close after the entire body completion has unwound. In particular,
        # a failing iterator return() must not be caught by a guard that then
        # invokes that same return() a second time.
        pending=[node]
        while pending:
            part=pending.pop()
            if isinstance(part,dict):
                kind=part.get('type')
                if kind in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'): continue
                if kind in ('ReturnStatement','BreakStatement','ContinueStatement'): return True
                pending.extend(part.values())
            elif isinstance(part,list): pending.extend(part)
        return False
    def copy_object_data(target,source,region,*,define=False):
        symbol_iterator=ident();region.append({'op':'jsObjectSymbolKeys','id':symbol_iterator,'object':source})
        iterator=ident();item=ident();done=ident();test=ident();key=ident();field=ident();present=ident()
        region.append({'op':'jsObjectOwnStringKeys','id':iterator,'object':source})
        region.append({'op':'loop','state':[],'condition':[{'op':'jsIteratorNext','id':item,'iterator':iterator},{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':test,'value':done}],'test':test,'body':[{'op':'dynamicUnbox','id':key,'value':item,'type':descriptor('text')},{'op':'jsObjectPropertyIsEnumerable','id':present,'object':source,'key':item},{'op':'if','condition':present,'then':[{'op':'jsObjectGet','id':field,'object':source,'key':key},{'op':'jsObjectDefineData' if define else 'jsObjectSet','object':target,'key':key,'value':field}],'else':[]}],'next':[]})
        item_symbol=ident();done_symbol=ident();test_symbol=ident();present_symbol=ident();symbol_value=ident()
        region.append({'op':'loop','state':[],'condition':[{'op':'jsIteratorNext','id':item_symbol,'iterator':symbol_iterator},{'op':'jsIteratorDone','id':done_symbol,'iterator':symbol_iterator},{'op':'not','id':test_symbol,'value':done_symbol}],'test':test_symbol,'body':[{'op':'jsObjectPropertyIsEnumerable','id':present_symbol,'object':source,'key':item_symbol},{'op':'if','condition':present_symbol,'then':[{'op':'jsObjectGetSymbol','id':symbol_value,'object':source,'key':item_symbol},{'op':'jsObjectDefineSymbolData' if define else 'jsObjectSetSymbol','object':target,'key':item_symbol,'value':symbol_value}],'else':[]}],'next':[]})
    def copy_object_excluding(target,source,excluded,region):
        strings,symbols=(ident() for _ in range(2));region.extend([{'op':'jsObjectOwnStringKeys','id':strings,'object':source},{'op':'jsObjectSymbolKeys','id':symbols,'object':source}])
        for iterator in (strings,symbols):
            item,done,test,present,value=(ident() for _ in range(5))
            body=[{'op':'jsObjectPropertyIsEnumerable','id':present,'object':source,'key':item},{'op':'if','condition':present,'then':[{'op':'jsObjectGetProperty','id':value,'object':source,'key':item},{'op':'jsObjectDefinePropertyData','object':target,'key':item,'value':value}],'else':[]}]
            for key in reversed(excluded):
                same,different=(ident() for _ in range(2));body=[{'op':'jsStrictEqual','id':same,'left':item,'right':key},{'op':'not','id':different,'value':same},{'op':'if','condition':different,'then':body,'else':[]}]
            region.append({'op':'loop','state':[],'condition':[{'op':'jsIteratorNext','id':item,'iterator':iterator},{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':test,'value':done}],'test':test,'body':body,'next':[]})
    def copy_text_data(target,source,region,*,define=False):
        zero=ident();one=ident();length=ident();index=ident();last=ident();test=ident();item=ident();item_box=ident();key_box=ident();key=ident();next_index=ident()
        region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'length','id':length,'text':source},
            {'op':'loop','state':[{'id':index,'initial':zero,'result':last}],'condition':[{'op':'lt','id':test,'left':index,'right':length}],'test':test,'body':[{'op':'textUnitAt','id':item,'text':source,'index':index},{'op':'dynamicBox','id':item_box,'value':item},{'op':'dynamicBox','id':key_box,'value':index},{'op':'jsToPropertyKey','id':key,'value':key_box},{'op':'jsObjectDefineData' if define else 'jsObjectSet','object':target,'key':key,'value':item_box},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]}])
    def copy_array_data(target,source,element,region,*,define=False):
        if element not in ('i32','bool','text','dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript array spread element')
        zero=ident();one=ident();length=ident();index=ident();last=ident();test=ident();current=ident();present=ident();item=ident();boxed=ident();key_box=ident();key=ident();next_index=ident()
        body=[{'op':'arrayLoad','id':item,'array':source,'index':index}]
        value=item if element in ('text','dynamic') else boxed
        if element not in ('text','dynamic'): body.append({'op':'dynamicBox','id':boxed,'value':item})
        body.extend([{'op':'dynamicBox','id':key_box,'value':index},{'op':'jsToPropertyKey','id':key,'value':key_box},{'op':'jsObjectDefineData' if define else 'jsObjectSet','object':target,'key':key,'value':value}])
        region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayLength','id':length,'array':source},
            {'op':'loop','state':[{'id':index,'initial':zero,'result':last}],'condition':[{'op':'lt','id':test,'left':index,'right':length}],'test':test,'body':[{'op':'arrayLength','id':current,'array':source},{'op':'lt','id':present,'left':index,'right':current},{'op':'if','condition':present,'then':body,'else':[]},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]}])
    def nullish_literal(node,scope):
        return node.get('type')=='Literal' and node.get('raw')=='null' or node.get('type')=='Identifier' and node.get('name')=='undefined' and unshadowed_builtin('undefined',scope)
    def forward_accessor_field(prop):
        fn=prop.get('value',{});mode=prop.get('kind');params=fn.get('params',[]);body=fn.get('body',{}).get('body',[])
        if fn.get('type')!='FunctionExpression' or fn.get('async') or fn.get('generator') or len(body)!=1: fail('UNSUPPORTED_FEATURE','JavaScript accessor body')
        if mode=='get':
            if params or body[0].get('type')!='ReturnStatement': fail('UNSUPPORTED_FEATURE','JavaScript getter body')
            target=body[0].get('argument',{})
        else:
            if len(params)!=1 or params[0].get('type')!='Identifier' or body[0].get('type')!='ExpressionStatement': fail('UNSUPPORTED_FEATURE','JavaScript setter body')
            assignment=body[0].get('expression',{})
            if assignment.get('type')!='AssignmentExpression' or assignment.get('operator')!='=' or assignment.get('right',{}).get('type')!='Identifier' or assignment['right'].get('name')!=params[0]['name']: fail('UNSUPPORTED_FEATURE','JavaScript setter body')
            target=assignment.get('left',{})
        if target.get('type')!='MemberExpression' or target.get('optional') or target.get('object',{}).get('type')!='ThisExpression': fail('UNSUPPORTED_FEATURE','JavaScript accessor receiver')
        member=target.get('property',{})
        field=member.get('name') if not target.get('computed') and member.get('type')=='Identifier' else member.get('value') if target.get('computed') and member.get('type')=='Literal' and isinstance(member.get('value'),str) else None
        if not isinstance(field,str): fail('UNSUPPORTED_FEATURE','JavaScript accessor forwarding field')
        return field
    def js_property_key(node,region,scope,depth):
        prop=node.get('property',{})
        if node.get('computed'):
            value,kind=expression(prop,region,scope,depth+1)
            return property_key_value(value,kind,region)
        if prop.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript property key')
        raw=prop['name'].encode('utf-16-le','surrogatepass');value=ident();region.append({'op':'text','id':value,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]});return value
    def object_property_key(node,region,scope,depth):
        if not node.get('computed'): return js_property_key(node,region,scope,depth),'text'
        value,kind=expression(node.get('property',{}),region,scope,depth+1)
        if kind=='symbol': return value,'symbol'
        if kind=='dynamic':
            key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':value});return key,'property'
        return property_key_value(value,kind,region),'text'
    def unshadowed_builtin(name,scope):
        if name in scope or name in signatures or name in global_bindings: return False
        pending=[fn['body']]+fn['params']
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('type')=='VariableDeclarator' and item.get('id',{}).get('name')==name: return False
                if item.get('type')=='Identifier' and item in fn['params'] and item.get('name')==name: return False
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        return True
    def array_member(node,scope,region,base_value=None,depth=0):
        base=node.get('object',{});prop=node.get('property',{})
        array,kind=base_value if base_value is not None else expression(base,region,scope,depth+1)
        if node.get('optional') or not kind.startswith('array:'): fail('UNSUPPORTED_FEATURE','JavaScript array receiver')
        _,element,minimum=kind.split(':')
        if node.get('computed') is not True or prop.get('type')!='Literal' or type(prop.get('value')) is not int or not 0<=prop['value']<int(minimum): fail('UNSUPPORTED_FEATURE','JavaScript array index may be absent')
        index=ident();region.append({'op':'const','id':index,'type':{'kind':'i32'},'value':str(prop['value'])});return array,element,index
    def object_member(node,scope,region,base_value=None,depth=0):
        base=node.get('object',{});prop=node.get('property',{})
        value,kind=base_value if base_value is not None else expression(base,region,scope,depth+1)
        if node.get('optional') or not kind.startswith('object:'): fail('UNSUPPORTED_FEATURE','JavaScript object receiver')
        if node.get('computed') is True and prop.get('type')=='Literal' and isinstance(prop.get('value'),str): name=prop['value']
        elif node.get('computed') is False and prop.get('type')=='Identifier': name=prop['name']
        else: fail('UNSUPPORTED_FEATURE','JavaScript object property')
        fields=object_fields[kind[7:]]
        if name not in fields: fail('UNSUPPORTED_FEATURE','JavaScript object property may be absent')
        return value,name,fields[name]
    def object_global(value,kind,node,region,scope):
        if kind=='dynamic' and node.get('type')=='Identifier' and node.get('name') not in scope and global_bindings.get(node.get('name'),{}).get('objectOnly') is True:
            obj=ident();region.append({'op':'jsRequireObject','id':obj,'value':value});return obj,'jsobject'
        return value,kind
    def truthy(value,kind,region):
        if kind=='bool': return value
        if kind=='symbol': result=ident();region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':True});return result
        if kind in ('bigint','f64'): value=dynamic_value(value,kind,region);kind='dynamic'
        if kind=='dynamic':
            result=ident();region.append({'op':'jsTruthy','id':result,'value':value});return result
        if kind=='jsobject':
            result=ident();region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':True});return result
        if kind.startswith(('array:','object:')):
            result=ident();region.append({'op':'const','id':result,'type':{'kind':'bool'},'value':True});return result
        if kind=='text':
            length=ident();region.append({'op':'length','id':length,'text':value});value=length;kind='i32'
        if kind=='i32':
            zero=ident();empty=ident();result=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'eq','id':empty,'left':value,'right':zero},{'op':'not','id':result,'value':empty}]);return result
        fail('UNSUPPORTED_FEATURE','JavaScript truthiness')
    def safe_array_removal(fn):
        pending=[fn['body']];removals=0
        while pending:
            item=pending.pop()
            if isinstance(item,dict):
                if item.get('type') in ('WhileStatement','ForStatement','ForOfStatement','ForInStatement','DoWhileStatement') or item.get('type')=='MemberExpression' and item.get('computed'): fail('UNSUPPORTED_FEATURE','JavaScript array length proof')
                target=item.get('callee',{}) if item.get('type')=='CallExpression' else {}
                if target.get('type')=='MemberExpression' and not target.get('computed') and target.get('property',{}).get('name') in ('pop','shift','splice'): removals+=1
                pending.extend(item.values())
            elif isinstance(item,list): pending.extend(item)
        if removals!=1: fail('UNSUPPORTED_FEATURE','JavaScript array length proof')
    def arguments_property_key(node,region,scope,depth,*,defer=False):
        if node.get('optional'): fail('UNSUPPORTED_FEATURE','optional JavaScript arguments property')
        prop=node.get('property',{});raw=prop.get('value') if node.get('computed') and prop.get('type')=='Literal' else prop.get('name') if not node.get('computed') and prop.get('type')=='Identifier' else None
        if type(raw) is int and raw>=0 or isinstance(raw,str) and raw not in ('caller','__proto__'):
            units=str(raw).encode('utf-16-le','surrogatepass');key=ident();region.append({'op':'text','id':key,'units':[units[i]|units[i+1]<<8 for i in range(0,len(units),2)]});key=dynamic_value(key,'text',region);return (key,False) if defer else key
        if node.get('computed') and not (isinstance(raw,str) and raw in ('caller','__proto__')):
            value,kind=expression(prop,region,scope,depth+1)
            value=dynamic_value(value,kind,region)
            if defer: return value,True
            key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':value});return key
        fail('UNSUPPORTED_FEATURE','JavaScript arguments object property')
    def prepare_static_block(items,outer_scope):
        names=[];pending=list(items)
        while pending:
            part=pending.pop()
            if isinstance(part,list): pending.extend(part);continue
            if not isinstance(part,dict): continue
            if part.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): continue
            if part.get('type')=='VariableDeclaration' and part.get('kind')=='var':
                for declaration in part.get('declarations',[]):
                    target=declaration.get('id',{})
                    if target.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript static var pattern')
                    if target['name'] not in names: names.append(target['name'])
            pending.extend(part.values())
        if any(name in outer_scope or name in signatures for name in names): fail('UNSUPPORTED_FEATURE','JavaScript static var shadow')
        def rewrite_statement(item,depth=0):
            if depth>64: fail('RESOURCE_LIMIT','JavaScript static block depth')
            if not isinstance(item,dict): fail('INVALID_FORMAT','JavaScript static block statement')
            kind=item.get('type');out=copy.copy(item)
            if kind=='VariableDeclaration' and item.get('kind')=='var':
                return [{'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':decl['id'],'right':decl['init']}} for decl in item.get('declarations',[]) if decl.get('init') is not None]
            def one(node):
                rewritten=rewrite_statement(node,depth+1)
                return rewritten[0] if len(rewritten)==1 else {'type':'BlockStatement','body':rewritten}
            if kind=='BlockStatement': out['body']=[node for child in item.get('body',[]) for node in rewrite_statement(child,depth+1)]
            elif kind=='IfStatement':
                out['consequent']=one(item['consequent'])
                if item.get('alternate') is not None: out['alternate']=one(item['alternate'])
            elif kind in ('WhileStatement','DoWhileStatement','ForStatement','ForOfStatement','ForInStatement'):
                if kind in ('ForOfStatement','ForInStatement') and item.get('left',{}).get('type')=='VariableDeclaration' and item['left'].get('kind')=='var': fail('UNSUPPORTED_FEATURE','JavaScript static var iteration binding')
                if kind=='ForStatement' and isinstance(item.get('init'),dict) and item['init'].get('type')=='VariableDeclaration' and item['init'].get('kind')=='var':
                    updates=rewrite_statement(item['init'],depth+1)
                    if len(updates)>1: fail('UNSUPPORTED_FEATURE','JavaScript static var for initializer')
                    out['init']=updates[0]['expression'] if updates else None
                out['body']=one(item['body'])
            elif kind=='TryStatement':
                out['block']=one(item['block'])
                if item.get('handler') is not None: out['handler']=dict(item['handler'],body=one(item['handler']['body']))
                if item.get('finalizer') is not None: out['finalizer']=one(item['finalizer'])
            return [out]
        prefix=[{'type':'VariableDeclaration','kind':'let','declarations':[{'type':'VariableDeclarator','id':{'type':'Identifier','name':name},'init':None} for name in names]}] if names else []
        return prefix+[node for item in items for node in rewrite_statement(item)],names
    class_field_frames={}
    def emit_private_member(receiver,private_key,spec,region,field_scope):
        token=field_scope[private_key][0]
        if spec['_privateKind']=='method':
            zero,value=(ident() for _ in range(2));region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':value,'array':field_scope[spec['method']][0],'index':zero},{'op':'jsPrivateDefine','object':receiver,'name':token,'value':value,'kind':'method'}])
        else:
            zero,getter,setter=(ident() for _ in range(3));region.append({'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'})
            for mode,output in (('get',getter),('set',setter)):
                cell=spec.get(mode)
                if cell is None: region.append({'op':'jsUndefined','id':output})
                else: region.append({'op':'arrayLoad','id':output,'array':field_scope[cell][0],'index':zero})
            region.append({'op':'jsPrivateAccessorDefine','object':receiver,'name':token,'getter':getter,'setter':setter})
    def emit_instance_fields(fields,region,field_scope,depth):
        for name,initializer,private_key in fields:
            receiver=ident();region.append({'op':'jsClassThis','id':receiver})
            if isinstance(initializer,dict) and initializer.get('_privateKind'):
                emit_private_member(receiver,private_key,initializer,region,field_scope);continue
            if initializer is None: value=ident();region.append({'op':'jsUndefined','id':value})
            else: value,kind=expression(initializer,region,field_scope,depth+1);value=dynamic_value(value,kind,region)
            if private_key is not None:
                if private_key not in field_scope: fail('UNRESOLVED_BINDING','JavaScript private field')
                region.append({'op':'jsPrivateDefine','object':receiver,'name':field_scope[private_key][0],'value':value,'kind':'field'})
            else:
                obj=ident();region.append({'op':'jsPropertyBase','id':obj,'value':receiver})
                if name.startswith('@classKey:') and name in field_scope: key_box=field_scope[name][0]
                else:
                    key,key_box=(ident() for _ in range(2));raw=name.encode('utf-16-le','surrogatepass');region.extend([{'op':'text','id':key,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'dynamicBox','id':key_box,'value':key}])
                region.append({'op':'jsObjectDefinePropertyData','object':obj,'key':key_box,'value':value})
    def tagged_arguments(node,site,region,scope,depth):
        quasi=node.get('quasi',{});parts=quasi.get('quasis');substitutions=quasi.get('expressions')
        if quasi.get('type')!='TemplateLiteral' or not isinstance(parts,list) or not isinstance(substitutions,list) or len(parts)!=len(substitutions)+1 or len(substitutions)>63: fail('INVALID_FORMAT','JavaScript tagged template')
        def units(text):
            encoded=text.encode('utf-16-le','surrogatepass');return [encoded[i]|encoded[i+1]<<8 for i in range(0,len(encoded),2)]
        raw=[];cooked=[]
        for part in parts:
            values=part.get('value',{}) if isinstance(part,dict) else {};raw_part=values.get('raw');cooked_part=values.get('cooked')
            if not isinstance(raw_part,str) or cooked_part is not None and not isinstance(cooked_part,str): fail('INVALID_FORMAT','JavaScript tagged template element')
            raw.append(units(raw_part));cooked.append(None if cooked_part is None else units(cooked_part))
        template=ident();region.append({'op':'jsTemplateObject','id':template,'site':site,'raw':raw,'cooked':cooked});args=[template]
        for part in substitutions:
            value,kind=expression(part,region,scope,depth+1);args.append(dynamic_value(value,kind,region))
        return args
    def expression(node,region,scope,depth=0):
        nonlocal returns, allowed_decls, fn_strict, mutable, captured_mutables, lexical_names
        if depth>64: fail('RESOURCE_LIMIT','JavaScript expression depth')
        k=node.get('type')
        if k=='NewExpression' and any(arg.get('type')=='SpreadElement' for arg in node.get('arguments',[])):
            # Build the argument list after resolving the constructor, just as
            # ordinary spread calls do; invoke the intrinsic independently of
            # a user-replaced global Reflect binding.
            constructor,kind=expression(node.get('callee',{}),region,scope,depth+1);constructor=dynamic_value(constructor,kind,region)
            arguments=node.get('arguments',[])
            if len(arguments)>1000: fail('RESOURCE_LIMIT','JavaScript constructor spread arguments')
            array_node={'type':'ArrayExpression','elements':arguments};dynamic_literal_ids.add(id(array_node));array,kind=expression(array_node,region,scope,depth+1);array=dynamic_value(array,kind,region)
            intrinsic,receiver,result=(ident() for _ in range(3));region.extend([{'op':'jsIntrinsicCallable','id':intrinsic,'name':'Reflect.construct'},{'op':'jsUndefined','id':receiver},{'op':'jsCallBuiltin','id':result,'function':intrinsic,'receiver':receiver,'args':[constructor,array]}]);return result,'dynamic'
        if k=='CallExpression' and node.get('callee',{}).get('type')=='ChainExpression':
            return expression(dict(node['callee'],_continuationCall=node),region,scope,depth+1)
        if k=='CallExpression' and any(arg.get('type')=='SpreadElement' for arg in node.get('arguments',[])):
            callee=node.get('callee',{});special=callee.get('type')=='Super' or callee.get('type')=='MemberExpression' and (callee.get('object',{}).get('type')=='Super' or callee.get('property',{}).get('type')=='PrivateIdentifier')
            if not special: return expression({'type':'ChainExpression','expression':node},region,scope,depth+1)
        if k=='ChainExpression':
            # Build each optional segment inside the preceding segment's live
            # branch. A member keeps its original receiver for a later call.
            segments=[]
            def chain_parts(part,level=0):
                if level>64: fail('RESOURCE_LIMIT','JavaScript optional chain depth')
                if part.get('type')=='MemberExpression':
                    base=chain_parts(part['object'],level+1);segments.append(('member',part));return base
                if part.get('type')=='CallExpression':
                    base=chain_parts(part['callee'],level+1);segments.append(('call',part));return base
                return part
            root=chain_parts(node.get('expression',{}))
            if not segments: fail('UNSUPPORTED_FEATURE','JavaScript optional chain form')
            if root.get('type')=='ChainExpression' and segments[0][0]=='call':
                if len(segments)!=1 or node.get('_continuationCall') is not None: fail('UNSUPPORTED_FEATURE','nested optional call receiver')
                return expression(dict(root,_continuationCall=segments[0][1]),region,scope,depth+1)
            current,kind=expression(root,region,scope,depth+1)
            def invoke(current,kind,receiver,call_part,target):
                function=dynamic_value(current,kind,target)
                this_value=receiver
                if this_value is None: this_value=ident();target.append({'op':'jsUndefined','id':this_value})
                arguments=call_part.get('arguments',[])
                if call_part.get('_templateNode') is not None:
                    args=tagged_arguments(call_part['_templateNode'],call_part['_templateSite'],target,scope,depth+1);result=ident();target.append({'op':'jsCall','id':result,'function':function,'receiver':this_value,'args':args})
                elif any(arg.get('type')=='SpreadElement' for arg in arguments):
                    # Build the argument list through the same iterator path
                    # as array spread, then invoke the immutable intrinsic.
                    array_node={'type':'ArrayExpression','elements':arguments};dynamic_literal_ids.add(id(array_node))
                    array,array_type=expression(array_node,target,scope,depth+1);array=dynamic_value(array,array_type,target)
                    intrinsic,undefined,result=(ident() for _ in range(3));target.extend([{'op':'jsIntrinsicCallable','id':intrinsic,'name':'Reflect.apply'},{'op':'jsUndefined','id':undefined},{'op':'jsCallBuiltin','id':result,'function':intrinsic,'receiver':undefined,'args':[function,this_value,array]}])
                else:
                    args=[]
                    for arg in arguments:
                        value,value_type=expression(arg,target,scope,depth+1);args.append(dynamic_value(value,value_type,target))
                    result=ident();target.append({'op':'jsCall','id':result,'function':function,'receiver':this_value,'args':args})

                return result
            continuation=node.get('_continuationCall')
            def continue_call(current,kind,receiver,target):
                if not continuation.get('optional'): return invoke(current,kind,receiver,continuation,target)
                if kind!='dynamic': return invoke(current,kind,receiver,continuation,target)
                is_null,is_undefined,equal,condition=(ident() for _ in range(4));target.extend([{'op':'dynamicIs','id':is_null,'value':current,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':is_undefined,'value':current,'type':{'kind':'jsundefined'}},{'op':'eq','id':equal,'left':is_null,'right':is_undefined},{'op':'not','id':condition,'value':equal}])
                called=[];value=invoke(current,kind,receiver,continuation,called);missing=ident();entry,yes,no,result=(ident() for _ in range(4))
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'jsUndefined','id':missing}],'term':{'kind':'yield','value':missing}},{'id':no,'params':[],'body':called,'term':{'kind':'yield','value':value}}]
                blocks.sort(key=lambda block:block['id']);target.append({'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});return result
            def chain_segment(index,current,kind,receiver,body):
                if index==len(segments):
                    return continue_call(current,kind,receiver,body) if continuation is not None else dynamic_value(current,kind,body)
                segment,part=segments[index]
                def apply(target):
                    if segment=='member':
                        temporary='@optional:'+ident();local=dict(scope);local[temporary]=(current,kind)
                        dereference=dict(part,optional=False,object={'type':'Identifier','name':temporary})
                        value,value_type=expression(dereference,target,local,depth+1)
                        this_value=dynamic_value(current,kind,target)
                        return chain_segment(index+1,value,value_type,this_value,target)
                    result=invoke(current,kind,receiver,part,target)
                    return chain_segment(index+1,result,'dynamic',None,target)
                if not part.get('optional'): return apply(body)
                condition=ident()
                if kind=='dynamic':
                    is_null,is_undefined,equal=(ident() for _ in range(3));body.extend([{'op':'dynamicIs','id':is_null,'value':current,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':is_undefined,'value':current,'type':{'kind':'jsundefined'}},{'op':'eq','id':equal,'left':is_null,'right':is_undefined},{'op':'not','id':condition,'value':equal}])
                else: body.append({'op':'const','id':condition,'type':{'kind':'bool'},'value':False})
                present=[];value=apply(present);missing=ident();missing_body=[{'op':'jsUndefined','id':missing}];missing_value=continue_call(missing,'dynamic',None,missing_body) if continuation is not None else missing;entry,yes,no,result=(ident() for _ in range(4))
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':missing_body,'term':{'kind':'yield','value':missing_value}},{'id':no,'params':[],'body':present,'term':{'kind':'yield','value':value}}]
                blocks.sort(key=lambda block:block['id']);body.append({'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});return result
            return chain_segment(0,current,kind,None,region),'dynamic'
        if k=='AssignmentExpression' and node.get('operator') in ('+=','-=','*=','/=','%=','**=','<<=','>>=','>>>=','&=','|=','^=') and node.get('left',{}).get('type')=='Identifier':
            target=node.get('left',{})
            rewritten={'type':'AssignmentExpression','operator':'=','left':target,'right':{'type':'BinaryExpression','operator':node['operator'][:-1],'left':target,'right':node['right']}}
            return expression(rewritten,region,scope,depth+1)
        if k=='SequenceExpression':
            parts=node.get('expressions')
            if not isinstance(parts,list) or not parts or len(parts)>4096: fail('UNSUPPORTED_FEATURE','JavaScript sequence expression')
            for part in parts: value,kind=expression(part,region,scope,depth+1)
            return value,kind
        if k=='UpdateExpression' and node.get('operator') in ('++','--') and node.get('argument',{}).get('type')=='Identifier':
            target=node['argument'];name=target['name'];binding=scope.get(name)
            if binding is not None and (not binding[1].startswith('cell:') or not mutable.get(name,False)): fail('UNSUPPORTED_FEATURE','JavaScript local update binding')
            if binding is None and name not in global_bindings: fail('UNRESOLVED_BINDING','JavaScript update binding')
            old,kind=expression(target,region,scope,depth+1)
            if kind=='dynamic': old,value=dynamic_update(old,node['operator'],region)
            elif kind in ('f64','bigint'):
                one=ident();region.append({'op':'const','id':one,'type':{'kind':'bigint' if kind=='bigint' else 'i32'},'value':'1'})
                if kind=='f64': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':one});one=converted
                value=ident();region.append({'op':('add' if node['operator']=='++' else 'sub') if kind=='bigint' else ('f64Add' if node['operator']=='++' else 'f64Sub'),'id':value,'left':old,'right':one})
            else: fail('UNSUPPORTED_FEATURE','JavaScript local update binding type')
            temp='@update-value:'+ident();local=dict(scope);local[temp]=(value,kind);local_mutable=dict(mutable);local_mutable[temp]=False
            source={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':target,'right':{'type':'Identifier','name':temp}}};region.extend(statements([source],local,local_mutable,depth+1))
            return (value if node.get('prefix') else old),kind
        if (k=='AssignmentExpression' and node.get('operator') in ('=','+=','-=','*=','/=','%=','**=','<<=','>>=','>>>=','&=','|=','^=') and node.get('left',{}).get('type')=='MemberExpression') or (k=='UpdateExpression' and node.get('operator') in ('++','--') and node.get('argument',{}).get('type')=='MemberExpression'):
            target=node['left'] if k=='AssignmentExpression' else node['argument'];base=target.get('object',{});prop=target.get('property',{})
            private_key='@private:'+prop.get('name','') if prop.get('type')=='PrivateIdentifier' else None;super_target=base.get('type')=='Super'
            if target.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript property assignment expression reference')
            if super_target:
                if '@home' not in scope or '@this' not in scope: fail('UNSUPPORTED_FEATURE','JavaScript super update reference')
                receiver,receiver_kind=scope['@this'];receiver=dynamic_value(receiver,receiver_kind,region)
                if target.get('computed'): key,key_kind=expression(prop,region,scope,depth+1)
                else: key=js_property_key(target,region,scope,depth+1);key_kind='text'
                key=dynamic_value(key,key_kind,region)
            else:
                receiver,receiver_kind=expression(base,region,scope,depth+1);receiver=dynamic_value(receiver,receiver_kind,region)
                if private_key:
                    if private_key not in scope: fail('UNSUPPORTED_FEATURE','JavaScript private update reference')
                else:
                    if target.get('computed'): key,key_kind=expression(prop,region,scope,depth+1)
                    else: key=js_property_key(target,region,scope,depth+1);key_kind='text'
                    key=dynamic_value(key,key_kind,region)
            # Assignment resolves the property key after evaluating its RHS;
            # update reads the reference first, then performs ToNumeric once.
            if k=='AssignmentExpression' and node['operator']=='=':
                value,value_kind=expression(node['right'],region,scope,depth+1);result=value;result_kind=value_kind;value=dynamic_value(value,value_kind,region)
            if not private_key: raw_reference_key=key
            if not private_key and not super_target:
                obj=ident();converted=ident();region.extend([{'op':'jsPropertyBase','id':obj,'value':receiver},{'op':'jsToPropertyKeyValue','id':converted,'value':key}]);key=converted
            elif super_target:
                converted=ident();region.append({'op':'jsToPropertyKeyValue','id':converted,'value':key});key=converted
            if k=='AssignmentExpression' and node['operator']!='=':
                old=ident()
                if private_key: region.append({'op':'jsPrivateGet','id':old,'object':receiver,'name':scope[private_key][0]})
                elif super_target: region.append({'op':'jsSuperGet','id':old,'home':scope['@home'][0],'receiver':receiver,'key':key})
                else: region.append({'op':'jsObjectGetPropertyReceiver','id':old,'object':obj,'key':key,'receiver':receiver})
                temp='@compound-old:'+ident();local=dict(scope);local[temp]=(old,'dynamic')
                calculation={'type':'BinaryExpression','operator':node['operator'][:-1],'left':{'type':'Identifier','name':temp},'right':node['right']}
                value,value_kind=expression(calculation,region,local,depth+1);result=value;result_kind=value_kind;value=dynamic_value(value,value_kind,region)
            if k=='UpdateExpression':
                old=ident()
                if private_key: region.append({'op':'jsPrivateGet','id':old,'object':receiver,'name':scope[private_key][0]})
                elif super_target: region.append({'op':'jsSuperGet','id':old,'home':scope['@home'][0],'receiver':receiver,'key':key})
                else: region.append({'op':'jsObjectGetPropertyReceiver','id':old,'object':obj,'key':key,'receiver':receiver})
                numeric,value=dynamic_update(old,node['operator'],region);result=value if node.get('prefix') else numeric;result_kind='dynamic'
            if private_key: region.append({'op':'jsPrivateSet','object':receiver,'name':scope[private_key][0],'value':value})
            else:
                if k=='UpdateExpression' or node.get('operator')!='=':
                    key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':raw_reference_key})
                applied=ident();region.append({'op':'jsSuperSet' if super_target else 'jsObjectSetPropertyReceiver','id':applied,'home' if super_target else 'object':scope['@home'][0] if super_target else obj,'receiver':receiver,'key':key,'value':value})
                if fn_strict or super_target:
                    failed=ident();region.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
            return result,result_kind
        if k=='AssignmentExpression' and node.get('operator')=='=' and node.get('left',{}).get('type')=='Identifier':
            target=node['left'];name=target['name'];binding=scope.get(name)
            if binding is not None and not binding[1].startswith('cell:'):
                fail('UNSUPPORTED_FEATURE','JavaScript assignment expression requires captured or global binding')
            if binding is None and name not in global_bindings: fail('UNRESOLVED_BINDING','JavaScript assignment expression binding')
            value,kind=expression(node['right'],region,scope,depth+1)
            expected=(binding[1][5:] if binding is not None else global_bindings[name]['kind'])
            if expected in ('tdz-let','tdz-const'): expected='dynamic'
            if expected=='dynamic': value=dynamic_value(value,kind,region);kind='dynamic'
            elif expected=='f64' and kind=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value,kind=converted,'f64'
            if kind!=expected: fail('UNSUPPORTED_FEATURE','JavaScript assignment expression type change')
            temp='@assignment-value:'+ident();local=dict(scope);local[temp]=(value,kind);local_mutable=dict(mutable);local_mutable[temp]=False
            source={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':target,'right':{'type':'Identifier','name':temp}}}
            region.extend(statements([source],local,local_mutable,depth+1));return value,kind
        if k=='AssignmentExpression' and node.get('operator') in ('&&=','||=','??='):
            target=node.get('left',{});operator=node['operator'];write_scope=dict(scope);write=[];assign_name=None;local_kind=None;private_key=None;super_target=False;object_target=False
            # A conditional RHS may not mutate another unboxed local without an
            # explicit join for that local. Cells and globals retain identity.
            pending=[node.get('right')]
            while pending:
                part=pending.pop()
                if isinstance(part,dict):
                    if part.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassExpression'): continue
                    if part.get('type') in ('AssignmentExpression','UpdateExpression'):
                        assigned=part.get('left',part.get('argument',{}));name=assigned.get('name') if isinstance(assigned,dict) and assigned.get('type')=='Identifier' else None
                        if name in scope and not scope[name][1].startswith('cell:'): fail('UNSUPPORTED_FEATURE','JavaScript logical RHS local state')
                    pending.extend(part.values())
                elif isinstance(part,list): pending.extend(part)
            if target.get('type')=='Identifier':
                assign_name=target['name'];current,current_kind=expression(target,region,scope,depth+1)
                if assign_name in scope:
                    if not mutable.get(assign_name,False): fail('UNSUPPORTED_FEATURE','JavaScript logical assignment immutable binding')
                    local_kind=scope[assign_name][1]
                    if not local_kind.startswith('cell:') and not node.get('_statementLogical'): fail('UNSUPPORTED_FEATURE','JavaScript logical expression requires captured or global binding')
                elif assign_name not in global_bindings: fail('UNRESOLVED_BINDING','JavaScript logical assignment binding')
            elif target.get('type')=='MemberExpression' and not target.get('optional'):
                base=target.get('object',{});prop=target.get('property',{});super_target=base.get('type')=='Super'
                if super_target:
                    if '@home' not in scope or '@this' not in scope: fail('UNSUPPORTED_FEATURE','JavaScript logical super assignment')
                    receiver,receiver_kind=scope['@this'];receiver=dynamic_value(receiver,receiver_kind,region)
                    if target.get('computed'): key,key_kind=expression(prop,region,scope,depth+1)
                    else: key=js_property_key(target,region,scope,depth+1);key_kind='text'
                    raw_reference_key=dynamic_value(key,key_kind,region);key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':raw_reference_key})
                    current=ident();region.append({'op':'jsSuperGet','id':current,'home':scope['@home'][0],'receiver':receiver,'key':key})
                else:
                    receiver,receiver_kind=expression(base,region,scope,depth+1);receiver=dynamic_value(receiver,receiver_kind,region)
                    if prop.get('type')=='PrivateIdentifier':
                        private_key='@private:'+prop['name']
                        if private_key not in scope: fail('UNSUPPORTED_FEATURE','JavaScript logical private assignment')
                        current=ident();region.append({'op':'jsPrivateGet','id':current,'object':receiver,'name':scope[private_key][0]})
                    else:
                        if target.get('computed'): key,key_kind=expression(prop,region,scope,depth+1)
                        else: key=js_property_key(target,region,scope,depth+1);key_kind='text'
                        obj=ident();region.append({'op':'jsPropertyBase','id':obj,'value':receiver});raw_reference_key=dynamic_value(key,key_kind,region);converted=ident();region.append({'op':'jsToPropertyKeyValue','id':converted,'value':raw_reference_key});key=converted
                        current=ident();region.append({'op':'jsObjectGetPropertyReceiver','id':current,'object':obj,'key':key,'receiver':receiver});object_target=True
                current_kind='dynamic'
            else: fail('UNSUPPORTED_FEATURE','JavaScript logical assignment target')
            current_dynamic=dynamic_value(current,current_kind,region)
            if operator=='??=':
                is_null,is_undefined,equal,condition=(ident() for _ in range(4));region.extend([{'op':'dynamicIs','id':is_null,'value':current_dynamic,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':is_undefined,'value':current_dynamic,'type':{'kind':'jsundefined'}},{'op':'eq','id':equal,'left':is_null,'right':is_undefined},{'op':'not','id':condition,'value':equal}])
            else:
                condition=ident();region.append({'op':'jsTruthy','id':condition,'value':current_dynamic})
                if operator=='||=': inverted=ident();region.append({'op':'not','id':inverted,'value':condition});condition=inverted
            value,value_kind=expression(node['right'],write,write_scope,depth+1)
            if assign_name is not None:
                if current_kind=='dynamic': value=dynamic_value(value,value_kind,write);value_kind='dynamic'
                elif current_kind=='f64' and value_kind=='i32': converted=ident();write.append({'op':'i32ToF64','id':converted,'value':value});value,value_kind=converted,'f64'
                if value_kind!=current_kind: fail('UNSUPPORTED_FEATURE','JavaScript logical assignment type change')
                result_kind=current_kind
                if local_kind is None or local_kind.startswith('cell:'):
                    temporary='@logical-value:'+ident();write_scope[temporary]=(value,value_kind);write_mutable=dict(mutable);write_mutable[temporary]=False
                    source={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':target,'right':{'type':'Identifier','name':temporary}}};write.extend(statements([source],write_scope,write_mutable,depth+1))
            else:
                value=dynamic_value(value,value_kind,write);current=current_dynamic;result_kind='dynamic'
                if private_key is not None: write.append({'op':'jsPrivateSet','object':receiver,'name':scope[private_key][0],'value':value})
                else:
                    key=ident();write.append({'op':'jsToPropertyKeyValue','id':key,'value':raw_reference_key})
                    applied=ident();write.append({'op':'jsSuperSet' if super_target else 'jsObjectSetPropertyReceiver','id':applied,'home' if super_target else 'object':scope['@home'][0] if super_target else obj,'receiver':receiver,'key':key,'value':value})
                    if super_target or fn_strict:
                        failed=ident();write.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
            entry,yes,no,out=(ident() for _ in range(4));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':write,'term':{'kind':'yield','value':value}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':current}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':descriptor(result_kind),'entry':entry,'args':[],'blocks':blocks})
            if assign_name is not None and local_kind is not None and not local_kind.startswith('cell:'): scope[assign_name]=(out,current_kind)
            return out,result_kind
        if k=='TaggedTemplateExpression':
            tag=node.get('tag',{});site=ident()
            if tag.get('type')=='ChainExpression':
                continuation={'type':'CallExpression','arguments':[],'_templateNode':node,'_templateSite':site}
                return expression(dict(tag,_continuationCall=continuation),region,scope,depth+1)
            if tag.get('type')=='MemberExpression':
                if tag.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript tagged template receiver')
                if tag.get('object',{}).get('type')=='Super':
                    if '@this' not in scope: fail('UNSUPPORTED_FEATURE','JavaScript super tag receiver')
                    function,kind=expression(tag,region,scope,depth+1);receiver,receiver_kind=scope['@this'];receiver=dynamic_value(receiver,receiver_kind,region)
                else:
                    base,kind=expression(tag['object'],region,scope,depth+1);receiver=dynamic_value(base,kind,region);temporary='@template:'+ident();local=dict(scope);local[temporary]=(base,kind);function,kind=expression(dict(tag,object={'type':'Identifier','name':temporary}),region,local,depth+1)
            else:
                function,kind=expression(tag,region,scope,depth+1);receiver=ident();region.append({'op':'jsUndefined','id':receiver})
            function=dynamic_value(function,kind,region);args=tagged_arguments(node,site,region,scope,depth+1);result=ident();region.append({'op':'jsCall','id':result,'function':function,'receiver':receiver,'args':args});return result,'dynamic'
        if k=='TemplateLiteral':
            quasis=node.get('quasis');expressions=node.get('expressions')
            if not isinstance(quasis,list) or not isinstance(expressions,list) or len(quasis)!=len(expressions)+1 or len(expressions)>4096: fail('INVALID_FORMAT','JavaScript template literal')
            def template_text(quasi):
                value=quasi.get('value',{}).get('cooked') if isinstance(quasi,dict) else None
                if not isinstance(value,str): fail('UNSUPPORTED_FEATURE','JavaScript invalid untagged template escape')
                raw=value.encode('utf-16-le','surrogatepass');out=ident();region.append({'op':'text','id':out,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]});return out
            result=template_text(quasis[0])
            for index,part in enumerate(expressions):
                value,kind=expression(part,region,scope,depth+1);value=dynamic_value(value,kind,region);primitive,text_value,joined=(ident() for _ in range(3));region.extend([{'op':'jsToPrimitiveHint','id':primitive,'value':value,'hint':'string'},{'op':'jsPrimitiveToString','id':text_value,'value':primitive},{'op':'concat','id':joined,'left':result,'right':text_value}]);tail=template_text(quasis[index+1]);result=ident();region.append({'op':'concat','id':result,'left':joined,'right':tail})
            return result,'text'
        if k=='ClassExpression':
            self_name=node.get('_classSelfName') or (node.get('id') or {}).get('name')
            if self_name is not None and not isinstance(self_name,str): fail('INVALID_FORMAT','JavaScript class name')
            elements=node.get('body',{}).get('body',[])
            if not isinstance(elements,list) or len(elements)>256: fail('RESOURCE_LIMIT','JavaScript class size')
            constructors=[];methods=[];instance_fields=[];static_fields=[];private_names=set();private_methods={};computed_keys=[]
            for element in elements:
                if element.get('type')=='StaticBlock':
                    body=element.get('body')
                    if not isinstance(body,list): fail('INVALID_FORMAT','JavaScript class static block')
                    static_fields.append(('',body,'@staticBlock'));continue
                key=element.get('key',{});name=key.get('name') if key.get('type')=='Identifier' and not element.get('computed') else key.get('value') if key.get('type')=='Literal' and isinstance(key.get('value'),str) and not element.get('computed') else None
                private_key=('@private:'+key['name']) if key.get('type')=='PrivateIdentifier' and isinstance(key.get('name'),str) else None
                if element.get('computed') and private_key is None:
                    if element.get('type')=='PropertyDefinition': name='@classKey:'+ident();computed_keys.append((name,key))
                    elif element.get('type')=='MethodDefinition' and key.get('type')=='Literal' and (isinstance(key.get('value'),str) or type(key.get('value')) is int and 0<=key['value']<2**53): name=str(key['value'])
                    elif element.get('type')=='MethodDefinition': name='@classKey:'+ident();computed_keys.append((name,key))
                    else: fail('UNSUPPORTED_FEATURE','JavaScript computed class element')
                if element.get('type')=='PropertyDefinition' and private_key is not None:
                    if element.get('computed') or private_key in private_names: fail('UNSUPPORTED_FEATURE','JavaScript private class field form')
                    initializer=element.get('value');pending=[initializer]
                    while pending:
                        part=pending.pop()
                        if isinstance(part,dict):
                            if part.get('type') in ('Super','MetaProperty','ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression'): fail('UNSUPPORTED_FEATURE','JavaScript class field initializer scope')
                            pending.extend(part.values())
                        elif isinstance(part,list): pending.extend(part)
                    private_names.add(private_key)
                    if element.get('static'): static_fields.append((key['name'],initializer,private_key))
                    else: instance_fields.append((key['name'],initializer,private_key))
                    continue
                if element.get('type')=='PropertyDefinition' and isinstance(name,str):
                    initializer=element.get('value');pending=[initializer]
                    while pending:
                        part=pending.pop()
                        if isinstance(part,dict):
                            if part.get('type') in ('Super','MetaProperty','ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression'): fail('UNSUPPORTED_FEATURE','JavaScript class field initializer scope')
                            pending.extend(part.values())
                        elif isinstance(part,list): pending.extend(part)
                    if element.get('static'): static_fields.append((name,initializer,None))
                    else: instance_fields.append((name,initializer,None))
                    continue
                if element.get('type')=='MethodDefinition' and private_key is not None:
                    kind=element.get('kind');is_static=bool(element.get('static'))
                    if kind not in ('method','get','set') or element.get('computed') or kind!='method' and (element.get('value',{}).get('async') or element.get('value',{}).get('generator')): fail('UNSUPPORTED_FEATURE','JavaScript private method form')
                    previous=private_methods.get(private_key)
                    if previous is None:
                        if private_key in private_names: fail('INVALID_PROGRAM','duplicate JavaScript private name')
                        private_names.add(private_key);previous={'static':is_static,'kind':'method' if kind=='method' else 'accessor','methods':{}};private_methods[private_key]=previous
                    if previous['static']!=is_static or (previous['kind']=='method')!=(kind=='method') or kind in previous['methods']: fail('INVALID_PROGRAM','duplicate JavaScript private method')
                    previous['methods'][kind]=element['value'];continue
                if element.get('type')!='MethodDefinition' or not isinstance(name,str) or element.get('kind') not in ('constructor','method','get','set') or (element.get('value',{}).get('async') or element.get('value',{}).get('generator')) and not (element.get('kind')=='method' and element.get('value',{}).get('async') and element.get('value',{}).get('generator')): fail('UNSUPPORTED_FEATURE','JavaScript class element')
                if element['kind']=='constructor': constructors.append((name,element['value']))
                else: methods.append((name,element['value'],bool(element.get('static')),element['kind']))
            if len(constructors)>1: fail('INVALID_PROGRAM','JavaScript class constructor')
            derived=node.get('superClass') is not None;class_scope=dict(scope);old_self=None;self_cell=None
            if self_name is not None:
                old_self=mutable.get(self_name);mutable[self_name]=False;prepared_cell=node.get('_classSelfCell')
                if prepared_cell is not None:
                    binding=class_scope.get(prepared_cell)
                    if binding is None or binding[1]!='cell:tdz-const': fail('INVALID_PROGRAM','JavaScript class self cell')
                    self_cell=binding[0]
                else:
                    length,index,self_cell,flag,boxed=(ident() for _ in range(5));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':index,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':self_cell,'element':{'kind':'dynamic'},'length':length},{'op':'const','id':flag,'type':{'kind':'bool'},'value':False},{'op':'dynamicBox','id':boxed,'value':flag},{'op':'arrayStore','array':self_cell,'index':index,'value':boxed}])
                class_scope[self_name]=(self_cell,'cell:tdz-const')
            if derived:
                base,base_kind=expression(node['superClass'],region,class_scope,depth+1);base=dynamic_value(base,base_kind,region)
            else: base=ident();region.append({'op':'jsUndefined','id':base})
            if constructors: ctor=copy.deepcopy(constructors[0][1])
            elif derived: ctor={'type':'FunctionExpression','id':None,'params':[],'body':{'type':'BlockStatement','body':[{'type':'ExpressionStatement','expression':{'type':'CallExpression','callee':{'type':'Super'},'arguments':[],'_forwardSuper':True}}]},'async':False,'generator':False}
            else: ctor={'type':'FunctionExpression','id':None,'params':[],'body':{'type':'BlockStatement','body':[]},'async':False,'generator':False}
            pending=[(ctor.get('body'),False)]
            while pending:
                part,nested=pending.pop()
                if isinstance(part,dict):
                    nested=nested or part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration')
                    if nested and part.get('type') in ('ThisExpression','Super'): fail('UNSUPPORTED_FEATURE','nested lexical class receiver')
                    pending.extend((value,nested) for value in part.values())
                elif isinstance(part,list): pending.extend((value,nested) for value in part)
            if instance_fields and any(p.get('type')!='Identifier' for p in ctor.get('params',[])): fail('UNSUPPORTED_FEATURE','JavaScript class field parameter pattern scope')
            parameter_names={p['name'] for p in ctor.get('params',[]) if p.get('type')=='Identifier'}
            for _,initializer,_ in instance_fields:
                pending=[initializer]
                while pending:
                    part=pending.pop()
                    if isinstance(part,dict):
                        if part.get('type')=='Identifier' and part.get('name') in parameter_names: fail('UNSUPPORTED_FEATURE','JavaScript class field constructor parameter scope')
                        pending.extend(part.values())
                    elif isinstance(part,list): pending.extend(part)
            old_private={}
            for private_key in sorted(private_names):
                prepared_private=node.get('_preparedPrivate',{}).get(private_key)
                if prepared_private is not None:
                    binding=class_scope.get(prepared_private)
                    if binding is None or binding[1]!='jsprivate': fail('INVALID_PROGRAM','JavaScript prepared private name')
                    token=binding[0]
                else: token=ident();region.append({'op':'jsPrivateName','id':token})
                class_scope[private_key]=(token,'jsprivate');old_private[private_key]=mutable.get(private_key);mutable[private_key]=False
            for computed_name,key_node in computed_keys:
                value,kind=expression(key_node,region,class_scope,depth+1);value=dynamic_value(value,kind,region);key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':value});class_scope[computed_name]=(key,'dynamic');old_private[computed_name]=mutable.get(computed_name);mutable[computed_name]=False
            private_specs={}
            for private_key,entry in private_methods.items():
                spec={'_privateKind':entry['kind']}
                for mode in entry['methods']:
                    cell_key='@privatefn:'+private_key+':'+mode;length,cell=(ident() for _ in range(2));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length}]);class_scope[cell_key]=(cell,'cell:dynamic');old_private[cell_key]=mutable.get(cell_key);mutable[cell_key]=False;spec[mode]=cell_key
                private_specs[private_key]=spec
            method_fields=[(key,None,key) for key,entry in private_methods.items() if not entry['static']]
            method_fields=[(name,private_specs[key],key) for name,_,key in method_fields]
            ctor['_classConstructor']=True;ctor['_classDerived']=derived;ctor['_classFields']=method_fields+instance_fields;ctor['_inferredName']=node.get('_displayName') or self_name or node.get('_inferredName','')
            constructor,constructor_kind=expression(ctor,region,class_scope,depth+1)
            if constructor_kind!='dynamic': fail('INVALID_PROGRAM','JavaScript class constructor')
            if derived:
                undefined=ident();region.extend([{'op':'dynamicIs','id':undefined,'value':base,'type':{'kind':'jsundefined'}},{'op':'if','condition':undefined,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
            result=ident();region.append({'op':'jsClassNew','id':result,'constructor':constructor,'base':base})
            if self_cell is not None:
                zero,one,ready,boxed=(ident() for _ in range(4));region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':self_cell,'index':zero,'value':result},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':ready,'type':{'kind':'bool'},'value':True},{'op':'dynamicBox','id':boxed,'value':ready},{'op':'arrayStore','array':self_cell,'index':one,'value':boxed}])
            if methods:
                prototype_key,key_box,prototype_value,prototype,static_home=(ident() for _ in range(5));region.extend([{'op':'text','id':prototype_key,'units':list(map(ord,'prototype'))},{'op':'dynamicBox','id':key_box,'value':prototype_key},{'op':'jsFunctionOwnGet','id':prototype_value,'function':result,'key':key_box},{'op':'dynamicUnbox','id':prototype,'value':prototype_value,'type':{'kind':'jsobject'}},{'op':'jsPropertyBase','id':static_home,'value':result}])
                for name,method,is_static,method_kind in methods:
                    computed=name.startswith('@classKey:') and name in class_scope
                    method=copy.deepcopy(method);method['_classMethod']=True;method['_inferredName']='' if computed else ('get ' if method_kind=='get' else 'set ' if method_kind=='set' else '')+name
                    home=static_home if is_static else prototype;method_scope=dict(class_scope);method_scope['@home']=(home,'jsobject');old_home=mutable.get('@home');mutable['@home']=False
                    try: fn,fn_kind=expression(method,region,method_scope,depth+1)
                    finally:
                        if old_home is None: mutable.pop('@home',None)
                        else: mutable['@home']=old_home
                    if fn_kind!='dynamic': fail('INVALID_PROGRAM','JavaScript class method')
                    if computed:
                        dynamic_key=class_scope[name][0];region.append({'op':'jsSetFunctionName','function':fn,'key':dynamic_key,'prefix':method_kind if method_kind in ('get','set') else ''})
                    else:
                        raw=name.encode('utf-16-le','surrogatepass');key,dynamic_key=(ident() for _ in range(2));region.extend([{'op':'text','id':key,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'dynamicBox','id':dynamic_key,'value':key}])
                    if method_kind in ('get','set'):
                        region.append({'op':'jsObjectUpdateAccessorValueDescriptor','object':home,'key':dynamic_key,'getter':fn if method_kind=='get' else None,'setter':fn if method_kind=='set' else None,'enumerable':False,'configurable':True})
                    else: region.append({'op':'jsObjectUpdatePropertyDataDescriptor','object':home,'key':dynamic_key,'value':fn,'hasValue':True,'writable':True,'enumerable':False,'configurable':True})
            if private_methods:
                private_home_key,private_home_box,private_home_value,private_home,private_static_home=(ident() for _ in range(5));region.extend([{'op':'text','id':private_home_key,'units':list(map(ord,'prototype'))},{'op':'dynamicBox','id':private_home_box,'value':private_home_key},{'op':'jsFunctionOwnGet','id':private_home_value,'function':result,'key':private_home_box},{'op':'dynamicUnbox','id':private_home,'value':private_home_value,'type':{'kind':'jsobject'}},{'op':'jsPropertyBase','id':private_static_home,'value':result}])
                for private_key,entry in private_methods.items():
                    home=private_static_home if entry['static'] else private_home
                    for mode,method in entry['methods'].items():
                        method=copy.deepcopy(method);method['_classMethod']=True;method['_privateClassSelfName']=self_name;method['_inferredName']=('get ' if mode=='get' else 'set ' if mode=='set' else '')+'#'+private_key.split(':',1)[1];method_scope=dict(class_scope);method_scope['@home']=(home,'jsobject');old_home=mutable.get('@home');mutable['@home']=False
                        try: fn,kind=expression(method,region,method_scope,depth+1)
                        finally:
                            if old_home is None: mutable.pop('@home',None)
                            else: mutable['@home']=old_home
                        if kind!='dynamic': fail('INVALID_PROGRAM','JavaScript private method')
                        zero=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':class_scope[private_specs[private_key][mode]][0],'index':zero,'value':fn}])
                    if entry['static']: emit_private_member(result,private_key,private_specs[private_key],region,class_scope)
            if static_fields:
                static_home=ident();region.append({'op':'jsPropertyBase','id':static_home,'value':result});static_scope=dict(class_scope);static_scope['@this']=(result,'dynamic')
                for name,initializer,private_key in static_fields:
                    if private_key=='@staticBlock':
                        block_body,var_names=prepare_static_block(initializer,class_scope);block={'type':'FunctionExpression','id':None,'params':[],'body':{'type':'BlockStatement','body':block_body},'async':False,'generator':False,'_classMethod':True,'_staticVarNames':var_names};block_scope=dict(class_scope);block_scope['@home']=(static_home,'jsobject');old_home=mutable.get('@home');mutable['@home']=False
                        try: function,kind=expression(block,region,block_scope,depth+1)
                        finally:
                            if old_home is None: mutable.pop('@home',None)
                            else: mutable['@home']=old_home
                        if kind!='dynamic': fail('INVALID_PROGRAM','JavaScript static block')
                        ignored=ident();region.append({'op':'jsCall','id':ignored,'function':function,'receiver':result,'args':[]});continue
                    if private_key is not None:
                        if initializer is None: value=ident();region.append({'op':'jsUndefined','id':value})
                        else: value,kind=expression(initializer,region,static_scope,depth+1);value=dynamic_value(value,kind,region)
                        region.append({'op':'jsPrivateDefine','object':result,'name':class_scope[private_key][0],'value':value,'kind':'field'});continue
                    if name.startswith('@classKey:') and name in class_scope: key_box=class_scope[name][0]
                    else:
                        raw=name.encode('utf-16-le','surrogatepass');key,key_box=(ident() for _ in range(2));region.extend([{'op':'text','id':key,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'dynamicBox','id':key_box,'value':key}])
                    if initializer is None: value=ident();region.append({'op':'jsUndefined','id':value})
                    else: value,kind=expression(initializer,region,static_scope,depth+1);value=dynamic_value(value,kind,region)
                    region.append({'op':'jsObjectDefinePropertyData','object':static_home,'key':key_box,'value':value})
            if self_name is not None:
                if old_self is None: mutable.pop(self_name,None)
                else: mutable[self_name]=old_self
            for private_key,previous in old_private.items():
                if previous is None: mutable.pop(private_key,None)
                else: mutable[private_key]=previous
            return result,'dynamic'
        if k in ('ArrowFunctionExpression','FunctionExpression'):
            is_arrow=k=='ArrowFunctionExpression'
            function_name=node.get('id',{}).get('name') if not is_arrow and node.get('id') is not None else None
            if function_name is not None and (not isinstance(function_name,str) or not function_name): fail('INVALID_FORMAT','JavaScript function expression name')
            raw_parameters=node.get('params',[]);parameters=[];defaults=[];destructures=[];array_destructures={};object_rests={};nested_objects={};param_bindings=[];rest_name=None
            def permit_closed_default_function(part,default,target):
                if part is not default or part.get('type')!='ArrowFunctionExpression' or part.get('async') or part.get('generator') or target.get('type')!='Identifier': return False
                params=part.get('params',[])
                if any(p.get('type')!='Identifier' for p in params): return False
                names={p['name'] for p in params}
                if len(names)!=len(params): return False
                pending=[part.get('body')]
                while pending:
                    element=pending.pop()
                    if isinstance(element,list): pending.extend(element);continue
                    if not isinstance(element,dict): continue
                    if element.get('type')=='Identifier' and element.get('name') not in names: return False
                    if element.get('type') in ('ThisExpression','Super','MetaProperty','FunctionExpression','ArrowFunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): return False
                    pending.extend(element.values())
                part['_inferredName']=target['name'];return True
            def parse_nested_object(value,depth=0):
                if depth>32: fail('RESOURCE_LIMIT','nested JavaScript parameter pattern')
                fields=[];names=[]
                properties=value.get('properties',[])
                for property_index,prop in enumerate(properties):
                    if prop.get('type')=='RestElement':
                        target=prop.get('argument',{})
                        if property_index!=len(properties)-1 or target.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','nested JavaScript object rest')
                        fields.append((None,target['name'],None));names.append(target['name']);continue
                    key=prop.get('key',{});target=prop.get('value',{});field_default=None
                    if target.get('type')=='AssignmentPattern':
                        field_default=target.get('right');target=target.get('left',{})
                        pending_field=[field_default]
                        while pending_field:
                            part=pending_field.pop()
                            if isinstance(part,list): pending_field.extend(part);continue
                            if not isinstance(part,dict): continue
                            if part.get('type') in ('FunctionExpression','ArrowFunctionExpression','FunctionDeclaration'):
                                if not permit_closed_default_function(part,field_default,target): fail('UNSUPPORTED_FEATURE','nested JavaScript parameter default function')
                                continue
                            pending_field.extend(part.values())
                    if prop.get('type')!='Property' or prop.get('kind')!='init' or prop.get('method'): fail('UNSUPPORTED_FEATURE','nested JavaScript object parameter')
                    name=key if prop.get('computed') else key.get('name') if key.get('type')=='Identifier' else key.get('value') if key.get('type')=='Literal' else None
                    if isinstance(name,dict):
                        pending_key=[name]
                        while pending_key:
                            part=pending_key.pop()
                            if isinstance(part,list): pending_key.extend(part);continue
                            if not isinstance(part,dict): continue
                            if part.get('type') in ('FunctionExpression','ArrowFunctionExpression','FunctionDeclaration'): fail('UNSUPPORTED_FEATURE','nested JavaScript parameter key function')
                            pending_key.extend(part.values())
                    if type(name) is int and 0<=name<1<<31: name=str(name)
                    if not isinstance(name,(str,dict)): fail('UNSUPPORTED_FEATURE','nested JavaScript object key')
                    if target.get('type')=='Identifier': fields.append((name,target['name'],field_default));names.append(target['name'])
                    elif target.get('type')=='ObjectPattern':
                        child,child_names=parse_nested_object(target,depth+1);fields.append((name,child,field_default));names.extend(child_names)
                    elif target.get('type')=='ArrayPattern':
                        child,child_names=parse_nested_array(target,depth+1)
                        if any(not (item is None or isinstance(item,str)) for item,_,_default in child): fail('UNSUPPORTED_FEATURE','nested array within object parameter')
                        fields.append((name,('array',child),field_default));names.extend(child_names)
                    else: fail('UNSUPPORTED_FEATURE','nested JavaScript object binding')
                return fields,names
            def parse_nested_array(value,level=0):
                if level>32: fail('RESOURCE_LIMIT','nested JavaScript array parameter pattern')
                elements=[];names=[];items=value.get('elements',[])
                for index,item in enumerate(items):
                    if item is None: elements.append((None,False,None));continue
                    is_rest=item.get('type')=='RestElement';target=item.get('argument',{}) if is_rest else item;field_default=None
                    if target.get('type')=='AssignmentPattern':
                        field_default=target.get('right');target=target.get('left',{})
                        pending_field=[field_default]
                        while pending_field:
                            part=pending_field.pop()
                            if isinstance(part,list): pending_field.extend(part);continue
                            if not isinstance(part,dict): continue
                            if part.get('type') in ('FunctionExpression','ArrowFunctionExpression','FunctionDeclaration'):
                                if not permit_closed_default_function(part,field_default,target): fail('UNSUPPORTED_FEATURE','nested JavaScript parameter default function')
                                continue
                            pending_field.extend(part.values())
                    if target.get('type')=='Identifier':
                        if is_rest and (index!=len(items)-1 or field_default is not None): fail('INVALID_FORMAT','JavaScript array parameter rest')
                        elements.append((target['name'],is_rest,field_default));names.append(target['name'])
                    elif target.get('type')=='ArrayPattern' and not is_rest:
                        child,child_names=parse_nested_array(target,level+1);elements.append((child,False,field_default));names.extend(child_names)
                    elif target.get('type')=='ObjectPattern' and not is_rest:
                        child,child_names=parse_nested_object(target,level+1);elements.append((('object',child),False,field_default));names.extend(child_names)
                    else: fail('UNSUPPORTED_FEATURE','nested JavaScript array parameter binding')
                return elements,names
            for position,parameter in enumerate(raw_parameters):
                if parameter.get('type')=='RestElement':
                    target=parameter.get('argument',{})
                    if position!=len(raw_parameters)-1 or target.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript rest parameter')
                    rest_name=target['name'];continue
                default=None;pattern=parameter
                if parameter.get('type')=='AssignmentPattern': pattern=parameter.get('left',{});default=parameter.get('right')
                if pattern.get('type')=='Identifier': parameters.append(pattern);defaults.append(default);destructures.append(None);param_bindings.append([pattern['name']]);continue
                if pattern.get('type')=='ArrayPattern':
                    elements=[]
                    for index,element in enumerate(pattern.get('elements',[])):
                        if element is None: elements.append((None,None,False));continue
                        is_rest=element.get('type')=='RestElement';target=element.get('argument',{}) if is_rest else element;field_default=None
                        if target.get('type')=='AssignmentPattern': field_default=target.get('right');target=target.get('left',{})
                        nested_target=target.get('type') in ('ObjectPattern','ArrayPattern') and not is_rest
                        if nested_target:
                            nested_kind='array' if target['type']=='ArrayPattern' else 'object'
                            tree,names=(parse_nested_array if nested_kind=='array' else parse_nested_object)(target)
                        elif target.get('type')!='Identifier' or is_rest and (index!=len(pattern['elements'])-1 or field_default is not None): fail('UNSUPPORTED_FEATURE','JavaScript array parameter pattern')
                        if field_default is not None:
                            pending_field=[field_default]
                            while pending_field:
                                part=pending_field.pop()
                                if isinstance(part,list): pending_field.extend(part);continue
                                if not isinstance(part,dict): continue
                                if part.get('type') in ('FunctionExpression','ArrowFunctionExpression','FunctionDeclaration'):
                                    if not permit_closed_default_function(part,field_default,target): fail('UNSUPPORTED_FEATURE','nested JavaScript parameter default function')
                                    continue
                                pending_field.extend(part.values())
                        elements.append(((tree,names,nested_kind) if nested_target else target['name'],field_default,is_rest))
                    placeholder={'type':'Identifier','name':'@parameter:'+ident()};array_destructures[len(parameters)]=elements;parameters.append(placeholder);defaults.append(default);destructures.append(None);param_bindings.append([binding for name,_,_ in elements if name is not None for binding in (name[1] if isinstance(name,tuple) else [name])]);continue
                if pattern.get('type')!='ObjectPattern': fail('UNSUPPORTED_FEATURE','JavaScript function parameter pattern')
                if any(prop.get('value',{}).get('type') in ('ObjectPattern','ArrayPattern') or prop.get('value',{}).get('type')=='AssignmentPattern' and prop['value'].get('left',{}).get('type') in ('ObjectPattern','ArrayPattern') for prop in pattern.get('properties',[])):
                    tree,names=parse_nested_object(pattern);placeholder={'type':'Identifier','name':'@parameter:'+ident()};nested_objects[len(parameters)]=tree;parameters.append(placeholder);defaults.append(default);destructures.append(None);param_bindings.append(names);continue
                fields=[];object_rest=None;properties=pattern.get('properties',[])
                for property_index,prop in enumerate(properties):
                    if prop.get('type')=='RestElement':
                        target=prop.get('argument',{})
                        if property_index!=len(properties)-1 or target.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript object rest parameter')
                        object_rest=target['name'];continue
                    key=prop.get('key',{});target=prop.get('value',{});field_default=None
                    if target.get('type')=='AssignmentPattern': field_default=target.get('right');target=target.get('left',{})
                    if prop.get('type')!='Property' or prop.get('kind')!='init' or prop.get('method') or target.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript object parameter pattern')
                    name=key if prop.get('computed') else key.get('name') if key.get('type')=='Identifier' else key.get('value') if key.get('type')=='Literal' else None
                    if type(name) is int and 0<=name<1<<31: name=str(name)
                    if not isinstance(name,(str,dict)): fail('UNSUPPORTED_FEATURE','JavaScript object parameter key')
                    if field_default is not None:
                        pending_field=[field_default]
                        while pending_field:
                            part=pending_field.pop()
                            if isinstance(part,list): pending_field.extend(part);continue
                            if not isinstance(part,dict): continue
                            if part.get('type') in ('FunctionExpression','ArrowFunctionExpression','FunctionDeclaration'):
                                if not permit_closed_default_function(part,field_default,target): fail('UNSUPPORTED_FEATURE','nested JavaScript parameter default function')
                                continue
                            pending_field.extend(part.values())
                    fields.append((name,target['name'],field_default))
                placeholder={'type':'Identifier','name':'@parameter:'+ident()};object_rests[len(parameters)]=object_rest;parameters.append(placeholder);defaults.append(default);destructures.append(fields);param_bindings.append([name for _,name,_ in fields]+([object_rest] if object_rest is not None else []))
            binding_names=[name for group in param_bindings for name in group]+([rest_name] if rest_name is not None else [])
            is_generator=bool(node.get('generator'));is_async_generator=bool(node.get('async')) and is_generator;is_async=bool(node.get('async')) and not is_generator
            if len(parameters)>64 or 'arguments' in binding_names: fail('UNSUPPORTED_FEATURE','JavaScript function parameters')
            if is_generator and is_arrow: fail('UNSUPPORTED_FEATURE','JavaScript generator parameter profile')
            generator_prepared=is_generator and (any(default is not None for default in defaults) or any(fields is not None for fields in destructures) or bool(array_destructures) or bool(nested_objects))
            if is_async:
                async_body=node.get('body',{});async_items=async_body.get('body') if async_body.get('type')=='BlockStatement' else None
                if async_body.get('type')=='AwaitExpression': async_items=[{'type':'ReturnStatement','argument':async_body}]
                accepted_awaits=set();await_assigned_names=set();async_cleanup_assigned_names=set();async_statement_ids=set()
                def inspect_async(statements,in_branch=False):
                    if not isinstance(statements,list): fail('INVALID_FORMAT','JavaScript async statements')
                    for statement in statements:
                        if not isinstance(statement,dict): fail('INVALID_FORMAT','JavaScript async statement')
                        kind=statement.get('type');async_statement_ids.add(id(statement))
                        if kind=='LabeledStatement':
                            label_body=statement
                            while label_body.get('type')=='LabeledStatement': label_body=label_body.get('body',{})
                            if label_body.get('type') not in ('WhileStatement','ForStatement'): fail('UNSUPPORTED_FEATURE','JavaScript async labelled statement')
                            inspect_async([label_body],in_branch);continue
                        if kind in ('WhileStatement','ForStatement'):
                            loop_body=statement.get('body',{});inspect_async(loop_body.get('body',[]) if loop_body.get('type')=='BlockStatement' else [loop_body],True);continue
                        if kind=='TryStatement':
                            handler=statement.get('handler');finalizer=statement.get('finalizer');blocks=[statement.get('block',{})]+([handler.get('body',{})] if handler else [])+([finalizer] if finalizer else [])
                            for block in blocks:
                                for child in block.get('body',[]):
                                    expr=child.get('expression',{}) if child.get('type')=='ExpressionStatement' else {}
                                    if expr.get('type')=='AssignmentExpression' and expr.get('operator')=='=' and expr.get('left',{}).get('type')=='Identifier': async_cleanup_assigned_names.add(expr['left']['name'])
                                inspect_async(block.get('body',[]),False)
                            continue
                        if kind=='IfStatement':
                            for arm in (statement.get('consequent'),statement.get('alternate')):
                                if arm is not None: inspect_async(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],True)
                            continue
                        candidate=None
                        if kind=='ReturnStatement': candidate=statement.get('argument')
                        elif kind=='ExpressionStatement':
                            candidate=statement.get('expression',{})
                            if candidate.get('type')=='AssignmentExpression' and candidate.get('operator')=='=' and candidate.get('left',{}).get('type')=='Identifier':
                                if candidate.get('right',{}).get('type')=='AwaitExpression': await_assigned_names.add(candidate['left']['name'])
                                candidate=candidate.get('right')
                        elif kind=='VariableDeclaration' and len(statement.get('declarations',[]))==1:
                            if in_branch: continue
                            declaration=statement['declarations'][0]
                            if declaration.get('id',{}).get('type')=='Identifier': candidate=declaration.get('init')
                        if isinstance(candidate,dict) and candidate.get('type')=='AwaitExpression': accepted_awaits.add(id(candidate))
                if isinstance(async_items,list): inspect_async(async_items)
                pending_async=[node.get('body')]
                while pending_async:
                    part=pending_async.pop()
                    if isinstance(part,list): pending_async.extend(part);continue
                    if not isinstance(part,dict): continue
                    if part.get('type')=='AwaitExpression' and id(part) not in accepted_awaits: fail('UNSUPPORTED_FEATURE','JavaScript await continuation unavailable')
                    pending_async.extend(part.values())
                if accepted_awaits:
                    def contains_async_await(value):
                        pending=[value]
                        while pending:
                            part=pending.pop()
                            if isinstance(part,list): pending.extend(part);continue
                            if not isinstance(part,dict): continue
                            if part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
                            if part.get('type')=='AwaitExpression': return True
                            pending.extend(part.values())
                        return False
                    if len(accepted_awaits)>64: fail('RESOURCE_LIMIT','JavaScript async continuation count')
                    async_loop_update_names=set()
                    def contains_loop_transfer(value):
                        pending=[value]
                        while pending:
                            part=pending.pop()
                            if isinstance(part,list): pending.extend(part);continue
                            if not isinstance(part,dict): continue
                            if part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
                            if part.get('type') in ('BreakStatement','ContinueStatement'): return True
                            pending.extend(part.values())
                        return False
                    def validate_async_control(statements,in_branch=False,in_loop=False):
                        for stmt in statements:
                            kind=stmt.get('type')
                            if kind=='IfStatement':
                                for arm in (stmt.get('consequent'),stmt.get('alternate')):
                                    if arm is not None: validate_async_control(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],True,in_loop)
                            elif kind=='LabeledStatement':
                                labelled=stmt;labels=[]
                                while labelled.get('type')=='LabeledStatement':
                                    label=labelled.get('label',{})
                                    if label.get('type')!='Identifier' or label.get('name') in labels: fail('UNSUPPORTED_FEATURE','JavaScript async loop label')
                                    labels.append(label['name']);labelled=labelled.get('body',{})
                                if labelled.get('type') not in ('WhileStatement','ForStatement'): fail('UNSUPPORTED_FEATURE','JavaScript async labelled statement')
                                labelled['_asyncLabels']=labels;validate_async_control([labelled],in_branch,in_loop)
                            elif kind in ('WhileStatement','ForStatement'):
                                if kind=='ForStatement':
                                    init=stmt.get('init');update=stmt.get('update')
                                    if init is not None and (init.get('type')!='AssignmentExpression' or init.get('left',{}).get('type')!='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript async for initializer')
                                    if update is not None and update.get('type') not in ('AssignmentExpression','UpdateExpression'): fail('UNSUPPORTED_FEATURE','JavaScript async for update')
                                loop_body=stmt.get('body',{});validate_async_control(loop_body.get('body',[]) if loop_body.get('type')=='BlockStatement' else [loop_body],True,True)
                            elif kind=='TryStatement':
                                body_items=stmt.get('block',{}).get('body',[]);handler=stmt.get('handler');finalizer=stmt.get('finalizer')
                                if handler is not None and handler.get('param') is not None and handler['param'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async catch binding')
                                extended=len(body_items)!=1 or contains_async_await(handler['body'] if handler else None) or contains_async_await(finalizer) or any(item.get('type') in ('IfStatement','TryStatement') for block in [stmt['block']]+([handler['body']] if handler else [])+([finalizer] if finalizer else []) for item in block.get('body',[])) or contains_loop_transfer(stmt)
                                if not extended and body_items:
                                    candidate=body_items[0].get('argument') if body_items[0].get('type')=='ReturnStatement' else body_items[0].get('expression',{})
                                    operand=candidate.get('argument',{}) if isinstance(candidate,dict) and candidate.get('type')=='AwaitExpression' else {}
                                    extended=operand.get('type') not in ('Identifier','Literal')
                                if extended:
                                    def validate_cleanup(items,in_branch=False):
                                        for pos,item in enumerate(items):
                                            kind=item.get('type')
                                            if kind=='TryStatement':
                                                nested_handler=item.get('handler');nested_final=item.get('finalizer')
                                                if nested_handler is not None and nested_handler.get('param') is not None and nested_handler['param'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript nested async catch binding')
                                                for nested_block in [item['block']]+([nested_handler['body']] if nested_handler else [])+([nested_final] if nested_final else []):
                                                    if contains_loop_transfer(nested_block): fail('UNSUPPORTED_FEATURE','JavaScript nested async try loop transfer')
                                                    validate_cleanup(nested_block.get('body',[]),False)
                                                continue
                                            if kind=='IfStatement':
                                                for arm in (item.get('consequent'),item.get('alternate')):
                                                    if arm is not None: validate_cleanup(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],True)
                                                continue
                                            if kind in ('BreakStatement','ContinueStatement'):
                                                if not in_loop or item.get('label') is not None and item['label'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async cleanup loop transfer')
                                                continue
                                            if kind=='VariableDeclaration':
                                                declarations=item.get('declarations',[])
                                                if not in_branch or item.get('kind') not in ('let','const') or len(declarations)!=1 or declarations[0].get('id',{}).get('type')!='Identifier' or item.get('kind')=='const' and declarations[0].get('init') is None: fail('UNSUPPORTED_FEATURE','JavaScript async cleanup lexical declaration')
                                                continue
                                            expr=item.get('expression') if kind=='ExpressionStatement' else item.get('argument') if kind in ('ReturnStatement','ThrowStatement') else None
                                            if kind not in ('ExpressionStatement','ReturnStatement','ThrowStatement') or kind in ('ReturnStatement','ThrowStatement') and pos!=len(items)-1: fail('UNSUPPORTED_FEATURE','JavaScript async cleanup CPS profile')
                                            if not isinstance(expr,dict): fail('UNSUPPORTED_FEATURE','JavaScript async cleanup value')
                                            if expr.get('type')=='AwaitExpression' and id(expr) not in accepted_awaits: fail('UNSUPPORTED_FEATURE','JavaScript async cleanup await')
                                    for block in [stmt['block']]+([handler['body']] if handler else [])+([finalizer] if finalizer else []): validate_cleanup(block.get('body',[]))
                                else:
                                    inner=body_items[0];expr=inner.get('argument') if inner.get('type')=='ReturnStatement' else inner.get('expression') if inner.get('type')=='ExpressionStatement' else None
                                    if not isinstance(expr,dict) or expr.get('type')!='AwaitExpression' or id(expr) not in accepted_awaits: fail('UNSUPPORTED_FEATURE','JavaScript async try requires one await')
                                    for block in ([handler.get('body')] if handler else [])+([finalizer] if finalizer else []):
                                        if not isinstance(block,dict) or block.get('type')!='BlockStatement' or any(item.get('type') not in ('ExpressionStatement','ReturnStatement','ThrowStatement') for item in block.get('body',[])): fail('UNSUPPORTED_FEATURE','JavaScript async cleanup profile')
                            elif kind in ('BreakStatement','ContinueStatement'):
                                if not in_loop or stmt.get('label') is not None and stmt['label'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async loop transfer')
                            elif kind not in ('VariableDeclaration','ExpressionStatement','ReturnStatement') or in_branch and kind=='VariableDeclaration': fail('UNSUPPORTED_FEATURE','JavaScript await structured control flow')
                            if kind=='ExpressionStatement' and stmt.get('expression',{}).get('type')=='UpdateExpression':
                                target=stmt['expression'].get('argument',{})
                                if target.get('type')=='Identifier': async_loop_update_names.add(target['name'])
                            if kind=='ForStatement' and stmt.get('update',{}):
                                update=stmt['update'];target=update.get('argument',{}) if update.get('type')=='UpdateExpression' else {}
                                if target.get('type')=='Identifier': async_loop_update_names.add(target['name'])
                    validate_async_control(async_items)
            parameter_length=next((i for i,value in enumerate(defaults) if value is not None),len(parameters))
            default_live_param_names=set()
            for i,default in enumerate(defaults):
                if default is None: continue
                pending_default=[default]
                while pending_default:
                    part=pending_default.pop()
                    if isinstance(part,list): pending_default.extend(part);continue
                    if not isinstance(part,dict): continue
                    if part.get('type') in ('FunctionExpression','ArrowFunctionExpression','FunctionDeclaration'):
                        if part is not default or part.get('type')!='ArrowFunctionExpression' or part.get('async') or part.get('generator'): fail('UNSUPPORTED_FEATURE','nested JavaScript default parameter function')
                        inner_params=part.get('params',[])
                        if any(param.get('type')!='Identifier' for param in inner_params): fail('UNSUPPORTED_FEATURE','JavaScript default arrow parameters')
                        inner_names={param['name'] for param in inner_params}
                        if len(inner_names)!=len(inner_params): fail('UNSUPPORTED_FEATURE','duplicate JavaScript default arrow parameters')
                        check=[part.get('body')]
                        while check:
                            element=check.pop()
                            if isinstance(element,list): check.extend(element);continue
                            if not isinstance(element,dict): continue
                            if element.get('type')=='Identifier':
                                name=element.get('name');binding=scope.get(name)
                                if name in inner_names: continue
                                live_parameters={param['name'] for param in parameters if param.get('type')=='Identifier' and not param['name'].startswith('@parameter:')}
                                if name in live_parameters:
                                    default_live_param_names.add(name)
                                elif name in binding_names or binding is None or binding[1].startswith('param:') or mutable.get(name,False) and not binding[1].startswith('cell:') or binding[1] in ('cell:tdz-let','cell:tdz-const'): fail('UNSUPPORTED_FEATURE','unresolved capture in JavaScript default function')
                            if element.get('type') in ('ThisExpression','Super','MetaProperty','FunctionExpression','ArrowFunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): fail('UNSUPPORTED_FEATURE','capturing JavaScript parameter default function')
                            check.extend(element.values())
                        continue
                    pending_default.extend(part.values())
            body_node=node.get('body',{});items=body_node.get('body',[]) if body_node.get('type')=='BlockStatement' else None
            if not is_arrow and items is None: fail('INVALID_FORMAT','JavaScript function body')
            function_strict=bool(node.get('_classMethod') or node.get('_classConstructor')) or fn_strict or bool(items and items[0].get('directive')=='use strict')
            target_search=[body_node]+[value for value in defaults if value is not None]+raw_parameters
            needs_new_target=False
            while target_search:
                item=target_search.pop()
                if isinstance(item,list): target_search.extend(item);continue
                if not isinstance(item,dict): continue
                if item.get('type') in ('FunctionDeclaration','FunctionExpression'): continue
                if item.get('type')=='MetaProperty' and item.get('meta',{}).get('name')=='new' and item.get('property',{}).get('name')=='target': needs_new_target=True;continue
                target_search.extend(item.values())
            duplicate_parameters=len(set(binding_names))!=len(binding_names)
            if duplicate_parameters and (is_arrow or function_strict or rest_name is not None or any(value is not None for value in defaults) or any(fields is not None for fields in destructures) or bool(array_destructures) or bool(nested_objects)): fail('UNSUPPORTED_FEATURE','duplicate JavaScript parameters outside sloppy simple profile')
            local_function_nodes=[item for item in (items or []) if item.get('type')=='FunctionDeclaration']
            local_function_names={item.get('id',{}).get('name') for item in local_function_nodes}
            allowed_functions={id(item) for item in local_function_nodes}
            pending=[body_node]+[value for value in defaults if value is not None]+[default for fields in destructures if fields is not None for _,_,default in fields if default is not None]+[key for fields in destructures if fields is not None for key,_,_ in fields if isinstance(key,dict)]+[default for elements in array_destructures.values() for _,default,_ in elements if default is not None];uses_this=False;used_names=set()
            pending.extend(raw_parameters)
            while pending:
                candidate=pending.pop()
                if isinstance(candidate,list): pending.extend(candidate);continue
                if not isinstance(candidate,dict): continue
                if candidate.get('type')=='ThisExpression': uses_this=True
                if candidate.get('type')=='Identifier': used_names.add(candidate.get('name'))
                if candidate.get('type')=='FunctionDeclaration' and id(candidate) not in allowed_functions and not function_strict: fail('UNSUPPORTED_FEATURE','nested function declaration')
                pending.extend(candidate.values())
            uses_own_arguments=False
            if not is_arrow:
                argument_search=[body_node]+[value for value in defaults if value is not None]+[default for fields in destructures if fields is not None for _,_,default in fields if default is not None]+[default for elements in array_destructures.values() for _,default,_ in elements if default is not None]
                argument_search.extend(raw_parameters)
                while argument_search:
                    part=argument_search.pop()
                    if isinstance(part,list): argument_search.extend(part);continue
                    if not isinstance(part,dict): continue
                    if part.get('type') in ('FunctionExpression','FunctionDeclaration'): continue
                    if part.get('type')=='Identifier' and part.get('name')=='arguments': uses_own_arguments=True
                    if part.get('type')=='MemberExpression' and not part.get('computed'): argument_search.append(part.get('object'));continue
                    argument_search.extend(part.values())
            non_simple=rest_name is not None or any(value is not None for value in defaults) or any(fields is not None for fields in destructures) or bool(array_destructures) or bool(nested_objects)
            mapped_arguments=uses_own_arguments and not function_strict and not non_simple
            if is_async_generator and (rest_name is not None or uses_own_arguments): generator_prepared=True
            variadic=rest_name is not None or uses_own_arguments or generator_prepared
            shadowed=set(binding_names)|{p['name'] for p in parameters};receiver=ident();fid=ident();local={};arguments=[{'id':receiver,'type':descriptor('dynamic')}]
            if any(name in lexical_names and name not in scope and name not in shadowed and name!=function_name and name not in local_function_names for name in used_names): fail('UNSUPPORTED_FEATURE','JavaScript closure before lexical initialization')
            actual_array=None;actual_parameters=[]
            if variadic:
                actual_array=ident();arguments.append({'id':actual_array,'type':{'kind':'array','element':{'kind':'dynamic'},'nullable':False}})
            for index,param in enumerate(parameters):
                pid=ident();local[param['name']]=(pid,'dynamic')
                if actual_array is None: arguments.append({'id':pid,'type':descriptor('dynamic')})
                else: actual_parameters.append(pid)
                if not is_arrow and not uses_own_arguments and (function_strict or parameter_length!=len(parameters) or rest_name is not None): local['@arguments:'+str(index)]=(pid,'dynamic')
            if not is_arrow: local['@this']=(receiver,'class:derived' if node.get('_classDerived') else 'class:base' if node.get('_classConstructor') else 'dynamic')
            new_target_id=ident() if not is_arrow and needs_new_target else None
            if new_target_id is not None: local['@newtarget']=(new_target_id,'dynamic')
            captured=[(name,value,kind) for name,(value,kind) in scope.items() if name not in shadowed and name!=function_name and (name not in ('@this','@newtarget') or is_arrow) and (is_arrow or not (name.startswith('@arguments') or name.startswith('@argmap:') or name.startswith('@arglive:'))) and (mutable.get(name) is False or kind.startswith('cell:') or name in ('@this','@newtarget'))]
            if any(name in used_names and name not in shadowed and name!=function_name and mutable.get(name) is True and not kind.startswith('cell:') for name,(_,kind) in scope.items()): fail('UNSUPPORTED_FEATURE','mutable JavaScript closure binding requires a cell')
            named_self=function_name is not None and function_name not in shadowed;needs_self=named_self or mapped_arguments
            if len(captured)+(1 if needs_self else 0)>64: fail('RESOURCE_LIMIT','JavaScript function capture limit')
            for name,value,kind in captured:
                pid=ident();local[name]=(pid,kind);arguments.append({'id':pid,'type':descriptor(kind)})
            self_cell=None
            if needs_self:
                length=ident();self_index=ident();self_cell=ident();region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':self_index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':self_cell,'element':{'kind':'dynamic'},'length':length}])
                pid=ident();arguments.append({'id':pid,'type':descriptor('cell:dynamic')})
                if named_self: local[function_name]=(pid,'cell:dynamic')
                if mapped_arguments: local['@argumentsCalleeSelf']=(pid,'cell:dynamic')
            arrow_mutable={name:True for name in shadowed};arrow_mutable.update({name:kind.startswith('cell:') and kind!='cell:tdz-const' for name,_,kind in captured})
            if not is_arrow: arrow_mutable.update({name:False for name in local if name.startswith('@arguments:')})
            if named_self: arrow_mutable[function_name]=False
            if mapped_arguments: arrow_mutable['@argumentsCalleeSelf']=False
            local_lets={decl.get('id',{}).get('name') for item in (items or []) if item.get('type')=='VariableDeclaration' and item.get('kind')=='let' for decl in item.get('declarations',[]) if decl.get('id',{}).get('type')=='Identifier'}
            local_lexicals={decl.get('id',{}).get('name') for item in (items or []) if item.get('type')=='VariableDeclaration' and item.get('kind') in ('let','const') for decl in item.get('declarations',[]) if decl.get('id',{}).get('type')=='Identifier'}
            nested_captures=set();todo=[(body_node,False)]
            while todo:
                part,nested=todo.pop()
                if isinstance(part,list): todo.extend((item,nested) for item in part);continue
                if not isinstance(part,dict): continue
                nested=nested or part.get('type') in ('FunctionExpression','ArrowFunctionExpression','FunctionDeclaration')
                if nested and part.get('type')=='Identifier' and part.get('name') in shadowed|local_lets: nested_captures.add(part['name'])
                if part.get('type')=='MemberExpression' and not part.get('computed'): todo.append((part.get('object'),nested));continue
                todo.extend((value,nested) for value in part.values())
            nested_captures.update(node.get('_staticVarNames',[]))
            prologue=[]
            if new_target_id is not None: prologue.append({'op':'jsNewTarget','id':new_target_id})
            previous_returns,previous_decls,previous_strict,previous_mutable,previous_captures,previous_lexicals=returns,allowed_decls,fn_strict,mutable,captured_mutables,lexical_names
            try:
                returns='dynamic';mutable=arrow_mutable;captured_mutables=nested_captures
                if actual_array is not None:
                    actual_length=ident();prologue.append({'op':'arrayLength','id':actual_length,'array':actual_array})
                    for index,pid in enumerate(actual_parameters):
                        offset=ident();present=ident();prologue.extend([{'op':'const','id':offset,'type':{'kind':'i32'},'value':str(index)},{'op':'lt','id':present,'left':offset,'right':actual_length}])
                        entry,yes,no,loaded,undefined=(ident() for _ in range(5));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':present,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'arrayLoad','id':loaded,'array':actual_array,'index':offset}],'term':{'kind':'yield','value':loaded}},{'id':no,'params':[],'body':[{'op':'jsUndefined','id':undefined}],'term':{'kind':'yield','value':undefined}}];blocks.sort(key=lambda block:block['id']);prologue.append({'op':'cfg','id':pid,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks})
                if mapped_arguments:
                    for index,param in enumerate(parameters):
                        if any(later['name']==param['name'] for later in parameters[index+1:]): continue
                        value,_=local[param['name']];length,zero,cell,offset,present,live=(ident() for _ in range(6));prologue.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value},{'op':'const','id':offset,'type':{'kind':'i32'},'value':str(index)},{'op':'lt','id':present,'left':offset,'right':actual_length},{'op':'arrayNew','id':live,'element':{'kind':'bool'},'length':length},{'op':'arrayStore','array':live,'index':zero,'value':present}]);local[param['name']]=(cell,'cell:dynamic');local['@argmap:'+str(index)]=(cell,'cell:dynamic');local['@arglive:'+str(index)]=(live,'cell:bool');arrow_mutable['@argmap:'+str(index)]=False;arrow_mutable['@arglive:'+str(index)]=False
                if uses_own_arguments:
                    obj,parent,parent_box,key,length_box,index0,one,cursor,finish,test,item,key_box,key_value,next_cursor,obj_box=(ident() for _ in range(15))
                    prologue.extend([{'op':'jsObjectNew','id':obj},{'op':'jsArgumentsMark','object':obj},{'op':'jsObjectDefaultPrototype','id':parent},{'op':'dynamicBox','id':parent_box,'value':parent},{'op':'jsObjectSetPrototype','object':obj,'prototype':parent_box},{'op':'text','id':key,'units':list(map(ord,'length'))},{'op':'dynamicBox','id':length_box,'value':actual_length},{'op':'jsObjectDefineDataDescriptor','object':obj,'key':key,'value':length_box,'writable':True,'enumerable':False,'configurable':True},{'op':'const','id':index0,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}])
                    condition=[{'op':'lt','id':test,'left':cursor,'right':actual_length}];body=[{'op':'arrayLoad','id':item,'array':actual_array,'index':cursor},{'op':'dynamicBox','id':key_box,'value':cursor},{'op':'jsToPropertyKeyValue','id':key_value,'value':key_box},{'op':'jsObjectDefinePropertyData','object':obj,'key':key_value,'value':item},{'op':'add','id':next_cursor,'left':cursor,'right':one}]
                    prologue.extend([{'op':'loop','state':[{'id':cursor,'initial':index0,'result':finish}],'condition':condition,'test':test,'body':body,'next':[next_cursor]},{'op':'dynamicBox','id':obj_box,'value':obj}]);local['@argumentsObject']=(obj_box,'dynamic');arrow_mutable['@argumentsObject']=False
                    iterator_symbol_id,iterator_method=(ident() for _ in range(2));prologue.extend([{'op':'jsSymbolIterator','id':iterator_symbol_id},{'op':'jsArgumentsIterator','id':iterator_method},{'op':'jsObjectUpdatePropertyDataDescriptor','object':obj,'key':iterator_symbol_id,'value':iterator_method,'hasValue':True,'writable':True,'enumerable':False,'configurable':True}])
                    if mapped_arguments:
                        callee_index,callee,callee_key=(ident() for _ in range(3));prologue.extend([{'op':'const','id':callee_index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':callee,'array':local['@argumentsCalleeSelf'][0],'index':callee_index},{'op':'text','id':callee_key,'units':list(map(ord,'callee'))},{'op':'jsObjectDefineDataDescriptor','object':obj,'key':callee_key,'value':callee,'writable':True,'enumerable':False,'configurable':True}])
                    else:
                        callee_key,callee_key_box,thrower=(ident() for _ in range(3));prologue.extend([{'op':'text','id':callee_key,'units':list(map(ord,'callee'))},{'op':'dynamicBox','id':callee_key_box,'value':callee_key},{'op':'jsArgumentsThrower','id':thrower},{'op':'jsObjectUpdateAccessorValueDescriptor','object':obj,'key':callee_key_box,'getter':thrower,'setter':thrower,'enumerable':False,'configurable':False}])
                    if mapped_arguments:
                        for slot in sorted((name for name in local if name.startswith('@argmap:')),key=lambda name:int(name.split(':')[1])):
                            index=int(slot.split(':')[1]);zero,live,index_key=(ident() for _ in range(3));prologue.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':live,'array':local['@arglive:'+str(index)][0],'index':zero},{'op':'text','id':index_key,'units':list(map(ord,str(index)))},{'op':'if','condition':live,'then':[{'op':'jsArgumentsMap','object':obj,'key':index_key,'cell':local[slot][0]}],'else':[]}])
                            del local[slot];del local['@arglive:'+str(index)];arrow_mutable.pop(slot,None);arrow_mutable.pop('@arglive:'+str(index),None)
                default_parameter_cells={}
                for name in sorted(default_live_param_names):
                    length,zero,one,cell,undefined,not_ready,boxed=(ident() for _ in range(7))
                    prologue.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'jsUndefined','id':undefined},{'op':'arrayStore','array':cell,'index':zero,'value':undefined},{'op':'const','id':not_ready,'type':{'kind':'bool'},'value':False},{'op':'dynamicBox','id':boxed,'value':not_ready},{'op':'arrayStore','array':cell,'index':one,'value':boxed}]);default_parameter_cells[name]=(cell,'cell:tdz-let')
                for position,(param,default,fields) in enumerate(zip(parameters,defaults,destructures)):
                    original,_=local[param['name']]
                    if default is not None:
                        is_missing=ident();prologue.append({'op':'dynamicIs','id':is_missing,'value':original,'type':{'kind':'jsundefined'}})
                        entry,missing,present,result=(ident() for _ in range(4));default_body=[];default_scope=dict(local)
                        for later_param in parameters[position:]: default_scope[later_param['name']]=(None,'param:tdz')
                        for group in param_bindings[position:]:
                            for name in group: default_scope[name]=(None,'param:tdz')
                        if rest_name is not None: default_scope[rest_name]=(None,'param:tdz')
                        default_scope.update(default_parameter_cells)
                        if default.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(default))
                        default_value=dict(default,_inferredName=param['name']) if default.get('type')=='ArrowFunctionExpression' else default
                        value,kind=expression(default_value,default_body,default_scope,depth+1)
                        value=dynamic_value(value,kind,default_body)
                        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_missing,'trueTarget':missing,'trueArgs':[],'falseTarget':present,'falseArgs':[]}},{'id':missing,'params':[],'body':default_body,'term':{'kind':'yield','value':value}},{'id':present,'params':[],'body':[],'term':{'kind':'yield','value':original}}]
                        blocks.sort(key=lambda block:block['id']);prologue.append({'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});local[param['name']]=(result,'dynamic');original=result
                    if param['name'] in default_live_param_names:
                        initial=local[param['name']][0];cell=default_parameter_cells[param['name']][0];zero,one,ready,boxed=(ident() for _ in range(4))
                        prologue.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':cell,'index':zero,'value':initial},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':ready,'type':{'kind':'bool'},'value':True},{'op':'dynamicBox','id':boxed,'value':ready},{'op':'arrayStore','array':cell,'index':one,'value':boxed}]);local[param['name']]=(cell,'cell:tdz-let')
                    if fields is not None:
                        checked=ident();prologue.append({'op':'jsToObject','id':checked,'value':original});excluded=[]
                        for field_position,(key,name,field_default) in enumerate(fields):
                            if isinstance(key,dict):
                                key_scope=dict(local)
                                for _,later,_ in fields[field_position:]: key_scope[later]=(None,'param:tdz')
                                for group in param_bindings[position+1:]:
                                    for later in group: key_scope[later]=(None,'param:tdz')
                                if rest_name is not None: key_scope[rest_name]=(None,'param:tdz')
                                if object_rests.get(position) is not None: key_scope[object_rests[position]]=(None,'param:tdz')
                                key_value,key_kind=expression(key,prologue,key_scope,depth+1);key_value=dynamic_value(key_value,key_kind,prologue);key_id=ident();prologue.append({'op':'jsToPropertyKeyValue','id':key_id,'value':key_value})
                            else:
                                raw=key.encode('utf-16-le','surrogatepass');key_text,key_id=(ident() for _ in range(2));prologue.extend([{'op':'text','id':key_text,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'dynamicBox','id':key_id,'value':key_text}])
                            excluded.append(key_id);value=ident();prologue.append({'op':'jsObjectGetPropertyReceiver','id':value,'object':checked,'key':key_id,'receiver':original})
                            if field_default is not None:
                                is_missing=ident();prologue.append({'op':'dynamicIs','id':is_missing,'value':value,'type':{'kind':'jsundefined'}})
                                entry,missing,present,result=(ident() for _ in range(4));default_body=[];default_scope=dict(local)
                                for _,later,_ in fields[field_position:]: default_scope[later]=(None,'param:tdz')
                                if object_rests.get(position) is not None: default_scope[object_rests[position]]=(None,'param:tdz')
                                for group in param_bindings[position+1:]:
                                    for later in group: default_scope[later]=(None,'param:tdz')
                                if rest_name is not None: default_scope[rest_name]=(None,'param:tdz')
                                replacement,replacement_kind=expression(field_default,default_body,default_scope,depth+1);replacement=dynamic_value(replacement,replacement_kind,default_body)
                                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_missing,'trueTarget':missing,'trueArgs':[],'falseTarget':present,'falseArgs':[]}},{'id':missing,'params':[],'body':default_body,'term':{'kind':'yield','value':replacement}},{'id':present,'params':[],'body':[],'term':{'kind':'yield','value':value}}]
                                blocks.sort(key=lambda block:block['id']);prologue.append({'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});value=result
                            local[name]=(value,'dynamic')
                        object_rest=object_rests.get(position)
                        if object_rest is not None:
                            target,parent,parent_box,boxed=(ident() for _ in range(4));prologue.extend([{'op':'jsObjectNew','id':target},{'op':'jsObjectDefaultPrototype','id':parent},{'op':'dynamicBox','id':parent_box,'value':parent},{'op':'jsObjectSetPrototype','object':target,'prototype':parent_box}]);copy_object_excluding(target,checked,excluded,prologue);prologue.append({'op':'dynamicBox','id':boxed,'value':target});local[object_rest]=(boxed,'dynamic')
                    def lower_nested_object(tree,source,region,nested_scope,names,bind,level=0):
                        if level>32: fail('RESOURCE_LIMIT','nested JavaScript parameter pattern')
                        checked=ident();region.append({'op':'jsToObject','id':checked,'value':source});excluded=[]
                        for key,target,field_default in tree:
                            if key is None:
                                target_obj,parent,parent_box,value=(ident() for _ in range(4));region.extend([{'op':'jsObjectNew','id':target_obj},{'op':'jsObjectDefaultPrototype','id':parent},{'op':'dynamicBox','id':parent_box,'value':parent},{'op':'jsObjectSetPrototype','object':target_obj,'prototype':parent_box}]);copy_object_excluding(target_obj,checked,excluded,region);region.append({'op':'dynamicBox','id':value,'value':target_obj});nested_scope[target]=(value,'dynamic');bind[1](target,value,bind[0]);bind[0]+=1;continue
                            if isinstance(key,dict):
                                key_scope=dict(nested_scope)
                                for later in names[bind[0]:]: key_scope[later]=(None,'param:tdz')
                                for group in param_bindings[position+1:]:
                                    for later in group: key_scope[later]=(None,'param:tdz')
                                if rest_name is not None: key_scope[rest_name]=(None,'param:tdz')
                                key_value,key_kind=expression(key,region,key_scope,depth+1);key_value=dynamic_value(key_value,key_kind,region);key_id=ident();region.append({'op':'jsToPropertyKeyValue','id':key_id,'value':key_value})
                            else:
                                raw=key.encode('utf-16-le','surrogatepass');key_text,key_id=(ident() for _ in range(2));region.extend([{'op':'text','id':key_text,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'dynamicBox','id':key_id,'value':key_text}])
                            value=ident();region.append({'op':'jsObjectGetPropertyReceiver','id':value,'object':checked,'key':key_id,'receiver':source});excluded.append(key_id)
                            if field_default is not None:
                                is_missing=ident();region.append({'op':'dynamicIs','id':is_missing,'value':value,'type':{'kind':'jsundefined'}});entry,missing,present,result=(ident() for _ in range(4));default_body=[];default_scope=dict(nested_scope)
                                for later in names[bind[0]:]: default_scope[later]=(None,'param:tdz')
                                for group in param_bindings[position+1:]:
                                    for later in group: default_scope[later]=(None,'param:tdz')
                                if rest_name is not None: default_scope[rest_name]=(None,'param:tdz')
                                replacement,replacement_kind=expression(field_default,default_body,default_scope,depth+1);replacement=dynamic_value(replacement,replacement_kind,default_body)
                                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_missing,'trueTarget':missing,'trueArgs':[],'falseTarget':present,'falseArgs':[]}},{'id':missing,'params':[],'body':default_body,'term':{'kind':'yield','value':replacement}},{'id':present,'params':[],'body':[],'term':{'kind':'yield','value':value}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});value=result
                            if isinstance(target,str):
                                nested_scope[target]=(value,'dynamic');bind[1](target,value,bind[0]);bind[0]+=1
                            elif isinstance(target,tuple):
                                boxed,symbol,method,called,obj,iterator=(ident() for _ in range(6));region.extend([{'op':'jsToObject','id':boxed,'value':value},{'op':'jsSymbolIterator','id':symbol},{'op':'jsObjectGetPropertyReceiver','id':method,'object':boxed,'key':symbol,'receiver':value},{'op':'jsCall','id':called,'function':method,'receiver':value,'args':[]},{'op':'jsRequireObject','id':obj,'value':called},{'op':'jsIteratorFromObject','id':iterator,'object':obj}])
                                for item,is_rest,item_default in target[1]:
                                    if is_rest:
                                        array,index0,one,cursor,finish,element,done,test,key_box,item_key,next_cursor,boxed_array=(ident() for _ in range(12));region.extend([{'op':'jsArrayNew','id':array},{'op':'const','id':index0,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}]);condition=[{'op':'jsIteratorNext','id':element,'iterator':iterator},{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':test,'value':done}];body=[{'op':'dynamicBox','id':key_box,'value':cursor},{'op':'jsToPropertyKeyValue','id':item_key,'value':key_box},{'op':'jsObjectDefinePropertyData','object':array,'key':item_key,'value':element},{'op':'add','id':next_cursor,'left':cursor,'right':one}];region.extend([{'op':'loop','state':[{'id':cursor,'initial':index0,'result':finish}],'condition':condition,'test':test,'body':body,'next':[next_cursor]},{'op':'dynamicBox','id':boxed_array,'value':array}]);nested_scope[item]=(boxed_array,'dynamic');bind[1](item,boxed_array,bind[0]);bind[0]+=1;continue
                                    element=ident();region.append({'op':'jsIteratorNext','id':element,'iterator':iterator})
                                    if item is None: continue
                                    if item_default is not None:
                                        length0,index0,scratch,missing=(ident() for _ in range(4));region.extend([{'op':'const','id':length0,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':index0,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':scratch,'element':{'kind':'dynamic'},'length':length0},{'op':'dynamicIs','id':missing,'value':element,'type':{'kind':'jsundefined'}}]);entry,yes,no,result=(ident() for _ in range(4));default_region=[];default_scope=dict(nested_scope)
                                        for later in names[bind[0]:]: default_scope[later]=(None,'param:tdz')
                                        for group in param_bindings[position+1:]:
                                            for later in group: default_scope[later]=(None,'param:tdz')
                                        if rest_name is not None: default_scope[rest_name]=(None,'param:tdz')
                                        replacement,kind=expression(item_default,default_region,default_scope,depth+1);replacement=dynamic_value(replacement,kind,default_region);blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':missing,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':default_region,'term':{'kind':'yield','value':replacement}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':element}}];blocks.sort(key=lambda block:block['id']);saved=ident();region.extend([{'op':'jsIteratorGuardThrow','iterator':iterator,'body':[{'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks},{'op':'arrayStore','array':scratch,'index':index0,'value':result}]},{'op':'arrayLoad','id':saved,'array':scratch,'index':index0}]);element=saved
                                    nested_scope[item]=(element,'dynamic');bind[1](item,element,bind[0]);bind[0]+=1
                                done,unfinished=(ident() for _ in range(2));region.extend([{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':unfinished,'value':done},{'op':'if','condition':unfinished,'then':[{'op':'jsIteratorClose','iterator':iterator}],'else':[]}])
                            else: lower_nested_object(target,value,region,nested_scope,names,bind,level+1)
                    if position in nested_objects:
                        lower_nested_object(nested_objects[position],original,prologue,local,param_bindings[position],[0,lambda _name,_value,_index: None])
                    if position in array_destructures:
                        elements=array_destructures[position];boxed_obj,symbol,method,called,iterator_obj,iterator=(ident() for _ in range(6))
                        prologue.extend([{'op':'jsToObject','id':boxed_obj,'value':original},{'op':'jsSymbolIterator','id':symbol},{'op':'jsObjectGetPropertyReceiver','id':method,'object':boxed_obj,'key':symbol,'receiver':original},{'op':'jsCall','id':called,'function':method,'receiver':original,'args':[]},{'op':'jsRequireObject','id':iterator_obj,'value':called},{'op':'jsIteratorFromObject','id':iterator,'object':iterator_obj}])
                        for element_position,(name,field_default,is_rest) in enumerate(elements):
                            if is_rest:
                                array,index0,one,cursor,finish,item,done,test,key_box,key,next_cursor,boxed=(ident() for _ in range(12));prologue.extend([{'op':'jsArrayNew','id':array},{'op':'const','id':index0,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}]);condition=[{'op':'jsIteratorNext','id':item,'iterator':iterator},{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':test,'value':done}];loop_body=[{'op':'dynamicBox','id':key_box,'value':cursor},{'op':'jsToPropertyKeyValue','id':key,'value':key_box},{'op':'jsObjectDefinePropertyData','object':array,'key':key,'value':item},{'op':'add','id':next_cursor,'left':cursor,'right':one}];prologue.extend([{'op':'loop','state':[{'id':cursor,'initial':index0,'result':finish}],'condition':condition,'test':test,'body':loop_body,'next':[next_cursor]},{'op':'dynamicBox','id':boxed,'value':array}]);local[name]=(boxed,'dynamic');continue
                            value=ident();prologue.append({'op':'jsIteratorNext','id':value,'iterator':iterator})
                            if name is None: continue
                            if field_default is not None:
                                slot_length,slot_index,slot,is_missing=(ident() for _ in range(4));prologue.extend([{'op':'const','id':slot_length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':slot_index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':slot_length},{'op':'dynamicIs','id':is_missing,'value':value,'type':{'kind':'jsundefined'}}])
                                entry,missing,present,result=(ident() for _ in range(4));default_body=[];default_scope=dict(local)
                                for later,_,_ in elements[element_position:]:
                                    if later is not None:
                                        for binding in (later[1] if isinstance(later,tuple) else [later]): default_scope[binding]=(None,'param:tdz')
                                for group in param_bindings[position+1:]:
                                    for later in group: default_scope[later]=(None,'param:tdz')
                                if rest_name is not None: default_scope[rest_name]=(None,'param:tdz')
                                replacement,replacement_kind=expression(field_default,default_body,default_scope,depth+1);replacement=dynamic_value(replacement,replacement_kind,default_body)
                                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_missing,'trueTarget':missing,'trueArgs':[],'falseTarget':present,'falseArgs':[]}},{'id':missing,'params':[],'body':default_body,'term':{'kind':'yield','value':replacement}},{'id':present,'params':[],'body':[],'term':{'kind':'yield','value':value}}];blocks.sort(key=lambda block:block['id']);saved=ident();prologue.extend([{'op':'jsIteratorGuardThrow','iterator':iterator,'body':[{'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks},{'op':'arrayStore','array':slot,'index':slot_index,'value':result}]},{'op':'arrayLoad','id':saved,'array':slot,'index':slot_index}]);value=saved
                            if isinstance(name,tuple):
                                tree,names,nested_kind=name;slot_length,slot_index,slot=(ident() for _ in range(3));prologue.extend([{'op':'const','id':slot_length,'type':{'kind':'i32'},'value':str(len(names))},{'op':'const','id':slot_index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':slot_length}]);nested_body=[];indices=[]
                                for i in range(len(names)):
                                    index=ident();prologue.append({'op':'const','id':index,'type':{'kind':'i32'},'value':str(i)});indices.append(index)
                                def save_nested(_name,item,index): nested_body.append({'op':'arrayStore','array':slot,'index':indices[index],'value':item})
                                if nested_kind=='object':
                                    following=list(names)
                                    for later,_,_ in elements[element_position+1:]:
                                        if later is not None: following.extend(later[1] if isinstance(later,tuple) else [later])
                                    lower_nested_object(tree,value,nested_body,dict(local),following,[0,save_nested])
                                else:
                                    leaf=[0]
                                    def lower_inner_array(items,source,region,inner_scope,level=0):
                                        if level>32: fail('RESOURCE_LIMIT','nested JavaScript array parameter pattern')
                                        boxed,symbol,method,called,obj,inner=(ident() for _ in range(6));region.extend([{'op':'jsToObject','id':boxed,'value':source},{'op':'jsSymbolIterator','id':symbol},{'op':'jsObjectGetPropertyReceiver','id':method,'object':boxed,'key':symbol,'receiver':source},{'op':'jsCall','id':called,'function':method,'receiver':source,'args':[]},{'op':'jsRequireObject','id':obj,'value':called},{'op':'jsIteratorFromObject','id':inner,'object':obj}])
                                        for target,is_rest,inner_default in items:
                                            if is_rest:
                                                array,index0,one,cursor,finish,item,done,test,key_box,key,next_cursor,boxed_array=(ident() for _ in range(12));region.extend([{'op':'jsArrayNew','id':array},{'op':'const','id':index0,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}]);condition=[{'op':'jsIteratorNext','id':item,'iterator':inner},{'op':'jsIteratorDone','id':done,'iterator':inner},{'op':'not','id':test,'value':done}];body=[{'op':'dynamicBox','id':key_box,'value':cursor},{'op':'jsToPropertyKeyValue','id':key,'value':key_box},{'op':'jsObjectDefinePropertyData','object':array,'key':key,'value':item},{'op':'add','id':next_cursor,'left':cursor,'right':one}];region.extend([{'op':'loop','state':[{'id':cursor,'initial':index0,'result':finish}],'condition':condition,'test':test,'body':body,'next':[next_cursor]},{'op':'dynamicBox','id':boxed_array,'value':array},{'op':'arrayStore','array':slot,'index':indices[leaf[0]],'value':boxed_array}]);leaf[0]+=1;continue
                                            item=ident();region.append({'op':'jsIteratorNext','id':item,'iterator':inner})
                                            if target is None: continue
                                            if inner_default is not None:
                                                length0,index0,scratch,missing=(ident() for _ in range(4));region.extend([{'op':'const','id':length0,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':index0,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':scratch,'element':{'kind':'dynamic'},'length':length0},{'op':'dynamicIs','id':missing,'value':item,'type':{'kind':'jsundefined'}}]);entry,yes,no,result=(ident() for _ in range(4));default_region=[];default_scope=dict(inner_scope)
                                                for later in names[leaf[0]:]: default_scope[later]=(None,'param:tdz')
                                                for later,_,_ in elements[element_position+1:]:
                                                    if later is not None:
                                                        for binding in (later[1] if isinstance(later,tuple) else [later]): default_scope[binding]=(None,'param:tdz')
                                                for group in param_bindings[position+1:]:
                                                    for later in group: default_scope[later]=(None,'param:tdz')
                                                if rest_name is not None: default_scope[rest_name]=(None,'param:tdz')
                                                replacement,kind=expression(inner_default,default_region,default_scope,depth+1);replacement=dynamic_value(replacement,kind,default_region);blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':missing,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':default_region,'term':{'kind':'yield','value':replacement}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':item}}];blocks.sort(key=lambda block:block['id']);saved=ident();region.extend([{'op':'jsIteratorGuardThrow','iterator':inner,'body':[{'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks},{'op':'arrayStore','array':scratch,'index':index0,'value':result}]},{'op':'arrayLoad','id':saved,'array':scratch,'index':index0}]);item=saved
                                            if isinstance(target,str): region.append({'op':'arrayStore','array':slot,'index':indices[leaf[0]],'value':item});inner_scope[target]=(item,'dynamic');leaf[0]+=1
                                            else:
                                                first=leaf[0];child=[]
                                                if isinstance(target,tuple):
                                                    following=list(names)
                                                    for later,_,_ in elements[element_position+1:]:
                                                        if later is not None: following.extend(later[1] if isinstance(later,tuple) else [later])
                                                    def save_inner(_name,bound,index): child.append({'op':'arrayStore','array':slot,'index':indices[index],'value':bound})
                                                    bind=[leaf[0],save_inner];lower_nested_object(target[1],item,child,dict(inner_scope),following,bind,level+1);leaf[0]=bind[0]
                                                else: lower_inner_array(target,item,child,dict(inner_scope),level+1)
                                                region.append({'op':'jsIteratorGuardThrow','iterator':inner,'body':child})
                                                for offset in range(first,leaf[0]):
                                                    saved=ident();region.append({'op':'arrayLoad','id':saved,'array':slot,'index':indices[offset]});inner_scope[names[offset]]=(saved,'dynamic')
                                        done,unfinished=(ident() for _ in range(2));region.extend([{'op':'jsIteratorDone','id':done,'iterator':inner},{'op':'not','id':unfinished,'value':done},{'op':'if','condition':unfinished,'then':[{'op':'jsIteratorClose','iterator':inner}],'else':[]}])
                                    lower_inner_array(tree,value,nested_body,dict(local))
                                prologue.append({'op':'jsIteratorGuardThrow','iterator':iterator,'body':nested_body})
                                for binding,index in zip(names,indices):
                                    saved=ident();prologue.append({'op':'arrayLoad','id':saved,'array':slot,'index':index});local[binding]=(saved,'dynamic')
                                continue
                            local[name]=(value,'dynamic')
                        finished,unfinished=(ident() for _ in range(2));prologue.extend([{'op':'jsIteratorDone','id':finished,'iterator':iterator},{'op':'not','id':unfinished,'value':finished},{'op':'if','condition':unfinished,'then':[{'op':'jsIteratorClose','iterator':iterator}],'else':[]}])
                if rest_name is not None:
                    array,start,one,cursor,finish,test,item,index,key_box,key,next_cursor,boxed=(ident() for _ in range(12))
                    prologue.extend([{'op':'jsArrayNew','id':array},{'op':'const','id':start,'type':{'kind':'i32'},'value':str(len(parameters))},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}])
                    condition=[{'op':'lt','id':test,'left':cursor,'right':actual_length}];loop_body=[{'op':'arrayLoad','id':item,'array':actual_array,'index':cursor},{'op':'sub','id':index,'left':cursor,'right':start},{'op':'dynamicBox','id':key_box,'value':index},{'op':'jsToPropertyKeyValue','id':key,'value':key_box},{'op':'jsObjectDefinePropertyData','object':array,'key':key,'value':item},{'op':'add','id':next_cursor,'left':cursor,'right':one}]
                    prologue.extend([{'op':'loop','state':[{'id':cursor,'initial':start,'result':finish}],'condition':condition,'test':test,'body':loop_body,'next':[next_cursor]},{'op':'dynamicBox','id':boxed,'value':array}]);local[rest_name]=(boxed,'dynamic')
                for name in shadowed & nested_captures:
                    if local[name][1].startswith('cell:'): continue
                    value,kind=local[name];length=ident();index=ident();cell=ident();prologue.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':index,'value':value}]);local[name]=(cell,'cell:dynamic')
                lexical_names=lexical_names|local_lexicals
                if node.get('_classConstructor'):
                    class_field_frames[receiver]=(node.get('_classFields',[]),dict(local))
                    if not node.get('_classDerived'): emit_instance_fields(node.get('_classFields',[]),prologue,dict(local),depth+1)
                if is_async and accepted_awaits:
                    captured_mutables.update(await_assigned_names|async_loop_update_names|async_cleanup_assigned_names)
                    allowed_decls={id(item) for item in async_items if item.get('type')=='VariableDeclaration'}
                    async_expansion=[0]
                    def async_loop_target(context,label):
                        while context is not None:
                            if label is None or label in context['labels']: return context
                            context=context['parent']
                        fail('UNSUPPORTED_FEATURE','JavaScript async loop target')
                    def async_transfer_code(context,target,again):
                        depth=0
                        while context is not target:
                            context=context['parent'];depth+=1
                            if context is None: fail('UNSUPPORTED_FEATURE','JavaScript async loop target')
                        return 3+2*depth+(1 if again else 0)
                    def lower_async_sequence(sequence,active_scope,active_mutable,loop_context=None,nested_context=None):
                        async_expansion[0]+=1
                        if async_expansion[0]>256: fail('RESOURCE_LIMIT','JavaScript async control expansion')
                        body=[]
                        for index,statement in enumerate(sequence):
                            kind=statement.get('type');await_node=None;target=None;declaration=None
                            if kind=='LabeledStatement':
                                labelled=statement
                                while labelled.get('type')=='LabeledStatement': labelled=labelled['body']
                                body.extend(lower_async_sequence([labelled]+sequence[index+1:],active_scope,active_mutable,loop_context));return body
                            if kind=='TryStatement':
                                handler=statement.get('handler');finalizer=statement.get('finalizer');try_items=statement['block']['body'];catch_items=handler['body']['body'] if handler else [];final_items=finalizer['body'] if finalizer else []
                                extended=len(try_items)!=1 or contains_async_await(catch_items) or contains_async_await(final_items) or any(item.get('type') in ('IfStatement','TryStatement') for item in try_items+catch_items+final_items) or contains_loop_transfer(statement) or nested_context is not None
                                if not extended and try_items:
                                    candidate=try_items[0].get('argument') if try_items[0].get('type')=='ReturnStatement' else try_items[0].get('expression',{})
                                    operand=candidate.get('argument',{}) if isinstance(candidate,dict) and candidate.get('type')=='AwaitExpression' else {}
                                    extended=operand.get('type') not in ('Identifier','Literal')
                                if extended:
                                    entries=sorted(active_scope.items())
                                    if len(entries)>61 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) or binding[1].startswith('cell:tdz-') and name!=node.get('_privateClassSelfName') for name,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript async cleanup live scope')
                                    names=[name for name,_ in entries];kinds=[binding[1] for _,binding in entries];outer_args=[binding[0] for _,binding in entries]
                                    def scope_params():
                                        ps=[];sc={}
                                        for name,scope_kind in zip(names,kinds):
                                            pid=ident();ps.append({'id':pid,'type':descriptor(scope_kind)});sc[name]=(pid,scope_kind)
                                        return ps,sc
                                    def pure_value(expr,sc,region):
                                        pending=[expr]
                                        while pending:
                                            part=pending.pop()
                                            if isinstance(part,list): pending.extend(part);continue
                                            if not isinstance(part,dict): continue
                                            if part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
                                            target=part.get('left') if part.get('type')=='AssignmentExpression' else part.get('argument') if part.get('type')=='UpdateExpression' else None
                                            if isinstance(target,dict) and target.get('type')=='Identifier':
                                                binding=sc.get(target.get('name'))
                                                if binding is not None and (not binding[1].startswith('cell:') or binding[1]=='cell:tdz-const'): fail('UNSUPPORTED_FEATURE','JavaScript async cleanup expression state')
                                            pending.extend(part.values())
                                        value,value_kind=expression(expr,region,dict(sc),depth+1);return dynamic_value(value,value_kind,region)
                                    catch_id=ident() if handler else None;catch_name=handler.get('param',{}).get('name') if handler and handler.get('param') else None
                                    catch_outer='@async-catch-outer:'+ident()
                                    def shadow_keys(sc,name): return sorted(key for key in sc if key.startswith('@async-shadow:'+name+':'))
                                    def scope_args(sc): return [sc[catch_outer][0] if name==catch_name and catch_outer in sc else sc[shadow_keys(sc,name)[0]][0] if shadow_keys(sc,name) else sc[name][0] for name in names]
                                    finish_id,tail_id=(ident() for _ in range(2));tail_params,tail_scope=scope_params();tail_body=lower_async_sequence(sequence[index+1:],tail_scope,dict(active_mutable),loop_context,nested_context);definitions.append({'op':'function','id':tail_id,'params':tail_params,'returns':{'kind':'dynamic'},'body':tail_body})
                                    def send_finish(sc,status,value,region):
                                        code=ident();region.append({'op':'const','id':code,'type':{'kind':'i32'},'value':str(status)})
                                        if value is None: value=ident();region.append({'op':'jsUndefined','id':value})
                                        region.append({'op':'jsAsyncContinue','callee':finish_id,'args':scope_args(sc)+[code,value]});return region
                                    def guarded_value(expr,sc,region,phase):
                                        if expr.get('type')=='Literal' and 'regex' not in expr or expr.get('type')=='Identifier' and expr.get('name') in sc and not sc[expr['name']][1].startswith(('param:','cell:tdz-','class:')):
                                            return pure_value(expr,sc,region)
                                        length,zero,slot,catch_value=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);evaluated=[];value=pure_value(expr,sc,evaluated);evaluated.append({'op':'arrayStore','array':slot,'index':zero,'value':value})
                                        if phase=='try' and catch_id is not None: caught=[{'op':'jsAsyncContinue','callee':catch_id,'args':scope_args(sc)+[catch_value]}]
                                        else: caught=send_finish(sc,2,catch_value,[])
                                        region.append({'op':'jsTry','body':evaluated,'catchId':catch_value,'catch':caught,'finally':[]});out=ident();region.append({'op':'arrayLoad','id':out,'array':slot,'index':zero});return out
                                    def cleanup_loop_transfer(sc,again,target_context):
                                        if target_context is None: fail('UNSUPPORTED_FEATURE','JavaScript async cleanup loop transfer')
                                        visible=dict(sc)
                                        for name in target_context['names']:
                                            if name==catch_name and catch_outer in sc: visible[name]=sc[catch_outer]
                                            elif shadow_keys(sc,name): visible[name]=sc[shadow_keys(sc,name)[0]]
                                        return async_loop_transfer(visible,dict(active_mutable),target_context,again)
                                    def dispatch_completion(sc,code,saved,region):
                                        one,two,is_return,is_throw=(ident() for _ in range(4));region.extend([{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':code,'right':one},{'op':'eq','id':is_throw,'left':code,'right':two}])
                                        normal=[{'op':'jsAsyncContinue','callee':tail_id,'args':scope_args(sc)}];target_loop=loop_context;depth_index=0
                                        while target_loop is not None:
                                            if depth_index>=32: fail('RESOURCE_LIMIT','JavaScript async loop depth')
                                            break_code,continue_code,is_break,is_continue=(ident() for _ in range(4));region.extend([{'op':'const','id':break_code,'type':{'kind':'i32'},'value':str(3+2*depth_index)},{'op':'const','id':continue_code,'type':{'kind':'i32'},'value':str(4+2*depth_index)},{'op':'eq','id':is_break,'left':code,'right':break_code},{'op':'eq','id':is_continue,'left':code,'right':continue_code}]);normal=[{'op':'if','condition':is_break,'then':cleanup_loop_transfer(sc,False,target_loop),'else':[{'op':'if','condition':is_continue,'then':cleanup_loop_transfer(sc,True,target_loop),'else':normal}]}];target_loop=target_loop['parent'];depth_index+=1
                                        if nested_context is None: returned=[{'op':'return','value':saved}];thrown=[{'op':'jsThrow','value':saved}]
                                        else: returned=[{'op':'jsAsyncContinue','callee':nested_context['return'],'args':[sc[name][0] for name in nested_context['names']]+[saved]}];thrown=[{'op':'jsAsyncContinue','callee':nested_context['throw'],'args':[sc[name][0] for name in nested_context['names']]+[saved]}]
                                        region.append({'op':'if','condition':is_return,'then':returned,'else':[{'op':'if','condition':is_throw,'then':thrown,'else':normal}]});return region
                                    def cleanup_assignment(expr,sc,region,phase):
                                        name=expr['left']['name'];binding=sc.get(name)
                                        if binding is None or not binding[1].startswith('cell:') or binding[1]!='cell:tdz-const' and not active_mutable.get(name,False): fail('UNSUPPORTED_FEATURE','JavaScript async cleanup assignment target')
                                        value=pure_value(expr['right'],sc,region) if phase=='finally' else guarded_value(expr['right'],sc,region,phase);temp='@cleanup-value:'+ident();local_scope=dict(sc);local_mutable=dict(active_mutable);local_scope[temp]=(value,'dynamic');local_mutable[temp]=False
                                        if binding[1]=='cell:tdz-const':
                                            assignment=[];guard_lexical_cell(assignment,binding[0]);assignment.append({'op':'throw','type':'javascript.TypeError'})
                                        else:
                                            source={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':expr['left'],'right':{'type':'Identifier','name':temp}}};assignment=statements([source],local_scope,local_mutable,depth+1)
                                        if phase=='finally': region.extend(assignment)
                                        else:
                                            thrown=ident();caught=[{'op':'jsAsyncContinue','callee':catch_id,'args':scope_args(sc)+[thrown]}] if phase=='try' and catch_id is not None else send_finish(sc,2,thrown,[])
                                            region.append({'op':'jsTry','body':assignment,'catchId':thrown,'catch':caught,'finally':[]})
                                    def const_cleanup_operation(expr,sc,region,phase):
                                        kind=expr.get('type');target=expr.get('argument',{}) if kind=='UpdateExpression' else expr.get('left',{})
                                        if target.get('type')!='Identifier': return False
                                        binding=sc.get(target.get('name'))
                                        if binding is None or binding[1]!='cell:tdz-const': return False
                                        operator=expr.get('operator');operation=[];guard_lexical_cell(operation,binding[0]);zero,old=(ident() for _ in range(2));operation.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':old,'array':binding[0],'index':zero}])
                                        if kind=='UpdateExpression' and operator in ('++','--'): dynamic_update(old,operator,operation);operation.append({'op':'throw','type':'javascript.TypeError'})
                                        elif kind=='AssignmentExpression' and operator in ('&&=','||=','??='):
                                            condition=ident()
                                            if operator=='??=':
                                                is_null,is_undefined,equal=(ident() for _ in range(3));operation.extend([{'op':'dynamicIs','id':is_null,'value':old,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':is_undefined,'value':old,'type':{'kind':'jsundefined'}},{'op':'eq','id':equal,'left':is_null,'right':is_undefined},{'op':'not','id':condition,'value':equal}])
                                            else:
                                                operation.append({'op':'jsTruthy','id':condition,'value':old})
                                                if operator=='||=': inverted=ident();operation.append({'op':'not','id':inverted,'value':condition});condition=inverted
                                            taken=[];pure_value(expr['right'],sc,taken);taken.append({'op':'throw','type':'javascript.TypeError'});operation.append({'op':'if','condition':condition,'then':taken,'else':[]})
                                        elif kind=='AssignmentExpression' and operator in ('+=','-=','*=','/=','%='):
                                            right=pure_value(expr['right'],sc,operation)
                                            if operator=='+=': dynamic_addition(old,right,operation)
                                            else: dynamic_numeric_arithmetic(old,right,operator[0],operation)
                                            operation.append({'op':'throw','type':'javascript.TypeError'})
                                        else: return False
                                        if phase=='finally': region.extend(operation)
                                        else:
                                            thrown=ident();caught=[{'op':'jsAsyncContinue','callee':catch_id,'args':scope_args(sc)+[thrown]}] if phase=='try' and catch_id is not None else send_finish(sc,2,thrown,[]);region.append({'op':'jsTry','body':operation,'catchId':thrown,'catch':caught,'finally':[]})
                                        return True
                                    def cleanup_arm_items(arm,tail,sc):
                                        items=[] if arm is None else arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm]
                                        declarations=[(item['declarations'][0]['id']['name'],item['kind']) for item in items if item.get('type')=='VariableDeclaration']
                                        declared_names=[name for name,_ in declarations]
                                        if len(declared_names)!=len(set(declared_names)): fail('UNSUPPORTED_FEATURE','JavaScript async cleanup duplicate lexical')
                                        aliases={name:'@async-shadow:'+name+':'+str(len(shadow_keys(sc,name))).zfill(5) for name,_ in declarations if name in sc}
                                        saved_bindings={name:(mutable.get(name),active_mutable.get(name)) for name,_ in declarations}
                                        prefix=[{'type':'@asyncCleanupScopeBegin','declarations':declarations,'aliases':aliases}] if declarations else []
                                        suffix=[{'type':'@asyncCleanupScopeEnd','names':declared_names,'aliases':aliases,'saved':saved_bindings}] if declarations else []
                                        return prefix+items+suffix+tail
                                    def branch_scope_params(sc,params,inner):
                                        captures=[]
                                        for name in sorted(sc):
                                            if name==catch_outer: continue
                                            if (name in names or name==catch_name) and not shadow_keys(sc,name): continue
                                            value,kind=sc[name]
                                            if not isinstance(value,str) or kind.startswith(('class:','param:')): fail('UNSUPPORTED_FEATURE','JavaScript async branch live scope')
                                            pid=ident();params.append({'id':pid,'type':descriptor(kind)});inner[name]=(pid,kind);captures.append(value)
                                        return captures
                                    def cleanup_branch(compile_branch):
                                        saved_mutable=dict(mutable);saved_active=dict(active_mutable)
                                        try: return compile_branch()
                                        finally:
                                            mutable.clear();mutable.update(saved_mutable);active_mutable.clear();active_mutable.update(saved_active)
                                    def begin_cleanup_scope(item,sc,region):
                                        inner=dict(sc)
                                        for name,kind in item['declarations']:
                                            if name in inner: inner[item['aliases'][name]]=inner[name]
                                            length,zero,one,cell,undefined,not_ready,boxed=(ident() for _ in range(7));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'jsUndefined','id':undefined},{'op':'arrayStore','array':cell,'index':zero,'value':undefined},{'op':'const','id':not_ready,'type':{'kind':'bool'},'value':False},{'op':'dynamicBox','id':boxed,'value':not_ready},{'op':'arrayStore','array':cell,'index':one,'value':boxed}]);inner[name]=(cell,'cell:tdz-let' if kind=='let' else 'cell:tdz-const');active_mutable[name]=kind=='let';mutable[name]=kind=='let'
                                        return inner
                                    def bind_cleanup_lexical(item,sc,region,phase):
                                        declaration=item['declarations'][0];name=declaration['id']['name'];binding=sc.get(name)
                                        if binding is None or binding[1] not in ('cell:tdz-let','cell:tdz-const'): fail('UNSUPPORTED_FEATURE','JavaScript async cleanup lexical binding')
                                        init=declaration.get('init')
                                        if init is None: value=ident();region.append({'op':'jsUndefined','id':value})
                                        else: value=pure_value(init,sc,region) if phase=='finally' else guarded_value(init,sc,region,phase)
                                        zero,one,ready,boxed=(ident() for _ in range(4));region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':binding[0],'index':zero,'value':value},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':ready,'type':{'kind':'bool'},'value':True},{'op':'dynamicBox','id':boxed,'value':ready},{'op':'arrayStore','array':binding[0],'index':one,'value':boxed}]);return sc
                                    def nested_cleanup_bridge(item,remaining,sc,phase,code=None,saved=None):
                                        inner_scope=dict(sc)
                                        nested_code_key='@nested-completion-code:'+ident();nested_value_key='@nested-completion-value:'+ident()
                                        if phase=='finally': inner_scope[nested_code_key]=(code,'i32');inner_scope[nested_value_key]=(saved,'dynamic')
                                        entries=sorted(inner_scope.items())
                                        if len(entries)>63 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) or binding[1].startswith('cell:tdz-') and name!=node.get('_privateClassSelfName') for name,binding in entries): fail('UNSUPPORTED_FEATURE','nested JavaScript async try live scope')
                                        nested_names=[name for name,_ in entries]
                                        def bridge_params(with_value=False):
                                            params=[];mapped={}
                                            for name,(_,kind) in entries:
                                                pid=ident();params.append({'id':pid,'type':descriptor(kind)});mapped[name]=(pid,kind)
                                            if with_value:
                                                value=ident();params.append({'id':value,'type':{'kind':'dynamic'}});return params,mapped,value
                                            return params,mapped
                                        normal_id,return_id,throw_id=(ident() for _ in range(3));normal_params,normal_scope=bridge_params()
                                        if phase=='finally': normal_body=final_steps(remaining,normal_scope,normal_scope[nested_code_key][0],normal_scope[nested_value_key][0])
                                        else: normal_body=phase_steps(remaining,normal_scope,phase)
                                        definitions.append({'op':'function','id':normal_id,'params':normal_params,'returns':{'kind':'dynamic'},'body':normal_body})
                                        return_params,return_scope,return_value=bridge_params(True)
                                        if phase=='finally' and nested_context is not None: return_body=[{'op':'jsAsyncContinue','callee':nested_context['return'],'args':[return_scope[name][0] for name in nested_context['names']]+[return_value]}]
                                        else: return_body=[{'op':'return','value':return_value}] if phase=='finally' else send_finish(return_scope,1,return_value,[])
                                        definitions.append({'op':'function','id':return_id,'params':return_params,'returns':{'kind':'dynamic'},'body':return_body})
                                        throw_params,throw_scope,throw_value=bridge_params(True)
                                        if phase=='finally' and nested_context is not None: throw_body=[{'op':'jsAsyncContinue','callee':nested_context['throw'],'args':[throw_scope[name][0] for name in nested_context['names']]+[throw_value]}]
                                        elif phase=='finally': throw_body=generator_complete(throw_scope,outer_loop_context,'throw',throw_value)
                                        elif phase=='try' and catch_id is not None: throw_body=[{'op':'jsAsyncContinue','callee':catch_id,'args':scope_args(throw_scope)+[throw_value]}]
                                        else: throw_body=send_finish(throw_scope,2,throw_value,[])
                                        definitions.append({'op':'function','id':throw_id,'params':throw_params,'returns':{'kind':'dynamic'},'body':throw_body})
                                        context={'normal':normal_id,'return':return_id,'throw':throw_id,'names':nested_names}
                                        return lower_async_sequence([item],inner_scope,dict(active_mutable),None,context)
                                    def final_steps(items,sc,code,saved):
                                        region=[]
                                        if not items: return dispatch_completion(sc,code,saved,region)
                                        item=items[0];kind=item['type'];expr=item.get('expression') if kind=='ExpressionStatement' else item.get('argument')
                                        if nested_context is not None and kind in ('ExpressionStatement','ReturnStatement','ThrowStatement','IfStatement','VariableDeclaration'):
                                            check=item.get('test') if kind=='IfStatement' else item['declarations'][0].get('init') if kind=='VariableDeclaration' else expr.get('argument',{}) if isinstance(expr,dict) and expr.get('type')=='AwaitExpression' else expr
                                            if check is None and kind=='VariableDeclaration': pass
                                            elif not isinstance(check,dict) or check.get('type') not in ('Literal','Identifier') or check.get('type')=='Identifier' and (check.get('name') not in sc or sc[check['name']][1].startswith(('cell:tdz-','param:'))): fail('UNSUPPORTED_FEATURE','nested JavaScript async finally effect')
                                        if kind in ('BreakStatement','ContinueStatement'):
                                            if loop_context is None: fail('UNSUPPORTED_FEATURE','JavaScript async cleanup loop transfer')
                                            label=item.get('label');target_loop=async_loop_target(loop_context,label.get('name') if label else None);region.extend(cleanup_loop_transfer(sc,kind=='ContinueStatement',target_loop));return region
                                        if kind=='TryStatement': region.extend(nested_cleanup_bridge(item,items[1:],sc,'finally',code,saved));return region
                                        if kind=='@asyncCleanupScopeBegin':
                                            inner=begin_cleanup_scope(item,sc,region);region.extend(final_steps(items[1:],inner,code,saved));return region
                                        if kind=='@asyncCleanupScopeEnd':
                                            inner=dict(sc)
                                            for name in item['names']:
                                                shadow=item['aliases'].get(name)
                                                if shadow is not None: inner[name]=inner.pop(shadow)
                                                else: inner.pop(name,None)
                                                prior,active_prior=item['saved'][name]
                                                if prior is None: mutable.pop(name,None)
                                                else: mutable[name]=prior
                                                if active_prior is None: active_mutable.pop(name,None)
                                                else: active_mutable[name]=active_prior
                                            region.extend(final_steps(items[1:],inner,code,saved));return region
                                        if kind=='VariableDeclaration':
                                            inner=bind_cleanup_lexical(item,sc,region,'finally');region.extend(final_steps(items[1:],inner,code,saved));return region
                                        if kind=='IfStatement':
                                            value=pure_value(item['test'],sc,region);condition=truthy(value,'dynamic',region);tail=items[1:];yes=cleanup_arm_items(item['consequent'],tail,sc);no=cleanup_arm_items(item.get('alternate'),tail,sc)
                                            yes_body=cleanup_branch(lambda:final_steps(yes,dict(sc),code,saved));no_body=cleanup_branch(lambda:final_steps(no,dict(sc),code,saved));region.append({'op':'if','condition':condition,'then':yes_body,'else':no_body});return region
                                        if kind=='ExpressionStatement' and const_cleanup_operation(expr,sc,region,'finally'): region.extend(final_steps(items[1:],sc,code,saved));return region
                                        if expr.get('type')=='AssignmentExpression' and expr.get('operator')=='=' and expr.get('left',{}).get('type')=='Identifier': cleanup_assignment(expr,sc,region,'finally');region.extend(final_steps(items[1:],sc,code,saved));return region
                                        if expr.get('type')=='AwaitExpression':
                                            value=pure_value(expr['argument'],sc,region);cont,awaited,rejected=(ident() for _ in range(3));ps,inner=scope_params();status_param,saved_param=(ident() for _ in range(2));params=[{'id':awaited,'type':{'kind':'dynamic'}},{'id':rejected,'type':{'kind':'bool'}}]+ps;extra=branch_scope_params(sc,params,inner);params.extend([{'id':status_param,'type':{'kind':'i32'}},{'id':saved_param,'type':{'kind':'dynamic'}}])
                                            if len(scope_args(sc))+len(extra)+2>64: fail('RESOURCE_LIMIT','JavaScript async cleanup captures')
                                            def final_abrupt(which,value):
                                                if nested_context is None: return [{'op':'return' if which=='return' else 'jsThrow','value':value}]
                                                return [{'op':'jsAsyncContinue','callee':nested_context[which],'args':[inner[name][0] for name in nested_context['names']]+[value]}]
                                            success=final_abrupt('return',awaited) if kind=='ReturnStatement' else final_abrupt('throw',awaited) if kind=='ThrowStatement' else final_steps(items[1:],inner,status_param,saved_param)
                                            cb=[{'op':'if','condition':rejected,'then':final_abrupt('throw',awaited),'else':success}];definitions.append({'op':'function','id':cont,'params':params,'returns':{'kind':'dynamic'},'body':cb});region.append({'op':'jsAsyncAwait','value':value,'callee':cont,'captures':scope_args(sc)+extra+[code,saved]});return region
                                        value=pure_value(expr,sc,region)
                                        if kind in ('ReturnStatement','ThrowStatement'):
                                            if nested_context is None: region.append({'op':'return' if kind=='ReturnStatement' else 'jsThrow','value':value})
                                            else: region.append({'op':'jsAsyncContinue','callee':nested_context['return' if kind=='ReturnStatement' else 'throw'],'args':[sc[name][0] for name in nested_context['names']]+[value]})
                                            return region
                                        region.extend(final_steps(items[1:],sc,code,saved));return region
                                    finish_params,finish_scope=scope_params();finish_code,finish_value=(ident() for _ in range(2));finish_params.extend([{'id':finish_code,'type':{'kind':'i32'}},{'id':finish_value,'type':{'kind':'dynamic'}}]);definitions.append({'op':'function','id':finish_id,'params':finish_params,'returns':{'kind':'dynamic'},'body':final_steps(final_items,finish_scope,finish_code,finish_value)})
                                    def phase_steps(items,sc,phase):
                                        region=[]
                                        if not items: return send_finish(sc,0,None,region)
                                        item=items[0];kind=item['type'];expr=item.get('expression') if kind=='ExpressionStatement' else item.get('argument')
                                        if kind in ('BreakStatement','ContinueStatement'):
                                            if loop_context is None: fail('UNSUPPORTED_FEATURE','JavaScript async cleanup loop transfer')
                                            label=item.get('label');target_loop=async_loop_target(loop_context,label.get('name') if label else None);return send_finish(sc,async_transfer_code(loop_context,target_loop,kind=='ContinueStatement'),None,region)
                                        if kind=='TryStatement': region.extend(nested_cleanup_bridge(item,items[1:],sc,phase));return region
                                        if kind=='@asyncCleanupScopeBegin':
                                            inner=begin_cleanup_scope(item,sc,region);region.extend(phase_steps(items[1:],inner,phase));return region
                                        if kind=='@asyncCleanupScopeEnd':
                                            inner=dict(sc)
                                            for name in item['names']:
                                                shadow=item['aliases'].get(name)
                                                if shadow is not None: inner[name]=inner.pop(shadow)
                                                else: inner.pop(name,None)
                                                prior,active_prior=item['saved'][name]
                                                if prior is None: mutable.pop(name,None)
                                                else: mutable[name]=prior
                                                if active_prior is None: active_mutable.pop(name,None)
                                                else: active_mutable[name]=active_prior
                                            region.extend(phase_steps(items[1:],inner,phase));return region
                                        if kind=='VariableDeclaration':
                                            inner=bind_cleanup_lexical(item,sc,region,phase);region.extend(phase_steps(items[1:],inner,phase));return region
                                        if kind=='IfStatement':
                                            value=guarded_value(item['test'],sc,region,phase);condition=truthy(value,'dynamic',region);tail=items[1:];yes=cleanup_arm_items(item['consequent'],tail,sc);no=cleanup_arm_items(item.get('alternate'),tail,sc)
                                            yes_body=cleanup_branch(lambda:phase_steps(yes,dict(sc),phase));no_body=cleanup_branch(lambda:phase_steps(no,dict(sc),phase));region.append({'op':'if','condition':condition,'then':yes_body,'else':no_body});return region
                                        if kind=='ExpressionStatement' and const_cleanup_operation(expr,sc,region,phase): region.extend(phase_steps(items[1:],sc,phase));return region
                                        if expr.get('type')=='AssignmentExpression' and expr.get('operator')=='=' and expr.get('left',{}).get('type')=='Identifier': cleanup_assignment(expr,sc,region,phase);region.extend(phase_steps(items[1:],sc,phase));return region
                                        if expr.get('type')=='AwaitExpression':
                                            value=guarded_value(expr['argument'],sc,region,phase);cont,awaited,rejected=(ident() for _ in range(3));ps,inner=scope_params();params=[{'id':awaited,'type':{'kind':'dynamic'}},{'id':rejected,'type':{'kind':'bool'}}]+ps
                                            if phase=='catch' and catch_name is not None:
                                                err=ident();params.append({'id':err,'type':{'kind':'dynamic'}})
                                                if catch_name in inner: inner[catch_outer]=inner[catch_name]
                                                inner[catch_name]=(err,'dynamic')
                                            extra=branch_scope_params(sc,params,inner)
                                            if len(scope_args(sc))+len(extra)+(1 if phase=='catch' and catch_name is not None else 0)>64: fail('RESOURCE_LIMIT','JavaScript async cleanup captures')
                                            if phase=='try' and catch_id is not None: failure=[{'op':'jsAsyncContinue','callee':catch_id,'args':scope_args(inner)+[awaited]}]
                                            else: failure=send_finish(inner,2,awaited,[])
                                            if kind=='ReturnStatement': success=send_finish(inner,1,awaited,[])
                                            elif kind=='ThrowStatement': success=[{'op':'jsAsyncContinue','callee':catch_id,'args':scope_args(inner)+[awaited]}] if phase=='try' and catch_id is not None else send_finish(inner,2,awaited,[])
                                            else: success=phase_steps(items[1:],inner,phase)
                                            definitions.append({'op':'function','id':cont,'params':params,'returns':{'kind':'dynamic'},'body':[{'op':'if','condition':rejected,'then':failure,'else':success}]});captures=scope_args(sc)+([sc[shadow_keys(sc,catch_name)[0]][0] if shadow_keys(sc,catch_name) else sc[catch_name][0]] if phase=='catch' and catch_name is not None else [])+extra;region.append({'op':'jsAsyncAwait','value':value,'callee':cont,'captures':captures});return region
                                        value=guarded_value(expr,sc,region,phase)
                                        if kind=='ReturnStatement': return send_finish(sc,1,value,region)
                                        if kind=='ThrowStatement':
                                            if phase=='try' and catch_id is not None: region.append({'op':'jsAsyncContinue','callee':catch_id,'args':scope_args(sc)+[value]});return region
                                            return send_finish(sc,2,value,region)
                                        region.extend(phase_steps(items[1:],sc,phase));return region
                                    if handler:
                                        catch_params,catch_scope=scope_params();err=ident();catch_params.append({'id':err,'type':{'kind':'dynamic'}})
                                        if catch_name is not None:
                                            if catch_name in catch_scope: catch_scope[catch_outer]=catch_scope[catch_name]
                                            catch_scope[catch_name]=(err,'dynamic')
                                        definitions.append({'op':'function','id':catch_id,'params':catch_params,'returns':{'kind':'dynamic'},'body':phase_steps(catch_items,catch_scope,'catch')})
                                    body.extend(phase_steps(try_items,dict(active_scope),'try'));return body
                                inner=try_items[0];await_node=inner.get('argument') if inner['type']=='ReturnStatement' else inner['expression'];operand=await_node.get('argument',{})
                                if operand.get('type')=='Identifier':
                                    binding=active_scope.get(operand.get('name'))
                                    if binding is None or binding[1].startswith(('param:','cell:tdz-','class:')): fail('UNSUPPORTED_FEATURE','JavaScript async try await operand')
                                elif operand.get('type')!='Literal' or 'regex' in operand: fail('UNSUPPORTED_FEATURE','JavaScript async try await operand')
                                value,value_kind=expression(operand,body,active_scope,depth+1);value=dynamic_value(value,value_kind,body);entries=sorted(active_scope.items())
                                if len(entries)>64 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) for _,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript await live scope')
                                continuation,awaited,rejected,catch_id=(ident() for _ in range(4));params=[{'id':awaited,'type':{'kind':'dynamic'}},{'id':rejected,'type':{'kind':'bool'}}];captures=[];next_scope={}
                                for name,(old,scope_kind) in entries:
                                    param=ident();params.append({'id':param,'type':descriptor(scope_kind)});captures.append(old);next_scope[name]=(param,scope_kind)
                                handler=statement.get('handler');finalizer=statement.get('finalizer');catch_name=handler.get('param',{}).get('name') if handler and handler.get('param') else None
                                def cleanup_region(items,include_catch=False):
                                    target_scope=dict(next_scope);target_mutable=dict(active_mutable)
                                    if include_catch and catch_name is not None: target_scope[catch_name]=(catch_id,'dynamic');target_mutable[catch_name]=True
                                    pending=list(items)
                                    while pending:
                                        part=pending.pop()
                                        if isinstance(part,list): pending.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
                                        target=part.get('left') if part.get('type')=='AssignmentExpression' else part.get('argument') if part.get('type')=='UpdateExpression' else None
                                        if isinstance(target,dict) and target.get('type')=='Identifier':
                                            name=target.get('name');binding=target_scope.get(name)
                                            if name==catch_name and include_catch or binding is not None and not binding[1].startswith('cell:'): fail('UNSUPPORTED_FEATURE','JavaScript async cleanup local state')
                                        pending.extend(part.values())
                                    return statements(items,target_scope,target_mutable,depth+1)
                                catch_body=cleanup_region(handler['body']['body'],True) if handler else [{'op':'jsThrow','value':catch_id}]
                                final_body=cleanup_region(finalizer['body']) if finalizer else []
                                try_body=[{'op':'if','condition':rejected,'then':[{'op':'jsThrow','value':awaited}],'else':[]}]
                                if inner['type']=='ReturnStatement': try_body.append({'op':'return','value':awaited})
                                continued=[{'op':'jsTry','body':try_body,'catchId':catch_id,'catch':catch_body,'finally':final_body}]
                                continued.extend(lower_async_sequence(sequence[index+1:],next_scope,dict(active_mutable),loop_context));definitions.append({'op':'function','id':continuation,'params':params,'returns':{'kind':'dynamic'},'body':continued});body.append({'op':'jsAsyncAwait','value':value,'callee':continuation,'captures':captures});return body
                            if kind in ('BreakStatement','ContinueStatement'):
                                if loop_context is None: fail('UNSUPPORTED_FEATURE','JavaScript async loop transfer')
                                label=statement.get('label');target_loop=async_loop_target(loop_context,label.get('name') if label else None);body.extend(async_loop_transfer(active_scope,active_mutable,target_loop,kind=='ContinueStatement'));return body
                            if kind in ('WhileStatement','ForStatement'):
                                if kind=='ForStatement' and statement.get('init') is not None:
                                    body.extend(statements([{'type':'ExpressionStatement','expression':statement['init']}],active_scope,active_mutable,depth+1))
                                entries=sorted(active_scope.items())
                                if len(entries)>64 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) for _,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript async loop live scope')
                                names=[name for name,_ in entries];kinds=[binding[1] for _,binding in entries];initial=[binding[0] for _,binding in entries];check_id,exit_id=(ident() for _ in range(2))
                                def loop_params():
                                    params=[];inner={}
                                    for name,scope_kind in zip(names,kinds):
                                        param=ident();params.append({'id':param,'type':descriptor(scope_kind)});inner[name]=(param,scope_kind)
                                    return params,inner
                                exit_params,exit_scope=loop_params();exit_body=lower_async_sequence(sequence[index+1:],exit_scope,dict(active_mutable),loop_context);definitions.append({'op':'function','id':exit_id,'params':exit_params,'returns':{'kind':'dynamic'},'body':exit_body})
                                check_params,check_scope=loop_params();check_body=[];condition_node=statement.get('test') or {'type':'Literal','value':True};condition,condition_kind=expression(condition_node,check_body,check_scope,depth+1);condition=truthy(condition,condition_kind,check_body)
                                context={'names':names,'kinds':kinds,'check':check_id,'exit':exit_id,'update':statement.get('update') if kind=='ForStatement' else None,'labels':statement.get('_asyncLabels',[]),'parent':loop_context};loop_body=statement.get('body',{});loop_items=loop_body.get('body',[]) if loop_body.get('type')=='BlockStatement' else [loop_body]
                                yes=lower_async_sequence(loop_items,dict(check_scope),dict(active_mutable),context);no=async_loop_transfer(dict(check_scope),dict(active_mutable),context,False);check_body.append({'op':'if','condition':condition,'then':yes,'else':no});definitions.append({'op':'function','id':check_id,'params':check_params,'returns':{'kind':'dynamic'},'body':check_body});body.append({'op':'jsAsyncContinue','callee':check_id,'args':initial});return body
                            if kind=='IfStatement':
                                condition,condition_kind=expression(statement['test'],body,active_scope,depth+1);condition=truthy(condition,condition_kind,body);tail=sequence[index+1:]
                                yes_node=statement['consequent'];no_node=statement.get('alternate')
                                yes_items=yes_node.get('body',[]) if yes_node.get('type')=='BlockStatement' else [yes_node]
                                no_items=[] if no_node is None else no_node.get('body',[]) if no_node.get('type')=='BlockStatement' else [no_node]
                                yes_body=lower_async_sequence(yes_items+tail,dict(active_scope),dict(active_mutable),loop_context);no_body=lower_async_sequence(no_items+tail,dict(active_scope),dict(active_mutable),loop_context);body.append({'op':'if','condition':condition,'then':yes_body,'else':no_body});return body
                            if kind=='ReturnStatement' and isinstance(statement.get('argument'),dict) and statement['argument'].get('type')=='AwaitExpression': await_node=statement['argument'];target='return'
                            elif kind=='ExpressionStatement':
                                expr=statement.get('expression',{})
                                if expr.get('type')=='AwaitExpression': await_node=expr;target='discard'
                                elif expr.get('type')=='AssignmentExpression' and isinstance(expr.get('right'),dict) and expr['right'].get('type')=='AwaitExpression': await_node=expr['right'];target=expr['left']
                            elif kind=='VariableDeclaration' and len(statement.get('declarations',[]))==1:
                                init=statement['declarations'][0].get('init')
                                if isinstance(init,dict) and init.get('type')=='AwaitExpression': await_node=init;declaration=statement
                            if await_node is None:
                                if kind=='VariableDeclaration' and len(statement.get('declarations',[]))==1 and statement['declarations'][0].get('id',{}).get('name') in (await_assigned_names|async_loop_update_names|async_cleanup_assigned_names):
                                    source=copy.deepcopy(statement);init=source['declarations'][0].get('init')
                                    if init is None: initial=ident();body.append({'op':'jsUndefined','id':initial})
                                    else: initial,initial_kind=expression(init,body,active_scope,depth+1);initial=dynamic_value(initial,initial_kind,body)
                                    temp='@await-initial:'+ident();active_scope[temp]=(initial,'dynamic');active_mutable[temp]=False;source['declarations'][0]['init']={'type':'Identifier','name':temp};allowed_decls.add(id(source));body.extend(statements([source],active_scope,active_mutable,depth+1));active_scope.pop(temp,None);active_mutable.pop(temp,None)
                                else: body.extend(statements([statement],active_scope,active_mutable,depth+1))
                                if kind=='ReturnStatement': return body
                                continue
                            value,value_kind=expression(await_node['argument'],body,active_scope,depth+1);value=dynamic_value(value,value_kind,body)
                            entries=sorted(active_scope.items())
                            if len(entries)>64 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) for _,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript await live scope')
                            continuation,awaited,rejected=(ident() for _ in range(3));params=[{'id':awaited,'type':{'kind':'dynamic'}},{'id':rejected,'type':{'kind':'bool'}}];captures=[];next_scope={}
                            for name,(old,scope_kind) in entries:
                                param=ident();params.append({'id':param,'type':descriptor(scope_kind)});captures.append(old);next_scope[name]=(param,scope_kind)
                            next_mutable=dict(active_mutable);continued=[{'op':'if','condition':rejected,'then':[{'op':'jsThrow','value':awaited}],'else':[]}]
                            if target=='return': continued.append({'op':'return','value':awaited})
                            else:
                                if declaration is not None:
                                    source=copy.deepcopy(declaration);source['declarations'][0]['init']={'type':'Identifier','name':'@await-value'};allowed_decls.add(id(source));next_scope['@await-value']=(awaited,'dynamic');next_mutable['@await-value']=False
                                    continued.extend(statements([source],next_scope,next_mutable,depth+1));next_scope.pop('@await-value',None);next_mutable.pop('@await-value',None)
                                elif isinstance(target,dict):
                                    next_scope['@await-value']=(awaited,'dynamic');next_mutable['@await-value']=False
                                    source={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':target,'right':{'type':'Identifier','name':'@await-value'}}};continued.extend(statements([source],next_scope,next_mutable,depth+1));next_scope.pop('@await-value',None);next_mutable.pop('@await-value',None)
                                continued.extend(lower_async_sequence(sequence[index+1:],next_scope,next_mutable,loop_context))
                            definitions.append({'op':'function','id':continuation,'params':params,'returns':{'kind':'dynamic'},'body':continued});body.append({'op':'jsAsyncAwait','value':value,'callee':continuation,'captures':captures});return body
                        if nested_context is not None:
                            body.append({'op':'jsAsyncContinue','callee':nested_context['normal'],'args':[active_scope[name][0] for name in nested_context['names']]});return body
                        if loop_context is not None:
                            body.extend(async_loop_transfer(active_scope,active_mutable,loop_context,True));return body
                        if not body or body[-1].get('op') not in ('return','returnUnit','throw','throwValue','jsThrow','jsAsyncAwait','jsAsyncContinue'):
                            undefined=ident();body.extend([{'op':'jsUndefined','id':undefined},{'op':'return','value':undefined}])
                        return body
                    def async_loop_transfer(scope_now,mutable_now,context,again):
                        region=[]
                        if again and context['update'] is not None: region.extend(statements([{'type':'ExpressionStatement','expression':context['update']}],scope_now,mutable_now,depth+1))
                        args=[]
                        for name,expected in zip(context['names'],context['kinds']):
                            binding=scope_now.get(name)
                            if binding is None or binding[1]!=expected: fail('UNSUPPORTED_FEATURE','JavaScript async loop state type')
                            args.append(binding[0])
                        region.append({'op':'jsAsyncContinue','callee':context['check'] if again else context['exit'],'args':args});return region
                    body=lower_async_sequence(async_items,local,arrow_mutable)
                elif is_generator:
                    if items is None: fail('INVALID_FORMAT','JavaScript generator body')
                    fn_strict=function_strict
                    if local_lexicals.intersection(local): fail('UNSUPPORTED_FEATURE','JavaScript generator lexical shadow')
                    generator_body_id=None;generator_body_params=None;generator_body_captures=None;generator_scope=local
                    if generator_prepared:
                        entries=sorted(local.items())
                        if len(entries)>64 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) for _,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript generator prepared live scope')
                        generator_body_id=ident();body_receiver=ident();generator_body_params=[{'id':body_receiver,'type':{'kind':'dynamic'}}];generator_body_captures=[];generator_scope={}
                        for name,(value,scope_kind) in entries:
                            param=ident();generator_body_params.append({'id':param,'type':descriptor(scope_kind)});generator_body_captures.append(value);generator_scope[name]=(param,scope_kind)
                    gen_items=items[1:] if items and items[0].get('directive')=='use strict' else items;accepted_yields=set()
                    if is_async_generator:
                        expanded=[]
                        for item in gen_items:
                            value=item.get('expression') if item.get('type')=='ExpressionStatement' else item.get('argument') if item.get('type')=='ReturnStatement' else None
                            if isinstance(value,dict) and value.get('type')=='YieldExpression' and not value.get('delegate') and isinstance(value.get('argument'),dict) and value['argument'].get('type')=='AwaitExpression':
                                temporary='@async-generator-await:'+ident();source={'type':'VariableDeclaration','kind':'const','declarations':[{'type':'VariableDeclarator','id':{'type':'Identifier','name':temporary},'init':value['argument']}]};replacement=copy.deepcopy(item);replacement_value=replacement.get('expression') if item['type']=='ExpressionStatement' else replacement['argument'];replacement_value['argument']={'type':'Identifier','name':temporary};expanded.extend([source,replacement])
                            else: expanded.append(item)
                        gen_items=expanded
                    def async_generator_await_form(statement):
                        kind=statement.get('type');target=None
                        part=statement.get('expression') if kind=='ExpressionStatement' else statement.get('argument') if kind in ('ReturnStatement','ThrowStatement') else None
                        if kind=='ExpressionStatement' and isinstance(part,dict) and part.get('type')=='AssignmentExpression' and part.get('operator')=='=' and part.get('left',{}).get('type')=='Identifier': target=('assign',part['left']['name']);part=part.get('right')
                        elif kind=='VariableDeclaration' and statement.get('kind') in ('let','const') and len(statement.get('declarations',[]))==1 and statement['declarations'][0].get('id',{}).get('type')=='Identifier': target=('declaration',statement['declarations'][0]['id']['name']);part=statement['declarations'][0].get('init')
                        return (part,target) if isinstance(part,dict) and part.get('type')=='AwaitExpression' else (None,None)
                    if is_async_generator:
                        async_generator_declared=set();async_forawait_closures=set()
                        def inspect_async_generator(items,in_control=False,in_loop=False,protected=False,in_for_await=False,for_await_name=None,for_await_labels=()):
                            for index,item in enumerate(items):
                                item_kind=item.get('type');awaited,await_target=async_generator_await_form(item)
                                if item_kind=='IfStatement':
                                    tests=[item.get('test')]
                                    for arm in (item.get('consequent'),item.get('alternate')):
                                        if arm is not None: inspect_async_generator(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],True,in_loop,protected,in_for_await,for_await_name,for_await_labels)
                                elif item_kind=='LabeledStatement':
                                    if in_control and not in_for_await: fail('UNSUPPORTED_FEATURE','nested JavaScript async generator labelled loop')
                                    labelled=item;labels=[]
                                    while labelled.get('type')=='LabeledStatement':
                                        label=labelled.get('label',{});label_name=label.get('name')
                                        if label.get('type')!='Identifier' or label_name in labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator loop label')
                                        labels.append(label_name);labelled=labelled.get('body',{})
                                    if labelled.get('_asyncLexicalLabels') is not None:
                                        inspect_async_generator([labelled],in_control,in_loop,protected,in_for_await,for_await_name,for_await_labels+tuple(labels));continue
                                    if labelled.get('type')!='ForOfStatement' or not labelled.get('await'): fail('UNSUPPORTED_FEATURE','JavaScript async generator labelled statement')
                                    labelled['_generatorLabels']=labels;inspect_async_generator([labelled],in_control,in_loop,protected,in_for_await,for_await_name,for_await_labels);continue
                                elif item_kind=='ForOfStatement':
                                    if not item.get('await') or in_control and not in_for_await: fail('UNSUPPORTED_FEATURE','nested JavaScript async generator for-await')
                                    left=item.get('left',{});decls=left.get('declarations',[])
                                    if left.get('type')!='VariableDeclaration' or left.get('kind') not in ('let','const') or len(decls)!=1 or decls[0].get('id',{}).get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await binding')
                                    name=decls[0]['id']['name'];body=item.get('body',{});body_items=body.get('body',[]) if body.get('type')=='BlockStatement' else [body]
                                    lexical_closure_names=set();lexical_scan=list(body_items)
                                    while lexical_scan:
                                        part=lexical_scan.pop()
                                        if isinstance(part,list): lexical_scan.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): continue
                                        if part.get('type')=='CatchClause' and isinstance(part.get('param'),dict) and part['param'].get('type')=='Identifier': lexical_closure_names.add(part['param']['name'])
                                        if part.get('type')=='ForStatement' and isinstance(part.get('init'),dict) and part['init'].get('type')=='VariableDeclaration':
                                            lexical_closure_names.update(decl.get('id',{}).get('name') for decl in part['init'].get('declarations',[]) if decl.get('id',{}).get('type')=='Identifier')
                                        lexical_scan.extend(part.values())
                                    def mark_initializer_class(candidate,depth=0):
                                        if depth>8: fail('RESOURCE_LIMIT','JavaScript lexical nested class depth')
                                        elements=candidate.get('body',{}).get('body',[]);heritage=candidate.get('superClass');computed=[element.get('key') for element in elements if element.get('computed')];static_eager=[element.get('body') if element.get('type')=='StaticBlock' else element.get('value') for element in elements if element.get('type')=='StaticBlock' or element.get('static') and element.get('type')=='PropertyDefinition'];eager=[heritage,computed,static_eager];supported=True;suspended=[False,False,False]
                                        for group_index,group in enumerate(eager):
                                            pending_eager=[group]
                                            while pending_eager:
                                                part=pending_eager.pop()
                                                if isinstance(part,list): pending_eager.extend(part);continue
                                                if not isinstance(part,dict): continue
                                                if part.get('type') in ('AwaitExpression','YieldExpression'):
                                                    suspended[group_index]=True
                                                    if group_index==2: supported=False
                                                elif part.get('type') in ('ArrowFunctionExpression','FunctionExpression') and group_index in (0,1):
                                                    part['_lexicalInitializerClosure']=True;async_forawait_closures.add(id(part));continue
                                                elif part.get('type')=='ClassExpression' and group_index in (0,1):
                                                    if not mark_initializer_class(part,depth+1): supported=False;break
                                                    if part.get('_lexicalClassSuspended'): suspended[group_index]=True
                                                    continue
                                                elif part.get('type') in ('AssignmentExpression','UpdateExpression') and group_index in (0,1): pass
                                                elif part.get('type') in ('AssignmentExpression','UpdateExpression','ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): supported=False;break
                                                pending_eager.extend(part.values())
                                        if (suspended[0] or suspended[1]) and len(computed)>64: supported=False
                                        if supported:
                                            candidate['_lexicalInitializerClass']=True;candidate['_lexicalClassSuspended']=suspended[0] or suspended[1];async_forawait_closures.add(id(candidate))
                                        return supported
                                    closure_scan=list(body_items)
                                    while closure_scan:
                                        part=closure_scan.pop()
                                        if isinstance(part,list): closure_scan.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('type')=='ForStatement' and isinstance(part.get('init'),dict) and part['init'].get('type')=='VariableDeclaration':
                                            declaration=part['init'].get('declarations',[]);inner=part.get('body',{});steps=inner.get('body',[]) if inner.get('type')=='BlockStatement' else [inner]
                                            for decl in declaration:
                                                initializer=decl.get('init');pending=[initializer]
                                                while pending:
                                                    candidate=pending.pop()
                                                    if isinstance(candidate,list): pending.extend(candidate);continue
                                                    if not isinstance(candidate,dict): continue
                                                    if candidate.get('type') in ('ArrowFunctionExpression','FunctionExpression'):
                                                        candidate['_lexicalInitializerClosure']=True;async_forawait_closures.add(id(candidate));continue
                                                    if candidate.get('type')=='ClassExpression':
                                                        mark_initializer_class(candidate);continue
                                                    if candidate.get('type') in ('FunctionDeclaration','ClassDeclaration'): continue
                                                    pending.extend(candidate.values())
                                            if declaration and all(decl.get('id',{}).get('type')=='Identifier' for decl in declaration) and steps:
                                                loop_names={decl['id']['name'] for decl in declaration};search=list(steps)
                                                def closure_number(node):
                                                    if not isinstance(node,dict): return False
                                                    if node.get('type')=='Literal': return type(node.get('value')) in (int,float)
                                                    if node.get('type')=='Identifier': return node.get('name') in lexical_closure_names
                                                    if node.get('type')=='UnaryExpression': return node.get('operator') in ('+','-') and closure_number(node.get('argument'))
                                                    return node.get('type')=='BinaryExpression' and node.get('operator') in ('+','-','*','/','%') and closure_number(node.get('left')) and closure_number(node.get('right'))
                                                while search:
                                                    sub=search.pop()
                                                    if isinstance(sub,list): search.extend(sub);continue
                                                    if not isinstance(sub,dict): continue
                                                    if sub.get('type')=='YieldExpression':
                                                        closure=sub.get('argument')
                                                        if isinstance(closure,dict) and closure.get('type')=='ArrowFunctionExpression' and not closure.get('params') and not closure.get('async') and closure_number(closure.get('body')): async_forawait_closures.add(id(closure));continue
                                                    if sub.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): continue
                                                    search.extend(sub.values())
                                        closure_scan.extend(part.values())
                                    pending_body=list(body_items)
                                    while pending_body:
                                        child=pending_body.pop()
                                        if isinstance(child,list): pending_body.extend(child);continue
                                        if not isinstance(child,dict): continue
                                        if child.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'):
                                            if id(child) in async_forawait_closures: continue
                                            fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await closure')
                                        pending_body.extend(child.values())
                                    inspect_async_generator(body_items,True,True,False,True,name,tuple(dict.fromkeys(tuple(item.get('_generatorLabels',[]))+tuple(for_await_labels))));tests=[item.get('right')]
                                elif item_kind=='TryStatement':
                                    if (protected or in_control) and not in_for_await: fail('UNSUPPORTED_FEATURE','nested JavaScript async generator try')
                                    handler=item.get('handler');finalizer=item.get('finalizer')
                                    if in_for_await:
                                        item['_asyncForAwaitTry']=True
                                        if handler is not None and handler.get('param') is not None and handler['param'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await catch binding')
                                        def inspect_protected_items(items,level=0):
                                            if level>8: fail('RESOURCE_LIMIT','JavaScript async generator for-await protected depth')
                                            for child in items:
                                                kind=child.get('type')
                                                if kind=='IfStatement':
                                                    for arm in (child.get('consequent'),child.get('alternate')):
                                                        if arm is not None: inspect_protected_items(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],level+1)
                                                    continue
                                                if kind=='LabeledStatement':
                                                    labelled=child
                                                    while labelled.get('type')=='LabeledStatement': labelled=labelled.get('body',{})
                                                    if not (labelled.get('type')=='ForOfStatement' and labelled.get('await') or labelled.get('type')=='ForStatement' and isinstance(labelled.get('init'),dict) and labelled['init'].get('type')=='VariableDeclaration'): fail('UNSUPPORTED_FEATURE','JavaScript async generator protected label')
                                                    continue
                                                if kind=='ForOfStatement' and child.get('await'): continue
                                                if kind=='TryStatement':
                                                    nested_handler=child.get('handler');nested_final=child.get('finalizer')
                                                    for block in [child.get('block',{})]+([nested_handler['body']] if nested_handler else [])+([nested_final] if nested_final else []): inspect_protected_items(block.get('body',[]),level+1)
                                                    continue
                                                if kind in ('WhileStatement','ForStatement'):
                                                    if kind=='ForStatement':
                                                        init=child.get('init');update=child.get('update')
                                                        if init is not None and init.get('type')!='VariableDeclaration' and (init.get('type')!='AssignmentExpression' or init.get('operator')!='=' or init.get('left',{}).get('type')!='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript async generator protected for initializer')
                                                        if update is not None and not (init is not None and init.get('type')=='VariableDeclaration' or update.get('type')=='AssignmentExpression' and update.get('operator')=='=' and update.get('left',{}).get('type')=='Identifier' or update.get('type')=='UpdateExpression' and update.get('operator') in ('++','--') and update.get('argument',{}).get('type')=='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript async generator protected for update')
                                                    body=child.get('body',{});inspect_protected_items(body.get('body',[]) if body.get('type')=='BlockStatement' else [body],level+1);continue
                                                if kind in ('BreakStatement','ContinueStatement'):
                                                    if child.get('label') is not None and child['label'].get('name') not in for_await_labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await labelled transfer')
                                                    continue
                                                if kind not in ('ExpressionStatement','ReturnStatement','ThrowStatement'): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await try statement')
                                                part=child.get('expression') if kind=='ExpressionStatement' else child.get('argument')
                                                if isinstance(part,dict) and part.get('type')=='AssignmentExpression': part=part.get('right')
                                                if isinstance(part,dict) and part.get('type')=='YieldExpression' and isinstance(part.get('argument'),dict) and part['argument'].get('type')=='AwaitExpression' and not part.get('_lexicalAwaitYield'): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await try nested await')
                                        for block in [item.get('block',{})]+([handler['body']] if handler else [])+([finalizer] if finalizer else []): inspect_protected_items(block.get('body',[]))
                                    elif handler is not None and handler.get('param') is not None and handler['param'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async generator catch binding')
                                    for block in [item.get('block',{})]+([handler['body']] if handler else [])+([finalizer] if finalizer else []): inspect_async_generator(block.get('body',[]),True,in_loop,True,in_for_await,for_await_name,for_await_labels)
                                    continue
                                elif item_kind in ('WhileStatement','ForStatement'):
                                    if protected and not in_for_await: fail('UNSUPPORTED_FEATURE','JavaScript async generator protected loop')
                                    lexical=item.get('init') if item_kind=='ForStatement' and isinstance(item.get('init'),dict) and item['init'].get('type')=='VariableDeclaration' else None
                                    if lexical is not None:
                                        decls=lexical.get('declarations',[]);body=item.get('body',{});steps=body.get('body',[]) if body.get('type')=='BlockStatement' else [body]
                                        if not in_for_await or lexical.get('kind') not in ('let','const') or not 1<=len(decls)<=8 or any(decl.get('id',{}).get('type')!='Identifier' for decl in decls): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical loop')
                                        loop_names=[decl['id']['name'] for decl in decls]
                                        if len(set(loop_names))!=len(loop_names): fail('INVALID_PROGRAM','JavaScript async generator lexical duplicate')
                                        test=item.get('test');update=item.get('update');yield_count=[0]
                                        def numeric_expr(node,allow_other=False):
                                            if not isinstance(node,dict): return False
                                            kind=node.get('type')
                                            if kind=='Literal': return type(node.get('value')) in (int,float)
                                            if kind=='Identifier': return node.get('name') in loop_names or allow_other
                                            if kind=='UnaryExpression': return node.get('operator') in ('+','-') and numeric_expr(node.get('argument'),allow_other)
                                            if kind=='BinaryExpression': return node.get('operator') in ('+','-','*','/','%') and numeric_expr(node.get('left'),allow_other) and numeric_expr(node.get('right'),allow_other)
                                            return False
                                        def numeric_condition(node):
                                            if node is None: return True
                                            if node.get('type')=='Literal' and type(node.get('value')) is bool: return True
                                            return node.get('type')=='BinaryExpression' and node.get('operator') in ('<','<=','>','>=','===','!==') and numeric_expr(node.get('left')) and numeric_expr(node.get('right'))
                                        update_parts=update.get('expressions',[]) if isinstance(update,dict) and update.get('type')=='SequenceExpression' else [update] if update is not None else []
                                        dynamic_lexical=any(not numeric_expr(decl.get('init'),True) for decl in decls) or any(isinstance(part,dict) and part.get('type')=='AssignmentExpression' and not numeric_expr(part.get('right')) for part in update_parts)
                                        for decl in decls:
                                            pending=[decl.get('init')]
                                            while pending:
                                                part=pending.pop()
                                                if isinstance(part,list): pending.extend(part);continue
                                                if not isinstance(part,dict): continue
                                                if numeric_coercion=='extended' and part.get('type')=='Identifier' and part.get('name') not in loop_names: dynamic_lexical=True
                                                pending.extend(part.values())
                                        search=list(steps)
                                        while search:
                                            part=search.pop()
                                            if isinstance(part,list): search.extend(part);continue
                                            if not isinstance(part,dict): continue
                                            if part.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): continue
                                            if part.get('type')=='AssignmentExpression' and part.get('left',{}).get('name') in loop_names and not numeric_expr(part.get('right')): dynamic_lexical=True
                                            search.extend(part.values())
                                        if dynamic_lexical and numeric_coercion!='extended': fail('UNSUPPORTED_FEATURE','JavaScript dynamic lexical loop requires extended coercion')
                                        def safe_dynamic(node):
                                            pending=[node]
                                            while pending:
                                                part=pending.pop()
                                                if isinstance(part,list): pending.extend(part);continue
                                                if not isinstance(part,dict): continue
                                                if part.get('_lexicalInitializerClosure') or part.get('_lexicalInitializerClass'): continue
                                                if part.get('type') in ('AwaitExpression','YieldExpression','AssignmentExpression','UpdateExpression','FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): return False
                                                pending.extend(part.values())
                                            return True
                                        def safe_update_value(node,level=0):
                                            if not isinstance(node,dict) or level>16: return False
                                            if node.get('_lexicalInitializerClosure'): return True
                                            if node.get('_lexicalInitializerClass'):
                                                if node.get('_lexicalClassSuspended'):
                                                    eager=([node['superClass']] if node.get('superClass') is not None else [])+[element['key'] for element in node.get('body',{}).get('body',[]) if element.get('computed')]
                                                    if not all(safe_update_value(value,level+1) for value in eager): return False
                                                    node['_lexicalRecursiveSuspension']=True
                                                return True
                                            kind=node.get('type')
                                            if kind in ('AwaitExpression','YieldExpression'):
                                                if not safe_update_value(node.get('argument'),level+1): return False
                                                node['_lexicalSuspendedOperand']=True;node['_lexicalRecursiveSuspension']=True;return True
                                            if kind=='UnaryExpression' and node.get('operator') in ('!','+','-','~','typeof','void'): children=(node.get('argument'),)
                                            elif kind=='SequenceExpression':
                                                children=tuple(node.get('expressions',[]))
                                                if not children or len(children)>64: return False
                                            elif kind=='BinaryExpression' and node.get('operator')=='in' and node.get('left',{}).get('type')=='PrivateIdentifier':
                                                children=(node.get('right'),)
                                            elif kind=='BinaryExpression' and node.get('operator') in ('+','-','*','/','%','**','===','!==','<','<=','>','>='):
                                                children=(node.get('left'),node.get('right'))
                                            elif kind=='LogicalExpression' and node.get('operator') in ('&&','||','??'):
                                                children=(node.get('left'),node.get('right'))
                                            elif kind=='ConditionalExpression': children=(node.get('test'),node.get('consequent'),node.get('alternate'))
                                            elif kind=='ArrayExpression':
                                                elements=node.get('elements',[])
                                                if len(elements)>256: return False
                                                children=tuple(item.get('argument') if item.get('type')=='SpreadElement' else item for item in elements if item is not None)
                                            elif kind=='ObjectExpression':
                                                properties=node.get('properties',[])
                                                if len(properties)>256 or any(prop.get('type') not in ('Property','SpreadElement') or prop.get('type')=='Property' and prop.get('kind') not in ('init','get','set') for prop in properties): return safe_dynamic(node)
                                                for prop in properties:
                                                    if prop.get('type')=='Property' and (prop.get('method') or prop.get('kind') in ('get','set')):
                                                        pending=[prop.get('value')]
                                                        while pending:
                                                            part=pending.pop()
                                                            if isinstance(part,list): pending.extend(part);continue
                                                            if not isinstance(part,dict): continue
                                                            if part.get('type')=='Super': continue
                                                            pending.extend(part.values())
                                                children=tuple(child for prop in properties for child in ((prop.get('argument'),) if prop.get('type')=='SpreadElement' else (prop.get('key'),prop.get('value')) if prop.get('computed') else (prop.get('value'),)))
                                            elif kind=='ChainExpression': children=(node.get('expression'),)
                                            elif kind=='MemberExpression':
                                                if node.get('object',{}).get('type')=='Super': children=(node.get('property'),) if node.get('computed') else ()
                                                else: children=(node.get('object'),node.get('property')) if node.get('computed') else (node.get('object'),)
                                            elif kind=='CallExpression':
                                                if node.get('callee',{}).get('type')=='Super' or len(node.get('arguments',[]))>64: return False
                                                children=(node.get('callee'),*(arg.get('argument') if arg.get('type')=='SpreadElement' else arg for arg in node.get('arguments',[])))
                                            elif kind in ('AssignmentExpression','UpdateExpression'):
                                                if kind=='AssignmentExpression' and node.get('operator') not in ('=','+=','-=','*=','/=','%=','**=','<<=','>>=','>>>=','&=','|=','^=','&&=','||=','??=') or kind=='UpdateExpression' and node.get('operator') not in ('++','--'): return False
                                                target=node.get('left') if kind=='AssignmentExpression' else node.get('argument');target_kind=target.get('type') if isinstance(target,dict) else None
                                                if target_kind=='Identifier': children=(node.get('right'),) if kind=='AssignmentExpression' else ()
                                                elif target_kind=='MemberExpression' and not target.get('optional'):
                                                    children=(target.get('property'),) if target.get('object',{}).get('type')=='Super' and target.get('computed') else () if target.get('object',{}).get('type')=='Super' else (target.get('object'),target.get('property')) if target.get('computed') else (target.get('object'),)
                                                    if kind=='AssignmentExpression': children=children+(node.get('right'),)
                                                else: return False
                                            else: return safe_dynamic(node)
                                            if not all(safe_update_value(child,level+1) for child in children): return False
                                            if kind not in ('CallExpression','MemberExpression','ArrayExpression','ObjectExpression') or node.get('optional') or any(isinstance(child,dict) and child.get('_lexicalRecursiveSuspension') for child in children): node['_lexicalRecursiveSuspension']=True
                                            return True
                                        if any(not isinstance(decl.get('init'),dict) or not (safe_update_value(decl.get('init')) if dynamic_lexical else numeric_expr(decl.get('init'),True)) for decl in decls): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical initializer')
                                        if not (test is None or safe_dynamic(test) if dynamic_lexical else numeric_condition(test)): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical test')
                                        def inspect_lexical_steps(items,level=0,catch_names=frozenset(),local_labels=()):
                                            for step in items:
                                                kind=step.get('type')
                                                if kind=='IfStatement':
                                                    test=step.get('test')
                                                    if not numeric_condition(test) and not safe_dynamic(test): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical condition')
                                                    for arm in (step.get('consequent'),step.get('alternate')):
                                                        if arm is not None: inspect_lexical_steps(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],level,catch_names,local_labels)
                                                elif kind=='LabeledStatement':
                                                    labelled=step;labels=[]
                                                    while labelled.get('type')=='LabeledStatement':
                                                        label=labelled.get('label',{});name=label.get('name')
                                                        if label.get('type')!='Identifier' or name in labels or name in local_labels or name in for_await_labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical label')
                                                        labels.append(name);labelled=labelled.get('body',{})
                                                    if labelled.get('type') not in ('WhileStatement','ForStatement') or local_labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical nested label')
                                                    labelled['_asyncLexicalLabels']=labels;inspect_lexical_steps([labelled],level,catch_names,tuple(labels))
                                                elif kind in ('WhileStatement','ForStatement'):
                                                    if kind=='ForStatement' and isinstance(step.get('init'),dict) and step['init'].get('type')=='VariableDeclaration':
                                                        inspect_async_generator([step],True,True,False,in_for_await,for_await_name,for_await_labels+local_labels);yield_count[0]+=1;continue
                                                    if kind=='ForStatement':
                                                        for part in (step.get('init'),step.get('update')):
                                                            if part is None: continue
                                                            target=part.get('left') if part.get('type')=='AssignmentExpression' else part.get('argument') if part.get('type')=='UpdateExpression' else None
                                                            if lexical['kind']!='let' or not isinstance(target,dict) or target.get('type')!='Identifier' or target.get('name') not in loop_names or target.get('name') in catch_names or not (part.get('type')=='AssignmentExpression' and part.get('operator')=='=' and numeric_expr(part.get('right')) or part.get('type')=='UpdateExpression' and part.get('operator') in ('++','--')): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical inner for update')
                                                    test=step.get('test')
                                                    if test is not None and not numeric_condition(test) and not (isinstance(test,dict) and test.get('type')=='Identifier' and test.get('name') in catch_names): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical while condition')
                                                    body=step.get('body',{});inspect_lexical_steps(body.get('body',[]) if body.get('type')=='BlockStatement' else [body],level,catch_names,local_labels)
                                                elif kind=='TryStatement':
                                                    if level>=4: fail('RESOURCE_LIMIT','JavaScript async generator lexical try depth')
                                                    handler=step.get('handler');finalizer=step.get('finalizer');param=handler.get('param') if handler else None
                                                    if param is not None and param.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical catch binding')
                                                    inspect_lexical_steps(step['block'].get('body',[]),level+1,catch_names,local_labels)
                                                    if handler is not None: inspect_lexical_steps(handler['body'].get('body',[]),level+1,catch_names|({param['name']} if param else set()),local_labels)
                                                    if finalizer is not None: inspect_lexical_steps(finalizer.get('body',[]),level+1,catch_names,local_labels)
                                                elif kind in ('BreakStatement','ContinueStatement'):
                                                    if step.get('label') is not None and step['label'].get('name') not in for_await_labels and step['label'].get('name') not in local_labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical transfer')
                                                elif kind in ('ExpressionStatement','ReturnStatement','ThrowStatement'):
                                                    part=step.get('expression',{}) if kind=='ExpressionStatement' else step.get('argument');assigned=isinstance(part,dict) and part.get('type') in ('AssignmentExpression','UpdateExpression')
                                                    if isinstance(part,dict) and part.get('type') in ('AssignmentExpression','UpdateExpression'):
                                                        target=part.get('left') if part['type']=='AssignmentExpression' else part.get('argument')
                                                        if not isinstance(target,dict) or target.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical assignment')
                                                        catch_assignment=dynamic_lexical or target.get('name') in catch_names or target.get('name') not in loop_names
                                                        if target.get('name') in loop_names and target.get('name') not in catch_names and lexical['kind']!='let': fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical assignment')
                                                        if part['type']=='UpdateExpression':
                                                            if part.get('operator') not in ('++','--'): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical update')
                                                            continue
                                                        if part.get('operator')!='=': fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical assignment')
                                                        part=part.get('right')
                                                        if not catch_assignment and isinstance(part,dict) and part.get('type')=='YieldExpression': fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical yield assignment')
                                                        if not catch_assignment and isinstance(part,dict) and part.get('type')=='AwaitExpression' and isinstance(part.get('argument'),dict) and part['argument'].get('type')=='Identifier' and part['argument'].get('name') in catch_names: fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical dynamic assignment')
                                                    if isinstance(part,dict) and part.get('type') in ('YieldExpression','AwaitExpression'):
                                                        arg=part.get('argument');is_yield=part['type']=='YieldExpression'
                                                        if is_yield: yield_count[0]+=1
                                                        if is_yield and isinstance(arg,dict) and arg.get('type')=='BinaryExpression' and numeric_coercion=='extended' and arg.get('operator') in ('+','-','*','/','%','**','===','!==','<','<=','>','>='):
                                                            left,right=arg.get('left'),arg.get('right');await_part=left if isinstance(left,dict) and left.get('type')=='AwaitExpression' else right if isinstance(right,dict) and right.get('type')=='AwaitExpression' else None;other=right if await_part is left else left
                                                            if await_part is not None and isinstance(other,dict) and other.get('type')=='Literal' and type(other.get('value')) in (int,float,str,bool) and safe_dynamic(await_part.get('argument')) and (not assigned or catch_assignment): await_part['_lexicalAwaitOperand']=True;continue
                                                        if is_yield and isinstance(arg,dict) and arg.get('type')=='AwaitExpression':
                                                            if assigned and not catch_assignment or not safe_dynamic(arg.get('argument')): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical nested await')
                                                            part['_lexicalAwaitYield']=True;continue
                                                        if is_yield and isinstance(arg,dict) and id(arg) in async_forawait_closures and not part.get('delegate'): continue
                                                        if is_yield and isinstance(arg,dict) and arg.get('type')=='ArrayExpression' and all(element is None or numeric_expr(element) for element in arg.get('elements',[])): continue
                                                        if assigned and not catch_assignment and not numeric_expr(arg): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical dynamic assignment')
                                                        if isinstance(arg,dict) and arg.get('type')=='Identifier' and arg.get('name') in catch_names: continue
                                                        if not part.get('delegate') and (arg is None and is_yield or numeric_expr(arg)): continue
                                                        if (not assigned or catch_assignment) and arg is not None and safe_dynamic(arg): continue
                                                        fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical suspension operand')
                                                    if part is None and kind=='ReturnStatement' or numeric_expr(part) or (not assigned or catch_assignment) and safe_dynamic(part): continue
                                                    fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical body')
                                                else: fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical body')
                                        inspect_lexical_steps(steps)
                                        if not yield_count[0]: fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical yield')
                                        update_parts=update.get('expressions',[]) if isinstance(update,dict) and update.get('type')=='SequenceExpression' else [update] if update is not None else []
                                        if lexical['kind']=='let' and (not update_parts and not dynamic_lexical or any(not isinstance(part,dict) or not (part.get('type')=='UpdateExpression' and part.get('operator') in ('++','--') and part.get('argument',{}).get('name') in loop_names or part.get('type')=='AssignmentExpression' and part.get('operator')=='=' and part.get('left',{}).get('name') in loop_names and (safe_update_value(part.get('right')) if dynamic_lexical else numeric_expr(part.get('right')))) for part in update_parts)): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await lexical update')
                                        if lexical['kind']=='const' and update_parts: fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await const update')
                                        def initializer_has_closure(initializer):
                                            pending=[initializer]
                                            while pending:
                                                part=pending.pop()
                                                if isinstance(part,list): pending.extend(part);continue
                                                if not isinstance(part,dict): continue
                                                if part.get('_lexicalInitializerClosure') or part.get('_lexicalInitializerClass'): return True
                                                pending.extend(part.values())
                                            return False
                                        item['_asyncForAwaitLexical']={'names':loop_names,'kind':lexical['kind'],'dynamic':dynamic_lexical,'initializerClosure':any(initializer_has_closure(decl.get('init')) for decl in decls)}
                                    elif item_kind=='ForStatement' and item.get('init') is not None and (item['init'].get('type')!='AssignmentExpression' or item['init'].get('operator')!='=' or item['init'].get('left',{}).get('type')!='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript async generator for initializer')
                                    update=item.get('update') if item_kind=='ForStatement' else None
                                    if lexical is None and update is not None and not (update.get('type')=='UpdateExpression' and update.get('operator') in ('++','--') and update.get('argument',{}).get('type')=='Identifier' or update.get('type')=='AssignmentExpression' and update.get('operator')=='=' and update.get('left',{}).get('type')=='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript async generator for update')
                                    tests=[item.get('test'),None if lexical is not None else item.get('init'),None if lexical is not None else update];body=item.get('body',{});inspect_async_generator(body.get('body',[]) if body.get('type')=='BlockStatement' else [body],True,True,protected,in_for_await,for_await_name,for_await_labels)
                                elif item_kind in ('BreakStatement','ContinueStatement'):
                                    if not in_loop or item.get('label') is not None and (not in_for_await or item['label'].get('name') not in for_await_labels): fail('UNSUPPORTED_FEATURE','JavaScript async generator loop transfer')
                                    continue
                                elif item_kind=='VariableDeclaration':
                                    decls=item.get('declarations',[])
                                    if in_control or item.get('kind') not in ('let','const') or len(decls)!=1 or decls[0].get('id',{}).get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript async generator declaration')
                                    name=decls[0]['id']['name']
                                    if name in async_generator_declared: fail('INVALID_PROGRAM','JavaScript async generator duplicate declaration')
                                    async_generator_declared.add(name);search=gen_items[:index]+[decls[0].get('init')]
                                    while search:
                                        child=search.pop()
                                        if isinstance(child,list): search.extend(child);continue
                                        if not isinstance(child,dict): continue
                                        if child.get('type')=='Identifier' and child.get('name')==name: fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical TDZ')
                                        search.extend(child.values())
                                    tests=[decls[0].get('init')]
                                elif item_kind in ('ExpressionStatement','ReturnStatement','ThrowStatement'):
                                    part=item.get('expression') if item_kind=='ExpressionStatement' else item.get('argument')
                                    if item_kind=='ExpressionStatement' and part is None: fail('UNSUPPORTED_FEATURE','JavaScript async generator expression')
                                    if isinstance(part,dict) and part.get('type') in ('AssignmentExpression','UpdateExpression'):
                                        private_target=protected and part.get('type')=='AssignmentExpression' and part.get('left',{}).get('type')=='MemberExpression' and part['left'].get('property',{}).get('type')=='PrivateIdentifier' and not part['left'].get('optional')
                                        if part.get('type')=='AssignmentExpression' and (part.get('operator')!='=' or part.get('left',{}).get('type')!='Identifier' and not private_target) or part.get('type')=='UpdateExpression' and (part.get('operator') not in ('++','--') or part.get('argument',{}).get('type')!='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript async generator assignment profile')
                                        if not private_target: part=part.get('right') if part['type']=='AssignmentExpression' else None
                                    tests=[part]
                                else: fail('UNSUPPORTED_FEATURE','JavaScript async generator control flow')
                                pending_async_generator=list(tests)
                                while pending_async_generator:
                                    child=pending_async_generator.pop()
                                    if isinstance(child,list): pending_async_generator.extend(child);continue
                                    if not isinstance(child,dict): continue
                                    if child.get('type')=='AwaitExpression' and child is not awaited and not child.get('_lexicalAwaitOperand') and not (in_for_await and any(isinstance(test,dict) and test.get('type')=='YieldExpression' and test.get('argument') is child for test in tests)): fail('UNSUPPORTED_FEATURE','JavaScript async generator suspension profile')
                                    if child.get('type')=='YieldExpression' and child not in tests: fail('UNSUPPORTED_FEATURE','JavaScript async generator nested yield')
                                    if child.get('type') in ('AssignmentExpression','UpdateExpression') and child not in tests: fail('UNSUPPORTED_FEATURE','JavaScript async generator expression mutation')
                                    pending_async_generator.extend(child.values())
                        inspect_async_generator(gen_items)
                    def generator_yield_form(statement):
                        kind=statement.get('type');candidate=statement.get('expression') if kind=='ExpressionStatement' else statement.get('argument') if kind=='ReturnStatement' else None;target=None
                        if kind=='ExpressionStatement' and isinstance(candidate,dict) and candidate.get('type')=='AssignmentExpression' and candidate.get('operator')=='=' and candidate.get('left',{}).get('type')=='Identifier': target=('assign',candidate['left']);candidate=candidate.get('right')
                        elif kind=='VariableDeclaration' and statement.get('kind') in ('let','const') and len(statement.get('declarations',[]))==1:
                            declaration=statement['declarations'][0]
                            if declaration.get('id',{}).get('type')=='Identifier': target=('declaration',statement);candidate=declaration.get('init')
                        if isinstance(candidate,dict) and candidate.get('type')=='YieldExpression': return candidate,target
                        return None,None
                    generator_loop_names=set();generator_lexical_loop_names=set();allowed_generator_closures=set()
                    def inspect_generator(statements,in_branch=False,in_loop=False):
                        for statement in statements:
                            kind=statement.get('type');candidate,target=generator_yield_form(statement)
                            if candidate is not None:
                                if in_branch and target is not None and target[0]=='declaration': fail('UNSUPPORTED_FEATURE','JavaScript generator branch declaration')
                                argument=candidate.get('argument')
                                if isinstance(argument,dict) and argument.get('type')=='ArrowFunctionExpression' and not candidate.get('delegate') and not argument.get('async') and not argument.get('generator') and not argument.get('params') and argument.get('body',{}).get('type')=='Identifier' and argument['body'].get('name') in generator_lexical_loop_names: allowed_generator_closures.add(id(argument))
                                if is_async_generator and isinstance(argument,dict) and id(argument) in async_forawait_closures: allowed_generator_closures.add(id(argument))
                                accepted_yields.add(id(candidate))
                            elif kind=='IfStatement':
                                for arm in (statement.get('consequent'),statement.get('alternate')):
                                    if arm is not None: inspect_generator(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],True,in_loop)
                            elif kind=='LabeledStatement':
                                labelled=statement;labels=[]
                                while labelled.get('type')=='LabeledStatement':
                                    label=labelled.get('label',{})
                                    if label.get('type')!='Identifier' or label.get('name') in labels: fail('UNSUPPORTED_FEATURE','JavaScript generator loop label')
                                    labels.append(label['name']);labelled=labelled.get('body',{})
                                if labelled.get('type') not in ('WhileStatement','ForStatement','ForOfStatement'): fail('UNSUPPORTED_FEATURE','JavaScript generator labelled statement')
                                labelled['_generatorLabels']=labels;inspect_generator([labelled],in_branch,in_loop)
                            elif kind=='ForOfStatement':
                                if statement.get('await') and not is_async_generator: fail('UNSUPPORTED_FEATURE','async JavaScript generator for-of')
                                left=statement.get('left',{});decls=left.get('declarations',[])
                                if left.get('type')!='VariableDeclaration' or left.get('kind') not in ('let','const') or len(decls)!=1 or decls[0].get('id',{}).get('type')!='Identifier' or decls[0].get('init') is not None: fail('UNSUPPORTED_FEATURE','JavaScript generator for-of binding')
                                name=decls[0]['id']['name'];source=statement.get('right',{});self_reference=source.get('type')=='Identifier' and source.get('name')==name;search=[] if self_reference else [source]
                                while search:
                                    part=search.pop()
                                    if isinstance(part,list): search.extend(part);continue
                                    if not isinstance(part,dict): continue
                                    if part.get('type')=='Identifier' and part.get('name')==name: fail('UNSUPPORTED_FEATURE','JavaScript generator for-of source shadow')
                                    search.extend(part.values())
                                body=statement.get('body',{});body_items=body.get('body',[]) if body.get('type')=='BlockStatement' else [body]
                                if statement.get('await'):
                                    generator_lexical_loop_names.add(name);statement['_generatorForOf']={'name':name,'tdz':self_reference};inspect_generator(body_items,True,True);continue
                                # Mutating subexpressions need their own state-aware CPS.
                                # Calls and property access are guarded during evaluation.
                                def for_of_expression(value):
                                    if value is None: return True
                                    pending=[value]
                                    while pending:
                                        part=pending.pop()
                                        if isinstance(part,list): pending.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('type') in ('AssignmentExpression','UpdateExpression','YieldExpression','AwaitExpression'): return False
                                        if part.get('type') in ('FunctionExpression','ArrowFunctionExpression'):
                                            if not (part.get('type')=='ArrowFunctionExpression' and not part.get('async') and not part.get('generator') and not part.get('params') and part.get('body',{}).get('type')=='Identifier' and part['body'].get('name')==name): return False
                                            continue
                                        pending.extend(part.values())
                                    return True
                                for_of_assignment=[False];for_of_outer_assignments=set()
                                def inspect_for_of_body(items,in_try=False):
                                    for item in items:
                                        item_kind=item.get('type');yielded,target=generator_yield_form(item)
                                        if yielded is not None:
                                            if item_kind!='ExpressionStatement' or not for_of_expression(yielded.get('argument')): fail('UNSUPPORTED_FEATURE','JavaScript generator for-of yield operand')
                                            if target is not None:
                                                if target[0]!='assign': fail('UNSUPPORTED_FEATURE','JavaScript generator for-of yield declaration')
                                                target_name=target[1]['name']
                                                if target_name==name:
                                                    if left['kind']!='let': fail('UNSUPPORTED_FEATURE','JavaScript generator const for-of assignment')
                                                    for_of_assignment[0]=True
                                                else: for_of_outer_assignments.add(target_name)
                                        elif item_kind=='IfStatement':
                                            if not for_of_expression(item.get('test')): fail('UNSUPPORTED_FEATURE','JavaScript generator for-of condition')
                                            for arm in (item.get('consequent'),item.get('alternate')):
                                                if arm is not None: inspect_for_of_body(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],in_try)
                                        elif item_kind in ('WhileStatement','ForStatement') and not in_try:
                                            if item_kind=='ForStatement' and (item.get('init') is not None or item.get('update') is not None): fail('UNSUPPORTED_FEATURE','protected JavaScript generator for update')
                                            if not for_of_expression(item.get('test')): fail('UNSUPPORTED_FEATURE','protected JavaScript generator loop condition')
                                            body=item.get('body',{});inspect_for_of_body(body.get('body',[]) if body.get('type')=='BlockStatement' else [body])
                                        elif item_kind=='ForOfStatement': pass
                                        elif item_kind=='LabeledStatement' and not in_try: pass
                                        elif item_kind=='TryStatement' and not in_try:
                                            handler=item.get('handler');finalizer=item.get('finalizer')
                                            for block in [item.get('block',{})]+([handler['body']] if handler else [])+([finalizer] if finalizer else []): inspect_for_of_body(block.get('body',[]),True)
                                        elif item_kind=='ExpressionStatement' and item.get('expression',{}).get('type')=='AssignmentExpression':
                                            assignment=item['expression'];target=assignment.get('left',{})
                                            if assignment.get('operator')!='=' or target.get('type')!='Identifier' or not for_of_expression(assignment.get('right')): fail('UNSUPPORTED_FEATURE','JavaScript generator for-of assignment')
                                            if target['name']==name:
                                                if left['kind']!='let': fail('UNSUPPORTED_FEATURE','JavaScript generator const for-of assignment')
                                                for_of_assignment[0]=True
                                            else: for_of_outer_assignments.add(target['name'])
                                        elif item_kind=='ExpressionStatement' and for_of_expression(item.get('expression')): pass
                                        elif item_kind in ('ReturnStatement','ThrowStatement') and for_of_expression(item.get('argument')): pass
                                        elif item_kind in ('BreakStatement','ContinueStatement'): pass
                                        else: fail('UNSUPPORTED_FEATURE','JavaScript generator for-of body')
                                inspect_for_of_body(body_items)
                                generator_lexical_loop_names.add(name);statement['_generatorForOf']={'name':name,'tdz':self_reference,'assigned':for_of_assignment[0],'outer_assigned':sorted(for_of_outer_assignments)};inspect_generator(body_items,True,True)
                            elif kind in ('WhileStatement','ForStatement'):
                                if kind=='ForStatement':
                                    init=statement.get('init');update=statement.get('update')
                                    if init is not None and init.get('type')=='VariableDeclaration':
                                        decls=init.get('declarations',[])
                                        if init.get('kind') not in ('let','const') or not 1<=len(decls)<=16 or any(decl.get('id',{}).get('type')!='Identifier' or not isinstance(decl.get('init'),dict) for decl in decls): fail('UNSUPPORTED_FEATURE','JavaScript generator lexical for initializer')
                                        names=[decl['id']['name'] for decl in decls]
                                        if len(set(names))!=len(names): fail('INVALID_PROGRAM','duplicate JavaScript generator lexical for binding')
                                        if init['kind']=='const' and update is not None: fail('UNSUPPORTED_FEATURE','JavaScript generator const for update')
                                        generator_lexical_loop_names.update(names);statement['_generatorLexical']={'names':names,'kind':init['kind']}
                                        if is_async_generator and statement.get('_asyncForAwaitLexical',{}).get('dynamic'):
                                            for decl in decls:
                                                candidate=decl.get('init')
                                                pending=[candidate]
                                                while pending:
                                                    child=pending.pop()
                                                    if isinstance(child,list): pending.extend(child);continue
                                                    if not isinstance(child,dict): continue
                                                    if child.get('type')=='YieldExpression' and child.get('_lexicalSuspendedOperand'): accepted_yields.add(id(child))
                                                    pending.extend(child.values())
                                    elif init is not None and (init.get('type')!='AssignmentExpression' or init.get('left',{}).get('type')!='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript generator for initializer')
                                    if update is not None:
                                        parts=update.get('expressions',[]) if update.get('type')=='SequenceExpression' else [update]
                                        if not 1<=len(parts)<=16 or any(part.get('type') not in ('AssignmentExpression','UpdateExpression') or (part.get('left') if part.get('type')=='AssignmentExpression' else part.get('argument',{})).get('type')!='Identifier' for part in parts): fail('UNSUPPORTED_FEATURE','JavaScript generator for update')
                                        if is_async_generator and statement.get('_asyncForAwaitLexical',{}).get('dynamic'):
                                            for part in parts:
                                                candidate=part.get('right') if part.get('type')=='AssignmentExpression' else None
                                                pending=[candidate]
                                                while pending:
                                                    child=pending.pop()
                                                    if isinstance(child,list): pending.extend(child);continue
                                                    if not isinstance(child,dict): continue
                                                    if child.get('type')=='YieldExpression' and child.get('_lexicalSuspendedOperand'): accepted_yields.add(id(child))
                                                    pending.extend(child.values())
                                pending_loop=[statement.get('body'),statement.get('update')]
                                while pending_loop:
                                    part=pending_loop.pop()
                                    if isinstance(part,list): pending_loop.extend(part);continue
                                    if not isinstance(part,dict): continue
                                    if part.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): continue
                                    target=part.get('left') if part.get('type')=='AssignmentExpression' else part.get('argument') if part.get('type')=='UpdateExpression' else None
                                    if isinstance(target,dict) and target.get('type')=='Identifier': generator_loop_names.add(target['name'])
                                    pending_loop.extend(part.values())
                                loop_body=statement.get('body',{});inspect_generator(loop_body.get('body',[]) if loop_body.get('type')=='BlockStatement' else [loop_body],True,True)
                            elif kind=='TryStatement':
                                if in_branch and not in_loop: fail('UNSUPPORTED_FEATURE','nested JavaScript generator try')
                                handler=statement.get('handler');finalizer=statement.get('finalizer');try_items=statement.get('block',{}).get('body',[])
                                if handler is not None and handler.get('param') is not None and handler['param'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript generator catch binding')
                                blocks=[try_items]+([handler['body'].get('body',[])] if handler else [])+([finalizer.get('body',[])] if finalizer else [])
                                def inspect_try_items(items,in_loop=False,nested=False):
                                    for item in items:
                                        if item.get('type')=='IfStatement':
                                            if not isinstance(item.get('test'),dict): fail('INVALID_FORMAT','JavaScript generator try condition')
                                            for arm in (item.get('consequent'),item.get('alternate')):
                                                if arm is not None: inspect_try_items(arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm],in_loop,nested)
                                            continue
                                        if item.get('type')=='TryStatement':
                                            nested_handler=item.get('handler');nested_final=item.get('finalizer')
                                            if nested_handler is not None and nested_handler.get('param') is not None and nested_handler['param'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','nested JavaScript generator catch binding')
                                            for block in [item.get('block',{})]+([nested_handler['body']] if nested_handler else [])+([nested_final] if nested_final else []): inspect_try_items(block.get('body',[]),in_loop,True)
                                            continue
                                        if item.get('type')=='LabeledStatement' and statement.get('_asyncForAwaitTry'):
                                            labelled=item
                                            while labelled.get('type')=='LabeledStatement': labelled=labelled.get('body',{})
                                            if labelled.get('_asyncLexicalLabels') is None and (labelled.get('type')!='ForOfStatement' or not labelled.get('await')): fail('UNSUPPORTED_FEATURE','JavaScript async generator protected label')
                                            inspect_generator([labelled],True,False);continue
                                        if item.get('type')=='ForOfStatement':
                                            if nested and not (statement.get('_asyncForAwaitTry') and item.get('await')): fail('UNSUPPORTED_FEATURE','nested protected JavaScript generator for-of')
                                            inspect_generator([item],True,False);continue
                                        if item.get('type') in ('WhileStatement','ForStatement'):
                                            if in_loop and not statement.get('_asyncForAwaitTry'): fail('UNSUPPORTED_FEATURE','nested JavaScript generator try loop')
                                            if item.get('type')=='ForStatement':
                                                init=item.get('init');update=item.get('update')
                                                lexical=item.get('_asyncForAwaitLexical')
                                                if lexical is not None: generator_lexical_loop_names.update(lexical['names'])
                                                else:
                                                    if init is not None and (init.get('type')!='AssignmentExpression' or init.get('operator')!='=' or init.get('left',{}).get('type')!='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript generator try for initializer')
                                                    if update is not None and not (update.get('type')=='AssignmentExpression' and update.get('operator')=='=' and update.get('left',{}).get('type')=='Identifier' or update.get('type')=='UpdateExpression' and update.get('operator') in ('++','--') and update.get('argument',{}).get('type')=='Identifier'): fail('UNSUPPORTED_FEATURE','JavaScript generator try for update')
                                            body=item.get('body',{});inspect_try_items(body.get('body',[]) if body.get('type')=='BlockStatement' else [body],True);continue
                                        if item.get('type') in ('BreakStatement','ContinueStatement'):
                                            if not in_loop or item.get('label') is not None and item['label'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript generator try loop transfer')
                                            continue
                                        part=item.get('expression') if item.get('type')=='ExpressionStatement' else item.get('argument') if item.get('type') in ('ReturnStatement','ThrowStatement') else None
                                        if not isinstance(part,dict): fail('UNSUPPORTED_FEATURE','JavaScript generator try statement')
                                        if part.get('type')=='UpdateExpression':
                                            if item.get('type')!='ExpressionStatement' or part.get('operator') not in ('++','--') or part.get('argument',{}).get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript generator try update')
                                            continue
                                        if part.get('type')=='AssignmentExpression':
                                            private_target=part.get('left',{}).get('type')=='MemberExpression' and part['left'].get('property',{}).get('type')=='PrivateIdentifier' and not part['left'].get('optional')
                                            if item.get('type')!='ExpressionStatement' or part.get('operator')!='=' or part.get('left',{}).get('type')!='Identifier' and not private_target: fail('UNSUPPORTED_FEATURE','JavaScript generator try assignment')
                                            if private_target: continue
                                            part=part.get('right')
                                        if part.get('type')=='YieldExpression':
                                            argument=part.get('argument')
                                            if isinstance(argument,dict) and argument.get('type')=='ArrowFunctionExpression' and not part.get('delegate') and not argument.get('async') and not argument.get('generator') and not argument.get('params') and argument.get('body',{}).get('type')=='Identifier' and argument['body'].get('name') in generator_lexical_loop_names: allowed_generator_closures.add(id(argument))
                                            if is_async_generator and isinstance(argument,dict) and id(argument) in async_forawait_closures: allowed_generator_closures.add(id(argument))
                                            accepted_yields.add(id(part));part=part.get('argument')
                                        if part is not None and not isinstance(part,dict): fail('UNSUPPORTED_FEATURE','JavaScript generator try operand')
                                for block in blocks: inspect_try_items(block,in_loop)
                            elif kind in ('BreakStatement','ContinueStatement'):
                                if not in_loop or statement.get('label') is not None and statement['label'].get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript generator loop transfer')
                            elif kind not in ('VariableDeclaration','ExpressionStatement','ReturnStatement','ThrowStatement','EmptyStatement') or in_branch and kind=='VariableDeclaration': fail('UNSUPPORTED_FEATURE','JavaScript generator control flow')
                    inspect_generator(gen_items)
                    captured_mutables.update(generator_loop_names)
                    pending=[gen_items]
                    while pending:
                        part=pending.pop()
                        if isinstance(part,list): pending.extend(part);continue
                        if not isinstance(part,dict): continue
                        if part.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'):
                            if id(part) in allowed_generator_closures or is_async_generator and (part.get('_lexicalInitializerClosure') or part.get('_lexicalInitializerClass')): continue
                            fail('UNSUPPORTED_FEATURE','JavaScript generator nested function')
                        if part.get('type')=='YieldExpression' and id(part) not in accepted_yields: fail('UNSUPPORTED_FEATURE','JavaScript generator yield expression')
                        pending.extend(part.values())
                    if len(accepted_yields)>64: fail('RESOURCE_LIMIT','JavaScript generator yield count')
                    allowed_decls={id(item) for item in gen_items if item.get('type')=='VariableDeclaration'}
                    generator_expansion=[0]
                    def generator_loop_target(context,label):
                        while context is not None:
                            if context.get('protected') is not None: break
                            if label is None or label in context['labels']: return context
                            context=context['parent']
                        fail('UNSUPPORTED_FEATURE','JavaScript generator loop target')
                    def clone_generator_lexical(scope_now,name,region):
                        binding=scope_now.get(name)
                        if binding is None or binding[1]!='cell:f64': fail('UNSUPPORTED_FEATURE','JavaScript generator lexical loop state')
                        length,zero,value,cell=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':value,'array':binding[0],'index':zero},{'op':'arrayNew','id':cell,'element':{'kind':'f64'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}]);scope_now[name]=(cell,'cell:f64')
                    generator_continue_op='jsAsyncGeneratorContinue' if is_async_generator else 'jsGeneratorContinue'
                    def async_generator_condition(node,scope_now,region):
                        if node.get('type')=='BinaryExpression' and node.get('operator') in ('<','<=','>','>='):
                            left,left_kind=expression(node['left'],region,scope_now,depth+1);left=dynamic_value(left,left_kind,region);right,right_kind=expression(node['right'],region,scope_now,depth+1);right=dynamic_value(right,right_kind,region);value=ident();region.append({'op':'jsRelational','id':value,'left':left,'right':right,'operator':node['operator']});return value
                        value,value_kind=expression(node,region,scope_now,depth+1);return truthy(value,value_kind,region)
                    def async_generator_store(name,value,scope_now,region):
                        binding=scope_now[name]
                        if binding[1] in ('cell:dynamic','cell:tdz-let'):
                            zero=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':binding[0],'index':zero,'value':value}])
                        else: scope_now[name]=(value,'dynamic')
                    def async_generator_assign(node,scope_now,mutable_now,region):
                        target=node.get('left') if node.get('type')=='AssignmentExpression' else node.get('argument');name=target.get('name') if isinstance(target,dict) else None;binding=scope_now.get(name)
                        if binding is None or binding[1] not in ('dynamic','cell:dynamic','cell:tdz-let') or not mutable_now.get(name,False): fail('UNSUPPORTED_FEATURE','JavaScript async generator assignment binding')
                        if node.get('type')=='UpdateExpression':
                            old,old_kind=expression(target,region,scope_now,depth+1);old=dynamic_value(old,old_kind,region);_,value=dynamic_update(old,node['operator'],region)
                        else:
                            value,value_kind=expression(node['right'],region,scope_now,depth+1);value=dynamic_value(value,value_kind,region)
                            if binding[1]=='cell:tdz-let': guard_lexical_cell(region,binding[0])
                        async_generator_store(name,value,scope_now,region)
                    def generator_loop_transfer(scope_now,mutable_now,context,again):
                        region=[]
                        if not again and context.get('iterator_key') is not None:
                            iterator=scope_now[context['iterator_key']][0];done,open_iterator=(ident() for _ in range(2));close=[{'op':'jsIteratorClose','iterator':iterator}]
                            if context.get('parent') is not None:
                                caught=ident();close=[{'op':'jsTry','body':close,'catchId':caught,'catch':generator_complete(scope_now,context['parent'],'throw',caught),'finally':[]}]
                            region.extend([{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':open_iterator,'value':done},{'op':'if','condition':open_iterator,'then':close,'else':[]}])
                        if again and (context.get('lexical') or {}).get('kind')=='let':
                            for name in context['lexical']['names']: clone_generator_lexical(scope_now,name,region)
                        if again and context['update'] is not None:
                            update=context['update'];parts=update.get('expressions',[]) if update.get('type')=='SequenceExpression' else [update]
                            for part in parts:
                                if is_async_generator: async_generator_assign(part,scope_now,mutable_now,region)
                                else: region.extend(statements([{'type':'ExpressionStatement','expression':part}],scope_now,mutable_now,depth+1))
                        args=[]
                        for name,expected in zip(context['names'],context['kinds']):
                            binding=scope_now.get(name)
                            if binding is None or binding[1]!=expected: fail('UNSUPPORTED_FEATURE','JavaScript generator loop state type')
                            args.append(binding[0])
                        region.append({'op':generator_continue_op,'callee':context['check'] if again else context['exit'],'args':args});return region
                    def generator_has_boundary(context):
                        while context is not None:
                            if context.get('iterator_key') is not None or context.get('protected') is not None: return True
                            context=context.get('parent')
                        return False
                    def generator_guard_throw(scope_now,context,body):
                        current=context;protected=None
                        while current is not None:
                            key=current.get('iterator_key')
                            if key is not None: body=[{'op':'jsIteratorGuardThrow','iterator':scope_now[key][0],'body':body}]
                            if current.get('protected') is not None: protected=current['protected']
                            current=current.get('parent')
                        if protected is not None:
                            caught=ident();body=[{'op':'jsTry','body':body,'catchId':caught,'catch':[{'op':generator_continue_op,'callee':protected['throw'],'args':[scope_now[name][0] for name in protected['names']]+[caught]}],'finally':[]}]
                        return body
                    def generator_complete(scope_now,context,which,value):
                        if which=='throw': return generator_guard_throw(scope_now,context,[{'op':'jsThrow','value':value}])
                        region=[];current=context;protected=None
                        while current is not None:
                            key=current.get('iterator_key')
                            if key is not None:
                                caught=ident();region.append({'op':'jsTry','body':[{'op':'jsIteratorClose','iterator':scope_now[key][0]}],'catchId':caught,'catch':generator_complete(scope_now,current.get('parent'),'throw',caught),'finally':[]})
                            if current.get('protected') is not None: protected=current['protected']
                            current=current.get('parent')
                        if protected is None: region.append({'op':'return','value':value})
                        else: region.append({'op':generator_continue_op,'callee':protected['return'],'args':[scope_now[name][0] for name in protected['names']]+[value]})
                        return region
                    def generator_transfer_to(scope_now,mutable_now,current,target,again):
                        region=[]
                        while current is not target:
                            if current is None: fail('UNSUPPORTED_FEATURE','JavaScript generator loop target')
                            key=current.get('iterator_key')
                            if key is not None:
                                caught=ident();region.append({'op':'jsTry','body':[{'op':'jsIteratorClose','iterator':scope_now[key][0]}],'catchId':caught,'catch':generator_complete(scope_now,current.get('parent'),'throw',caught),'finally':[]})
                            current=current.get('parent')
                        transfer=generator_loop_transfer(scope_now,mutable_now,target,again)
                        region.extend(transfer);return region
                    def generator_for_of_operand(node,sc,region,context):
                        if node is None:
                            value=ident();region.append({'op':'jsUndefined','id':value});return value
                        if node.get('type') in ('ObjectExpression','ArrayExpression'): dynamic_literal_ids.add(id(node))
                        length,zero,slot=(ident() for _ in range(3));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);body=[];value,kind=expression(node,body,dict(sc),depth+1);value=dynamic_value(value,kind,body);body.append({'op':'arrayStore','array':slot,'index':zero,'value':value});region.extend(generator_guard_throw(sc,context,body));result=ident();region.append({'op':'arrayLoad','id':result,'array':slot,'index':zero});return result
                    def lower_async_for_await(statement,tail,scope_now,mutable_now,outer_bridge=None,outer_lexical=None):
                        info=statement['_generatorForOf'];name=info['name'];region=[]
                        nesting=(outer_bridge.get('_forAwaitDepth',0) if outer_bridge is not None else 0)+1
                        if nesting>8: fail('RESOURCE_LIMIT','JavaScript async generator for-await depth')
                        shadow_key=None;shadow_mutable=None
                        outer_lexical={} if outer_lexical is None else {key:value for key,value in outer_lexical.items() if key!=name}
                        def aliased_scope(sc):
                            local=dict(sc)
                            for key,cell in outer_lexical.items(): local[key]=sc[cell]
                            return local
                        def propagate_outer(sc,kind,value):
                            if outer_bridge is None: return [{'op':'return' if kind=='return' else 'jsThrow','value':value}]
                            return [{'op':'jsAsyncGeneratorContinue','callee':outer_bridge[kind],'args':[sc[shadow_key][0] if shadow_key is not None and key==name and shadow_key in sc else sc[key][0] for key in outer_bridge['names']]+[value]}]
                        if info['tdz']:
                            if outer_bridge is None: region.append({'op':'throw','type':'javascript.ReferenceError'})
                            else:
                                caught=ident();region.append({'op':'jsTry','body':[{'op':'throw','type':'javascript.ReferenceError'}],'catchId':caught,'catch':propagate_outer(scope_now,'throw',caught),'finally':[]})
                            return region
                        body=statement['body'];body_items=body.get('body',[]) if body.get('type')=='BlockStatement' else [body];assignments=set();pending_body=[(child,frozenset()) for child in body_items]
                        while pending_body:
                            item,shadows=pending_body.pop()
                            if isinstance(item,list): pending_body.extend((child,shadows) for child in item);continue
                            if not isinstance(item,dict): continue
                            if item.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): continue
                            if item.get('type')=='ForStatement' and item.get('_asyncForAwaitLexical') is not None:
                                loop_names=item['_asyncForAwaitLexical']['names'];loop_shadows=shadows|set(loop_names);pending_body.extend((part,loop_shadows) for part in (item.get('init'),item.get('test'),item.get('update'),item.get('body')));continue
                            if item.get('type')=='ForOfStatement':
                                left=item.get('left',{});decls=left.get('declarations',[]);inner_name=decls[0].get('id',{}).get('name') if len(decls)==1 else None;pending_body.append((item.get('right'),shadows));pending_body.append((item.get('body'),shadows|{inner_name} if isinstance(inner_name,str) else shadows));continue
                            if item.get('type')=='TryStatement':
                                handler=item.get('handler');finalizer=item.get('finalizer');pending_body.append((item.get('block'),shadows))
                                if handler is not None:
                                    param=handler.get('param');catch_shadows=shadows|{param['name']} if isinstance(param,dict) and param.get('type')=='Identifier' else shadows;pending_body.append((handler['body'],catch_shadows))
                                if finalizer is not None: pending_body.append((finalizer,shadows))
                                continue
                            target=item.get('left') if item.get('type')=='AssignmentExpression' else item.get('argument') if item.get('type')=='UpdateExpression' else None
                            if isinstance(target,dict) and target.get('type')=='Identifier' and target.get('name') not in shadows: assignments.add(target['name'])
                            pending_body.extend((child,shadows) for child in item.values())
                        if name in assignments and statement['left']['kind']!='let': fail('UNSUPPORTED_FEATURE','JavaScript async generator const for-await assignment')
                        for assigned in assignments-{name}:
                            assigned_key=outer_lexical.get(assigned,assigned);binding=scope_now.get(assigned_key)
                            if binding is None or binding[1] not in ('dynamic','cell:dynamic') or assigned_key not in outer_lexical.values() and not mutable_now.get(assigned_key,False): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await assignment binding')
                            if binding[1]=='dynamic':
                                length,zero,cell=(ident() for _ in range(3));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':binding[0]}]);scope_now[assigned_key]=(cell,'cell:dynamic')
                        source=statement['right']
                        if source.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(source))
                        if outer_bridge is None:
                            original,source_kind=expression(source,region,aliased_scope(scope_now),depth+1);original=dynamic_value(original,source_kind,region);iterator=ident();region.append({'op':'jsAsyncIteratorOpen','id':iterator,'value':original})
                        else:
                            length,zero,slot,caught=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'jsiterator'},'length':length}]);opened=[];original,source_kind=expression(source,opened,aliased_scope(scope_now),depth+1);original=dynamic_value(original,source_kind,opened);created=ident();opened.extend([{'op':'jsAsyncIteratorOpen','id':created,'value':original},{'op':'arrayStore','array':slot,'index':zero,'value':created}]);region.append({'op':'jsTry','body':opened,'catchId':caught,'catch':propagate_outer(scope_now,'throw',caught),'finally':[]});iterator=ident();region.append({'op':'arrayLoad','id':iterator,'array':slot,'index':zero})
                        if name in scope_now:
                            shadow_key='@async-for-await-shadow:'+ident();shadow_mutable=mutable_now.get(name);scope_now[shadow_key]=scope_now.pop(name);mutable_now[shadow_key]=False;mutable_now.pop(name,None)
                        iterator_key='@async-generator-iterator:'+ident();scope_now[iterator_key]=(iterator,'jsiterator');mutable_now[iterator_key]=False;entries=sorted(scope_now.items())
                        if len(entries)>62 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) for _,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await scope')
                        names=[key for key,_ in entries];kinds=[binding[1] for _,binding in entries];initial=[binding[0] for _,binding in entries];check_id,exit_id=(ident() for _ in range(2))
                        def params_for_entries():
                            params=[];mapped={}
                            for key,scope_kind in zip(names,kinds):
                                param=ident();params.append({'id':param,'type':descriptor(scope_kind)});mapped[key]=(param,scope_kind)
                            return params,mapped
                        def next_args(sc): return [sc[key][0] for key in names]
                        exit_params,exit_scope=params_for_entries();exit_scope.pop(iterator_key);exit_mutable=dict(mutable_now);exit_mutable.pop(iterator_key,None)
                        if shadow_key is not None:
                            exit_scope[name]=exit_scope.pop(shadow_key);exit_mutable.pop(shadow_key,None)
                            if shadow_mutable is not None: exit_mutable[name]=shadow_mutable
                        exit_body=lower_generator_sequence(tail,exit_scope,exit_mutable) if outer_bridge is None else [{'op':'jsAsyncGeneratorContinue','callee':outer_bridge['normal'],'args':[exit_scope[key][0] for key in outer_bridge['names']]}];definitions.append({'op':'function','id':exit_id,'params':exit_params,'returns':{'kind':'dynamic'},'body':exit_body})
                        def close_async(sc,completion,pending=None,label=None):
                            region=[];length,zero,values,presence=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':values,'element':{'kind':'dynamic'},'length':length},{'op':'arrayNew','id':presence,'element':{'kind':'bool'},'length':length}]);awaitable,present,caught=(ident() for _ in range(3));close=[{'op':'jsAsyncIteratorClose','id':awaitable,'present':present,'iterator':sc[iterator_key][0]},{'op':'arrayStore','array':values,'index':zero,'value':awaitable},{'op':'arrayStore','array':presence,'index':zero,'value':present}];failure=pending if completion=='throw' else caught;region.append({'op':'jsTry','body':close,'catchId':caught,'catch':propagate_outer(sc,'throw',failure),'finally':[]});loaded,has_close=(ident() for _ in range(2));region.extend([{'op':'arrayLoad','id':loaded,'array':values,'index':zero},{'op':'arrayLoad','id':has_close,'array':presence,'index':zero}])
                            def finish(mapped,pending_value):
                                if completion=='break': return [{'op':'jsAsyncGeneratorContinue','callee':exit_id,'args':next_args(mapped)}]
                                if completion in ('outer-break','outer-continue'):
                                    if outer_bridge is None or label not in outer_bridge.get('_labels',{}): fail('UNSUPPORTED_FEATURE','JavaScript async generator outer loop label')
                                    callback=outer_bridge['_labels'][label][completion.split('-')[1]];args=[mapped[shadow_key][0] if shadow_key is not None and key==name and shadow_key in mapped else mapped[key][0] for key in outer_bridge['names']];return [{'op':'jsAsyncGeneratorContinue','callee':callback,'args':args}]
                                return propagate_outer(mapped,completion,pending_value)
                            callback,resolved,rejected=(ident() for _ in range(3));mapped_params,mapped=params_for_entries();params=[{'id':resolved,'type':{'kind':'dynamic'}},{'id':rejected,'type':{'kind':'bool'}}]+mapped_params;captures=next_args(sc);saved=None
                            if pending is not None: saved=ident();params.append({'id':saved,'type':{'kind':'dynamic'}});captures.append(pending)
                            error=saved if completion=='throw' else resolved;rejection=propagate_outer(mapped,'throw',error);valid=[{'op':'jsAsyncIteratorCloseValidate','value':resolved}]
                            if completion=='throw': ignored=ident();valid=[{'op':'jsTry','body':valid,'catchId':ignored,'catch':[],'finally':[]}]
                            elif outer_bridge is not None: invalid=ident();valid=[{'op':'jsTry','body':valid,'catchId':invalid,'catch':propagate_outer(mapped,'throw',invalid),'finally':[]}]
                            valid.extend(finish(mapped,saved));definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':[{'op':'if','condition':rejected,'then':rejection,'else':valid}]});region.append({'op':'if','condition':has_close,'then':[{'op':'jsAsyncGeneratorAwait','value':loaded,'callee':callback,'captures':captures}],'else':finish(sc,pending)});return region
                        check_params,check_scope=params_for_entries();check_value,check_callback=(ident() for _ in range(2));check_body=[]
                        if outer_bridge is None: check_body.append({'op':'jsAsyncIteratorNext','id':check_value,'iterator':check_scope[iterator_key][0]})
                        else:
                            length,zero,slot,caught,raw=(ident() for _ in range(5));check_body.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length},{'op':'jsTry','body':[{'op':'jsAsyncIteratorNext','id':raw,'iterator':check_scope[iterator_key][0]},{'op':'arrayStore','array':slot,'index':zero,'value':raw}],'catchId':caught,'catch':propagate_outer(check_scope,'throw',caught),'finally':[]},{'op':'arrayLoad','id':check_value,'array':slot,'index':zero}])
                        next_params,next_scope=params_for_entries();resolved,rejected=(ident() for _ in range(2));next_params=[{'id':resolved,'type':{'kind':'dynamic'}},{'id':rejected,'type':{'kind':'bool'}}]+next_params;rejected_body=[{'op':'jsAsyncIteratorMarkDone','iterator':next_scope[iterator_key][0]}]+propagate_outer(next_scope,'throw',resolved);value,done=(ident() for _ in range(2))
                        if outer_bridge is None: normal=[{'op':'jsAsyncIteratorUnpack','id':value,'done':done,'iterator':next_scope[iterator_key][0],'result':resolved}]
                        else:
                            length,zero,values,done_values,caught,raw_value,raw_done=(ident() for _ in range(7));normal=[{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':values,'element':{'kind':'dynamic'},'length':length},{'op':'arrayNew','id':done_values,'element':{'kind':'bool'},'length':length},{'op':'jsTry','body':[{'op':'jsAsyncIteratorUnpack','id':raw_value,'done':raw_done,'iterator':next_scope[iterator_key][0],'result':resolved},{'op':'arrayStore','array':values,'index':zero,'value':raw_value},{'op':'arrayStore','array':done_values,'index':zero,'value':raw_done}],'catchId':caught,'catch':propagate_outer(next_scope,'throw',caught),'finally':[]},{'op':'arrayLoad','id':value,'array':values,'index':zero},{'op':'arrayLoad','id':done,'array':done_values,'index':zero}]
                        body_names=names+[name];body_kinds=kinds+['cell:dynamic' if statement['left']['kind']=='let' else 'dynamic'];body_mutable=dict(mutable_now);body_mutable.update({key:True for key in outer_lexical});body_mutable[name]=statement['left']['kind']=='let';body_expansion=[0]
                        def body_params():
                            params=[];mapped={}
                            for key,scope_kind in zip(body_names,body_kinds):
                                param=ident();params.append({'id':param,'type':descriptor(scope_kind)});mapped[key]=(param,scope_kind)
                            return params,mapped
                        def body_args(sc): return [sc[key][0] for key in body_names]
                        def body_value(expr,sc,region,condition=False):
                            if expr is None: result=ident();region.append({'op':'jsUndefined','id':result});return result
                            if expr.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(expr))
                            length,zero,slot,caught=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);evaluated=[]
                            if condition: result=async_generator_condition(expr,aliased_scope(sc),evaluated);result=dynamic_value(result,'bool',evaluated)
                            else: result,kind=expression(expr,evaluated,aliased_scope(sc),depth+1);result=dynamic_value(result,kind,evaluated)
                            evaluated.append({'op':'arrayStore','array':slot,'index':zero,'value':result});region.append({'op':'jsTry','body':evaluated,'catchId':caught,'catch':close_async(sc,'throw',caught),'finally':[]});result=ident();region.append({'op':'arrayLoad','id':result,'array':slot,'index':zero});return result
                        def body_lexical_for(loop,tail,sc,bridge=None,lexical_alias=None):
                            parent_check_id=check_id
                            info=loop['_asyncForAwaitLexical'];loop_names=info['names'];region=[];lexical_alias={} if lexical_alias is None else dict(lexical_alias);parent_names=list(body_names)+sorted(key for key in sc if key not in body_names);parent_kinds={key:sc[key][1] for key in parent_names};shadow_keys={key:'@async-lexical-shadow:'+ident() for key in loop_names if key in parent_names};scope_kinds={key:('cell:tdz-'+info['kind']) if info.get('initializerClosure') else ('cell:dynamic' if info['kind']=='let' else 'dynamic') if info.get('dynamic') else ('cell:f64' if info['kind']=='let' else 'f64') for key in loop_names};lexical_check_id=ident();expansion=[0]
                            if len(parent_names)+len(loop_names)>64: fail('RESOURCE_LIMIT','JavaScript async generator lexical captures')
                            def outside_scope(mapped):
                                outside=dict(mapped)
                                for key in loop_names:
                                    if key in shadow_keys:
                                        if shadow_keys[key] in outside: outside[key]=outside.pop(shadow_keys[key])
                                    else: outside.pop(key,None)
                                return outside
                            def abrupt(mapped,kind,value):
                                outside=outside_scope(mapped)
                                if bridge is None: return close_async(outside,kind,value)
                                return [{'op':'jsAsyncGeneratorContinue','callee':bridge[kind],'args':[outside[key][0] for key in bridge['names']]+[value]}]
                            def lexical_tdz(mapped):
                                caught=ident();return [{'op':'jsTry','body':[{'op':'throw','type':'javascript.ReferenceError'}],'catchId':caught,'catch':abrupt(mapped,'throw',caught),'finally':[]}]
                            def numeric(node,local,ops):
                                kind=node.get('type')
                                if kind=='Literal':
                                    try: bits=struct.pack('>d',float(node['value'])).hex()
                                    except (OverflowError,ValueError): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical number')
                                    value=ident();ops.append({'op':'f64','id':value,'bits':bits});return value
                                if kind=='Identifier':
                                    lookup=dict(local)
                                    for key,cell in lexical_alias.items():
                                        if key not in loop_names: lookup[key]=local[cell]
                                    value,value_kind=expression(node,ops,lookup,depth+1)
                                    if value_kind=='i32': converted=ident();ops.append({'op':'i32ToF64','id':converted,'value':value});return converted
                                    if value_kind!='f64': fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical numeric binding')
                                    return value
                                if kind=='UnaryExpression':
                                    value=numeric(node['argument'],local,ops)
                                    if node['operator']=='+': return value
                                    result=ident();ops.append({'op':'f64Neg','id':result,'value':value});return result
                                if kind=='BinaryExpression':
                                    left=numeric(node['left'],local,ops);right=numeric(node['right'],local,ops);result=ident();ops.append({'op':{'+':'f64Add','-':'f64Sub','*':'f64Mul','/':'f64DivIEEE','%':'f64RemIEEE'}[node['operator']],'id':result,'left':left,'right':right});return result
                                fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical number')
                            def condition(node,local,ops,context=None):
                                aliases={} if context is None else context.get('aliases',{})
                                if isinstance(node,dict) and node.get('type')=='Identifier' and node.get('name') in aliases: return truthy(local[aliases[node['name']]][0],'dynamic',ops)
                                if node is None or node.get('type')=='Literal' and type(node.get('value')) is bool:
                                    value=ident();ops.append({'op':'const','id':value,'type':{'kind':'bool'},'value':True if node is None else node['value']});return value
                                left=numeric(node['left'],local,ops);right=numeric(node['right'],local,ops);value=ident();operator=node['operator'];ops.append({'op':{'<':'f64Lt','<=':'f64Le','>':'f64Gt','>=':'f64Ge','===':'f64Eq','!==':'f64Eq'}[operator],'id':value,'left':left,'right':right})
                                if operator=='!==': out=ident();ops.append({'op':'not','id':out,'value':value});return out
                                return value
                            def suspension(node):
                                if not isinstance(node,dict): return None,None,None
                                if node.get('_lexicalRecursiveSuspension'): return node,None,None
                                if node.get('type') in ('AwaitExpression','YieldExpression'): return node,None,None
                                if node.get('type')=='BinaryExpression':
                                    for side in ('left','right'):
                                        child=node.get(side)
                                        if isinstance(child,dict) and child.get('_lexicalSuspendedOperand'):
                                            key='@async-lexical-expression:'+ident();post=copy.deepcopy(node);post[side]={'type':'Identifier','name':key};return child,post,key
                                return None,None,None
                            suspended_bindings=info.get('initializerClosure') or any(suspension(decl['init'])[0] is not None for decl in loop['init']['declarations'])
                            if suspended_bindings:
                                lexical_scope=dict(sc)
                                for key in loop_names:
                                    if key in shadow_keys: lexical_scope[shadow_keys[key]]=sc[key]
                                    value=ident();region.append({'op':'jsUndefined','id':value})
                                    if info.get('initializerClosure'):
                                        length,zero,one,cell,flag,boxed=(ident() for _ in range(6));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value},{'op':'const','id':flag,'type':{'kind':'bool'},'value':False},{'op':'dynamicBox','id':boxed,'value':flag},{'op':'arrayStore','array':cell,'index':one,'value':boxed}]);lexical_scope[key]=(cell,'cell:tdz-'+info['kind'])
                                    elif info['kind']=='let':
                                        length,zero,cell=(ident() for _ in range(3));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}]);lexical_scope[key]=(cell,'cell:dynamic')
                                    else: lexical_scope[key]=(value,'dynamic')
                            else:
                                lexical_scope=dict(sc);uninitialized=set(loop_names);initial_values={};suspended_initializer=None
                                for declaration in loop['init']['declarations']:
                                    key=declaration['id']['name'];initializer=declaration['init'];pending=[initializer];tdz=False
                                    while pending:
                                        part=pending.pop()
                                        if isinstance(part,list): pending.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('type')=='Identifier' and part.get('name') in uninitialized: tdz=True;break
                                        if part.get('type')=='MemberExpression' and not part.get('computed'): pending.append(part.get('object'));continue
                                        if part.get('type')=='Property' and not part.get('computed') and not part.get('shorthand'): pending.append(part.get('value'));continue
                                        pending.extend(part.values())
                                    if tdz:
                                        if initializer.get('type')=='Identifier' or initializer.get('type') in ('AwaitExpression','YieldExpression') and initializer.get('argument',{}).get('type')=='Identifier': region.extend(lexical_tdz(sc));return region
                                        fail('UNSUPPORTED_FEATURE','JavaScript lexical initializer TDZ evaluation order')
                                    if initializer.get('type') in ('AwaitExpression','YieldExpression'):
                                        suspended_initializer=initializer;value=ident();region.append({'op':'jsUndefined','id':value});initial_values[key]=value;lexical_scope[key]=(value,'dynamic');uninitialized.remove(key);continue
                                    if info.get('dynamic'):
                                        length,zero,slot,caught=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);evaluated=[];local=dict(lexical_scope)
                                        for alias,source in lexical_alias.items():
                                            if alias not in loop_names: local[alias]=lexical_scope[source]
                                        value,value_kind=expression(initializer,evaluated,local,depth+1);value=dynamic_value(value,value_kind,evaluated);evaluated.append({'op':'arrayStore','array':slot,'index':zero,'value':value});region.append({'op':'jsTry','body':evaluated,'catchId':caught,'catch':abrupt(sc,'throw',caught),'finally':[]});value=ident();region.append({'op':'arrayLoad','id':value,'array':slot,'index':zero});value_kind='dynamic'
                                    else: value=numeric(initializer,lexical_scope,region);value_kind='f64'
                                    initial_values[key]=value;lexical_scope[key]=(value,value_kind);uninitialized.remove(key)
                                for key in loop_names:
                                    if key in shadow_keys: lexical_scope[shadow_keys[key]]=sc[key]
                                    if info['kind']=='let':
                                        element='dynamic' if info.get('dynamic') else 'f64';length,zero,cell=(ident() for _ in range(3));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':element},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':initial_values[key]}]);lexical_scope[key]=(cell,'cell:'+element)
                                        if not info.get('dynamic'): clone_generator_lexical(lexical_scope,key,region)
                                    else: lexical_scope[key]=(initial_values[key],'dynamic' if info.get('dynamic') else 'f64')
                            def lexical_params(extras=()):
                                params=[];mapped={}
                                for key in parent_names:
                                    param=ident();params.append({'id':param,'type':descriptor(parent_kinds[key])});mapped[shadow_keys.get(key,key)]=(param,parent_kinds[key])
                                for key in loop_names:
                                    param=ident();params.append({'id':param,'type':descriptor(scope_kinds[key])});mapped[key]=(param,scope_kinds[key])
                                for key,kind in extras:
                                    param=ident();params.append({'id':param,'type':descriptor(kind)});mapped[key]=(param,kind)
                                return params,mapped
                            def lexical_args(mapped,extras=()): return [mapped[shadow_keys.get(key,key)][0] for key in parent_names]+[mapped[key][0] for key in loop_names]+[mapped[key][0] for key,_ in extras]
                            def exit_loop(mapped):
                                outside=outside_scope(mapped)
                                if bridge is None: return body_sequence(tail,outside)
                                return [{'op':'jsAsyncGeneratorContinue','callee':bridge['normal'],'args':[outside[key][0] for key in bridge['names']]}]
                            def clone_tdz_cell(mapped,key,ops):
                                length,zero,one,value,ready,cell=(ident() for _ in range(6));ops.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayLoad','id':value,'array':mapped[key][0],'index':zero},{'op':'arrayLoad','id':ready,'array':mapped[key][0],'index':one},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value},{'op':'arrayStore','array':cell,'index':one,'value':ready}]);mapped[key]=(cell,mapped[key][1])
                            def update_loop(mapped):
                                ops=[]
                                if info['kind']=='let':
                                    for key in loop_names:
                                        if info.get('initializerClosure'):
                                            clone_tdz_cell(mapped,key,ops)
                                        elif info.get('dynamic'):
                                            length,zero,value,cell=(ident() for _ in range(4));ops.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':value,'array':mapped[key][0],'index':zero},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}]);mapped[key]=(cell,'cell:dynamic')
                                        else: clone_generator_lexical(mapped,key,ops)
                                    update=loop['update'];parts=update.get('expressions',[]) if isinstance(update,dict) and update.get('type')=='SequenceExpression' else [update] if update is not None else []
                                    if info.get('dynamic') and any(part.get('type')=='AssignmentExpression' and suspension(part.get('right'))[0] is not None for part in parts):
                                        ops.extend(update_sequence(parts,0,mapped));return ops
                                    for part in parts:
                                        key=(part.get('argument') if part['type']=='UpdateExpression' else part.get('left'))['name']
                                        if info.get('dynamic'):
                                            local=dict(mapped);local_mutable=dict(body_mutable);local_mutable.update({name:True for name in loop_names})
                                            for alias,source in lexical_alias.items():
                                                if alias not in loop_names: local[alias]=mapped[source];local_mutable[alias]=True
                                            evaluated=[];async_generator_assign(part,local,local_mutable,evaluated);caught=ident();ops.append({'op':'jsTry','body':evaluated,'catchId':caught,'catch':abrupt(mapped,'throw',caught),'finally':[]});continue
                                        if part['type']=='UpdateExpression':
                                            old=numeric({'type':'Identifier','name':key},mapped,ops);one=numeric({'type':'Literal','value':1},mapped,ops);value=ident();ops.append({'op':'f64Add' if part['operator']=='++' else 'f64Sub','id':value,'left':old,'right':one})
                                        else: value=numeric(part['right'],mapped,ops)
                                        zero=ident();ops.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':mapped[key][0],'index':zero,'value':value}])
                                ops.append({'op':'jsAsyncGeneratorContinue','callee':lexical_check_id,'args':lexical_args(mapped)});return ops
                            far_labels=tuple(label for label in (bridge.get('_labels',{}) if bridge is not None else {}) if label not in statement.get('_generatorLabels',[]))
                            if len(far_labels)>16: fail('RESOURCE_LIMIT','JavaScript async generator lexical label count')
                            far_kinds=tuple('label-'+completion+':'+label for label in far_labels for completion in ('break','continue'))
                            def lexical_route(context,kind,mapped,value=None):
                                if context is not None:
                                    if kind not in context: fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical label context')
                                    return context[kind](mapped,value)
                                if kind in far_kinds:
                                    completion,label=kind[6:].split(':',1);outside=outside_scope(mapped);target=bridge['_labels'][label][completion];return [{'op':'jsAsyncGeneratorContinue','callee':target,'args':[outside[key][0] for key in bridge['names']]}]
                                if kind=='break': return exit_loop(mapped)
                                if kind=='continue': return update_loop(mapped)
                                if kind in ('outer-break','outer-continue'):
                                    labels=statement.get('_generatorLabels',[])
                                    if not labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical outer label')
                                    label=labels[0];outside=outside_scope(mapped)
                                    if bridge is not None:
                                        if label not in bridge.get('_labels',{}): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical outer label')
                                        return [{'op':'jsAsyncGeneratorContinue','callee':bridge['_labels'][label][kind.split('-')[1]],'args':[outside[key][0] for key in bridge['names']]}]
                                    return close_async(outside,'break') if kind=='outer-break' else [{'op':'jsAsyncGeneratorContinue','callee':parent_check_id,'args':next_args(outside)}]
                                return abrupt(mapped,kind,value)
                            def lexical_numeric_syntax(node):
                                if info.get('dynamic') or not isinstance(node,dict): return False
                                kind=node.get('type')
                                if kind=='Literal': return type(node.get('value')) in (int,float)
                                if kind=='Identifier': return node.get('name') in loop_names
                                if kind=='UnaryExpression': return node.get('operator') in ('+','-') and lexical_numeric_syntax(node.get('argument'))
                                return kind=='BinaryExpression' and node.get('operator') in ('+','-','*','/','%') and lexical_numeric_syntax(node.get('left')) and lexical_numeric_syntax(node.get('right'))
                            def lexical_condition_syntax(node):
                                if node is None: return True
                                if node.get('type')=='Literal' and type(node.get('value')) is bool: return True
                                return node.get('type')=='BinaryExpression' and node.get('operator') in ('<','<=','>','>=','===','!==') and lexical_numeric_syntax(node.get('left')) and lexical_numeric_syntax(node.get('right'))
                            def lexical_dynamic(node,mapped,ops,context,overrides=None):
                                if node.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(node))
                                length,zero,slot,caught=(ident() for _ in range(4));ops.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);local=dict(mapped)
                                for key,cell in lexical_alias.items():
                                    if key not in loop_names: local[key]=mapped[cell]
                                if context is not None:
                                    for key,value_key in context.get('aliases',{}).items(): local[key]=mapped[value_key]
                                old_private={}
                                if overrides is not None:
                                    for key,value_key in overrides.items():
                                        local[key]=mapped[value_key]
                                        if key.startswith('@private:'): old_private[key]=mutable.get(key);mutable[key]=False
                                evaluated=[]
                                try: value,kind=expression(node,evaluated,local,depth+1)
                                finally:
                                    for key,previous in old_private.items():
                                        if previous is None: mutable.pop(key,None)
                                        else: mutable[key]=previous
                                value=dynamic_value(value,kind,evaluated);evaluated.append({'op':'arrayStore','array':slot,'index':zero,'value':value});ops.append({'op':'jsTry','body':evaluated,'catchId':caught,'catch':lexical_route(context,'throw',dict(mapped),caught),'finally':[]});out=ident();ops.append({'op':'arrayLoad','id':out,'array':slot,'index':zero});return out
                            def suspended_expression(node,mapped,finish,uninitialized=frozenset()):
                                budget=[0]
                                def evaluate(current,sc,extras,continuation,level=0,chain_exit=None,class_tdz=frozenset(),class_bindings=None):
                                    if class_bindings is None: class_bindings={}
                                    budget[0]+=1
                                    if budget[0]>256 or level>20 or len(parent_names)+len(loop_names)+len(extras)>64: fail('RESOURCE_LIMIT','JavaScript lexical expression continuation')
                                    kind=current.get('type')
                                    if not current.get('_lexicalRecursiveSuspension'):
                                        pending=[current];tdz=False
                                        while pending:
                                            part=pending.pop()
                                            if isinstance(part,list): pending.extend(part);continue
                                            if not isinstance(part,dict): continue
                                            if part.get('_lexicalInitializerClosure') or part.get('_lexicalInitializerClass'): continue
                                            if part.get('type')=='Identifier' and part.get('name') in uninitialized|class_tdz and part.get('name') not in class_bindings: tdz=True;break
                                            if part.get('type')=='MemberExpression' and not part.get('computed'): pending.append(part.get('object'));continue
                                            if part.get('type')=='Property' and not part.get('computed') and not part.get('shorthand'): pending.append(part.get('value'));continue
                                            pending.extend(part.values())
                                        if tdz:
                                            if kind=='Identifier': return lexical_tdz(sc)
                                            fail('UNSUPPORTED_FEATURE','JavaScript lexical initializer TDZ evaluation order')
                                        ops=[];value=lexical_dynamic(current,sc,ops,None,class_bindings);ops.extend(continuation(value,sc,extras));return ops
                                    if kind=='ClassExpression' and current.get('_lexicalClassSuspended'):
                                        class_name=(current.get('id') or {}).get('name') or current.get('_classSelfName');eager_tdz=class_tdz;synthetic=copy.deepcopy(current);synthetic.pop('_lexicalRecursiveSuspension',None);synthetic.pop('_lexicalClassSuspended',None);sources=[];class_prefix=[];eager_scope=dict(sc);eager_active=extras;eager_bindings=dict(class_bindings)
                                        if class_name is not None:
                                            length,zero,one,cell,undefined,ready,boxed=(ident() for _ in range(7));class_prefix.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'jsUndefined','id':undefined},{'op':'arrayStore','array':cell,'index':zero,'value':undefined},{'op':'const','id':ready,'type':{'kind':'bool'},'value':False},{'op':'dynamicBox','id':boxed,'value':ready},{'op':'arrayStore','array':cell,'index':one,'value':boxed}]);self_key='@async-lexical-class-self:'+ident();eager_scope[self_key]=(cell,'cell:tdz-const');eager_active=eager_active+((self_key,'cell:tdz-const'),);eager_bindings[class_name]=self_key;synthetic['_classSelfCell']=self_key
                                        if current.get('superClass') is not None: sources.append(('heritage',None,current['superClass']))
                                        for index,element in enumerate(current.get('body',{}).get('body',[])):
                                            if element.get('computed'): sources.append(('key',index,element['key']))
                                        def class_step(index,scope,active,bindings,private_ready=False):
                                            mode=sources[index][0] if index<len(sources) else None
                                            if not private_ready and mode!='heritage':
                                                prefix=[];scope=dict(scope);bindings=dict(bindings);prepared={}
                                                names=sorted({'@private:'+element['key']['name'] for element in current.get('body',{}).get('body',[]) if element.get('key',{}).get('type')=='PrivateIdentifier'})
                                                for private_name in names:
                                                    token=ident();prefix.append({'op':'jsPrivateName','id':token});hidden='@async-lexical-private:'+ident();scope[hidden]=(token,'jsprivate');active=active+((hidden,'jsprivate'),);bindings[private_name]=hidden;prepared[private_name]=hidden
                                                if prepared: synthetic['_preparedPrivate']=prepared
                                                prefix.extend(class_step(index,scope,active,bindings,True));return prefix
                                            if index==len(sources):
                                                ops=[];value=lexical_dynamic(synthetic,scope,ops,None,class_bindings);ops.extend(continuation(value,scope,active));return ops
                                            mode,element_index,source=sources[index]
                                            def after_source(value,value_scope,value_active):
                                                prefix=[]
                                                if mode=='key':
                                                    length,zero,slot,caught,converted=(ident() for _ in range(5));prefix.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);body=[{'op':'jsToPropertyKeyValue','id':converted,'value':value},{'op':'arrayStore','array':slot,'index':zero,'value':converted}];prefix.append({'op':'jsTry','body':body,'catchId':caught,'catch':abrupt(value_scope,'throw',caught),'finally':[]});value=ident();prefix.append({'op':'arrayLoad','id':value,'array':slot,'index':zero})
                                                key='@async-lexical-class-eager:'+ident();inner=dict(value_scope);inner[key]=(value,'dynamic');identifier={'type':'Identifier','name':key}
                                                if mode=='heritage': synthetic['superClass']=identifier
                                                else: synthetic['body']['body'][element_index]['key']=identifier
                                                prefix.extend(class_step(index+1,inner,value_active+((key,'dynamic'),),bindings,private_ready));return prefix
                                            source=copy.deepcopy(source)
                                            def mark_tdz_paths(part):
                                                if isinstance(part,list): return any([mark_tdz_paths(child) for child in part])
                                                if not isinstance(part,dict) or part.get('_lexicalInitializerClosure') or part.get('_lexicalInitializerClass'): return False
                                                kind=part.get('type')
                                                if kind=='Identifier': return part.get('name') in uninitialized and part.get('name') not in eager_bindings
                                                children=[part.get('object')] if kind=='MemberExpression' and not part.get('computed') else [part.get('value')] if kind=='Property' and not part.get('computed') and not part.get('shorthand') else list(part.values());found=any([mark_tdz_paths(child) for child in children])
                                                if found and kind in ('UnaryExpression','SequenceExpression','BinaryExpression','LogicalExpression','ConditionalExpression','CallExpression','MemberExpression','AwaitExpression','YieldExpression','AssignmentExpression','UpdateExpression','ArrayExpression','ObjectExpression','ChainExpression'): part['_lexicalRecursiveSuspension']=True
                                                return found
                                            mark_tdz_paths(source)
                                            return evaluate(source,scope,active,after_source,level+1,chain_exit,eager_tdz,bindings)
                                        class_prefix.extend(class_step(0,eager_scope,eager_active,eager_bindings));return class_prefix
                                    if kind=='ChainExpression': return evaluate(current['expression'],sc,extras,continuation,level+1,continuation,class_tdz,class_bindings)
                                    if kind in ('AwaitExpression','YieldExpression'):
                                        def after_argument(value,scope,active):
                                            is_yield=kind=='YieldExpression';callback,resumed,status=(ident() for _ in range(3));params,inner=lexical_params(active);params=[{'id':resumed,'type':{'kind':'dynamic'}},{'id':status,'type':{'kind':'i32' if is_yield else 'bool'}}]+params;success=continuation(resumed,inner,active)
                                            if is_yield:
                                                one,two,is_return,is_throw=(ident() for _ in range(4));callback_body=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':status,'right':one},{'op':'eq','id':is_throw,'left':status,'right':two},{'op':'if','condition':is_return,'then':abrupt(inner,'return',resumed),'else':[{'op':'if','condition':is_throw,'then':abrupt(inner,'throw',resumed),'else':success}]}];op='jsAsyncGeneratorYieldStar' if current.get('delegate') else 'jsAsyncGeneratorYield'
                                            else: callback_body=[{'op':'if','condition':status,'then':abrupt(inner,'throw',resumed),'else':success}];op='jsAsyncGeneratorAwait'
                                            definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});return [{'op':op,'value':value,'callee':callback,'captures':lexical_args(scope,active)}]
                                        return evaluate(current['argument'],sc,extras,after_argument,level+1,chain_exit,class_tdz,class_bindings)
                                    if kind in ('ArrayExpression','ObjectExpression'):
                                        object_key='@async-lexical-aggregate:'+ident();obj=ident();ops=[{'op':'jsArrayNew' if kind=='ArrayExpression' else 'jsObjectNew','id':obj}]
                                        if kind=='ObjectExpression':
                                            prototype,boxed=(ident() for _ in range(2));ops.extend([{'op':'jsObjectDefaultPrototype','id':prototype},{'op':'dynamicBox','id':boxed,'value':prototype},{'op':'jsObjectSetPrototype','object':obj,'prototype':boxed}])
                                        local=dict(sc);local[object_key]=(obj,'jsobject');active=extras+((object_key,'jsobject'),)
                                        if kind=='ArrayExpression':
                                            items=current.get('elements',[])
                                            if any(item is not None and item.get('type')=='SpreadElement' for item in items):
                                                cursor_key='@async-lexical-array-index:'+ident();initial=ident();ops.append({'op':'const','id':initial,'type':{'kind':'i32'},'value':'0'});local[cursor_key]=(initial,'i32');active=active+((cursor_key,'i32'),)
                                                def array_spread_step(index,scope,carried):
                                                    if index==len(items):
                                                        key,boxed_length,result=(ident() for _ in range(3));tail=[{'op':'text','id':key,'units':list(map(ord,'length'))},{'op':'dynamicBox','id':boxed_length,'value':scope[cursor_key][0]},{'op':'jsObjectSet','object':scope[object_key][0],'key':key,'value':boxed_length},{'op':'dynamicBox','id':result,'value':scope[object_key][0]}];tail.extend(continuation(result,scope,carried));return tail
                                                    item=items[index]
                                                    if item is None:
                                                        one,next_index=(ident() for _ in range(2));tail=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'add','id':next_index,'left':scope[cursor_key][0],'right':one}];inner=dict(scope);inner[cursor_key]=(next_index,'i32');tail.extend(array_spread_step(index+1,inner,carried));return tail
                                                    is_spread=item.get('type')=='SpreadElement';source=item['argument'] if is_spread else item
                                                    def after_item(value,item_scope,item_active):
                                                        tail=[];inner=dict(item_scope);one=ident();tail.append({'op':'const','id':one,'type':{'kind':'i32'},'value':'1'});cursor=item_scope[cursor_key][0];obj=item_scope[object_key][0]
                                                        if is_spread:
                                                            source_key='@async-lexical-spread:'+ident();source_scope=dict(item_scope);source_scope[source_key]=(value,'dynamic');synthetic={'type':'ArrayExpression','elements':[{'type':'SpreadElement','argument':{'type':'Identifier','name':source_key}}]};snapshot=lexical_dynamic(synthetic,source_scope,tail,None);source_obj,length_key,length_value,length_i,initial_source,source_index,last_source,current_index,last_index,test,element,index_box,index_property,dest_box,dest_property,next_source,next_index=(ident() for _ in range(17));tail.extend([{'op':'dynamicUnbox','id':source_obj,'value':snapshot,'type':{'kind':'jsobject'}},{'op':'text','id':length_key,'units':list(map(ord,'length'))},{'op':'jsObjectGet','id':length_value,'object':source_obj,'key':length_key},{'op':'dynamicUnbox','id':length_i,'value':length_value,'type':{'kind':'i32'}},{'op':'const','id':initial_source,'type':{'kind':'i32'},'value':'0'}]);condition=[{'op':'lt','id':test,'left':source_index,'right':length_i}];body=[{'op':'dynamicBox','id':index_box,'value':source_index},{'op':'jsToPropertyKey','id':index_property,'value':index_box},{'op':'jsObjectGet','id':element,'object':source_obj,'key':index_property},{'op':'dynamicBox','id':dest_box,'value':current_index},{'op':'jsToPropertyKey','id':dest_property,'value':dest_box},{'op':'jsObjectDefineData','object':obj,'key':dest_property,'value':element},{'op':'add','id':next_source,'left':source_index,'right':one},{'op':'add','id':next_index,'left':current_index,'right':one}];tail.append({'op':'loop','state':[{'id':source_index,'initial':initial_source,'result':last_source},{'id':current_index,'initial':cursor,'result':last_index}],'condition':condition,'test':test,'body':body,'next':[next_source,next_index]});inner[cursor_key]=(last_index,'i32')
                                                        else:
                                                            boxed,key,next_index=(ident() for _ in range(3));tail.extend([{'op':'dynamicBox','id':boxed,'value':cursor},{'op':'jsToPropertyKey','id':key,'value':boxed},{'op':'jsObjectDefineData','object':obj,'key':key,'value':value},{'op':'add','id':next_index,'left':cursor,'right':one}]);inner[cursor_key]=(next_index,'i32')
                                                        tail.extend(array_spread_step(index+1,inner,item_active));return tail
                                                    return evaluate(source,scope,carried,after_item,level+1,chain_exit,class_tdz,class_bindings)
                                                ops.extend(array_spread_step(0,local,active));return ops
                                            def array_step(index,scope,carried):
                                                if index==len(items):
                                                    length_key,length,boxed_length,result=(ident() for _ in range(4));tail=[{'op':'text','id':length_key,'units':list(map(ord,'length'))},{'op':'const','id':length,'type':{'kind':'i32'},'value':str(len(items))},{'op':'dynamicBox','id':boxed_length,'value':length},{'op':'jsObjectSet','object':scope[object_key][0],'key':length_key,'value':boxed_length},{'op':'dynamicBox','id':result,'value':scope[object_key][0]}];tail.extend(continuation(result,scope,carried));return tail
                                                item=items[index]
                                                if item is None: return array_step(index+1,scope,carried)
                                                def after_element(value,item_scope,item_active):
                                                    key=ident();tail=[{'op':'text','id':key,'units':list(map(ord,str(index)))},{'op':'jsObjectDefineData','object':item_scope[object_key][0],'key':key,'value':value}];tail.extend(array_step(index+1,item_scope,item_active));return tail
                                                return evaluate(item,scope,carried,after_element,level+1,chain_exit,class_tdz,class_bindings)
                                            ops.extend(array_step(0,local,active));return ops
                                        properties=current.get('properties',[])
                                        def object_step(index,scope,carried):
                                            if index==len(properties):
                                                value=ident();tail=[{'op':'dynamicBox','id':value,'value':scope[object_key][0]}];tail.extend(continuation(value,scope,carried));return tail
                                            prop=properties[index]
                                            if prop.get('type')=='SpreadElement':
                                                def after_spread(value,value_scope,value_active):
                                                    is_null,is_undefined,non_null,boxed,caught=(ident() for _ in range(5));copy=[{'op':'dynamicIs','id':is_null,'value':value,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':is_undefined,'value':value,'type':{'kind':'jsundefined'}},{'op':'eq','id':non_null,'left':is_null,'right':is_undefined}];items=[{'op':'jsToObject','id':boxed,'value':value}];copy_object_excluding(value_scope[object_key][0],boxed,[],items);copy.append({'op':'if','condition':non_null,'then':items,'else':[]});ops=[{'op':'jsTry','body':copy,'catchId':caught,'catch':abrupt(value_scope,'throw',caught),'finally':[]}];ops.extend(object_step(index+1,value_scope,value_active));return ops
                                                return evaluate(prop['argument'],scope,carried,after_spread,level+1,chain_exit,class_tdz,class_bindings)
                                            key_node=prop.get('key',{});is_proto=not prop.get('computed') and not prop.get('shorthand') and (key_node.get('name') if key_node.get('type')=='Identifier' else key_node.get('value'))=='__proto__'
                                            if is_proto:
                                                def after_prototype(value,value_scope,value_active):
                                                    caught=ident();ops=[{'op':'jsTry','body':[{'op':'jsObjectSetLiteralPrototype','object':value_scope[object_key][0],'prototype':value}],'catchId':caught,'catch':abrupt(value_scope,'throw',caught),'finally':[]}];ops.extend(object_step(index+1,value_scope,value_active));return ops
                                                return evaluate(prop['value'],scope,carried,after_prototype,level+1,chain_exit,class_tdz,class_bindings)
                                            def after_key(raw_key,key_scope,key_active):
                                                length,zero,slot,caught,converted=(ident() for _ in range(5));prefix=[{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}];body=[{'op':'jsToPropertyKeyValue','id':converted,'value':raw_key},{'op':'arrayStore','array':slot,'index':zero,'value':converted}];prefix.append({'op':'jsTry','body':body,'catchId':caught,'catch':abrupt(key_scope,'throw',caught),'finally':[]});key=ident();prefix.append({'op':'arrayLoad','id':key,'array':slot,'index':zero});key_name='@async-lexical-property-key:'+ident();with_key=dict(key_scope);with_key[key_name]=(key,'dynamic');key_active=key_active+((key_name,'dynamic'),)
                                                def after_value(value,value_scope,value_active):
                                                    tail=[{'op':'jsObjectDefinePropertyData','object':value_scope[object_key][0],'key':value_scope[key_name][0],'value':value}];tail.extend(object_step(index+1,value_scope,value_active));return tail
                                                if prop.get('method') or prop.get('kind') in ('get','set'):
                                                    method=copy.deepcopy(prop['value']);method['_objectMethod']=True;method['_inferredName']='';method_scope=dict(with_key);method_scope['@home']=(with_key[object_key][0],'jsobject');old_home=mutable.get('@home');mutable['@home']=False
                                                    try: function=lexical_dynamic(method,method_scope,prefix,None,class_bindings)
                                                    finally:
                                                        if old_home is None: mutable.pop('@home',None)
                                                        else: mutable['@home']=old_home
                                                    mode=prop.get('kind');prefix.append({'op':'jsSetFunctionName','function':function,'key':with_key[key_name][0],'prefix':mode if mode in ('get','set') else ''})
                                                    if mode in ('get','set'): prefix.append({'op':'jsObjectUpdateAccessorValueDescriptor','object':with_key[object_key][0],'key':with_key[key_name][0],'getter':function if mode=='get' else None,'setter':function if mode=='set' else None,'enumerable':True,'configurable':True})
                                                    else: prefix.append({'op':'jsObjectDefinePropertyData','object':with_key[object_key][0],'key':with_key[key_name][0],'value':function})
                                                    prefix.extend(object_step(index+1,with_key,key_active));return prefix
                                                prefix.extend(evaluate(prop['value'],with_key,key_active,after_value,level+1,chain_exit,class_tdz,class_bindings));return prefix
                                            if prop.get('computed'): return evaluate(prop['key'],scope,carried,after_key,level+1,chain_exit,class_tdz,class_bindings)
                                            node=prop.get('key',{});name=node.get('name') if node.get('type')=='Identifier' else node.get('value')
                                            if not isinstance(name,str): fail('UNSUPPORTED_FEATURE','JavaScript lexical object property name')
                                            raw=name.encode('utf-16-le','surrogatepass');text_key,boxed=(ident() for _ in range(2));prefix=[{'op':'text','id':text_key,'units':[raw[n]|raw[n+1]<<8 for n in range(0,len(raw),2)]},{'op':'dynamicBox','id':boxed,'value':text_key}];prefix.extend(after_key(boxed,scope,carried));return prefix
                                        ops.extend(object_step(0,local,active));return ops
                                    if kind in ('AssignmentExpression','UpdateExpression'):
                                        def logical_assignment(old,scope,active,write):
                                            ops=[];operator=current['operator']
                                            if operator=='??=':
                                                null,undefined,equal,condition=(ident() for _ in range(4));ops.extend([{'op':'dynamicIs','id':null,'value':old,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':undefined,'value':old,'type':{'kind':'jsundefined'}},{'op':'eq','id':equal,'left':null,'right':undefined},{'op':'not','id':condition,'value':equal}])
                                            else: condition=truthy(old,'dynamic',ops)
                                            apply=evaluate(current['right'],dict(scope),active,write,level+1,chain_exit,class_tdz,class_bindings);skip=continuation(old,dict(scope),active);yes,no=(apply,skip) if operator in ('&&=','??=') else (skip,apply);ops.append({'op':'if','condition':condition,'then':yes,'else':no});return ops
                                        target=current['left'] if kind=='AssignmentExpression' else current['argument']
                                        if target.get('type')=='Identifier':
                                            name=target['name']
                                            if name in class_bindings:
                                                if kind=='AssignmentExpression' and current.get('operator')=='=': return evaluate(current['right'],sc,extras,lambda value,scope,active:lexical_tdz(scope),level+1,chain_exit,class_tdz,class_bindings)
                                                return lexical_tdz(sc)
                                            key=name if name in loop_names else lexical_alias.get(name,name);binding=sc.get(key)
                                            if binding is None or binding[1] not in ('cell:dynamic','cell:tdz-let') or key not in loop_names and key not in lexical_alias.values() and not body_mutable.get(key,False): fail('UNSUPPORTED_FEATURE','JavaScript lexical mutation binding')
                                            if kind=='AssignmentExpression':
                                                def write_identifier(value,scope,active):
                                                    if name in uninitialized: return lexical_tdz(scope)
                                                    ops=[]
                                                    if scope[key][1]=='cell:tdz-let':
                                                        guarded=[];guard_lexical_cell(guarded,scope[key][0]);async_generator_store(key,value,scope,guarded);caught=ident();ops.append({'op':'jsTry','body':guarded,'catchId':caught,'catch':abrupt(scope,'throw',caught),'finally':[]})
                                                    else: async_generator_store(key,value,scope,ops)
                                                    ops.extend(continuation(value,scope,active));return ops
                                                if current['operator']=='=': return evaluate(current['right'],sc,extras,write_identifier,level+1,chain_exit,class_tdz,class_bindings)
                                                if name in uninitialized: return lexical_tdz(sc)
                                                ops=[];old_value=lexical_dynamic({'type':'Identifier','name':name},sc,ops,None)
                                                if current['operator'] in ('&&=','||=','??='): ops.extend(logical_assignment(old_value,sc,extras,write_identifier));return ops
                                                old_key='@async-lexical-compound-old:'+ident();local=dict(sc);local[old_key]=(old_value,'dynamic');active=extras+((old_key,'dynamic'),)
                                                def calculate_identifier(value,scope,carried):
                                                    value_key='@async-lexical-compound-value:'+ident();working=dict(scope);working[value_key]=(value,'dynamic');expr={'type':'BinaryExpression','operator':current['operator'][:-1],'left':{'type':'Identifier','name':old_key},'right':{'type':'Identifier','name':value_key}};result_ops=[];result=lexical_dynamic(expr,working,result_ops,None);result_ops.extend(write_identifier(result,scope,carried));return result_ops
                                                ops.extend(evaluate(current['right'],local,active,calculate_identifier,level+1,chain_exit,class_tdz,class_bindings));return ops
                                            if name in uninitialized: return lexical_tdz(sc)
                                            old_ops=[];old=lexical_dynamic({'type':'Identifier','name':name},sc,old_ops,None);length,zero,one,slot,caught=(ident() for _ in range(5));old_ops.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);guarded=[];numeric,new_value=dynamic_update(old,current['operator'],guarded);guarded.extend([{'op':'arrayStore','array':slot,'index':zero,'value':numeric},{'op':'arrayStore','array':slot,'index':one,'value':new_value}]);old_ops.append({'op':'jsTry','body':guarded,'catchId':caught,'catch':abrupt(sc,'throw',caught),'finally':[]});old_value,new_value=(ident() for _ in range(2));old_ops.extend([{'op':'arrayLoad','id':old_value,'array':slot,'index':zero},{'op':'arrayLoad','id':new_value,'array':slot,'index':one}]);async_generator_store(key,new_value,sc,old_ops);old_ops.extend(continuation(new_value if current.get('prefix') else old_value,sc,extras));return old_ops
                                        def after_base(base,scope,active):
                                            base_key='@async-lexical-reference-base:'+ident();local=dict(scope);local[base_key]=(base,'dynamic');carried=active+((base_key,'dynamic'),)
                                            def after_key(key_value,key_scope,key_active):
                                                key_name='@async-lexical-reference-key:'+ident();local_key=dict(key_scope)
                                                if target.get('computed'): local_key[key_name]=(key_value,'dynamic');key_active=key_active+((key_name,'dynamic'),)
                                                synthetic={'type':'MemberExpression','object':{'type':'Super'} if target.get('object',{}).get('type')=='Super' else {'type':'Identifier','name':base_key},'property':{'type':'Identifier','name':key_name} if target.get('computed') else target['property'],'computed':target.get('computed',False),'optional':False}
                                                def perform(value,value_scope,value_active):
                                                    ref=dict(value_scope)
                                                    if kind=='AssignmentExpression':
                                                        value_key='@async-lexical-reference-value:'+ident();ref[value_key]=(value,'dynamic');operation={'type':'AssignmentExpression','operator':'=','left':synthetic,'right':{'type':'Identifier','name':value_key}}
                                                    else: operation={'type':'UpdateExpression','operator':current['operator'],'prefix':current.get('prefix',False),'argument':synthetic}
                                                    ops=[];result=lexical_dynamic(operation,ref,ops,None,class_bindings);ops.extend(continuation(result,value_scope,value_active));return ops
                                                if kind=='AssignmentExpression':
                                                    if current['operator']=='=': return evaluate(current['right'],local_key,key_active,perform,level+1,chain_exit,class_tdz,class_bindings)
                                                    getter_ops=[];old_value=lexical_dynamic(synthetic,local_key,getter_ops,None,class_bindings)
                                                    if current['operator'] in ('&&=','||=','??='): getter_ops.extend(logical_assignment(old_value,local_key,key_active,perform));return getter_ops
                                                    old_key='@async-lexical-compound-old:'+ident();with_old=dict(local_key);with_old[old_key]=(old_value,'dynamic');old_active=key_active+((old_key,'dynamic'),)
                                                    def calculate_member(value,value_scope,value_active):
                                                        value_key='@async-lexical-compound-value:'+ident();working=dict(value_scope);working[value_key]=(value,'dynamic');expr={'type':'BinaryExpression','operator':current['operator'][:-1],'left':{'type':'Identifier','name':old_key},'right':{'type':'Identifier','name':value_key}};result_ops=[];result=lexical_dynamic(expr,working,result_ops,None);result_ops.extend(perform(result,value_scope,value_active));return result_ops
                                                    getter_ops.extend(evaluate(current['right'],with_old,old_active,calculate_member,level+1,chain_exit,class_tdz,class_bindings));return getter_ops
                                                return perform(None,local_key,key_active)
                                            if target.get('computed'): return evaluate(target['property'],local,carried,after_key,level+1,chain_exit,class_tdz,class_bindings)
                                            return after_key(None,local,carried)
                                        if target.get('object',{}).get('type')=='Super':
                                            if '@this' not in sc or '@home' not in sc: fail('UNSUPPORTED_FEATURE','JavaScript super lexical receiver')
                                            return after_base(sc['@this'][0],sc,extras)
                                        return evaluate(target['object'],sc,extras,after_base,level+1,chain_exit,class_tdz,class_bindings)
                                    if kind in ('MemberExpression','CallExpression'):
                                        def optional_branch(value,scope,active,proceed):
                                            if chain_exit is None: fail('UNSUPPORTED_FEATURE','JavaScript optional chain context')
                                            null,undefined,equal,is_nullish,missing=(ident() for _ in range(5));ops=[{'op':'dynamicIs','id':null,'value':value,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':undefined,'value':value,'type':{'kind':'jsundefined'}},{'op':'eq','id':equal,'left':null,'right':undefined},{'op':'not','id':is_nullish,'value':equal},{'op':'jsUndefined','id':missing}];ops.append({'op':'if','condition':is_nullish,'then':chain_exit(missing,dict(scope),active),'else':proceed()});return ops
                                        def member(node,scope,active,done):
                                            def after_object(obj,object_scope,object_active):
                                                object_key='@async-lexical-receiver:'+ident();local=dict(object_scope);local[object_key]=(obj,'dynamic');captured=object_active+((object_key,'dynamic'),)
                                                def property_ready(key_value,key_scope,key_active):
                                                    synthetic={'type':'MemberExpression','object':{'type':'Super'} if node.get('object',{}).get('type')=='Super' else {'type':'Identifier','name':object_key},'computed':node.get('computed',False),'optional':False}
                                                    if node.get('computed'):
                                                        key_name='@async-lexical-key:'+ident();key_scope=dict(key_scope);key_scope[key_name]=(key_value,'dynamic');synthetic['property']={'type':'Identifier','name':key_name}
                                                    else: synthetic['property']=node['property']
                                                    ops=[];value=lexical_dynamic(synthetic,key_scope,ops,None,class_bindings);ops.extend(done(value,key_scope[object_key][0],key_scope,key_active));return ops
                                                def proceed():
                                                    if node.get('computed'): return evaluate(node['property'],local,captured,property_ready,level+1,chain_exit,class_tdz,class_bindings)
                                                    return property_ready(None,local,captured)
                                                return optional_branch(obj,object_scope,object_active,proceed) if node.get('optional') else proceed()
                                            if node.get('object',{}).get('type')=='Super':
                                                if '@this' not in scope or '@home' not in scope: fail('UNSUPPORTED_FEATURE','JavaScript super lexical receiver')
                                                return after_object(scope['@this'][0],scope,active)
                                            return evaluate(node['object'],scope,active,after_object,level+1,chain_exit,class_tdz,class_bindings)
                                        if kind=='MemberExpression': return member(current,sc,extras,lambda value,receiver,scope,active:continuation(value,scope,active))
                                        def arguments(function,receiver,scope,active):
                                            if current.get('optional'):
                                                def proceed():
                                                    old_optional=current.get('optional');current['optional']=False
                                                    try: return arguments(function,receiver,scope,active)
                                                    finally: current['optional']=old_optional
                                                return optional_branch(function,scope,active,proceed)
                                            function_key='@async-lexical-function:'+ident();receiver_key='@async-lexical-this:'+ident();local=dict(scope);local[function_key]=(function,'dynamic');local[receiver_key]=(receiver,'dynamic');captured=active+((function_key,'dynamic'),(receiver_key,'dynamic'));args=current.get('arguments',[])
                                            if any(arg.get('type')=='SpreadElement' for arg in args):
                                                array_key='@async-lexical-args:'+ident();cursor_key='@async-lexical-arg-index:'+ident();array,zero=(ident() for _ in range(2));prefix=[{'op':'jsArrayNew','id':array},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'}];local[array_key]=(array,'jsobject');local[cursor_key]=(zero,'i32');captured=captured+((array_key,'jsobject'),(cursor_key,'i32'))
                                                def spread_step(index,working,carried):
                                                    if index==len(args):
                                                        function_value=working[function_key][0];receiver_value=working[receiver_key][0];array_value=working[array_key][0];boxed,intrinsic,undefined,result,length,slot,zero_id,caught=(ident() for _ in range(8));ops=[{'op':'dynamicBox','id':boxed,'value':array_value},{'op':'jsIntrinsicCallable','id':intrinsic,'name':'Reflect.apply'},{'op':'jsUndefined','id':undefined},{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero_id,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}];body=[{'op':'jsCallBuiltin','id':result,'function':intrinsic,'receiver':undefined,'args':[function_value,receiver_value,boxed]},{'op':'arrayStore','array':slot,'index':zero_id,'value':result}];ops.append({'op':'jsTry','body':body,'catchId':caught,'catch':abrupt(working,'throw',caught),'finally':[]});value=ident();ops.append({'op':'arrayLoad','id':value,'array':slot,'index':zero_id});ops.extend(continuation(value,working,carried));return ops
                                                    arg=args[index];is_spread=arg.get('type')=='SpreadElement';source=arg['argument'] if is_spread else arg
                                                    def after_spread_value(value,value_scope,value_active):
                                                        ops=[];next_scope=dict(value_scope);cursor=value_scope[cursor_key][0];array=value_scope[array_key][0];one=ident();ops.append({'op':'const','id':one,'type':{'kind':'i32'},'value':'1'})
                                                        if is_spread:
                                                            source_key='@async-lexical-spread:'+ident();snapshot_scope=dict(value_scope);snapshot_scope[source_key]=(value,'dynamic');synthetic={'type':'ArrayExpression','elements':[{'type':'SpreadElement','argument':{'type':'Identifier','name':source_key}}]};snapshot=lexical_dynamic(synthetic,snapshot_scope,ops,None);obj,length_key,length_value,length_i,initial_source,source_index,last_source,current_index,last_index,test,item,index_box,index_property,dest_box,dest_property,next_source,next_index=(ident() for _ in range(17));ops.extend([{'op':'dynamicUnbox','id':obj,'value':snapshot,'type':{'kind':'jsobject'}},{'op':'text','id':length_key,'units':list(map(ord,'length'))},{'op':'jsObjectGet','id':length_value,'object':obj,'key':length_key},{'op':'dynamicUnbox','id':length_i,'value':length_value,'type':{'kind':'i32'}},{'op':'const','id':initial_source,'type':{'kind':'i32'},'value':'0'}]);condition=[{'op':'lt','id':test,'left':source_index,'right':length_i}];body=[{'op':'dynamicBox','id':index_box,'value':source_index},{'op':'jsToPropertyKey','id':index_property,'value':index_box},{'op':'jsObjectGet','id':item,'object':obj,'key':index_property},{'op':'dynamicBox','id':dest_box,'value':current_index},{'op':'jsToPropertyKey','id':dest_property,'value':dest_box},{'op':'jsObjectDefineData','object':array,'key':dest_property,'value':item},{'op':'add','id':next_source,'left':source_index,'right':one},{'op':'add','id':next_index,'left':current_index,'right':one}];ops.append({'op':'loop','state':[{'id':source_index,'initial':initial_source,'result':last_source},{'id':current_index,'initial':cursor,'result':last_index}],'condition':condition,'test':test,'body':body,'next':[next_source,next_index]});next_scope[cursor_key]=(last_index,'i32')
                                                        else:
                                                            boxed,key,next_index=(ident() for _ in range(3));ops.extend([{'op':'dynamicBox','id':boxed,'value':cursor},{'op':'jsToPropertyKey','id':key,'value':boxed},{'op':'jsObjectDefineData','object':array,'key':key,'value':value},{'op':'add','id':next_index,'left':cursor,'right':one}]);next_scope[cursor_key]=(next_index,'i32')
                                                        ops.extend(spread_step(index+1,next_scope,value_active));return ops
                                                    return evaluate(source,working,carried,after_spread_value,level+1,chain_exit,class_tdz,class_bindings)
                                                prefix.extend(spread_step(0,local,captured));return prefix
                                            def next_argument(index,working,carried,arg_keys):
                                                if index==len(args):
                                                    length,zero,slot,caught,result=(ident() for _ in range(5));ops=[{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}];body=[{'op':'jsCall','id':result,'function':working[function_key][0],'receiver':working[receiver_key][0],'args':[working[key][0] for key in arg_keys]},{'op':'arrayStore','array':slot,'index':zero,'value':result}];ops.append({'op':'jsTry','body':body,'catchId':caught,'catch':abrupt(working,'throw',caught),'finally':[]});value=ident();ops.append({'op':'arrayLoad','id':value,'array':slot,'index':zero});ops.extend(continuation(value,working,carried));return ops
                                                def after_argument(value,argument_scope,argument_active):
                                                    key='@async-lexical-argument:'+ident();next_scope=dict(argument_scope);next_scope[key]=(value,'dynamic');return next_argument(index+1,next_scope,argument_active+((key,'dynamic'),),arg_keys+[key])
                                                return evaluate(args[index],working,carried,after_argument,level+1,chain_exit,class_tdz,class_bindings)
                                            return next_argument(0,local,captured,[])
                                        callee=current['callee']
                                        if callee.get('type')=='MemberExpression': return member(callee,sc,extras,arguments)
                                        def after_callee(function,scope,active):
                                            undefined=ident();ops=[{'op':'jsUndefined','id':undefined}];ops.extend(arguments(function,undefined,scope,active));return ops
                                        return evaluate(callee,sc,extras,after_callee,level+1,chain_exit,class_tdz,class_bindings)
                                    if kind=='UnaryExpression':
                                        def after_unary(value,scope,active):
                                            key='@async-lexical-unary:'+ident();local=dict(scope);local[key]=(value,'dynamic');operation={'type':'UnaryExpression','operator':current['operator'],'prefix':True,'argument':{'type':'Identifier','name':key}};ops=[];result=lexical_dynamic(operation,local,ops,None);ops.extend(continuation(result,scope,active));return ops
                                        return evaluate(current['argument'],sc,extras,after_unary,level+1,chain_exit,class_tdz,class_bindings)
                                    if kind=='SequenceExpression':
                                        sequence=current['expressions']
                                        def sequence_step(index,scope,active):
                                            if index==len(sequence)-1: return evaluate(sequence[index],scope,active,continuation,level+1,chain_exit,class_tdz,class_bindings)
                                            return evaluate(sequence[index],scope,active,lambda value,inner,carried:sequence_step(index+1,inner,carried),level+1,chain_exit,class_tdz,class_bindings)
                                        return sequence_step(0,sc,extras)
                                    if kind=='BinaryExpression':
                                        if current.get('operator')=='in' and current.get('left',{}).get('type')=='PrivateIdentifier':
                                            def after_private_object(value,scope,active):
                                                key='@async-lexical-private-brand:'+ident();local=dict(scope);local[key]=(value,'dynamic');expr={'type':'BinaryExpression','operator':'in','left':current['left'],'right':{'type':'Identifier','name':key}};ops=[];result=lexical_dynamic(expr,local,ops,None,class_bindings);ops.extend(continuation(result,scope,active));return ops
                                            return evaluate(current['right'],sc,extras,after_private_object,level+1,chain_exit,class_tdz,class_bindings)
                                        def after_left(left,scope,active):
                                            key='@async-lexical-expression:'+ident();local=dict(scope);local[key]=(left,'dynamic');captured=active+((key,'dynamic'),)
                                            def after_right(right,right_scope,right_active):
                                                right_key='@async-lexical-expression:'+ident();working=dict(right_scope);working[right_key]=(right,'dynamic');expr=copy.deepcopy(current);expr.pop('_lexicalRecursiveSuspension',None);expr['left']={'type':'Identifier','name':key};expr['right']={'type':'Identifier','name':right_key};ops=[];value=lexical_dynamic(expr,working,ops,None);ops.extend(continuation(value,right_scope,right_active));return ops
                                            return evaluate(current['right'],local,captured,after_right,level+1,chain_exit,class_tdz,class_bindings)
                                        return evaluate(current['left'],sc,extras,after_left,level+1,chain_exit,class_tdz,class_bindings)
                                    if kind in ('LogicalExpression','ConditionalExpression'):
                                        source=current['left'] if kind=='LogicalExpression' else current['test']
                                        def after_test(value,scope,active):
                                            ops=[]
                                            if kind=='LogicalExpression' and current['operator']=='??':
                                                null,undefined,equal,condition=(ident() for _ in range(4));ops.extend([{'op':'dynamicIs','id':null,'value':value,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':undefined,'value':value,'type':{'kind':'jsundefined'}},{'op':'eq','id':equal,'left':null,'right':undefined},{'op':'not','id':condition,'value':equal}])
                                            else: condition=truthy(value,'dynamic',ops)
                                            if kind=='ConditionalExpression': yes=evaluate(current['consequent'],dict(scope),active,continuation,level+1,chain_exit,class_tdz,class_bindings);no=evaluate(current['alternate'],dict(scope),active,continuation,level+1,chain_exit,class_tdz,class_bindings)
                                            else:
                                                right=evaluate(current['right'],dict(scope),active,continuation,level+1,chain_exit,class_tdz,class_bindings);left=continuation(value,dict(scope),active);yes,no=(right,left) if current['operator'] in ('&&','??') else (left,right)
                                            ops.append({'op':'if','condition':condition,'then':yes,'else':no});return ops
                                        return evaluate(source,sc,extras,after_test,level+1,chain_exit,class_tdz,class_bindings)
                                    fail('UNSUPPORTED_FEATURE','JavaScript lexical suspended expression')
                                return evaluate(node,mapped,(),lambda value,scope,active:finish(value,scope))
                            def update_sequence(parts,index,mapped):
                                if index==len(parts): return [{'op':'jsAsyncGeneratorContinue','callee':lexical_check_id,'args':lexical_args(mapped)}]
                                part=parts[index];rhs=part.get('right') if part.get('type')=='AssignmentExpression' else None;candidate,post,post_key=suspension(rhs);ops=[]
                                if candidate is not None and isinstance(rhs,dict) and rhs.get('_lexicalRecursiveSuspension'):
                                    def finish(result,inner):
                                        success=[];async_generator_store(part['left']['name'],result,inner,success);success.extend(update_sequence(parts,index+1,inner));return success
                                    return suspended_expression(rhs,mapped,finish)
                                if candidate is not None:
                                    value=lexical_dynamic(candidate['argument'],mapped,ops,None);is_yield=candidate['type']=='YieldExpression';callback,resumed,status=(ident() for _ in range(3));params,inner=lexical_params();params=[{'id':resumed,'type':{'kind':'dynamic'}},{'id':status,'type':{'kind':'i32' if is_yield else 'bool'}}]+params;success=[];result=resumed
                                    if post is not None: inner[post_key]=(resumed,'dynamic');result=lexical_dynamic(post,inner,success,None)
                                    async_generator_store(part['left']['name'],result,inner,success);success.extend(update_sequence(parts,index+1,inner))
                                    if is_yield:
                                        one,two,is_return,is_throw=(ident() for _ in range(4));callback_body=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':status,'right':one},{'op':'eq','id':is_throw,'left':status,'right':two},{'op':'if','condition':is_return,'then':abrupt(inner,'return',resumed),'else':[{'op':'if','condition':is_throw,'then':abrupt(inner,'throw',resumed),'else':success}]}];op='jsAsyncGeneratorYieldStar' if candidate.get('delegate') else 'jsAsyncGeneratorYield'
                                    else: callback_body=[{'op':'if','condition':status,'then':abrupt(inner,'throw',resumed),'else':success}];op='jsAsyncGeneratorAwait'
                                    definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});ops.append({'op':op,'value':value,'callee':callback,'captures':lexical_args(mapped)});return ops
                                local=dict(mapped);local_mutable=dict(body_mutable);local_mutable.update({name:True for name in loop_names})
                                for alias,source in lexical_alias.items():
                                    if alias not in loop_names: local[alias]=mapped[source];local_mutable[alias]=True
                                evaluated=[];async_generator_assign(part,local,local_mutable,evaluated);caught=ident();ops.append({'op':'jsTry','body':evaluated,'catchId':caught,'catch':abrupt(mapped,'throw',caught),'finally':[]});ops.extend(update_sequence(parts,index+1,mapped));return ops
                            def lexical_try(item,tail,mapped,outer_context):
                                code_key='@async-lexical-code:'+ident();value_key='@async-lexical-value:'+ident();catch_key='@async-lexical-catch:'+ident();handler=item.get('handler');finalizer=item.get('finalizer');outer_extras=() if outer_context is None else outer_context['extras'];outer_aliases={} if outer_context is None else dict(outer_context.get('aliases',{}));final_extras=outer_extras+((code_key,'i32'),(value_key,'dynamic'))
                                if len(parent_names)+len(loop_names)+len(final_extras)>64: fail('RESOURCE_LIMIT','JavaScript async generator lexical finally captures')
                                def strip(sc): local=dict(sc);local.pop(code_key,None);local.pop(value_key,None);return local
                                def after_final(sc,_unused=None):
                                    code=sc[code_key][0];saved=sc[value_key][0];local=strip(sc);normal=lexical_steps(tail,dict(local),outer_context);region=[]
                                    statuses=((1,'return'),(2,'throw'),(3,'break'),(4,'continue'))+(((5,'outer-break'),(6,'outer-continue')) if statement.get('_generatorLabels') else ())+tuple((7+index,kind) for index,kind in enumerate(far_kinds))
                                    for status,kind in reversed(statuses):
                                        constant,match=(ident() for _ in range(2));region.extend([{'op':'const','id':constant,'type':{'kind':'i32'},'value':str(status)},{'op':'eq','id':match,'left':code,'right':constant}]);normal=[{'op':'if','condition':match,'then':lexical_route(outer_context,kind,dict(local),saved if kind in ('return','throw') else None),'else':normal}]
                                    region.extend(normal);return region
                                final_context={'extras':final_extras,'aliases':outer_aliases,'local_labels':() if outer_context is None else outer_context.get('local_labels',()),'lexical_label_allowed':outer_context is None or outer_context.get('lexical_label_allowed',False),'normal':after_final}
                                for kind in ('return','throw','break','continue','outer-break','outer-continue')+far_kinds: final_context[kind]=lambda sc,value=None,kind=kind:lexical_route(outer_context,kind,strip(sc),value)
                                def begin_final(sc,status,value):
                                    code=ident();ops=[{'op':'const','id':code,'type':{'kind':'i32'},'value':str(status)}]
                                    if value is None: value=ident();ops.append({'op':'jsUndefined','id':value})
                                    inner=dict(sc);inner[code_key]=(code,'i32');inner[value_key]=(value,'dynamic');ops.extend(lexical_steps(finalizer['body'] if finalizer else [],inner,final_context));return ops
                                try_context={'extras':outer_extras,'aliases':outer_aliases,'local_labels':() if outer_context is None else outer_context.get('local_labels',()),'lexical_label_allowed':outer_context is None or outer_context.get('lexical_label_allowed',False),'normal':lambda sc,value=None:begin_final(sc,0,None)}
                                for kind,status in (('return',1),('break',3),('continue',4),('outer-break',5),('outer-continue',6))+tuple((kind,7+index) for index,kind in enumerate(far_kinds)): try_context[kind]=lambda sc,value=None,status=status:begin_final(sc,status,value)
                                def begin_catch(sc,value):
                                    if handler is None: return begin_final(sc,2,value)
                                    length,zero,cell=(ident() for _ in range(3));prefix=[{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}];catch_scope=dict(sc);catch_scope[catch_key]=(cell,'cell:dynamic');param=handler.get('param');aliases=dict(outer_aliases)
                                    if param is not None: aliases[param['name']]=catch_key
                                    extras=outer_extras+((catch_key,'cell:dynamic'),)
                                    if len(parent_names)+len(loop_names)+len(extras)>64: fail('RESOURCE_LIMIT','JavaScript async generator lexical catch captures')
                                    catch_context={'extras':extras,'aliases':aliases,'local_labels':() if outer_context is None else outer_context.get('local_labels',()),'lexical_label_allowed':outer_context is None or outer_context.get('lexical_label_allowed',False),'normal':lambda inner,unused=None:begin_final(inner,0,None)}
                                    for kind,status in (('return',1),('throw',2),('break',3),('continue',4),('outer-break',5),('outer-continue',6))+tuple((kind,7+index) for index,kind in enumerate(far_kinds)): catch_context[kind]=lambda inner,val=None,status=status:begin_final(inner,status,val)
                                    return prefix+lexical_steps(handler['body']['body'],catch_scope,catch_context)
                                try_context['throw']=begin_catch
                                return lexical_steps(item['block']['body'],mapped,try_context)
                            def lexical_while(item,tail,mapped,outer_context):
                                extras=() if outer_context is None else outer_context['extras'];aliases={} if outer_context is None else outer_context.get('aliases',{});lexical_check_id,exit_id=(ident() for _ in range(2));update_id=ident() if item.get('type')=='ForStatement' and item.get('update') is not None else lexical_check_id;exit_params,exit_scope=lexical_params(extras);exit_body=lexical_steps(tail,exit_scope,outer_context);definitions.append({'op':'function','id':exit_id,'params':exit_params,'returns':{'kind':'dynamic'},'body':exit_body})
                                def transfer(sc,target): return [{'op':'jsAsyncGeneratorContinue','callee':target,'args':lexical_args(sc,extras)}]
                                inner_context={'extras':extras,'aliases':aliases,'local_labels':tuple(item.get('_asyncLexicalLabels',())),'normal':lambda sc,value=None:transfer(sc,update_id),'continue':lambda sc,value=None:transfer(sc,update_id),'break':lambda sc,value=None:transfer(sc,exit_id)}
                                for kind in ('return','throw','outer-break','outer-continue')+far_kinds: inner_context[kind]=lambda sc,value=None,kind=kind:lexical_route(outer_context,kind,sc,value)
                                if update_id!=lexical_check_id:
                                    update_params,update_scope=lexical_params(extras);update_body=lexical_steps([{'type':'ExpressionStatement','expression':item['update']}],update_scope,{'extras':extras,'aliases':aliases,'normal':lambda sc,value=None:transfer(sc,lexical_check_id),'throw':lambda sc,value=None:lexical_route(outer_context,'throw',sc,value)});definitions.append({'op':'function','id':update_id,'params':update_params,'returns':{'kind':'dynamic'},'body':update_body})
                                check_params,check_scope=lexical_params(extras);check_body=[];test=truthy(lexical_dynamic(item['test'],check_scope,check_body,outer_context),'dynamic',check_body) if aliases and item.get('test') is not None else condition(item.get('test'),check_scope,check_body,outer_context);body=item['body'];body_items=body.get('body',[]) if body.get('type')=='BlockStatement' else [body];yes=lexical_steps(body_items,dict(check_scope),inner_context);no=transfer(check_scope,exit_id);check_body.append({'op':'if','condition':test,'then':yes,'else':no});definitions.append({'op':'function','id':lexical_check_id,'params':check_params,'returns':{'kind':'dynamic'},'body':check_body})
                                if item.get('type')=='ForStatement' and item.get('init') is not None: return lexical_steps([{'type':'ExpressionStatement','expression':item['init']}],mapped,{'extras':extras,'aliases':aliases,'normal':lambda sc,value=None:transfer(sc,lexical_check_id),'throw':lambda sc,value=None:lexical_route(outer_context,'throw',sc,value)})
                                return transfer(mapped,lexical_check_id)
                            def lexical_steps(items,mapped,context=None):
                                expansion[0]+=1
                                if expansion[0]>256: fail('RESOURCE_LIMIT','JavaScript async generator lexical loop expansion')
                                if not items: return context['normal'](mapped,None) if context is not None else update_loop(mapped)
                                item=items[0];kind=item['type'];ops=[]
                                if kind=='IfStatement':
                                    test_node=item['test'];aliases={} if context is None else context.get('aliases',{});pending=[test_node];shadowed=False
                                    while pending:
                                        part=pending.pop()
                                        if isinstance(part,list): pending.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('type')=='Identifier' and part.get('name') in aliases: shadowed=True;break
                                        pending.extend(part.values())
                                    test=condition(test_node,mapped,ops,context) if not shadowed and lexical_condition_syntax(test_node) else truthy(lexical_dynamic(test_node,mapped,ops,context),'dynamic',ops);arm=lambda v: [] if v is None else v.get('body',[]) if v.get('type')=='BlockStatement' else [v];yes=lexical_steps(arm(item['consequent'])+items[1:],dict(mapped),context);no=lexical_steps(arm(item.get('alternate'))+items[1:],dict(mapped),context);ops.append({'op':'if','condition':test,'then':yes,'else':no});return ops
                                if kind=='LabeledStatement':
                                    labelled=item
                                    while labelled.get('type')=='LabeledStatement': labelled=labelled['body']
                                    if labelled.get('_asyncLexicalLabels') is None: fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical label')
                                    if labelled.get('_asyncForAwaitLexical') is not None: return lexical_steps([labelled]+items[1:],mapped,context)
                                    return lexical_while(labelled,items[1:],mapped,context)
                                if kind=='ForStatement' and item.get('_asyncForAwaitLexical') is not None:
                                    nested_alias=dict(lexical_alias)
                                    if context is not None: nested_alias.update(context.get('aliases',{}))
                                    keys=list(mapped);nested_bridge={'names':keys};extras=() if context is None else context['extras']
                                    if len(keys)>64: fail('RESOURCE_LIMIT','JavaScript async generator nested lexical captures')
                                    for transfer_kind in ('normal','return','throw'):
                                        callback=ident();params=[];inner={}
                                        for key in keys:
                                            param=ident();binding_kind=mapped[key][1];params.append({'id':param,'type':descriptor(binding_kind)});inner[key]=(param,binding_kind)
                                        value=None
                                        if transfer_kind!='normal': value=ident();params.append({'id':value,'type':{'kind':'dynamic'}})
                                        callback_body=lexical_steps(items[1:],inner,context) if transfer_kind=='normal' else lexical_route(context,transfer_kind,inner,value)
                                        definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});nested_bridge[transfer_kind]=callback
                                    nested_bridge['_labels']={}
                                    for label in statement.get('_generatorLabels',[]):
                                        routes={}
                                        for transfer_kind in ('break','continue'):
                                            callback=ident();params=[];inner={}
                                            for key in keys:
                                                param=ident();binding_kind=mapped[key][1];params.append({'id':param,'type':descriptor(binding_kind)});inner[key]=(param,binding_kind)
                                            callback_body=lexical_route(context,'outer-'+transfer_kind,inner)
                                            definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});routes[transfer_kind]=callback
                                        nested_bridge['_labels'][label]=routes
                                    for label in loop.get('_asyncLexicalLabels',[]):
                                        if label in nested_bridge['_labels']: fail('UNSUPPORTED_FEATURE','JavaScript async generator nested lexical duplicate label')
                                        routes={}
                                        for transfer_kind in ('break','continue'):
                                            callback=ident();params=[];inner={}
                                            for key in keys:
                                                param=ident();binding_kind=mapped[key][1];params.append({'id':param,'type':descriptor(binding_kind)});inner[key]=(param,binding_kind)
                                            callback_body=lexical_route(context,transfer_kind,inner)
                                            definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});routes[transfer_kind]=callback
                                        nested_bridge['_labels'][label]=routes
                                    for label in far_labels:
                                        if label in nested_bridge['_labels']: fail('UNSUPPORTED_FEATURE','JavaScript async generator nested lexical duplicate label')
                                        routes={}
                                        for transfer_kind in ('break','continue'):
                                            callback=ident();params=[];inner={}
                                            for key in keys:
                                                param=ident();binding_kind=mapped[key][1];params.append({'id':param,'type':descriptor(binding_kind)});inner[key]=(param,binding_kind)
                                            callback_body=lexical_route(context,'label-'+transfer_kind+':'+label,inner)
                                            definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});routes[transfer_kind]=callback
                                        nested_bridge['_labels'][label]=routes
                                    return body_lexical_for(item,[],dict(mapped),nested_bridge,nested_alias)
                                if kind in ('WhileStatement','ForStatement'): return lexical_while(item,items[1:],mapped,context)
                                if kind=='TryStatement': return lexical_try(item,items[1:],mapped,context)
                                if kind in ('BreakStatement','ContinueStatement'):
                                    label=item.get('label')
                                    if label is not None:
                                        if context is not None and label.get('name') in context.get('local_labels',()): return lexical_route(context,'break' if kind=='BreakStatement' else 'continue',mapped)
                                        if label.get('name') in loop.get('_asyncLexicalLabels',[]):
                                            if context is not None and not context.get('lexical_label_allowed',False): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical label nesting')
                                            return lexical_route(context,'break' if kind=='BreakStatement' else 'continue',mapped)
                                        if label.get('name') not in statement.get('_generatorLabels',[]):
                                            if bridge is None or label.get('name') not in bridge.get('_labels',{}): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical outer label')
                                            return lexical_route(context,'label-'+('break' if kind=='BreakStatement' else 'continue')+':'+label['name'],mapped)
                                        return lexical_route(context,'outer-break' if kind=='BreakStatement' else 'outer-continue',mapped)
                                    return lexical_route(context,'break' if kind=='BreakStatement' else 'continue',mapped)
                                expr=item.get('expression') if kind=='ExpressionStatement' else item.get('argument');assignment=None;assignment_alias=None
                                if isinstance(expr,dict) and expr.get('type') in ('AssignmentExpression','UpdateExpression'):
                                    assignment=(expr.get('left') if expr['type']=='AssignmentExpression' else expr.get('argument'))['name'];assignment_alias=(context or {}).get('aliases',{}).get(assignment);assignment_cell=None
                                    if assignment_alias is None and (assignment not in loop_names or info.get('dynamic')):
                                        assignment_cell=assignment if assignment in loop_names else lexical_alias.get(assignment,assignment);binding=mapped.get(assignment_cell)
                                        if binding is None or binding[1] not in ('cell:dynamic','cell:tdz-let') or assignment_cell not in loop_names and assignment_cell not in lexical_alias.values() and not body_mutable.get(assignment_cell,False): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical assignment binding')
                                    if expr['type']=='UpdateExpression' and (assignment_alias is not None or assignment_cell is not None):
                                        old=lexical_dynamic({'type':'Identifier','name':assignment},mapped,ops,context);length,zero,slot,caught=(ident() for _ in range(4));ops.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);guarded=[];_,value=dynamic_update(old,expr['operator'],guarded);guarded.append({'op':'arrayStore','array':slot,'index':zero,'value':value});ops.append({'op':'jsTry','body':guarded,'catchId':caught,'catch':lexical_route(context,'throw',dict(mapped),caught),'finally':[]});value=ident();ops.append({'op':'arrayLoad','id':value,'array':slot,'index':zero});mapped=dict(mapped)
                                        if assignment_alias is not None: async_generator_store(assignment_alias,value,mapped,ops)
                                        else: async_generator_store(assignment_cell,value,mapped,ops)
                                        ops.extend(lexical_steps(items[1:],mapped,context));return ops
                                    if expr['type']=='UpdateExpression':
                                        old=numeric({'type':'Identifier','name':assignment},mapped,ops);one=numeric({'type':'Literal','value':1},mapped,ops);value=ident();ops.append({'op':'f64Add' if expr['operator']=='++' else 'f64Sub','id':value,'left':old,'right':one});zero=ident();ops.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':mapped[assignment][0],'index':zero,'value':value}]);ops.extend(lexical_steps(items[1:],mapped,context));return ops
                                    expr=expr['right']
                                    if expr.get('type') not in ('AwaitExpression','YieldExpression'):
                                        if assignment_alias is not None or assignment_cell is not None:
                                            value=lexical_dynamic(expr,mapped,ops,context);mapped=dict(mapped)
                                            if assignment_alias is not None: async_generator_store(assignment_alias,value,mapped,ops)
                                            else: async_generator_store(assignment_cell,value,mapped,ops)
                                            ops.extend(lexical_steps(items[1:],mapped,context));return ops
                                        value=numeric(expr,mapped,ops);zero=ident();ops.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':mapped[assignment][0],'index':zero,'value':value}]);ops.extend(lexical_steps(items[1:],mapped,context));return ops
                                if isinstance(expr,dict) and expr.get('type') in ('YieldExpression','AwaitExpression'):
                                    is_yield=expr['type']=='YieldExpression';argument=expr.get('argument');post_await=None;await_key=None
                                    if is_yield and isinstance(argument,dict) and argument.get('type')=='BinaryExpression':
                                        left,right=argument.get('left'),argument.get('right');await_part=left if isinstance(left,dict) and left.get('_lexicalAwaitOperand') else right if isinstance(right,dict) and right.get('_lexicalAwaitOperand') else None
                                        if await_part is not None:
                                            await_key='@async-lexical-awaited:'+ident();post_await=copy.deepcopy(argument);post_await['left' if await_part is left else 'right']={'type':'Identifier','name':await_key};argument=await_part
                                    nested_await=is_yield and isinstance(argument,dict) and argument.get('type')=='AwaitExpression'
                                    if nested_await: argument=argument['argument']
                                    aliases={} if context is None else context.get('aliases',{})
                                    if argument is None: value=ident();ops.append({'op':'jsUndefined','id':value})
                                    elif argument.get('type')=='Identifier' and argument.get('name') in aliases: value=lexical_dynamic(argument,mapped,ops,context)
                                    elif is_yield and id(argument) in async_forawait_closures:
                                        closure_aliases=dict(lexical_alias);closure_aliases.update(aliases);mutable_keys=set(loop_names)|set(closure_aliases);old_mutable={key:mutable.get(key) for key in mutable_keys}
                                        for key in loop_names: mutable[key]=info['kind']=='let'
                                        for key,source in closure_aliases.items():
                                            if key not in loop_names or key in aliases: mutable[key]=mapped[source][1]=='cell:dynamic'
                                        closure_scope=dict(mapped)
                                        for key,source in closure_aliases.items():
                                            if key in loop_names and key not in aliases: continue
                                            search=[argument];referenced=False
                                            while search:
                                                part=search.pop()
                                                if isinstance(part,list): search.extend(part);continue
                                                if not isinstance(part,dict): continue
                                                if part.get('type')=='Identifier' and part.get('name')==key: referenced=True;break
                                                search.extend(part.values())
                                            if referenced and mapped[source][1]=='dynamic': fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical closure alias')
                                            closure_scope[key]=mapped[source]
                                        search=[argument]
                                        while search:
                                            part=search.pop()
                                            if isinstance(part,list): search.extend(part);continue
                                            if not isinstance(part,dict): continue
                                            if part.get('type')=='Identifier':
                                                key=part.get('name');binding=closure_scope.get(key)
                                                if binding is not None and binding[1]=='dynamic' and mutable.get(key,False): fail('UNSUPPORTED_FEATURE','JavaScript async generator lexical mutable closure')
                                            search.extend(part.values())
                                        try: value,value_kind=expression(argument,ops,closure_scope,depth+1)
                                        finally:
                                            for key in mutable_keys:
                                                if old_mutable[key] is None: mutable.pop(key,None)
                                                else: mutable[key]=old_mutable[key]
                                        value=dynamic_value(value,value_kind,ops)
                                    elif not aliases and lexical_numeric_syntax(argument): raw=numeric(argument,mapped,ops);value=dynamic_value(raw,'f64',ops)
                                    else: value=lexical_dynamic(argument,mapped,ops,context)
                                    callback,resumed,status=(ident() for _ in range(3));extras=() if context is None else context['extras'];params,inner=lexical_params(extras);params=[{'id':resumed,'type':{'kind':'dynamic'}},{'id':status,'type':{'kind':'i32' if is_yield else 'bool'}}]+params
                                    if kind in ('ReturnStatement','ThrowStatement'): success=lexical_route(context,'return' if kind=='ReturnStatement' else 'throw',inner,resumed)
                                    else:
                                        success=[]
                                        if assignment is not None and assignment_alias is not None: async_generator_store(assignment_alias,resumed,inner,success)
                                        elif assignment is not None and assignment_cell is not None: async_generator_store(assignment_cell,resumed,inner,success)
                                        elif assignment is not None:
                                            converted,zero=(ident() for _ in range(2));success.extend([{'op':'jsNumberToF64','id':converted,'value':resumed},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':inner[assignment][0],'index':zero,'value':converted}])
                                        success.extend(lexical_steps(items[1:],dict(inner),context))
                                    if is_yield:
                                        one,two,is_return,is_throw=(ident() for _ in range(4));callback_body=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':status,'right':one},{'op':'eq','id':is_throw,'left':status,'right':two},{'op':'if','condition':is_return,'then':lexical_route(context,'return',inner,resumed),'else':[{'op':'if','condition':is_throw,'then':lexical_route(context,'throw',inner,resumed),'else':success}]}];op='jsAsyncGeneratorYieldStar' if expr.get('delegate') else 'jsAsyncGeneratorYield'
                                    else: callback_body=[{'op':'if','condition':status,'then':lexical_route(context,'throw',inner,resumed),'else':success}];op='jsAsyncGeneratorAwait'
                                    definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body})
                                    if nested_await:
                                        await_callback,await_value,await_rejected=(ident() for _ in range(3));await_params,await_scope=lexical_params(extras);await_params=[{'id':await_value,'type':{'kind':'dynamic'}},{'id':await_rejected,'type':{'kind':'bool'}}]+await_params;await_success=[];yield_value=await_value
                                        if post_await is not None:
                                            await_scope[await_key]=(await_value,'dynamic');yield_value=lexical_dynamic(post_await,await_scope,await_success,context)
                                        await_success.append({'op':op,'value':yield_value,'callee':callback,'captures':lexical_args(await_scope,extras)});await_body=[{'op':'if','condition':await_rejected,'then':lexical_route(context,'throw',await_scope,await_value),'else':await_success}];definitions.append({'op':'function','id':await_callback,'params':await_params,'returns':{'kind':'dynamic'},'body':await_body});ops.append({'op':'jsAsyncGeneratorAwait','value':value,'callee':await_callback,'captures':lexical_args(mapped,extras)})
                                    else: ops.append({'op':op,'value':value,'callee':callback,'captures':lexical_args(mapped,extras)})
                                    return ops
                                if kind in ('ReturnStatement','ThrowStatement'):
                                    aliases={} if context is None else context.get('aliases',{})
                                    if expr is None: value=ident();ops.append({'op':'jsUndefined','id':value})
                                    elif expr.get('type')=='Identifier' and expr.get('name') in aliases: value=lexical_dynamic(expr,mapped,ops,context)
                                    elif not aliases and lexical_numeric_syntax(expr): value=dynamic_value(numeric(expr,mapped,ops),'f64',ops)
                                    else: value=lexical_dynamic(expr,mapped,ops,context)
                                    ops.extend(lexical_route(context,'return' if kind=='ReturnStatement' else 'throw',mapped,value));return ops
                                aliases={} if context is None else context.get('aliases',{})
                                if expr is not None:
                                    if not aliases and lexical_numeric_syntax(expr): numeric(expr,mapped,ops)
                                    else: lexical_dynamic(expr,mapped,ops,context)
                                ops.extend(lexical_steps(items[1:],mapped,context));return ops
                            check_params,check_scope=lexical_params();check_body=[];test=truthy(lexical_dynamic(loop['test'],check_scope,check_body,None),'dynamic',check_body) if info.get('dynamic') and loop.get('test') is not None else condition(loop.get('test'),check_scope,check_body);body=loop['body'];steps=body.get('body',[]) if body.get('type')=='BlockStatement' else [body];yes=lexical_steps(steps,dict(check_scope));no=exit_loop(dict(check_scope));check_body.append({'op':'if','condition':test,'then':yes,'else':no});definitions.append({'op':'function','id':lexical_check_id,'params':check_params,'returns':{'kind':'dynamic'},'body':check_body})
                            if suspended_bindings:
                                declarations=loop['init']['declarations']
                                def initialize_store(key,value,mapped,ops):
                                    if info.get('initializerClosure'):
                                        zero,one,ready,boxed=(ident() for _ in range(4));ops.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayStore','array':mapped[key][0],'index':zero,'value':value},{'op':'const','id':ready,'type':{'kind':'bool'},'value':True},{'op':'dynamicBox','id':boxed,'value':ready},{'op':'arrayStore','array':mapped[key][0],'index':one,'value':boxed}])
                                    else: async_generator_store(key,value,mapped,ops)
                                def initialize(index,mapped):
                                    if index==len(declarations):
                                        ops=[]
                                        if info.get('initializerClosure') and info['kind']=='let':
                                            for binding in loop_names: clone_tdz_cell(mapped,binding,ops)
                                        ops.append({'op':'jsAsyncGeneratorContinue','callee':lexical_check_id,'args':lexical_args(mapped)});return ops
                                    declaration=declarations[index];key=declaration['id']['name'];initializer=declaration['init'];pending=[initializer];uninitialized=set(loop_names[index:]);tdz=False
                                    while pending:
                                        part=pending.pop()
                                        if isinstance(part,list): pending.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('_lexicalInitializerClosure') or part.get('_lexicalInitializerClass'): continue
                                        if part.get('type')=='Identifier' and part.get('name') in uninitialized: tdz=True;break
                                        if part.get('type')=='MemberExpression' and not part.get('computed'): pending.append(part.get('object'));continue
                                        if part.get('type')=='Property' and not part.get('computed') and not part.get('shorthand'): pending.append(part.get('value'));continue
                                        pending.extend(part.values())
                                    candidate,post,post_key=suspension(initializer)
                                    if tdz and not (candidate is not None and initializer.get('_lexicalRecursiveSuspension')):
                                        if initializer.get('type')=='Identifier' or initializer.get('type') in ('AwaitExpression','YieldExpression') and initializer.get('argument',{}).get('type')=='Identifier': return lexical_tdz(mapped)
                                        fail('UNSUPPORTED_FEATURE','JavaScript lexical initializer TDZ evaluation order')
                                    if candidate is not None and initializer.get('_lexicalRecursiveSuspension'):
                                        def finish(result,inner):
                                            success=[];initialize_store(key,result,inner,success);success.extend(initialize(index+1,inner));return success
                                        return suspended_expression(initializer,mapped,finish,uninitialized)
                                    ops=[];is_suspended=candidate is not None;argument=candidate['argument'] if is_suspended else initializer;value=lexical_dynamic(argument,mapped,ops,None)
                                    if not is_suspended:
                                        initialize_store(key,value,mapped,ops);ops.extend(initialize(index+1,mapped));return ops
                                    is_yield=candidate['type']=='YieldExpression';callback,resumed,status=(ident() for _ in range(3));params,inner=lexical_params();params=[{'id':resumed,'type':{'kind':'dynamic'}},{'id':status,'type':{'kind':'i32' if is_yield else 'bool'}}]+params;success=[];result=resumed
                                    if post is not None: inner[post_key]=(resumed,'dynamic');result=lexical_dynamic(post,inner,success,None)
                                    initialize_store(key,result,inner,success);success.extend(initialize(index+1,inner))
                                    if is_yield:
                                        one,two,is_return,is_throw=(ident() for _ in range(4));callback_body=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':status,'right':one},{'op':'eq','id':is_throw,'left':status,'right':two},{'op':'if','condition':is_return,'then':abrupt(inner,'return',resumed),'else':[{'op':'if','condition':is_throw,'then':abrupt(inner,'throw',resumed),'else':success}]}];op='jsAsyncGeneratorYieldStar' if candidate.get('delegate') else 'jsAsyncGeneratorYield'
                                    else: callback_body=[{'op':'if','condition':status,'then':abrupt(inner,'throw',resumed),'else':success}];op='jsAsyncGeneratorAwait'
                                    definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});ops.append({'op':op,'value':value,'callee':callback,'captures':lexical_args(mapped)});return ops
                                region.extend(initialize(0,lexical_scope))
                            else: region.append({'op':'jsAsyncGeneratorContinue','callee':lexical_check_id,'args':lexical_args(lexical_scope)})
                            return region
                        def body_try(item,tail,scope,bridge=None,outer_lexical=None):
                            if len(body_names)+3>64: fail('RESOURCE_LIMIT','JavaScript async generator for-await try captures')
                            outer_lexical={} if outer_lexical is None else dict(outer_lexical)
                            own_labels=tuple(statement.get('_generatorLabels',[]));ancestor_labels=tuple(sorted(outer_bridge.get('_labels',{}))) if outer_bridge is not None else ();all_labels=tuple(dict.fromkeys(own_labels+ancestor_labels))
                            if len(all_labels)>16: fail('RESOURCE_LIMIT','JavaScript async generator labelled target count')
                            pending_labels={(label,kind):5+index*2+(1 if kind=='continue' else 0) for index,label in enumerate(all_labels) for kind in ('break','continue')}
                            try_items=item['block']['body'];handler=item.get('handler');catch_items=handler['body']['body'] if handler else [];catch_name=handler['param']['name'] if handler and handler.get('param') else None;finalizer=item.get('finalizer');final_items=finalizer['body'] if finalizer else [];try_expansion=[0];catch_key='@async-for-await-catch:'+ident()
                            inherited=sorted((key,binding[1]) for key,binding in scope.items() if key not in body_names)
                            if len(body_names)+len(inherited)+3>64: fail('RESOURCE_LIMIT','JavaScript async generator nested try captures')
                            def try_params():
                                params,mapped=body_params()
                                for key,kind in inherited:
                                    value=ident();params.append({'id':value,'type':descriptor(kind)});mapped[key]=(value,kind)
                                value=ident();params.append({'id':value,'type':descriptor('cell:dynamic')});mapped[catch_key]=(value,'cell:dynamic');return params,mapped
                            def try_args(sc): return body_args(sc)+[sc[key][0] for key,_ in inherited]+[sc[catch_key][0]]
                            def propagate(sc,kind,value=None):
                                if bridge is not None:
                                    args=[sc[key][0] for key in bridge['names']]
                                    if kind in ('return','throw'): args.append(value)
                                    return [{'op':'jsAsyncGeneratorContinue','callee':bridge[kind],'args':args}]
                                if kind=='normal': return body_sequence(tail,sc)
                                if kind=='break': return close_async(sc,'break')
                                if kind=='continue': return [{'op':'jsAsyncGeneratorContinue','callee':check_id,'args':next_args(sc)}]
                                return close_async(sc,kind,value)
                            def propagate_label(sc,label,kind):
                                if bridge is not None:
                                    labels=bridge.get('_labels',{})
                                    if label not in labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator protected outer label')
                                    return [{'op':'jsAsyncGeneratorContinue','callee':labels[label][kind],'args':[sc[key][0] for key in bridge['names']]}]
                                if label in own_labels: return close_async(sc,'break') if kind=='break' else [{'op':'jsAsyncGeneratorContinue','callee':check_id,'args':next_args(sc)}]
                                return close_async(sc,'outer-'+kind,label=label)
                            def try_scope(sc,catch_phase):
                                local=dict(sc);local_mutable=dict(body_mutable)
                                for lexical_name,lexical_key in outer_lexical.items(): local[lexical_name]=sc[lexical_key];local_mutable[lexical_name]=True
                                if catch_phase and catch_name is not None: local[catch_name]=sc[catch_key];local_mutable[catch_name]=True
                                return local,local_mutable
                            def try_value(expr,sc,region,catch_phase,on_throw,condition=False):
                                if expr is None: value=ident();region.append({'op':'jsUndefined','id':value});return value
                                if expr.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(expr))
                                length,zero,slot,caught=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);evaluated=[];local,_=try_scope(sc,catch_phase)
                                if condition: value=async_generator_condition(expr,local,evaluated);value=dynamic_value(value,'bool',evaluated)
                                else: value,kind=expression(expr,evaluated,local,depth+1);value=dynamic_value(value,kind,evaluated)
                                evaluated.append({'op':'arrayStore','array':slot,'index':zero,'value':value});region.append({'op':'jsTry','body':evaluated,'catchId':caught,'catch':on_throw(caught),'finally':[]});value=ident();region.append({'op':'arrayLoad','id':value,'array':slot,'index':zero});return value
                            def try_store(target,value,sc,region,catch_phase):
                                key=catch_key if catch_phase and catch_name is not None and target==catch_name else outer_lexical.get(target,target);binding=sc.get(key)
                                if binding is None or binding[1]!='cell:dynamic' or key!=catch_key and key not in outer_lexical.values() and not body_mutable.get(key,False): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await try assignment')
                                async_generator_store(key,value,sc,region)
                            def try_assign(expr,sc,region,catch_phase,on_throw):
                                local,local_mutable=try_scope(sc,catch_phase);target=expr.get('left') if expr['type']=='AssignmentExpression' else expr.get('argument');binding=local.get(target.get('name')) if isinstance(target,dict) else None
                                if binding is None or binding[1]!='cell:dynamic': fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await try assignment')
                                evaluated=[];async_generator_assign(expr,local,local_mutable,evaluated);caught=ident();region.append({'op':'jsTry','body':evaluated,'catchId':caught,'catch':on_throw(caught),'finally':[]})
                            def finish_final(sc,code,saved):
                                region=[];normal=propagate(sc,'normal')
                                for (label,kind),number in reversed(tuple(pending_labels.items())):
                                    constant,match=(ident() for _ in range(2));region.extend([{'op':'const','id':constant,'type':{'kind':'i32'},'value':str(number)},{'op':'eq','id':match,'left':code,'right':constant}]);normal=[{'op':'if','condition':match,'then':propagate_label(sc,label,kind),'else':normal}]
                                one,two,three,four,is_return,is_throw,is_break,is_continue=(ident() for _ in range(8));region.extend([{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':three,'type':{'kind':'i32'},'value':'3'},{'op':'const','id':four,'type':{'kind':'i32'},'value':'4'},{'op':'eq','id':is_return,'left':code,'right':one},{'op':'eq','id':is_throw,'left':code,'right':two},{'op':'eq','id':is_break,'left':code,'right':three},{'op':'eq','id':is_continue,'left':code,'right':four},{'op':'if','condition':is_return,'then':propagate(sc,'return',saved),'else':[{'op':'if','condition':is_throw,'then':propagate(sc,'throw',saved),'else':[{'op':'if','condition':is_break,'then':propagate(sc,'break'),'else':[{'op':'if','condition':is_continue,'then':propagate(sc,'continue'),'else':normal}]}]}]}]);return region
                            def nested_bridge(nested,remaining,sc,phase,catch_phase=False,loop_context=None,code=None,saved=None):
                                nested_scope=dict(sc);code_key='@async-for-await-pending-code:'+ident();value_key='@async-for-await-pending-value:'+ident()
                                if phase=='finally': nested_scope[code_key]=(code,'i32');nested_scope[value_key]=(saved,'dynamic')
                                bridge_entries=sorted(nested_scope.items())
                                if len(bridge_entries)>62: fail('RESOURCE_LIMIT','JavaScript async generator nested try bridge')
                                bridge_names=[key for key,_ in bridge_entries];callbacks={}
                                for completion in ('normal','return','throw','break','continue'):
                                    function=ident();params=[];mapped={}
                                    for key,(_,kind) in bridge_entries:
                                        param=ident();params.append({'id':param,'type':descriptor(kind)});mapped[key]=(param,kind)
                                    value=None
                                    if completion in ('return','throw'): value=ident();params.append({'id':value,'type':{'kind':'dynamic'}})
                                    if completion=='normal': body=final_steps(remaining,mapped,mapped[code_key][0],mapped[value_key][0],loop_context) if phase=='finally' else try_steps(remaining,mapped,catch_phase,loop_context)
                                    elif phase=='finally':
                                        if completion in ('break','continue') and loop_context is not None: body=inner_loop_transfer(mapped,loop_context,completion=='continue',mapped[code_key][0],mapped[value_key][0])
                                        else: body=propagate(mapped,completion,value)
                                    elif completion=='throw': body=dispatch_throw(mapped,value,catch_phase)
                                    elif completion in ('break','continue') and loop_context is not None: body=inner_loop_transfer(mapped,loop_context,completion=='continue')
                                    else: body=begin_final(mapped,{'return':1,'break':3,'continue':4}[completion],value,[])
                                    definitions.append({'op':'function','id':function,'params':params,'returns':{'kind':'dynamic'},'body':body});callbacks[completion]=function
                                label_targets={}
                                for label in all_labels:
                                    targets={}
                                    for completion in ('break','continue'):
                                        function=ident();params=[];mapped={}
                                        for key,(_,kind) in bridge_entries:
                                            param=ident();params.append({'id':param,'type':descriptor(kind)});mapped[key]=(param,kind)
                                        body=propagate_label(mapped,label,completion) if phase=='finally' else begin_final(mapped,pending_labels[(label,completion)],None,[])
                                        definitions.append({'op':'function','id':function,'params':params,'returns':{'kind':'dynamic'},'body':body});targets[completion]=function
                                    label_targets[label]=targets
                                callbacks['names']=bridge_names;callbacks['_forAwaitDepth']=nesting;callbacks['_labels']=label_targets;lexical=dict(outer_lexical)
                                if catch_phase and catch_name is not None: lexical[catch_name]=catch_key
                                if nested.get('type')=='ForOfStatement':
                                    return lower_async_for_await(nested,[],nested_scope,dict(body_mutable),callbacks,lexical)
                                if nested.get('type')=='ForStatement' and nested.get('_asyncForAwaitLexical') is not None:
                                    return body_lexical_for(nested,[],nested_scope,callbacks,lexical)
                                return body_try(nested,[],nested_scope,callbacks,lexical)
                            def inner_loop_transfer(sc,context,again,code=None,saved=None):
                                args=try_args(sc)
                                if context['phase']=='finally': args.extend([code,saved])
                                return [{'op':'jsAsyncGeneratorContinue','callee':context['update'] if again else context['exit'],'args':args}]
                            def protected_loop(current,remaining,sc,phase,catch_phase=False,outer_loop=None,code=None,saved=None):
                                region=[];init=current.get('init') if current['type']=='ForStatement' else None;update=current.get('update') if current['type']=='ForStatement' else None
                                on_throw=lambda value:propagate(sc,'throw',value) if phase=='finally' else dispatch_throw(sc,value,catch_phase)
                                if init is not None: try_assign(init,sc,region,catch_phase,on_throw)
                                check_id,update_id,exit_id=(ident() for _ in range(3))
                                def loop_params():
                                    params,mapped=try_params();status=value=None
                                    if phase=='finally':
                                        status,value=(ident() for _ in range(2));params.extend([{'id':status,'type':{'kind':'i32'}},{'id':value,'type':{'kind':'dynamic'}}])
                                    return params,mapped,status,value
                                exit_params,exit_scope,exit_code,exit_value=loop_params();exit_body=final_steps(remaining,exit_scope,exit_code,exit_value,outer_loop) if phase=='finally' else try_steps(remaining,exit_scope,catch_phase,outer_loop);definitions.append({'op':'function','id':exit_id,'params':exit_params,'returns':{'kind':'dynamic'},'body':exit_body})
                                update_params,update_scope,update_code,update_value=loop_params();update_body=[];update_throw=lambda value:propagate(update_scope,'throw',value) if phase=='finally' else dispatch_throw(update_scope,value,catch_phase)
                                if update is not None: try_assign(update,update_scope,update_body,catch_phase,update_throw)
                                update_args=try_args(update_scope)
                                if phase=='finally': update_args.extend([update_code,update_value])
                                update_body.append({'op':'jsAsyncGeneratorContinue','callee':check_id,'args':update_args});definitions.append({'op':'function','id':update_id,'params':update_params,'returns':{'kind':'dynamic'},'body':update_body})
                                check_params,check_scope,check_code,check_value=loop_params();check_body=[];check_throw=lambda value:propagate(check_scope,'throw',value) if phase=='finally' else dispatch_throw(check_scope,value,catch_phase);test=try_value(current.get('test') or {'type':'Literal','value':True},check_scope,check_body,catch_phase,check_throw,True);condition=truthy(test,'dynamic',check_body);context={'check':check_id,'update':update_id,'exit':exit_id,'phase':phase};body=current['body'];body_items=body.get('body',[]) if body.get('type')=='BlockStatement' else [body];yes=final_steps(body_items,dict(check_scope),check_code,check_value,context) if phase=='finally' else try_steps(body_items,dict(check_scope),catch_phase,context);no=inner_loop_transfer(dict(check_scope),context,False,check_code,check_value);check_body.append({'op':'if','condition':condition,'then':yes,'else':no});definitions.append({'op':'function','id':check_id,'params':check_params,'returns':{'kind':'dynamic'},'body':check_body});args=try_args(sc)
                                if phase=='finally': args.extend([code,saved])
                                region.append({'op':'jsAsyncGeneratorContinue','callee':check_id,'args':args});return region
                            def final_steps(items,sc,code,saved,loop_context=None):
                                try_expansion[0]+=1
                                if try_expansion[0]>256: fail('RESOURCE_LIMIT','JavaScript async generator for-await try expansion')
                                if not items: return inner_loop_transfer(sc,loop_context,True,code,saved) if loop_context is not None else finish_final(sc,code,saved)
                                current=items[0];kind=current['type'];expr=current.get('expression') if kind=='ExpressionStatement' else current.get('argument');region=[];on_throw=lambda value:propagate(sc,'throw',value)
                                if kind in ('BreakStatement','ContinueStatement'):
                                    label=current.get('label')
                                    if label is not None:
                                        label_name=label.get('name');target='break' if kind=='BreakStatement' else 'continue'
                                        if (label_name,target) not in pending_labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator protected outer label')
                                        return propagate_label(sc,label_name,target)
                                    if loop_context is not None and current.get('label') is None: return inner_loop_transfer(sc,loop_context,kind=='ContinueStatement',code,saved)
                                    return propagate(sc,'break') if kind=='BreakStatement' else propagate(sc,'continue')
                                if kind=='ForStatement' and current.get('_asyncForAwaitLexical') is not None: return nested_bridge(current,items[1:],sc,'finally',False,loop_context,code,saved)
                                if kind in ('WhileStatement','ForStatement'): return protected_loop(current,items[1:],sc,'finally',False,loop_context,code,saved)
                                if kind=='LabeledStatement':
                                    current=current['body']
                                    while current.get('type')=='LabeledStatement': current=current['body']
                                    if current.get('type')!='ForOfStatement' or not current.get('await'): fail('UNSUPPORTED_FEATURE','JavaScript async generator protected label')
                                    return nested_bridge(current,items[1:],sc,'finally',False,loop_context,code,saved)
                                if kind in ('TryStatement','ForOfStatement'): return nested_bridge(current,items[1:],sc,'finally',False,loop_context,code,saved)
                                if kind=='IfStatement':
                                    value=try_value(current['test'],sc,region,False,on_throw,True);condition=truthy(value,'dynamic',region);arm=lambda v: [] if v is None else v.get('body',[]) if v.get('type')=='BlockStatement' else [v];yes=final_steps(arm(current['consequent'])+items[1:],dict(sc),code,saved,loop_context);no=final_steps(arm(current.get('alternate'))+items[1:],dict(sc),code,saved,loop_context);region.append({'op':'if','condition':condition,'then':yes,'else':no});return region
                                assignment=None
                                if isinstance(expr,dict) and expr.get('type')=='AssignmentExpression' and isinstance(expr.get('right'),dict) and expr['right'].get('type') in ('YieldExpression','AwaitExpression'): assignment=expr['left']['name'];expr=expr['right']
                                elif isinstance(expr,dict) and expr.get('type') in ('AssignmentExpression','UpdateExpression'):
                                    try_assign(expr,sc,region,False,on_throw);region.extend(final_steps(items[1:],sc,code,saved,loop_context));return region
                                if isinstance(expr,dict) and expr.get('type') in ('YieldExpression','AwaitExpression'):
                                    is_yield=expr['type']=='YieldExpression';value=try_value(expr.get('argument'),sc,region,False,on_throw);callback,resumed,status=(ident() for _ in range(3));params,inner=try_params();stored_code,stored_value=(ident() for _ in range(2));params=[{'id':resumed,'type':{'kind':'dynamic'}},{'id':status,'type':{'kind':'i32' if is_yield else 'bool'}}]+params+[{'id':stored_code,'type':{'kind':'i32'}},{'id':stored_value,'type':{'kind':'dynamic'}}]
                                    if kind in ('ReturnStatement','ThrowStatement'): success=propagate(inner,'return' if kind=='ReturnStatement' else 'throw',resumed)
                                    else:
                                        success=[]
                                        if assignment is not None: try_store(assignment,resumed,inner,success,False)
                                        success.extend(final_steps(items[1:],inner,stored_code,stored_value,loop_context))
                                    if is_yield:
                                        one,two,is_return,is_throw=(ident() for _ in range(4));callback_body=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':status,'right':one},{'op':'eq','id':is_throw,'left':status,'right':two},{'op':'if','condition':is_return,'then':propagate(inner,'return',resumed),'else':[{'op':'if','condition':is_throw,'then':propagate(inner,'throw',resumed),'else':success}]}];op='jsAsyncGeneratorYieldStar' if expr.get('delegate') else 'jsAsyncGeneratorYield'
                                    else: callback_body=[{'op':'if','condition':status,'then':propagate(inner,'throw',resumed),'else':success}];op='jsAsyncGeneratorAwait'
                                    definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});region.append({'op':op,'value':value,'callee':callback,'captures':try_args(sc)+[code,saved]});return region
                                value=try_value(expr,sc,region,False,on_throw)
                                if kind in ('ReturnStatement','ThrowStatement'): region.extend(propagate(sc,'return' if kind=='ReturnStatement' else 'throw',value));return region
                                region.extend(final_steps(items[1:],sc,code,saved,loop_context));return region
                            def begin_final(sc,status,value,region):
                                code=ident();region.append({'op':'const','id':code,'type':{'kind':'i32'},'value':str(status)})
                                if value is None: value=ident();region.append({'op':'jsUndefined','id':value})
                                region.extend(final_steps(final_items,sc,code,value));return region
                            def try_steps(items,sc,catch_phase=False,loop_context=None):
                                try_expansion[0]+=1
                                if try_expansion[0]>256: fail('RESOURCE_LIMIT','JavaScript async generator for-await try expansion')
                                if not items: return inner_loop_transfer(sc,loop_context,True) if loop_context is not None else begin_final(sc,0,None,[])
                                current=items[0];kind=current['type'];expr=current.get('expression') if kind=='ExpressionStatement' else current.get('argument');region=[];on_throw=lambda value:dispatch_throw(sc,value,catch_phase)
                                if kind in ('BreakStatement','ContinueStatement'):
                                    label=current.get('label')
                                    if label is not None:
                                        label_name=label.get('name');target='break' if kind=='BreakStatement' else 'continue'
                                        if (label_name,target) not in pending_labels: fail('UNSUPPORTED_FEATURE','JavaScript async generator protected outer label')
                                        return begin_final(sc,pending_labels[(label_name,target)],None,region)
                                    if loop_context is not None and current.get('label') is None: return inner_loop_transfer(sc,loop_context,kind=='ContinueStatement')
                                    return begin_final(sc,3 if kind=='BreakStatement' else 4,None,region)
                                if kind=='ForStatement' and current.get('_asyncForAwaitLexical') is not None: return nested_bridge(current,items[1:],sc,'try',catch_phase,loop_context)
                                if kind in ('WhileStatement','ForStatement'): return protected_loop(current,items[1:],sc,'try',catch_phase,loop_context)
                                if kind=='LabeledStatement':
                                    current=current['body']
                                    while current.get('type')=='LabeledStatement': current=current['body']
                                    if current.get('type')!='ForOfStatement' or not current.get('await'): fail('UNSUPPORTED_FEATURE','JavaScript async generator protected label')
                                    return nested_bridge(current,items[1:],sc,'try',catch_phase,loop_context)
                                if kind in ('TryStatement','ForOfStatement'): return nested_bridge(current,items[1:],sc,'try',catch_phase,loop_context)
                                if kind=='IfStatement':
                                    value=try_value(current['test'],sc,region,catch_phase,on_throw,True);condition=truthy(value,'dynamic',region);arm=lambda v: [] if v is None else v.get('body',[]) if v.get('type')=='BlockStatement' else [v];yes=try_steps(arm(current['consequent'])+items[1:],dict(sc),catch_phase,loop_context);no=try_steps(arm(current.get('alternate'))+items[1:],dict(sc),catch_phase,loop_context);region.append({'op':'if','condition':condition,'then':yes,'else':no});return region
                                assignment=None
                                if isinstance(expr,dict) and expr.get('type')=='AssignmentExpression' and isinstance(expr.get('right'),dict) and expr['right'].get('type') in ('YieldExpression','AwaitExpression'): assignment=expr['left']['name'];expr=expr['right']
                                elif isinstance(expr,dict) and expr.get('type') in ('AssignmentExpression','UpdateExpression'):
                                    try_assign(expr,sc,region,catch_phase,on_throw);region.extend(try_steps(items[1:],sc,catch_phase,loop_context));return region
                                if isinstance(expr,dict) and expr.get('type') in ('YieldExpression','AwaitExpression'):
                                    is_yield=expr['type']=='YieldExpression';value=try_value(expr.get('argument'),sc,region,catch_phase,on_throw);callback,resumed,status=(ident() for _ in range(3));params,inner=try_params();params=[{'id':resumed,'type':{'kind':'dynamic'}},{'id':status,'type':{'kind':'i32' if is_yield else 'bool'}}]+params
                                    if kind=='ReturnStatement': success=begin_final(inner,1,resumed,[])
                                    elif kind=='ThrowStatement': success=dispatch_throw(inner,resumed,catch_phase)
                                    else:
                                        success=[]
                                        if assignment is not None: try_store(assignment,resumed,inner,success,catch_phase)
                                        success.extend(try_steps(items[1:],inner,catch_phase,loop_context))
                                    failure=dispatch_throw(inner,resumed,catch_phase)
                                    if is_yield:
                                        one,two,is_return,is_throw=(ident() for _ in range(4));callback_body=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':status,'right':one},{'op':'eq','id':is_throw,'left':status,'right':two},{'op':'if','condition':is_return,'then':begin_final(inner,1,resumed,[]),'else':[{'op':'if','condition':is_throw,'then':failure,'else':success}]}];op='jsAsyncGeneratorYieldStar' if expr.get('delegate') else 'jsAsyncGeneratorYield'
                                    else: callback_body=[{'op':'if','condition':status,'then':failure,'else':success}];op='jsAsyncGeneratorAwait'
                                    definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body});region.append({'op':op,'value':value,'callee':callback,'captures':try_args(sc)});return region
                                value=try_value(expr,sc,region,catch_phase,on_throw)
                                if kind=='ReturnStatement': return begin_final(sc,1,value,region)
                                if kind=='ThrowStatement': region.extend(dispatch_throw(sc,value,catch_phase));return region
                                region.extend(try_steps(items[1:],sc,catch_phase,loop_context));return region
                            def dispatch_throw(sc,value,catch_phase):
                                if handler is None or catch_phase: return begin_final(sc,2,value,[])
                                zero=ident();return [{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':sc[catch_key][0],'index':zero,'value':value}]+try_steps(catch_items,dict(sc),True)
                            length,zero,cell,undefined=(ident() for _ in range(4));scope=dict(scope);scope[catch_key]=(cell,'cell:dynamic');return [{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'jsUndefined','id':undefined},{'op':'arrayStore','array':cell,'index':zero,'value':undefined}]+try_steps(try_items,scope)
                        def direct_loop_bridge(nested,remaining,sc):
                            callbacks={};labels={}
                            for completion in ('normal','return','throw'):
                                function=ident();params,mapped=body_params();value=None
                                if completion in ('return','throw'): value=ident();params.append({'id':value,'type':{'kind':'dynamic'}})
                                body=body_sequence(remaining,mapped) if completion=='normal' else close_async(mapped,completion,value);definitions.append({'op':'function','id':function,'params':params,'returns':{'kind':'dynamic'},'body':body});callbacks[completion]=function
                            own_labels=tuple(statement.get('_generatorLabels',[]));ancestor_labels=tuple(outer_bridge.get('_labels',{})) if outer_bridge is not None else ()
                            for label in tuple(dict.fromkeys(own_labels+ancestor_labels)):
                                targets={}
                                for completion in ('break','continue'):
                                    function=ident();params,mapped=body_params()
                                    if label in own_labels: body=close_async(mapped,'break') if completion=='break' else [{'op':'jsAsyncGeneratorContinue','callee':check_id,'args':next_args(mapped)}]
                                    else: body=close_async(mapped,'outer-'+completion,label=label)
                                    definitions.append({'op':'function','id':function,'params':params,'returns':{'kind':'dynamic'},'body':body});targets[completion]=function
                                labels[label]=targets
                            callbacks['names']=body_names;callbacks['_forAwaitDepth']=nesting;callbacks['_labels']=labels;return lower_async_for_await(nested,[],dict(sc),dict(body_mutable),callbacks,outer_lexical)
                        def body_sequence(items,sc):
                            body_expansion[0]+=1
                            if body_expansion[0]>256: fail('RESOURCE_LIMIT','JavaScript async generator for-await expansion')
                            if not items: return [{'op':'jsAsyncGeneratorContinue','callee':check_id,'args':next_args(sc)}]
                            item=items[0];kind=item.get('type');region=[];yielded,target=generator_yield_form(item);awaited,await_target=async_generator_await_form(item)
                            if kind=='ForStatement' and item.get('_asyncForAwaitLexical') is not None: return body_lexical_for(item,items[1:],sc)
                            if kind=='LabeledStatement':
                                nested=item['body']
                                while nested.get('type')=='LabeledStatement': nested=nested['body']
                                if nested.get('type')!='ForOfStatement' or not nested.get('await'): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await label')
                                return direct_loop_bridge(nested,items[1:],sc)
                            if kind=='ForOfStatement': return direct_loop_bridge(item,items[1:],sc)
                            if kind=='TryStatement': return body_try(item,items[1:],sc,outer_lexical=outer_lexical)
                            if kind=='IfStatement':
                                test=body_value(item['test'],sc,region,True);condition=truthy(test,'dynamic',region);arm=lambda v: [] if v is None else v.get('body',[]) if v.get('type')=='BlockStatement' else [v];yes=body_sequence(arm(item['consequent'])+items[1:],dict(sc));no=body_sequence(arm(item.get('alternate'))+items[1:],dict(sc));region.append({'op':'if','condition':condition,'then':yes,'else':no});return region
                            if kind in ('BreakStatement','ContinueStatement'):
                                label=item.get('label');label_name=label.get('name') if label else None
                                if label_name is not None and label_name not in statement.get('_generatorLabels',[]): return close_async(sc,'outer-break' if kind=='BreakStatement' else 'outer-continue',label=label_name)
                                return close_async(sc,'break') if kind=='BreakStatement' else [{'op':'jsAsyncGeneratorContinue','callee':check_id,'args':next_args(sc)}]
                            if yielded is not None or awaited is not None:
                                suspend=yielded if yielded is not None else awaited;target=target if yielded is not None else await_target
                                if target is not None:
                                    if target[0]!='assign': fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await declaration')
                                    target_name=target[1]['name'] if yielded is not None else target[1];target_key=outer_lexical.get(target_name,target_name);binding=sc.get(target_key)
                                    if binding is None or binding[1]!='cell:dynamic' or not body_mutable.get(target_name,False): fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await suspension assignment')
                                nested_await=yielded is not None and isinstance(suspend.get('argument'),dict) and suspend['argument'].get('type')=='AwaitExpression'
                                value=body_value(suspend['argument']['argument'] if nested_await else suspend.get('argument'),sc,region);callback,resumed,status=(ident() for _ in range(3));params,inner=body_params();params=[{'id':resumed,'type':{'kind':'dynamic'}},{'id':status,'type':{'kind':'i32' if yielded is not None else 'bool'}}]+params
                                if kind in ('ReturnStatement','ThrowStatement'): success=close_async(inner,'return' if kind=='ReturnStatement' else 'throw',resumed)
                                else:
                                    success=[]
                                    if target is not None: async_generator_store(target_key,resumed,inner,success)
                                    success.extend(body_sequence(items[1:],inner))
                                if yielded is not None:
                                    one,two,is_return,is_throw=(ident() for _ in range(4));callback_body=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':status,'right':one},{'op':'eq','id':is_throw,'left':status,'right':two},{'op':'if','condition':is_return,'then':close_async(inner,'return',resumed),'else':[{'op':'if','condition':is_throw,'then':close_async(inner,'throw',resumed),'else':success}]}];op='jsAsyncGeneratorYieldStar' if yielded.get('delegate') else 'jsAsyncGeneratorYield'
                                else: callback_body=[{'op':'if','condition':status,'then':close_async(inner,'throw',resumed),'else':success}];op='jsAsyncGeneratorAwait'
                                definitions.append({'op':'function','id':callback,'params':params,'returns':{'kind':'dynamic'},'body':callback_body})
                                if nested_await:
                                    await_callback,await_value,await_rejected=(ident() for _ in range(3));await_params,await_scope=body_params();await_params=[{'id':await_value,'type':{'kind':'dynamic'}},{'id':await_rejected,'type':{'kind':'bool'}}]+await_params;await_body=[{'op':'if','condition':await_rejected,'then':close_async(await_scope,'throw',await_value),'else':[{'op':op,'value':await_value,'callee':callback,'captures':body_args(await_scope)}]}];definitions.append({'op':'function','id':await_callback,'params':await_params,'returns':{'kind':'dynamic'},'body':await_body});region.append({'op':'jsAsyncGeneratorAwait','value':value,'callee':await_callback,'captures':body_args(sc)})
                                else: region.append({'op':op,'value':value,'callee':callback,'captures':body_args(sc)})
                                return region
                            if kind in ('ReturnStatement','ThrowStatement'):
                                value=body_value(item.get('argument'),sc,region);region.extend(close_async(sc,'return' if kind=='ReturnStatement' else 'throw',value));return region
                            if kind=='ExpressionStatement':
                                expr=item['expression']
                                if expr.get('type') in ('AssignmentExpression','UpdateExpression'):
                                    target=expr.get('left') if expr['type']=='AssignmentExpression' else expr.get('argument');local=aliased_scope(sc);binding=local.get(target.get('name'))
                                    if binding is None or binding[1]!='cell:dynamic': fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await assignment binding')
                                    guarded=[];async_generator_assign(expr,local,body_mutable,guarded);caught=ident();region.append({'op':'jsTry','body':guarded,'catchId':caught,'catch':close_async(sc,'throw',caught),'finally':[]})
                                else: body_value(expr,sc,region)
                                region.extend(body_sequence(items[1:],sc));return region
                            fail('UNSUPPORTED_FEATURE','JavaScript async generator for-await body')
                        body_scope=dict(next_scope);body_prefix=[]
                        if statement['left']['kind']=='let':
                            length,zero,cell=(ident() for _ in range(3));body_prefix.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}]);body_scope[name]=(cell,'cell:dynamic')
                        else: body_scope[name]=(value,'dynamic')
                        yes_body=body_prefix+body_sequence(body_items,body_scope);normal.append({'op':'if','condition':done,'then':[{'op':'jsAsyncGeneratorContinue','callee':exit_id,'args':next_args(next_scope)}],'else':yes_body});definitions.append({'op':'function','id':check_callback,'params':next_params,'returns':{'kind':'dynamic'},'body':[{'op':'if','condition':rejected,'then':rejected_body,'else':normal}]});check_body.append({'op':'jsAsyncGeneratorAwait','value':check_value,'callee':check_callback,'captures':next_args(check_scope)});definitions.append({'op':'function','id':check_id,'params':check_params,'returns':{'kind':'dynamic'},'body':check_body});region.append({'op':'jsAsyncGeneratorContinue','callee':check_id,'args':initial});return region
                    def lower_generator_sequence(sequence,active_scope,active_mutable,loop_context=None,nested_context=None):
                        generator_expansion[0]+=1
                        if generator_expansion[0]>256: fail('RESOURCE_LIMIT','JavaScript generator control expansion')
                        region=[]
                        for index,statement in enumerate(sequence):
                            kind=statement.get('type');candidate,target=generator_yield_form(statement)
                            if kind=='LabeledStatement':
                                labelled=statement
                                while labelled.get('type')=='LabeledStatement': labelled=labelled['body']
                                region.extend(lower_generator_sequence([labelled]+sequence[index+1:],active_scope,active_mutable,loop_context));return region
                            if kind=='TryStatement':
                                handler=statement.get('handler');finalizer=statement.get('finalizer');try_items=statement['block']['body'];catch_items=handler['body']['body'] if handler else [];final_items=finalizer['body'] if finalizer else [];catch_name=handler.get('param',{}).get('name') if handler and handler.get('param') else None
                                for phase,items in (('try',try_items),('catch',catch_items),('finally',final_items)):
                                    pending_items=[(item,frozenset()) for item in items]
                                    while pending_items:
                                        item,shadows=pending_items.pop()
                                        if item.get('type')=='IfStatement':
                                            for arm in (item.get('consequent'),item.get('alternate')):
                                                if arm is not None: pending_items.extend((child,shadows) for child in (arm.get('body',[]) if arm.get('type')=='BlockStatement' else [arm]))
                                            continue
                                        if item.get('type')=='TryStatement':
                                            pending_items.extend((child,shadows) for child in item['block'].get('body',[]));nested_handler=item.get('handler');nested_final=item.get('finalizer')
                                            if nested_handler is not None:
                                                param=nested_handler.get('param');catch_shadows=shadows|{param['name']} if isinstance(param,dict) and param.get('type')=='Identifier' else shadows
                                                pending_items.extend((child,catch_shadows) for child in nested_handler['body'].get('body',[]))
                                            if nested_final is not None: pending_items.extend((child,shadows) for child in nested_final.get('body',[]))
                                            continue
                                        if item.get('type')=='ForStatement' and item.get('_asyncForAwaitLexical') is not None: continue
                                        if item.get('type') in ('WhileStatement','ForStatement'):
                                            body=item.get('body',{});pending_items.extend((child,shadows) for child in (body.get('body',[]) if body.get('type')=='BlockStatement' else [body]))
                                            for control in (item.get('init'),item.get('update')):
                                                if control is not None: pending_items.append(({'type':'ExpressionStatement','expression':control},shadows))
                                            continue
                                        expr=item.get('expression',{}) if item.get('type')=='ExpressionStatement' else {}
                                        if expr.get('type')=='AssignmentExpression' and expr.get('left',{}).get('type')=='Identifier': name=expr['left']['name']
                                        elif expr.get('type')=='UpdateExpression' and expr.get('argument',{}).get('type')=='Identifier': name=expr['argument']['name']
                                        else: continue
                                        if name in shadows or phase=='catch' and name==catch_name: continue
                                        binding=active_scope.get(name)
                                        if binding is None or not active_mutable.get(name,False) or binding[1].startswith(('cell:tdz-','param:','class:')) or binding[1].startswith('cell:') and binding[1]!='cell:dynamic': fail('UNSUPPORTED_FEATURE','JavaScript generator try assignment binding')
                                        if not binding[1].startswith('cell:') and binding[1]!='dynamic': active_scope[name]=(dynamic_value(binding[0],binding[1],region),'dynamic')
                                entries=sorted(active_scope.items())
                                if len(entries)>61 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) or binding[1].startswith('cell:tdz-') and name!=node.get('_privateClassSelfName') for name,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript generator try live scope')
                                names=[name for name,_ in entries];kinds=[binding[1] for _,binding in entries];finish_id,tail_id=(ident() for _ in range(2));catch_id=ident() if handler else None
                                catch_outer='@generator-catch-outer:'+ident()
                                def mapped_params(items):
                                    params=[];mapped={}
                                    for name,(_,scope_kind) in items:
                                        pid=ident();params.append({'id':pid,'type':descriptor(scope_kind)});mapped[name]=(pid,scope_kind)
                                    return params,mapped
                                def scope_args(sc): return [sc[catch_outer][0] if name==catch_name and catch_outer in sc else sc[name][0] for name in names]
                                tail_params,tail_scope=mapped_params(entries);definitions.append({'op':'function','id':tail_id,'params':tail_params,'returns':{'kind':'dynamic'},'body':lower_generator_sequence(sequence[index+1:],tail_scope,dict(active_mutable),loop_context,nested_context)})
                                def outer_transfer_code(target_loop,again):
                                    current=outer_loop_context;level=0
                                    while current is not target_loop:
                                        if current is None: fail('UNSUPPORTED_FEATURE','JavaScript generator loop target')
                                        current=current['parent'];level+=1
                                    if level>=32: fail('RESOURCE_LIMIT','JavaScript generator loop depth')
                                    return 3+2*level+(1 if again else 0)
                                def send_finish_code(sc,code,value,region):
                                    if value is None: value=ident();region.append({'op':'jsUndefined','id':value})
                                    region.append({'op':generator_continue_op,'callee':finish_id,'args':scope_args(sc)+[code,value]});return region
                                def finish(sc,status,value,region):
                                    code=ident();region.append({'op':'const','id':code,'type':{'kind':'i32'},'value':str(status)});return send_finish_code(sc,code,value,region)
                                def operand(expr,sc,region,phase):
                                    if expr is None: value=ident();region.append({'op':'jsUndefined','id':value});return value
                                    pending=[expr]
                                    while pending:
                                        part=pending.pop()
                                        if isinstance(part,list): pending.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('type') in ('AssignmentExpression','UpdateExpression'):
                                            target=part.get('left') if part['type']=='AssignmentExpression' else part.get('argument')
                                            if part is not expr or part['type']!='AssignmentExpression' or part.get('operator')!='=' or target.get('type')!='MemberExpression' or target.get('property',{}).get('type')!='PrivateIdentifier' or target.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript generator try expression mutation')
                                        pending.extend(part.values())
                                    if expr.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(expr))
                                    def evaluate(target):
                                        if expr.get('type')=='@generatorTryUpdate':
                                            old,old_kind=expression(expr['argument'],target,dict(sc),depth+1);old=dynamic_value(old,old_kind,target);_,updated=dynamic_update(old,expr['operator'],target);return updated
                                        if expr.get('type')=='BinaryExpression' and expr.get('operator') in ('<','<=','>','>='):
                                            left,left_kind=expression(expr['left'],target,dict(sc),depth+1);left=dynamic_value(left,left_kind,target);right,right_kind=expression(expr['right'],target,dict(sc),depth+1);right=dynamic_value(right,right_kind,target);compared=ident();target.append({'op':'jsRelational','id':compared,'left':left,'right':right,'operator':expr['operator']});return dynamic_value(compared,'bool',target)
                                        value,value_kind=expression(expr,target,dict(sc),depth+1);return dynamic_value(value,value_kind,target)
                                    binding=sc.get(expr.get('name')) if expr.get('type')=='Identifier' else None
                                    safe=expr.get('type')=='Literal' and 'regex' not in expr or expr.get('type')=='Identifier' and (binding is not None and not binding[1].startswith(('cell:tdz-','param:','class:')) or binding is None and expr.get('name')=='undefined')
                                    if safe or phase=='finally' and nested_context is None and (outer_loop_context is None or outer_loop_context.get('iterator_key') is None):
                                        return evaluate(region)
                                    length,zero,slot,caught=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);evaluated=[];value=evaluate(evaluated);evaluated.append({'op':'arrayStore','array':slot,'index':zero,'value':value})
                                    if phase=='finally': caught_body=generator_complete(sc,outer_loop_context,'throw',caught) if nested_context is None else [{'op':generator_continue_op,'callee':nested_context['throw'],'args':[sc[name][0] for name in nested_context['names']]+[caught]}]
                                    elif phase=='try' and catch_id is not None: caught_body=[{'op':generator_continue_op,'callee':catch_id,'args':scope_args(sc)+[caught]}]
                                    else: caught_body=finish(sc,2,caught,[])
                                    region.append({'op':'jsTry','body':evaluated,'catchId':caught,'catch':caught_body,'finally':[]});out=ident();region.append({'op':'arrayLoad','id':out,'array':slot,'index':zero});return out
                                def assign(name,value,sc,region,phase):
                                    if is_async_generator:
                                        binding=sc.get(name);can_assign=active_mutable.get(name,False) or phase=='catch' and name==catch_name
                                        if binding is None or binding[1] not in ('dynamic','cell:dynamic') or not can_assign: fail('UNSUPPORTED_FEATURE','JavaScript async generator try assignment binding')
                                        async_generator_store(name,value,sc,region);return
                                    temp='@generator-try-value:'+ident();sc[temp]=(value,'dynamic');local_mutable=dict(active_mutable);local_mutable[temp]=False
                                    if phase=='catch' and name==catch_name: local_mutable[name]=True
                                    source={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':{'type':'Identifier','name':name},'right':{'type':'Identifier','name':temp}}};region.extend(statements([source],sc,local_mutable,depth+1));sc.pop(temp,None)
                                def capture_frame(sc,extra=False,is_await=False):
                                    items=sorted(sc.items());params=[{'id':ident(),'type':{'kind':'dynamic'}},{'id':ident(),'type':{'kind':'bool' if is_await else 'i32'}}];mapped={};captures=[]
                                    for name,(value,scope_kind) in items:
                                        pid=ident();params.append({'id':pid,'type':descriptor(scope_kind)});captures.append(value);mapped[name]=(pid,scope_kind)
                                    if len(captures)+(2 if extra else 0)>64: fail('RESOURCE_LIMIT','JavaScript generator try captures')
                                    return params,mapped,captures
                                def resume_tests(params,returned,thrown,normal):
                                    one,two,is_return,is_throw=(ident() for _ in range(4));return [{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':params[1]['id'],'right':one},{'op':'eq','id':is_throw,'left':params[1]['id'],'right':two},{'op':'if','condition':is_return,'then':returned,'else':[{'op':'if','condition':is_throw,'then':thrown,'else':normal}]}]
                                phase_expansion=[0]
                                def branch_items(node): return [] if node is None else node.get('body',[]) if node.get('type')=='BlockStatement' else [node]
                                def dispatch_outer_transfer(sc,code):
                                    region=[];target=outer_loop_context;level=0;selected=[{'op':'throw','type':'javascript.TypeError'}]
                                    while target is not None and target.get('protected') is None:
                                        if level>=32: fail('RESOURCE_LIMIT','JavaScript generator loop depth')
                                        break_code,continue_code,is_break,is_continue=(ident() for _ in range(4));region.extend([{'op':'const','id':break_code,'type':{'kind':'i32'},'value':str(3+2*level)},{'op':'const','id':continue_code,'type':{'kind':'i32'},'value':str(4+2*level)},{'op':'eq','id':is_break,'left':code,'right':break_code},{'op':'eq','id':is_continue,'left':code,'right':continue_code}]);selected=[{'op':'if','condition':is_break,'then':generator_transfer_to(dict(sc),dict(active_mutable),outer_loop_context,target,False),'else':[{'op':'if','condition':is_continue,'then':generator_transfer_to(dict(sc),dict(active_mutable),outer_loop_context,target,True),'else':selected}]}];target=target['parent'];level+=1
                                    region.extend(selected);return region
                                def nested_try_bridge(item,remaining,sc,phase,code=None,saved=None):
                                    inner_scope=dict(sc);code_key='@generator-nested-code:'+ident();value_key='@generator-nested-value:'+ident()
                                    if phase=='finally': inner_scope[code_key]=(code,'i32');inner_scope[value_key]=(saved,'dynamic')
                                    inner_entries=sorted(inner_scope.items())
                                    if len(inner_entries)>63 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) or binding[1].startswith('cell:tdz-') and name!=node.get('_privateClassSelfName') for name,binding in inner_entries): fail('UNSUPPORTED_FEATURE','nested JavaScript generator try live scope')
                                    inner_names=[name for name,_ in inner_entries];normal_id,return_id,throw_id,control_id=(ident() for _ in range(4));normal_params,normal_scope=mapped_params(inner_entries)
                                    normal_body=final_steps(remaining,normal_scope,normal_scope[code_key][0],normal_scope[value_key][0]) if phase=='finally' else phase_steps(remaining,normal_scope,phase);definitions.append({'op':'function','id':normal_id,'params':normal_params,'returns':{'kind':'dynamic'},'body':normal_body})
                                    return_params,return_scope=mapped_params(inner_entries);return_value=ident();return_params.append({'id':return_value,'type':{'kind':'dynamic'}})
                                    if phase=='finally' and nested_context is not None: return_body=[{'op':generator_continue_op,'callee':nested_context['return'],'args':[return_scope[name][0] for name in nested_context['names']]+[return_value]}]
                                    else: return_body=generator_complete(return_scope,outer_loop_context,'return',return_value) if phase=='finally' else finish(return_scope,1,return_value,[])
                                    definitions.append({'op':'function','id':return_id,'params':return_params,'returns':{'kind':'dynamic'},'body':return_body})
                                    throw_params,throw_scope=mapped_params(inner_entries);throw_value=ident();throw_params.append({'id':throw_value,'type':{'kind':'dynamic'}})
                                    if phase=='finally' and nested_context is not None: throw_body=[{'op':generator_continue_op,'callee':nested_context['throw'],'args':[throw_scope[name][0] for name in nested_context['names']]+[throw_value]}]
                                    elif phase=='finally': throw_body=[{'op':'jsThrow','value':throw_value}]
                                    elif phase=='try' and catch_id is not None: throw_body=[{'op':generator_continue_op,'callee':catch_id,'args':scope_args(throw_scope)+[throw_value]}]
                                    else: throw_body=finish(throw_scope,2,throw_value,[])
                                    definitions.append({'op':'function','id':throw_id,'params':throw_params,'returns':{'kind':'dynamic'},'body':throw_body})
                                    control_params,control_scope=mapped_params(inner_entries);control_code=ident();control_params.append({'id':control_code,'type':{'kind':'i32'}})
                                    if phase=='finally' and nested_context is not None: control_body=[{'op':generator_continue_op,'callee':nested_context['control'],'args':[control_scope[name][0] for name in nested_context['names']]+[control_code]}]
                                    elif phase=='finally': control_body=dispatch_outer_transfer(control_scope,control_code)
                                    else: control_body=send_finish_code(control_scope,control_code,None,[])
                                    definitions.append({'op':'function','id':control_id,'params':control_params,'returns':{'kind':'dynamic'},'body':control_body});context={'normal':normal_id,'return':return_id,'throw':throw_id,'control':control_id,'names':inner_names,'outer_loop_context':outer_loop_context}
                                    return lower_generator_sequence([item],inner_scope,dict(active_mutable),None,context)
                                def try_loop_transfer(sc,phase,context,again,code=None,saved=None):
                                    region=[]
                                    if again and context['update'] is not None:
                                        update=context['update']
                                        if update['type']=='UpdateExpression': name=update['argument']['name'];source={'type':'@generatorTryUpdate','argument':update['argument'],'operator':update['operator']}
                                        else: name=update['left']['name'];source=update['right']
                                        value=operand(source,sc,region,phase);assign(name,value,sc,region,phase)
                                    args=[]
                                    for name,expected in zip(context['names'],context['kinds']):
                                        binding=sc.get(name)
                                        if binding is None or binding[1]!=expected: fail('UNSUPPORTED_FEATURE','JavaScript generator try loop state type')
                                        args.append(binding[0])
                                    if phase=='finally': args.extend([code,saved])
                                    region.append({'op':generator_continue_op,'callee':context['check'] if again else context['exit'],'args':args});return region
                                def try_loop(item,tail,sc,phase,code=None,saved=None):
                                    region=[]
                                    if item['type']=='ForStatement' and item.get('init') is not None:
                                        init=item['init'];value=operand(init['right'],sc,region,phase);assign(init['left']['name'],value,sc,region,phase)
                                    loop_entries=sorted(sc.items())
                                    if len(loop_entries)+(2 if phase=='finally' else 0)>64: fail('RESOURCE_LIMIT','JavaScript generator try loop captures')
                                    loop_names=[name for name,_ in loop_entries];loop_kinds=[binding[1] for _,binding in loop_entries];check_id,exit_id=(ident() for _ in range(2))
                                    def params_with_pending():
                                        params,mapped=mapped_params(loop_entries);status=value=None
                                        if phase=='finally': status,value=(ident() for _ in range(2));params.extend([{'id':status,'type':{'kind':'i32'}},{'id':value,'type':{'kind':'dynamic'}}])
                                        return params,mapped,status,value
                                    exit_params,exit_scope,exit_code,exit_value=params_with_pending();exit_body=final_steps(tail,exit_scope,exit_code,exit_value) if phase=='finally' else phase_steps(tail,exit_scope,phase);definitions.append({'op':'function','id':exit_id,'params':exit_params,'returns':{'kind':'dynamic'},'body':exit_body})
                                    check_params,check_scope,check_code,check_value=params_with_pending();check_body=[];test=operand(item.get('test') or {'type':'Literal','value':True},check_scope,check_body,phase);condition=truthy(test,'dynamic',check_body);context={'names':loop_names,'kinds':loop_kinds,'check':check_id,'exit':exit_id,'update':item.get('update') if item['type']=='ForStatement' else None};loop_items=branch_items(item['body'])
                                    yes=final_steps(loop_items,dict(check_scope),check_code,check_value,context) if phase=='finally' else phase_steps(loop_items,dict(check_scope),phase,context);no=try_loop_transfer(dict(check_scope),phase,context,False,check_code,check_value);check_body.append({'op':'if','condition':condition,'then':yes,'else':no});definitions.append({'op':'function','id':check_id,'params':check_params,'returns':{'kind':'dynamic'},'body':check_body});args=[binding[0] for _,binding in loop_entries]
                                    if phase=='finally': args.extend([code,saved])
                                    region.append({'op':generator_continue_op,'callee':check_id,'args':args});return region
                                def phase_steps(items,sc,phase,loop_context=None):
                                    phase_expansion[0]+=1
                                    if phase_expansion[0]>256: fail('RESOURCE_LIMIT','JavaScript generator try expansion')
                                    if not items: return try_loop_transfer(sc,phase,loop_context,True) if loop_context is not None else finish(sc,0,None,[])
                                    item=items[0];item_kind=item['type'];expr=item.get('expression') if item_kind=='ExpressionStatement' else item.get('argument');expr=expr if expr is not None else {'type':'Identifier','name':'undefined'};region=[]
                                    if item_kind in ('TryStatement','ForOfStatement'):
                                        if loop_context is not None: fail('UNSUPPORTED_FEATURE','nested JavaScript generator protected loop')
                                        region.extend(nested_try_bridge(item,items[1:],sc,phase));return region
                                    if item_kind in ('BreakStatement','ContinueStatement'):
                                        label=item.get('label');again=item_kind=='ContinueStatement'
                                        if loop_context is not None and label is None:
                                            return try_loop_transfer(sc,phase,loop_context,again)
                                        if outer_loop_context is None: fail('UNSUPPORTED_FEATURE','JavaScript generator try loop transfer')
                                        target_loop=generator_loop_target(outer_loop_context,label.get('name') if label else None);return finish(sc,outer_transfer_code(target_loop,again),None,region)
                                    if item_kind in ('WhileStatement','ForStatement'):
                                        if loop_context is not None: fail('UNSUPPORTED_FEATURE','nested JavaScript generator try loop')
                                        return try_loop(item,items[1:],sc,phase)
                                    if item_kind=='IfStatement':
                                        value=operand(item['test'],sc,region,phase);condition=truthy(value,'dynamic',region);tail=items[1:];yes=phase_steps(branch_items(item['consequent'])+tail,dict(sc),phase,loop_context);no=phase_steps(branch_items(item.get('alternate'))+tail,dict(sc),phase,loop_context);region.append({'op':'if','condition':condition,'then':yes,'else':no});return region
                                    assignment=None
                                    if expr.get('type')=='AssignmentExpression' and expr.get('left',{}).get('type')=='Identifier': assignment=expr['left']['name'];expr=expr['right']
                                    elif expr.get('type')=='UpdateExpression': assignment=expr['argument']['name'];expr={'type':'@generatorTryUpdate','argument':expr['argument'],'operator':expr['operator']}
                                    if is_async_generator and expr.get('type')=='AwaitExpression':
                                        value=operand(expr.get('argument'),sc,region,phase);continuation=ident();params,inner,captures=capture_frame(sc,is_await=True);resolved=params[0]['id'];rejected=params[1]['id'];failure=[{'op':generator_continue_op,'callee':catch_id,'args':scope_args(inner)+[resolved]}] if phase=='try' and catch_id is not None else finish(inner,2,resolved,[])
                                        if item_kind=='ReturnStatement': success=finish(inner,1,resolved,[])
                                        elif item_kind=='ThrowStatement': success=[{'op':generator_continue_op,'callee':catch_id,'args':scope_args(inner)+[resolved]}] if phase=='try' and catch_id is not None else finish(inner,2,resolved,[])
                                        else:
                                            success=[]
                                            if assignment is not None: assign(assignment,resolved,inner,success,phase)
                                            success.extend(phase_steps(items[1:],inner,phase,loop_context))
                                        definitions.append({'op':'function','id':continuation,'params':params,'returns':{'kind':'dynamic'},'body':[{'op':'if','condition':rejected,'then':failure,'else':success}]});region.append({'op':'jsAsyncGeneratorAwait','value':value,'callee':continuation,'captures':captures});return region
                                    if expr.get('type')=='YieldExpression':
                                        if item_kind=='ThrowStatement': fail('UNSUPPORTED_FEATURE','JavaScript generator throw yield')
                                        value=operand(expr.get('argument'),sc,region,phase);continuation=ident();params,inner,captures=capture_frame(sc);resumed=params[0]['id'];returned=finish(inner,1,resumed,[])
                                        thrown=[{'op':generator_continue_op,'callee':catch_id,'args':scope_args(inner)+[resumed]}] if phase=='try' and catch_id is not None else finish(inner,2,resumed,[])
                                        if item_kind=='ReturnStatement': normal=finish(inner,1,resumed,[])
                                        else:
                                            normal=[]
                                            if assignment is not None: assign(assignment,resumed,inner,normal,phase)
                                            normal.extend(phase_steps(items[1:],inner,phase,loop_context))
                                        definitions.append({'op':'function','id':continuation,'params':params,'returns':{'kind':'dynamic'},'body':resume_tests(params,returned,thrown,normal)});region.append({'op':('jsAsyncGeneratorYieldStar' if expr.get('delegate') else 'jsAsyncGeneratorYield') if is_async_generator else 'jsGeneratorYieldStar' if expr.get('delegate') else 'jsGeneratorYield','value':value,'callee':continuation,'captures':captures});return region
                                    value=operand(expr,sc,region,phase)
                                    if assignment is not None: assign(assignment,value,sc,region,phase)
                                    if item_kind=='ReturnStatement': return finish(sc,1,value,region)
                                    if item_kind=='ThrowStatement':
                                        if phase=='try' and catch_id is not None: region.append({'op':generator_continue_op,'callee':catch_id,'args':scope_args(sc)+[value]});return region
                                        return finish(sc,2,value,region)
                                    region.extend(phase_steps(items[1:],sc,phase,loop_context));return region
                                def final_steps(items,sc,code,saved,loop_context=None):
                                    phase_expansion[0]+=1
                                    if phase_expansion[0]>256: fail('RESOURCE_LIMIT','JavaScript generator try expansion')
                                    region=[]
                                    if not items:
                                        if loop_context is not None: return try_loop_transfer(sc,'finally',loop_context,True,code,saved)
                                        one,two,is_return,is_throw=(ident() for _ in range(4));region.extend([{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':code,'right':one},{'op':'eq','id':is_throw,'left':code,'right':two}]);normal=[{'op':generator_continue_op,'callee':tail_id,'args':scope_args(sc)}];target_loop=outer_loop_context if nested_context is None else None;level=0
                                        while target_loop is not None and target_loop.get('protected') is None:
                                            if level>=32: fail('RESOURCE_LIMIT','JavaScript generator loop depth')
                                            break_code,continue_code,is_break,is_continue=(ident() for _ in range(4));region.extend([{'op':'const','id':break_code,'type':{'kind':'i32'},'value':str(3+2*level)},{'op':'const','id':continue_code,'type':{'kind':'i32'},'value':str(4+2*level)},{'op':'eq','id':is_break,'left':code,'right':break_code},{'op':'eq','id':is_continue,'left':code,'right':continue_code}]);normal=[{'op':'if','condition':is_break,'then':generator_transfer_to(dict(sc),dict(active_mutable),outer_loop_context,target_loop,False),'else':[{'op':'if','condition':is_continue,'then':generator_transfer_to(dict(sc),dict(active_mutable),outer_loop_context,target_loop,True),'else':normal}]}];target_loop=target_loop['parent'];level+=1
                                        if nested_context is not None:
                                            zero,is_normal=(ident() for _ in range(2));region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'eq','id':is_normal,'left':code,'right':zero}]);normal=[{'op':'if','condition':is_normal,'then':normal,'else':[{'op':generator_continue_op,'callee':nested_context['control'],'args':[sc[name][0] for name in nested_context['names']]+[code]}]}]
                                        returned=generator_complete(sc,outer_loop_context,'return',saved) if nested_context is None else [{'op':generator_continue_op,'callee':nested_context['return'],'args':[sc[name][0] for name in nested_context['names']]+[saved]}]
                                        thrown=generator_complete(sc,outer_loop_context,'throw',saved) if nested_context is None else [{'op':generator_continue_op,'callee':nested_context['throw'],'args':[sc[name][0] for name in nested_context['names']]+[saved]}]
                                        region.append({'op':'if','condition':is_return,'then':returned,'else':[{'op':'if','condition':is_throw,'then':thrown,'else':normal}]});return region
                                    item=items[0];item_kind=item['type'];expr=item.get('expression') if item_kind=='ExpressionStatement' else item.get('argument');expr=expr if expr is not None else {'type':'Identifier','name':'undefined'}
                                    if item_kind in ('TryStatement','ForOfStatement'):
                                        if loop_context is not None: fail('UNSUPPORTED_FEATURE','nested JavaScript generator protected loop')
                                        region.extend(nested_try_bridge(item,items[1:],sc,'finally',code,saved));return region
                                    if item_kind in ('BreakStatement','ContinueStatement'):
                                        label=item.get('label');again=item_kind=='ContinueStatement'
                                        if loop_context is not None and label is None:
                                            return try_loop_transfer(sc,'finally',loop_context,again,code,saved)
                                        if outer_loop_context is None: fail('UNSUPPORTED_FEATURE','JavaScript generator try loop transfer')
                                        target_loop=generator_loop_target(outer_loop_context,label.get('name') if label else None)
                                        if nested_context is not None:
                                            transfer_code=ident();region.extend([{'op':'const','id':transfer_code,'type':{'kind':'i32'},'value':str(outer_transfer_code(target_loop,again))},{'op':generator_continue_op,'callee':nested_context['control'],'args':[sc[name][0] for name in nested_context['names']]+[transfer_code]}]);return region
                                        return generator_transfer_to(sc,dict(active_mutable),outer_loop_context,target_loop,again)
                                    if item_kind in ('WhileStatement','ForStatement'):
                                        if loop_context is not None: fail('UNSUPPORTED_FEATURE','nested JavaScript generator try loop')
                                        return try_loop(item,items[1:],sc,'finally',code,saved)
                                    if item_kind=='IfStatement':
                                        value=operand(item['test'],sc,region,'finally');condition=truthy(value,'dynamic',region);tail=items[1:];yes=final_steps(branch_items(item['consequent'])+tail,dict(sc),code,saved,loop_context);no=final_steps(branch_items(item.get('alternate'))+tail,dict(sc),code,saved,loop_context);region.append({'op':'if','condition':condition,'then':yes,'else':no});return region
                                    assignment=None
                                    if expr.get('type')=='AssignmentExpression' and expr.get('left',{}).get('type')=='Identifier': assignment=expr['left']['name'];expr=expr['right']
                                    elif expr.get('type')=='UpdateExpression': assignment=expr['argument']['name'];expr={'type':'@generatorTryUpdate','argument':expr['argument'],'operator':expr['operator']}
                                    if is_async_generator and expr.get('type')=='AwaitExpression':
                                        value=operand(expr.get('argument'),sc,region,'finally');continuation=ident();params,inner,captures=capture_frame(sc,True,True);status_param,saved_param=(ident() for _ in range(2));params.extend([{'id':status_param,'type':{'kind':'i32'}},{'id':saved_param,'type':{'kind':'dynamic'}}]);resolved=params[0]['id'];rejected=params[1]['id']
                                        def await_final_abrupt(which,value):
                                            if nested_context is None: return generator_complete(inner,outer_loop_context,which,value)
                                            return [{'op':generator_continue_op,'callee':nested_context[which],'args':[inner[name][0] for name in nested_context['names']]+[value]}]
                                        failure=await_final_abrupt('throw',resolved)
                                        if item_kind in ('ReturnStatement','ThrowStatement'): success=await_final_abrupt('return' if item_kind=='ReturnStatement' else 'throw',resolved)
                                        else:
                                            success=[]
                                            if assignment is not None: assign(assignment,resolved,inner,success,'finally')
                                            success.extend(final_steps(items[1:],inner,status_param,saved_param,loop_context))
                                        definitions.append({'op':'function','id':continuation,'params':params,'returns':{'kind':'dynamic'},'body':[{'op':'if','condition':rejected,'then':failure,'else':success}]});region.append({'op':'jsAsyncGeneratorAwait','value':value,'callee':continuation,'captures':captures+[code,saved]});return region
                                    if expr.get('type')=='YieldExpression':
                                        if item_kind=='ThrowStatement': fail('UNSUPPORTED_FEATURE','JavaScript generator throw yield')
                                        value=operand(expr.get('argument'),sc,region,'finally');continuation=ident();params,inner,captures=capture_frame(sc,True);status_param,saved_param=(ident() for _ in range(2));params.extend([{'id':status_param,'type':{'kind':'i32'}},{'id':saved_param,'type':{'kind':'dynamic'}}]);resumed=params[0]['id']
                                        def final_abrupt(which,value):
                                            if nested_context is None: return generator_complete(inner,outer_loop_context,which,value)
                                            return [{'op':generator_continue_op,'callee':nested_context[which],'args':[inner[name][0] for name in nested_context['names']]+[value]}]
                                        returned=final_abrupt('return',resumed);thrown=final_abrupt('throw',resumed)
                                        if item_kind=='ReturnStatement': normal=final_abrupt('return',resumed)
                                        else:
                                            normal=[]
                                            if assignment is not None: assign(assignment,resumed,inner,normal,'finally')
                                            normal.extend(final_steps(items[1:],inner,status_param,saved_param,loop_context))
                                        definitions.append({'op':'function','id':continuation,'params':params,'returns':{'kind':'dynamic'},'body':resume_tests(params,returned,thrown,normal)});region.append({'op':('jsAsyncGeneratorYieldStar' if expr.get('delegate') else 'jsAsyncGeneratorYield') if is_async_generator else 'jsGeneratorYieldStar' if expr.get('delegate') else 'jsGeneratorYield','value':value,'callee':continuation,'captures':captures+[code,saved]});return region
                                    value=operand(expr,sc,region,'finally')
                                    if assignment is not None: assign(assignment,value,sc,region,'finally')
                                    if item_kind in ('ReturnStatement','ThrowStatement'):
                                        if nested_context is None: region.extend(generator_complete(sc,outer_loop_context,'return' if item_kind=='ReturnStatement' else 'throw',value))
                                        else: region.append({'op':generator_continue_op,'callee':nested_context['return' if item_kind=='ReturnStatement' else 'throw'],'args':[sc[name][0] for name in nested_context['names']]+[value]})
                                        return region
                                    region.extend(final_steps(items[1:],sc,code,saved,loop_context));return region
                                outer_loop_context=loop_context if loop_context is not None else nested_context.get('outer_loop_context') if nested_context is not None else None
                                finish_params,finish_scope=mapped_params(entries);finish_code,finish_value=(ident() for _ in range(2));finish_params.extend([{'id':finish_code,'type':{'kind':'i32'}},{'id':finish_value,'type':{'kind':'dynamic'}}]);definitions.append({'op':'function','id':finish_id,'params':finish_params,'returns':{'kind':'dynamic'},'body':final_steps(final_items,finish_scope,finish_code,finish_value)})
                                if handler:
                                    catch_params,catch_scope=mapped_params(entries);caught=ident();catch_params.append({'id':caught,'type':{'kind':'dynamic'}})
                                    if catch_name is not None:
                                        if catch_name in catch_scope: catch_scope[catch_outer]=catch_scope[catch_name]
                                        catch_scope[catch_name]=(caught,'dynamic')
                                    definitions.append({'op':'function','id':catch_id,'params':catch_params,'returns':{'kind':'dynamic'},'body':phase_steps(catch_items,catch_scope,'catch')})
                                region.extend(phase_steps(try_items,dict(active_scope),'try'));return region
                            if kind in ('BreakStatement','ContinueStatement'):
                                if loop_context is None: fail('UNSUPPORTED_FEATURE','JavaScript generator loop transfer')
                                label=statement.get('label');label_name=label.get('name') if label else None;current=loop_context;target_loop=None;protected=None
                                while current is not None:
                                    if current.get('protected') is not None: protected=current['protected'];break
                                    if label_name is None or label_name in current['labels']: target_loop=current;break
                                    current=current.get('parent')
                                if target_loop is not None: region.extend(generator_transfer_to(active_scope,active_mutable,loop_context,target_loop,kind=='ContinueStatement'));return region
                                if protected is None or label_name is None: fail('UNSUPPORTED_FEATURE','JavaScript generator loop target')
                                outer=protected.get('outer_loop_context');level=0
                                while outer is not None and label_name not in outer['labels']:
                                    outer=outer.get('parent');level+=1
                                if outer is None or level>=32: fail('UNSUPPORTED_FEATURE','JavaScript generator protected loop target')
                                current=loop_context
                                while current is not None and current.get('protected') is None:
                                    iterator_key=current.get('iterator_key')
                                    if iterator_key is not None:
                                        caught=ident();region.append({'op':'jsTry','body':[{'op':'jsIteratorClose','iterator':active_scope[iterator_key][0]}],'catchId':caught,'catch':generator_complete(active_scope,current.get('parent'),'throw',caught),'finally':[]})
                                    current=current.get('parent')
                                transfer_code=ident();region.extend([{'op':'const','id':transfer_code,'type':{'kind':'i32'},'value':str(3+2*level+(1 if kind=='ContinueStatement' else 0))},{'op':generator_continue_op,'callee':protected['control'],'args':[active_scope[name][0] for name in protected['names']]+[transfer_code]}]);return region
                            if kind=='ForOfStatement':
                                if statement.get('await'):
                                    if not is_async_generator or loop_context is not None or nested_context is not None: fail('UNSUPPORTED_FEATURE','nested JavaScript async generator for-await')
                                    region.extend(lower_async_for_await(statement,sequence[index+1:],active_scope,active_mutable));return region
                                boundary=loop_context
                                if nested_context is not None:
                                    if loop_context is not None or statement['_generatorForOf']['name'] in active_scope: fail('UNSUPPORTED_FEATURE','protected JavaScript generator for-of shadow')
                                    body_search=[statement.get('body')]
                                    while body_search:
                                        part=body_search.pop()
                                        if isinstance(part,list): body_search.extend(part);continue
                                        if not isinstance(part,dict): continue
                                        if part.get('type')=='LabeledStatement': fail('UNSUPPORTED_FEATURE','nested protected JavaScript generator for-of body')
                                        body_search.extend(part.values())
                                    boundary={'protected':nested_context,'parent':None}
                                protected_ancestor=boundary
                                while protected_ancestor is not None:
                                    protected=protected_ancestor.get('protected')
                                    if protected is not None and statement['_generatorForOf']['name'] in protected['names']: fail('UNSUPPORTED_FEATURE','protected JavaScript generator for-of shadow')
                                    protected_ancestor=protected_ancestor.get('parent')
                                if statement['_generatorForOf']['tdz']:
                                    region.extend(generator_guard_throw(active_scope,boundary,[{'op':'throw','type':'javascript.ReferenceError'}]));return region
                                name=statement['_generatorForOf']['name']
                                for assigned_name in statement['_generatorForOf']['outer_assigned']:
                                    binding=active_scope.get(assigned_name)
                                    if binding is None or binding[1]!='cell:dynamic' or not active_mutable.get(assigned_name,False): fail('UNSUPPORTED_FEATURE','JavaScript generator for-of outer assignment binding')
                                source=statement['right']
                                if source.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(source))
                                if boundary is None: original,source_kind=expression(source,region,active_scope,depth+1);original=dynamic_value(original,source_kind,region)
                                else: original=generator_for_of_operand(source,active_scope,region,boundary)
                                boxed,symbol,method,called,obj,iterator=(ident() for _ in range(6));acquire=[{'op':'jsToObject','id':boxed,'value':original},{'op':'jsSymbolIterator','id':symbol},{'op':'jsObjectGetPropertyReceiver','id':method,'object':boxed,'key':symbol,'receiver':original},{'op':'jsCall','id':called,'function':method,'receiver':original,'args':[]},{'op':'jsRequireObject','id':obj,'value':called},{'op':'jsIteratorFromObject','id':iterator,'object':obj}]
                                if boundary is None: region.extend(acquire)
                                else:
                                    length,zero,slot=(ident() for _ in range(3));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'jsiterator'},'length':length}]);acquire.append({'op':'arrayStore','array':slot,'index':zero,'value':iterator});region.extend(generator_guard_throw(active_scope,boundary,acquire));iterator=ident();region.append({'op':'arrayLoad','id':iterator,'array':slot,'index':zero})
                                shadow_key=None;outer_mutable=active_mutable.get(name)
                                if name in active_scope: shadow_key='@generator-for-of-shadow:'+ident();active_scope[shadow_key]=active_scope.pop(name);active_mutable[shadow_key]=False;active_mutable.pop(name,None)
                                iterator_key='@generator-for-of:'+ident();active_scope[iterator_key]=(iterator,'jsiterator');active_mutable[iterator_key]=False;entries=sorted(active_scope.items())
                                if len(entries)>64 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) or binding[1].startswith('cell:tdz-') and name!=node.get('_privateClassSelfName') for name,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript generator for-of live scope')
                                names=[key for key,_ in entries];kinds=[binding[1] for _,binding in entries];initial=[binding[0] for _,binding in entries];check_id,exit_id=(ident() for _ in range(2))
                                def for_of_params():
                                    params=[];inner={}
                                    for key,scope_kind in zip(names,kinds):
                                        param=ident();params.append({'id':param,'type':descriptor(scope_kind)});inner[key]=(param,scope_kind)
                                    return params,inner
                                exit_params,exit_scope=for_of_params();exit_scope.pop(iterator_key,None);exit_mutable=dict(active_mutable);exit_mutable.pop(iterator_key,None)
                                if shadow_key is not None:
                                    exit_scope[name]=exit_scope.pop(shadow_key);exit_mutable.pop(shadow_key,None)
                                    if outer_mutable is not None: exit_mutable[name]=outer_mutable
                                exit_body=lower_generator_sequence(sequence[index+1:],exit_scope,exit_mutable,loop_context,nested_context);definitions.append({'op':'function','id':exit_id,'params':exit_params,'returns':{'kind':'dynamic'},'body':exit_body})
                                check_params,check_scope=for_of_params();current=check_scope[iterator_key][0];value,done,has_value=(ident() for _ in range(3));check_body=[]
                                if boundary is None: check_body.append({'op':'jsIteratorNext','id':value,'iterator':current})
                                else:
                                    length,zero,slot=(ident() for _ in range(3));check_body.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':slot,'element':{'kind':'dynamic'},'length':length}]);next_body=[{'op':'jsIteratorNext','id':value,'iterator':current},{'op':'arrayStore','array':slot,'index':zero,'value':value}];check_body.extend(generator_guard_throw(check_scope,boundary,next_body));value=ident();check_body.append({'op':'arrayLoad','id':value,'array':slot,'index':zero})
                                check_body.extend([{'op':'jsIteratorDone','id':done,'iterator':current},{'op':'not','id':has_value,'value':done}]);context={'names':names,'kinds':kinds,'check':check_id,'exit':exit_id,'update':None,'labels':statement.get('_generatorLabels',[]),'parent':boundary,'lexical':None,'iterator_key':iterator_key,'for_of_name':name};body_node=statement['body'];body_items=body_node.get('body',[]) if body_node.get('type')=='BlockStatement' else [body_node];yes_scope=dict(check_scope);yes_mutable=dict(active_mutable);old_mutable=mutable.get(name);assigned=statement['_generatorForOf']['assigned'];yes_mutable[name]=assigned;mutable[name]=assigned
                                prefix=[]
                                if assigned:
                                    length,zero,cell=(ident() for _ in range(3));prefix.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}]);yes_scope[name]=(cell,'cell:dynamic')
                                else: yes_scope[name]=(value,'dynamic')
                                yes=prefix+lower_generator_sequence(body_items,yes_scope,yes_mutable,context);no=generator_loop_transfer(dict(check_scope),dict(active_mutable),context,False);check_body.append({'op':'if','condition':has_value,'then':yes,'else':no});definitions.append({'op':'function','id':check_id,'params':check_params,'returns':{'kind':'dynamic'},'body':check_body});region.append({'op':generator_continue_op,'callee':check_id,'args':initial})
                                if old_mutable is None: mutable.pop(name,None)
                                else: mutable[name]=old_mutable
                                return region
                            if kind in ('WhileStatement','ForStatement'):
                                lexical=statement.get('_generatorLexical');old_mutable={};old_active_mutable={};shadow_keys={}
                                if lexical is not None:
                                    ancestor=loop_context
                                    while ancestor is not None:
                                        prior=ancestor.get('lexical')
                                        if prior is not None and set(prior['names']).intersection(lexical['names']): fail('UNSUPPORTED_FEATURE','nested JavaScript generator lexical for shadowing')
                                        ancestor=ancestor['parent']
                                    init_scope=dict(active_scope);uninitialized=set(lexical['names']);initial_values={}
                                    for name in lexical['names']: init_scope[name]=(None,'param:tdz')
                                    for declaration in statement['init']['declarations']:
                                        name=declaration['id']['name'];initializer=declaration['init']
                                        if initializer.get('type')=='Identifier' and initializer.get('name') in uninitialized: region.append({'op':'throw','type':'javascript.ReferenceError'});return region
                                        initial,initial_kind=expression(initializer,region,init_scope,depth+1)
                                        if initial_kind=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':initial});initial,initial_kind=converted,'f64'
                                        if initial_kind!='f64': fail('UNSUPPORTED_FEATURE','JavaScript generator lexical for value')
                                        initial_values[name]=initial;init_scope[name]=(initial,'f64');uninitialized.remove(name)
                                    for name in lexical['names']:
                                        if name in active_scope: shadow_keys[name]='@generator-loop-shadow:'+ident();active_scope[shadow_keys[name]]=active_scope[name]
                                        old_mutable[name]=mutable.get(name);old_active_mutable[name]=active_mutable.get(name);mutable[name]=lexical['kind']=='let';active_mutable[name]=lexical['kind']=='let'
                                        if lexical['kind']=='let':
                                            length,zero,cell=(ident() for _ in range(3));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'f64'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':initial_values[name]}]);active_scope[name]=(cell,'cell:f64');clone_generator_lexical(active_scope,name,region)
                                        else: active_scope[name]=(initial_values[name],'f64')
                                elif kind=='ForStatement' and statement.get('init') is not None:
                                    if is_async_generator: async_generator_assign(statement['init'],active_scope,active_mutable,region)
                                    else: region.extend(statements([{'type':'ExpressionStatement','expression':statement['init']}],active_scope,active_mutable,depth+1))
                                entries=sorted(active_scope.items())
                                if len(entries)>64 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) or binding[1].startswith('cell:tdz-') and name!=node.get('_privateClassSelfName') for name,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript generator loop live scope')
                                names=[name for name,_ in entries];kinds=[binding[1] for _,binding in entries];initial=[binding[0] for _,binding in entries];check_id,exit_id=(ident() for _ in range(2))
                                def loop_params():
                                    params=[];inner={}
                                    for name,scope_kind in zip(names,kinds):
                                        param=ident();params.append({'id':param,'type':descriptor(scope_kind)});inner[name]=(param,scope_kind)
                                    return params,inner
                                exit_params,exit_scope=loop_params();exit_mutable=dict(active_mutable)
                                if lexical is not None:
                                    for name in lexical['names']:
                                        if name in shadow_keys: exit_scope[name]=exit_scope.pop(shadow_keys[name])
                                        else: exit_scope.pop(name,None)
                                        if old_active_mutable[name] is None: exit_mutable.pop(name,None)
                                        else: exit_mutable[name]=old_active_mutable[name]
                                exit_body=lower_generator_sequence(sequence[index+1:],exit_scope,exit_mutable,loop_context);definitions.append({'op':'function','id':exit_id,'params':exit_params,'returns':{'kind':'dynamic'},'body':exit_body})
                                check_params,check_scope=loop_params();check_body=[];condition_node=statement.get('test') or {'type':'Literal','value':True}
                                if is_async_generator: condition=async_generator_condition(condition_node,check_scope,check_body)
                                else:
                                    if generator_has_boundary(loop_context): condition=generator_for_of_operand(condition_node,check_scope,check_body,loop_context);condition_kind='dynamic'
                                    else: condition,condition_kind=expression(condition_node,check_body,check_scope,depth+1)
                                    condition=truthy(condition,condition_kind,check_body)
                                context={'names':names,'kinds':kinds,'check':check_id,'exit':exit_id,'update':statement.get('update') if kind=='ForStatement' else None,'labels':statement.get('_generatorLabels',[]),'parent':loop_context,'lexical':lexical};loop_body=statement.get('body',{});loop_items=loop_body.get('body',[]) if loop_body.get('type')=='BlockStatement' else [loop_body]
                                yes=lower_generator_sequence(loop_items,dict(check_scope),dict(active_mutable),context);no=generator_loop_transfer(dict(check_scope),dict(active_mutable),context,False);check_body.append({'op':'if','condition':condition,'then':yes,'else':no});definitions.append({'op':'function','id':check_id,'params':check_params,'returns':{'kind':'dynamic'},'body':check_body});region.append({'op':generator_continue_op,'callee':check_id,'args':initial})
                                if lexical is not None:
                                    for name in lexical['names']:
                                        if old_mutable[name] is None: mutable.pop(name,None)
                                        else: mutable[name]=old_mutable[name]
                                return region
                            if kind=='IfStatement':
                                if is_async_generator: condition=async_generator_condition(statement['test'],active_scope,region)
                                else:
                                    if generator_has_boundary(loop_context): value=generator_for_of_operand(statement['test'],active_scope,region,loop_context);value_kind='dynamic'
                                    else: value,value_kind=expression(statement['test'],region,active_scope,depth+1)
                                    condition=truthy(value,value_kind,region)
                                tail=sequence[index+1:]
                                def arm(value): return [] if value is None else value.get('body',[]) if value.get('type')=='BlockStatement' else [value]
                                yes=lower_generator_sequence(arm(statement.get('consequent'))+tail,dict(active_scope),dict(active_mutable),loop_context);no=lower_generator_sequence(arm(statement.get('alternate'))+tail,dict(active_scope),dict(active_mutable),loop_context);region.append({'op':'if','condition':condition,'then':yes,'else':no});return region
                            awaited,await_target=async_generator_await_form(statement) if is_async_generator else (None,None)
                            if awaited is not None:
                                if await_target is not None:
                                    name=await_target[1];binding=active_scope.get(name)
                                    if await_target[0]=='declaration':
                                        if binding is not None: fail('UNSUPPORTED_FEATURE','JavaScript async generator declaration shadow')
                                    elif binding is None or binding[1] not in ('dynamic','cell:dynamic') or not active_mutable.get(name,False): fail('UNSUPPORTED_FEATURE','JavaScript async generator await assignment binding')
                                if awaited['argument'].get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(awaited['argument']))
                                value,value_kind=expression(awaited['argument'],region,active_scope,depth+1);value=dynamic_value(value,value_kind,region);entries=sorted(active_scope.items())
                                if len(entries)>64 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) or binding[1].startswith('cell:tdz-') and name!=node.get('_privateClassSelfName') for name,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript async generator await scope')
                                continuation,resolved,rejected=(ident() for _ in range(3));params=[{'id':resolved,'type':{'kind':'dynamic'}},{'id':rejected,'type':{'kind':'bool'}}];captures=[];next_scope={}
                                for key,(old,scope_kind) in entries:
                                    param=ident();params.append({'id':param,'type':descriptor(scope_kind)});captures.append(old);next_scope[key]=(param,scope_kind)
                                next_mutable=dict(active_mutable)
                                continued=[{'op':'if','condition':rejected,'then':[{'op':'jsThrow','value':resolved}],'else':[]}]
                                if await_target is not None:
                                    if await_target[0]=='declaration': next_scope[name]=(resolved,'dynamic');next_mutable[name]=statement['kind']=='let'
                                    else: async_generator_store(name,resolved,next_scope,continued)
                                if kind in ('ReturnStatement','ThrowStatement'): continued.append({'op':'return' if kind=='ReturnStatement' else 'jsThrow','value':resolved})
                                else: continued.extend(lower_generator_sequence(sequence[index+1:],next_scope,next_mutable,loop_context))
                                definitions.append({'op':'function','id':continuation,'params':params,'returns':{'kind':'dynamic'},'body':continued});region.append({'op':'jsAsyncGeneratorAwait','value':value,'callee':continuation,'captures':captures});return region
                            if candidate is not None:
                                if target is not None and target[0]=='declaration' and target[1]['declarations'][0]['id']['name'] in active_scope: fail('UNSUPPORTED_FEATURE','JavaScript generator declaration shadow')
                                if target is not None and target[0]=='assign':
                                    name=target[1]['name'];binding=active_scope.get(name)
                                    if binding is None or not active_mutable.get(name,False) or binding[1].startswith(('cell:tdz-','param:','class:')) or binding[1].startswith('cell:') and binding[1]!='cell:dynamic': fail('UNSUPPORTED_FEATURE','JavaScript generator yield assignment binding')
                                    if is_async_generator and binding[1] not in ('dynamic','cell:dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript async generator yield assignment binding')
                                argument=candidate.get('argument')
                                if generator_has_boundary(loop_context): value=generator_for_of_operand(argument,active_scope,region,loop_context)
                                elif argument is None: value=ident();region.append({'op':'jsUndefined','id':value})
                                else:
                                    if argument.get('type') in ('ObjectExpression','ArrayExpression'): dynamic_literal_ids.add(id(argument))
                                    value,value_kind=expression(argument,region,active_scope,depth+1);value=dynamic_value(value,value_kind,region)
                                if target is not None and target[0]=='assign' and not binding[1].startswith('cell:') and binding[1]!='dynamic': active_scope[name]=(dynamic_value(binding[0],binding[1],region),'dynamic')
                                entries=sorted(active_scope.items())
                                if len(entries)>64 or any(not isinstance(binding[0],str) or binding[1].startswith(('class:','param:')) or binding[1].startswith('cell:tdz-') and name not in default_live_param_names and name!=node.get('_privateClassSelfName') and not node.get('_lexicalInitializerClosure') for name,binding in entries): fail('UNSUPPORTED_FEATURE','JavaScript generator live scope')
                                continuation,resumed,resume_kind=(ident() for _ in range(3));params=[{'id':resumed,'type':{'kind':'dynamic'}},{'id':resume_kind,'type':{'kind':'i32'}}];captures=[];next_scope={}
                                for name,(old,scope_kind) in entries:
                                    param=ident();params.append({'id':param,'type':descriptor(scope_kind)});captures.append(old);next_scope[name]=(param,scope_kind)
                                one,two,is_return,is_throw=(ident() for _ in range(4));continued=[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'eq','id':is_return,'left':resume_kind,'right':one},{'op':'eq','id':is_throw,'left':resume_kind,'right':two},{'op':'if','condition':is_return,'then':[{'op':'return','value':resumed}],'else':[{'op':'if','condition':is_throw,'then':[{'op':'jsThrow','value':resumed}],'else':[]}]}]
                                if generator_has_boundary(loop_context):
                                    continued[-1]['then']=generator_complete(next_scope,loop_context,'return',resumed);continued[-1]['else'][0]['then']=generator_complete(next_scope,loop_context,'throw',resumed)
                                if kind=='ReturnStatement': continued.append({'op':'return','value':resumed})
                                else:
                                    next_mutable=dict(active_mutable)
                                    if target is not None:
                                        if is_async_generator:
                                            target_name=target[1]['declarations'][0]['id']['name'] if target[0]=='declaration' else target[1]['name']
                                            if target[0]=='declaration': next_scope[target_name]=(resumed,'dynamic');next_mutable[target_name]=target[1]['kind']=='let'
                                            else: async_generator_store(target_name,resumed,next_scope,continued)
                                        else:
                                            temp='@generator-resume:'+ident();next_scope[temp]=(resumed,'dynamic');next_mutable[temp]=False
                                            if target[0]=='declaration': source=copy.deepcopy(target[1]);source['declarations'][0]['init']={'type':'Identifier','name':temp};allowed_decls.add(id(source))
                                            else: source={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':target[1],'right':{'type':'Identifier','name':temp}}}
                                            continued.extend(statements([source],next_scope,next_mutable,depth+1));next_scope.pop(temp,None);next_mutable.pop(temp,None)
                                    continued.extend(lower_generator_sequence(sequence[index+1:],next_scope,next_mutable,loop_context))
                                definitions.append({'op':'function','id':continuation,'params':params,'returns':{'kind':'dynamic'},'body':continued});region.append({'op':('jsAsyncGeneratorYieldStar' if candidate.get('delegate') else 'jsAsyncGeneratorYield') if is_async_generator else 'jsGeneratorYieldStar' if candidate.get('delegate') else 'jsGeneratorYield','value':value,'callee':continuation,'captures':captures});return region
                            if generator_has_boundary(loop_context) and kind in ('ExpressionStatement','ReturnStatement','ThrowStatement'):
                                expr=statement.get('expression') if kind=='ExpressionStatement' else statement.get('argument')
                                if kind=='ExpressionStatement' and expr.get('type')=='AssignmentExpression':
                                    value=generator_for_of_operand(expr['right'],active_scope,region,loop_context);temp='@generator-for-of-value:'+ident();active_scope[temp]=(value,'dynamic');active_mutable[temp]=False;source={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':expr['left'],'right':{'type':'Identifier','name':temp}}};region.extend(statements([source],active_scope,active_mutable,depth+1));active_scope.pop(temp,None);active_mutable.pop(temp,None)
                                else:
                                    value=generator_for_of_operand(expr,active_scope,region,loop_context)
                                    if kind in ('ReturnStatement','ThrowStatement'): region.extend(generator_complete(active_scope,loop_context,'return' if kind=='ReturnStatement' else 'throw',value));return region
                                continue
                            if is_async_generator and kind=='VariableDeclaration':
                                declaration=statement['declarations'][0];name=declaration['id']['name']
                                if name in active_scope: fail('UNSUPPORTED_FEATURE','JavaScript async generator declaration shadow')
                                initial=declaration.get('init')
                                if initial is None: value=ident();region.append({'op':'jsUndefined','id':value})
                                else: value,value_kind=expression(initial,region,active_scope,depth+1);value=dynamic_value(value,value_kind,region)
                                active_scope[name]=(value,'dynamic');active_mutable[name]=statement['kind']=='let';continue
                            if is_async_generator and kind=='ExpressionStatement' and statement.get('expression',{}).get('type') in ('AssignmentExpression','UpdateExpression'):
                                async_generator_assign(statement['expression'],active_scope,active_mutable,region);continue
                            if is_async_generator and kind in ('ExpressionStatement','ReturnStatement','ThrowStatement'):
                                expr=statement.get('expression') if kind=='ExpressionStatement' else statement.get('argument')
                                if expr is None: value=ident();region.append({'op':'jsUndefined','id':value})
                                else: value,value_kind=expression(expr,region,active_scope,depth+1);value=dynamic_value(value,value_kind,region)
                                if kind in ('ReturnStatement','ThrowStatement'): region.append({'op':'return' if kind=='ReturnStatement' else 'jsThrow','value':value});return region
                                continue
                            if kind=='VariableDeclaration' and len(statement.get('declarations',[]))==1 and statement['declarations'][0].get('id',{}).get('name') in generator_loop_names and statement['declarations'][0].get('init') is not None:
                                source=copy.deepcopy(statement);init=source['declarations'][0]['init'];initial,initial_kind=expression(init,region,active_scope,depth+1)
                                if initial_kind=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':initial});initial,initial_kind=converted,'f64'
                                temp='@generator-initial:'+ident();active_scope[temp]=(initial,initial_kind);active_mutable[temp]=False;source['declarations'][0]['init']={'type':'Identifier','name':temp};allowed_decls.add(id(source));region.extend(statements([source],active_scope,active_mutable,depth+1));active_scope.pop(temp,None);active_mutable.pop(temp,None)
                            else: region.extend(statements([statement],active_scope,active_mutable,depth+1))
                            if kind in ('ReturnStatement','ThrowStatement'): return region
                        if nested_context is not None: region.append({'op':generator_continue_op,'callee':nested_context['normal'],'args':[active_scope[name][0] for name in nested_context['names']]});return region
                        if loop_context is not None: region.extend(generator_loop_transfer(active_scope,active_mutable,loop_context,True));return region
                        undefined=ident();region.extend([{'op':'jsUndefined','id':undefined},{'op':'return','value':undefined}]);return region
                    body=lower_generator_sequence(gen_items,generator_scope,arrow_mutable)
                elif items is None:
                    body=[];value,kind=expression(body_node,body,local,depth+1);value=dynamic_value(value,kind,body);body.append({'op':'return','value':value})
                else:
                    fn_strict=fn_strict or bool(items and items[0].get('directive')=='use strict');items=items[1:] if items and items[0].get('directive')=='use strict' else items
                    allowed_decls={id(item) for item in items if item.get('type')=='VariableDeclaration'}
                    hoisted=[];hoisted_cells={}
                    forward_lexical_cells(items,local,arrow_mutable,hoisted)
                    if len(local_function_names)!=len(local_function_nodes): fail('UNSUPPORTED_FEATURE','duplicate JavaScript function declarations')
                    for declaration in local_function_nodes:
                        name=declaration.get('id',{}).get('name')
                        if not isinstance(name,str) or not name or name in local or name in local_lexicals or name in signatures and not standalone_realm: fail('UNSUPPORTED_FEATURE','JavaScript function declaration binding')
                        length=ident();index=ident();cell=ident();hoisted.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length}]);local[name]=(cell,'cell:dynamic');arrow_mutable[name]=True;hoisted_cells[name]=(cell,index)
                    for declaration in local_function_nodes:
                        name=declaration['id']['name'];function_node=dict(declaration,type='FunctionExpression',id=None,_inferredName=name);value,kind=expression(function_node,hoisted,local,depth+1)
                        if kind!='dynamic': fail('INVALID_PROGRAM','JavaScript function declaration value')
                        cell,index=hoisted_cells[name];hoisted.append({'op':'arrayStore','array':cell,'index':index,'value':value})
                    body=hoisted+statements([item for item in items if item.get('type')!='FunctionDeclaration'],local,arrow_mutable,depth+1)
                    def terminates(ops):
                        if not ops:return False
                        last=ops[-1]
                        return last.get('op') in ('return','returnUnit','throw','throwValue') or last.get('op')=='if' and terminates(last['then']) and terminates(last['else'])
                    if not terminates(body):
                        undefined=ident();body.extend([{'op':'jsUndefined','id':undefined},{'op':'return','value':undefined}])
            finally: returns,allowed_decls,fn_strict,mutable,captured_mutables,lexical_names=previous_returns,previous_decls,previous_strict,previous_mutable,previous_captures,previous_lexicals
            if is_generator and generator_prepared:
                definitions.append({'op':'function','id':generator_body_id,'params':generator_body_params,'returns':{'kind':'dynamic'},'body':body});thunk=ident();body=prologue+[{'op':'jsGeneratorBodyNew','id':thunk,'callee':generator_body_id,'captures':generator_body_captures},{'op':'return','value':thunk}]
            else: body=prologue+body
            definitions.append({'op':'function','id':fid,'params':arguments,'returns':descriptor('dynamic'),'body':body})
            function=ident();captures=[value for _,value,_ in captured]+([self_cell] if self_cell is not None else [])
            creation={'op':('jsAsyncGeneratorFunctionNewPrepared' if generator_prepared else 'jsAsyncGeneratorFunctionNew') if is_async_generator else ('jsGeneratorFunctionNewPrepared' if generator_prepared else 'jsGeneratorFunctionNewVariadic' if variadic else 'jsGeneratorFunctionNew') if is_generator else ('jsAsyncFunctionNewVariadic' if variadic else 'jsAsyncFunctionNew') if is_async else 'jsFunctionNewVariadic' if variadic else 'jsFunctionNewObject','id':function,'callee':fid,'arity':parameter_length if variadic else len(parameters),'captures':captures,'thisMode':'strict' if is_arrow or function_strict or not uses_this else 'sloppy','name':function_name if function_name is not None else node.get('_inferredName','')}
            if not is_async and not is_generator: creation['constructible']=not is_arrow and not node.get('_classMethod',False) and not node.get('_objectMethod',False)
            region.append(creation)
            if not variadic and parameter_length!=len(parameters):
                key,key_box,value,boxed=(ident() for _ in range(4));region.extend([{'op':'text','id':key,'units':list(map(ord,'length'))},{'op':'dynamicBox','id':key_box,'value':key},{'op':'const','id':value,'type':{'kind':'i32'},'value':str(parameter_length)},{'op':'dynamicBox','id':boxed,'value':value},{'op':'jsFunctionOwnDefineData','function':function,'key':key_box,'value':boxed,'writable':False,'enumerable':False,'configurable':True}])
            if self_cell is not None: region.append({'op':'arrayStore','array':self_cell,'index':self_index,'value':function})
            return function,'dynamic'
        if k=='ThisExpression':
            if '@this' not in scope: fail('UNSUPPORTED_FEATURE','JavaScript this binding')
            if scope['@this'][1].startswith('class:'):
                value=ident();region.append({'op':'jsClassThis','id':value});return value,'dynamic'
            return scope['@this']
        if k=='CallExpression' and node.get('callee',{}).get('type')=='MemberExpression' and node['callee'].get('property',{}).get('type')=='PrivateIdentifier':
            member=node['callee'];private_key='@private:'+member['property']['name']
            if private_key not in scope or node.get('optional') or member.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript private call context')
            receiver,receiver_kind=expression(member['object'],region,scope,depth+1);receiver=dynamic_value(receiver,receiver_kind,region);function=ident();region.append({'op':'jsPrivateGet','id':function,'object':receiver,'name':scope[private_key][0]});args=[]
            if any(arg.get('type')=='SpreadElement' for arg in node.get('arguments',[])):
                array_node={'type':'ArrayExpression','elements':node['arguments']};dynamic_literal_ids.add(id(array_node));array,kind=expression(array_node,region,scope,depth+1);array=dynamic_value(array,kind,region);intrinsic,undefined,out=(ident() for _ in range(3));region.extend([{'op':'jsIntrinsicCallable','id':intrinsic,'name':'Reflect.apply'},{'op':'jsUndefined','id':undefined},{'op':'jsCallBuiltin','id':out,'function':intrinsic,'receiver':undefined,'args':[function,receiver,array]}]);return out,'dynamic'
            for arg in node.get('arguments',[]):
                if arg.get('type')=='SpreadElement': fail('UNSUPPORTED_FEATURE','JavaScript private call spread')
                value,kind=expression(arg,region,scope,depth+1);args.append(dynamic_value(value,kind,region))
            out=ident();region.append({'op':'jsCall','id':out,'function':function,'receiver':receiver,'args':args});return out,'dynamic'
        if k=='MemberExpression' and node.get('property',{}).get('type')=='PrivateIdentifier':
            private_key='@private:'+node['property']['name']
            if private_key not in scope or node.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript private property context')
            obj,kind=expression(node['object'],region,scope,depth+1);obj=dynamic_value(obj,kind,region);result=ident();region.append({'op':'jsPrivateGet','id':result,'object':obj,'name':scope[private_key][0]});return result,'dynamic'
        if k=='BinaryExpression' and node.get('operator')=='in' and node.get('left',{}).get('type')=='PrivateIdentifier':
            private_key='@private:'+node['left']['name']
            if private_key not in scope: fail('UNSUPPORTED_FEATURE','JavaScript private brand context')
            obj,kind=expression(node['right'],region,scope,depth+1);obj=dynamic_value(obj,kind,region);result=ident();region.append({'op':'jsPrivateHas','id':result,'object':obj,'name':scope[private_key][0]});return result,'bool'
        if k=='MemberExpression' and node.get('object',{}).get('type')=='Super':
            if '@home' not in scope or '@this' not in scope or node.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript super property context')
            key,kind=object_property_key(node,region,scope,depth)
            if kind not in ('property','symbol'): key=dynamic_value(key,kind,region)
            receiver,receiver_kind=scope['@this'];receiver=dynamic_value(receiver,receiver_kind,region)
            result=ident();region.append({'op':'jsSuperGet','id':result,'home':scope['@home'][0],'receiver':receiver,'key':key});return result,'dynamic'
        if k=='CallExpression' and node.get('callee',{}).get('type')=='MemberExpression' and node['callee'].get('object',{}).get('type')=='Super':
            if node.get('optional') or '@this' not in scope: fail('UNSUPPORTED_FEATURE','JavaScript super method call')
            function,kind=expression(node['callee'],region,scope,depth+1);receiver,receiver_kind=scope['@this'];receiver=dynamic_value(receiver,receiver_kind,region)
            if any(arg.get('type')=='SpreadElement' for arg in node.get('arguments',[])):
                array_node={'type':'ArrayExpression','elements':node['arguments']};dynamic_literal_ids.add(id(array_node));array,kind=expression(array_node,region,scope,depth+1);array=dynamic_value(array,kind,region);intrinsic,undefined,out=(ident() for _ in range(3));region.extend([{'op':'jsIntrinsicCallable','id':intrinsic,'name':'Reflect.apply'},{'op':'jsUndefined','id':undefined},{'op':'jsCallBuiltin','id':out,'function':intrinsic,'receiver':undefined,'args':[function,receiver,array]}]);return out,'dynamic'
            args=[]
            for arg in node.get('arguments',[]):
                if arg.get('type')=='SpreadElement': fail('UNSUPPORTED_FEATURE','JavaScript super method spread')
                value,value_kind=expression(arg,region,scope,depth+1);args.append(dynamic_value(value,value_kind,region))
            result=ident();region.append({'op':'jsCall','id':result,'function':function,'receiver':receiver,'args':args});return result,'dynamic'
        if k=='CallExpression' and node.get('callee',{}).get('type')=='Super':
            if scope.get('@this',(None,None))[1]!='class:derived' or node.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript super call context')
            if node.get('_forwardSuper'):
                out=ident();region.append({'op':'jsSuperForward','id':out});fields,field_scope=class_field_frames.get(scope['@this'][0],([],{}));emit_instance_fields(fields,region,field_scope,depth+1);return out,'dynamic'
            args=node.get('arguments',[])
            if len(args)>1000: fail('RESOURCE_LIMIT','JavaScript super arguments')
            # GetSuperConstructor precedes every argument evaluation, including
            # expressions that mutate the active constructor's prototype.
            parent=ident();region.append({'op':'jsSuperPrepare','id':parent})
            array_node={'type':'ArrayExpression','elements':args};dynamic_literal_ids.add(id(array_node));array,kind=expression(array_node,region,scope,depth+1);array=dynamic_value(array,kind,region)
            out=ident();region.append({'op':'jsSuperConstructSpread','id':out,'constructor':parent,'args':array});fields,field_scope=class_field_frames.get(scope['@this'][0],([],{}));emit_instance_fields(fields,region,field_scope,depth+1);return out,'dynamic'
        if k=='MetaProperty' and node.get('meta',{}).get('name')=='new' and node.get('property',{}).get('name')=='target':
            if '@newtarget' not in scope: fail('UNSUPPORTED_FEATURE','JavaScript new.target binding')
            return scope['@newtarget']
        if k=='Identifier':
            if standalone_realm and node['name'] in global_bindings and node['name'] in lexical_names and node['name'] not in scope:
                undefined=ident();region.extend([{'op':'jsUndefined','id':undefined},{'op':'throw','type':'javascript.ReferenceError'}]);return undefined,'dynamic'
            if node['name'] not in scope and node['name'] in global_bindings:
                binding=global_bindings[node['name']]
                if 'scriptProperty' in binding:
                    prop=binding['scriptProperty']
                    if binding.get('kind')!='dynamic' or not isinstance(prop,str) or not prop: fail('INVALID_FORMAT','JavaScript script global binding')
                    raw=prop.encode('utf-16-le');obj=ident();key=ident();out=ident();region.extend([{'op':'jsGlobalObject','id':obj},{'op':'text','id':key,'units':[raw[i] | raw[i+1]<<8 for i in range(0,len(raw),2)]}])
                    if not binding.get('scriptInstantiated'):
                        present=ident();missing=ident();region.extend([{'op':'jsObjectHas','id':present,'object':obj,'key':key},{'op':'not','id':missing,'value':present},{'op':'if','condition':missing,'then':[{'op':'throw','type':'javascript.ReferenceError'}],'else':[]}])
                    region.append({'op':'jsObjectGet','id':out,'object':obj,'key':key});return out,'dynamic'
                if 'lexicalFlag' in binding:
                    flag=binding['lexicalFlag']
                    if binding.get('kind')!='dynamic' or not isinstance(flag,str) or not flag: fail('INVALID_FORMAT','JavaScript lexical binding')
                    ready=ident();missing=ident();region.extend([{'op':'globalLoad','id':ready,'name':flag,'type':{'kind':'bool'}},{'op':'not','id':missing,'value':ready},{'op':'if','condition':missing,'then':[{'op':'throw','type':'javascript.ReferenceError'}],'else':[]}])
                out=ident();region.append({'op':'globalLoad','id':out,'name':binding['name'],'type':descriptor(binding['kind'])});return out,binding['kind']
            if node['name'] in ('globalThis','NaN','Infinity') and node['name'] not in scope and unshadowed_builtin(node['name'],scope):
                obj=ident();key=ident();present=ident();missing=ident();out=ident();region.extend([{'op':'jsGlobalObject','id':obj},{'op':'text','id':key,'units':list(map(ord,node['name']))},{'op':'jsObjectHas','id':present,'object':obj,'key':key},{'op':'not','id':missing,'value':present},{'op':'if','condition':missing,'then':[{'op':'throw','type':'javascript.ReferenceError'}],'else':[]},{'op':'jsObjectGet','id':out,'object':obj,'key':key}]);return out,'dynamic'
            if node['name']=='arguments' and node['name'] not in scope and '@argumentsObject' in scope: return scope['@argumentsObject']
            if node['name']=='undefined' and node['name'] not in scope and unshadowed_builtin('undefined',scope):
                out=ident();region.append({'op':'jsUndefined','id':out});return out,'dynamic'
            if node['name'] not in scope: fail('UNRESOLVED_BINDING','JavaScript variable')
            value,kind=scope[node['name']]
            if kind=='param:tdz':
                undefined=ident();region.extend([{'op':'jsUndefined','id':undefined},{'op':'throw','type':'javascript.ReferenceError'}]);return undefined,'dynamic'
            if kind.startswith('cell:'):
                if kind in ('cell:tdz-let','cell:tdz-const'): guard_lexical_cell(region,value)
                element='dynamic' if kind in ('cell:tdz-let','cell:tdz-const') else kind[5:]
                index=ident();result=ident();region.extend([{'op':'const','id':index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':result,'array':value,'index':index}]);return array_unbox(result,element,region),element
            return value,kind
        if k=='Literal':
            if 'regex' in node:
                regex=node['regex']
                if not isinstance(regex,dict) or not isinstance(regex.get('pattern'),str) or not isinstance(regex.get('flags'),str): fail('INVALID_FORMAT','JavaScript regular expression literal')
                raw=regex['pattern'].encode('utf-16-le','surrogatepass')
                if len(raw)>2000000: fail('RESOURCE_LIMIT','JavaScript regular expression literal')
                out=ident();region.append({'op':'jsRegExpNew','id':out,'pattern':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)],'flags':regex['flags']});return out,'dynamic'
            x=node.get('value')
            if 'bigint' in node:
                value=node['bigint']
                if not isinstance(value,str) or not re.fullmatch(r'(0|[1-9][0-9]*)',value): fail('INVALID_FORMAT','JavaScript BigInt literal')
                if len(value)>4096: fail('RESOURCE_LIMIT','JavaScript BigInt literal')
                out=ident();region.append({'op':'const','id':out,'type':{'kind':'bigint'},'value':value});return out,'bigint'
            if x is None and node.get('raw')=='null':
                out=ident();region.append({'op':'jsNull','id':out});return out,'dynamic'
            if isinstance(x,str):
                raw=x.encode('utf-16-le','surrogatepass')
                if len(raw)>2000000: fail('RESOURCE_LIMIT','JavaScript string literal')
                out=ident();region.append({'op':'text','id':out,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]});return out,'text'
            if type(x) is bool: kind='bool'
            elif type(x) is int and 0<=x<(1<<31): kind='i32'
            elif type(x) in (int,float):
                try: number=float(x)
                except (OverflowError,ValueError): fail('UNSUPPORTED_FEATURE','JavaScript numeric literal')
                if not math.isfinite(number): fail('UNSUPPORTED_FEATURE','JavaScript nonfinite literal')
                out=ident();region.append({'op':'f64','id':out,'bits':struct.pack('>d',number).hex()});return out,'f64'
            else: fail('UNSUPPORTED_FEATURE','JavaScript literal')
            out=ident();region.append({'op':'const','id':out,'type':{'kind':kind},'value':x if kind=='bool' else str(x)});return out,kind
        if k=='ObjectExpression':
            properties=node.get('properties')
            if not isinstance(properties,list) or len(properties)>4096: fail('UNSUPPORTED_FEATURE','JavaScript object literal')
            def proto_property(prop):
                key=prop.get('key',{})
                return prop.get('type')=='Property' and prop.get('kind')=='init' and not prop.get('method') and not prop.get('computed') and not prop.get('shorthand') and (key.get('name') if key.get('type')=='Identifier' else key.get('value') if key.get('type')=='Literal' else None)=='__proto__'
            prototype=[p for p in properties if proto_property(p)]
            null_prototype=bool(len(prototype)==1 and prototype[0].get('value',{}).get('type')=='Literal' and prototype[0]['value'].get('raw')=='null')
            default_prototype=bool(len(prototype)==1 and not null_prototype) or not prototype and (not properties or returns=='dynamic' or id(node) in dynamic_literal_ids or any(p.get('type')=='SpreadElement' or p.get('computed') or p.get('kind') in ('get','set') or p.get('method') or p.get('value',{}).get('type') in ('ArrowFunctionExpression','FunctionExpression') for p in properties))
            if null_prototype or default_prototype:
                obj=ident();region.append({'op':'jsObjectNew','id':obj});accessors=any(prop.get('kind') in ('get','set') or prop.get('method') for prop in properties)
                if default_prototype:
                    parent=ident();boxed=ident();region.extend([{'op':'jsObjectDefaultPrototype','id':parent},{'op':'dynamicBox','id':boxed,'value':parent},{'op':'jsObjectSetPrototype','object':obj,'prototype':boxed}])
                for prop in properties:
                    if prototype and prop is prototype[0]:
                        if not null_prototype:
                            value,vt=expression(prop['value'],region,scope,depth+1)
                            if vt=='jsobject': region.append({'op':'jsObjectSetPrototype','object':obj,'prototype':dynamic_value(value,vt,region)})
                            elif vt in ('bool','i32','text') or vt=='dynamic' and nullish_literal(prop['value'],scope): pass
                            elif vt=='dynamic': region.append({'op':'jsObjectSetLiteralPrototype','object':obj,'prototype':value})
                            else: fail('UNSUPPORTED_FEATURE','JavaScript literal prototype value')
                        continue
                    if prop.get('type')=='SpreadElement':
                        source=prop.get('argument',{});value,vt=expression(source,region,scope,depth+1)
                        if vt=='dynamic':
                            is_null,is_undefined,non_null,boxed=(ident() for _ in range(4))
                            region.extend([{'op':'dynamicIs','id':is_null,'value':value,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':is_undefined,'value':value,'type':{'kind':'jsundefined'}},{'op':'eq','id':non_null,'left':is_null,'right':is_undefined}])
                            copied=[{'op':'jsToObject','id':boxed,'value':value}];copy_object_excluding(obj,boxed,[],copied)
                            region.append({'op':'if','condition':non_null,'then':copied,'else':[]});continue
                        if vt in ('bool','i32'): continue
                        if vt=='text': copy_text_data(obj,value,region,define=accessors or default_prototype);continue
                        if vt.startswith('array:'): copy_array_data(obj,value,vt.split(':')[1],region,define=accessors or default_prototype);continue
                        if vt!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript object spread operand')
                        copy_object_data(obj,value,region,define=accessors or default_prototype)
                        continue
                    if prop.get('type')!='Property' or prop.get('kind') not in ('init','get','set'): fail('UNSUPPORTED_FEATURE','JavaScript dynamic object property form')
                    key_node=prop.get('key',{})
                    symbol=prop.get('computed') and iterator_symbol(key_node,scope)
                    arbitrary_symbol=False;dynamic_property=False
                    if symbol: key=None
                    elif prop.get('computed'):
                        key,kt=expression(key_node,region,scope,depth+1)
                        arbitrary_symbol=kt=='symbol'
                        dynamic_property=kt=='dynamic'
                        if dynamic_property:
                            converted=ident();region.append({'op':'jsToPropertyKeyValue','id':converted,'value':key});key=converted
                        elif not arbitrary_symbol: key=property_key_value(key,kt,region)
                    else:
                        name=key_node.get('name') if key_node.get('type')=='Identifier' else key_node.get('value') if key_node.get('type')=='Literal' else None
                        if type(name) is int and 0<=name<1<<31: name=str(name)
                        if not isinstance(name,str): fail('UNSUPPORTED_FEATURE','JavaScript object property key coercion')
                        raw=name.encode('utf-16-le','surrogatepass');key=ident();region.append({'op':'text','id':key,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]})
                    if prop.get('method'):
                        method=prop.get('value',{});parameters=method.get('params',[]);items=method.get('body',{}).get('body',[])
                        if prop['kind']!='init' or method.get('type')!='FunctionExpression' or method.get('async') or method.get('generator') or len(parameters)>64 or any(p.get('type')!='Identifier' for p in parameters) or len({p['name'] for p in parameters})!=len(parameters): fail('UNSUPPORTED_FEATURE','JavaScript object method body')
                        pending=[items];uses_this=False
                        while pending:
                            candidate=pending.pop()
                            if isinstance(candidate,list): pending.extend(candidate);continue
                            if not isinstance(candidate,dict): continue
                            if candidate.get('type')=='ThisExpression': uses_this=True
                            if candidate.get('type') in ('ThrowStatement','FunctionDeclaration') or candidate.get('type')=='Property' and (candidate.get('method') or candidate.get('kind') in ('get','set')): fail('UNSUPPORTED_FEATURE','nested JavaScript method construct')
                            pending.extend(candidate.values())
                        dynamic_receiver=has_define_property and uses_this
                        method_strict=fn_strict or bool(items and items[0].get('directive')=='use strict')
                        if items and items[0].get('directive')=='use strict': items=items[1:]
                        receiver_kind='dynamic' if dynamic_receiver else 'jsobject'
                        receiver=ident();fid=ident();local={'@this':(receiver,receiver_kind)};arguments=[{'id':receiver,'type':descriptor(receiver_kind)}];shadowed={p['name'] for p in parameters}
                        for param in parameters:
                            pid=ident();local[param['name']]=(pid,'dynamic');arguments.append({'id':pid,'type':descriptor('dynamic')})
                        captured=[(name,value,kind) for name,(value,kind) in scope.items() if name not in shadowed and name not in ('@this','@newtarget') and not (name.startswith('@arguments') or name.startswith('@argmap:') or name.startswith('@arglive:')) and (mutable.get(name) is False or kind.startswith('cell:'))]
                        if len(captured)>64: fail('RESOURCE_LIMIT','JavaScript method capture limit')
                        for name,value,kind in captured:
                            pid=ident();local[name]=(pid,kind);arguments.append({'id':pid,'type':descriptor(kind)})
                        method_mutable={name:True for name in shadowed};method_mutable.update({name:kind.startswith('cell:') and kind!='cell:tdz-const' for name,_,kind in captured});method_mutable['@this']=False
                        method_lexicals={decl.get('id',{}).get('name') for item in items if item.get('type')=='VariableDeclaration' and item.get('kind') in ('let','const') for decl in item.get('declarations',[]) if decl.get('id',{}).get('type')=='Identifier'}
                        method_lets={decl.get('id',{}).get('name') for item in items if item.get('type')=='VariableDeclaration' and item.get('kind')=='let' for decl in item.get('declarations',[]) if decl.get('id',{}).get('type')=='Identifier'}
                        method_nested={name for name in shadowed|method_lets if captures_name(items,name)};method_prologue=[]
                        for name in shadowed & method_nested:
                            value,_=local[name];length,index,cell=(ident() for _ in range(3));method_prologue.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':index,'value':value}]);local[name]=(cell,'cell:dynamic')
                        previous_returns,previous_decls,previous_strict,previous_mutable,previous_captures,previous_lexicals=returns,allowed_decls,fn_strict,mutable,captured_mutables,lexical_names
                        try:
                            returns='dynamic';fn_strict=method_strict;mutable=method_mutable;captured_mutables=method_nested;lexical_names=lexical_names|method_lexicals;allowed_decls={id(item) for item in items if item.get('type')=='VariableDeclaration'}
                            forward_lexical_cells(items,local,method_mutable,method_prologue);body=method_prologue+statements(items,local,method_mutable,depth+1)
                        finally: returns,allowed_decls,fn_strict,mutable,captured_mutables,lexical_names=previous_returns,previous_decls,previous_strict,previous_mutable,previous_captures,previous_lexicals
                        def method_terminates(region):
                            if not region: return False
                            last=region[-1]
                            if last.get('op') in ('return','returnUnit','throw','throwValue'): return True
                            return last.get('op')=='if' and method_terminates(last['then']) and method_terminates(last['else'])
                        if not method_terminates(body):
                            undefined=ident();body.extend([{'op':'jsUndefined','id':undefined},{'op':'return','value':undefined}])
                        definitions.append({'op':'function','id':fid,'params':arguments,'returns':descriptor('dynamic'),'body':body})
                        function=ident();function_op={'op':'jsFunctionNewReceiver' if dynamic_receiver else 'jsFunctionNew','id':function,'callee':fid,'arity':len(parameters),'captures':[value for _,value,_ in captured]};
                        if dynamic_receiver: function_op['thisMode']='strict' if method_strict else 'sloppy'
                        region.append(function_op);region.append({'op':'jsObjectDefineIteratorSymbol' if has_symbol_accessor else 'jsObjectSetIteratorSymbol','object':obj,'value':function} if symbol else {'op':'jsObjectDefineSymbolData' if arbitrary_symbol else 'jsObjectDefinePropertyData' if dynamic_property else 'jsObjectDefineData','object':obj,'key':key,'value':function})
                    elif prop['kind'] in ('get','set'):
                        try:
                            if symbol or arbitrary_symbol or dynamic_property or has_reflect_receiver: fail('UNSUPPORTED_FEATURE','dynamic accessor requires callable lowering')
                            field=forward_accessor_field(prop)
                        except CoreError as error:
                            if error.code!='UNSUPPORTED_FEATURE': raise
                            accessor_node=prop.get('value',{});mode=prop['kind'];params=accessor_node.get('params',[]);items=accessor_node.get('body',{}).get('body',[])
                            receiver_dynamic=has_reflect_receiver
                            if receiver_dynamic and (symbol or arbitrary_symbol or dynamic_property): fail('UNSUPPORTED_FEATURE','dynamic receiver symbol accessor')
                            this_mode='strict' if fn_strict or any(x.get('directive')=='use strict' for x in items[:1]) else 'sloppy'
                            if items and items[0].get('directive')=='use strict': items=items[1:]
                            if accessor_node.get('type')!='FunctionExpression' or accessor_node.get('async') or accessor_node.get('generator'): fail('UNSUPPORTED_FEATURE','JavaScript callable accessor body')
                            if len(items)!=1 or mode=='get' and items[0].get('type')!='ReturnStatement' or mode=='set' and items[0].get('type')!='ExpressionStatement':
                                if (mode=='get' and params) or (mode=='set' and (len(params)!=1 or params[0].get('type')!='Identifier')): fail('UNSUPPORTED_FEATURE','JavaScript accessor parameters')
                                pending=[items]
                                while pending:
                                    candidate=pending.pop()
                                    if isinstance(candidate,list): pending.extend(candidate);continue
                                    if not isinstance(candidate,dict): continue
                                    if candidate.get('type') in ('ThrowStatement','TryStatement','FunctionDeclaration','ArrowFunctionExpression') or candidate.get('type')=='Property' and (candidate.get('method') or candidate.get('kind') in ('get','set')): fail('UNSUPPORTED_FEATURE','nested JavaScript accessor construct')
                                    pending.extend(candidate.values())
                                receiver=ident();fid=ident();local={'@this':(receiver,'dynamic' if receiver_dynamic else 'jsobject')};arguments=[{'id':receiver,'type':descriptor('dynamic' if receiver_dynamic else 'jsobject')}];shadowed={p['name'] for p in params}
                                for param in params:
                                    pid=ident();local[param['name']]=(pid,'dynamic');arguments.append({'id':pid,'type':descriptor('dynamic')})
                                captured=[(name,value,kind) for name,(value,kind) in scope.items() if name not in shadowed and name not in ('@this','@newtarget') and not (name.startswith('@arguments') or name.startswith('@argmap:') or name.startswith('@arglive:')) and (mutable.get(name) is False or kind.startswith('cell:'))]
                                if len(captured)>64: fail('RESOURCE_LIMIT','JavaScript accessor capture limit')
                                for name,value,kind in captured:
                                    pid=ident();local[name]=(pid,kind);arguments.append({'id':pid,'type':descriptor(kind)})
                                accessor_mutable={name:True for name in shadowed};accessor_mutable.update({name:kind.startswith('cell:') and kind!='cell:tdz-const' for name,_,kind in captured});accessor_mutable['@this']=False
                                previous_returns,previous_decls,previous_strict=returns,allowed_decls,fn_strict
                                try:
                                    returns='dynamic' if mode=='get' else 'unit';fn_strict=this_mode=='strict';allowed_decls={id(item) for item in items if item.get('type')=='VariableDeclaration'};body=statements(items,local,accessor_mutable,depth+1)
                                finally: returns,allowed_decls,fn_strict=previous_returns,previous_decls,previous_strict
                                def accessor_terminates(region):
                                    if not region: return False
                                    last=region[-1]
                                    if last.get('op') in ('return','returnUnit','throw','throwValue'): return True
                                    return last.get('op')=='if' and accessor_terminates(last['then']) and accessor_terminates(last['else'])
                                if not accessor_terminates(body):
                                    if mode=='get':
                                        undefined=ident();body.extend([{'op':'jsUndefined','id':undefined},{'op':'return','value':undefined}])
                                    else: body.append({'op':'returnUnit'})
                                definitions.append({'op':'function','id':fid,'params':arguments,'returns':descriptor('dynamic' if mode=='get' else 'unit'),'body':body})
                                region.append({'op':'jsObjectDefineReceiverAccessor','object':obj,'key':key,'mode':mode,'callee':fid,'captures':[value for _,value,_ in captured],'thisMode':this_mode} if receiver_dynamic else {'op':'jsObjectDefineCallableIteratorAccessor','object':obj,'mode':mode,'callee':fid,'captures':[value for _,value,_ in captured]} if symbol else {'op':'jsObjectDefineCallableSymbolAccessor' if arbitrary_symbol else 'jsObjectDefineCallablePropertyAccessor' if dynamic_property else 'jsObjectDefineCallableAccessor','object':obj,'key':key,'mode':mode,'callee':fid,'captures':[value for _,value,_ in captured]});continue
                            receiver=ident();fid=ident();local={'@this':(receiver,'dynamic' if receiver_dynamic else 'jsobject')};arguments=[{'id':receiver,'type':descriptor('dynamic' if receiver_dynamic else 'jsobject')}];body=[]
                            shadowed={p.get('name') for p in params if p.get('type')=='Identifier'}
                            captured=[(name,value,kind) for name,(value,kind) in scope.items() if name not in shadowed and name not in ('@this','@newtarget') and not (name.startswith('@arguments') or name.startswith('@argmap:') or name.startswith('@arglive:')) and (mutable.get(name) is False or kind.startswith('cell:'))]
                            if len(captured)>64: fail('RESOURCE_LIMIT','JavaScript accessor capture limit')
                            captured_params=[]
                            for name,value,kind in captured:
                                captured_id=ident();local[name]=(captured_id,kind);captured_params.append({'id':captured_id,'type':descriptor(kind)})
                            if mode=='get':
                                if params or items[0].get('type')!='ReturnStatement' or items[0].get('argument') is None: fail('UNSUPPORTED_FEATURE','JavaScript callable getter')
                                value,vt=expression(items[0]['argument'],body,local,depth+1);value=dynamic_value(value,vt,body);body.append({'op':'return','value':value});accessor_returns='dynamic'
                            else:
                                if len(params)!=1 or params[0].get('type')!='Identifier' or items[0].get('type')!='ExpressionStatement': fail('UNSUPPORTED_FEATURE','JavaScript callable setter')
                                parameter=ident();local[params[0]['name']]=(parameter,'dynamic');arguments.append({'id':parameter,'type':descriptor('dynamic')});assignment=items[0].get('expression',{});target=assignment.get('left',{})
                                if assignment.get('type')!='AssignmentExpression' or assignment.get('operator')!='=': fail('UNSUPPORTED_FEATURE','JavaScript callable setter body')
                                if target.get('type')=='Identifier' and target.get('name') in local and local[target['name']][1].startswith('cell:'):
                                    cell,cell_kind=local[target['name']];value,vt=expression(assignment['right'],body,local,depth+1)
                                    if cell_kind=='cell:dynamic': value=dynamic_value(value,vt,body);vt='dynamic'
                                    if vt!=cell_kind[5:]: fail('UNSUPPORTED_FEATURE','JavaScript captured variable type change')
                                    zero=ident();value=array_box(value,vt,body);body.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':cell,'index':zero,'value':value},{'op':'returnUnit'}])
                                else:
                                    if target.get('type')!='MemberExpression' or target.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript callable setter body')
                                    base,bt=expression(target.get('object',{}),body,local,depth+1)
                                    if bt not in ('jsobject','dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript callable setter receiver')
                                    field_key=js_property_key(target,body,local,depth+1);value,vt=expression(assignment['right'],body,local,depth+1);value=dynamic_value(value,vt,body)
                                    if bt=='dynamic':
                                        applied=ident();body.append({'op':'jsPrimitiveSetReceiver','id':applied,'receiver':base,'key':field_key,'value':value})
                                        if this_mode=='strict':
                                            failed=ident();body.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                                    else: body.append({'op':'jsObjectSet','object':base,'key':field_key,'value':value})
                                    body.append({'op':'returnUnit'})
                                accessor_returns='unit'
                            definitions.append({'op':'function','id':fid,'params':arguments+captured_params,'returns':descriptor(accessor_returns),'body':body})
                            region.append({'op':'jsObjectDefineReceiverAccessor','object':obj,'key':key,'mode':mode,'callee':fid,'captures':[value for _,value,_ in captured],'thisMode':this_mode} if receiver_dynamic else {'op':'jsObjectDefineCallableIteratorAccessor','object':obj,'mode':mode,'callee':fid,'captures':[value for _,value,_ in captured]} if symbol else {'op':'jsObjectDefineCallableSymbolAccessor' if arbitrary_symbol else 'jsObjectDefineCallablePropertyAccessor' if dynamic_property else 'jsObjectDefineCallableAccessor','object':obj,'key':key,'mode':mode,'callee':fid,'captures':[value for _,value,_ in captured]})
                        else:
                            raw=field.encode('utf-16-le','surrogatepass');target=ident();region.append({'op':'text','id':target,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]})
                            region.append({'op':'jsObjectDefineForwardAccessor','object':obj,'key':key,'mode':prop['kind'],'field':target})
                    else:
                        if prop['value'].get('type') in ('ArrowFunctionExpression','FunctionExpression'):
                            if prop.get('computed'): fail('UNSUPPORTED_FEATURE','computed JavaScript function name inference')
                            prop['value']['_inferredName']=name
                        if prop['value'].get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(prop['value']))
                        value,vt=expression(prop['value'],region,scope,depth+1);value=dynamic_value(value,vt,region)
                        region.append({'op':'jsObjectDefineIteratorSymbol' if has_symbol_accessor else 'jsObjectSetIteratorSymbol','object':obj,'value':value} if symbol else {'op':'jsObjectDefineSymbolData' if arbitrary_symbol else 'jsObjectDefinePropertyData' if dynamic_property else 'jsObjectDefineData' if accessors or default_prototype else 'jsObjectSet','object':obj,'key':key,'value':value})
                return obj,'jsobject'
            fields={};field_types={}
            for prop in properties:
                key=prop.get('key',{})
                if prop.get('type')!='Property' or prop.get('kind')!='init' or prop.get('method') or prop.get('computed'): fail('UNSUPPORTED_FEATURE','JavaScript object property form')
                name=key.get('name') if key.get('type')=='Identifier' else key.get('value') if key.get('type')=='Literal' else None
                if not isinstance(name,str) or not name or name=='__proto__' or name in fields: fail('UNSUPPORTED_FEATURE','JavaScript object property name')
                try: encoded_name=name.encode('utf-8')
                except UnicodeError: fail('UNSUPPORTED_FEATURE','JavaScript object property Unicode')
                if len(encoded_name)>4096: fail('RESOURCE_LIMIT','JavaScript object property size')
                value,t=expression(prop['value'],region,scope,depth+1)
                if t not in ('i32','bool','text') and not t.startswith(('array:','object:')): fail('UNSUPPORTED_FEATURE','JavaScript object field type')
                fields[name]=value;field_types[name]=t
            shape=tuple(sorted(field_types.items()))
            if shape not in object_shapes:
                cid=ident();object_shapes[shape]=cid;object_fields[cid]=dict(shape)
            cid=object_shapes[shape];result=ident();region.append({'op':'alloc','id':result,'class':cid,'fields':dict(sorted(fields.items()))});return result,'object:'+cid
        if k=='ArrayExpression':
            elements=node.get('elements')
            # Exotic arrays preserve holes, nested object identity and heterogeneous
            # JavaScript values; typed P arrays remain the closed scalar profile.
            def array_literal_kind(item):
                if item is None: return None
                kind=item.get('type')
                if kind=='Literal':
                    value=item.get('value')
                    if type(value) is bool: return 'bool'
                    if type(value) is int and item.get('bigint') is None: return 'i32'
                    if isinstance(value,str) and item.get('bigint') is None: return 'text'
                    return None
                if kind=='Identifier' and item.get('name') in scope:
                    value_kind=scope[item['name']][1]
                    return value_kind if value_kind in ('i32','bool','text') else None
                return None
            literal_kinds={array_literal_kind(x) for x in elements} if isinstance(elements,list) else set()
            dynamic_elements=None in literal_kinds or len(literal_kinds)>1
            if id(node) in dynamic_literal_ids or dynamic_elements:
                if not isinstance(elements,list) or len(elements)>1000000: fail('UNSUPPORTED_FEATURE','JavaScript dynamic array literal')
                if any(x is not None and x.get('type')=='SpreadElement' for x in elements):
                    result=ident();index=ident();one=ident()
                    region.extend([{'op':'jsArrayNew','id':result},{'op':'const','id':index,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}])
                    for item in elements:
                        if item is not None and item.get('type')=='SpreadElement':
                            source=item.get('argument',{})
                            if source.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(source))
                            if source.get('type')=='Identifier' and source.get('name')=='arguments' and 'arguments' not in scope and '@argumentsObject' in scope:
                                obj=ident();region.append({'op':'dynamicUnbox','id':obj,'value':scope['@argumentsObject'][0],'type':{'kind':'jsobject'}});kind='jsobject'
                            else: obj,kind=object_global(*expression(source,region,scope,depth+1),source,region,scope)
                            if kind not in ('jsobject','text','dynamic','bool','i32','bigint','symbol'): fail('UNSUPPORTED_FEATURE','JavaScript array spread iterable type')
                            receiver=dynamic_value(obj,kind,region);method=ident();called=ident();iterator_obj=ident();iterator=ident()
                            if kind!='jsobject':
                                boxed_obj=ident();symbol=ident()
                                region.extend([{'op':'jsToObject','id':boxed_obj,'value':receiver},{'op':'jsSymbolIterator','id':symbol},{'op':'jsObjectGetPropertyReceiver','id':method,'object':boxed_obj,'key':symbol,'receiver':receiver}])
                            else: region.append({'op':'jsObjectGetIteratorSymbol','id':method,'object':obj})
                            region.extend([{'op':'jsCall','id':called,'function':method,'receiver':receiver,'args':[]},{'op':'jsRequireObject','id':iterator_obj,'value':called},{'op':'jsIteratorFromObject','id':iterator,'object':iterator_obj}])
                            current=ident();last=ident();value=ident();done=ident();test=ident();boxed=ident();key=ident();next_index=ident()
                            region.append({'op':'loop','state':[{'id':current,'initial':index,'result':last}],'condition':[{'op':'jsIteratorNext','id':value,'iterator':iterator},{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':test,'value':done}],'test':test,'body':[{'op':'dynamicBox','id':boxed,'value':current},{'op':'jsToPropertyKey','id':key,'value':boxed},{'op':'jsObjectDefineData','object':result,'key':key,'value':value},{'op':'add','id':next_index,'left':current,'right':one}],'next':[next_index]})
                            index=last
                        else:
                            if item is not None:
                                if item.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(item))
                                value,kind=expression(item,region,scope,depth+1);value=dynamic_value(value,kind,region);boxed=ident();key=ident()
                                region.extend([{'op':'dynamicBox','id':boxed,'value':index},{'op':'jsToPropertyKey','id':key,'value':boxed},{'op':'jsObjectDefineData','object':result,'key':key,'value':value}])
                            next_index=ident();region.append({'op':'add','id':next_index,'left':index,'right':one});index=next_index
                    key=ident();boxed=ident();region.extend([{'op':'text','id':key,'units':list(map(ord,'length'))},{'op':'dynamicBox','id':boxed,'value':index},{'op':'jsObjectSet','object':result,'key':key,'value':boxed}])
                    return result,'jsobject'
                result=ident();region.append({'op':'jsArrayNew','id':result})
                for index,item in enumerate(elements):
                    if item is None: continue
                    if item.get('type') in ('ArrayExpression','ObjectExpression'): dynamic_literal_ids.add(id(item))
                    value,kind=expression(item,region,scope,depth+1);value=dynamic_value(value,kind,region);key=ident()
                    region.append({'op':'text','id':key,'units':list(map(ord,str(index)))})
                    region.append({'op':'jsObjectDefineData','object':result,'key':key,'value':value})
                key=ident();length=ident();boxed=ident();region.extend([{'op':'text','id':key,'units':list(map(ord,'length'))},{'op':'const','id':length,'type':{'kind':'i32'},'value':str(len(elements))},{'op':'dynamicBox','id':boxed,'value':length},{'op':'jsObjectSet','object':result,'key':key,'value':boxed}])
                return result,'jsobject'
            if not isinstance(elements,list) or len(elements)>1000000 or any(x is None or x.get('type')=='SpreadElement' for x in elements): fail('UNSUPPORTED_FEATURE','JavaScript array literal')
            values=[expression(x,region,scope,depth+1) for x in elements]
            if any(t not in ('i32','bool','text','dynamic','jsobject') for _,t in values): fail('UNSUPPORTED_FEATURE','JavaScript array element type')
            element=values[0][1] if values and values[0][1] in ('i32','bool','text') and all(t==values[0][1] for _,t in values) else 'dynamic'
            length=ident();array=ident();region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':str(len(values))},{'op':'arrayNew','id':array,'element':{'kind':'dynamic' if element=='text' else element},'length':length}])
            for i,(value,vt) in enumerate(values):
                value=dynamic_value(value,vt,region) if element=='dynamic' else array_box(value,element,region);index=ident();region.extend([{'op':'const','id':index,'type':{'kind':'i32'},'value':str(i)},{'op':'arrayStore','array':array,'index':index,'value':value}])
            return array,'array:'+element+':'+str(len(values))
        if k=='MemberExpression':
            if iterator_symbol(node,scope):
                out=ident();region.append({'op':'jsSymbolIterator','id':out});return out,'symbol'
            if not node.get('computed') and not node.get('optional') and node.get('object',{}).get('type')=='Identifier' and node['object'].get('name')=='Symbol' and unshadowed_builtin('Symbol',scope) and node.get('property',{}).get('name') in JS_WELL_KNOWN_SYMBOL_NAMES:
                out=ident();region.append({'op':'jsSymbolWellKnown','id':out,'name':node['property']['name']});return out,'symbol'
            base=node.get('object',{});prop=node.get('property',{})
            if base.get('type')=='Identifier' and base.get('name')=='arguments' and 'arguments' not in scope:
                if '@argumentsObject' in scope:
                    key_id=arguments_property_key(node,region,scope,depth);obj=ident();result=ident();region.extend([{'op':'dynamicUnbox','id':obj,'value':scope['@argumentsObject'][0],'type':{'kind':'jsobject'}},{'op':'jsObjectGetProperty','id':result,'object':obj,'key':key_id}]);return result,'dynamic'
                index=prop.get('value') if node.get('computed') and prop.get('type')=='Literal' else None
                key='@arguments:'+str(index)
                if node.get('optional') or type(index) is not int or index<0 or key not in scope: fail('UNSUPPORTED_FEATURE','JavaScript arguments object profile')
                return scope[key]
            if not node.get('computed') and not node.get('optional') and base.get('type')=='Identifier' and base.get('name')=='Symbol' and unshadowed_builtin('Symbol',scope) and prop.get('name')=='prototype':
                out=ident();region.append({'op':'jsPrimitivePrototype','id':out,'category':'Symbol'});return out,'jsobject'
            if node.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript optional member')
            if not node.get('computed') and base.get('type')=='Identifier' and base.get('name')=='Object' and unshadowed_builtin('Object',scope) and prop.get('type')=='Identifier' and prop.get('name')=='prototype':
                result=ident();region.append({'op':'jsObjectDefaultPrototype','id':result});return result,'jsobject'
            base_value=object_global(*expression(base,region,scope,depth+1),base,region,scope);value,kind=base_value
            if node.get('computed') is False and prop.get('type')=='Identifier' and prop.get('name')=='length':
                if kind=='text':
                    result=ident();region.append({'op':'length','id':result,'text':value});return result,'i32'
                if kind.startswith('array:'):
                    result=ident();region.append({'op':'arrayLength','id':result,'array':value});return result,'i32'
            if kind=='dynamic':
                if node.get('computed'):
                    raw_key,key_kind=expression(node.get('property',{}),region,scope,depth+1)
                    if key_kind in ('symbol','dynamic','jsobject'):
                        boxed,result=ident(),ident()
                        region.append({'op':'jsPropertyBase','id':boxed,'value':value})
                        if key_kind in ('dynamic','jsobject'):
                            raw_key=dynamic_value(raw_key,key_kind,region);key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':raw_key})
                        else: key=raw_key
                        region.append({'op':'jsObjectGetPropertyReceiver','id':result,'object':boxed,'key':key,'receiver':value})
                        return result,'dynamic'
                    key=property_key_value(raw_key,key_kind,region)
                else: key=js_property_key(node,region,scope,depth)
                result=ident();region.append({'op':'jsPrimitiveGetReceiver' if has_reflect_receiver else 'jsPrimitiveGet','id':result,'value':value,'key':key});return result,'dynamic'
            if kind in ('text','bool','i32') and (node.get('computed') or has_reflect_receiver):
                key=js_property_key(node,region,scope,depth);value=dynamic_value(value,kind,region);result=ident();region.append({'op':'jsPrimitiveGetReceiver' if has_reflect_receiver else 'jsPrimitiveGet','id':result,'value':value,'key':key});return result,'dynamic'
            if kind.startswith('object:'):
                obj,name,t=object_member(node,scope,region,base_value,depth);result=ident();region.append({'op':'load','id':result,'object':obj,'field':name});return result,t
            if kind=='jsobject':
                result=ident()
                if node.get('computed') and iterator_symbol(prop,scope): region.append({'op':'jsObjectGetIteratorSymbol','id':result,'object':value})
                else:
                    key,kt=object_property_key(node,region,scope,depth);region.append({'op':{'symbol':'jsObjectGetSymbol','property':'jsObjectGetProperty','text':'jsObjectGet'}[kt],'id':result,'object':value,'key':key})
                return result,'dynamic'
            array,element,index=array_member(node,scope,region,base_value,depth);result=ident();region.append({'op':'arrayLoad','id':result,'array':array,'index':index});return array_unbox(result,element,region),element
        if k=='UnaryExpression':
            if node['operator']=='typeof':
                argument=node.get('argument',{});name=argument.get('name') if argument.get('type')=='Identifier' else None;binding=global_bindings.get(name,{}) if name not in scope else {}
                if standalone_realm and name in global_bindings and name in lexical_names and name not in scope: binding={}
                if 'scriptProperty' in binding and not binding.get('scriptInstantiated'):
                    raw=binding['scriptProperty'].encode('utf-16-le');obj,key,present=(ident() for _ in range(3));region.extend([{'op':'jsGlobalObject','id':obj},{'op':'text','id':key,'units':[raw[i] | raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'jsObjectHas','id':present,'object':obj,'key':key}])
                    loaded,result,missing=(ident() for _ in range(3));entry,yes,no,out=(ident() for _ in range(4));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':present,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'jsObjectGet','id':loaded,'object':obj,'key':key},{'op':'jsTypeof','id':result,'value':loaded}],'term':{'kind':'yield','value':result}},{'id':no,'params':[],'body':[{'op':'text','id':missing,'units':list(map(ord,'undefined'))}],'term':{'kind':'yield','value':missing}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'text','nullable':False},'entry':entry,'args':[],'blocks':blocks});return out,'text'
                value,kind=expression(node['argument'],region,scope,depth+1)
                if kind=='dynamic':
                    out=ident();region.append({'op':'jsTypeof','id':out,'value':value});return out,'text'
                name={'i32':'number','f64':'number','bigint':'bigint','bool':'boolean','text':'string','symbol':'symbol'}.get(kind)
                if kind=='jsobject' or kind.startswith(('array:','object:')): name='object'
                if name is None: fail('UNSUPPORTED_FEATURE','JavaScript typeof operand')
                out=ident();region.append({'op':'text','id':out,'units':[ord(c) for c in name]});return out,'text'
            if node['operator']=='-' and node['argument'].get('type')=='Literal' and ('bigint' in node['argument'] or type(node['argument'].get('value')) in (int,float)):
                if 'bigint' in node['argument']:
                    value=node['argument']['bigint']
                    if not isinstance(value,str) or not re.fullmatch(r'(0|[1-9][0-9]*)',value): fail('INVALID_FORMAT','JavaScript BigInt literal')
                    if len(value)>4096: fail('RESOURCE_LIMIT','JavaScript BigInt literal')
                    out=ident();region.append({'op':'const','id':out,'type':{'kind':'bigint'},'value':value if value=='0' else '-'+value});return out,'bigint'
                x=node['argument'].get('value')
                if type(x) is int and 1<=x<=1<<31:
                    out=ident();region.append({'op':'const','id':out,'type':{'kind':'i32'},'value':str(-x)});return out,'i32'
                if type(x) not in (int,float): fail('UNSUPPORTED_FEATURE','JavaScript negative number')
                try: number=-float(x)
                except (OverflowError,ValueError): fail('UNSUPPORTED_FEATURE','JavaScript negative number')
                if not math.isfinite(number): fail('UNSUPPORTED_FEATURE','JavaScript nonfinite literal')
                out=ident();region.append({'op':'f64','id':out,'bits':struct.pack('>d',number).hex()});return out,'f64'
            if standalone_realm and node['operator']=='-' and node.get('argument',{}).get('type')=='Identifier' and node['argument'].get('name')=='Infinity' and unshadowed_builtin('Infinity',scope):
                value,kind=expression(node['argument'],region,scope,depth+1);value=dynamic_value(value,kind,region);number,out=(ident() for _ in range(2));region.extend([{'op':'jsNumberToF64','id':number,'value':value},{'op':'f64Neg','id':out,'value':number}]);return out,'f64'
            if node['operator']=='+' and numeric_coercion=='extended':
                value,t=expression(node['argument'],region,scope,depth+1);value=dynamic_value(value,t,region)
                out=ident();region.append({'op':'jsToNumber','id':out,'value':value});return out,'f64'
            if node['operator']=='-':
                value,t=expression(node['argument'],region,scope,depth+1)
                if numeric_coercion=='extended' and t in ('dynamic','text','bool','jsobject','symbol'):
                    value=dynamic_value(value,t,region);numeric=ident();is_big=ident();region.extend([{'op':'jsToNumeric','id':numeric,'value':value},{'op':'dynamicIs','id':is_big,'value':numeric,'type':{'kind':'bigint'}}])
                    entry,big,number=(ident() for _ in range(3));a,zero,negative,boxed_big,b,neg_number,boxed_number=(ident() for _ in range(7))
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_big,'trueTarget':big,'trueArgs':[],'falseTarget':number,'falseArgs':[]}},{'id':big,'params':[],'body':[{'op':'dynamicUnbox','id':a,'value':numeric,'type':{'kind':'bigint'}},{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'sub','id':negative,'left':zero,'right':a},{'op':'dynamicBox','id':boxed_big,'value':negative}],'term':{'kind':'yield','value':boxed_big}},{'id':number,'params':[],'body':[{'op':'dynamicUnbox','id':b,'value':numeric,'type':{'kind':'f64'}},{'op':'f64Neg','id':neg_number,'value':b},{'op':'dynamicBox','id':boxed_number,'value':neg_number}],'term':{'kind':'yield','value':boxed_number}}]
                    blocks.sort(key=lambda block:block['id']);out=ident();region.append({'op':'cfg','id':out,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});return out,'dynamic'
                if t in ('i32','f64'):
                    if t=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value=converted
                    out=ident();region.append({'op':'f64Neg','id':out,'value':value});return out,'f64'
                if t!='bigint': fail('UNSUPPORTED_FEATURE','JavaScript negation operand')
                zero=ident();out=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'sub','id':out,'left':zero,'right':value}]);return out,'bigint'
            if node['operator']=='~':
                value,t=expression(node['argument'],region,scope,depth+1)
                if numeric_coercion=='extended' and t not in ('i32','bigint'):
                    value=dynamic_value(value,t,region);numeric=ident();is_big=ident();region.extend([{'op':'jsToNumeric','id':numeric,'value':value},{'op':'dynamicIs','id':is_big,'value':numeric,'type':{'kind':'bigint'}}])
                    entry,big,number=(ident() for _ in range(3));a,b,i,boxed_big,boxed_number=(ident() for _ in range(5))
                    bigbody=[{'op':'dynamicUnbox','id':a,'value':numeric,'type':{'kind':'bigint'}}];bigvalue=bit_not(bigbody,ident,a,'bigint');bigbody.append({'op':'dynamicBox','id':boxed_big,'value':bigvalue})
                    numberbody=[{'op':'dynamicUnbox','id':b,'value':numeric,'type':{'kind':'f64'}},{'op':'jsToInt32','id':i,'value':b}];numbervalue=bit_not(numberbody,ident,i,'i32');numberbody.append({'op':'dynamicBox','id':boxed_number,'value':numbervalue})
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_big,'trueTarget':big,'trueArgs':[],'falseTarget':number,'falseArgs':[]}},{'id':big,'params':[],'body':bigbody,'term':{'kind':'yield','value':boxed_big}},{'id':number,'params':[],'body':numberbody,'term':{'kind':'yield','value':boxed_number}}]
                    blocks.sort(key=lambda block:block['id']);out=ident();region.append({'op':'cfg','id':out,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});return out,'dynamic'
                if t not in ('i32','bigint'): fail('UNSUPPORTED_FEATURE','JavaScript bitwise operand')
                return bit_not(region,ident,value,t),t
            if node['operator']=='!':
                value,t=expression(node['argument'],region,scope,depth+1);value=truthy(value,t,region)
                out=ident();region.append({'op':'not','id':out,'value':value});return out,'bool'
            if node['operator']=='delete' and node.get('argument',{}).get('type')=='MemberExpression':
                target=node['argument'];base=target.get('object',{})
                if base.get('type')=='Identifier' and base.get('name')=='arguments' and 'arguments' not in scope and '@argumentsObject' in scope:
                    key=arguments_property_key(target,region,scope,depth);obj=ident();out=ident();region.extend([{'op':'dynamicUnbox','id':obj,'value':scope['@argumentsObject'][0],'type':{'kind':'jsobject'}},{'op':'jsObjectDeleteProperty','id':out,'object':obj,'key':key}])
                    if fn_strict:
                        failed=ident();region.extend([{'op':'not','id':failed,'value':out},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                    return out,'bool'
                obj,kind=expression(target['object'],region,scope,depth+1)
                if kind=='dynamic' and not target.get('optional'):
                    if target.get('computed'): raw_key,key_kind=expression(target.get('property',{}),region,scope,depth+1)
                    else: raw_key,key_kind=js_property_key(target,region,scope,depth),'text'
                    boxed=ident();region.append({'op':'jsPropertyBase','id':boxed,'value':obj})
                    raw_key=dynamic_value(raw_key,key_kind,region);key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':raw_key})
                    out=ident();region.append({'op':'jsObjectDeleteProperty','id':out,'object':boxed,'key':key})
                    if fn_strict:
                        failed=ident();region.extend([{'op':'not','id':failed,'value':out},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                    return out,'bool'
                if kind!='jsobject' or target.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript delete target')
                out=ident()
                if target.get('computed') and iterator_symbol(target.get('property',{}),scope): region.append({'op':'jsObjectDeleteIteratorSymbol','id':out,'object':obj})
                else:
                    key,kt=object_property_key(target,region,scope,depth);region.append({'op':{'symbol':'jsObjectDeleteSymbol','property':'jsObjectDeleteProperty','text':'jsObjectDelete'}[kt],'id':out,'object':obj,'key':key})
                if fn_strict:
                    failed=ident();region.extend([{'op':'not','id':failed,'value':out},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                return out,'bool'
        if k=='LogicalExpression' and node.get('operator') in ('&&','||','??'):
            left,lt=expression(node['left'],region,scope,depth+1)
            if node['operator']=='??':
                condition=ident()
                if lt=='dynamic':
                    is_null,is_undefined,equal=(ident() for _ in range(3));region.extend([{'op':'dynamicIs','id':is_null,'value':left,'type':{'kind':'jsnull'}},{'op':'dynamicIs','id':is_undefined,'value':left,'type':{'kind':'jsundefined'}},{'op':'eq','id':equal,'left':is_null,'right':is_undefined},{'op':'not','id':condition,'value':equal}])
                else: region.append({'op':'const','id':condition,'type':{'kind':'bool'},'value':False})
            else: condition=truthy(left,lt,region)
            right_region=[];right,rt=expression(node['right'],right_region,scope,depth+1)
            if lt!=rt:
                left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,right_region);lt='dynamic'
            entry=ident();yes=ident();no=ident();out=ident();take_right=node['operator'] in ('&&','??')
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':right_region if take_right else [],'term':{'kind':'yield','value':right if take_right else left}},
                    {'id':no,'params':[],'body':[] if take_right else right_region,'term':{'kind':'yield','value':left if take_right else right}}]
            blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':descriptor(lt),'entry':entry,'args':[],'blocks':blocks});return out,lt
        if k=='ConditionalExpression':
            condition,t=expression(node['test'],region,scope,depth+1)
            condition=truthy(condition,t,region)
            yes_region=[];yes_value,yes_type=expression(node['consequent'],yes_region,scope,depth+1)
            no_region=[];no_value,no_type=expression(node['alternate'],no_region,scope,depth+1)
            if yes_type!=no_type:
                yes_value=dynamic_value(yes_value,yes_type,yes_region);no_value=dynamic_value(no_value,no_type,no_region);yes_type='dynamic'
            if yes_type.startswith(('array:','object:')): fail('UNSUPPORTED_FEATURE','JavaScript conditional type')
            entry=ident();yes=ident();no=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':yes_region,'term':{'kind':'yield','value':yes_value}},
                    {'id':no,'params':[],'body':no_region,'term':{'kind':'yield','value':no_value}}]
            blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':descriptor(yes_type),'entry':entry,'args':[],'blocks':blocks});return out,yes_type
        if k=='BinaryExpression':
            operator=node['operator']
            if operator=='instanceof':
                left,lt=expression(node['left'],region,scope,depth+1)
                right,rt=expression(node['right'],region,scope,depth+1)
                left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,region)
                out=ident();region.append({'op':'jsInstanceOf','id':out,'left':left,'right':right});return out,'bool'
            if operator=='in':
                if iterator_symbol(node['left'],scope):
                    obj,ot=expression(node['right'],region,scope,depth+1)
                    if ot!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript symbol in receiver')
                    out=ident();region.append({'op':'jsObjectHasIteratorSymbol','id':out,'object':obj});return out,'bool'
                key,kt=expression(node['left'],region,scope,depth+1);obj,ot=expression(node['right'],region,scope,depth+1)
                if ot=='dynamic':
                    # The RHS must already be an object; unlike property access,
                    # `in` never boxes primitives.  Coerce the key only after
                    # this check, preserving observable evaluation order.
                    key=dynamic_value(key,kt,region)
                    object_test,function_type,function_name,function_test,dummy=(ident() for _ in range(5))
                    region.extend([{'op':'dynamicIs','id':object_test,'value':obj,'type':{'kind':'jsobject'}},{'op':'jsTypeof','id':function_type,'value':obj},{'op':'text','id':function_name,'units':list(map(ord,'function'))},{'op':'textEquals','id':function_test,'left':function_type,'right':function_name},{'op':'const','id':dummy,'type':{'kind':'bool'},'value':False}])
                    entry,check_function,valid,invalid=(ident() for _ in range(4))
                    base,converted,result=(ident() for _ in range(3))
                    body=[{'op':'jsPropertyBase','id':base,'value':obj},{'op':'jsToPropertyKeyValue','id':converted,'value':key},{'op':'jsObjectHasProperty','id':result,'object':base,'key':converted}]
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':object_test,'trueTarget':valid,'trueArgs':[],'falseTarget':check_function,'falseArgs':[]}},{'id':check_function,'params':[],'body':[],'term':{'kind':'branch','condition':function_test,'trueTarget':valid,'trueArgs':[],'falseTarget':invalid,'falseArgs':[]}},{'id':valid,'params':[],'body':body,'term':{'kind':'yield','value':result}},{'id':invalid,'params':[],'body':[{'op':'throw','type':'javascript.TypeError'}],'term':{'kind':'yield','value':dummy}}]
                    blocks.sort(key=lambda block:block['id']);out=ident();region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
                if ot in ('i32','f64','bigint','bool','text','symbol'):
                    # Both operands have already been evaluated; the key must
                    # not be converted when the right operand is primitive.
                    out=ident();region.extend([{'op':'const','id':out,'type':{'kind':'bool'},'value':False},{'op':'throw','type':'javascript.TypeError'}]);return out,'bool'
                if ot!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript in operands')
                if kt=='symbol':
                    out=ident();region.append({'op':'jsObjectHasSymbol','id':out,'object':obj,'key':key});return out,'bool'
                if kt=='dynamic':
                    converted=ident();out=ident();region.extend([{'op':'jsToPropertyKeyValue','id':converted,'value':key},{'op':'jsObjectHasProperty','id':out,'object':obj,'key':converted}]);return out,'bool'
                key=property_key_value(key,kt,region)
                out=ident();region.append({'op':'jsObjectHas','id':out,'object':obj,'key':key});return out,'bool'
            if numeric_coercion=='extended' and operator in ('&','|','^','<<','>>','>>>'):
                left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
                return dynamic_bitwise(dynamic_value(left,lt,region),dynamic_value(right,rt,region),operator,region),'dynamic'
            if operator=='|' and node['right'].get('type')=='Literal' and type(node['right'].get('value')) is int and node['right']['value']==0 and node['left'].get('type')=='BinaryExpression' and node['left'].get('operator') in ('+','-'):
                inner=node['left']
                if inner.get('type')!='BinaryExpression' or inner['operator'] not in ('+','-'): fail('UNSUPPORTED_FEATURE','JavaScript ToInt32 operation')
                left,lt=expression(inner['left'],region,scope,depth+1);right,rt=expression(inner['right'],region,scope,depth+1)
                if lt!='i32' or rt!='i32': fail('INVALID_PROGRAM','JavaScript arithmetic types')
                out=ident();region.append({'op':'add' if inner['operator']=='+' else 'sub','id':out,'left':left,'right':right});return out,'i32'
            if operator=='>>>':
                right_node=node['right'];amount=right_node.get('value') if right_node.get('type')=='Literal' else None
                left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
                if lt!='i32' or rt!='i32': fail('UNSUPPORTED_FEATURE','JavaScript shift operand')
                count=masked_shift_count(region,ident,right,32);result=bit_shift(region,ident,left,count,'i32','unsignedRight')
                if type(amount) is int and 0<=amount<=2147483647 and amount%32!=0: return result,'i32'
                value=unsigned_i32_f64(region,ident,result);boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});return boxed,'dynamic'
            if operator in ('<<','>>'):
                left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
                if lt==rt=='bigint': return bigint_shift_dynamic(region,ident,left,right,'left' if operator=='<<' else 'right',reverse_negative=True),'bigint'
                if lt!='i32' or rt!='i32': fail('UNSUPPORTED_FEATURE','JavaScript shift operand')
                count=masked_shift_count(region,ident,right,32)
                return bit_shift(region,ident,left,count,'i32','left' if operator=='<<' else 'right'),'i32'
            if operator in ('&','|','^'):
                left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
                if lt==rt=='bigint': return bigint_bit_binary(region,ident,left,right,{'&':'and','|':'or','^':'xor'}[operator]),'bigint'
                if lt!='i32' or rt!='i32': fail('UNSUPPORTED_FEATURE','JavaScript bitwise operand')
                return bit_binary(region,ident,left,right,'i32',{'&':'and','|':'or','^':'xor'}[operator]),'i32'
            if operator in ('+','-','*','/','%','**'):
                left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
                if lt==rt=='bigint':
                    if operator=='**': return bigint_power(region,ident,left,right,negative_error='javascript.RangeError'),'bigint'
                    if operator in ('/','%'): return trunc_bigint_divmod(region,ident,left,right,remainder=operator=='%'),'bigint'
                    out=ident();region.append({'op':{'+':'add','-':'sub','*':'mul'}[operator],'id':out,'left':left,'right':right});return out,'bigint'
                if operator=='+' and lt==rt=='text':
                    out=ident();region.append({'op':'concat','id':out,'left':left,'right':right});return out,'text'
                if numeric_coercion=='extended' and operator=='**':
                    number_only=lt in ('i32','f64') and rt in ('i32','f64');left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,region);out=ident();region.append({'op':'jsExponentiate','id':out,'left':left,'right':right})
                    if number_only:
                        number=ident();region.append({'op':'jsNumberToF64','id':number,'value':out});return number,'f64'
                    return out,'dynamic'
                if numeric_coercion=='extended' and operator=='+' and (lt in ('dynamic','text','jsobject','symbol') or rt in ('dynamic','text','jsobject','symbol')):
                    left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,region)
                    return dynamic_addition(left,right,region),'dynamic'
                if numeric_coercion=='extended' and operator in ('-','*','/','%') and (lt in ('dynamic','text','jsobject','symbol') or rt in ('dynamic','text','jsobject','symbol')):
                    left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,region)
                    return dynamic_numeric_arithmetic(left,right,operator,region),'dynamic'
                if 'dynamic' in (lt,rt) and operator in ('+','-','*','/'):
                    left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,region)
                    left=dynamic_number(left,region);right=dynamic_number(right,region)
                    out=ident();boxed=ident();region.extend([{'op':{'+':'f64Add','-':'f64Sub','*':'f64Mul','/':'f64DivIEEE','%':'f64RemIEEE'}[operator],'id':out,'left':left,'right':right},{'op':'dynamicBox','id':boxed,'value':out}]);return boxed,'dynamic'
                if lt in ('i32','f64') and rt in ('i32','f64') and operator in ('+','-','*','/','%'):
                    if lt=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':left});left=converted
                    if rt=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':right});right=converted
                    out=ident();region.append({'op':{'+':'f64Add','-':'f64Sub','*':'f64Mul','/':'f64DivIEEE','%':'f64RemIEEE'}[operator],'id':out,'left':left,'right':right});return out,'f64'
                if operator!='+' or lt!='text' or rt!='text': fail('UNSUPPORTED_FEATURE','JavaScript arithmetic operands')
                out=ident();region.append({'op':'concat','id':out,'left':left,'right':right});return out,'text'
            if operator in ('<','<=','>','>=') and numeric_coercion=='extended':
                left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
                left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,region);out=ident()
                region.append({'op':'jsRelational','id':out,'left':left,'right':right,'operator':operator});return out,'bool'
            if operator in ('==','!=') and numeric_coercion=='extended':
                left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
                left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,region);out=ident()
                region.append({'op':'jsAbstractEqual','id':out,'left':left,'right':right})
                if operator=='!=':
                    inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
                return out,'bool'
            if operator in ('===','!==','<','>','<=','>='):
                left,lt=expression(node['left'],region,scope,depth+1);right,rt=expression(node['right'],region,scope,depth+1)
                if lt in ('i32','f64') and rt in ('i32','f64') and 'f64' in (lt,rt):
                    if lt=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':left});left=converted
                    if rt=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':right});right=converted
                    out=ident();region.append({'op':{'===':'f64Eq','!==':'f64Eq','<':'f64Lt','<=':'f64Le','>':'f64Gt','>=':'f64Ge'}[operator],'id':out,'left':left,'right':right})
                    if operator=='!==': inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
                    return out,'bool'
                if operator in ('===','!==') and ('dynamic' in (lt,rt) or 'jsobject' in (lt,rt) or 'symbol' in (lt,rt)):
                    left=dynamic_value(left,lt,region);right=dynamic_value(right,rt,region);out=ident();region.append({'op':'jsStrictEqual','id':out,'left':left,'right':right})
                    if operator=='!==':
                        inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
                    return out,'bool'
                if operator in ('===','!==') and descriptor(lt)!=descriptor(rt):
                    out=ident();region.append({'op':'const','id':out,'type':{'kind':'bool'},'value':operator=='!==' });return out,'bool'
                if lt!=rt and descriptor(lt)!=descriptor(rt) or operator not in ('===','!==') and lt not in ('i32','bigint'): fail('UNSUPPORTED_FEATURE','JavaScript comparison types')
                if operator in ('>','<='): left,right=right,left
                out=ident();region.append({'op':'eq' if operator in ('===','!==') else 'lt','id':out,'left':left,'right':right})
                if operator in ('!==','<=','>='):
                    inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
                return out,'bool'
        if k=='CallExpression' and node.get('callee',{}).get('type')=='MemberExpression':
            callee=node['callee'];prop=callee.get('property',{})
            if has_date_setter and not callee.get('computed') and prop.get('name') in UTC_SETTERS:
                receiver,rt=expression(callee['object'],region,scope,depth+1)
                if rt!='jsobject': fail('INVALID_PROGRAM','Date setter receiver')
                # JavaScript evaluates every argument before ToNumber runs.
                evaluated=[expression(arg,region,scope,depth+1) for arg in node.get('arguments',[])]
                values=[]
                # Excess arguments are evaluated but Date setters do not coerce them.
                for value,kind in evaluated[:UTC_SETTERS[prop['name']]]:
                    if kind=='i32':
                        converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value=converted
                    elif kind!='f64':
                        value=dynamic_value(value,kind,region);converted=ident();region.append({'op':'jsToNumber','id':converted,'value':value});value=converted
                    values.append(value)
                out=ident();region.append({'op':'jsDateSetUTC','id':out,'object':receiver,'method':prop['name'],'args':values});return out,'f64'
            if date_profile in ('locked-utc','locked-utc-clock','realm-utc') and not node.get('optional') and not callee.get('optional') and not callee.get('computed') and callee.get('object',{}).get('type')=='Identifier' and callee['object'].get('name')=='Date' and prop.get('type')=='Identifier' and prop.get('name')=='parse' and unshadowed_builtin('Date',scope):
                arguments=node.get('arguments',[])
                if len(arguments)!=1: fail('UNSUPPORTED_FEATURE','JavaScript Date.parse arguments')
                if date_profile!='realm-utc' and arguments[0].get('type')=='Literal' and isinstance(arguments[0].get('value'),str):
                    millis=locked_date_iso_millis(arguments[0]['value']);out=ident();region.append({'op':'f64','id':out,'bits':struct.pack('>d',float(millis)).hex()});return out,'f64'
                value,kind=expression(arguments[0],region,scope,depth+1)
                if kind!='text': fail('UNSUPPORTED_FEATURE','JavaScript Date.parse text type')
                out=ident();region.append({'op':'jsDateParseExtended' if date_profile=='realm-utc' else 'jsDateParseIso','id':out,'value':value});return out,'f64'
            if date_profile=='locked-utc-clock' and not node.get('optional') and not callee.get('optional') and not callee.get('computed') and callee.get('object',{}).get('type')=='Identifier' and callee['object'].get('name')=='Date' and prop.get('type')=='Identifier' and prop.get('name')=='now' and unshadowed_builtin('Date',scope):
                if node.get('arguments'): fail('UNSUPPORTED_FEATURE','JavaScript Date.now arguments')
                clock=ident();region.append({'op':'effectCall','id':clock,'symbol':'clock.nowMillis','args':[],'params':[],'type':{'kind':'i64'}})
                return i64_to_f64(region,ident,clock),'f64'
            if not node.get('optional') and not callee.get('optional') and not callee.get('computed') and callee.get('object',{}).get('type')=='Identifier' and callee['object'].get('name')=='Object' and unshadowed_builtin('Object',scope) and prop.get('type')=='Identifier' and prop.get('name')=='defineProperty':
                if has_object_assign: fail('UNSUPPORTED_FEATURE','JavaScript defineProperty with Object.assign')
                arguments=node.get('arguments',[])
                if len(arguments)!=3 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript descriptor arguments')
                target,tt=expression(arguments[0],region,scope,depth+1);key,kt=expression(arguments[1],region,scope,depth+1)
                if tt!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript descriptor target')
                if arguments[2].get('type')!='ObjectExpression':
                    descriptor_value,dt=expression(arguments[2],region,scope,depth+1)
                    if dt!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript descriptor object type')
                    key=dynamic_value(key,kt,region);converted=ident();region.append({'op':'jsToPropertyKeyValue','id':converted,'value':key})
                    region.append({'op':'jsObjectDefineFromDescriptor','object':target,'key':converted,'descriptor':descriptor_value});return target,'jsobject'
                props=arguments[2].get('properties',[])
                names=[];needs_dynamic=False
                for item in props:
                    key_node=item.get('key',{});name=key_node.get('name') if key_node.get('type')=='Identifier' else key_node.get('value') if key_node.get('type')=='Literal' else None
                    if item.get('type')!='Property' or item.get('computed') or item.get('kind')!='init' or name not in ('get','set','value','writable','enumerable','configurable') or name in names: needs_dynamic=True
                    names.append(name)
                    value=item.get('value',{})
                    if name in ('writable','enumerable','configurable') and not (value.get('type')=='Literal' and type(value.get('value')) is bool): needs_dynamic=True
                if needs_dynamic:
                    dynamic_literal_ids.add(id(arguments[2]));descriptor_value,dt=expression(arguments[2],region,scope,depth+1)
                    if dt!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript descriptor object type')
                    key=dynamic_value(key,kt,region);converted=ident();region.append({'op':'jsToPropertyKeyValue','id':converted,'value':key})
                    region.append({'op':'jsObjectDefineFromDescriptor','object':target,'key':converted,'descriptor':descriptor_value});return target,'jsobject'
                property_key=kt in ('symbol','dynamic')
                if property_key:
                    key=dynamic_value(key,kt,region);converted=ident();region.append({'op':'jsToPropertyKeyValue','id':converted,'value':key});key=converted
                else: key=property_key_value(key,kt,region)
                props=arguments[2].get('properties',[]);fields={}
                for item in props:
                    name=item.get('key',{}).get('name') if item.get('key',{}).get('type')=='Identifier' else item.get('key',{}).get('value')
                    if item.get('type')!='Property' or item.get('computed') or item.get('kind')!='init' or name not in ('get','set','value','writable','enumerable','configurable') or name in fields: fail('UNSUPPORTED_FEATURE','JavaScript descriptor fields')
                    fields[name]=item.get('value',{})
                if 'value' in fields or 'writable' in fields or not any(name in fields for name in ('get','set')):
                    if 'value' not in fields and 'writable' not in fields:
                        flags={}
                        for flag in ('enumerable','configurable'):
                            node_flag=fields.get(flag)
                            if node_flag is None: flags[flag]=None
                            elif node_flag.get('type')=='Literal' and type(node_flag.get('value')) is bool: flags[flag]=node_flag['value']
                            else: fail('UNSUPPORTED_FEATURE','JavaScript generic descriptor flag')
                        if not property_key: key=dynamic_value(key,'text',region)
                        region.append({'op':'jsObjectUpdateGenericDescriptor','object':target,'key':key,**flags});return target,'jsobject'
                    if any(name in fields for name in ('get','set')): fail('UNSUPPORTED_FEATURE','JavaScript mixed descriptor fields')
                    flags={}
                    for flag in ('writable','enumerable','configurable'):
                        node_flag=fields.get(flag)
                        if node_flag is None: flags[flag]=None
                        elif node_flag.get('type')=='Literal' and type(node_flag.get('value')) is bool: flags[flag]=node_flag['value']
                        else: fail('UNSUPPORTED_FEATURE','JavaScript data descriptor flag')
                    if 'value' in fields:
                        value,vt=expression(fields['value'],region,scope,depth+1);value=dynamic_value(value,vt,region)
                    else:
                        value=ident();region.append({'op':'jsUndefined','id':value})
                    if property_key: region.append({'op':'jsObjectUpdatePropertyDataDescriptor','object':target,'key':key,'value':value,'hasValue':'value' in fields,**flags})
                    elif all(x is not None for x in flags.values()) and 'value' in fields: region.append({'op':'jsObjectDefineDataDescriptor','object':target,'key':key,'value':value,**flags})
                    else: region.append({'op':'jsObjectUpdateDataDescriptor','object':target,'key':key,'value':value,'hasValue':'value' in fields,**flags})
                    return target,'jsobject'
                attrs={}
                for flag in ('enumerable','configurable'):
                    item=fields.get(flag)
                    if item is None: attrs[flag]=None
                    elif item.get('type')=='Literal' and type(item.get('value')) is bool: attrs[flag]=item['value']
                    else: fail('UNSUPPORTED_FEATURE','JavaScript accessor descriptor flag')
                accessor_fields=[fields[name] for name in ('get','set') if name in fields]
                if any(fn.get('type')!='FunctionExpression' for fn in accessor_fields):
                    if any(fn.get('type')=='FunctionExpression' for fn in accessor_fields): fail('UNSUPPORTED_FEATURE','mixed JavaScript accessor expressions')
                    specs={'getter':None,'setter':None}
                    for item in props:
                        name=item.get('key',{}).get('name') if item.get('key',{}).get('type')=='Identifier' else item.get('key',{}).get('value')
                        if name not in ('get','set'): continue
                        value,vt=expression(item['value'],region,scope,depth+1);specs['getter' if name=='get' else 'setter']=dynamic_value(value,vt,region)
                    if not property_key: key=dynamic_value(key,'text',region)
                    region.append({'op':'jsObjectUpdateAccessorValueDescriptor','object':target,'key':key,**specs,**attrs});return target,'jsobject'
                specs={'getter':None,'setter':None};legacy_descriptors=[]
                for name in ('get','set'):
                    if name not in fields: continue
                    fn=fields[name]
                    if fn.get('type')!='FunctionExpression' or fn.get('async') or fn.get('generator'): fail('UNSUPPORTED_FEATURE','JavaScript descriptor function')
                    synthetic={'type':'ObjectExpression','properties':[{'type':'Property','kind':name,'computed':False,'method':False,'key':{'type':'Identifier','name':'__p_receiver'},'value':fn}]}
                    scratch=[];expression(synthetic,scratch,scope,depth+1)
                    descriptors=[x for x in scratch if x.get('op')=='jsObjectDefineReceiverAccessor']
                    if len(descriptors)!=1 or any(x.get('op') not in ('jsObjectNew','jsObjectDefaultPrototype','dynamicBox','jsObjectSetPrototype','text','jsObjectDefineReceiverAccessor') for x in scratch): fail('UNSUPPORTED_FEATURE','JavaScript descriptor lowering')
                    descriptor_op=descriptors[0];specs['getter' if name=='get' else 'setter']={x:descriptor_op[x] for x in ('callee','captures','thisMode')};legacy_descriptors.append(descriptor_op)
                if attrs['enumerable'] is True and attrs['configurable'] is True:
                    for descriptor_op in legacy_descriptors:
                        descriptor_op['object']=target;descriptor_op['key']=key
                        if property_key: descriptor_op['op']='jsObjectDefineReceiverPropertyAccessor'
                        region.append(descriptor_op)
                    return target,'jsobject'
                if not property_key: key=dynamic_value(key,'text',region)
                region.append({'op':'jsObjectUpdateAccessorDescriptor','object':target,'key':key,**specs,**attrs})
                return target,'jsobject' 
            if not node.get('optional') and not callee.get('optional') and not callee.get('computed') and callee.get('object',{}).get('type')=='Identifier' and callee['object'].get('name')=='Reflect' and unshadowed_builtin('Reflect',scope) and prop.get('type')=='Identifier' and prop.get('name') in ('get','set'):
                method=prop['name'];arguments=node.get('arguments',[])
                if len(arguments)!=(3 if method=='get' else 4) or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript Reflect receiver arguments')
                evaluated=[expression(arg,region,scope,depth+1) for arg in arguments];obj,ot=evaluated[0]
                if ot!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript Reflect target')
                key,kt=evaluated[1]
                property_key=kt in ('symbol','dynamic')
                if property_key:
                    key=dynamic_value(key,kt,region);converted=ident();region.append({'op':'jsToPropertyKeyValue','id':converted,'value':key});key=converted
                else: key=property_key_value(key,kt,region)
                receiver,rt=evaluated[-1];receiver=dynamic_value(receiver,rt,region);result=ident()
                if method=='get': region.append({'op':'jsObjectGetPropertyReceiver' if property_key else 'jsObjectGetReceiver','id':result,'object':obj,'key':key,'receiver':receiver});return result,'dynamic'
                value,vt=evaluated[2];value=dynamic_value(value,vt,region);region.append({'op':'jsObjectSetPropertyReceiver' if property_key else 'jsObjectSetReceiver','id':result,'object':obj,'key':key,'receiver':receiver,'value':value});return result,'bool'
            if not node.get('optional') and not callee.get('optional') and not callee.get('computed') and callee.get('object',{}).get('type')=='Identifier' and callee['object'].get('name')=='Object' and unshadowed_builtin('Object',scope) and prop.get('type')=='Identifier' and prop.get('name') in ('create','getPrototypeOf','setPrototypeOf','hasOwn','assign'):
                method=prop['name'];arguments=node.get('arguments',[])
                if method=='assign':
                    if not 1<=len(arguments)<=1000 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript Object.assign arguments')
                    evaluated=[expression(arg,region,scope,depth+1) for arg in arguments];target,tt=evaluated[0]
                    if tt!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript Object.assign target')
                    for source,(value,vt) in zip(arguments[1:],evaluated[1:]):
                        if vt=='dynamic' and nullish_literal(source,scope) or vt in ('bool','i32'): continue
                        if vt=='text': copy_text_data(target,value,region);continue
                        if vt.startswith('array:'): copy_array_data(target,value,vt.split(':')[1],region);continue
                        if vt!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript Object.assign source')
                        copy_object_data(target,value,region)
                    return target,'jsobject'
                if len(arguments)!=(1 if method in ('create','getPrototypeOf') else 2) or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript Object method arguments')
                if method=='create':
                    proto,pt=expression(arguments[0],region,scope,depth+1);proto=dynamic_value(proto,pt,region);out=ident();region.append({'op':'jsObjectNew','id':out});region.append({'op':'jsObjectSetPrototype','object':out,'prototype':proto});return out,'jsobject'
                obj,ot=expression(arguments[0],region,scope,depth+1)
                if ot!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript Object receiver')
                if method=='getPrototypeOf':
                    out=ident();region.append({'op':'jsObjectGetPrototype','id':out,'object':obj});return out,'dynamic'
                if method=='hasOwn' and iterator_symbol(arguments[1],scope):
                    out=ident();region.append({'op':'jsObjectHasOwnIteratorSymbol','id':out,'object':obj});return out,'bool'
                value,vt=expression(arguments[1],region,scope,depth+1)
                if method=='setPrototypeOf': region.append({'op':'jsObjectSetPrototype','object':obj,'prototype':dynamic_value(value,vt,region)});return obj,'jsobject'
                if vt=='symbol':
                    out=ident();region.append({'op':'jsObjectHasOwnSymbol','id':out,'object':obj,'key':value});return out,'bool'
                if vt=='dynamic':
                    converted=ident();out=ident();region.extend([{'op':'jsToPropertyKeyValue','id':converted,'value':value},{'op':'jsObjectHasOwnProperty','id':out,'object':obj,'key':converted}]);return out,'bool'
                value=property_key_value(value,vt,region)
                out=ident();region.append({'op':'jsObjectHasOwn','id':out,'object':obj,'key':value});return out,'bool'
            if node.get('optional') or callee.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript optional call')
            base,kind=object_global(*expression(callee['object'],region,scope,depth+1),callee['object'],region,scope)
            if kind in ('text','bool','i32','f64','bigint','symbol'): base=dynamic_value(base,kind,region);kind='dynamic'
            if kind=='dynamic':
                function=ident()
                if callee.get('computed'):
                    key,key_kind=expression(callee.get('property',{}),region,scope,depth+1)
                    if key_kind in ('symbol','dynamic','jsobject'):
                        obj=ident();region.append({'op':'jsPropertyBase','id':obj,'value':base})
                        if key_kind in ('dynamic','jsobject'): key=dynamic_value(key,key_kind,region);converted=ident();region.append({'op':'jsToPropertyKeyValue','id':converted,'value':key});key=converted
                        region.append({'op':'jsObjectGetPropertyReceiver','id':function,'object':obj,'key':key,'receiver':base})
                    else:
                        key=property_key_value(key,key_kind,region);region.append({'op':'jsPrimitiveGetReceiver','id':function,'value':base,'key':key})
                else:
                    key=js_property_key(callee,region,scope,depth+1);region.append({'op':'jsPrimitiveGetReceiver','id':function,'value':base,'key':key})
                arguments=node.get('arguments',[])
                if len(arguments)>64 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript dynamic call arguments')
                dynamic_literal_ids.update(id(arg) for arg in arguments if arg.get('type') in ('ObjectExpression','ArrayExpression'))
                values=[expression(arg,region,scope,depth+1) for arg in arguments];values=[dynamic_value(value,t,region) for value,t in values]
                result=ident();region.append({'op':'jsCall','id':result,'function':function,'receiver':base,'args':values});return result,'dynamic'
            if kind=='jsobject':
                function=ident()
                if callee.get('computed') and iterator_symbol(prop,scope): region.append({'op':'jsObjectGetIteratorSymbol','id':function,'object':base})
                else:
                    key,kt=object_property_key(callee,region,scope,depth+1);region.append({'op':{'symbol':'jsObjectGetSymbol','property':'jsObjectGetProperty','text':'jsObjectGet'}[kt],'id':function,'object':base,'key':key})
                receiver=dynamic_value(base,kind,region)
                arguments=node.get('arguments',[])
                if len(arguments)>64 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript builtin call arguments')
                values=[expression(arg,region,scope,depth+1) for arg in arguments];values=[dynamic_value(value,t,region) for value,t in values]
                result=ident();builtin_names=('hasOwnProperty','propertyIsEnumerable','isPrototypeOf','toString','valueOf')
                operation='jsCallBuiltin' if not callee.get('computed') and prop.get('name') in builtin_names and not user_method_names else 'jsCall'
                region.append({'op':operation,'id':result,'function':function,'receiver':receiver,'args':values});return result,'dynamic'
            if callee.get('computed') or prop.get('type')!='Identifier' or prop.get('name') not in ('push','pop','shift','slice','splice'): fail('UNSUPPORTED_FEATURE','JavaScript array method')
            method=prop['name'];array=base
            if not kind.startswith('array:'): fail('UNSUPPORTED_FEATURE','JavaScript array method receiver')
            arguments=node.get('arguments',[])
            if method=='slice':
                if len(arguments)>2 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript array slice bounds')
                bounds=[expression(arg,region,scope,depth+1) for arg in arguments]
                if any(t!='i32' for _,t in bounds): fail('UNSUPPORTED_FEATURE','JavaScript array slice bound type')
                element=kind.split(':')[1];length=ident();zero=ident();region.extend([{'op':'arrayLength','id':length,'array':array},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'}])
                start=normalize_bound(region,ident,bounds[0][0],'i32',length) if bounds else zero
                end=normalize_bound(region,ident,bounds[1][0],'i32',length) if len(bounds)>1 else length;end=ordered_end(region,ident,start,end)
                result,_=copy_range(region,ident,array,{'kind':'dynamic' if element=='text' else element},start,end)
                return result,kind if not bounds else 'array:'+element+':0'
            if method=='splice':
                safe_array_removal(fn)
                if len(arguments)>1000 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript splice arguments')
                values=[expression(arg,region,scope,depth+1) for arg in arguments];element=kind.split(':')[1]
                if any(t!='i32' for _,t in values[:2]) or element!='dynamic' and any(t!=element for _,t in values[2:]): fail('UNSUPPORTED_FEATURE','JavaScript splice types')
                length=ident();zero=ident();region.extend([{'op':'arrayLength','id':length,'array':array},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'}])
                start=normalize_bound(region,ident,values[0][0],'i32',length) if values else zero
                available=ident();region.append({'op':'sub','id':available,'left':length,'right':start})
                if len(values)<2: count=available if values else zero
                else:
                    raw=values[1][0];negative=ident();entry=ident();yes=ident();no=ident();nonnegative=ident();region.append({'op':'lt','id':negative,'left':raw,'right':zero})
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':negative,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':zero}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':raw}}];blocks.sort(key=lambda x:x['id']);region.append({'op':'cfg','id':nonnegative,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks})
                    too_many=ident();entry=ident();yes=ident();no=ident();count=ident();region.append({'op':'lt','id':too_many,'left':available,'right':nonnegative})
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':too_many,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':available}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':nonnegative}}];blocks.sort(key=lambda x:x['id']);region.append({'op':'cfg','id':count,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks})
                end=ident();region.append({'op':'add','id':end,'left':start,'right':count});storage={'kind':'dynamic' if element=='text' else element};removed,_=copy_range(region,ident,array,storage,start,end)
                inserted=values[2:];insert_count=ident();snapshot=ident();region.extend([{'op':'const','id':insert_count,'type':{'kind':'i32'},'value':str(len(inserted))},{'op':'arrayNew','id':snapshot,'element':storage,'length':insert_count}])
                for i,(value,vt) in enumerate(inserted):
                    value=dynamic_value(value,vt,region) if element=='dynamic' else array_box(value,element,region);index=ident();region.extend([{'op':'const','id':index,'type':{'kind':'i32'},'value':str(i)},{'op':'arrayStore','array':snapshot,'index':index,'value':value}])
                replace_range(region,ident,array,length,start,end,snapshot,insert_count);return removed,'array:'+element+':0'
            if method in ('pop','shift'):
                if arguments or int(kind.split(':')[2])<1: fail('UNSUPPORTED_FEATURE','JavaScript array removal arguments or empty result')
                safe_array_removal(fn)
                length=ident();one=ident();last=ident();value=ident();element=kind.split(':')[1]
                region.extend([{'op':'arrayLength','id':length,'array':array},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'sub','id':last,'left':length,'right':one}])
                if method=='pop': region.append({'op':'arrayLoad','id':value,'array':array,'index':last})
                else:
                    zero=ident();cursor=ident();final=ident();test=ident();next_cursor=ident();next_value=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':value,'array':array,'index':zero},{'op':'loop','state':[{'id':cursor,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':cursor,'right':last}],'test':test,'body':[{'op':'add','id':next_cursor,'left':cursor,'right':one},{'op':'arrayLoad','id':next_value,'array':array,'index':next_cursor},{'op':'arrayStore','array':array,'index':cursor,'value':next_value}],'next':[next_cursor]}])
                region.append({'op':'arrayPop','array':array});return array_unbox(value,element,region),element
            if len(arguments)>1000 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript array push arguments')
            values=[expression(arg,region,scope,depth+1) for arg in arguments]
            element=kind.split(':')[1]
            if element!='dynamic' and any(t!=element for _,t in values): fail('UNSUPPORTED_FEATURE','JavaScript array push type')
            for value,vt in values: region.append({'op':'arrayAppend','array':array,'value':dynamic_value(value,vt,region) if element=='dynamic' else array_box(value,element,region)})
            result=ident();region.append({'op':'arrayLength','id':result,'array':array});return result,'i32'
        if k=='CallExpression' and node.get('callee',{}).get('type')=='Identifier' and node['callee'].get('name')=='Symbol' and not node.get('optional') and unshadowed_builtin('Symbol',scope):
            arguments=node.get('arguments',[])
            if any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript Symbol constructor spread')
            values=[expression(arg,region,scope,depth+1) for arg in arguments]
            if values: description=dynamic_value(*values[0],region)
            else: description=ident();region.append({'op':'jsUndefined','id':description})
            out=ident();region.append({'op':'jsSymbolNew','id':out,'description':description});return out,'symbol'
        if k=='NewExpression' and date_profile=='dynamic-realm':
            target,kind=expression(node.get('callee',{}),region,scope,depth+1)
            arguments=node.get('arguments',[])
            if len(arguments)>64 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript constructor arguments')
            values=[expression(arg,region,scope,depth+1) for arg in arguments]
            target=dynamic_value(target,kind,region);values=[dynamic_value(value,typ,region) for value,typ in values]
            result=ident();region.append({'op':'jsConstruct','id':result,'function':target,'args':values});return result,'dynamic'
        if k=='NewExpression' and node.get('callee',{}).get('type')=='Identifier' and node['callee'].get('name')=='Date':
            if date_profile not in ('locked-utc','locked-utc-clock','realm-utc') or not unshadowed_builtin('Date',scope): fail('UNSUPPORTED_FEATURE','JavaScript Date requires locked UTC profile')
            arguments=node.get('arguments',[])
            if not arguments and date_profile=='locked-utc-clock':
                clock=ident();region.append({'op':'effectCall','id':clock,'symbol':'clock.nowMillis','args':[],'params':[],'type':{'kind':'i64'}})
                value,kind=i64_to_f64(region,ident,clock),'f64'
            elif len(arguments)==1 and arguments[0].get('type')=='Literal' and isinstance(arguments[0].get('value'),str):
                if date_profile=='realm-utc':
                    value,kind=expression(arguments[0],region,scope,depth+1)
                else:
                    millis=locked_date_iso_millis(arguments[0]['value']);value=ident();region.append({'op':'f64','id':value,'bits':struct.pack('>d',float(millis)).hex()});kind='f64'
            elif len(arguments)==1 and arguments[0].get('type')!='SpreadElement': value,kind=expression(arguments[0],region,scope,depth+1)
            else: fail('UNSUPPORTED_FEATURE','JavaScript Date requires one numeric timestamp or authorized clock')
            if kind=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value=converted
            elif kind=='text': converted=ident();region.append({'op':'jsDateParseExtended' if date_profile=='realm-utc' else 'jsDateParseIso','id':converted,'value':value});value=converted
            elif kind!='f64': fail('UNSUPPORTED_FEATURE','JavaScript Date timestamp must be numeric or text')
            result=ident();region.append({'op':'jsDateNew','id':result,'value':value});return result,'jsobject'
        if k in ('CallExpression','NewExpression') and node.get('callee',{}).get('type')=='Identifier' and node['callee'].get('name')=='Object' and not node.get('optional') and unshadowed_builtin('Object',scope):
            arguments=node.get('arguments',[])
            if any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript Object constructor spread')
            values=[expression(arg,region,scope,depth+1) for arg in arguments]
            if not arguments or nullish_literal(arguments[0],scope):
                out=ident();parent=ident();boxed=ident()
                region.extend([{'op':'jsObjectNew','id':out},{'op':'jsObjectDefaultPrototype','id':parent},{'op':'dynamicBox','id':boxed,'value':parent},{'op':'jsObjectSetPrototype','object':out,'prototype':boxed}])
                return out,'jsobject'
            value,t=values[0]
            if t=='jsobject': return value,t
            if t=='dynamic':
                null=ident();undefined=ident();is_null=ident();is_undefined=ident()
                entry=ident();check_undefined=ident();create=ident();box=ident();out=ident()
                obj=ident();parent=ident();parent_box=ident();wrapped=ident()
                region.extend([{'op':'jsNull','id':null},{'op':'jsUndefined','id':undefined},
                    {'op':'jsStrictEqual','id':is_null,'left':value,'right':null},
                    {'op':'jsStrictEqual','id':is_undefined,'left':value,'right':undefined}])
                blocks=[
                    {'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_null,'trueTarget':create,'trueArgs':[],'falseTarget':check_undefined,'falseArgs':[]}},
                    {'id':check_undefined,'params':[],'body':[],'term':{'kind':'branch','condition':is_undefined,'trueTarget':create,'trueArgs':[],'falseTarget':box,'falseArgs':[]}},
                    {'id':create,'params':[],'body':[{'op':'jsObjectNew','id':obj},{'op':'jsObjectDefaultPrototype','id':parent},{'op':'dynamicBox','id':parent_box,'value':parent},{'op':'jsObjectSetPrototype','object':obj,'prototype':parent_box}],'term':{'kind':'yield','value':obj}},
                    {'id':box,'params':[],'body':[{'op':'jsToObject','id':wrapped,'value':value}],'term':{'kind':'yield','value':wrapped}}]
                blocks.sort(key=lambda block:block['id'])
                region.append({'op':'cfg','id':out,'type':{'kind':'jsobject'},'entry':entry,'args':[],'blocks':blocks})
                return out,'jsobject'
            if t not in ('bool','i32','f64','bigint','text','symbol'): fail('UNSUPPORTED_FEATURE','JavaScript Object constructor value')
            value=dynamic_value(value,t,region);out=ident();region.append({'op':'jsToObject','id':out,'value':value});return out,'jsobject'
        if k=='CallExpression' and node.get('callee',{}).get('type')=='Identifier' and not node.get('optional'):
            name=node['callee']['name']
            if name not in scope and global_bindings.get(name,{}).get('scriptIntrinsic'):
                function,_=expression(node['callee'],region,scope,depth+1);receiver=ident();region.append({'op':'jsUndefined','id':receiver})
                arguments=node.get('arguments',[])
                if len(arguments)>64 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript intrinsic call arguments')
                values=[expression(arg,region,scope,depth+1) for arg in arguments];values=[dynamic_value(value,t,region) for value,t in values]
                result=ident();region.append({'op':'jsCall','id':result,'function':function,'receiver':receiver,'args':values});return result,'dynamic'
            if name in scope or name not in signatures and global_bindings.get(name,{}).get('kind')=='dynamic':
                function,kind=expression(node['callee'],region,scope,depth+1)
                if kind!='dynamic': fail('UNSUPPORTED_FEATURE','JavaScript local call target')
                arguments=node.get('arguments',[])
                if len(arguments)>64 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript call arguments')
                dynamic_literal_ids.update(id(arg) for arg in arguments if arg.get('type') in ('ObjectExpression','ArrayExpression'))
                receiver=ident();region.append({'op':'jsUndefined','id':receiver});values=[expression(arg,region,scope,depth+1) for arg in arguments];values=[dynamic_value(value,t,region) for value,t in values]
                result=ident();region.append({'op':'jsCall','id':result,'function':function,'receiver':receiver,'args':values});return result,'dynamic'
            if name not in signatures: fail('UNRESOLVED_BINDING','JavaScript call target')
            fid,expected,callee_returns=signatures[name]
            binding=global_bindings.get(name,{})
            def widen_args(args):
                if len(args)!=len(expected): fail('INVALID_PROGRAM','JavaScript call signature')
                widened=[]
                for (value,kind),want in zip(args,expected):
                    if kind=='i32' and want=='f64':
                        converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value,kind=converted,'f64'
                    widened.append((value,kind))
                return widened
            if binding.get('scriptFunction'):
                function,_=expression(node['callee'],region,scope,depth+1)
                receiver=ident();region.append({'op':'jsUndefined','id':receiver})
                if len(node['arguments'])>64 or any(arg.get('type')=='SpreadElement' for arg in node['arguments']): fail('UNSUPPORTED_FEATURE','JavaScript script function call arguments')
                dynamic_literal_ids.update(id(arg) for arg in node['arguments'] if arg.get('type') in ('ObjectExpression','ArrayExpression'))
                args=[expression(arg,region,scope,depth+1) for arg in node['arguments']]
                args=[dynamic_value(value,t,region) for value,t in args]
                result=ident();region.append({'op':'jsCall','id':result,'function':function,'receiver':receiver,'args':args})
                if callee_returns=='dynamic': return result,'dynamic'
                out=ident();region.append({'op':'dynamicUnbox','id':out,'value':result,'type':descriptor(callee_returns)});return out,callee_returns
            args=widen_args([expression(arg,region,scope,depth+1) for arg in node['arguments']])
            if len(args)!=len(expected) or any(want!='dynamic' and t!=want for (_,t),want in zip(args,expected)): fail('INVALID_PROGRAM','JavaScript call signature')
            values=[dynamic_value(value,t,region) if want=='dynamic' else value for (value,t),want in zip(args,expected)]
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':values});return out,callee_returns
        if k=='NewExpression':
            arguments=node.get('arguments',[])
            if len(arguments)>64 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript constructor arguments')
            dynamic_literal_ids.update(id(arg) for arg in arguments if arg.get('type') in ('ObjectExpression','ArrayExpression'))
            function,kind=expression(node.get('callee',{}),region,scope,depth+1)
            if kind!='dynamic': fail('UNSUPPORTED_FEATURE','JavaScript constructor target')
            values=[expression(arg,region,scope,depth+1) for arg in arguments];values=[dynamic_value(value,t,region) for value,t in values]
            result=ident();region.append({'op':'jsConstruct','id':result,'function':function,'args':values});return result,'dynamic'
        if k=='CallExpression' and not node.get('optional'):
            arguments=node.get('arguments',[])
            if len(arguments)>64 or any(arg.get('type')=='SpreadElement' for arg in arguments): fail('UNSUPPORTED_FEATURE','JavaScript call arguments')
            dynamic_literal_ids.update(id(arg) for arg in arguments if arg.get('type') in ('ObjectExpression','ArrayExpression'))
            function,kind=expression(node.get('callee',{}),region,scope,depth+1)
            if kind!='dynamic': fail('UNSUPPORTED_FEATURE','JavaScript callable expression')
            receiver=ident();region.append({'op':'jsUndefined','id':receiver});values=[expression(arg,region,scope,depth+1) for arg in arguments];values=[dynamic_value(value,t,region) for value,t in values]
            result=ident();region.append({'op':'jsCall','id':result,'function':function,'receiver':receiver,'args':values});return result,'dynamic'
        fail('UNSUPPORTED_FEATURE','JavaScript expression')
    definitions=[]
    # The statement compiler is initialized while compiling a normal function.
    # Generator-only programs still need it when their nested methods are lowered.
    statement_bootstrap=None
    if not any(not fn.get('generator') for fn in nodes):
        bootstrap_name='@statement-compiler-bootstrap';statement_bootstrap={'type':'FunctionDeclaration','id':{'type':'Identifier','name':bootstrap_name},'params':[],'body':{'type':'BlockStatement','body':[{'type':'ReturnStatement','argument':{'type':'Literal','value':0}}]},'async':False,'generator':False};signatures[bootstrap_name]=(ident(),[],'i32')
    for fn in ([statement_bootstrap]+nodes if statement_bootstrap is not None else nodes):
        name=fn['id']['name'];fid,kinds,returns=signatures[name];scope={};mutable={};params=[]
        if fn.get('generator'): continue
        top_receiver=None;top_new_target=None
        if standalone_realm and name in function_shadows:
            top_receiver=ident();top_new_target=ident();params.append({'id':top_receiver,'type':{'kind':'dynamic'}});scope['@this']=(top_receiver,'dynamic');scope['@newtarget']=(top_new_target,'dynamic');mutable['@this']=False;mutable['@newtarget']=False
        for param,t in zip(fn['params'],kinds):
            pid=ident();scope[param['name']]=(pid,t);mutable[param['name']]=True;params.append({'id':pid,'type':descriptor(t)})
        top=fn['body']['body'];fn_strict=tree.get('sourceType')=='module' or bool(top and top[0].get('directive')=='use strict');top=top[1:] if top and top[0].get('directive')=='use strict' else top
        if standalone_realm:
            var_names=[]
            def rewrite_var_shadow(statement):
                if id(statement) in allowed_var_shadows:
                    assignments=[]
                    for declaration,fields in var_shadow_patterns[id(statement)]:
                        for name in var_pattern_names(fields):
                            if name not in var_names: var_names.append(name)
                        if declaration['id']['type']=='Identifier':
                            if declaration.get('init') is not None: assignments.append({'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':declaration['id'],'right':declaration['init']}})
                        else:
                            assignments.append({'type':'@varArrayPattern' if declaration['id']['type']=='ArrayPattern' else '@varObjectPattern','source':declaration['init'],'fields':fields})
                    return assignments
                if statement.get('type')=='BlockStatement': return [dict(statement,body=[child for item in statement['body'] for child in rewrite_var_shadow(item)])]
                if statement.get('type')=='IfStatement':
                    def arm(value): return {'type':'BlockStatement','body':[child for item in (value['body'] if value.get('type')=='BlockStatement' else [value]) for child in rewrite_var_shadow(item)]}
                    return [dict(statement,consequent=arm(statement['consequent']),alternate=arm(statement['alternate']) if statement.get('alternate') is not None else None)]
                if statement.get('type') in ('WhileStatement','ForStatement'):
                    body=statement['body'];items=body['body'] if body.get('type')=='BlockStatement' else [body];return [dict(statement,body={'type':'BlockStatement','body':[child for item in items for child in rewrite_var_shadow(item)]})]
                if statement.get('type')=='TryStatement':
                    handler=statement.get('handler');finalizer=statement.get('finalizer');block=rewrite_var_shadow(statement['block'])[0]
                    if handler is not None: handler=dict(handler,body=rewrite_var_shadow(handler['body'])[0])
                    if finalizer is not None: finalizer=rewrite_var_shadow(finalizer)[0]
                    return [dict(statement,block=block,handler=handler,finalizer=finalizer)]
                return [statement]
            rewritten=[child for statement in top for child in rewrite_var_shadow(statement)]
            top=[{'type':'VariableDeclaration','kind':'let','declarations':[{'type':'VariableDeclarator','id':{'type':'Identifier','name':name},'init':None}]} for name in var_names]+rewritten
        allowed_decls={id(node) for node in top if node.get('type')=='VariableDeclaration'};expansion=[0]
        # JavaScript functions that reach the end return undefined. Keep an
        # explicit terminal in dynamic-return CFGs, including mixed branches.
        if returns=='dynamic' and (not top or top[-1].get('type') not in ('ReturnStatement','ThrowStatement')):
            top=list(top)+[{'type':'ReturnStatement','argument':None}]
        literal_bindings={};aliases={};dynamic_names=set();global_literal_ids=set();user_method_names=set();pending=[top]
        while pending:
            item=pending.pop()
            if isinstance(item,list): pending.extend(item);continue
            if not isinstance(item,dict): continue
            if item.get('type')=='AssignmentExpression' and item.get('operator')=='=' and item.get('left',{}).get('type')=='Identifier':
                rhs=item.get('right',{})
                if rhs.get('type') in ('ObjectExpression','ArrayExpression'): global_literal_ids.add(id(rhs))
                elif rhs.get('type')=='Identifier': dynamic_names.add(rhs['name'])
            if item.get('type')=='AssignmentExpression' and item.get('left',{}).get('type')=='Identifier' and global_bindings.get(item['left'].get('name'),{}).get('kind')=='dynamic':
                rhs=item.get('right',{})
                if rhs.get('type') in ('ObjectExpression','ArrayExpression'): global_literal_ids.add(id(rhs))
                elif rhs.get('type')=='Identifier': dynamic_names.add(rhs['name'])
            if item.get('type')=='VariableDeclarator' and item.get('id',{}).get('type')=='Identifier':
                name=item['id']['name'];init=item.get('init') or {}
                if init.get('type') in ('ObjectExpression','ArrayExpression'): literal_bindings[name]=id(init)
                if init.get('type')=='Identifier': aliases[name]=init['name']
            if item.get('type')=='Property' and item.get('method'):
                user_method_names.add(None)
                key=item.get('key',{});name=key.get('name') if key.get('type')=='Identifier' else key.get('value') if key.get('type')=='Literal' else None
                if isinstance(name,str): user_method_names.add(name)
            if item.get('type')=='Property' and item.get('kind')=='init' and not item.get('computed') and not item.get('method') and not item.get('shorthand'):
                key=item.get('key',{});value=item.get('value',{})
                if (key.get('name') if key.get('type')=='Identifier' else key.get('value') if key.get('type')=='Literal' else None)=='__proto__' and value.get('type')=='Identifier': dynamic_names.add(value['name'])
            if item.get('type')=='MemberExpression':
                base=item.get('object',{});prop=item.get('property',{})
                if base.get('type')=='Identifier' and (item.get('computed') or prop.get('name') in ('__proto__','hasOwnProperty','propertyIsEnumerable','isPrototypeOf','toString','valueOf','toLocaleString')): dynamic_names.add(base['name'])
            if item.get('type')=='BinaryExpression' and item.get('operator')=='in' and item.get('right',{}).get('type')=='Identifier': dynamic_names.add(item['right']['name'])
            if item.get('type')=='AssignmentExpression' and item.get('operator') in ('&&=','||=','??='):
                target=item.get('left',{});base=target.get('object',{}) if target.get('type')=='MemberExpression' else {}
                if base.get('type')=='Identifier': dynamic_names.add(base['name'])
            if item.get('type')=='SpreadElement' and item.get('argument',{}).get('type')=='Identifier':
                dynamic_names.add(item['argument']['name'])
            if item.get('type')=='ArrayExpression':
                # Values embedded in an ordinary JS array must retain object
                # identity instead of becoming internal typed P arrays/records.
                dynamic_names.update(x['name'] for x in item.get('elements',[]) if isinstance(x,dict) and x.get('type')=='Identifier')
            if item.get('type') in ('AssignmentExpression','UpdateExpression'):
                target=item.get('left') if item.get('type')=='AssignmentExpression' else item.get('argument')
                base=target.get('object',{}) if isinstance(target,dict) and target.get('type')=='MemberExpression' else {}
                if base.get('type')=='Identifier': dynamic_names.add(base['name'])
            if item.get('type')=='ThrowStatement' and item.get('argument',{}).get('type')=='Identifier': dynamic_names.add(item['argument']['name'])
            if item.get('type')=='CallExpression':
                callee=item.get('callee',{});base=callee.get('object',{});prop=callee.get('property',{})
                if callee.get('type')=='MemberExpression' and base.get('type')=='Identifier' and base.get('name')=='Object' and prop.get('name') in ('create','getPrototypeOf','setPrototypeOf','hasOwn','assign','keys','values','entries','getOwnPropertyNames','getOwnPropertySymbols','getOwnPropertyDescriptors','freeze','seal','isFrozen','isSealed','fromEntries','groupBy'):
                    dynamic_names.update(arg['name'] for arg in item.get('arguments',[]) if arg.get('type')=='Identifier')
                if callee.get('type')=='MemberExpression' and base.get('type')=='Identifier' and base.get('name')=='Reflect':
                    dynamic_names.update(arg['name'] for arg in item.get('arguments',[]) if arg.get('type')=='Identifier')
                    global_literal_ids.update(id(arg) for arg in item.get('arguments',[]) if arg.get('type') in ('ObjectExpression','ArrayExpression'))
            pending.extend(item.values())
        changed=True
        while changed:
            changed=False
            for name,source in aliases.items():
                if name in dynamic_names and source not in dynamic_names: dynamic_names.add(source);changed=True
        dynamic_literal_ids={literal_bindings[name] for name in dynamic_names if name in literal_bindings} | global_literal_ids

        let_names={decl.get('id',{}).get('name') for node in top if node.get('type')=='VariableDeclaration' and node.get('kind')=='let' for decl in node.get('declarations',[]) if decl.get('id',{}).get('type')=='Identifier'} | {p['name'] for p in fn['params']}
        lexical_names={decl.get('id',{}).get('name') for node in top if node.get('type')=='VariableDeclaration' and node.get('kind') in ('let','const') for decl in node.get('declarations',[]) if decl.get('id',{}).get('type')=='Identifier'}
        captured_mutables=set(var_names if standalone_realm else ());pending=[top];complex_control=False
        while pending:
            item=pending.pop()
            if isinstance(item,list): pending.extend(item);continue
            if not isinstance(item,dict): continue
            if item.get('type')=='SwitchStatement': complex_control=True
            if item.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration'):
                shadowed={p.get('name') if p.get('type')=='Identifier' else p.get('left',{}).get('name') for p in item.get('params',[]) if p.get('type')=='Identifier' or p.get('type')=='AssignmentPattern' and p.get('left',{}).get('type')=='Identifier'};search=[item.get('body',{})]+[p.get('right') for p in item.get('params',[]) if p.get('type')=='AssignmentPattern']+[p for p in item.get('params',[]) if p.get('type') in ('ObjectPattern','ArrayPattern')]
                while search:
                    part=search.pop()
                    if isinstance(part,list): search.extend(part);continue
                    if not isinstance(part,dict): continue
                    if part.get('type')=='Identifier' and part.get('name') in let_names-shadowed: captured_mutables.add(part['name'])
                    if part.get('type')=='MemberExpression' and not part.get('computed'): search.append(part.get('object'));continue
                    search.extend(part.values())
            if item.get('type')=='Property' and (item.get('kind') in ('get','set') or item.get('method') or has_reflect_receiver and item.get('key',{}).get('name') in ('get','set') and item.get('value',{}).get('type')=='FunctionExpression'):
                accessor=item.get('value',{});shadowed={p.get('name') for p in accessor.get('params',[]) if p.get('type')=='Identifier'};search=[accessor.get('body',{})]
                while search:
                    part=search.pop()
                    if isinstance(part,list): search.extend(part);continue
                    if not isinstance(part,dict): continue
                    if part.get('type')=='Identifier' and part.get('name') in let_names-shadowed: captured_mutables.add(part['name'])
                    if part.get('type')=='MemberExpression' and not part.get('computed'):
                        search.append(part.get('object'));continue
                    search.extend(part.values())
            pending.extend(item.values())
        if captured_mutables and complex_control: fail('UNSUPPORTED_FEATURE','mutable accessor capture across control flow')
        # Conditional expressions must retain every mutated local across either
        # branch. Reuse the existing captured-variable cells for these bindings.
        numeric_update_names=set()
        def literal_value_kind(node):
            if not isinstance(node,dict) or node.get('type')!='Literal' or 'regex' in node: return None
            if 'bigint' in node: return 'bigint'
            value=node.get('value')
            if value is None and node.get('raw')=='null': return 'null'
            if type(value) is bool: return 'bool'
            if type(value) in (int,float): return 'number'
            if isinstance(value,str): return 'text'
            return None
        initial_kinds={decl['id']['name']:literal_value_kind(decl.get('init')) for stmt in top if stmt.get('type')=='VariableDeclaration' and stmt.get('kind')=='let' for decl in stmt.get('declarations',[]) if decl.get('id',{}).get('type')=='Identifier'}
        initial_kinds.update({param['name']:('number' if scope[param['name']][1] in ('i32','f64') else scope[param['name']][1]) for param in fn['params']})
        dynamic_type_names=set();pending_types=[top]
        while pending_types:
            part=pending_types.pop()
            if isinstance(part,list): pending_types.extend(part);continue
            if not isinstance(part,dict): continue
            if part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
            target=part.get('left',{})
            if part.get('type')=='AssignmentExpression' and part.get('operator')=='=' and target.get('type')=='Identifier':
                name=target.get('name');kind=literal_value_kind(part.get('right'))
                if name in initial_kinds:
                    if kind is not None and initial_kinds[name] is not None and kind!=initial_kinds[name]: dynamic_type_names.add(name)
                    elif kind is None:
                        # Unknown RHS can change the binding type. Preserve the
                        # existing typed self-update path when it reads itself.
                        pending_rhs=[part.get('right')];self_reference=False
                        while pending_rhs:
                            candidate=pending_rhs.pop()
                            if isinstance(candidate,list): pending_rhs.extend(candidate);continue
                            if not isinstance(candidate,dict): continue
                            if candidate.get('type')=='Identifier' and candidate.get('name')==name: self_reference=True;break
                            pending_rhs.extend(candidate.values())
                        if not self_reference: dynamic_type_names.add(name)
            pending_types.extend(part.values())
        # Mutable outer bindings assigned from an unknown callback value must
        # remain dynamic across the closure boundary as well.
        pending_closures=[top]
        while pending_closures:
            closure=pending_closures.pop()
            if isinstance(closure,list): pending_closures.extend(closure);continue
            if not isinstance(closure,dict): continue
            if closure.get('type')=='ArrowFunctionExpression' and all(p.get('type')=='Identifier' for p in closure.get('params',[])):
                shadows={p['name'] for p in closure.get('params',[])};scan=[closure.get('body')]
                while scan:
                    part=scan.pop()
                    if isinstance(part,list): scan.extend(part);continue
                    if not isinstance(part,dict): continue
                    if part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
                    if part.get('type')=='VariableDeclarator' and part.get('id',{}).get('type')=='Identifier': shadows.add(part['id']['name'])
                    scan.extend(part.values())
                scan=[closure.get('body')]
                while scan:
                    part=scan.pop()
                    if isinstance(part,list): scan.extend(part);continue
                    if not isinstance(part,dict): continue
                    if part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
                    target=part.get('left',{})
                    if part.get('type')=='AssignmentExpression' and part.get('operator')=='=' and target.get('type')=='Identifier':
                        name=target.get('name');kind=literal_value_kind(part.get('right'))
                        if name in initial_kinds and name not in shadows and (kind is None or initial_kinds[name] is not None and kind!=initial_kinds[name]): dynamic_type_names.add(name)
                    scan.extend(part.values())
            pending_closures.extend(closure.values())
        captured_mutables.update(dynamic_type_names)
        pending_logical=[(top,None)]
        while pending_logical:
            part,parent=pending_logical.pop()
            if isinstance(part,list): pending_logical.extend((child,parent) for child in part);continue
            if not isinstance(part,dict): continue
            if part.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
            if part.get('type')=='UpdateExpression':
                target=part.get('argument',{})
                if target.get('type')=='Identifier' and target.get('name') in let_names:
                    captured_mutables.add(target['name']);numeric_update_names.add(target['name'])
            if part.get('type')=='AssignmentExpression' and part.get('operator') in ('=','+=','-=','*=','/=','%=','**=','<<=','>>=','>>>=','&=','|=','^=') and parent!='ExpressionStatement':
                target=part.get('left',{})
                if target.get('type')=='Identifier' and target.get('name') in let_names: captured_mutables.add(target['name'])
            if part.get('type')=='AssignmentExpression' and part.get('operator') in ('&&=','||=','??='):
                target=part.get('left',{})
                if parent!='ExpressionStatement' and target.get('type')=='Identifier' and target.get('name') in let_names: captured_mutables.add(target['name'])
                search=[part.get('right')]
                while search:
                    item=search.pop()
                    if isinstance(item,list): search.extend(item);continue
                    if not isinstance(item,dict): continue
                    if item.get('type') in ('ArrowFunctionExpression','FunctionExpression','FunctionDeclaration','ClassExpression','ClassDeclaration'): continue
                    assigned=item.get('left') if item.get('type')=='AssignmentExpression' else item.get('argument') if item.get('type')=='UpdateExpression' else None
                    if isinstance(assigned,dict) and assigned.get('type')=='Identifier' and assigned.get('name') in let_names: captured_mutables.add(assigned['name'])
                    search.extend(item.values())
            pending_logical.extend((child,part.get('type')) for child in part.values())
        parameter_cells=([{'op':'jsNewTarget','id':top_new_target}] if top_new_target is not None else [])
        for param in fn['params']:
            name=param['name']
            if name in captured_mutables:
                value,t=scope[name];length=ident();zero=ident();cell=ident()
                if name in dynamic_type_names: value=dynamic_value(value,t,parameter_cells);t='dynamic'
                elif name in numeric_update_names and t=='i32':
                    converted=ident();parameter_cells.append({'op':'i32ToF64','id':converted,'value':value});value,t=converted,'f64'
                value=array_box(value,t,parameter_cells)
                parameter_cells.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic' if t=='text' else t},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}]);scope[name]=(cell,'cell:'+t)
        def body_list(node):
            if node is None: return []
            return node['body'] if node.get('type')=='BlockStatement' else [node]
        def has_assignment(node,scope):
            stack=[node]
            while stack:
                item=stack.pop()
                if isinstance(item,dict):
                    if item.get('type')=='UpdateExpression': return True
                    if item.get('type')=='AssignmentExpression':
                        target=item.get('left',{})
                        if target.get('type')!='Identifier' or target['name'] not in global_bindings or target['name'] in scope: return True
                    stack.extend(item.values())
                elif isinstance(item,list): stack.extend(item)
            return False
        def statements(items,scope,mutable,depth=0,*,branch=False,loop=False,cfg_leaf_mode=False):
            if depth>64: fail('RESOURCE_LIMIT','JavaScript control depth')
            expansion[0]+=len(items)
            if expansion[0]>20000: fail('RESOURCE_LIMIT','JavaScript control expansion')
            region=[]
            declarations=[item for item in items if item.get('type')=='FunctionDeclaration'] if branch else []
            if declarations:
                if not fn_strict or loop: fail('UNSUPPORTED_FEATURE','JavaScript block function Annex B or loop semantics')
                names=[item.get('id',{}).get('name') for item in declarations]
                if len(set(names))!=len(names): fail('UNSUPPORTED_FEATURE','duplicate JavaScript block function')
                cells={}
                for name in names:
                    if not isinstance(name,str) or not name or name in scope or name in signatures or name in global_bindings: fail('UNSUPPORTED_FEATURE','JavaScript block function shadowing')
                    length,index,cell=(ident() for _ in range(3));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length}]);scope[name]=(cell,'cell:dynamic');mutable[name]=True;cells[name]=(cell,index)
                for declaration in declarations:
                    name=declaration['id']['name'];function_node=dict(declaration,type='FunctionExpression',id=None,_inferredName=name);value,kind=expression(function_node,region,scope,depth+1)
                    if kind!='dynamic': fail('INVALID_PROGRAM','JavaScript block function value')
                    cell,index=cells[name];region.append({'op':'arrayStore','array':cell,'index':index,'value':value})
                items=[item for item in items if item.get('type')!='FunctionDeclaration']
            for position,item in enumerate(items):
                k=item.get('type')
                if k=='EmptyStatement': continue
                if k=='@varArrayPattern':
                    source=item['source']
                    if source.get('type') in ('ObjectExpression','ArrayExpression'): dynamic_literal_ids.add(id(source))
                    original,kind=expression(source,region,scope,depth+1);original=dynamic_value(original,kind,region);boxed,symbol,method,called,obj,iterator=(ident() for _ in range(6));region.extend([{'op':'jsToObject','id':boxed,'value':original},{'op':'jsSymbolIterator','id':symbol},{'op':'jsObjectGetPropertyReceiver','id':method,'object':boxed,'key':symbol,'receiver':original},{'op':'jsCall','id':called,'function':method,'receiver':original,'args':[]},{'op':'jsRequireObject','id':obj,'value':called},{'op':'jsIteratorFromObject','id':iterator,'object':obj}])
                    for index,name,default in item['fields']:
                        if index=='rest':
                            array,zero,one,cursor,last,value,done,proceed,keybox,key,next_cursor,wrapped=(ident() for _ in range(12));region.extend([{'op':'jsArrayNew','id':array},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':cursor,'initial':zero,'result':last}],'condition':[{'op':'jsIteratorNext','id':value,'iterator':iterator},{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':proceed,'value':done}],'test':proceed,'body':[{'op':'dynamicBox','id':keybox,'value':cursor},{'op':'jsToPropertyKeyValue','id':key,'value':keybox},{'op':'jsObjectDefinePropertyData','object':array,'key':key,'value':value},{'op':'add','id':next_cursor,'left':cursor,'right':one}],'next':[next_cursor]},{'op':'dynamicBox','id':wrapped,'value':array}]);value=wrapped
                        else:
                            value=ident();region.append({'op':'jsIteratorNext','id':value,'iterator':iterator})
                            if default is not None:
                                length,zero,scratch,missing=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':scratch,'element':{'kind':'dynamic'},'length':length},{'op':'dynamicIs','id':missing,'value':value,'type':{'kind':'jsundefined'}}]);entry,yes,no,result,saved=(ident() for _ in range(5));fallback=[];replacement,replacement_kind=expression(default,fallback,scope,depth+1);replacement=dynamic_value(replacement,replacement_kind,fallback);blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':missing,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':fallback,'term':{'kind':'yield','value':replacement}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':value}}];blocks.sort(key=lambda block:block['id']);region.extend([{'op':'jsIteratorGuardThrow','iterator':iterator,'body':[{'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks},{'op':'arrayStore','array':scratch,'index':zero,'value':result}]},{'op':'arrayLoad','id':saved,'array':scratch,'index':zero}]);value=saved
                        if name is not None:
                            temp='@var-pattern-value:'+ident();scope[temp]=(value,'dynamic');mutable[temp]=False
                            if isinstance(name,tuple):
                                assignment={'type':'@varObjectPattern' if name[0]=='object' else '@varArrayPattern','source':{'type':'Identifier','name':temp},'fields':name[1]};nested=statements([assignment],scope,mutable,depth+1);region.append({'op':'jsIteratorGuardThrow','iterator':iterator,'body':nested})
                            else:
                                assignment={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':{'type':'Identifier','name':name},'right':{'type':'Identifier','name':temp}}};region.extend(statements([assignment],scope,mutable,depth+1))
                            scope.pop(temp,None);mutable.pop(temp,None)
                    done,unfinished=(ident() for _ in range(2));region.extend([{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':unfinished,'value':done},{'op':'if','condition':unfinished,'then':[{'op':'jsIteratorClose','iterator':iterator}],'else':[]}]);continue
                if k=='@varObjectPattern':
                    source=item['source']
                    if source.get('type') in ('ObjectExpression','ArrayExpression'): dynamic_literal_ids.add(id(source))
                    original,kind=expression(source,region,scope,depth+1);original=dynamic_value(original,kind,region);obj=ident();region.append({'op':'jsToObject','id':obj,'value':original});excluded=[]
                    for key,name,default in item['fields']:
                        if key is None:
                            target,parent,parent_box,value=(ident() for _ in range(4));region.extend([{'op':'jsObjectNew','id':target},{'op':'jsObjectDefaultPrototype','id':parent},{'op':'dynamicBox','id':parent_box,'value':parent},{'op':'jsObjectSetPrototype','object':target,'prototype':parent_box}]);copy_object_excluding(target,obj,excluded,region);region.append({'op':'dynamicBox','id':value,'value':target})
                        else:
                            if isinstance(key,dict):
                                key_value,key_kind=expression(key,region,scope,depth+1);key_value=dynamic_value(key_value,key_kind,region);key_id=ident();region.append({'op':'jsToPropertyKeyValue','id':key_id,'value':key_value})
                            else:
                                raw=key.encode('utf-16-le','surrogatepass');text_key,key_id=(ident() for _ in range(2));region.extend([{'op':'text','id':text_key,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'dynamicBox','id':key_id,'value':text_key}])
                            value=ident();region.append({'op':'jsObjectGetPropertyReceiver','id':value,'object':obj,'key':key_id,'receiver':original});excluded.append(key_id)
                            if default is not None:
                                missing=ident();region.append({'op':'dynamicIs','id':missing,'value':value,'type':{'kind':'jsundefined'}});entry,yes,no,result=(ident() for _ in range(4));fallback=[];replacement,replacement_kind=expression(default,fallback,scope,depth+1);replacement=dynamic_value(replacement,replacement_kind,fallback);blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':missing,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':fallback,'term':{'kind':'yield','value':replacement}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':value}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});value=result
                        temp='@var-pattern-value:'+ident();scope[temp]=(value,'dynamic');mutable[temp]=False
                        if isinstance(name,tuple): assignment={'type':'@varObjectPattern' if name[0]=='object' else '@varArrayPattern','source':{'type':'Identifier','name':temp},'fields':name[1]}
                        else: assignment={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':{'type':'Identifier','name':name},'right':{'type':'Identifier','name':temp}}}
                        region.extend(statements([assignment],scope,mutable,depth+1));scope.pop(temp,None);mutable.pop(temp,None)
                    continue
                if k=='ThrowStatement':
                    argument=item.get('argument',{})
                    if argument.get('type') in ('ObjectExpression','ArrayExpression'): dynamic_literal_ids.add(id(argument))
                    value,t=expression(argument,region,scope,depth+1);value=dynamic_value(value,t,region)
                    region.append({'op':'jsThrow','value':value});break
                if k=='ReturnStatement':
                    if item.get('argument') is None:
                        if returns=='unit': region.append({'op':'returnUnit'});break
                        if returns!='dynamic': fail('UNSUPPORTED_FEATURE','JavaScript undefined return')
                        value=ident();region.append({'op':'jsUndefined','id':value});t='dynamic'
                    else: value,t=expression(item['argument'],region,scope)
                    if returns=='dynamic': value=dynamic_value(value,t,region);t='dynamic'
                    if returns=='bool' and t=='dynamic': converted=ident();region.append({'op':'dynamicUnbox','id':converted,'value':value,'type':descriptor(returns)});value,t=converted,returns
                    if returns=='f64' and t=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value,t=converted,'f64'
                    if t!=returns: fail('INVALID_PROGRAM','JavaScript return type')
                    region.append({'op':'return','value':value});break
                if k=='VariableDeclaration':
                    if id(item) not in allowed_decls or loop or item['kind'] not in ('let','const'): fail('UNSUPPORTED_FEATURE','JavaScript declaration scope')
                    for declaration in item['declarations']:
                        target=declaration['id']
                        if target.get('type')!='Identifier' or declaration.get('init') is None and item['kind']!='let': fail('UNSUPPORTED_FEATURE','JavaScript declaration')
                        var=target['name']
                        forward=var in scope and scope[var][1] in ('cell:tdz-let','cell:tdz-const')
                        if (var in scope and not forward) or var in signatures and not standalone_realm: fail('UNSUPPORTED_FEATURE','JavaScript binding shadowing')
                        if declaration.get('init') is None:
                            value=ident();region.append({'op':'jsUndefined','id':value});t='dynamic'
                        else:
                            if declaration['init'].get('type') in ('ArrowFunctionExpression','FunctionExpression','ClassExpression'): declaration['init']['_inferredName']=var
                            value,t=expression(declaration['init'],region,scope)
                        mutable[var]=item['kind']=='let'
                        if forward:
                            cell=scope[var][0];value=dynamic_value(value,t,region);zero,one,ready,boxed=(ident() for _ in range(4));region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':cell,'index':zero,'value':value},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':ready,'type':{'kind':'bool'},'value':True},{'op':'dynamicBox','id':boxed,'value':ready},{'op':'arrayStore','array':cell,'index':one,'value':boxed}]);continue
                        if var in captured_mutables:
                            if var in dynamic_type_names: value=dynamic_value(value,t,region);t='dynamic'
                            elif var in numeric_update_names and t=='i32':
                                converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value,t=converted,'f64'
                            if t not in ('bool','i32','f64','bigint','text','dynamic','jsobject','symbol'): fail('UNSUPPORTED_FEATURE','mutable accessor capture type')
                            length=ident();zero=ident();cell=ident();value=array_box(value,t,region);region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic' if t in ('text','jsobject','symbol') else t},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}]);scope[var]=(cell,'cell:'+t)
                        else: scope[var]=(value,t)
                elif k=='ExpressionStatement' and item['expression'].get('type')=='CallExpression':
                    expression(item['expression'],region,scope)
                elif k=='ExpressionStatement' and item['expression'].get('type')=='UnaryExpression' and item['expression'].get('operator')=='delete':
                    expression(item['expression'],region,scope)
                elif k=='ExpressionStatement' and item['expression'].get('type')=='AssignmentExpression':
                    assignment=item['expression'];target=assignment['left']
                    if assignment['operator'] in ('&&=','||=','??='):
                        expression(dict(assignment,_statementLogical=True),region,scope,depth+1);continue
                    if assignment['operator'] in ('+=','-=','*=','/=','%=','**=','<<=','>>=','>>>=','&=','|=','^='):
                        if target.get('type')=='MemberExpression': expression(assignment,region,scope,depth+1);continue
                        # Identifier references are evaluated once; retain the old
                        # value before evaluating the right-hand operand. Property
                        # references need a distinct reference model and stay closed.
                        if target.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript compound assignment target')
                        assignment={'type':'AssignmentExpression','operator':'=','left':target,'right':{'type':'BinaryExpression','operator':assignment['operator'][:-1],'left':target,'right':assignment['right']}}
                    if assignment['operator']!='=': fail('UNSUPPORTED_FEATURE','JavaScript assignment')
                    if target.get('type')=='MemberExpression':
                        base_node=target.get('object',{})
                        if target.get('property',{}).get('type')=='PrivateIdentifier':
                            private_key='@private:'+target['property']['name']
                            if private_key not in scope or target.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript private property assignment')
                            obj,obj_kind=expression(base_node,region,scope,depth+1);obj=dynamic_value(obj,obj_kind,region);value,value_kind=expression(assignment['right'],region,scope,depth+1);value=dynamic_value(value,value_kind,region);region.append({'op':'jsPrivateSet','object':obj,'name':scope[private_key][0],'value':value});continue
                        if base_node.get('type')=='Super':
                            expression(assignment,region,scope,depth+1);continue
                        if base_node.get('type')=='Identifier' and base_node.get('name')=='arguments' and 'arguments' not in scope and '@argumentsObject' in scope:
                            key,deferred=arguments_property_key(target,region,scope,depth,defer=True);value,t=expression(assignment['right'],region,scope);value=dynamic_value(value,t,region)
                            if deferred: raw_key=key;key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':raw_key})
                            obj=ident();applied=ident();region.extend([{'op':'dynamicUnbox','id':obj,'value':scope['@argumentsObject'][0],'type':{'kind':'jsobject'}},{'op':'jsObjectSetPropertyReceiver','id':applied,'object':obj,'receiver':scope['@argumentsObject'][0],'key':key,'value':value}])
                            if fn_strict:
                                failed=ident();region.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                            continue
                        base_value=object_global(*expression(base_node,region,scope),base_node,region,scope)
                        if base_value[1]=='jsobject':
                            if target.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript optional assignment')
                            symbol=target.get('computed') and iterator_symbol(target.get('property',{}),scope)
                            deferred_key=None
                            if symbol: key,kt=None,None
                            elif target.get('computed'):
                                raw_key,key_kind=expression(target.get('property',{}),region,scope,depth+1)
                                if key_kind in ('dynamic','jsobject'): deferred_key=(raw_key,key_kind);key,kt=None,'property'
                                elif key_kind=='symbol': key,kt=raw_key,'symbol'
                                else: key,kt=property_key_value(raw_key,key_kind,region),'text'
                            else: key,kt=js_property_key(target,region,scope,depth),'text'
                            value,t=expression(assignment['right'],region,scope);value=dynamic_value(value,t,region)
                            if deferred_key is not None:
                                raw_key,key_kind=deferred_key;raw_key=dynamic_value(raw_key,key_kind,region);key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':raw_key})
                            if has_reflect_receiver:
                                receiver=dynamic_value(base_value[0],'jsobject',region);applied=ident()
                                if symbol:
                                    key=ident();region.append({'op':'jsSymbolIterator','id':key});kt='symbol'
                                region.append({'op':'jsObjectSetReceiver' if kt=='text' else 'jsObjectSetPropertyReceiver','id':applied,'object':base_value[0],'key':key,'value':value,'receiver':receiver})
                                if fn_strict:
                                    failed=ident();region.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                            else: region.append({'op':'jsObjectSetIteratorSymbol','object':base_value[0],'value':value} if symbol else {'op':{'symbol':'jsObjectSetSymbol','property':'jsObjectSetProperty','text':'jsObjectSet'}[kt],'object':base_value[0],'key':key,'value':value})
                            continue
                        if base_value[1] in ('dynamic','text','bool','i32','bigint'):
                            if target.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript optional assignment')
                            receiver=dynamic_value(base_value[0],base_value[1],region)
                            if target.get('computed'):
                                raw_key,key_kind=expression(target.get('property',{}),region,scope,depth+1)
                            else: raw_key,key_kind=js_property_key(target,region,scope,depth),'text'
                            if key_kind in ('symbol','dynamic','jsobject'):
                                value,t=expression(assignment['right'],region,scope);value=dynamic_value(value,t,region)
                                boxed=ident();region.append({'op':'jsPropertyBase','id':boxed,'value':receiver})
                                if key_kind in ('dynamic','jsobject'): raw_key=dynamic_value(raw_key,key_kind,region);key=ident();region.append({'op':'jsToPropertyKeyValue','id':key,'value':raw_key})
                                else: key=raw_key
                                applied=ident();region.append({'op':'jsObjectSetPropertyReceiver','id':applied,'object':boxed,'receiver':receiver,'key':key,'value':value})
                            else:
                                key=property_key_value(raw_key,key_kind,region) if target.get('computed') else raw_key
                                value,t=expression(assignment['right'],region,scope);value=dynamic_value(value,t,region);applied=ident()
                                region.append({'op':'jsPrimitiveSetReceiver','id':applied,'receiver':receiver,'key':key,'value':value})
                            if fn_strict:
                                failed=ident();region.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                            continue
                        if base_value[1].startswith('object:'):
                            obj,name,field_type=object_member(target,scope,region,base_value);value,t=expression(assignment['right'],region,scope)
                            if t!=field_type: fail('UNSUPPORTED_FEATURE','JavaScript object field type')
                            region.append({'op':'store','object':obj,'field':name,'value':value});continue
                        array,element,index=array_member(target,scope,region,base_value);value,t=expression(assignment['right'],region,scope)
                        if element!='dynamic' and t!=element: fail('UNSUPPORTED_FEATURE','JavaScript array assignment type')
                        region.append({'op':'arrayStore','array':array,'index':index,'value':dynamic_value(value,t,region) if element=='dynamic' else array_box(value,element,region)});continue
                    if target.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript assignment')
                    var=target['name']
                    if standalone_realm and var in global_bindings and var in lexical_names and var not in scope:
                        expression(assignment['right'],region,scope,depth+1);region.append({'op':'throw','type':'javascript.ReferenceError'});break
                    if assignment['right'].get('type') in ('ArrowFunctionExpression','FunctionExpression'): assignment['right']['_inferredName']=var
                    if var=='globalThis' and var not in scope and unshadowed_builtin('globalThis',scope):
                        obj=ident();key=ident();present=ident();region.extend([{'op':'jsGlobalObject','id':obj},{'op':'text','id':key,'units':list(map(ord,'globalThis'))},{'op':'jsObjectHas','id':present,'object':obj,'key':key}])
                        value,t=expression(assignment['right'],region,scope);value=dynamic_value(value,t,region)
                        if fn_strict:
                            missing=ident();region.extend([{'op':'not','id':missing,'value':present},{'op':'if','condition':missing,'then':[{'op':'throw','type':'javascript.ReferenceError'}],'else':[]}])
                        receiver=dynamic_value(obj,'jsobject',region);applied=ident();region.append({'op':'jsObjectSetReceiver','id':applied,'object':obj,'key':key,'value':value,'receiver':receiver})
                        if fn_strict:
                            failed=ident();region.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                        continue
                    if var in global_bindings and var not in scope:
                        binding=global_bindings[var]
                        if 'scriptProperty' in binding:
                            prop=binding['scriptProperty']
                            if binding.get('kind')!='dynamic' or not isinstance(prop,str) or not prop: fail('INVALID_FORMAT','JavaScript script global binding')
                            raw=prop.encode('utf-16-le');obj=ident();key=ident();present=ident();region.extend([{'op':'jsGlobalObject','id':obj},{'op':'text','id':key,'units':[raw[i] | raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'jsObjectHas','id':present,'object':obj,'key':key}])
                            value,t=expression(assignment['right'],region,scope);value=dynamic_value(value,t,region)
                            if fn_strict:
                                missing=ident();region.extend([{'op':'not','id':missing,'value':present},{'op':'if','condition':missing,'then':[{'op':'throw','type':'javascript.ReferenceError'}],'else':[]}])
                            receiver=dynamic_value(obj,'jsobject',region);applied=ident();region.append({'op':'jsObjectSetReceiver','id':applied,'object':obj,'key':key,'value':value,'receiver':receiver})
                            if fn_strict:
                                failed=ident();region.extend([{'op':'not','id':failed,'value':applied},{'op':'if','condition':failed,'then':[{'op':'throw','type':'javascript.TypeError'}],'else':[]}])
                            continue
                        if 'lexicalFlag' in binding:
                            flag=binding['lexicalFlag']
                            if binding.get('kind')!='dynamic' or not isinstance(flag,str) or not flag: fail('INVALID_FORMAT','JavaScript lexical binding')
                            value,t=expression(assignment['right'],region,scope);value=dynamic_value(value,t,region)
                            if not binding.get('lexicalInitializer',False):
                                ready=ident();missing=ident();region.extend([{'op':'globalLoad','id':ready,'name':flag,'type':{'kind':'bool'}},{'op':'not','id':missing,'value':ready},{'op':'if','condition':missing,'then':[{'op':'throw','type':'javascript.ReferenceError'}],'else':[]}])
                                if not binding['mutable']:
                                    region.append({'op':'throw','type':'javascript.TypeError'});break
                            region.append({'op':'globalStore','name':binding['name'],'type':{'kind':'dynamic'},'value':value})
                            if binding.get('lexicalInitializer',False):
                                ready=ident();region.extend([{'op':'const','id':ready,'type':{'kind':'bool'},'value':True},{'op':'globalStore','name':flag,'type':{'kind':'bool'},'value':ready}])
                            continue
                        if not binding['mutable']: fail('UNSUPPORTED_FEATURE','immutable JavaScript global')
                        value,t=expression(assignment['right'],region,scope)
                        if binding['kind']=='dynamic':
                            if binding.get('objectOnly') is True and t!='jsobject' and not (t=='dynamic' and nullish_literal(assignment['right'],scope)): fail('UNSUPPORTED_FEATURE','JavaScript object global assignment')
                            value=dynamic_value(value,t,region);t='dynamic'
                        if binding['kind']=='f64' and t=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value,t=converted,'f64'
                        if t!=binding['kind']: fail('INVALID_PROGRAM','JavaScript global type')
                        region.append({'op':'globalStore','name':binding['name'],'type':descriptor(t),'value':value});continue
                    if var not in scope or not mutable[var]: fail('UNRESOLVED_BINDING','JavaScript assignment target')
                    if branch: fail('UNSUPPORTED_FEATURE','JavaScript loop branch assignment')
                    value,t=expression(assignment['right'],region,scope)
                    if scope[var][1] in ('dynamic','cell:dynamic','cell:tdz-let','cell:tdz-const'): value=dynamic_value(value,t,region);t='dynamic'
                    if scope[var][1] in ('f64','cell:f64') and t=='i32': converted=ident();region.append({'op':'i32ToF64','id':converted,'value':value});value,t=converted,'f64'
                    if scope[var][1].startswith('cell:'):
                        if scope[var][1] in ('cell:tdz-let','cell:tdz-const'): guard_lexical_cell(region,scope[var][0])
                        expected='dynamic' if scope[var][1] in ('cell:tdz-let','cell:tdz-const') else scope[var][1][5:]
                        if t!=expected: fail('UNSUPPORTED_FEATURE','JavaScript variable type change')
                        zero=ident();value=array_box(value,t,region);region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':scope[var][0],'index':zero,'value':value}]);continue
                    if t!=scope[var][1]: fail('UNSUPPORTED_FEATURE','JavaScript variable type change')
                    scope[var]=(value,t)
                elif k=='ExpressionStatement':
                    # Evaluate even discarded values: property reads and calls
                    # can invoke accessors or throw.
                    expression(item['expression'],region,scope,depth+1)
                elif k=='TryStatement':
                    handler=item.get('handler');finalizer=item.get('finalizer')
                    if handler is None and finalizer is None: fail('INVALID_FORMAT','JavaScript try statement')
                    param=handler.get('param') if handler is not None else None
                    if param is not None and param.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','nested JavaScript catch binding pattern')
                    catch_name=param.get('name') if param is not None else '@catch:'+ident()
                    pending=[(item.get('block'),False)]+([(handler.get('body'),True)] if handler else [])+([(finalizer,False)] if finalizer else [])
                    while pending:
                        part,in_catch=pending.pop()
                        if isinstance(part,dict):
                            kind=part.get('type')
                            if kind in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'):
                                if in_catch and param is not None and captures_name(part,catch_name): fail('UNSUPPORTED_FEATURE','nested JavaScript catch closure')
                                continue
                            if kind in ('BreakStatement','ContinueStatement'): fail('UNSUPPORTED_FEATURE','nested JavaScript try loop completion')
                            if kind in ('AssignmentExpression','UpdateExpression'):
                                target=part.get('left',part.get('argument',{}));name=target.get('name') if isinstance(target,dict) and target.get('type')=='Identifier' else None
                                if name is not None and name in scope and not scope[name][1].startswith('cell:') and not (in_catch and name==catch_name): fail('UNSUPPORTED_FEATURE','nested JavaScript try local mutation')
                            pending.extend((value,in_catch) for value in part.values())
                        elif isinstance(part,list): pending.extend((value,in_catch) for value in part)
                    body=statements(body_list(item['block']),dict(scope),dict(mutable),depth+1)
                    cleanup=statements(body_list(finalizer),dict(scope),dict(mutable),depth+1) if finalizer is not None else []
                    if handler is None: region.append({'op':'try','body':body,'handlers':[],'finally':cleanup})
                    else:
                        catch_id=ident();catch_scope=dict(scope);catch_scope[catch_name]=(catch_id,'dynamic');catch_mutable=dict(mutable);catch_mutable[catch_name]=True
                        caught=statements(body_list(handler['body']),catch_scope,catch_mutable,depth+1);region.append({'op':'jsTry','body':body,'catchId':catch_id,'catch':caught,'finally':cleanup})
                elif k=='IfStatement':
                    condition,t=expression(item['test'],region,scope)
                    condition=truthy(condition,t,region)
                    yes=body_list(item['consequent']);no=body_list(item['alternate'])
                    if has_assignment(item,scope) and loop:
                        changed=set();stack=[item]
                        while stack:
                            node=stack.pop()
                            if isinstance(node,dict):
                                if node.get('type')=='UpdateExpression': fail('UNSUPPORTED_FEATURE','JavaScript update expression')
                                if node.get('type')=='AssignmentExpression':
                                    if node.get('operator')!='=' or node.get('left',{}).get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript assignment')
                                    target=node['left']['name']
                                    if target not in global_bindings or target in scope: changed.add(target)
                                stack.extend(node.values())
                            elif isinstance(node,list): stack.extend(node)
                        if len(changed)!=1: fail('UNSUPPORTED_FEATURE','JavaScript loop branch multi-variable assignment')
                        var=next(iter(changed))
                        if var not in scope or not mutable[var]: fail('UNRESOLVED_BINDING','JavaScript assignment target')
                        yes_scope=dict(scope);no_scope=dict(scope)
                        yes_body=statements(yes,yes_scope,dict(mutable),depth+1,loop=True)
                        no_body=statements(no,no_scope,dict(mutable),depth+1,loop=True)
                        entry=ident();yb=ident();nb=ident();result=ident()
                        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yb,'trueArgs':[],'falseTarget':nb,'falseArgs':[]}},
                                {'id':yb,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_scope[var][0]}},
                                {'id':nb,'params':[],'body':no_body,'term':{'kind':'yield','value':no_scope[var][0]}}]
                        blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':scope[var][1]},'entry':entry,'args':[],'blocks':blocks})
                        scope[var]=(result,scope[var][1]);continue
                    if has_assignment(item,scope) and not loop:
                        tail=items[position+1:]
                        region.append({'op':'if','condition':condition,'then':statements(yes+tail,dict(scope),dict(mutable),depth+1),'else':statements(no+tail,dict(scope),dict(mutable),depth+1)})
                        return region
                    region.append({'op':'if','condition':condition,'then':statements(yes,dict(scope),dict(mutable),depth+1,branch=True,loop=loop),'else':statements(no,dict(scope),dict(mutable),depth+1,branch=True,loop=loop)})
                elif k in ('WhileStatement','ForStatement'):
                    if branch: fail('UNSUPPORTED_FEATURE','JavaScript loop in branch')
                    body_items=body_list(item['body']);test_node=item.get('test');guarded_break=False
                    if body_items and body_items[0].get('type')=='IfStatement':
                        guard=body_items[0];yes=body_list(guard.get('consequent'))
                        if guard.get('alternate') is None and len(yes)==1 and yes[0].get('type')=='BreakStatement' and yes[0].get('label') is None:
                            test_node={'type':'LogicalExpression','operator':'&&','left':test_node or {'type':'Literal','value':True},'right':{'type':'UnaryExpression','operator':'!','argument':guard['test']}}
                            body_items=body_items[1:];guarded_break=True
                        elif guard.get('alternate') is None and len(yes)==1 and yes[0].get('type')=='ContinueStatement' and yes[0].get('label') is None:
                            body_items=[{'type':'IfStatement','test':guard['test'],'consequent':{'type':'BlockStatement','body':[]},'alternate':{'type':'BlockStatement','body':body_items[1:]}}]
                    if k=='ForStatement':
                        init=item.get('init');update=item.get('update')
                        if item.get('test') is None and not guarded_break: fail('UNSUPPORTED_FEATURE','JavaScript for condition')
                        if init is not None:
                            if init.get('type')!='AssignmentExpression': fail('UNSUPPORTED_FEATURE','JavaScript for initializer')
                            region.extend(statements([{'type':'ExpressionStatement','expression':init}],scope,mutable,depth+1,loop=loop))
                        if update is not None:
                            if update.get('type')!='AssignmentExpression': fail('UNSUPPORTED_FEATURE','JavaScript for update')
                            body_items=body_items+[{'type':'ExpressionStatement','expression':update}]
                    names=list(scope);state=[];inner={}
                    for variable in names:
                        initial,t=scope[variable];slot=ident();done=ident();state.append({'id':slot,'initial':initial,'result':done});inner[variable]=(slot,t)
                    condition=[];test,t=expression(test_node,condition,inner)
                    if t!='bool': fail('UNSUPPORTED_FEATURE','JavaScript truthiness')
                    body_scope=dict(inner);body=statements(body_items,body_scope,dict(mutable),depth+1,loop=True)
                    region.append({'op':'loop','state':state,'condition':condition,'test':test,'body':body,'next':[body_scope[x][0] for x in names]})
                    for variable,state_item in zip(names,state): scope[variable]=(state_item['result'],scope[variable][1])
                else: fail('UNSUPPORTED_FEATURE','JavaScript statement')
            return region
        def contains_loop(items):
            pending=list(items)
            while pending:
                item=pending.pop()
                if isinstance(item,dict):
                    if item.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): continue
                    if item.get('type') in ('WhileStatement','DoWhileStatement','ForStatement','ForOfStatement','TryStatement','ThrowStatement','LabeledStatement','SwitchStatement'): return True
                    pending.extend(item.values())
                elif isinstance(item,list): pending.extend(item)
            return False
        def cfg_record(item,depth=0,handled=False):
            if depth>64: fail('RESOURCE_LIMIT','JavaScript control depth')
            kind=item.get('type')
            if kind=='EmptyStatement': return {'kind':'sequence','items':[]}
            if kind=='BlockStatement': return {'kind':'sequence','items':[cfg_record(x,depth+1,handled) for x in item['body']]}
            if kind in ('VariableDeclaration','@varObjectPattern','@varArrayPattern'): return {'kind':'local','source':item}
            if kind=='ExpressionStatement': return {'kind':'local','source':item}
            if kind=='ReturnStatement': return {'kind':'return','source':item,'cleanupOnReturn':True}
            if kind=='ThrowStatement': return {'kind':'return','source':item}
            if kind in ('BreakStatement','ContinueStatement'):
                label=item.get('label')
                if label is not None and label.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript loop label')
                result={'kind':'break' if kind=='BreakStatement' else 'continue'}
                if label is not None: result['label']=label['name']
                return result
            if kind=='LabeledStatement':
                labels=[];body=item
                while body.get('type')=='LabeledStatement':
                    label=body.get('label',{})
                    if label.get('type')!='Identifier' or label['name'] in labels: fail('UNSUPPORTED_FEATURE','JavaScript nested label')
                    labels.append(label['name']);body=body.get('body',{})
                    if len(labels)>64: fail('RESOURCE_LIMIT','JavaScript label depth')
                result=cfg_record(body,depth+1,handled)
                if body.get('type') not in ('WhileStatement','DoWhileStatement','ForStatement','ForOfStatement'):
                    for label in reversed(labels): result={'kind':'labelBlock','label':label,'body':result}
                    return result
                loop=result if result.get('kind')=='loop' else result['items'][-1]
                if loop.get('kind')!='loop' or loop.get('label') is not None or loop.get('labels') is not None: fail('UNSUPPORTED_FEATURE','JavaScript nested loop label')
                loop['labels']=labels;return result
            if kind=='TryStatement':
                handler=item.get('handler');finalizer=item.get('finalizer')
                if handler is None and finalizer is None: fail('UNSUPPORTED_FEATURE','JavaScript CFG try form')
                catch_name=None;catch_cells=[];catch_properties=[];catch_locals=[];catch_object=False;catch_array=None;catch_rest=None
                if handler is not None:
                    param=handler.get('param');catch_name='__p_catch_'+ident()
                    if catch_name in scope or catch_name in global_bindings or catch_name in signatures: fail('CONFLICT','JavaScript catch identity')
                    bindings=[]
                    if param is None: pass
                    elif param.get('type')=='Identifier': bindings.append((param['name'],catch_name,None))
                    elif param.get('type')=='ObjectPattern':
                        catch_object=True
                        properties=param.get('properties',[])
                        for property_index,prop in enumerate(properties):
                            if prop.get('type')=='RestElement':
                                value=prop.get('argument',{})
                                if property_index!=len(properties)-1 or value.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript catch object rest')
                                local='__p_catch_'+ident();bindings.append((value['name'],local,None));catch_rest=local;continue
                            key=prop.get('key',{});value=prop.get('value',{});default=None
                            if value.get('type')=='AssignmentPattern': default=value.get('right');value=value.get('left',{})
                            raw=key.get('name') if not prop.get('computed') and key.get('type')=='Identifier' else key.get('value') if key.get('type')=='Literal' else None
                            if prop.get('type')!='Property' or prop.get('kind')!='init' or prop.get('method') or value.get('type')!='Identifier' or not isinstance(raw,(str,int)) or isinstance(raw,bool): fail('UNSUPPORTED_FEATURE','JavaScript catch object binding pattern')
                            local='__p_catch_'+ident();bindings.append((value['name'],local,str(raw)));catch_properties.append((local,str(raw),default))
                        if len({original for original,_,_ in bindings})!=len(bindings): fail('INVALID_PROGRAM','duplicate JavaScript catch binding')
                    elif param.get('type')=='ArrayPattern':
                        catch_array=[]
                        elements=param.get('elements',[])
                        for element_index,value in enumerate(elements):
                            if value is None: catch_array.append(None);continue
                            rest=value.get('type')=='RestElement';default=None
                            if rest:
                                if element_index!=len(elements)-1: fail('UNSUPPORTED_FEATURE','JavaScript catch array rest')
                                value=value.get('argument',{})
                            elif value.get('type')=='AssignmentPattern': default=value.get('right');value=value.get('left',{})
                            if value.get('type')!='Identifier': fail('UNSUPPORTED_FEATURE','JavaScript catch array binding pattern')
                            local='__p_catch_'+ident();bindings.append((value['name'],local,None));catch_array.append({'name':local,'default':default,'rest':rest})
                        if len({original for original,_,_ in bindings})!=len(bindings): fail('INVALID_PROGRAM','duplicate JavaScript catch binding')
                    else: fail('UNSUPPORTED_FEATURE','JavaScript catch binding pattern')
                    def mentions_name(value,name):
                        todo=[value]
                        while todo:
                            part=todo.pop()
                            if isinstance(part,dict):
                                if part.get('type')=='Identifier' and part.get('name')==name: return True
                                todo.extend(part.values())
                            elif isinstance(part,list): todo.extend(part)
                        return False
                    def binds_name(pattern,name):
                        if not isinstance(pattern,dict): return False
                        kind=pattern.get('type')
                        if kind=='Identifier': return pattern.get('name')==name
                        if kind=='AssignmentPattern': return binds_name(pattern.get('left'),name)
                        if kind=='RestElement': return binds_name(pattern.get('argument'),name)
                        if kind=='ArrayPattern': return any(binds_name(value,name) for value in pattern.get('elements',[]))
                        if kind=='ObjectPattern': return any(binds_name(prop.get('argument') if prop.get('type')=='RestElement' else prop.get('value'),name) for prop in pattern.get('properties',[]))
                        return False
                    def lower_default_scope(local,default):
                        if default is None: return
                        position=next(index for index,(_,name,_) in enumerate(bindings) if name==local)
                        if any(mentions_name(default,original) for original,_,_ in bindings[position:]): fail('UNSUPPORTED_FEATURE','JavaScript catch default TDZ')
                        replacements={original:name for original,name,_ in bindings[:position]}
                        def rename_default(node):
                            if isinstance(node,list):
                                for value in node: rename_default(value)
                            elif isinstance(node,dict):
                                nested_kind=node.get('type')
                                if nested_kind in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'): fail('UNSUPPORTED_FEATURE','JavaScript catch default closure')
                                if nested_kind=='Identifier' and node.get('name') in replacements: node['name']=replacements[node['name']]
                                elif nested_kind=='MemberExpression' and not node.get('computed'): rename_default(node.get('object'))
                                elif nested_kind=='Property' and not node.get('computed'):
                                    if node.get('shorthand') and node.get('value',{}).get('name') in replacements: node['shorthand']=False
                                    rename_default(node.get('value'))
                                else:
                                    for value in node.values(): rename_default(value)
                        rename_default(default)
                    for local,_,default in catch_properties: lower_default_scope(local,default)
                    for element in catch_array or []:
                        if element is not None: lower_default_scope(element['name'],element['default'])
                    for original,local,_ in bindings:
                        pending=[handler['body']];closure=False;assigned=False
                        while pending:
                            candidate=pending.pop()
                            if isinstance(candidate,dict):
                                nested_kind=candidate.get('type')
                                if nested_kind in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'):
                                    closure=True
                                    if binds_name(candidate.get('id'),original) or any(binds_name(p,original) for p in candidate.get('params',[])): fail('UNSUPPORTED_FEATURE','JavaScript nested catch shadow')
                                if nested_kind=='CatchClause' and binds_name(candidate.get('param'),original): continue
                                if nested_kind=='VariableDeclarator' and binds_name(candidate.get('id'),original): fail('UNSUPPORTED_FEATURE','JavaScript nested catch shadow')
                                if nested_kind in ('AssignmentExpression','UpdateExpression') and candidate.get('left',candidate.get('argument',{})).get('type')=='Identifier' and candidate.get('left',candidate.get('argument',{})).get('name')==original: assigned=True
                                pending.extend(candidate.values())
                            elif isinstance(candidate,list): pending.extend(candidate)
                        if closure and assigned: catch_cells.append(local)
                        def rename_catch(node):
                            if isinstance(node,list):
                                for value in node: rename_catch(value)
                            elif isinstance(node,dict):
                                nested_kind=node.get('type')
                                if nested_kind=='Identifier' and node.get('name')==original: node['name']=local
                                elif nested_kind=='CatchClause' and binds_name(node.get('param'),original): return
                                elif nested_kind=='MemberExpression' and not node.get('computed'): rename_catch(node.get('object'))
                                elif nested_kind=='Property' and not node.get('computed'):
                                    if node.get('shorthand') and node.get('value',{}).get('name')==original: node['shorthand']=False
                                    rename_catch(node.get('value'))
                                elif nested_kind in ('BreakStatement','ContinueStatement'): return
                                elif nested_kind=='LabeledStatement': rename_catch(node.get('body'))
                                else:
                                    for value in node.values(): rename_catch(value)
                        rename_catch(handler['body']);mutable[local]=assigned;catch_locals.append(local)
                    if not bindings: mutable[catch_name]=False
                locals_declared={param['name'] for param in fn['params']};pending=[fn['body']]
                while pending:
                    candidate=pending.pop()
                    if isinstance(candidate,dict):
                        if candidate.get('type')=='VariableDeclarator' and candidate.get('id',{}).get('type')=='Identifier': locals_declared.add(candidate['id']['name'])
                        pending.extend(candidate.values())
                    elif isinstance(candidate,list): pending.extend(candidate)
                if catch_name is not None:
                    if catch_name in locals_declared: fail('UNSUPPORTED_FEATURE','JavaScript catch binding shadow')
                    locals_declared.add(catch_name)
                    locals_declared.update(catch_locals)
                roots=[item['block']]+([finalizer] if finalizer is not None else [])+([handler['body']] if handler is not None else []);pending=list(roots);iterator_declarations=set();stateful=False;stateful_names=set()
                while pending:
                    candidate=pending.pop()
                    if isinstance(candidate,dict):
                        if candidate.get('type')=='ForOfStatement' and candidate.get('left',{}).get('type')=='VariableDeclaration': iterator_declarations.add(id(candidate['left']))
                        pending.extend(candidate.values())
                    elif isinstance(candidate,list): pending.extend(candidate)
                pending=list(roots)
                while pending:
                    candidate=pending.pop()
                    if isinstance(candidate,dict):
                        if candidate.get('type')=='UpdateExpression' or candidate.get('type')=='VariableDeclaration' and id(candidate) not in iterator_declarations and id(candidate) not in lexical_ids: fail('UNSUPPORTED_FEATURE','JavaScript CFG try local mutation')
                        if candidate.get('type')=='ForOfStatement' and candidate.get('left',{}).get('type')=='Identifier':
                            target=candidate['left']['name']
                            if target in locals_declared and target not in captured_mutables: stateful=True;stateful_names.add(target)
                        if candidate.get('type')=='AssignmentExpression':
                            target=candidate.get('left',{})
                            if target.get('type')=='Identifier':
                                if target['name'] not in global_bindings and target['name'] not in locals_declared: fail('UNSUPPORTED_FEATURE','JavaScript CFG try assignment')
                                if target['name'] in locals_declared and target['name'] not in captured_mutables: stateful=True;stateful_names.add(target['name'])
                            elif target.get('type')!='MemberExpression': fail('UNSUPPORTED_FEATURE','JavaScript CFG try assignment')
                        pending.extend(candidate.values())
                    elif isinstance(candidate,list): pending.extend(candidate)
                cleanup=cfg_record(finalizer,depth+1,handled) if finalizer is not None else {'kind':'sequence','items':[]}
                if handler is not None:
                    handler_body=cfg_record(handler['body'],depth+1,handled)
                    prefix=[]
                    if catch_object: prefix.append({'kind':'local','synthetic':'catchObjectRequire','name':catch_name})
                    if catch_array is not None:
                        prefix.append({'kind':'local','synthetic':'catchArrayBind','source':catch_name,'names':catch_array})
                        prefix.extend({'kind':'local','synthetic':'catchCellInit','name':element['name']} for element in catch_array if element is not None and element['name'] in catch_cells)
                    for local,key,default in catch_properties:
                        prefix.append({'kind':'local','synthetic':'catchPropertyBind','name':local,'source':catch_name,'key':key,'default':default})
                        if local in catch_cells: prefix.append({'kind':'local','synthetic':'catchCellInit','name':local})
                    if catch_rest is not None:
                        prefix.append({'kind':'local','synthetic':'catchRestBind','name':catch_rest,'source':catch_name,'keys':[key for _,key,_ in catch_properties]})
                        if catch_rest in catch_cells: prefix.append({'kind':'local','synthetic':'catchCellInit','name':catch_rest})
                    if catch_name in catch_cells: prefix.append({'kind':'local','synthetic':'catchCellInit','name':catch_name})
                    if prefix: handler_body={'kind':'sequence','items':prefix+[handler_body]}
                    return {'kind':'jsTry','stateful':stateful,'statefulNames':sorted(stateful_names),'body':cfg_record(item['block'],depth+1,True),'catchName':catch_name,'catch':handler_body,'finally':cleanup}
                return {'kind':'try','stateful':stateful,'statefulNames':sorted(stateful_names),'body':cfg_record(item['block'],depth+1,handled),'handlers':[],'finally':cleanup}
            if kind=='SwitchStatement':
                token=ident();name='__p_switch_'+token
                pending=[fn['body']]+fn['params']
                while pending:
                    candidate=pending.pop()
                    if isinstance(candidate,dict):
                        if candidate.get('type')=='Identifier' and candidate.get('name')==name: fail('CONFLICT','JavaScript switch temporary')
                        pending.extend(candidate.values())
                    elif isinstance(candidate,list): pending.extend(candidate)
                if name in global_bindings or name in signatures: fail('CONFLICT','JavaScript switch temporary')
                cases=[]
                for case in item.get('cases',[]):
                    if case.get('type')!='SwitchCase' or any(x.get('type') in ('FunctionDeclaration','ClassDeclaration') or x.get('type')=='VariableDeclaration' and id(x) not in allowed_decls for x in case.get('consequent',[])): fail('UNSUPPORTED_FEATURE','JavaScript switch lexical declaration')
                    test=case.get('test');condition=None if test is None else {'type':'BinaryExpression','operator':'===','left':{'type':'Identifier','name':name},'right':test}
                    cases.append({'condition':condition,'body':{'kind':'sequence','items':[cfg_record(x,depth+1,handled) for x in case.get('consequent',[])]}})
                if sum(case['condition'] is None for case in cases)>1: fail('INVALID_FORMAT','JavaScript switch default')
                return {'kind':'sequence','items':[{'kind':'local','synthetic':'switchInit','name':name,'source':item['discriminant']},{'kind':'switch','cases':cases,'dropNames':[name]}]}
            if kind=='IfStatement':
                return {'kind':'if','condition':item['test'],'then':cfg_record(item['consequent'],depth+1,handled),'else':cfg_record(item['alternate'],depth+1,handled) if item.get('alternate') is not None else {'kind':'sequence','items':[]}}
            if kind=='ForOfStatement':
                declaration=item.get('left',{});decls=declaration.get('declarations',[]);member=declaration.get('type')=='MemberExpression';existing=member or declaration.get('type')=='Identifier'
                if item.get('await'): fail('UNSUPPORTED_FEATURE','JavaScript for-of binding')
                if existing:
                    if member and declaration.get('optional'): fail('UNSUPPORTED_FEATURE','JavaScript for-of optional assignment')
                    name=None if member else declaration['name']
                    if name in signatures: fail('UNSUPPORTED_FEATURE','JavaScript for-of existing binding')
                else:
                    if declaration.get('type')!='VariableDeclaration' or declaration.get('kind') not in ('let','const') or len(decls)!=1 or decls[0].get('id',{}).get('type')!='Identifier' or decls[0].get('init') is not None: fail('UNSUPPORTED_FEATURE','JavaScript for-of binding')
                    name=decls[0]['id']['name']
                    if name in scope or name in global_bindings or name in signatures: fail('UNSUPPORTED_FEATURE','JavaScript for-of shadowing')
                    pending=[fn['body']]
                    while pending:
                        candidate=pending.pop()
                        if isinstance(candidate,dict):
                            if candidate is item: continue
                            if candidate.get('type')=='Identifier' and candidate.get('name')==name: fail('UNSUPPORTED_FEATURE','JavaScript for-of binding escape or shadowing')
                            pending.extend(candidate.values())
                        elif isinstance(candidate,list): pending.extend(candidate)
                # Captured let bindings must be distinct for each iteration.
                # Supported object methods/accessors already close over cells.
                capture=not existing and declaration['kind']=='let' and captures_name(item['body'],name)
                if capture: captured_mutables.add(name)
                token=ident();source='__p_forof_source_'+token;counter='__p_forof_counter_'+token;cache='__p_forof_cache_'+token
                names={p['name'] for p in fn['params']};pending=[fn['body']]
                while pending:
                    candidate=pending.pop()
                    if isinstance(candidate,dict):
                        if candidate.get('type')=='Identifier': names.add(candidate.get('name'))
                        pending.extend(candidate.values())
                    elif isinstance(candidate,list): pending.extend(candidate)
                if any(x in names or x in global_bindings or x in signatures for x in (source,counter,cache)): fail('CONFLICT','JavaScript for-of temporary name')
                init={'kind':'local','synthetic':'forOfInit','source':item['right'],'binding':name,'mutable':existing or declaration['kind']=='let','existing':existing,'member':member,'array':source,'counter':counter,'cache':cache,'userIteratorSafe':safe_user_iterator_body(item['body']),'userIteratorGuardable':guardable_user_iterator_body(item['body']),'capture':capture}
                value={'kind':'local','synthetic':'forOfValue','binding':name,'array':source,'counter':counter,'cache':cache,'capture':capture,'existing':existing,'target':declaration if member else None}
                post={'kind':'local','synthetic':'forOfAdvance','counter':counter}
                loop={'kind':'loop','condition':{'synthetic':'forOfCondition','array':source,'counter':counter,'cache':cache},'body':{'kind':'sequence','items':[value,cfg_record(item['body'],depth+1,handled)]},'post':post,'breakCleanup':{'kind':'local','synthetic':'forOfBreakCleanup','array':source},'throwGuardBinding':source if (existing or not safe_user_iterator_body(item['body'])) and guardable_user_iterator_body(item['body']) else None,'completionGuardBinding':source if iterator_body_needs_completion_guard(item['body']) and guardable_user_iterator_body(item['body']) else None}
                return {'kind':'sequence','items':[init,loop]}
            if kind in ('WhileStatement','DoWhileStatement','ForStatement'):
                condition=item.get('test')
                if condition is None: condition={'type':'Literal','value':True}
                post={'kind':'sequence','items':[]};prefix=[];captured_for=[]
                if kind=='ForStatement':
                    init=item.get('init');update=item.get('update')
                    if init is not None:
                        if init.get('type')=='VariableDeclaration':
                            declarations=init.get('declarations',[])
                            if init.get('kind') not in ('let','const') or not declarations or any(decl.get('id',{}).get('type')!='Identifier' for decl in declarations): fail('UNSUPPORTED_FEATURE','JavaScript for local declaration')
                            local_names=[decl['id']['name'] for decl in declarations]
                            if len(set(local_names))!=len(local_names) or any(name in scope or name in global_bindings or name in signatures for name in local_names): fail('UNSUPPORTED_FEATURE','JavaScript for local shadowing')
                            pending=[fn['body']]
                            while pending:
                                candidate=pending.pop()
                                if candidate is item: continue
                                if isinstance(candidate,dict):
                                    if candidate.get('type')=='Identifier' and candidate.get('name') in local_names: fail('UNSUPPORTED_FEATURE','JavaScript for local escape or shadowing')
                                    pending.extend(candidate.values())
                                elif isinstance(candidate,list): pending.extend(candidate)
                            if init['kind']=='let':
                                pending_updates=[item.get('body'),item.get('update')]
                                while pending_updates:
                                    candidate=pending_updates.pop()
                                    if isinstance(candidate,list): pending_updates.extend(candidate);continue
                                    if not isinstance(candidate,dict): continue
                                    if candidate.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression'): continue
                                    target=candidate.get('argument',{}) if candidate.get('type')=='UpdateExpression' else {}
                                    if target.get('type')=='Identifier' and target.get('name') in local_names:
                                        numeric_update_names.add(target['name']);captured_mutables.add(target['name'])
                                    pending_updates.extend(candidate.values())
                                for name in local_names:
                                    captured=captures_name(item,name)
                                    if captured: captured_for.append(name);captured_mutables.add(name)
                            allowed_decls.add(id(init));prefix.append({'kind':'local','source':init})
                        elif init.get('type') in ('AssignmentExpression','SequenceExpression'):
                            parts=init.get('expressions',[]) if init['type']=='SequenceExpression' else [init]
                            if not parts or any(part.get('type')!='AssignmentExpression' for part in parts): fail('UNSUPPORTED_FEATURE','JavaScript for initializer')
                            prefix.extend({'kind':'local','source':{'type':'ExpressionStatement','expression':part}} for part in parts)
                        else: fail('UNSUPPORTED_FEATURE','JavaScript for initializer')
                    if update is not None:
                        parts=update.get('expressions',[]) if update.get('type')=='SequenceExpression' else [update]
                        if not parts or any(part.get('type')!='AssignmentExpression' and not (part.get('type')=='UpdateExpression' and part.get('argument',{}).get('type') in ('MemberExpression','Identifier')) for part in parts): fail('UNSUPPORTED_FEATURE','JavaScript for update')
                        post={'kind':'sequence','items':[{'kind':'local','source':{'type':'ExpressionStatement','expression':part}} for part in parts]}
                    if captured_for:
                        post={'kind':'sequence','items':[{'kind':'local','synthetic':'forCloneBindings','bindings':captured_for},post]}
                body=cfg_record(item['body'],depth+1,handled)
                if captured_for: prefix.append({'kind':'local','synthetic':'forCloneBindings','bindings':captured_for})
                prefix.append({'kind':'loop','condition':condition,'body':body,'post':post,'postTest':kind=='DoWhileStatement'})
                return {'kind':'sequence','items':prefix}
            fail('UNSUPPORTED_FEATURE','JavaScript CFG statement')
        forward_lexical_cells(top,scope,mutable,parameter_cells)
        local_function_nodes=[item for item in top if item.get('type')=='FunctionDeclaration'];local_function_names={item.get('id',{}).get('name') for item in local_function_nodes};hoisted_cells={}
        if len(local_function_names)!=len(local_function_nodes): fail('UNSUPPORTED_FEATURE','duplicate JavaScript function declarations')
        for declaration in local_function_nodes:
            name=declaration.get('id',{}).get('name')
            if not isinstance(name,str) or not name or name in scope or name in lexical_names or name in signatures and not standalone_realm: fail('UNSUPPORTED_FEATURE','JavaScript function declaration binding')
            length=ident();index=ident();cell=ident();parameter_cells.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':index,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length}]);scope[name]=(cell,'cell:dynamic');mutable[name]=True;hoisted_cells[name]=(cell,index)
        for declaration in local_function_nodes:
            name=declaration['id']['name'];function_node=dict(declaration,type='FunctionExpression',id=None,_inferredName=name);value,kind=expression(function_node,parameter_cells,scope)
            if kind!='dynamic': fail('INVALID_PROGRAM','JavaScript function declaration value')
            cell,index=hoisted_cells[name];parameter_cells.append({'op':'arrayStore','array':cell,'index':index,'value':value})
        if local_function_nodes: top=[item for item in top if item.get('type')!='FunctionDeclaration']
        if contains_loop(top):
            # Permit block-local bindings only when their lexical
            # extent can be proved without changing the CFG's name model.
            # All occurrences must follow the declaration in its block;
            # shadowing and escaping binding names remain rejected.
            control_root={'type':'BlockStatement','body':top};lexical=[];pending=[control_root]
            while pending:
                candidate=pending.pop()
                if isinstance(candidate,dict):
                    if candidate.get('type') in ('FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'): continue
                    if candidate.get('type')=='BlockStatement' and candidate is not control_root or candidate.get('type')=='SwitchCase':
                        items=candidate.get('consequent',[]) if candidate.get('type')=='SwitchCase' else candidate.get('body',[])
                        for index,statement in enumerate(items):
                            if statement.get('type')=='VariableDeclaration':
                                declarations=statement.get('declarations',[])
                                if statement.get('kind') not in ('const','let') or not declarations: fail('UNSUPPORTED_FEATURE','JavaScript CFG local declaration')
                                for offset,declaration in enumerate(declarations):
                                    if declaration.get('id',{}).get('type')!='Identifier' or declaration.get('init') is None and statement.get('kind')!='let': fail('UNSUPPORTED_FEATURE','JavaScript CFG local declaration')
                                    lexical.append((statement,declaration['id'],declarations[offset+1:]+items[index+1:]))
                    pending.extend(candidate.values())
                elif isinstance(candidate,list): pending.extend(candidate)
            lexical_work=0
            for declaration,binding,following in lexical:
                name=binding['name']
                if name in global_bindings or name in signatures: fail('UNSUPPORTED_FEATURE','JavaScript CFG lexical shadowing')
                allowed={id(binding)};pending=list(following)
                while pending:
                    lexical_work+=1
                    if lexical_work>2000000: fail('RESOURCE_LIMIT','JavaScript lexical analysis')
                    candidate=pending.pop()
                    if isinstance(candidate,dict):
                        if candidate.get('type')=='Identifier' and candidate.get('name')==name: allowed.add(id(candidate))
                        pending.extend(candidate.values())
                    elif isinstance(candidate,list): pending.extend(candidate)
                pending=[fn['body']]+fn['params']
                while pending:
                    lexical_work+=1
                    if lexical_work>2000000: fail('RESOURCE_LIMIT','JavaScript lexical analysis')
                    candidate=pending.pop()
                    if isinstance(candidate,dict):
                        if candidate.get('type')=='VariableDeclarator' and candidate.get('id',{}).get('name')==name and candidate['id'] is not binding: fail('UNSUPPORTED_FEATURE','JavaScript CFG lexical shadowing')
                        if candidate.get('type')=='Identifier' and candidate.get('name')==name and id(candidate) not in allowed: fail('UNSUPPORTED_FEATURE','JavaScript CFG lexical scope')
                        pending.extend(candidate.values())
                    elif isinstance(candidate,list): pending.extend(candidate)
                allowed_decls.add(id(declaration))
                if declaration['kind']=='let': captured_mutables.add(name)
            lexical_ids={id(declaration) for declaration,_,_ in lexical}
            records={'kind':'sequence','items':[cfg_record(item) for item in top]}
            def cfg_condition(node,region,local):
                if isinstance(node,dict) and node.get('synthetic')=='forOfCondition':
                    array,kind=local[node['array']];index,index_kind=local[node['counter']]
                    if kind in ('jsiterator','jsuseriterator'):
                        value=ident();done=ident();test=ident();region.extend([{'op':'jsIteratorNext','id':value,'iterator':array},{'op':'jsIteratorDone','id':done,'iterator':array},{'op':'not','id':test,'value':done}]);local[node['cache']]=(value,'dynamic');return test,'bool'
                    if kind!='text' and not kind.startswith('array:') or index_kind!='i32': fail('INVALID_PROGRAM','JavaScript for-of state')
                    length=ident();test=ident();region.extend([{'op':'codePointLength','id':length,'text':array} if kind=='text' else {'op':'arrayLength','id':length,'array':array},{'op':'lt','id':test,'left':index,'right':length}]);return test,'bool'
                value,t=expression(node,region,local);return truthy(value,t,region),'bool'
            def cfg_leaf(item,local,depth):
                synthetic=item.get('synthetic');region=[]
                if synthetic=='catchArrayBind':
                    original=local[item['source']][0];boxed,symbol,method,called,obj,iterator=(ident() for _ in range(6))
                    region.extend([{'op':'jsToObject','id':boxed,'value':original},{'op':'jsSymbolIterator','id':symbol},{'op':'jsObjectGetPropertyReceiver','id':method,'object':boxed,'key':symbol,'receiver':original},{'op':'jsCall','id':called,'function':method,'receiver':original,'args':[]},{'op':'jsRequireObject','id':obj,'value':called},{'op':'jsIteratorFromObject','id':iterator,'object':obj}])
                    for element in item['names']:
                        if element is not None and element['rest']:
                            array,zero,one,index,last,value,done,proceed,keybox,key,next_index,wrapped=(ident() for _ in range(12))
                            region.extend([{'op':'jsArrayNew','id':array},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'loop','state':[{'id':index,'initial':zero,'result':last}],'condition':[{'op':'jsIteratorNext','id':value,'iterator':iterator},{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':proceed,'value':done}],'test':proceed,'body':[{'op':'dynamicBox','id':keybox,'value':index},{'op':'jsToPropertyKeyValue','id':key,'value':keybox},{'op':'jsObjectDefinePropertyData','object':array,'key':key,'value':value},{'op':'add','id':next_index,'left':index,'right':one}],'next':[next_index]},{'op':'dynamicBox','id':wrapped,'value':array}]);local[element['name']]=(wrapped,'dynamic');continue
                        value=ident();region.append({'op':'jsIteratorNext','id':value,'iterator':iterator})
                        if element is None: continue
                        if element['default'] is not None:
                            length,zero,scratch,missing=(ident() for _ in range(4));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':scratch,'element':{'kind':'dynamic'},'length':length},{'op':'dynamicIs','id':missing,'value':value,'type':{'kind':'jsundefined'}}]);fallback_body=[];fallback,kind=expression(element['default'],fallback_body,local,depth+1);fallback=dynamic_value(fallback,kind,fallback_body);entry,yes,no,result,saved=(ident() for _ in range(5));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':missing,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':fallback_body,'term':{'kind':'yield','value':fallback}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':value}}];blocks.sort(key=lambda block:block['id']);region.extend([{'op':'jsIteratorGuardThrow','iterator':iterator,'body':[{'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks},{'op':'arrayStore','array':scratch,'index':zero,'value':result}]},{'op':'arrayLoad','id':saved,'array':scratch,'index':zero}]);value=saved
                        local[element['name']]=(value,'dynamic')
                    done,unfinished=(ident() for _ in range(2));region.extend([{'op':'jsIteratorDone','id':done,'iterator':iterator},{'op':'not','id':unfinished,'value':done},{'op':'if','condition':unfinished,'then':[{'op':'jsIteratorClose','iterator':iterator}],'else':[]}]);return region
                if synthetic=='catchRestBind':
                    original=local[item['source']][0];source,obj,parent,parent_box,result=(ident() for _ in range(5));region.extend([{'op':'jsToObject','id':source,'value':original},{'op':'jsObjectNew','id':obj},{'op':'jsObjectDefaultPrototype','id':parent},{'op':'dynamicBox','id':parent_box,'value':parent},{'op':'jsObjectSetPrototype','object':obj,'prototype':parent_box}]);excluded=[]
                    for text_key in item['keys']:
                        raw=text_key.encode('utf-16-le','surrogatepass');key,boxed=(ident() for _ in range(2));region.extend([{'op':'text','id':key,'units':[raw[i]|raw[i+1]<<8 for i in range(0,len(raw),2)]},{'op':'dynamicBox','id':boxed,'value':key}]);excluded.append(boxed)
                    copy_object_excluding(obj,source,excluded,region);region.append({'op':'dynamicBox','id':result,'value':obj});local[item['name']]=(result,'dynamic');return region
                if synthetic=='catchObjectRequire':
                    obj=ident();region.append({'op':'jsToObject','id':obj,'value':local[item['name']][0]});return region
                if synthetic=='catchPropertyBind':
                    data=item['key'].encode('utf-16-le','surrogatepass');key,value=(ident() for _ in range(2));region.extend([{'op':'text','id':key,'units':[data[i]|data[i+1]<<8 for i in range(0,len(data),2)]},{'op':'jsPrimitiveGetReceiver' if has_reflect_receiver else 'jsPrimitiveGet','id':value,'value':local[item['source']][0],'key':key}])
                    if item.get('default') is not None:
                        missing=ident();region.append({'op':'dynamicIs','id':missing,'value':value,'type':{'kind':'jsundefined'}});default_body=[];fallback,kind=expression(item['default'],default_body,local,depth+1);fallback=dynamic_value(fallback,kind,default_body);entry,yes,no,result=(ident() for _ in range(4));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':missing,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':default_body,'term':{'kind':'yield','value':fallback}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':value}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});value=result
                    local[item['name']]=(value,'dynamic');return region
                if synthetic=='catchCellInit':
                    value,kind=local[item['name']]
                    if kind!='dynamic': fail('INVALID_PROGRAM','JavaScript catch cell type')
                    length,zero,cell=(ident() for _ in range(3));region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic'},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':value}]);local[item['name']]=(cell,'cell:dynamic');return region
                def iteration_binding(value,kind):
                    if not item.get('capture'): return value,kind
                    if kind not in ('bool','i32','bigint','text','dynamic'): fail('UNSUPPORTED_FEATURE','JavaScript for-of captured binding type')
                    length=ident();zero=ident();cell=ident();boxed=array_box(value,kind,region)
                    region.extend([{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':cell,'element':{'kind':'dynamic' if kind=='text' else kind},'length':length},{'op':'arrayStore','array':cell,'index':zero,'value':boxed}])
                    return cell,'cell:'+kind
                if synthetic=='switchInit':
                    value,kind=expression(item['source'],region,local,depth+1);local[item['name']]=(value,kind);mutable[item['name']]=False;return region
                if synthetic=='forCloneBindings':
                    for name in item['bindings']:
                        cell,kind=local[name]
                        if not kind.startswith('cell:'): fail('INVALID_PROGRAM','JavaScript for captured binding')
                        element=kind[5:];storage='dynamic' if element in ('text','jsobject','symbol') else element
                        zero=ident();length=ident();value=ident();clone=ident()
                        region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayLoad','id':value,'array':cell,'index':zero},{'op':'const','id':length,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':clone,'element':{'kind':storage},'length':length},{'op':'arrayStore','array':clone,'index':zero,'value':value}]);local[name]=(clone,kind)
                    return region
                if synthetic=='forOfInit':
                    if item['existing'] and not item['member'] and (item['binding'] in local and not mutable.get(item['binding']) or item['binding'] not in local and item['binding'] not in global_bindings): fail('UNSUPPORTED_FEATURE','JavaScript for-of existing binding')
                    source=item['source'];callee=source.get('callee',{}) if isinstance(source,dict) else {};target=callee.get('object',{});prop=callee.get('property',{})
                    keys_call=source.get('type')=='CallExpression' and not source.get('optional') and callee.get('type')=='MemberExpression' and not callee.get('computed') and not callee.get('optional') and target.get('type')=='Identifier' and target.get('name')=='Object' and prop.get('type')=='Identifier' and prop.get('name')=='keys' and unshadowed_builtin('Object',local)
                    if keys_call:
                        arguments=source.get('arguments',[])
                        if len(arguments)!=1 or arguments[0].get('type')=='SpreadElement': fail('UNSUPPORTED_FEATURE','JavaScript Object.keys arguments')
                        obj,ot=expression(arguments[0],region,local,depth+1)
                        if ot!='jsobject': fail('UNSUPPORTED_FEATURE','JavaScript Object.keys receiver')
                        array=ident();region.append({'op':'jsObjectKeys','id':array,'object':obj});kind='jsiterator';cached=ident();region.append({'op':'jsUndefined','id':cached});local[item['cache']]=(cached,'dynamic')
                    else: array,kind=object_global(*expression(source,region,local,depth),source,region,local)
                    if kind in ('jsobject','text','dynamic'):
                        if not item['userIteratorSafe'] and not item['userIteratorGuardable']: fail('UNSUPPORTED_FEATURE','JavaScript user iterator abrupt completion requires IteratorClose')
                        method=ident();receiver=dynamic_value(array,kind,region);result=ident();obj=ident();iterator=ident();cached=ident()
                        if kind in ('text','dynamic'):
                            boxed_obj=ident();symbol=ident()
                            region.extend([{'op':'jsToObject','id':boxed_obj,'value':receiver},{'op':'jsSymbolIterator','id':symbol},{'op':'jsObjectGetPropertyReceiver','id':method,'object':boxed_obj,'key':symbol,'receiver':receiver}])
                        else: region.append({'op':'jsObjectGetIteratorSymbol','id':method,'object':array})
                        region.extend([{'op':'jsCall','id':result,'function':method,'receiver':receiver,'args':[]},{'op':'jsRequireObject','id':obj,'value':result},{'op':'jsIteratorFromObject','id':iterator,'object':obj},{'op':'jsUndefined','id':cached}]);array=iterator;kind='jsuseriterator';local[item['cache']]=(cached,'dynamic')
                    if kind not in ('text','jsiterator','jsuseriterator') and not kind.startswith('array:'): fail('UNSUPPORTED_FEATURE','JavaScript for-of operand')
                    element='dynamic' if kind=='jsuseriterator' else 'text' if kind in ('text','jsiterator') else kind.split(':')[1];zero=ident();initial=ident()
                    region.append({'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'})
                    region.append({'op':'text','id':initial,'units':[]} if element=='text' else {'op':'jsUndefined','id':initial} if element=='dynamic' else {'op':'const','id':initial,'type':{'kind':element},'value':False if element=='bool' else '0'});local[item['array']]=(array,kind);local[item['counter']]=(zero,'i32')
                    if not item['existing']: local[item['binding']]=iteration_binding(initial,element);mutable[item['binding']]=item['mutable']
                    return region
                if synthetic=='forOfValue':
                    def assign_iteration(value,element):
                        if not item['existing']: local[item['binding']]=iteration_binding(value,element);return
                        if item['target'] is not None or item['binding'] not in local:
                            temporary='@forof_'+ident();local[temporary]=(value,element)
                            assignment={'type':'ExpressionStatement','expression':{'type':'AssignmentExpression','operator':'=','left':item['target'] if item['target'] is not None else {'type':'Identifier','name':item['binding']},'right':{'type':'Identifier','name':temporary}}}
                            region.extend(statements([assignment],local,mutable,depth+1));del local[temporary];return
                        old,old_kind=local[item['binding']];cell=old_kind.startswith('cell:');expected=old_kind[5:] if cell else old_kind
                        if expected=='dynamic': value=dynamic_value(value,element,region);element='dynamic'
                        if expected!=element: fail('UNSUPPORTED_FEATURE','JavaScript for-of binding type change')
                        if cell:
                            zero=ident();boxed=array_box(value,element,region);region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayStore','array':old,'index':zero,'value':boxed}])
                        else: local[item['binding']]=(value,element)
                    array,kind=local[item['array']];index,index_kind=local[item['counter']]
                    if kind=='jsuseriterator': assign_iteration(local[item['cache']][0],'dynamic');return region
                    if kind=='jsiterator':
                        value=ident();region.append({'op':'dynamicUnbox','id':value,'value':local[item['cache']][0],'type':descriptor('text')});assign_iteration(value,'text');return region
                    if kind!='text' and not kind.startswith('array:') or index_kind!='i32': fail('INVALID_PROGRAM','JavaScript for-of state')
                    element='text' if kind=='text' else kind.split(':')[1];value=ident()
                    if kind=='text': region.append({'op':'codePointAt','id':value,'text':array,'index':index})
                    else: region.append({'op':'arrayLoad','id':value,'array':array,'index':index});value=array_unbox(value,element,region)
                    assign_iteration(value,element);return region
                if synthetic=='forOfBreakCleanup':
                    iterator,kind=local[item['array']]
                    if kind=='jsuseriterator': region.append({'op':'jsIteratorClose','iterator':iterator})
                    return region
                if synthetic=='forOfAdvance':
                    index,t=local[item['counter']]
                    if t!='i32': fail('INVALID_PROGRAM','JavaScript for-of index')
                    one=ident();next_index=ident();region.extend([{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'add','id':next_index,'left':index,'right':one}]);local[item['counter']]=(next_index,'i32');return region
                return statements([item['source']],local,mutable,depth,cfg_leaf_mode=True)
            body=lower_cfg(records,scope,ident=ident,expression=cfg_condition,descriptor=descriptor,leaf=cfg_leaf)
        else: body=statements(top,scope,mutable)
        if fn is not statement_bootstrap: definitions.append({'op':'function','id':fid,'params':params,'returns':descriptor(returns),'body':parameter_cells+body})
    if statement_bootstrap is not None: signatures.pop('@statement-compiler-bootstrap')
    if symbol_metadata is not None:
        if not isinstance(symbol_metadata,dict) or symbol_metadata: fail('INVALID_FORMAT','symbol metadata output')
        symbol_metadata.update({name:info[0] for name,info in signatures.items()})
    entry_id,entry_kinds,entry_return=signatures[entry_name]
    input_nodes=[{'op':'input','id':ident(),'type':descriptor(t)} for t in entry_kinds];out=ident()
    realm_setup=[]
    if standalone_realm:
        realm=ident();realm_setup.append({'op':'jsStandaloneRealm','id':realm})
        for name in sorted(function_shadows):
            source_fn=next(item for item in nodes if item['id']['name']==name);source_body=source_fn['body']['body'];strict=tree.get('sourceType')=='module' or bool(source_body and source_body[0].get('directive')=='use strict')
            if source_fn.get('generator'):
                fn=source_fn;fn_strict=tree.get('sourceType')=='module';scope={};mutable={};lexical_names=set();captured_mutables=set();allowed_decls=set();returns='dynamic';dynamic_literal_ids=set()
                function_node=dict(source_fn,type='FunctionExpression',id=None,_inferredName=name);value,kind=expression(function_node,realm_setup,scope)
                if kind!='dynamic': fail('INVALID_PROGRAM','JavaScript generator declaration value')
                key=ident();realm_setup.extend([{'op':'text','id':key,'units':list(map(ord,name))},{'op':'jsObjectDefineDataDescriptor','object':realm,'key':key,'value':value,'writable':True,'enumerable':True,'configurable':False}]);continue
            target,kinds,result_kind=signatures[name];wrapper,receiver=(ident() for _ in range(2));params=[{'id':receiver,'type':{'kind':'dynamic'}}];operations=[];args=[receiver]
            for kind in kinds:
                param=ident();params.append({'id':param,'type':{'kind':'dynamic'}})
                if kind=='dynamic': args.append(param)
                elif kind=='f64':
                    value=ident();operations.append({'op':'jsNumberToF64','id':value,'value':param});args.append(value)
                else:
                    value=ident();operations.append({'op':'dynamicUnbox','id':value,'value':param,'type':descriptor(kind)});args.append(value)
            result=ident();operations.append({'op':'call','id':result,'callee':target,'args':args})
            if result_kind!='dynamic': boxed=ident();operations.append({'op':'dynamicBox','id':boxed,'value':result});result=boxed
            operations.append({'op':'return','value':result});definitions.append({'op':'function','id':wrapper,'params':params,'returns':{'kind':'dynamic'},'body':operations})
            key,value=(ident() for _ in range(2));realm_setup.extend([{'op':'text','id':key,'units':list(map(ord,name))},{'op':'jsFunctionNewObject','id':value,'callee':wrapper,'arity':len(kinds),'captures':[],'thisMode':'strict' if strict else 'sloppy','name':name,'constructible':True},{'op':'jsObjectDefineDataDescriptor','object':realm,'key':key,'value':value,'writable':True,'enumerable':True,'configurable':False}])
    clock_setup=[]
    if standalone_clock:
        clock_function,clock_value=(ident() for _ in range(2));definitions.append({'op':'function','id':clock_function,'params':[],'returns':{'kind':'i64'},'body':[{'op':'effectCall','id':clock_value,'symbol':'clock.nowMillis','args':[],'params':[],'type':{'kind':'i64'}},{'op':'return','value':clock_value}]});clock_setup=[{'op':'jsStandaloneClockBind','callee':clock_function}]
    if standalone_timezone_offset is not None:
        timezone_functions=[]
        for symbol in ('timezone.localToUtc','timezone.utcToLocal'):
            function,param,value=(ident() for _ in range(3));definitions.append({'op':'function','id':function,'params':[{'id':param,'type':{'kind':'i64'}}],'returns':{'kind':'i64'},'body':[{'op':'effectCall','id':value,'symbol':symbol,'args':[param],'params':[{'kind':'i64'}],'type':{'kind':'i64'}},{'op':'return','value':value}]});timezone_functions.append(function)
        clock_setup.append({'op':'jsStandaloneTimezoneBind','localToUtc':timezone_functions[0],'utcToLocal':timezone_functions[1],'offsetMinutes':standalone_timezone_offset})
    if standalone_timezone_rules:
        function,param,value=(ident() for _ in range(3));definitions.append({'op':'function','id':function,'params':[{'id':param,'type':{'kind':'i64'}}],'returns':{'kind':'i64'},'body':[{'op':'effectCall','id':value,'symbol':'timezone.utcToLocal','args':[param],'params':[{'kind':'i64'}],'type':{'kind':'i64'}},{'op':'return','value':value}]});clock_setup.append({'op':'jsStandaloneTimezoneRulesBind','utcToLocal':function})
    input_checks=[{'op':'jsTruthy','id':ident(),'value':item['id']} for item in input_nodes if item['type']['kind']=='dynamic']
    entry_args=[x['id'] for x in input_nodes]
    generator_entry=standalone_realm and next(item for item in nodes if item['id']['name']==entry_name).get('generator')
    if standalone_realm and entry_name in function_shadows and not generator_entry:
        source_fn=next(item for item in nodes if item['id']['name']==entry_name);source_body=source_fn['body']['body'];strict=tree.get('sourceType')=='module' or bool(source_body and source_body[0].get('directive')=='use strict');receiver=ident();realm_setup.append({'op':'jsUndefined','id':receiver} if strict else {'op':'dynamicBox','id':receiver,'value':realm});entry_args.insert(0,receiver)
    if generator_entry:
        key,function,receiver=(ident() for _ in range(3));realm_setup.extend([{'op':'text','id':key,'units':list(map(ord,entry_name))},{'op':'jsObjectGet','id':function,'object':realm,'key':key},{'op':'jsUndefined','id':receiver}]);boxed=[]
        for value,kind in zip(entry_args,entry_kinds): boxed.append(dynamic_value(value,kind,realm_setup))
        entry_call={'op':'jsCall','id':out,'function':function,'receiver':receiver,'args':boxed}
    else: entry_call={'op':'call','id':out,'callee':entry_id,'args':entry_args}
    return validate({'programId':program_id,'revision':revision,'entryName':entry_name,'classes':[{'id':cid,'fields':[{'name':name,'type':descriptor(t)} for name,t in sorted(fields.items())]} for cid,fields in sorted(object_fields.items())],'instructions':definitions+input_nodes+input_checks+realm_setup+clock_setup+([{'op':'jsDateEnableSetters','id':ident()}] if date_profile=='realm-utc' else [])+[entry_call,{'op':'return','value':out}]})
